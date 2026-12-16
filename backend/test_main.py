
import pytest

# TestClient allows us to test FastAPI endpoints
# without manually starting the Uvicorn server.
from fastapi.testclient import TestClient

# Import the application and temporary data stores.
from main import app, incidents, logs


# Create a client for sending test HTTP requests.
client = TestClient(app)


# ----------------------------------------------
# FIXTURE: Create a fresh incident for every test
# ----------------------------------------------

@pytest.fixture
def incident_id():

    # Clear existing data so previous tests
    # do not interfere with the current test.
    incidents.clear()
    logs.clear()

    # Create a sample incident using the API.
    response = client.post(
        "/incidents",
        json={
            "title": "Checkout failure",
            "service": "payment-service",
            "severity": "critical",
        }
    )

    # Verify that the incident was created successfully.
    assert response.status_code == 201

    # Return the generated incident ID.
    return response.json()["id"]


# ----------------------------------------------
# TEST 1: Raw log ingestion
# ----------------------------------------------

def test_raw_ingestion(incident_id):

    # Construct the endpoint using the incident ID.
    path = f"/incidents/{incident_id}/logs"

    # Send a raw log to the FastAPI backend.
    response = client.post(
        path + "/raw",
        json={
            "raw_log": (
                "2026-12-09T10:00:03Z ERROR payment-service "
                "Redis connection timeout"
            ),
            "trace_id": "T1",
        }
    )

    # Verify that the log was created successfully.
    assert response.status_code == 201

    # Verify that the raw message was parsed correctly.
    assert response.json()["message"] == (
        "Redis connection timeout"
    )

    # Fetch the stored logs and verify the trace ID.
    stored_logs = client.get(path).json()

    assert stored_logs[0]["trace_id"] == "T1"


# ----------------------------------------------
# TEST 2: Invalid raw log
# ----------------------------------------------

def test_invalid_raw(incident_id):

    path = f"/incidents/{incident_id}/logs"

    # Send an intentionally malformed raw log.
    response = client.post(
        path + "/raw",
        json={
            "raw_log": "BAD"
        }
    )

    # Invalid input should return HTTP 422.
    assert response.status_code == 422

    # Verify that the invalid log was not stored.
    assert client.get(path).json() == []


# ----------------------------------------------
# TEST 3: Incident does not exist
# ----------------------------------------------

def test_missing_incident(incident_id):

    # Send a valid log to a nonexistent incident.
    response = client.post(
        "/incidents/missing/logs/raw",
        json={
            "raw_log": (
                "2026-12-09T10:00:03Z "
                "ERROR payment-service Timeout"
            )
        }
    )

    # The API should return HTTP 404 Not Found.
    assert response.status_code == 404


# ----------------------------------------------
# TEST 4: Trace grouping and chronological order
# ----------------------------------------------

def test_trace_grouping(incident_id):

    path = f"/incidents/{incident_id}"

    # Create sample events.
    # Intentionally place them out of chronological order.
    #
    # Format:
    # (timestamp, service, trace_id, message)

    events = [
        (
            "10:00:03",
            "payment-service",
            "T1",
            "Timeout"
        ),
        (
            "10:00:02",
            "api-gateway",
            "T2",
            "Received"
        ),
        (
            "10:00:01",
            "api-gateway",
            "T1",
            "Received"
        ),
        (
            "10:00:04",
            "payment-service",
            None,
            "Uncorrelated"
        ),
    ]

    # Insert every event using the structured log endpoint.
    for time, service, trace, message in events:

        response = client.post(
            path + "/logs",
            json={
                "timestamp": f"2026-12-09T{time}Z",
                "service": service,
                "level": "INFO",
                "message": message,
                "trace_id": trace,
            }
        )

        # Every log should be created successfully.
        assert response.status_code == 201

    # Fetch the complete incident timeline.
    timeline = client.get(path + "/logs").json()

    # All four logs should be present.
    assert len(timeline) == 4

    # The earliest event should appear first.
    assert timeline[0]["message"] == "Received"

    # Fetch logs grouped by their trace IDs.
    grouped = client.get(path + "/traces").json()

    # Only T1 and T2 should exist.
    # The log without a trace ID should be excluded.
    assert set(grouped) == {"T1", "T2"}

    # Verify that T1 events are arranged chronologically.
    assert [e["message"] for e in grouped["T1"]] == [
        "Received",
        "Timeout"
    ]
