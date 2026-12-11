import base64
from datetime import datetime, timedelta, timezone
from bson import ObjectId
import httpx
import mongomock
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from httpx import Request, Response
from urllib.parse import parse_qs, urlparse

from app.database import (
    get_customer_conversations_collection,
    get_customers_collection,
    get_orders_collection,
    get_telegram_registrations_collection,
)
from app.main import app
from app.models import NotificationResult
from app.routes import health, orders as order_routes, telegram as telegram_routes
from app.services import notifications
from app.services import customer_assistant
from app.services.cake_studio import estimate_cake_price
from app.services.telegram_voice_token import create_telegram_voice_token, decode_telegram_voice_token

VAPI_SECRET = "test-vapi-shared-secret-with-32-characters"
OWNER_TOKEN_SECRET = "test-owner-jwt-secret-that-is-long-enough"
TELEGRAM_WEBHOOK_SECRET = "test-telegram-webhook-secret"
ORDER_BODY = {
    "customer_name": "Asha Patel",
    "customer_phone": "+919876543210",
    "cake_type": "Birthday cake",
    "cake_flavour": "Chocolate",
    "cake_weight": "1 kg",
    "cake_design": "Vanilla buttercream with flowers",
    "cake_message": "Happy birthday!",
    "occasion": "Birthday",
    "pickup_or_delivery": "pickup",
    "required_date": "2027-02-14",
    "required_time": "15:30",
    "delivery_address": "",
    "special_instructions": "",
    "total_price": 9999,
    "customer_confirmed": True,
    "call_id": "call-test-001",
}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("VAPI_WEBHOOK_SECRET", VAPI_SECRET)
    monkeypatch.setenv("OWNER_USERNAME", "owner")
    monkeypatch.setenv("OWNER_PASSWORD", "test-password")
    monkeypatch.setenv("OWNER_JWT_SECRET", OWNER_TOKEN_SECRET)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-bot-token")
    monkeypatch.setenv("TELEGRAM_BOT_USERNAME", "cakeai_test_bot")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", TELEGRAM_WEBHOOK_SECRET)
    db = mongomock.MongoClient().cakeai
    orders = db.orders
    customers = db.customers
    registrations = db.telegram_registrations
    conversations = db.customer_conversations
    orders.create_index("call_id", unique=True)
    orders.create_index(
        "payment_reference",
        unique=True,
        partialFilterExpression={"payment_reference": {"$type": "string"}},
    )
    customers.create_index("customer_phone", unique=True)
    customers.create_index("telegram_chat_id", unique=True, sparse=True)
    registrations.create_index("token_hash", unique=True)
    app.dependency_overrides[get_orders_collection] = lambda: orders
    app.dependency_overrides[get_customers_collection] = lambda: customers
    app.dependency_overrides[get_telegram_registrations_collection] = lambda: registrations
    app.dependency_overrides[get_customer_conversations_collection] = lambda: conversations
    with TestClient(app) as test_client:
        yield test_client, db
    app.dependency_overrides.clear()


def owner_headers(client):
    response = client.post(
        "/api/auth/login",
        json={"username": "owner", "password": "test-password"},
    )
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_saves_confirmed_order_and_ignores_ai_price(client):
    client, db = client
    response = client.post(
        "/api/orders",
        json=ORDER_BODY,
        headers={"X-Vapi-Secret": VAPI_SECRET},
    )
    assert response.status_code == 201
    assert response.json()["customer_confirmed"] is True
    assert response.json()["order_status"] == "new"
    assert response.json()["total_price"] is None
    assert response.json()["payment_status"] == "pending"
    assert response.json()["payment_reference"] is None
    assert db.customers.find_one({"customer_phone": ORDER_BODY["customer_phone"]})["customer_name"] == "Asha Patel"


def _assistant_order_response():
    import json

    return json.dumps(
        {
            "assistant_text": "Here is your complete order summary. Please confirm if everything is correct.",
            "order_fields": {
                **{key: value for key, value in ORDER_BODY.items() if key not in {"total_price", "customer_confirmed", "call_id"}},
                "special_instructions": "None",
            },
            "ready_to_confirm": True,
        }
    )


def test_customer_voice_order_requires_confirmation_and_is_idempotent(client, monkeypatch):
    client, db = client
    monkeypatch.setattr(customer_assistant, "_request_groq", lambda messages: _assistant_order_response())

    created = client.post("/api/customer-voice/conversations")
    assert created.status_code == 201
    conversation_id = created.json()["conversation_id"]
    turn = client.post(
        f"/api/customer-voice/conversations/{conversation_id}/messages",
        json={"message": "I want a cake for my birthday"},
    )
    assert turn.status_code == 200
    assert turn.json()["ready_to_confirm"] is True
    assert db.orders.count_documents({}) == 0

    unconfirmed = client.post(
        f"/api/customer-voice/conversations/{conversation_id}/orders",
        json={"customer_confirmed": False},
    )
    assert unconfirmed.status_code == 422
    assert db.orders.count_documents({}) == 0

    confirmed = client.post(
        f"/api/customer-voice/conversations/{conversation_id}/orders",
        json={"customer_confirmed": True},
    )
    repeated = client.post(
        f"/api/customer-voice/conversations/{conversation_id}/orders",
        json={"customer_confirmed": True},
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["order_status"] == "new"
    assert confirmed.json()["duplicate"] is False
    assert repeated.status_code == 200
    assert repeated.json()["id"] == confirmed.json()["id"]
    assert repeated.json()["duplicate"] is True
    assert db.orders.count_documents({}) == 1
    assert db.customers.count_documents({"telegram_chat_id": {"$exists": True}}) == 0
    saved_order = db.orders.find_one()
    assert saved_order["total_price"] is None
    assert saved_order["customer_phone"] == ORDER_BODY["customer_phone"]
    assert saved_order["cake_flavour"] == ORDER_BODY["cake_flavour"]
    assert saved_order["cake_weight"] == ORDER_BODY["cake_weight"]
    assert "cake_customization" not in saved_order
    assert saved_order["required_date"] == ORDER_BODY["required_date"]
    assert saved_order["required_time"] == "15:30:00"
    assert saved_order["pickup_or_delivery"] == ORDER_BODY["pickup_or_delivery"]
    dashboard_orders = client.get("/api/orders", headers=owner_headers(client)).json()
    assert dashboard_orders["total"] == 1
    assert dashboard_orders["items"][0]["id"] == confirmed.json()["id"]
    assert dashboard_orders["items"][0]["telegram_registration_status"] == "not_registered"
    assert dashboard_orders["items"][0]["payment_status"] == "pending"


def _create_customer_voice_order(client, db):
    created = client.post("/api/customer-voice/conversations")
    conversation_id = created.json()["conversation_id"]
    fields = {
        key: value
        for key, value in ORDER_BODY.items()
        if key not in {"total_price", "customer_confirmed", "call_id"}
    }
    fields["special_instructions"] = "None"
    db.customer_conversations.update_one(
        {"_id": conversation_id},
        {"$set": {"state": "ready_to_confirm", "order_fields": fields}},
    )
    confirmed = client.post(
        f"/api/customer-voice/conversations/{conversation_id}/confirm",
        json={"customer_confirmed": True, "cake_shape": "round"},
    )
    assert confirmed.status_code == 200
    return conversation_id, confirmed.json()["id"]


def _demo_payment_path(conversation_id, order_id):
    return f"/api/customer-voice/conversations/{conversation_id}/orders/{order_id}"


def test_demo_payment_success_is_server_calculated_and_duplicate_is_rejected(client):
    client, db = client
    conversation_id, order_id = _create_customer_voice_order(client, db)
    payment_path = _demo_payment_path(conversation_id, order_id)

    attempt = client.post(f"{payment_path}/payment-attempt")
    assert attempt.status_code == 200
    assert attempt.json()["payment_status"] == "pending"
    assert attempt.json()["payment_method"] == "upi_demo"
    assert attempt.json()["amount"] == 700
    assert attempt.json()["payment_reference"].startswith("CAKEAI-DEMO-")
    repeated_attempt = client.post(f"{payment_path}/payment-attempt")
    assert repeated_attempt.status_code == 200
    assert repeated_attempt.json()["payment_reference"] == attempt.json()["payment_reference"]

    result = client.post(
        f"{payment_path}/payment-result",
        json={
            "payment_reference": attempt.json()["payment_reference"],
            "outcome": "success",
        },
    )
    assert result.status_code == 200
    assert result.json()["payment_status"] == "paid"
    assert result.json()["payment_completed_at"]
    saved = db.orders.find_one({"_id": ObjectId(order_id)})
    assert saved["total_price"] == 700

    duplicate = client.post(
        f"{payment_path}/payment-result",
        json={
            "payment_reference": attempt.json()["payment_reference"],
            "outcome": "success",
        },
    )
    assert duplicate.status_code == 409
    assert client.post(f"{payment_path}/payment-attempt").status_code == 409
    dashboard = client.get("/api/orders", headers=owner_headers(client))
    assert dashboard.json()["items"][0]["payment_status"] == "paid"


def test_demo_payment_failure_can_retry_with_a_new_reference(client):
    client, db = client
    conversation_id, order_id = _create_customer_voice_order(client, db)
    payment_path = _demo_payment_path(conversation_id, order_id)

    first_attempt = client.post(f"{payment_path}/payment-attempt")
    failed = client.post(
        f"{payment_path}/payment-result",
        json={
            "payment_reference": first_attempt.json()["payment_reference"],
            "outcome": "failed",
        },
    )
    assert failed.status_code == 200
    assert failed.json()["payment_status"] == "failed"

    second_attempt = client.post(f"{payment_path}/payment-attempt")
    assert second_attempt.status_code == 200
    assert second_attempt.json()["payment_status"] == "pending"
    assert second_attempt.json()["payment_reference"] != first_attempt.json()["payment_reference"]
    stale_result = client.post(
        f"{payment_path}/payment-result",
        json={
            "payment_reference": first_attempt.json()["payment_reference"],
            "outcome": "success",
        },
    )
    assert stale_result.status_code == 409


def test_demo_payment_rejects_invalid_and_unbound_order_ids(client):
    client, db = client
    conversation_id, order_id = _create_customer_voice_order(client, db)
    invalid = client.post(
        f"{_demo_payment_path(conversation_id, 'not-an-object-id')}/payment-attempt"
    )
    assert invalid.status_code == 400
    missing = client.post(
        f"{_demo_payment_path(conversation_id, str(ObjectId()))}/payment-attempt"
    )
    assert missing.status_code == 404

    other_order = client.post(
        "/api/orders",
        json={**ORDER_BODY, "call_id": "unbound-payment-order"},
        headers={"X-Vapi-Secret": VAPI_SECRET},
    )
    assert other_order.status_code == 201
    unbound = client.post(
        f"{_demo_payment_path(conversation_id, other_order.json()['id'])}/payment-attempt"
    )
    assert unbound.status_code == 404



def test_customer_voice_customization_is_validated_persisted_and_returned(client, monkeypatch):
    client, db = client
    monkeypatch.setattr(customer_assistant, "_request_groq", lambda messages: _assistant_order_response())

    created = client.post("/api/customer-voice/conversations")
    conversation_id = created.json()["conversation_id"]
    turn = client.post(
        f"/api/customer-voice/conversations/{conversation_id}/messages",
        json={"message": "I want a cake for my birthday"},
    )
    assert created.status_code == 201
    assert turn.status_code == 200

    customization = {
        "cake_template_id": "kids-unicorn-dream",
        "cake_template_name": "Unicorn Dream",
        "cake_shape": "round",
        "cake_layers": 2,
        "cake_weight": "1.5 kg",
        "cake_flavour": "Strawberry",
        "cake_cream": "Whipped cream",
        "cake_color": "#f4a6b8",
        "cake_filling": "Strawberry",
        "cake_toppings": ["Sprinkles"],
        "cake_decorations": ["Stars", "Kids' themed decorations"],
        "cake_candles": "None",
        "cake_topper": "Custom text topper",
        "cake_topper_text": "Asha",
        "cake_inscription": "Happy birthday!",
        "cake_piping_style": "Shell border",
    }
    confirmation = client.post(
        f"/api/customer-voice/conversations/{conversation_id}/confirm",
        json={
            "customer_confirmed": True,
            "cake_customization": customization,
        },
    )
    assert confirmation.status_code == 200

    order_id = confirmation.json()["id"]
    saved_order = db.orders.find_one({"_id": ObjectId(order_id)})
    assert saved_order["cake_customization"] == customization
    assert saved_order["cake_shape"] == customization["cake_shape"]
    assert saved_order["cake_color"] == customization["cake_color"]

    headers = owner_headers(client)
    retrieved = client.get(f"/api/orders/{order_id}", headers=headers)
    assert retrieved.status_code == 200
    assert retrieved.json()["cake_customization"] == customization

    listed = client.get("/api/orders", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["items"][0]["cake_customization"] == customization


def test_customer_voice_rejects_invalid_customization_without_saving(client, monkeypatch):
    client, db = client
    monkeypatch.setattr(customer_assistant, "_request_groq", lambda messages: _assistant_order_response())

    created = client.post("/api/customer-voice/conversations")
    conversation_id = created.json()["conversation_id"]
    client.post(
        f"/api/customer-voice/conversations/{conversation_id}/messages",
        json={"message": "I want a cake for my birthday"},
    )

    response = client.post(
        f"/api/customer-voice/conversations/{conversation_id}/confirm",
        json={
            "customer_confirmed": True,
            "cake_customization": {
                "cake_shape": "triangle",
                "cake_layers": 4,
                "cake_color": "pink",
            },
        },
    )

    assert response.status_code == 422
    assert db.orders.count_documents({}) == 0


def test_customer_voice_persists_candle_selection_separately(client, monkeypatch):
    client, db = client
    monkeypatch.setattr(customer_assistant, "_request_groq", lambda messages: _assistant_order_response())

    created = client.post("/api/customer-voice/conversations")
    conversation_id = created.json()["conversation_id"]
    client.post(
        f"/api/customer-voice/conversations/{conversation_id}/messages",
        json={"message": "I want a cake for my birthday"},
    )
    confirmed = client.post(
        f"/api/customer-voice/conversations/{conversation_id}/confirm",
        json={
            "customer_confirmed": True,
            "cake_customization": {
                "cake_candles": "Birthday candles",
                "cake_topper": "None",
            },
        },
    )

    assert confirmed.status_code == 200
    saved = db.orders.find_one({"_id": ObjectId(confirmed.json()["id"])})
    assert saved["cake_customization"]["cake_candles"] == "Birthday candles"
    assert saved["cake_customization"]["cake_topper"] == "None"


def test_customer_voice_order_links_chat_from_signed_telegram_token(client, monkeypatch):
    import json

    client, db = client
    assistant_response = json.loads(_assistant_order_response())
    assistant_response["order_fields"]["customer_phone"] = "+15551234567"
    monkeypatch.setattr(
        customer_assistant,
        "_request_groq",
        lambda messages: json.dumps(assistant_response),
    )
    token = create_telegram_voice_token(654321)
    headers = {"X-Telegram-Voice-Token": token}

    created = client.post("/api/customer-voice/conversations", headers=headers)
    conversation_id = created.json()["conversation_id"]
    turn = client.post(
        f"/api/customer-voice/conversations/{conversation_id}/messages",
        json={"message": "I want a cake for my birthday"},
        headers=headers,
    )
    assert created.status_code == 201
    assert turn.status_code == 200

    confirmed = client.post(
        f"/api/customer-voice/conversations/{conversation_id}/orders",
        json={"customer_confirmed": True},
        headers=headers,
    )

    assert confirmed.status_code == 200
    customer = db.customers.find_one({"customer_phone": "+15551234567"})
    saved_order = db.orders.find_one({"_id": ObjectId(confirmed.json()["id"])})
    assert customer["telegram_chat_id"] == 654321
    assert saved_order["telegram_chat_id"] == 654321
    dashboard = client.get("/api/orders", headers=owner_headers(client)).json()
    assert dashboard["items"][0]["telegram_registration_status"] == "registered"

    sent = []
    monkeypatch.setattr(
        notifications,
        "send_telegram_message",
        lambda chat_id, text: sent.append((chat_id, text))
        or NotificationResult(status="sent", message="Telegram accepted the message."),
    )
    ready = client.patch(
        f"/api/orders/{confirmed.json()['id']}/status",
        json={"order_status": "ready"},
        headers=owner_headers(client),
    )
    assert ready.status_code == 200
    assert ready.json()["notification"]["status"] == "sent"
    assert sent[0][0] == 654321


def test_customer_voice_rejects_invalid_telegram_voice_token(client):
    client, db = client
    response = client.post(
        "/api/customer-voice/conversations",
        headers={"X-Telegram-Voice-Token": "invalid"},
    )
    assert response.status_code == 401
    assert db.customer_conversations.count_documents({}) == 0


def test_studio_price_estimate_includes_weight_shape_and_custom_design():
    assert estimate_cake_price("Chocolate", "1.5 kg", "Fondant drip", "heart") == {
        "base_price": 1050,
        "shape_addon": 100,
        "custom_design_addon": 150,
        "total_price": 1300,
    }


def test_voice_confirmation_sends_3d_preview_and_survives_telegram_network_error(client, monkeypatch):
    import json

    client, db = client
    assistant_response = json.loads(_assistant_order_response())
    assistant_response["order_fields"]["customer_phone"] = "+15551234567"
    assistant_response["order_fields"]["cake_design"] = "Fondant drip with fresh flowers"
    monkeypatch.setattr(
        customer_assistant,
        "_request_groq",
        lambda messages: json.dumps(assistant_response),
    )
    headers = {"X-Telegram-Voice-Token": create_telegram_voice_token(654321)}
    preview_png = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n3d-preview").decode()
    photo_requests = []

    def fake_send_photo(url, *, data, files, timeout):
        photo_requests.append((url, data, files, timeout))
        return httpx.Response(
            200,
            json={"ok": True, "result": {"photo": [{"file_id": "preview-file-id"}]}},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx, "post", fake_send_photo)

    def create_confirmable_conversation():
        created = client.post("/api/customer-voice/conversations", headers=headers)
        conversation_id = created.json()["conversation_id"]
        turn = client.post(
            f"/api/customer-voice/conversations/{conversation_id}/messages",
            json={"message": "I want a cake for my birthday"},
            headers=headers,
        )
        assert created.status_code == 201
        assert turn.status_code == 200
        return conversation_id

    first_conversation = create_confirmable_conversation()
    confirmed = client.post(
        f"/api/customer-voice/conversations/{first_conversation}/confirm",
        headers=headers,
        json={
            "customer_confirmed": True,
            "estimated_price": 950,
            "cake_shape": "heart",
            "cake_color": "#f4a6b8",
            "cake_preview_png": preview_png,
        },
    )

    assert confirmed.status_code == 200
    order_id = ObjectId(confirmed.json()["id"])
    order = db.orders.find_one({"_id": order_id})
    assert order["estimated_price"] == 950
    assert order["cake_shape"] == "heart"
    assert order["cake_color"] == "#f4a6b8"
    assert order["cake_preview_metadata"]["status"] == "sent"
    assert order["cake_preview_metadata"]["telegram_file_id"] == "preview-file-id"
    assert db.customers.find_one({"customer_phone": "+15551234567"})["telegram_chat_id"] == 654321
    assert photo_requests[0][0].endswith("/sendPhoto")
    assert photo_requests[0][1]["chat_id"] == "654321"
    assert "Order #" + str(order_id) in photo_requests[0][1]["caption"]
    assert "Shape: Heart" in photo_requests[0][1]["caption"]
    assert "Flavor: Chocolate" in photo_requests[0][1]["caption"]
    assert "Weight: 1 kg" in photo_requests[0][1]["caption"]
    assert "Fondant drip with fresh flowers" in photo_requests[0][1]["caption"]
    assert 'Inscription: "Happy birthday!"' in photo_requests[0][1]["caption"]
    assert "Estimated price: ₹950" in photo_requests[0][1]["caption"]
    assert photo_requests[0][2]["photo"][0] == "cake-preview.png"
    assert photo_requests[0][2]["photo"][1] == b"\x89PNG\r\n\x1a\n3d-preview"

    second_conversation = create_confirmable_conversation()

    def fail_send_photo(url, **kwargs):
        raise httpx.ConnectError("Telegram unavailable", request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fail_send_photo)
    failed_preview_order = client.post(
        f"/api/customer-voice/conversations/{second_conversation}/confirm",
        headers=headers,
        json={
            "customer_confirmed": True,
            "estimated_price": 950,
            "cake_shape": "heart",
            "cake_color": "#f4a6b8",
            "cake_preview_png": preview_png,
        },
    )
    assert failed_preview_order.status_code == 200
    assert db.orders.count_documents({}) == 2
    failed_order = db.orders.find_one({"_id": ObjectId(failed_preview_order.json()["id"])})
    assert failed_order["cake_preview_metadata"]["status"] == "failed"


def test_customer_voice_invalid_date_is_not_marked_ready(client, monkeypatch, caplog):
    import json

    client, db = client
    assistant_response = json.loads(_assistant_order_response())
    assistant_response["order_fields"]["required_date"] = "not-a-date"
    monkeypatch.setattr(
        customer_assistant,
        "_request_groq",
        lambda messages: json.dumps(assistant_response),
    )
    conversation_id = client.post("/api/customer-voice/conversations").json()["conversation_id"]

    with caplog.at_level("WARNING"):
        turn = client.post(
            f"/api/customer-voice/conversations/{conversation_id}/messages",
            json={"message": "I want a cake for my birthday"},
        )

    assert turn.status_code == 200
    assert turn.json()["ready_to_confirm"] is False
    assert "required_date" in caplog.text
    assert "date_from_datetime_parsing" in caplog.text
    assert "not-a-date" not in caplog.text

    confirmation = client.post(
        f"/api/customer-voice/conversations/{conversation_id}/orders",
        json={"customer_confirmed": True},
    )
    assert confirmation.status_code == 409
    assert db.orders.count_documents({}) == 0


def test_customer_voice_confirmation_logs_invalid_saved_field_without_values(client, caplog):
    client, db = client
    fields = {
        key: value
        for key, value in ORDER_BODY.items()
        if key not in {"total_price", "customer_confirmed", "call_id"}
    }
    fields["required_date"] = "not-a-date"
    conversation_id = "voice-invalid-date"
    db.customer_conversations.insert_one(
        {
            "_id": conversation_id,
            "channel": "voice",
            "call_id": "voice-invalid-date-call",
            "order_fields": fields,
            "messages": [],
            "state": "ready_to_confirm",
        }
    )

    with caplog.at_level("WARNING"):
        response = client.post(
            f"/api/customer-voice/conversations/{conversation_id}/orders",
            json={"customer_confirmed": True},
        )

    assert response.status_code == 422
    assert response.json()["detail"] == "Some order details need correction. Please update them before confirming."
    assert "required_date" in caplog.text
    assert "date_from_datetime_parsing" in caplog.text
    assert "not-a-date" not in caplog.text
    assert ORDER_BODY["customer_phone"] not in caplog.text
    assert db.orders.count_documents({}) == 0


def test_customer_voice_delivery_requires_an_address_before_confirmation(client, monkeypatch):
    client, db = client
    response = _assistant_order_response()
    import json

    turn_data = json.loads(response)
    turn_data["order_fields"]["pickup_or_delivery"] = "delivery"
    turn_data["order_fields"]["delivery_address"] = ""
    monkeypatch.setattr(customer_assistant, "_request_groq", lambda messages: json.dumps(turn_data))

    conversation_id = client.post("/api/customer-voice/conversations").json()["conversation_id"]
    incomplete = client.post(
        f"/api/customer-voice/conversations/{conversation_id}/messages",
        json={"message": "Please deliver it"},
    )
    assert incomplete.status_code == 200
    assert incomplete.json()["ready_to_confirm"] is False
    blocked = client.post(
        f"/api/customer-voice/conversations/{conversation_id}/orders",
        json={"customer_confirmed": True},
    )
    assert blocked.status_code == 409
    assert db.orders.count_documents({}) == 0

    turn_data["order_fields"]["delivery_address"] = "12 Market Street"
    monkeypatch.setattr(customer_assistant, "_request_groq", lambda messages: json.dumps(turn_data))
    complete = client.post(
        f"/api/customer-voice/conversations/{conversation_id}/messages",
        json={"message": "Deliver to 12 Market Street"},
    )
    assert complete.json()["ready_to_confirm"] is True
    saved = client.post(
        f"/api/customer-voice/conversations/{conversation_id}/orders",
        json={"customer_confirmed": True},
    )
    assert saved.status_code == 200
    assert db.orders.find_one()["delivery_address"] == "12 Market Street"


def test_customer_ai_requires_a_configured_groq_key(client, monkeypatch):
    client, _ = client
    monkeypatch.setattr(
        customer_assistant,
        "setting",
        lambda name, default="": "" if name == "GROQ_API_KEY" else default,
    )
    conversation_id = client.post("/api/customer-voice/conversations").json()["conversation_id"]
    response = client.post(
        f"/api/customer-voice/conversations/{conversation_id}/messages",
        json={"message": "I want a cake"},
    )
    assert response.status_code == 503
    assert "Set GROQ_API_KEY on the backend" in response.json()["detail"]


def test_groq_request_uses_strict_schema_and_preserves_conversation_roles(monkeypatch):
    captured = {}
    settings = {
        "GROQ_API_KEY": "test-groq-key",
        "GROQ_MODEL": "openai/gpt-oss-20b",
    }

    class FakeCompletions:
        def create(self, **kwargs):
            captured.update(kwargs)
            message = type("Message", (), {"content": '{"ok": true}'})()
            choice = type("Choice", (), {"message": message})()
            return type("Response", (), {"choices": [choice]})()

    class FakeClient:
        def __init__(self, *, api_key, timeout):
            captured["api_key"] = api_key
            captured["timeout"] = timeout
            self.chat = type("Chat", (), {"completions": FakeCompletions()})()

        def close(self):
            captured["closed"] = True

    monkeypatch.setattr(customer_assistant, "setting", lambda name, default="": settings.get(name, default))
    monkeypatch.setattr(customer_assistant, "Groq", FakeClient)

    messages = [
        {"role": "system", "content": "Keep the original assistant instructions."},
        {"role": "user", "content": "I want a cake."},
        {"role": "assistant", "content": "What flavour?"},
        {"role": "user", "content": "Chocolate."},
    ]
    result = customer_assistant._request_groq(messages)

    assert result == "{\"ok\": true}"
    assert captured["model"] == "openai/gpt-oss-20b"
    assert captured["messages"] == messages
    response_format = captured["response_format"]
    assert response_format["type"] == "json_schema"
    assert response_format["json_schema"]["name"] == "cakeai_assistant_turn"
    assert response_format["json_schema"]["strict"] is True
    schema = response_format["json_schema"]["schema"]
    assert schema["required"] == ["assistant_text", "order_fields", "ready_to_confirm"]
    assert schema["additionalProperties"] is False
    assert schema["properties"]["order_fields"]["required"] == list(customer_assistant.ORDER_FIELDS)
    assert schema["properties"]["order_fields"]["additionalProperties"] is False
    assert captured["temperature"] == 0.3
    assert captured["max_completion_tokens"] == 900
    assert captured["api_key"] == "test-groq-key"
    assert captured["timeout"] == 30.0
    assert captured["closed"] is True


@pytest.mark.parametrize(
    "content",
    [
        "not valid JSON",
        '{"assistant_text":"Hi","order_fields":{},"ready_to_confirm":false}',
        '{"order_fields":{},"ready_to_confirm":false}',
    ],
)
def test_customer_voice_rejects_malformed_or_incomplete_assistant_responses(
    client, monkeypatch, caplog, content
):
    client, db = client
    monkeypatch.setattr(
        customer_assistant,
        "_request_groq",
        lambda messages: content.replace("not valid JSON", "not valid JSON gsk_test-secret-123456789"),
    )
    conversation_id = client.post("/api/customer-voice/conversations").json()["conversation_id"]

    with caplog.at_level("WARNING"):
        response = client.post(
            f"/api/customer-voice/conversations/{conversation_id}/messages",
            json={"message": "I want a cake"},
        )

    assert response.status_code == 502
    assert response.json()["detail"] == "The AI assistant returned an invalid response. Please try again."
    assert db.customer_conversations.find_one({"_id": conversation_id})["messages"] == []
    assert "gsk_test-secret-123456789" not in caplog.text
    assert content not in caplog.text


def test_groq_provider_error_logs_redacted_details(monkeypatch, caplog):
    settings = {"GROQ_API_KEY": "test-groq-key", "GROQ_MODEL": "openai/gpt-oss-20b"}
    error_payload = {
        "error": {
            "message": "Rejected gsk_test-secret-123456789 for +919876543210 customer@example.com",
            "name": "Sensitive Customer",
            "phone": "+919876543210",
        }
    }
    provider_error = customer_assistant.APIStatusError(
        "Provider request failed",
        response=Response(
            400,
            json=error_payload,
            request=Request("POST", "https://api.groq.com/openai/v1/chat/completions"),
        ),
        body=error_payload,
    )

    class FakeCompletions:
        def create(self, **kwargs):
            raise provider_error

    class FakeClient:
        def __init__(self, *, api_key, timeout):
            self.chat = type("Chat", (), {"completions": FakeCompletions()})()

        def close(self):
            pass

    monkeypatch.setattr(customer_assistant, "setting", lambda name, default="": settings.get(name, default))
    monkeypatch.setattr(customer_assistant, "Groq", FakeClient)

    with caplog.at_level("WARNING"):
        with pytest.raises(HTTPException) as raised:
            customer_assistant._request_groq([{"role": "user", "content": "Help with an order."}])

    assert raised.value.status_code == 502
    assert "gsk_test-secret-123456789" not in caplog.text
    assert "+919876543210" not in caplog.text
    assert "customer@example.com" not in caplog.text
    assert "Sensitive Customer" not in caplog.text


def test_telegram_start_shows_chat_and_configured_voice_menu(client, monkeypatch):
    client, _ = client
    monkeypatch.setenv("CUSTOMER_VOICE_FRONTEND_URL", "https://cakes.example/voice")
    messages = []
    monkeypatch.setattr(
        telegram_routes,
        "send_telegram_message",
        lambda chat_id, text, reply_markup=None: messages.append((chat_id, text, reply_markup))
        or NotificationResult(status="sent", message="Telegram accepted the message."),
    )

    response = client.post(
        "/api/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": TELEGRAM_WEBHOOK_SECRET},
        json={
            "update_id": 25,
            "message": {
                "text": "/start",
                "chat": {"id": 123456, "type": "private"},
            },
        },
    )

    assert response.status_code == 200
    assert response.json()["voice_link_configured"] is True
    assert "https://cakes.example/voice" in messages[0][1]
    buttons = messages[0][2]["inline_keyboard"]
    voice_link = buttons[0][0]["url"]
    assert urlparse(voice_link).netloc == "cakes.example"
    assert urlparse(voice_link).path == "/voice"
    voice_token = parse_qs(urlparse(voice_link).query)["tg_token"][0]
    assert decode_telegram_voice_token(voice_token) == 123456
    assert buttons[0][0]["text"] == "Start your cake order"
    assert buttons[1] == [
        {"text": "AI Chat Assistance", "url": "https://t.me/cakeai_test_bot?start=chat"}
    ]


@pytest.mark.parametrize(
    "voice_url",
    [None, "http://cakes.example", "https://127.0.0.1:5174", "https://localhost:5174"],
)
def test_telegram_start_reports_unavailable_customer_website_url(client, monkeypatch, voice_url):
    client, _ = client
    if voice_url is None:
        monkeypatch.delenv("CUSTOMER_VOICE_FRONTEND_URL", raising=False)
    else:
        monkeypatch.setenv("CUSTOMER_VOICE_FRONTEND_URL", voice_url)
    messages = []
    monkeypatch.setattr(
        telegram_routes,
        "send_telegram_message",
        lambda chat_id, text, reply_markup=None: messages.append((chat_id, text, reply_markup))
        or NotificationResult(status="sent", message="Telegram accepted the message."),
    )

    response = client.post(
        "/api/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": TELEGRAM_WEBHOOK_SECRET},
        json={
            "update_id": 251,
            "message": {
                "text": "/start",
                "chat": {"id": 123456, "type": "private"},
            },
        },
    )

    assert response.status_code == 200
    assert response.json()["voice_link_configured"] is False
    assert "website is not configured" in messages[0][1]
    assert all(
        button["text"] != "Start your cake order"
        for row in messages[0][2]["inline_keyboard"]
        for button in row
    )


def test_telegram_ai_chat_saves_order_after_explicit_confirmation(client, monkeypatch):
    client, db = client
    monkeypatch.setattr(customer_assistant, "_request_groq", lambda messages: _assistant_order_response())
    replies = []
    monkeypatch.setattr(
        telegram_routes,
        "send_telegram_message",
        lambda chat_id, text, reply_markup=None: replies.append((chat_id, text))
        or NotificationResult(status="sent", message="Telegram accepted the message."),
    )
    headers = {"X-Telegram-Bot-Api-Secret-Token": TELEGRAM_WEBHOOK_SECRET}

    started = client.post(
        "/api/telegram/webhook",
        headers=headers,
        json={
            "update_id": 26,
            "message": {"text": "/start chat", "chat": {"id": 123456, "type": "private"}},
        },
    )
    turn = client.post(
        "/api/telegram/webhook",
        headers=headers,
        json={
            "update_id": 27,
            "message": {"text": "A chocolate birthday cake, please", "chat": {"id": 123456, "type": "private"}},
        },
    )
    assert started.status_code == turn.status_code == 200
    assert db.orders.count_documents({}) == 0

    confirmed = client.post(
        "/api/telegram/webhook",
        headers=headers,
        json={
            "update_id": 28,
            "message": {"text": "Yes, I confirm.", "chat": {"id": 123456, "type": "private"}},
        },
    )
    assert confirmed.status_code == 200
    assert db.orders.count_documents({}) == 1
    assert "confirmed and sent to the bakery" in replies[-1][1]
    repeated_confirmation = client.post(
        "/api/telegram/webhook",
        headers=headers,
        json={
            "update_id": 29,
            "message": {"text": "Yes, I confirm.", "chat": {"id": 123456, "type": "private"}},
        },
    )
    assert repeated_confirmation.status_code == 200
    assert "already submitted" in replies[-1][1]
    assert db.orders.count_documents({}) == 1
    saved_order = db.orders.find_one()
    customer = db.customers.find_one({"customer_phone": ORDER_BODY["customer_phone"]})
    assert saved_order["call_id"].startswith("telegram-")
    assert saved_order["telegram_chat_id"] == 123456
    assert customer["customer_phone"] == ORDER_BODY["customer_phone"]
    assert customer["telegram_chat_id"] == 123456
    assert customer["telegram_registered_at"]
    dashboard = client.get("/api/orders", headers=owner_headers(client)).json()
    assert dashboard["total"] == 1
    assert dashboard["items"][0]["telegram_registration_status"] == "registered"

    ready_messages = []
    monkeypatch.setattr(
        notifications,
        "send_telegram_message",
        lambda chat_id, text: ready_messages.append((chat_id, text))
        or NotificationResult(status="sent", message="Telegram accepted the message."),
    )
    ready = client.patch(
        f"/api/orders/{str(saved_order['_id'])}/status",
        json={"order_status": "ready"},
        headers=owner_headers(client),
    )
    assert ready.status_code == 200
    assert ready.json()["notification"]["status"] == "sent"
    assert ready_messages[0][0] == 123456


def test_rejects_unconfirmed_order(client):
    client, db = client
    body = {**ORDER_BODY, "customer_confirmed": False}
    response = client.post(
        "/api/orders",
        json=body,
        headers={"X-Vapi-Secret": VAPI_SECRET},
    )
    assert response.status_code == 422
    assert client.get("/api/orders", headers=owner_headers(client)).json()["total"] == 0


def test_vapi_order_requires_shared_secret(client):
    client, _ = client
    response = client.post("/api/orders", json=ORDER_BODY)
    assert response.status_code == 401


def test_vapi_order_rejects_incorrect_shared_secret(client):
    client, _ = client
    response = client.post(
        "/api/orders",
        json=ORDER_BODY,
        headers={"X-Vapi-Secret": "incorrect-secret-value"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid Vapi webhook credential."


def test_owner_endpoints_require_login(client):
    client, _ = client
    response = client.get("/api/orders")
    assert response.status_code == 401


def test_health_reports_database_connection(client, monkeypatch):
    client, _ = client
    monkeypatch.setattr(health, "ping_database", lambda: None)
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["database"] == "connected"
    assert response.json()["notifications"]["configured"] is True
    assert response.json()["notifications"]["webhook_configured"] is True


def test_health_reports_database_unavailable(client, monkeypatch):
    client, _ = client
    def fail_ping():
        raise RuntimeError("database is offline")

    monkeypatch.setattr(health, "ping_database", fail_ping)
    response = client.get("/api/health")
    assert response.status_code == 503
    assert "MongoDB is unavailable" in response.json()["detail"]


def test_duplicate_call_submission_returns_conflict_without_duplicate(client):
    client, _ = client
    headers = {"X-Vapi-Secret": VAPI_SECRET}
    first = client.post("/api/orders", json=ORDER_BODY, headers=headers)
    duplicate = client.post("/api/orders", json=ORDER_BODY, headers=headers)
    assert first.status_code == 201
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["existing_order_id"] == first.json()["id"]
    assert client.get("/api/orders", headers=owner_headers(client)).json()["total"] == 1


def test_owner_can_update_order_status(client):
    client, _ = client
    created = client.post(
        "/api/orders",
        json=ORDER_BODY,
        headers={"X-Vapi-Secret": VAPI_SECRET},
    )
    response = client.patch(
        f"/api/orders/{created.json()['id']}/status",
        json={"order_status": "preparing"},
        headers=owner_headers(client),
    )
    assert response.status_code == 200
    assert response.json()["order"]["order_status"] == "preparing"
    assert response.json()["notification"]["status"] == "not_applicable"


def test_ready_status_is_saved_without_customer_telegram_registration(client):
    client, _ = client
    created = client.post(
        "/api/orders",
        json=ORDER_BODY,
        headers={"X-Vapi-Secret": VAPI_SECRET},
    )
    response = client.patch(
        f"/api/orders/{created.json()['id']}/status",
        json={"order_status": "ready"},
        headers=owner_headers(client),
    )
    assert response.status_code == 200
    assert response.json()["order"]["order_status"] == "ready"
    assert response.json()["notification"]["status"] == "unregistered"
    assert "has not started" in response.json()["notification"]["message"]


def test_telegram_webhook_requires_secret(client):
    client, _ = client
    response = client.post("/api/telegram/webhook", json={"update_id": 1})
    assert response.status_code == 401


def test_customer_registers_using_order_specific_start_link(client, monkeypatch):
    client, db = client
    created = client.post(
        "/api/orders",
        json=ORDER_BODY,
        headers={"X-Vapi-Secret": VAPI_SECRET},
    )
    link_response = client.post(
        f"/api/orders/{created.json()['id']}/telegram-registration-link",
        headers=owner_headers(client),
    )
    assert link_response.status_code == 200
    link = link_response.json()["registration_url"]
    assert urlparse(link).netloc == "t.me"
    assert urlparse(link).path == "/cakeai_test_bot"
    token = parse_qs(urlparse(link).query)["start"][0]
    replies = []
    monkeypatch.setattr(
        telegram_routes,
        "send_telegram_message",
        lambda chat_id, text: replies.append((chat_id, text))
        or NotificationResult(status="sent", message="Telegram accepted the message."),
    )
    webhook = client.post(
        "/api/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": TELEGRAM_WEBHOOK_SECRET},
        json={
            "update_id": 11,
            "message": {
                "text": f"/start {token}",
                "chat": {"id": 123456, "type": "private"},
                "from": {"id": 123456, "first_name": "Asha"},
            },
        },
    )
    assert webhook.status_code == 200
    assert replies == [
        (
            123456,
            "CakeAI notifications activated successfully! You will receive your cake order updates here.",
        )
    ]
    customer = db.customers.find_one({"customer_phone": ORDER_BODY["customer_phone"]})
    assert customer["telegram_chat_id"] == 123456
    assert customer["telegram_registered_at"]
    refreshed = client.get(
        f"/api/orders/{created.json()['id']}",
        headers=owner_headers(client),
    )
    assert refreshed.status_code == 200
    assert refreshed.json()["telegram_registration_status"] == "registered"
    assert client.get(
        "/api/orders",
        headers=owner_headers(client),
    ).json()["items"][0]["telegram_registration_status"] == "registered"


def test_telegram_registration_rejects_invalid_token(client, monkeypatch):
    client, db = client
    replies = []
    monkeypatch.setattr(
        telegram_routes,
        "send_telegram_message",
        lambda chat_id, text: replies.append((chat_id, text))
        or NotificationResult(status="sent", message="Telegram accepted the message."),
    )

    response = client.post(
        "/api/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": TELEGRAM_WEBHOOK_SECRET},
        json={
            "update_id": 12,
            "message": {
                "text": "/start invalid-registration-token",
                "chat": {"id": 123456, "type": "private"},
            },
        },
    )

    assert response.status_code == 200
    assert replies[0][0] == 123456
    assert "invalid or expired" in replies[0][1]
    assert db.customers.count_documents({"telegram_chat_id": 123456}) == 0


def test_telegram_registration_rejects_expired_token(client, monkeypatch):
    client, db = client
    created = client.post(
        "/api/orders",
        json=ORDER_BODY,
        headers={"X-Vapi-Secret": VAPI_SECRET},
    )
    link_response = client.post(
        f"/api/orders/{created.json()['id']}/telegram-registration-link",
        headers=owner_headers(client),
    )
    token = parse_qs(urlparse(link_response.json()["registration_url"]).query)["start"][0]
    db.telegram_registrations.update_one(
        {"order_id": ObjectId(created.json()["id"])},
        {"$set": {"expires_at": datetime.now(timezone.utc) - timedelta(seconds=1)}},
    )
    replies = []
    monkeypatch.setattr(
        telegram_routes,
        "send_telegram_message",
        lambda chat_id, text: replies.append((chat_id, text))
        or NotificationResult(status="sent", message="Telegram accepted the message."),
    )

    response = client.post(
        "/api/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": TELEGRAM_WEBHOOK_SECRET},
        json={
            "update_id": 13,
            "message": {
                "text": f"/start {token}",
                "chat": {"id": 123456, "type": "private"},
            },
        },
    )

    assert response.status_code == 200
    assert replies[0][0] == 123456
    assert "invalid or expired" in replies[0][1]
    assert db.customers.find_one({"customer_phone": ORDER_BODY["customer_phone"]}).get("telegram_chat_id") is None


def test_duplicate_telegram_start_is_idempotent(client, monkeypatch):
    client, db = client
    created = client.post(
        "/api/orders",
        json=ORDER_BODY,
        headers={"X-Vapi-Secret": VAPI_SECRET},
    )
    link_response = client.post(
        f"/api/orders/{created.json()['id']}/telegram-registration-link",
        headers=owner_headers(client),
    )
    token = parse_qs(urlparse(link_response.json()["registration_url"]).query)["start"][0]
    replies = []
    monkeypatch.setattr(
        telegram_routes,
        "send_telegram_message",
        lambda chat_id, text: replies.append((chat_id, text))
        or NotificationResult(status="sent", message="Telegram accepted the message."),
    )
    update = {
        "message": {
            "text": f"/start {token}",
            "chat": {"id": 123456, "type": "private"},
        },
    }

    first = client.post(
        "/api/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": TELEGRAM_WEBHOOK_SECRET},
        json={"update_id": 14, **update},
    )
    duplicate = client.post(
        "/api/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": TELEGRAM_WEBHOOK_SECRET},
        json={"update_id": 15, **update},
    )

    assert first.status_code == duplicate.status_code == 200
    assert len(replies) == 2
    assert replies[0] == replies[1] == (
        123456,
        "CakeAI notifications activated successfully! You will receive your cake order updates here.",
    )
    assert db.customers.count_documents({"telegram_chat_id": 123456}) == 1
    assert db.telegram_registrations.count_documents({"used_at": {"$exists": True}}) == 1


def test_ready_order_sends_mock_telegram_message_once(client, monkeypatch):
    client, db = client
    created = client.post(
        "/api/orders",
        json=ORDER_BODY,
        headers={"X-Vapi-Secret": VAPI_SECRET},
    )
    db.customers.update_one(
        {"customer_phone": ORDER_BODY["customer_phone"]},
        {"$set": {"telegram_chat_id": 123456}},
    )
    sent = []

    def fake_send(order, customers):
        sent.append(customers.find_one({"customer_phone": order["customer_phone"]})["telegram_chat_id"])
        return NotificationResult(
            status="sent",
            message="Telegram accepted the message.",
            sent_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc),
        )

    monkeypatch.setattr(order_routes, "send_order_ready_notification", fake_send)
    response = client.patch(
        f"/api/orders/{created.json()['id']}/status",
        json={"order_status": "ready"},
        headers=owner_headers(client),
    )
    repeated = client.patch(
        f"/api/orders/{created.json()['id']}/status",
        json={"order_status": "ready"},
        headers=owner_headers(client),
    )
    assert response.status_code == 200
    assert response.json()["notification"]["status"] == "sent"
    assert response.json()["order"]["telegram_notification_sent_at"]
    assert repeated.json()["notification"]["status"] == "sent"
    assert len(sent) == 1


def test_telegram_api_success_and_failed_delivery_are_mocked(client, monkeypatch):
    client, _ = client
    class FakeResponse:
        def __init__(self, payload, status_code=200):
            self.payload = payload
            self.status_code = status_code

        def raise_for_status(self):
            if self.status_code >= 400:
                import httpx

                raise httpx.HTTPStatusError("provider error", request=None, response=self)

        def json(self):
            return self.payload

    calls = []

    def fake_post(url, *, json, timeout):
        calls.append((url, json, timeout))
        return FakeResponse({"ok": True, "result": {"message_id": 777}})

    monkeypatch.setattr(notifications.httpx, "post", fake_post)
    sent = notifications.send_telegram_message(123456, "Cake is ready")
    assert sent.status == "sent"
    assert sent.sent_at is not None
    assert calls[0][1] == {"chat_id": 123456, "text": "Cake is ready"}
    assert "test-bot-token" in calls[0][0]

    monkeypatch.setattr(
        notifications.httpx,
        "post",
        lambda *args, **kwargs: FakeResponse({"ok": False, "error_code": 403, "description": "blocked"}),
    )
    failed = notifications.send_telegram_message(123456, "Cake is ready")
    assert failed.status == "failed"
    assert failed.error == "Telegram API error 403"


def test_failed_ready_notification_can_be_retried_after_registration(client, monkeypatch):
    client, db = client
    created = client.post(
        "/api/orders",
        json=ORDER_BODY,
        headers={"X-Vapi-Secret": VAPI_SECRET},
    )
    db.customers.update_one(
        {"customer_phone": ORDER_BODY["customer_phone"]},
        {"$set": {"telegram_chat_id": 123456}},
    )
    monkeypatch.setattr(
        order_routes,
        "send_order_ready_notification",
        lambda order, customers: NotificationResult(
            status="failed",
            message="Telegram did not confirm the message.",
            error="Telegram API error 403",
        ),
    )
    ready = client.patch(
        f"/api/orders/{created.json()['id']}/status",
        json={"order_status": "ready"},
        headers=owner_headers(client),
    )
    assert ready.json()["notification"]["status"] == "failed"
    monkeypatch.setattr(
        order_routes,
        "send_order_ready_notification",
        lambda order, customers: NotificationResult(
            status="sent",
            message="Telegram accepted the message.",
        ),
    )
    retry = client.post(
        f"/api/orders/{created.json()['id']}/telegram-notification/retry",
        headers=owner_headers(client),
    )
    duplicate = client.post(
        f"/api/orders/{created.json()['id']}/telegram-notification/retry",
        headers=owner_headers(client),
    )
    assert retry.status_code == 200
    assert retry.json()["notification"]["status"] == "sent"
    assert duplicate.status_code == 409
