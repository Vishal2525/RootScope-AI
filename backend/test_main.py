
from fastapi.testclient import TestClient
from main import app

client = TestClient(app)


def test_create_incident():
    response = client.post(
        "/incidents",
        json={
            "title": "Payment failure",
            "service": "payment-service",
            "severity": "critical"
        }
    )

    assert response.status_code == 201

    data = response.json()
    assert "id" in data
    assert data["service"] == "payment-service"


def test_invalid_severity():
    response = client.post(
        "/incidents",
        json={
            "title": "Payment failure",
            "service": "payment-service",
            "severity": "extremely_critical"
        }
    )

    assert response.status_code == 422


def test_unknown_incident():
    response = client.get("/incidents/not-found")

    assert response.status_code == 404
