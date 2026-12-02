from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pymongo.collection import Collection

from app.auth import require_owner
from app.database import get_orders_collection
from app.services.ml_features import (
    DATA_PATH,
    predict_occasion,
    predict_reorder_probability,
    recommend_cakes,
)

router = APIRouter(prefix="/api/ml", tags=["machine learning"])


class RecommendationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    flavor: str | None = Field(default=None, max_length=50)
    occasion: str | None = Field(default=None, max_length=50)
    max_budget: float | None = Field(default=None, ge=0, le=1_000_000)
    customer_id: str | None = Field(default=None, max_length=100)


class OccasionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cake_message: str = Field(min_length=1, max_length=200)

    @field_validator("cake_message")
    @classmethod
    def require_message(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("cake_message cannot be blank.")
        return value


def _date_value(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _anniversary_in_window(order_date: date, today: date) -> date | None:
    try:
        anniversary = order_date.replace(year=today.year)
    except ValueError:
        anniversary = date(today.year, 2, 28)
    if anniversary < today:
        try:
            anniversary = order_date.replace(year=today.year + 1)
        except ValueError:
            anniversary = date(today.year + 1, 2, 28)
    return anniversary if today <= anniversary <= today + timedelta(days=2) else None


def _live_customer_orders(collection: Collection) -> list[dict[str, Any]]:
    documents = list(collection.find({}, {
        "customer_name": 1,
        "customer_phone": 1,
        "cake_type": 1,
        "cake_flavour": 1,
        "cake_weight": 1,
        "cake_message": 1,
        "occasion": 1,
        "total_price": 1,
        "estimated_price": 1,
        "created_at": 1,
    }))
    normalized = []
    for order in documents:
        order_date = _date_value(order.get("created_at"))
        if order_date is None:
            continue
        phone = str(order.get("customer_phone", ""))
        normalized.append(
            {
                "customer_id": phone or str(order.get("customer_name", "unknown")).casefold(),
                "customer_name": str(order.get("customer_name", "Customer")),
                "phone_or_email": phone,
                "cake_name": str(order.get("cake_type", "Cake")),
                "flavor": str(order.get("cake_flavour", "Vanilla")),
                "weight_kg": _weight(order.get("cake_weight")),
                "price_inr": float(order.get("total_price") or order.get("estimated_price") or 800),
                "occasion": str(order.get("occasion", "Celebration")),
                "cake_message": str(order.get("cake_message", "")),
                "order_date": order_date.isoformat(),
                "past_orders_count": 0,
                "rating": 4,
            }
        )
    return normalized


def _weight(value: Any) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.lower().replace("kg", "").strip())
        except ValueError:
            pass
    return 1.0


def _demo_orders() -> list[dict[str, Any]]:
    import pandas as pd

    if not DATA_PATH.is_file():
        return []
    return pd.read_csv(DATA_PATH).to_dict(orient="records")


def _build_reminders(collection: Collection) -> list[dict[str, Any]]:
    live_orders = _live_customer_orders(collection)
    orders = live_orders
    if not orders:
        orders = _demo_orders()
    if not orders:
        return []

    today = date.today()
    grouped: dict[str, list[dict[str, Any]]] = {}
    for order in orders:
        grouped.setdefault(str(order["customer_id"]), []).append(order)

    reminders = []
    for customer_id, customer_orders in grouped.items():
        customer_orders.sort(key=lambda order: str(order["order_date"]))
        due_orders = []
        for index, order in enumerate(customer_orders):
            order_date = _date_value(order.get("order_date"))
            if order_date is None:
                continue
            reminder_date = _anniversary_in_window(order_date, today)
            if reminder_date is not None:
                due_orders.append((index, order, order_date, reminder_date))

        seen_reminder_dates: set[str] = set()
        for index, order, order_date, reminder_date in reversed(due_orders):
            reminder_date_text = reminder_date.isoformat()
            if reminder_date_text in seen_reminder_dates:
                continue
            seen_reminder_dates.add(reminder_date_text)
            previous_order_date = (
                _date_value(customer_orders[index - 1].get("order_date"))
                if index > 0
                else None
            )
            calculated_days_since = (
                max(1, (order_date - previous_order_date).days)
                if previous_order_date is not None
                else max(0, (today - order_date).days)
            )
            days_since = int(order.get("days_since_last_order", calculated_days_since))
            past_orders_count = int(order.get("past_orders_count", index))
            try:
                price = float(order.get("price_inr", 800))
                rating = float(order.get("rating", 4))
                occasion, confidence = predict_occasion(str(order.get("cake_message", "")))
                reorder_probability = predict_reorder_probability(
                    {
                        "past_orders_count": past_orders_count,
                        "days_since_last_order": days_since,
                        "price_inr": price,
                        "rating": rating,
                    }
                )
                recommendations = recommend_cakes(
                    flavor=str(order.get("flavor", "")),
                    occasion=occasion,
                    customer_id=customer_id,
                    top_k=1,
                )
            except (FileNotFoundError, ValueError) as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=f"ML models are unavailable: {exc}",
                ) from exc

            customer_name = str(order.get("customer_name", "Customer"))
            recommended_cake = recommendations[0] if recommendations else None
            cake_name = recommended_cake["cake_name"] if recommended_cake else "a celebration cake"
            message = (
                f"Hi {customer_name}, {occasion.lower()} is coming up! "
                f"Celebrate with our {cake_name}. Reply to place your order."
            )
            reminders.append(
                {
                    "customer_id": customer_id,
                    "customer_name": customer_name,
                    "phone_or_email": str(order.get("phone_or_email", "")),
                    "past_cake_message": str(order.get("cake_message", "")),
                    "predicted_occasion": occasion,
                    "occasion_confidence": round(confidence, 4),
                    "reorder_probability": round(reorder_probability, 4),
                    "top_recommended_cake": recommended_cake,
                    "reminder_message": message,
                    "reminder_date": reminder_date_text,
                    "order_date": order_date.isoformat(),
                    "data_source": "live" if live_orders else "demo",
                }
            )
    return reminders


@router.post("/recommend")
def get_recommendations(request: RecommendationRequest) -> dict[str, Any]:
    try:
        cakes = recommend_cakes(
            flavor=request.flavor,
            occasion=request.occasion,
            max_budget=request.max_budget,
            customer_id=request.customer_id,
            top_k=3,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    return {"recommendations": cakes}


@router.post("/predict-occasion")
def classify_occasion(request: OccasionRequest) -> dict[str, Any]:
    try:
        occasion, confidence = predict_occasion(request.cake_message.strip())
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    return {"predicted_occasion": occasion, "confidence": round(confidence, 4)}


@router.get("/upcoming-reminders")
def upcoming_reminders(
    _: Annotated[str, Depends(require_owner)],
    collection: Annotated[Collection, Depends(get_orders_collection)],
) -> dict[str, Any]:
    return {"reminders": _build_reminders(collection)}


@router.post("/send-reminders")
def send_reminders_demo(
    _: Annotated[str, Depends(require_owner)],
    collection: Annotated[Collection, Depends(get_orders_collection)],
) -> dict[str, Any]:
    reminders = _build_reminders(collection)
    return {
        "status": "simulated",
        "sent_count": len(reminders),
        "message": f"Demo dispatch complete for {len(reminders)} reminder(s). No messages were sent.",
    }
