import re
from datetime import date, datetime, time
from decimal import Decimal
from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator


class OrderStatus(str, Enum):
    NEW = "new"
    PREPARING = "preparing"
    READY = "ready"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class OrderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_name: Annotated[str, Field(min_length=1, max_length=100)]
    customer_phone: Annotated[str, Field(min_length=8, max_length=25)]
    cake_type: Annotated[str, Field(min_length=1, max_length=100)]
    cake_flavour: Annotated[str, Field(min_length=1, max_length=100)]
    cake_weight: Annotated[str, Field(min_length=1, max_length=40)]
    cake_design: Annotated[str, Field(min_length=1, max_length=500)]
    cake_message: Annotated[str, Field(max_length=200)] = ""
    occasion: Annotated[str, Field(min_length=1, max_length=100)]
    pickup_or_delivery: str
    required_date: date
    required_time: time
    delivery_address: Annotated[str, Field(max_length=500)] = ""
    special_instructions: Annotated[str, Field(max_length=1000)] = ""
    total_price: Decimal | None = None
    customer_confirmed: StrictBool
    call_id: Annotated[str, Field(min_length=1, max_length=128)]

    @field_validator(
        "customer_name",
        "cake_type",
        "cake_flavour",
        "cake_weight",
        "cake_design",
        "occasion",
        "cake_message",
        "delivery_address",
        "special_instructions",
        "call_id",
    )
    @classmethod
    def trim_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("customer_phone")
    @classmethod
    def normalize_phone(cls, value: str) -> str:
        value = re.sub(r"[\s()-]", "", value.strip())
        if not re.fullmatch(r"\+?[0-9]{8,15}", value):
            raise ValueError("Provide a valid phone number with 8 to 15 digits.")
        return value

    @field_validator("pickup_or_delivery")
    @classmethod
    def validate_fulfilment(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in {"pickup", "delivery"}:
            raise ValueError("pickup_or_delivery must be 'pickup' or 'delivery'.")
        return value

    @model_validator(mode="after")
    def validate_order(self) -> "OrderCreate":
        if not self.customer_name:
            raise ValueError("customer_name cannot be blank.")
        if not self.customer_confirmed:
            raise ValueError("The customer must confirm before an order can be saved.")
        if self.pickup_or_delivery == "delivery" and not self.delivery_address:
            raise ValueError("delivery_address is required for delivery orders.")
        return self


class OrderStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_status: OrderStatus


class DemoPaymentResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payment_reference: Annotated[str, Field(min_length=1, max_length=100)]
    outcome: Literal["success", "failed"]


class OwnerLogin(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: Annotated[str, Field(min_length=1, max_length=100)]
    password: Annotated[str, Field(min_length=1, max_length=256)]


class NotificationResult(BaseModel):
    status: str
    message: str
    sent_at: datetime | None = None
    error: str | None = None


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class TelegramChat(BaseModel):
    id: int = Field(gt=0)
    type: str


class TelegramMessage(BaseModel):
    text: Annotated[str, Field(max_length=4096)] | None = None
    chat: TelegramChat


class TelegramUpdate(BaseModel):
    update_id: int = Field(ge=0)
    message: TelegramMessage | None = None


class CustomerConversationMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: Annotated[str, Field(min_length=1, max_length=2000)]

    @field_validator("message")
    @classmethod
    def trim_message(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("message cannot be blank.")
        return value


class CakeOrderDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_name: Annotated[str | None, Field(max_length=100)] = None
    customer_phone: Annotated[str | None, Field(max_length=25)] = None
    cake_type: Annotated[str | None, Field(max_length=100)] = None
    cake_flavour: Annotated[str | None, Field(max_length=100)] = None
    cake_weight: Annotated[str | None, Field(max_length=40)] = None
    cake_design: Annotated[str | None, Field(max_length=500)] = None
    cake_message: Annotated[str | None, Field(max_length=200)] = None
    occasion: Annotated[str | None, Field(max_length=100)] = None
    pickup_or_delivery: Annotated[str | None, Field(max_length=20)] = None
    required_date: Annotated[str | None, Field(max_length=10)] = None
    required_time: Annotated[str | None, Field(max_length=8)] = None
    delivery_address: Annotated[str | None, Field(max_length=500)] = None
    special_instructions: Annotated[str | None, Field(max_length=1000)] = None


class CakeCustomization(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cake_template_id: Annotated[str | None, Field(max_length=100)] = None
    cake_template_name: Annotated[str | None, Field(max_length=100)] = None
    cake_shape: Literal["round", "square", "heart"] | None = None
    cake_layers: Annotated[int | None, Field(ge=1, le=3)] = None
    cake_weight: Annotated[str | None, Field(max_length=40)] = None
    cake_flavour: Annotated[str | None, Field(max_length=100)] = None
    cake_cream: Annotated[str | None, Field(max_length=80)] = None
    cake_color: Annotated[str | None, Field(pattern=r"^#[0-9A-Fa-f]{6}$")] = None
    cake_filling: Annotated[str | None, Field(max_length=80)] = None
    cake_toppings: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(default_factory=list, max_length=24)
    cake_decorations: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(default_factory=list, max_length=24)
    cake_candles: Annotated[str | None, Field(max_length=100)] = None
    cake_topper: Annotated[str | None, Field(max_length=100)] = None
    cake_topper_text: Annotated[str | None, Field(max_length=24)] = None
    cake_inscription: Annotated[str | None, Field(max_length=200)] = None
    cake_piping_style: Annotated[str | None, Field(max_length=40)] = None

    @field_validator(
        "cake_template_id",
        "cake_template_name",
        "cake_weight",
        "cake_flavour",
        "cake_cream",
        "cake_filling",
        "cake_candles",
        "cake_topper",
        "cake_topper_text",
        "cake_inscription",
        "cake_piping_style",
    )
    @classmethod
    def trim_customization_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("cake_toppings", "cake_decorations")
    @classmethod
    def trim_customization_items(cls, values: list[str]) -> list[str]:
        trimmed = [value.strip() for value in values]
        if any(not value for value in trimmed):
            raise ValueError("Customization list items cannot be blank.")
        return trimmed


class AssistantTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assistant_text: Annotated[str, Field(min_length=1, max_length=2000)]
    order_fields: CakeOrderDraft
    ready_to_confirm: StrictBool

    @field_validator("assistant_text")
    @classmethod
    def trim_assistant_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("assistant_text cannot be blank.")
        return value


class CustomerOrderConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_confirmed: StrictBool
    estimated_price: Annotated[int | None, Field(ge=0, le=1_000_000)] = None
    cake_shape: Literal["round", "square", "heart"] | None = None
    cake_color: Annotated[str | None, Field(pattern=r"^#[0-9A-Fa-f]{6}$")] = None
    cake_preview_png: Annotated[str | None, Field(max_length=5_600_000)] = None
    cake_customization: CakeCustomization | None = None

    @model_validator(mode="after")
    def require_confirmation(self) -> "CustomerOrderConfirmation":
        if not self.customer_confirmed:
            raise ValueError("The customer must confirm before an order can be saved.")
        return self


def order_request_schema() -> dict:
    return OrderCreate.model_json_schema()
