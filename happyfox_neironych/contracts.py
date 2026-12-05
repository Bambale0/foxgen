"""Versioned Neironych Primary contracts for every live catalogue model."""
from __future__ import annotations

import base64
import ipaddress
import json
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit


class ContractError(ValueError):
    """Invalid local request; no paid provider operation has been submitted."""


@dataclass(frozen=True, slots=True)
class Model:
    id: str
    label: str
    kind: str
    endpoint: str
    available: bool = True


_MODEL_ROWS = (
    # Text — Anthropic Messages
    ("claude-fable-5", "Claude Fable 5", "text", "/v1/messages"),
    ("claude-fable-5-1", "Claude Fable 5.1", "text", "/v1/messages"),
    ("claude-fable-5-2", "Claude Fable 5.2", "text", "/v1/messages"),
    ("claude-haiku-5-5", "Claude Haiku 5.5", "text", "/v1/messages"),
    ("claude-opus-4-8", "Claude Opus 4.8", "text", "/v1/messages"),
    ("claude-opus-5", "Claude Opus 5", "text", "/v1/messages"),
    ("claude-opus-5-5", "Claude Opus 5.5", "text", "/v1/messages"),
    ("claude-sonnet-5", "Claude Sonnet 5", "text", "/v1/messages"),
    ("claude-sonnet-5-5", "Claude Sonnet 5.5", "text", "/v1/messages"),
    # Text — Chat Completions
    ("deepseek-v4-pro", "DeepSeek V4 Pro", "text", "/v1/chat/completions"),
    ("deepseek-v4.1-flash", "DeepSeek V4.1 Flash", "text", "/v1/chat/completions"),
    ("gemini-4-argon", "Gemini 4 Argon", "text", "/v1/chat/completions"),
    ("gemini-4-carbon", "Gemini 4 Carbon", "text", "/v1/chat/completions"),
    ("gemini-4-hydrogen", "Gemini 4 Hydrogen", "text", "/v1/chat/completions"),
    ("gemini-4-neon", "Gemini 4 Neon", "text", "/v1/chat/completions"),
    ("glm-5.1", "GLM-5.1", "text", "/v1/chat/completions"),
    ("glm-5.2", "GLM-5.2", "text", "/v1/chat/completions"),
    ("glm-5.3", "GLM-5.3", "text", "/v1/chat/completions"),
    ("glm-5.3-flash", "GLM-5.3 Flash", "text", "/v1/chat/completions"),
    ("glm-5.3-flashx", "GLM-5.3 FlashX", "text", "/v1/chat/completions"),
    ("kimi-k2.6", "Kimi K2.6", "text", "/v1/chat/completions"),
    ("kimi-k2.7-code", "Kimi K2.7 Code", "text", "/v1/chat/completions"),
    ("kimi-k3", "Kimi K3", "text", "/v1/chat/completions"),
    ("kimi-k3.1-pro", "Kimi K3.1 Pro", "text", "/v1/chat/completions"),
    ("kimi-k3.1-pro-highspeed", "Kimi K3.1 Pro Highspeed", "text", "/v1/chat/completions"),
    ("qwen3.8-max", "Qwen3.8-Max", "text", "/v1/chat/completions"),
    # Text — Responses
    ("gpt-5.6-sol", "GPT-5.6 Sol", "text", "/v1/responses"),
    ("gpt-5.6-terra", "GPT-5.6 Terra", "text", "/v1/responses"),
    ("gpt-6-astra", "GPT-6 Astra", "text", "/v1/responses"),
    ("gpt-6.2-astra", "GPT-6.2 Astra", "text", "/v1/responses"),
    ("gpt-6.2-sol", "GPT-6.2 Sol", "text", "/v1/responses"),
    ("grok-4.5", "Grok 4.5", "text", "/v1/responses"),
    ("grok-4.7", "Grok 4.7", "text", "/v1/responses"),
    # Images
    ("gpt-image-2", "GPT Image 2", "image", "/v1/images/generations"),
    ("gpt-image-2.5-flare", "GPT Image 2.5 Flare", "image", "/v1/images/generations"),
    ("gpt-image-2.5-sunburst", "GPT Image 2.5 Sunburst", "image", "/v1/images/generations"),
    ("gpt-image-2.6-flare", "GPT Image 2.6 Flare", "image", "/v1/images/generations"),
    ("gpt-image-2.6-sunburst", "GPT Image 2.6 Sunburst", "image", "/v1/images/generations"),
    ("nano-banana-2", "Nano Banana 2", "image", "/v1/images/generations"),
    ("nano-banana-2-lite", "Nano Banana 2 Lite", "image", "/v1/images/generations"),
    ("nano-banana-2.1", "Nano Banana 2.1", "image", "/v1/images/generations"),
    ("nano-banana-pro", "Nano Banana Pro", "image", "/v1/images/generations"),
    ("seedream-5.0-flash", "Seedream 5.0 Flash", "image", "/v1/images/generations"),
    ("seedream-5.0-pro", "Seedream 5.0 Pro", "image", "/v1/images/generations"),
    ("seedream-5.5", "Seedream 5.5", "image", "/v1/images/generations"),
    # Video
    ("gemini-omni-1.2-flash", "Gemini Omni 1.2 Flash", "video", "/v1/videos/generations"),
    ("grok-imagine-video-1.5", "Grok Imagine Video 1.5", "video", "/v1/videos/generations"),
    ("kling-4.0", "Kling 4.0", "video", "/v1/videos/generations"),
    ("minimax-h3", "MiniMax H3", "video", "/v1/videos/generations"),
    ("seedance-2.0", "Seedance 2.0", "video", "/v1/videos/generations"),
    ("seedance-2.5", "Seedance 2.5", "video", "/v1/videos/generations"),
    ("seedance-2.5-flash", "Seedance 2.5 Flash", "video", "/v1/videos/generations"),
    ("wan-3", "Wan 3", "video", "/v1/videos/generations"),
    ("wan-3-prime", "Wan 3 Prime", "video", "/v1/videos/generations"),
)

# Keep the retired model only so a persisted in-flight request can still be
# deserialized and reconciled. It is not selectable for new paid operations.
_LEGACY_ROWS = (
    ("gpt-5.6-luna", "GPT-5.6 Luna (legacy)", "text", "/v1/responses"),
)

MODELS = {
    row[0]: Model(*row)
    for row in _MODEL_ROWS
}
MODELS.update({
    row[0]: Model(*row, available=False)
    for row in _LEGACY_ROWS
})
ACTIVE_MODELS = {key: value for key, value in MODELS.items() if value.available}
TEXT_MODELS = tuple(key for key, spec in ACTIVE_MODELS.items() if spec.kind == "text")
IMAGE_MODELS = tuple(key for key, spec in ACTIVE_MODELS.items() if spec.kind == "image")
VIDEO_MODELS = tuple(key for key, spec in ACTIVE_MODELS.items() if spec.kind == "video")
BASE_RATIOS = ("1:1", "16:9", "9:16", "4:3", "3:4")

VISION_MODELS = frozenset({
    "claude-fable-5", "claude-fable-5-1", "claude-fable-5-2",
    "claude-haiku-5-5", "claude-opus-4-8", "claude-opus-5",
    "claude-opus-5-5", "claude-sonnet-5", "claude-sonnet-5-5",
    "deepseek-v4.1-flash",
    "gemini-4-argon", "gemini-4-carbon", "gemini-4-hydrogen", "gemini-4-neon",
    "glm-5.3-flash", "glm-5.3-flashx",
    "gpt-5.6-sol", "gpt-5.6-terra", "gpt-6-astra", "gpt-6.2-astra", "gpt-6.2-sol",
    "grok-4.5", "grok-4.7",
    "kimi-k3", "kimi-k3.1-pro", "kimi-k3.1-pro-highspeed",
    "qwen3.8-max",
})

_RESPONSE_REASONING = frozenset({
    "gpt-5.6-sol", "gpt-5.6-terra", "gpt-6-astra", "gpt-6.2-astra",
    "gpt-6.2-sol", "grok-4.5", "grok-4.7",
})
_CHAT_REASONING = {
    "deepseek-v4-pro": frozenset({"low", "high", "max"}),
    "deepseek-v4.1-flash": frozenset({"low", "high", "max"}),
    "gemini-4-argon": frozenset({"low", "medium", "high"}),
    "gemini-4-carbon": frozenset({"low", "medium", "high"}),
    "gemini-4-hydrogen": frozenset({"low", "medium", "high", "xhigh"}),
    "gemini-4-neon": frozenset({"low", "medium", "high", "xhigh"}),
    "glm-5.2": frozenset({"high", "max"}),
    "glm-5.3": frozenset({"low", "high", "max"}),
    "glm-5.3-flash": frozenset({"high", "max"}),
    "glm-5.3-flashx": frozenset({"high", "max"}),
    "grok-4.5": frozenset({"low", "medium", "high"}),
    "kimi-k3": frozenset({"low", "high", "max"}),
    "kimi-k3.1-pro": frozenset({"low", "high", "max"}),
    "kimi-k3.1-pro-highspeed": frozenset({"low", "high", "max"}),
}
_MESSAGES_REASONING = frozenset({
    "claude-fable-5", "claude-fable-5-1", "claude-fable-5-2",
    "claude-haiku-5-5", "claude-opus-4-8", "claude-opus-5",
    "claude-opus-5-5", "claude-sonnet-5", "claude-sonnet-5-5",
})

GPT_IMAGE_MODELS = frozenset({
    "gpt-image-2", "gpt-image-2.5-flare", "gpt-image-2.5-sunburst",
    "gpt-image-2.6-flare", "gpt-image-2.6-sunburst",
})
GPT_IMAGE_26_MODELS = frozenset({"gpt-image-2.6-flare", "gpt-image-2.6-sunburst"})
NANO_IMAGE_MODELS = frozenset({
    "nano-banana-2", "nano-banana-2-lite", "nano-banana-2.1", "nano-banana-pro",
})
SEEDREAM_IMAGE_MODELS = frozenset({
    "seedream-5.0-flash", "seedream-5.0-pro", "seedream-5.5",
})
SEEDREAM_WIDE_RATIOS = frozenset({
    "1:1", "16:9", "9:16", "4:3", "3:4", "3:2", "2:3", "21:9", "2:1", "1:2", "9:21",
})


def model_spec(model: str, kind: str) -> Model:
    spec = ACTIVE_MODELS.get(model)
    if spec is None or spec.kind != kind:
        raise ContractError("Unsupported or unavailable provider model for this operation")
    return spec


def integer(value: Any, minimum: int, maximum: int, name: str) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise ContractError(f"{name} must be an integer in {minimum}..{maximum}")
    return value


def media_url(value: str, *, allow_data: bool = False) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise ContractError("Media URL must be a nonempty string without surrounding whitespace")
    if allow_data and re.match(r"^data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+$", value):
        return value
    try:
        parts = urlsplit(value)
        hostname = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        raise ContractError("Invalid media URL") from None
    if parts.scheme != "https" or not hostname or parts.username or parts.password or parts.fragment or port not in (None, 443):
        raise ContractError("Media must use a public HTTPS URL without embedded credentials")
    if hostname in {"localhost", "metadata.google.internal"} or hostname.endswith((".localhost", ".local", ".internal")):
        raise ContractError("Private media origins are not allowed")
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        pass
    else:
        if not address.is_global:
            raise ContractError("Private media addresses are not allowed")
    return value


def references(values: list[str] | None, limit: int, *, allow_data: bool = False) -> list[str]:
    if values is None:
        return []
    if not isinstance(values, (list, tuple)) or len(values) > limit:
        raise ContractError(f"At most {limit} references are supported")
    return [media_url(value, allow_data=allow_data) for value in values]


@dataclass(frozen=True, slots=True)
class PreparedRequest:
    endpoint: str
    key: str
    body: str = field(repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.key, str) or not 8 <= len(self.key) <= 160 or any(ord(c) < 33 or ord(c) > 126 for c in self.key):
            raise ContractError("Idempotency-Key must be 8..160 printable ASCII characters")
        try:
            payload = json.loads(self.body)
        except (TypeError, ValueError):
            raise ContractError("Invalid persisted request body") from None
        if not isinstance(payload, dict) or payload.get("model") not in MODELS:
            raise ContractError("Invalid persisted model")
        spec = MODELS[payload["model"]]
        allowed = {spec.endpoint}
        if spec.kind == "image":
            allowed.add("/v1/images/edits")
        if self.endpoint not in allowed:
            raise ContractError("Invalid persisted request endpoint")
        if spec.kind == "video" and len(self.body.encode("utf-8")) >= 1024 * 1024:
            raise ContractError("Video JSON must be smaller than 1 MiB")

    @property
    def payload(self) -> dict[str, Any]:
        return json.loads(self.body)

    @property
    def model(self) -> Model:
        return MODELS[self.payload["model"]]

    def to_dict(self) -> dict[str, Any]:
        return {"version": 1, "endpoint": self.endpoint, "key": self.key, "body": self.body}

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> PreparedRequest:
        if value.get("version") != 1:
            raise ContractError("Unknown persisted contract version")
        return cls(value["endpoint"], value["key"], value["body"])


def prepared(endpoint: str, key: str, payload: dict[str, Any]) -> PreparedRequest:
    return PreparedRequest(
        endpoint,
        key,
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False),
    )


def _message_image_block(url: str) -> dict[str, Any]:
    match = re.fullmatch(r"data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=]+)", url)
    if not match:
        raise ContractError("Messages image input requires a base64 data URL")
    image_type, encoded = match.groups()
    try:
        raw = base64.b64decode(encoded, validate=True)
    except ValueError:
        raise ContractError("Invalid base64 image input") from None
    if not raw:
        raise ContractError("Empty base64 image input")
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": f"image/{image_type}", "data": encoded},
    }


def text_request(
    model: str,
    prompt: str,
    *,
    key: str,
    instructions: str = "",
    images: list[str] | None = None,
    max_output_tokens: int = 4096,
    reasoning_effort: str | None = None,
) -> PreparedRequest:
    spec = model_spec(model, "text")
    if not isinstance(prompt, str) or not prompt.strip() or not isinstance(instructions, str):
        raise ContractError("Text prompt and instructions must be strings")
    integer(max_output_tokens, 1, 1_000_000, "max_output_tokens")
    refs = references(images, 16, allow_data=True)
    if refs and model not in VISION_MODELS:
        raise ContractError("Vision input is not documented for this text model")

    if spec.endpoint == "/v1/responses":
        payload: dict[str, Any] = {
            "model": model,
            "input": prompt,
            "max_output_tokens": max_output_tokens,
        }
        if refs:
            payload["input"] = [{
                "role": "user",
                "content": [{"type": "input_text", "text": prompt}]
                + [{"type": "input_image", "image_url": url} for url in refs],
            }]
        if instructions:
            payload["instructions"] = instructions
        if reasoning_effort is not None:
            if model not in _RESPONSE_REASONING or reasoning_effort not in {"low", "medium", "high", "xhigh", "max"}:
                raise ContractError("Unsupported reasoning effort for this Responses model")
            payload["reasoning"] = {"effort": reasoning_effort}
        return prepared(spec.endpoint, key, payload)

    if spec.endpoint == "/v1/chat/completions":
        content: Any = prompt
        if refs:
            content = [{"type": "text", "text": prompt}] + [
                {"type": "image_url", "image_url": {"url": url}} for url in refs
            ]
        messages: list[dict[str, Any]] = []
        if instructions:
            messages.append({"role": "system", "content": instructions})
        messages.append({"role": "user", "content": content})
        payload = {
            "model": model,
            "messages": messages,
            "max_completion_tokens": max_output_tokens,
        }
        if reasoning_effort is not None:
            allowed = _CHAT_REASONING.get(model)
            if allowed is None or reasoning_effort not in allowed:
                raise ContractError("Unsupported reasoning effort for this Chat Completions model")
            payload["reasoning_effort"] = reasoning_effort
        return prepared(spec.endpoint, key, payload)

    if spec.endpoint == "/v1/messages":
        content_blocks: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        content_blocks.extend(_message_image_block(url) for url in refs)
        payload = {
            "model": model,
            "max_tokens": max_output_tokens,
            "messages": [{"role": "user", "content": content_blocks if refs else prompt}],
        }
        if instructions:
            payload["system"] = instructions
        if reasoning_effort is not None:
            if model not in _MESSAGES_REASONING or reasoning_effort not in {"low", "medium", "high", "xhigh", "max"}:
                raise ContractError("Unsupported reasoning effort for this Messages model")
            payload["output_config"] = {"effort": reasoning_effort}
        return prepared(spec.endpoint, key, payload)

    raise ContractError("Unsupported text endpoint")


def image_request(
    model: str,
    prompt: str,
    *,
    key: str,
    images: list[str] | None = None,
    ratio: str = "1:1",
    resolution: str = "2k",
    quality: str = "auto",
    n: int = 1,
    size: str | None = None,
    mask: str | None = None,
) -> PreparedRequest:
    spec = model_spec(model, "image")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ContractError("Image prompt is required")

    if model in GPT_IMAGE_MODELS:
        refs = references(images, 16, allow_data=True)
        integer(n, 1, 7, "n")
        quality_values = {"auto", "low", "medium", "high"}
        if model in GPT_IMAGE_26_MODELS:
            quality_values |= {"xhigh", "max"}
        if quality not in quality_values:
            raise ContractError("Unsupported GPT Image quality")
        resolution = str(resolution).lower()
        allowed_resolutions = {"1k", "2k"} if model in GPT_IMAGE_26_MODELS else {"1k", "2k", "4k"}
        if resolution not in allowed_resolutions:
            raise ContractError("Unsupported GPT Image resolution")
        if size is None:
            if ratio == "auto":
                size = "auto"
            else:
                if not re.fullmatch(r"[1-9][0-9]?:[1-9][0-9]?", ratio):
                    raise ContractError("Image ratio must be W:H or auto")
                width_ratio, height_ratio = (int(value) for value in ratio.split(":"))
                side = {"1k": 1024, "2k": 2048, "4k": 3840}[resolution]
                size = f"{round(side * width_ratio / max(width_ratio, height_ratio))}x{round(side * height_ratio / max(width_ratio, height_ratio))}"
        if size != "auto" and not re.fullmatch(r"[1-9][0-9]*x[1-9][0-9]*", size):
            raise ContractError("GPT Image size must be auto or positive WIDTHxHEIGHT")
        if model in GPT_IMAGE_26_MODELS and size != "auto":
            width, height = (int(value) for value in size.split("x"))
            if max(width, height) > 2048:
                raise ContractError("GPT Image 2.6 supports a maximum 2048-pixel side")
        payload: dict[str, Any] = {
            "model": model,
            "prompt": prompt,
            "n": n,
            "size": size,
            "quality": quality,
            "response_format": "b64_json",
        }
        if mask is not None:
            if not refs:
                raise ContractError("A mask requires an input image")
            payload["mask"] = {"image_url": media_url(mask, allow_data=True)}
        if refs:
            payload["images"] = [{"image_url": url} for url in refs]
        return prepared("/v1/images/edits" if refs else spec.endpoint, key, payload)

    if model in NANO_IMAGE_MODELS:
        pro = model == "nano-banana-pro"
        refs = references(images, 14 if pro else 3, allow_data=True)
        integer(n, 1, 4, "n")
        resolution = str(resolution).lower()
        if model == "nano-banana-2-lite":
            if resolution != "1k":
                raise ContractError("Nano Banana 2 Lite supports only 1k")
        elif model == "nano-banana-2.1":
            if resolution not in {"1k", "2k"}:
                raise ContractError("Nano Banana 2.1 supports 1k or 2k")
        elif resolution not in {"1k", "2k", "4k"}:
            raise ContractError("Unsupported Nano Banana resolution")
        allowed_ratios = set(BASE_RATIOS)
        if pro:
            allowed_ratios |= {"3:2", "2:3", "5:4", "4:5", "21:9"}
        if ratio not in allowed_ratios or size is not None or mask is not None:
            raise ContractError("Unsupported Nano Banana ratio/size/mask")
        payload = {
            "model": model,
            "prompt": prompt,
            "n": n,
            "aspect_ratio": ratio,
            "resolution": resolution,
            "response_format": "b64_json",
        }
        if refs:
            payload["images"] = [{"image_url": url} for url in refs]
        return prepared("/v1/images/edits" if refs else spec.endpoint, key, payload)

    if model in SEEDREAM_IMAGE_MODELS:
        limit = 8 if model in {"seedream-5.0-pro", "seedream-5.5"} else 3
        refs = references(images, limit, allow_data=True)
        integer(n, 1, 1, "n")
        resolution = str(resolution).lower()
        if resolution not in {"1k", "2k"}:
            raise ContractError("Seedream supports 1k or 2k")
        allowed_ratios = set(SEEDREAM_WIDE_RATIOS) if model in {"seedream-5.0-pro", "seedream-5.5"} else set(BASE_RATIOS)
        if ratio not in allowed_ratios or size is not None or mask is not None:
            raise ContractError("Unsupported Seedream ratio/size/mask")
        payload = {
            "model": model,
            "prompt": prompt,
            "n": 1,
            "resolution": resolution,
            "aspect_ratio": ratio,
            "response_format": "b64_json",
        }
        if refs:
            payload["images"] = [{"image_url": url} for url in refs]
        return prepared("/v1/images/edits" if refs else spec.endpoint, key, payload)

    raise ContractError("Unsupported image model contract")


_VIDEO_RULES: dict[str, dict[str, Any]] = {
    "gemini-omni-1.2-flash": {
        "duration": (3, 15), "resolutions": {"720p", "1080p", "4k"},
        "images": 0, "videos": 0, "audios": 0, "total": 0,
        "ratios": set(BASE_RATIOS), "prompt_required": True,
    },
    "grok-imagine-video-1.5": {
        "duration": (1, 15), "resolutions": {"480p", "720p", "1080p"},
        "images": 7, "videos": 0, "audios": 0, "total": 7,
        "ratios": set(BASE_RATIOS) | {"3:2", "2:3"},
        "prompt_required": False, "grok": True,
    },
    "kling-4.0": {
        "duration": (3, 30), "resolutions": {"720p", "1080p"},
        "images": 10, "videos": 5, "audios": 0, "total": 15,
        "ratios": {"21:9", "16:9", "1:1", "9:16"},
        "prompt_required": True, "audio_toggle": True, "adaptive_with_refs": True,
    },
    "minimax-h3": {
        "duration": (4, 15), "resolutions": {"768p", "2k"},
        "images": 9, "videos": 3, "audios": 3, "total": 12,
        "ratios": set(BASE_RATIOS) | {"21:9"},
        "prompt_required": True, "frames": True, "frame_adaptive": True,
        "audio_requires_visual": True,
    },
    "seedance-2.0": {
        "duration": (4, 15), "resolutions": {"480p", "720p", "1080p", "4k"},
        "images": 9, "videos": 3, "audios": 3, "total": 12,
        "ratios": set(BASE_RATIOS) | {"21:9"},
        "prompt_required": False, "frames": True, "audio_requires_visual": True,
    },
    "seedance-2.5": {
        "duration": (4, 30), "resolutions": {"480p", "720p", "1080p"},
        "images": 30, "videos": 10, "audios": 10, "total": 50,
        "ratios": set(BASE_RATIOS) | {"21:9"},
        "prompt_required": False, "frames": True, "mode_values": {"auto", "reference", "edit", "extend"},
        "audio_toggle": True, "draft": True,
    },
    "seedance-2.5-flash": {
        "duration": (4, 30), "resolutions": {"480p", "720p"},
        "images": 10, "videos": 5, "audios": 5, "total": 20,
        "ratios": set(BASE_RATIOS) | {"21:9"},
        "prompt_required": False, "mode_values": {"auto", "edit"},
    },
    "wan-3": {
        "duration": (2, 30), "resolutions": {"480p", "720p", "1080p"},
        "images": 10, "videos": 5, "audios": 5, "total": 20,
        "ratios": set(BASE_RATIOS) | {"21:9"},
        "prompt_required": True, "frames": True, "wan_edit": True,
        "mode_values": {"auto", "edit"},
        "seed": True, "audio_false_only": True, "audio_requires_visual": True,
        "prompt_limit": 20000,
    },
    "wan-3-prime": {
        "duration": (4, 30), "resolutions": {"480p", "720p", "1080p"},
        "images": 10, "videos": 5, "audios": 5, "total": 20,
        "ratios": {"16:9", "1:1", "9:16"},
        "prompt_required": True, "audio_requires_visual": True,
        "prompt_limit": 20000,
    },
}


def video_request(
    model: str,
    prompt: str,
    *,
    key: str,
    duration: int | None = None,
    resolution: str | None = None,
    ratio: str | None = None,
    images: list[str] | None = None,
    videos: list[str] | None = None,
    audios: list[str] | None = None,
    start_image: str | None = None,
    end_image: str | None = None,
    mode: str = "auto",
    generate_audio: bool | None = None,
    seed: int | None = None,
    draft: bool = False,
    draft_task: dict[str, str] | None = None,
) -> PreparedRequest:
    spec = model_spec(model, "video")
    rules = _VIDEO_RULES[model]
    if not isinstance(prompt, str):
        raise ContractError("Prompt must be text")

    image_refs = references(images, rules["images"])
    video_refs = references(videos, rules["videos"])
    audio_refs = references(audios, rules["audios"])
    total = len(image_refs) + len(video_refs) + len(audio_refs)
    if total > rules["total"]:
        raise ContractError("Combined reference limit exceeded")

    grok = bool(rules.get("grok"))
    frames_supported = bool(rules.get("frames"))
    if start_image is not None:
        start_image = media_url(start_image)
    if end_image is not None:
        end_image = media_url(end_image)
    if end_image and (not start_image or not frames_supported):
        raise ContractError("An end frame requires a supported start frame")
    if start_image and not frames_supported and not grok:
        raise ContractError("This video model does not support start/end frames")
    if start_image and total:
        raise ContractError("Start/end frames cannot be combined with reference_*")
    if grok and start_image and image_refs:
        raise ContractError("Grok image and reference_images cannot be combined")
    if end_image and model in {"wan-3"}:
        # Wan 3 accepts first/last frames but does not support edit mode.
        pass
    if end_image and model == "minimax-h3" and total:
        raise ContractError("MiniMax frames cannot be combined with references")

    if rules.get("prompt_required") and not prompt.strip():
        raise ContractError("Prompt is required for this video model")
    if not prompt.strip() and not (start_image or total) and draft_task is None:
        raise ContractError("Prompt is required without media")
    if rules.get("prompt_limit") and len(prompt) > rules["prompt_limit"]:
        raise ContractError("Prompt exceeds this model's documented character limit")
    if model in {"seedance-2.0", "seedance-2.5", "seedance-2.5-flash"} and len(prompt.encode("utf-8")) > 40000:
        raise ContractError("Seedance prompt exceeds 40000 UTF-8 bytes")
    if model == "minimax-h3" and len(prompt) > 7000:
        raise ContractError("MiniMax H3 prompt exceeds 7000 characters")
    if model == "kling-4.0":
        prompt_limit = 11000 if any(ord(char) > 127 for char in prompt) else 26000
        if len(prompt) > prompt_limit:
            raise ContractError("Kling 4.0 prompt exceeds the documented language-specific limit")

    if rules.get("audio_requires_visual") and audio_refs and not (image_refs or video_refs or start_image):
        raise ContractError("Audio references require an image or video reference")

    mode_values = rules.get("mode_values", {"auto"})
    if mode not in mode_values:
        raise ContractError("Unsupported task mode for this video model")

    edit_mode = mode == "edit"
    extend_mode = mode == "extend"
    if mode == "reference" and not (image_refs or video_refs or audio_refs):
        raise ContractError("Seedance reference mode requires at least one media reference")

    if edit_mode:
        if generate_audio is not None:
            raise ContractError("Edit mode does not accept generate_audio")
        if seed is not None and model == "wan-3":
            raise ContractError("Wan 3 edit does not accept a seed")
        if model in {"seedance-2.5", "seedance-2.5-flash"}:
            if len(video_refs) != 1 or audio_refs or start_image or end_image or not prompt.strip():
                raise ContractError("Seedance edit requires one video, a prompt and no audio/frame fields")
            if model == "seedance-2.5":
                if duration not in (None, -1) or ratio not in (None, "adaptive"):
                    raise ContractError("Seedance 2.5 edit omits duration and uses adaptive ratio")
            elif duration is not None or ratio is not None:
                raise ContractError("Seedance 2.5 Flash edit omits duration and aspect_ratio")
        elif model == "wan-3":
            if not video_refs or audio_refs or start_image or end_image:
                raise ContractError("Wan 3 edit requires video references and no audio/frame fields")
            if duration is not None or ratio is not None:
                raise ContractError("Wan 3 edit omits duration and aspect_ratio")
        else:
            raise ContractError("Edit mode is not supported by this video model")
    if extend_mode:
        if model != "seedance-2.5" or len(video_refs) != 1 or audio_refs or start_image or end_image:
            raise ContractError("Seedance 2.5 extend requires one video reference")
        if not prompt.strip():
            raise ContractError("Seedance 2.5 extend requires a prompt")

    if draft and (model != "seedance-2.5" or draft_task is not None):
        raise ContractError("Draft preview is available only for Seedance 2.5")
    if draft_task is not None:
        if (
            model != "seedance-2.5" or draft or not isinstance(draft_task, dict)
            or prompt.strip() or duration is not None or resolution is not None or ratio is not None
            or image_refs or video_refs or audio_refs or start_image or end_image
            or mode != "auto" or generate_audio is not None or seed is not None
        ):
            raise ContractError("draft_task must be sent alone with the model")
        if set(draft_task) != {"id"} or not re.fullmatch(r"[0-9a-fA-F-]{36}", str(draft_task.get("id", ""))):
            raise ContractError("draft_task requires a UUID id")
        return prepared(spec.endpoint, key, {"model": model, "draft_task": draft_task})

    if draft:
        if (
            not prompt.strip() or image_refs or video_refs or audio_refs or start_image or end_image
            or mode != "auto" or generate_audio is not None or seed is not None
            or resolution is not None or ratio is not None
        ):
            raise ContractError("Seedance draft preview accepts only a text prompt and duration")
        draft_duration = 5 if duration is None else duration
        integer(draft_duration, 4, 30, "duration")
        return prepared(
            spec.endpoint,
            key,
            {"model": model, "prompt": prompt, "duration": draft_duration, "draft": True},
        )

    if seed is not None:
        if not rules.get("seed"):
            raise ContractError("Seed is not supported by this video model")
        integer(seed, 0, 4294967295, "seed")

    if generate_audio is not None:
        if type(generate_audio) is not bool:
            raise ContractError("generate_audio must be a boolean")
        if rules.get("audio_toggle"):
            pass
        elif rules.get("audio_false_only") and generate_audio is False:
            pass
        else:
            raise ContractError("generate_audio is not supported by this video model")

    default_duration = 5 if model in {
        "kling-4.0", "minimax-h3", "seedance-2.0", "seedance-2.5",
        "seedance-2.5-flash", "wan-3", "wan-3-prime",
    } else None
    if edit_mode and model in {"seedance-2.5", "seedance-2.5-flash", "wan-3"}:
        actual_duration = -1 if model == "seedance-2.5" and duration == -1 else None
    elif duration is None:
        actual_duration = default_duration
    else:
        actual_duration = duration

    if actual_duration is not None:
        if edit_mode and model == "seedance-2.5" and actual_duration == -1:
            pass
        else:
            low, high = rules["duration"]
            integer(actual_duration, low, high, "duration")
    elif not (edit_mode and model in {"seedance-2.5", "seedance-2.5-flash", "wan-3"}):
        raise ContractError("duration is required for this video model")

    actual_resolution = resolution or ("768p" if model == "minimax-h3" else "720p")
    if actual_resolution not in rules["resolutions"]:
        raise ContractError("Unsupported resolution for this video model")
    if grok and (image_refs or start_image) and actual_resolution == "1080p":
        raise ContractError("Grok image-to-video supports only 480p or 720p")

    if edit_mode and model in {"seedance-2.5-flash", "wan-3"}:
        actual_ratio = None
    elif model == "seedance-2.5" and edit_mode:
        actual_ratio = "adaptive" if ratio is None else ratio
        if actual_ratio != "adaptive":
            raise ContractError("Seedance 2.5 edit requires adaptive ratio")
    elif start_image and rules.get("frame_adaptive"):
        actual_ratio = "adaptive" if ratio is None else ratio
        if actual_ratio != "adaptive":
            raise ContractError("MiniMax frame mode requires adaptive or omitted aspect_ratio")
    elif start_image and model == "seedance-2.5":
        actual_ratio = "adaptive" if ratio is None else ratio
        if actual_ratio != "adaptive":
            raise ContractError("Seedance 2.5 frame mode requires adaptive or omitted aspect_ratio")
    elif start_image and model == "wan-3":
        if ratio is not None:
            raise ContractError("Wan 3 frame mode omits aspect_ratio")
        actual_ratio = None
    elif extend_mode and ratio is None:
        actual_ratio = None
    else:
        actual_ratio = ratio or "16:9"
        if actual_ratio == "adaptive":
            if not (rules.get("adaptive_with_refs") and total):
                raise ContractError("Adaptive ratio is not supported for this video mode")
        elif actual_ratio not in rules["ratios"]:
            raise ContractError("Unsupported aspect_ratio for this video model")

    if grok and start_image and total:
        raise ContractError("Grok image field cannot be combined with reference_*")

    payload: dict[str, Any] = {"model": model, "n": 1}
    if prompt:
        payload["prompt"] = prompt
    if actual_duration is not None:
        payload["duration"] = actual_duration
    if actual_resolution:
        payload["resolution"] = actual_resolution
    if actual_ratio is not None:
        payload["aspect_ratio"] = actual_ratio
    for name, refs in (
        ("reference_images", image_refs),
        ("reference_videos", video_refs),
        ("reference_audios", audio_refs),
    ):
        if refs:
            payload[name] = [{"url": url} for url in refs]
    if start_image:
        payload["image" if grok else "start_image"] = {"url": start_image}
    if end_image:
        payload["end_image"] = {"url": end_image}
    if mode != "auto":
        payload["omni_reference_task_type"] = mode
    if generate_audio is not None:
        payload["generate_audio"] = generate_audio
    if seed is not None:
        payload["seed"] = seed
    if draft:
        payload["draft"] = True
    if draft_task is not None:
        payload["draft_task"] = draft_task
    return prepared(spec.endpoint, key, payload)
