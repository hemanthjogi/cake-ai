from datetime import date

import mongomock
import pytest
from fastapi.testclient import TestClient

from app.database import get_orders_collection
from app.main import app
from app.routes import ml as ml_routes


@pytest.fixture
def ml_client(monkeypatch):
    monkeypatch.setenv("OWNER_USERNAME", "owner")
    monkeypatch.setenv("OWNER_PASSWORD", "test-password")
    monkeypatch.setenv("OWNER_JWT_SECRET", "test-owner-jwt-secret-that-is-long-enough")
    orders = mongomock.MongoClient().cakeai.orders
    app.dependency_overrides[get_orders_collection] = lambda: orders
    with TestClient(app) as client:
        yield client, orders
    app.dependency_overrides.clear()


def _owner_headers(client):
    response = client.post(
        "/api/auth/login",
        json={"username": "owner", "password": "test-password"},
    )
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_recommendation_and_occasion_endpoints(ml_client, monkeypatch):
    client, _ = ml_client
    monkeypatch.setattr(
        ml_routes,
        "recommend_cakes",
        lambda **kwargs: [{"cake_name": "Chocolate Truffle", "similarity_score": 0.81}],
    )
    monkeypatch.setattr(ml_routes, "predict_occasion", lambda message: ("Birthday", 0.93))

    recommendations = client.post(
        "/api/ml/recommend",
        json={"flavor": "Chocolate", "occasion": "Birthday", "max_budget": 1500},
    )
    prediction = client.post(
        "/api/ml/predict-occasion",
        json={"cake_message": "Happy 5th Birthday Aarav"},
    )

    assert recommendations.status_code == 200
    assert recommendations.json()["recommendations"][0]["cake_name"] == "Chocolate Truffle"
    assert prediction.status_code == 200
    assert prediction.json() == {"predicted_occasion": "Birthday", "confidence": 0.93}


def test_upcoming_reminders_are_owner_only_and_predict_next_two_days(ml_client, monkeypatch):
    client, _ = ml_client

    class FrozenDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 11, 23)

    monkeypatch.setattr(ml_routes, "date", FrozenDate)
    monkeypatch.setattr(
        ml_routes,
        "_demo_orders",
        lambda: [
            {
                "customer_id": "CUST-001",
                "customer_name": "Aarav",
                "phone_or_email": "customer001@example.test",
                "cake_message": "Happy 5th Birthday Aarav",
                "flavor": "Chocolate",
                "weight_kg": 1.0,
                "price_inr": 720,
                "rating": 5,
                "order_date": "2025-11-25",
            },
            {
                "customer_id": "CUST-001",
                "customer_name": "Aarav",
                "phone_or_email": "customer001@example.test",
                "cake_message": "Happy 5th Birthday Aarav",
                "flavor": "Chocolate",
                "weight_kg": 1.0,
                "price_inr": 720,
                "rating": 5,
                "order_date": "2025-11-25",
            },
        ],
    )
    monkeypatch.setattr(ml_routes, "predict_occasion", lambda message: ("Birthday", 0.9))
    monkeypatch.setattr(ml_routes, "predict_reorder_probability", lambda features: 0.75)
    monkeypatch.setattr(
        ml_routes,
        "recommend_cakes",
        lambda **kwargs: [{"cake_name": "Chocolate Truffle", "price_inr": 720}],
    )

    assert client.get("/api/ml/upcoming-reminders").status_code == 401
    response = client.get("/api/ml/upcoming-reminders", headers=_owner_headers(client))

    assert response.status_code == 200
    reminder = response.json()["reminders"][0]
    assert reminder["reminder_date"] == "2026-11-25"
    assert reminder["reorder_probability"] == 0.75
    assert reminder["top_recommended_cake"]["cake_name"] == "Chocolate Truffle"
    assert reminder["data_source"] == "demo"


def test_send_reminders_is_only_a_simulation(ml_client, monkeypatch):
    client, _ = ml_client
    monkeypatch.setattr(ml_routes, "_build_reminders", lambda collection: [{"customer_name": "Aarav"}])

    response = client.post("/api/ml/send-reminders", headers=_owner_headers(client))

    assert response.status_code == 200
    assert response.json() == {
        "status": "simulated",
        "sent_count": 1,
        "message": "Demo dispatch complete for 1 reminder(s). No messages were sent.",
    }
