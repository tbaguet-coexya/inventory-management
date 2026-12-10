"""
Tests for purchase order API endpoints.
"""
import pytest

import mock_data


@pytest.fixture(autouse=True)
def reset_purchase_orders():
    """Purchase orders live in a module-level list; snapshot and restore it so tests stay independent."""
    original = list(mock_data.purchase_orders)
    mock_data.purchase_orders.clear()
    yield
    mock_data.purchase_orders.clear()
    mock_data.purchase_orders.extend(original)


@pytest.fixture
def po_payload():
    """Valid purchase order request for backlog item 1."""
    return {
        "backlog_item_id": "1",
        "supplier_name": "Acme Supply Co",
        "quantity": 350,
        "unit_cost": 12.5,
        "expected_delivery_date": "2026-01-15",
        "notes": "Expedite if possible",
    }


class TestPurchaseOrderEndpoints:
    """Test suite for purchase order endpoints."""

    def test_create_purchase_order(self, client, po_payload):
        """Creating a PO returns 201 with server-assigned fields."""
        response = client.post("/api/purchase-orders", json=po_payload)
        assert response.status_code == 201

        po = response.json()
        assert po["id"] == "PO-0001"
        assert po["backlog_item_id"] == "1"
        assert po["supplier_name"] == "Acme Supply Co"
        assert po["quantity"] == 350
        assert abs(po["unit_cost"] - 12.5) < 0.01
        assert po["expected_delivery_date"] == "2026-01-15"
        assert po["status"] == "Pending"
        assert "T" in po["created_date"]
        assert po["notes"] == "Expedite if possible"

    def test_create_purchase_order_numbering(self, client, po_payload):
        """PO ids increment across backlog items."""
        client.post("/api/purchase-orders", json=po_payload)
        response = client.post("/api/purchase-orders", json={**po_payload, "backlog_item_id": "2"})
        assert response.status_code == 201
        assert response.json()["id"] == "PO-0002"

    def test_get_purchase_order_by_backlog_item(self, client, po_payload):
        """A created PO can be fetched by its backlog item id."""
        created = client.post("/api/purchase-orders", json=po_payload).json()

        response = client.get("/api/purchase-orders/1")
        assert response.status_code == 200
        assert response.json() == created

    def test_get_nonexistent_purchase_order(self, client):
        """Fetching a PO for a backlog item without one returns 404."""
        response = client.get("/api/purchase-orders/1")
        assert response.status_code == 404
        assert "detail" in response.json()

    def test_backlog_reflects_purchase_order(self, client, po_payload):
        """The backlog flags items that have a PO."""
        client.post("/api/purchase-orders", json=po_payload)

        backlog = client.get("/api/backlog").json()
        flags = {item["id"]: item["has_purchase_order"] for item in backlog}
        assert flags["1"] is True
        assert all(not flag for item_id, flag in flags.items() if item_id != "1")

    def test_create_purchase_order_unknown_backlog_item(self, client, po_payload):
        """A PO for a backlog item that doesn't exist returns 404."""
        response = client.post("/api/purchase-orders", json={**po_payload, "backlog_item_id": "999"})
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_create_duplicate_purchase_order(self, client, po_payload):
        """A backlog item can only have one PO."""
        client.post("/api/purchase-orders", json=po_payload)
        response = client.post("/api/purchase-orders", json=po_payload)
        assert response.status_code == 400
        assert "already" in response.json()["detail"].lower()

    @pytest.mark.parametrize("override", [
        {"quantity": 0},
        {"quantity": -5},
        {"unit_cost": 0},
        {"supplier_name": "   "},
        {"expected_delivery_date": "15/01/2026"},
    ])
    def test_create_purchase_order_invalid_input(self, client, po_payload, override):
        """Invalid fields are rejected with 400 and nothing is stored."""
        response = client.post("/api/purchase-orders", json={**po_payload, **override})
        assert response.status_code == 400
        assert mock_data.purchase_orders == []

    def test_create_purchase_order_missing_field(self, client, po_payload):
        """Missing required fields fail Pydantic validation."""
        del po_payload["supplier_name"]
        response = client.post("/api/purchase-orders", json=po_payload)
        assert response.status_code == 422
