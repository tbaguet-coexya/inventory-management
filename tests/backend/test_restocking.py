"""
Tests for restocking order API endpoints.
"""
from datetime import datetime, timedelta

import pytest

import mock_data


@pytest.fixture(autouse=True)
def clear_restocking_orders():
    """Restocking orders live in a module-level list; reset it so tests stay independent."""
    mock_data.restocking_orders.clear()
    yield
    mock_data.restocking_orders.clear()


class TestDemandForecastPricing:
    """Test the pricing fields that restocking relies on."""

    def test_demand_forecast_pricing_types(self, client):
        """Every forecast has a positive unit_cost and lead_time_days."""
        response = client.get("/api/demand")
        assert response.status_code == 200

        data = response.json()
        assert len(data) > 0
        for forecast in data:
            assert isinstance(forecast["unit_cost"], (int, float))
            assert isinstance(forecast["lead_time_days"], int)
            assert forecast["unit_cost"] > 0
            assert forecast["lead_time_days"] > 0


class TestRestockingOrderEndpoints:
    """Test suite for restocking order endpoints."""

    def test_get_restocking_orders_empty(self, client):
        """No orders exist until one is submitted."""
        response = client.get("/api/restocking-orders")
        assert response.status_code == 200
        assert response.json() == []

    def test_create_restocking_order(self, client):
        """A valid order returns 201 with server-computed totals and max lead time."""
        forecasts = {f["item_sku"]: f for f in client.get("/api/demand").json()}
        wdg, brg = forecasts["WDG-001"], forecasts["BRG-102"]

        before = datetime.now().replace(microsecond=0)
        response = client.post("/api/restocking-orders", json={
            "budget": 10000,
            "items": [{"sku": "WDG-001", "quantity": 10}, {"sku": "BRG-102", "quantity": 2}],
        })
        assert response.status_code == 201

        order = response.json()
        assert order["order_number"] == "RST-0001"
        assert order["status"] == "Submitted"
        assert order["budget"] == 10000
        assert len(order["items"]) == 2

        expected_total = 10 * wdg["unit_cost"] + 2 * brg["unit_cost"]
        assert abs(order["total_cost"] - expected_total) < 0.01

        first = order["items"][0]
        assert first["name"] == wdg["item_name"]
        assert abs(first["line_total"] - 10 * wdg["unit_cost"]) < 0.01

        # Order lead time is the slowest item's lead time
        assert order["lead_time_days"] == max(wdg["lead_time_days"], brg["lead_time_days"])

        created = datetime.fromisoformat(order["created_date"])
        expected = datetime.fromisoformat(order["expected_delivery"])
        assert created >= before
        assert expected - created == timedelta(days=order["lead_time_days"])

    def test_created_order_appears_in_list(self, client):
        """Submitted orders are listed newest first."""
        for qty in (1, 2):
            response = client.post("/api/restocking-orders", json={
                "budget": 1000, "items": [{"sku": "GSK-203", "quantity": qty}],
            })
            assert response.status_code == 201

        data = client.get("/api/restocking-orders").json()
        assert [o["order_number"] for o in data] == ["RST-0002", "RST-0001"]
        assert data[0]["items"][0]["quantity"] == 2

    def test_create_order_ignores_client_prices(self, client):
        """Extra client-sent pricing fields are ignored; cost comes from server data."""
        unit_cost = next(f["unit_cost"] for f in client.get("/api/demand").json()
                         if f["item_sku"] == "MTR-304")
        response = client.post("/api/restocking-orders", json={
            "budget": 5000,
            "items": [{"sku": "MTR-304", "quantity": 1, "unit_cost": 0.01}],
        })
        assert response.status_code == 201
        assert abs(response.json()["total_cost"] - unit_cost) < 0.01

    @pytest.mark.parametrize("payload, message", [
        ({"budget": 1000, "items": [{"sku": "NOPE-999", "quantity": 1}]}, "unknown sku"),
        ({"budget": 1000, "items": [{"sku": "WDG-001", "quantity": 0}]}, "greater than zero"),
        ({"budget": 1000, "items": [{"sku": "WDG-001", "quantity": -5}]}, "greater than zero"),
        ({"budget": 1000, "items": []}, "at least one item"),
        ({"budget": 0, "items": [{"sku": "WDG-001", "quantity": 1}]}, "budget"),
        ({"budget": 1000, "items": [{"sku": "WDG-001", "quantity": 1},
                                    {"sku": "WDG-001", "quantity": 1}]}, "duplicate"),
    ])
    def test_create_order_invalid_input(self, client, payload, message):
        """Invalid orders are rejected with 400 and nothing is stored."""
        response = client.post("/api/restocking-orders", json=payload)
        assert response.status_code == 400
        assert message in response.json()["detail"].lower()
        assert client.get("/api/restocking-orders").json() == []

    def test_create_order_over_budget(self, client):
        """An order whose total exceeds the budget is rejected."""
        response = client.post("/api/restocking-orders", json={
            "budget": 100, "items": [{"sku": "MTR-304", "quantity": 1}],
        })
        assert response.status_code == 400
        assert "exceeds budget" in response.json()["detail"].lower()

    def test_create_order_missing_fields(self, client):
        """Malformed bodies fail Pydantic validation."""
        response = client.post("/api/restocking-orders", json={"items": []})
        assert response.status_code == 422
