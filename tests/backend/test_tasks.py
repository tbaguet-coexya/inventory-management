"""
Tests for task API endpoints.
"""
import pytest

import main
import mock_data


@pytest.fixture(autouse=True)
def clear_tasks():
    """Tasks and their id counter are module-level; reset both so tests stay independent."""
    mock_data.tasks.clear()
    main.task_counter = 0
    yield
    mock_data.tasks.clear()
    main.task_counter = 0


@pytest.fixture
def task_payload():
    """Valid task request, in the shape TasksModal sends."""
    return {"title": "Review Q4 stock", "priority": "high", "dueDate": "2026-12-31"}


class TestTaskEndpoints:
    """Test suite for task endpoints."""

    def test_get_tasks_empty(self, client):
        """No tasks exist until one is created."""
        response = client.get("/api/tasks")
        assert response.status_code == 200
        assert response.json() == []

    def test_create_task(self, client, task_payload):
        """Creating a task returns 201 with a pending status and a string id."""
        response = client.post("/api/tasks", json=task_payload)
        assert response.status_code == 201

        task = response.json()
        assert task == {
            "id": "TASK-0001",
            "title": "Review Q4 stock",
            "priority": "high",
            "dueDate": "2026-12-31",
            "status": "pending",
        }

    def test_create_task_default_priority(self, client, task_payload):
        """Priority defaults to medium."""
        del task_payload["priority"]
        response = client.post("/api/tasks", json=task_payload)
        assert response.status_code == 201
        assert response.json()["priority"] == "medium"

    def test_get_tasks_newest_first(self, client, task_payload):
        """Tasks are listed newest first."""
        client.post("/api/tasks", json=task_payload)
        client.post("/api/tasks", json={**task_payload, "title": "Second"})

        data = client.get("/api/tasks").json()
        assert [t["id"] for t in data] == ["TASK-0002", "TASK-0001"]

    def test_toggle_task(self, client, task_payload):
        """PATCH flips pending to completed and back."""
        task_id = client.post("/api/tasks", json=task_payload).json()["id"]

        response = client.patch(f"/api/tasks/{task_id}")
        assert response.status_code == 200
        assert response.json()["status"] == "completed"

        response = client.patch(f"/api/tasks/{task_id}")
        assert response.json()["status"] == "pending"

    def test_delete_task(self, client, task_payload):
        """DELETE removes the task and returns it."""
        task_id = client.post("/api/tasks", json=task_payload).json()["id"]

        response = client.delete(f"/api/tasks/{task_id}")
        assert response.status_code == 200
        assert response.json()["id"] == task_id
        assert client.get("/api/tasks").json() == []

    def test_numbering_continues_after_delete(self, client, task_payload):
        """Deleting a task never causes an id to be reused."""
        client.post("/api/tasks", json=task_payload)
        client.post("/api/tasks", json=task_payload)
        # Delete the newest task: a max+1 scheme would hand out TASK-0002 again
        client.delete("/api/tasks/TASK-0002")

        response = client.post("/api/tasks", json=task_payload)
        assert response.json()["id"] == "TASK-0003"

    @pytest.mark.parametrize("method", ["patch", "delete"])
    def test_nonexistent_task(self, client, method):
        """Toggling or deleting a missing task returns 404."""
        response = getattr(client, method)("/api/tasks/TASK-9999")
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    @pytest.mark.parametrize("override, status", [
        ({"title": "   "}, 400),
        ({"dueDate": "31/12/2026"}, 400),
        ({"priority": "urgent"}, 422),
    ])
    def test_create_task_invalid_input(self, client, task_payload, override, status):
        """Invalid fields are rejected and nothing is stored."""
        response = client.post("/api/tasks", json={**task_payload, **override})
        assert response.status_code == status
        assert mock_data.tasks == []
