"""HappyFox Neironych Primary routing; wallet prices remain product-owned."""
from __future__ import annotations

import json
import os
import time
from typing import Any

from happyfox_neironych import (
    ACTIVE_MODELS,
    IMAGE_MODELS,
    MODELS,
    TEXT_MODELS,
    VIDEO_MODELS,
    Client,
    ContractError,
    ProviderError,
)

SETTING_KEY = "neironych_provider"
DEFAULT_TEXT_MODEL = "glm-5.3-flash"

# Explicit legacy product -> Neironych model routes. Models without a matching
# partner contract deliberately remain on their existing provider.
MEDIA_ALIASES = {
    # Images
    "banana_2": "nano-banana-2",
    "banana_pro": "nano-banana-pro",
    "nanobanana": "nano-banana-pro",
    "flux_pro": "gpt-image-2.5-sunburst",
    "nano-banana-2-lite": "nano-banana-2-lite",
    "seedream_5_pro": "seedream-5.0-pro",
    "seedream_edit": "seedream-5.5",
    "seedream_5_flash": "seedream-5.0-flash",
    "seedream_5_5": "seedream-5.5",
    "gpt_image_2": "gpt-image-2",
    "gpt_image_2_5_flare": "gpt-image-2.5-flare",
    "gpt_image_2_6_flare": "gpt-image-2.6-flare",
    "gpt_image_2_6_sunburst": "gpt-image-2.6-sunburst",
    # Video
    "grok_imagine_v15": "grok-imagine-video-1.5",
    "gemini_omni": "gemini-omni-1.2-flash",
    "gemini_omni_video": "gemini-omni-1.2-flash",
    "kling_4": "kling-4.0",
    "minimax_h3": "minimax-h3",
    "seedance_2": "seedance-2.0",
    "seedance_2_5": "seedance-2.5",
    "seedance_2_5_flash": "seedance-2.5-flash",
    "wan_3": "wan-3",
    "wan_3_prime": "wan-3-prime",
}
# Exact model IDs are also valid route selectors for callers that already use
# the Neironych catalogue's canonical IDs.
MEDIA_ALIASES.update({model_id: model_id for model_id in (*IMAGE_MODELS, *VIDEO_MODELS)})

client = Client()
_catalog: set[str] | None = None
_catalog_until = 0.0
_snapshot: dict[str, Any] = {}


def invalidate_catalog() -> None:
    global _catalog, _catalog_until
    _catalog, _catalog_until = None, 0.0


async def live_models() -> set[str]:
    global _catalog, _catalog_until
    if _catalog is None or _catalog_until <= time.monotonic():
        _catalog = await client.list_models()
        _catalog_until = time.monotonic() + 60
    return set(_catalog)


def _default_settings() -> dict[str, Any]:
    return {
        "version": 2,
        "media_enabled": False,
        "text_enabled": False,
        "text_model": DEFAULT_TEXT_MODEL,
        "model_routes": {},
    }


def _normalise_settings(value: dict[str, Any]) -> dict[str, Any]:
    if value.get("version") not in (1, 2):
        raise ContractError("Unknown Neironych routing configuration version")
    settings = _default_settings()
    settings.update(value)
    settings["version"] = 2
    if settings["text_model"] not in TEXT_MODELS:
        settings["text_model"] = DEFAULT_TEXT_MODEL
    if any(type(settings.get(key)) is not bool for key in ("media_enabled", "text_enabled")):
        raise ContractError("Provider enable flags must be booleans")
    routes = settings.get("model_routes")
    if not isinstance(routes, dict):
        raise ContractError("Invalid Neironych model route map")
    clean_routes: dict[str, str] = {}
    for product, model_id in routes.items():
        if not isinstance(product, str) or not product or not isinstance(model_id, str):
            raise ContractError("Invalid Neironych model route")
        if product not in MEDIA_ALIASES or model_id not in ACTIVE_MODELS:
            raise ContractError("Unknown Neironych product or model route")
        expected_kind = MODELS[MEDIA_ALIASES[product]].kind
        if MODELS[model_id].kind != expected_kind:
            raise ContractError("Neironych route model type does not match product")
        clean_routes[product] = model_id
    settings["model_routes"] = clean_routes
    return settings


async def configuration() -> dict[str, Any]:
    from bot.database import get_bot_setting

    raw = await get_bot_setting(SETTING_KEY, None)
    if raw is None:
        settings = _default_settings()
    else:
        try:
            value = json.loads(raw)
        except (ValueError, TypeError):
            raise ContractError("Invalid Neironych routing configuration") from None
        if not isinstance(value, dict):
            raise ContractError("Invalid Neironych routing configuration")
        settings = _normalise_settings(value)
    if os.getenv("NEURONYCH_ONLY") == "1":
        settings.update(media_enabled=True, text_enabled=True)
    global _snapshot
    _snapshot = settings
    return dict(settings)


async def _require(model: str) -> str:
    if not client.settings.ready:
        raise ProviderError("provider_not_configured")
    if model not in await live_models():
        raise ProviderError("model_not_available")
    return model


async def media_model(product: str) -> str | None:
    settings = await configuration()
    if not settings["media_enabled"]:
        return None
    model = settings["model_routes"].get(product) or MEDIA_ALIASES.get(product)
    if model is None:
        if os.getenv("NEURONYCH_ONLY") == "1":
            raise ProviderError("model_not_available")
        return None
    if model not in ACTIVE_MODELS or MODELS[model].kind not in {"image", "video"}:
        raise ContractError("Unsupported Neironych media model route")
    return await _require(model)


async def text_model(selected: str | None = None) -> str | None:
    settings = await configuration()
    if not settings["text_enabled"]:
        return None
    model = selected or settings["text_model"]
    if model not in TEXT_MODELS:
        raise ContractError("Unsupported text model selection")
    return await _require(model)


def text_picker_enabled() -> bool:
    return bool(_snapshot.get("text_enabled") and client.settings.ready)


def media_label(product: str, fallback: str) -> str:
    """Selection screens only. Historical results retain their persisted labels."""
    if not (_snapshot.get("media_enabled") and client.settings.ready):
        return fallback
    model_id = _snapshot.get("model_routes", {}).get(product) or MEDIA_ALIASES.get(product)
    if model_id in ACTIVE_MODELS:
        return MODELS[model_id].label
    return fallback


async def configure(section: str, value: bool | str, *, actor: int) -> dict[str, Any]:
    from bot.database import set_bot_setting

    settings = await configuration()
    if section == "model":
        if not isinstance(value, str) or value not in TEXT_MODELS:
            raise ContractError("Unsupported text model")
        settings["text_model"] = value
    elif section == "route":
        if not isinstance(value, str) or "=" not in value:
            raise ContractError("Use route <product>=<model-id>")
        product, model_id = (part.strip() for part in value.split("=", 1))
        if product not in MEDIA_ALIASES or model_id not in ACTIVE_MODELS:
            raise ContractError("Unknown Neironych product or model")
        expected_kind = MODELS[MEDIA_ALIASES[product]].kind
        if MODELS[model_id].kind != expected_kind:
            raise ContractError("Route model type does not match product")
        settings["model_routes"][product] = model_id
    elif section in ("media", "text") and type(value) is bool:
        if value:
            if not client.settings.ready:
                raise ProviderError("provider_not_configured")
            invalidate_catalog()
            required = (
                set(IMAGE_MODELS) | set(VIDEO_MODELS)
                if section == "media"
                else set(TEXT_MODELS)
            )
            missing = required - await live_models()
            if missing:
                raise ProviderError("required_models_not_available")
        settings[section + "_enabled"] = value
    else:
        raise ContractError(
            "Use media/text on/off, model <text-model-id>, or route <product>=<model-id>"
        )
    settings["version"] = 2
    settings["updated_by"] = int(actor)
    if not await set_bot_setting(
        SETTING_KEY,
        json.dumps(settings, ensure_ascii=False, sort_keys=True),
        updated_by_telegram_id=actor,
    ):
        raise RuntimeError("Provider configuration was not saved")
    global _snapshot
    _snapshot = settings
    return dict(settings)
