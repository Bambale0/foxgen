from __future__ import annotations

import argparse
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

BLOCKED_MARKERS = (
    "tanyapi.chillcreative.ru",
    "cdn.chillcreative.ru",
    "media.chillcreative.ru",
    "tanyapp.",
    "neuromix",
    "only_tany",
)

REQUIRED = (
    "BOT_TOKEN",
    "WEBHOOK_HOST",
    "MINI_APP_URL",
    "STATIC_BASE_URL",
    "DATABASE_URL",
    "REDIS_URL",
    "REDIS_PREFIX",
    "KIE_AI_WEBHOOK_SECRET",
    "INTERNAL_API_SECRET",
)

LAVA_OFFER_KEYS = (
    "LAVA_OFFER_ID_MINI",
    "LAVA_OFFER_ID_START",
    "LAVA_OFFER_ID_OPTIMAL",
    "LAVA_OFFER_ID_PRO",
    "LAVA_OFFER_ID_STUDIO",
    "LAVA_OFFER_ID_BUSINESS",
)

_TRUE_VALUES = {"1", "true", "yes", "on"}


def _parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key] = value
    return values


def load_values(paths: list[Path]) -> dict[str, str]:
    values: dict[str, str] = {}
    for path in paths:
        values.update(_parse_env_file(path))
    values.update({key: value for key, value in os.environ.items() if value})
    return values


def _enabled(values: dict[str, str], key: str) -> bool:
    return values.get(key, "").strip().lower() in _TRUE_VALUES


def _is_https_url(value: str) -> bool:
    parsed = urlsplit(value.strip())
    return (
        parsed.scheme == "https"
        and bool(parsed.hostname)
        and parsed.username is None
        and parsed.password is None
    )


def _is_https_mini_app_url(value: str) -> bool:
    parsed = urlsplit(value.strip())
    return (
        _is_https_url(value)
        and bool(parsed.path)
        and not parsed.query
        and not parsed.fragment
    )


def validate(values: dict[str, str]) -> list[str]:
    errors: list[str] = []

    product_id = values.get("PRODUCT_ID", "happyfox").strip().lower()
    if product_id != "happyfox":
        errors.append(f"PRODUCT_ID must be happyfox, got {product_id!r}")

    if values.get("NEURONYCH_ONLY") == "1":
        if not _enabled(values, "NEURONYCH_API_ENABLED"):
            errors.append("NEURONYCH_ONLY requires NEURONYCH_API_ENABLED")
        if values.get("KIE_AI_API_KEY", "").strip():
            errors.append("Remove KIE_AI_API_KEY in Neironych-only mode")
    elif not values.get("KIE_AI_API_KEY", "").strip():
        errors.append("KIE_AI_API_KEY is required")

    for key in REQUIRED:
        if not values.get(key, "").strip():
            errors.append(f"{key} is required")

    database_url = values.get("DATABASE_URL", "").strip().lower()
    if database_url and not database_url.startswith(
        ("postgresql://", "postgres://", "postgresql+asyncpg://")
    ):
        errors.append("DATABASE_URL must point to PostgreSQL in production")

    redis_prefix = values.get("REDIS_PREFIX", "").strip().lower()
    if redis_prefix and not ("happyfox" in redis_prefix or "foxgen" in redis_prefix):
        errors.append("REDIS_PREFIX must be HappyFox/FoxGen-specific")

    for key in (
        "WEBHOOK_HOST",
        "MINI_APP_URL",
        "STATIC_BASE_URL",
        "DATABASE_URL",
        "REDIS_URL",
        "SUPPORT_CONTACT",
        "YOOKASSA_RETURN_URL",
        "MAX_WEBHOOK_URL",
        "MAX_MINI_APP_URL",
        "MAX_PAYMENT_RETURN_URL",
    ):
        value = values.get(key, "").strip().lower()
        if not value:
            continue
        marker = next((item for item in BLOCKED_MARKERS if item in value), None)
        if marker:
            errors.append(f"{key} contains blocked NEUROMIX/Tanya marker {marker!r}")

    webhook_host = values.get("WEBHOOK_HOST", "").strip()
    mini_app_url = values.get("MINI_APP_URL", "").strip()
    static_base_url = values.get("STATIC_BASE_URL", "").strip()
    if webhook_host and not webhook_host.startswith("https://"):
        errors.append("WEBHOOK_HOST must use https://")
    if mini_app_url and not mini_app_url.startswith("https://"):
        errors.append("MINI_APP_URL must use https://")
    if static_base_url and not static_base_url.startswith("https://"):
        errors.append("STATIC_BASE_URL must use https://")

    if not _enabled(values, "PERSIST_PROVIDER_RESULTS"):
        errors.append(
            "PERSIST_PROVIDER_RESULTS must be enabled in production so generation history does not depend on provider URLs"
        )

    if _enabled(values, "NEURONYCH_API_ENABLED"):
        if not (
            values.get("NEURONYCH_API_KEY", "").strip()
            or values.get("NEURONYCH_API_KEY_FILE", "").strip()
        ):
            errors.append(
                "NEURONYCH_API_KEY or NEURONYCH_API_KEY_FILE is required when NEURONYCH_API_ENABLED=1"
            )
        base_url = values.get(
            "NEURONYCH_API_BASE_URL", "https://api.xn--e1aikcel5c5a.online"
        ).strip()
        parsed_provider_url = urlsplit(base_url)
        if (
            parsed_provider_url.scheme != "https"
            or not parsed_provider_url.hostname
            or parsed_provider_url.username
            or parsed_provider_url.password
            or parsed_provider_url.path
            or parsed_provider_url.query
            or parsed_provider_url.fragment
        ):
            errors.append("NEURONYCH_API_BASE_URL must be an HTTPS origin without path or credentials")

    admin_ids = values.get("ADMIN_IDS", "").strip()
    if admin_ids and not re.fullmatch(r"\d+(?:\s*,\s*\d+)*", admin_ids):
        errors.append("ADMIN_IDS must be a comma-separated list of Telegram numeric IDs")

    if _enabled(values, "MAX_ENABLED"):
        for key in (
            "MAX_ACCESS_TOKEN",
            "MAX_WEBHOOK_SECRET",
            "MAX_WEBHOOK_URL",
            "MAX_BOT_NAME",
            "MAX_MINI_APP_URL",
            "MAX_PAYMENT_RETURN_URL",
            "YOOKASSA_SHOP_ID",
            "YOOKASSA_SECRET_KEY",
        ):
            if not values.get(key, "").strip():
                errors.append(f"{key} is required when MAX_ENABLED=1")
        max_bot_name = values.get("MAX_BOT_NAME", "").strip().lstrip("@")
        if max_bot_name and not re.fullmatch(r"[A-Za-z0-9_]+", max_bot_name):
            errors.append("MAX_BOT_NAME contains unsupported characters")
        max_webhook_url = values.get("MAX_WEBHOOK_URL", "").strip()
        if max_webhook_url and not _is_https_url(max_webhook_url):
            errors.append("MAX_WEBHOOK_URL must use a valid https:// URL")
        max_mini_app_url = values.get("MAX_MINI_APP_URL", "").strip()
        if max_mini_app_url and not _is_https_mini_app_url(max_mini_app_url):
            errors.append("MAX_MINI_APP_URL must use a valid https:// URL")
        max_payment_return_url = values.get("MAX_PAYMENT_RETURN_URL", "").strip()
        if max_payment_return_url and not _is_https_url(max_payment_return_url):
            errors.append("MAX_PAYMENT_RETURN_URL must use a valid https:// URL")

    payment_provider = values.get("PAYMENT_PROVIDER", "lava").strip().lower()
    payment_requirements: dict[str, tuple[str, ...]] = {
        "yookassa": ("YOOKASSA_SHOP_ID", "YOOKASSA_SECRET_KEY"),
        "lava": ("LAVA_API_KEY", "LAVA_WEBHOOK_SECRET", *LAVA_OFFER_KEYS),
        "tbank": ("TBANK_TERMINAL_KEY", "TBANK_SECRET_KEY"),
        "cryptobot": ("CRYPTOBOT_API_TOKEN",),
        "freekassa": (
            "FREEKASSA_MERCHANT_ID",
            "FREEKASSA_SECRET_WORD",
            "FREEKASSA_SECRET_WORD_2",
        ),
        "telegram_stars": (),
    }
    if payment_provider not in payment_requirements:
        errors.append(f"Unsupported PAYMENT_PROVIDER={payment_provider!r}")
    else:
        for key in payment_requirements[payment_provider]:
            if not values.get(key, "").strip():
                errors.append(
                    f"{key} is required for PAYMENT_PROVIDER={payment_provider}"
                )

    if payment_provider == "yookassa":
        return_url = values.get("YOOKASSA_RETURN_URL", "").strip() or mini_app_url
        if not return_url.startswith("https://"):
            errors.append("YOOKASSA_RETURN_URL (or MINI_APP_URL fallback) must use https://")
        webhook_path = values.get("YOOKASSA_WEBHOOK_PATH", "/yookassa/webhook").strip()
        if not webhook_path.startswith("/"):
            errors.append("YOOKASSA_WEBHOOK_PATH must start with /")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate isolated HappyFox production environment"
    )
    parser.add_argument(
        "env_files",
        nargs="*",
        type=Path,
        default=[Path(".env"), Path(".env.postgres")],
    )
    args = parser.parse_args()

    values = load_values(args.env_files)
    errors = validate(values)
    if errors:
        print("HappyFox production environment validation failed:")
        for error in errors:
            print(f"- {error}")
        return 1

    print("HappyFox production environment: isolated and valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
