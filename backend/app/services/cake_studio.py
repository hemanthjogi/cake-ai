import sys
from datetime import datetime, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import ModuleType
from typing import Any, Protocol, TypedDict, cast

from pymongo.collection import Collection

STUDIO_BACKEND_DIRECTORY = Path(__file__).resolve().parents[3] / "cake-3d-studio" / "backend"


class PriceBreakdown(TypedDict):
    base_price: int
    shape_addon: int
    custom_design_addon: int
    total_price: int


class PreviewResult(TypedDict, total=False):
    status: str
    sent_at: datetime
    file_id: str | None
    error: str


class PricingModule(Protocol):
    def estimate_cake_price(self, flavor: str, weight: str, design: str, shape: str) -> PriceBreakdown: ...


class PreviewModule(Protocol):
    def build_preview_caption(self, order_id: str, order: dict[str, Any]) -> str: ...

    def send_telegram_preview(
        self,
        chat_id: int,
        image_data_url: str,
        caption: str,
        bot_token: str,
    ) -> PreviewResult: ...


def _load_studio_module(name: str) -> ModuleType:
    module_name = f"_cake_3d_studio_{name}"
    module_path = STUDIO_BACKEND_DIRECTORY / f"{name}.py"
    if module_name in sys.modules:
        return sys.modules[module_name]
    spec = spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load Cake 3D Studio helper: {name}")
    module = module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_pricing = cast(PricingModule, _load_studio_module("pricing"))
_preview = cast(PreviewModule, _load_studio_module("preview_sender"))


def estimate_cake_price(flavor: str, weight: str, design: str, shape: str) -> PriceBreakdown:
    return _pricing.estimate_cake_price(flavor, weight, design, shape)


def send_cake_preview_after_confirmation(
    orders: Collection,
    order: dict[str, Any],
    image_data_url: str,
    bot_token: str,
) -> None:
    order_id = str(order["_id"])
    caption = _preview.build_preview_caption(order_id, order)
    result = _preview.send_telegram_preview(
        order["telegram_chat_id"],
        image_data_url,
        caption,
        bot_token,
    )
    now = datetime.now(timezone.utc)
    metadata: dict[str, Any] = {
        "status": result["status"],
        "mime_type": "image/png",
        "updated_at": now,
    }
    if result.get("sent_at") is not None:
        metadata["sent_at"] = result["sent_at"]
    if result.get("file_id"):
        metadata["telegram_file_id"] = result["file_id"]
    if result.get("error"):
        metadata["error"] = result["error"]
    orders.update_one(
        {"_id": order["_id"]},
        {"$set": {"cake_preview_metadata": metadata, "updated_at": now}},
    )
