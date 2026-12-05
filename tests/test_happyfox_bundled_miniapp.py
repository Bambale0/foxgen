import os
from pathlib import Path

from bot.env import _apply_runtime_defaults
from scripts.canonicalize_happyfox_runtime import canonicalize


def test_runtime_canonicalizer_uses_happyfox_public_origin(tmp_path: Path) -> None:
    runtime = tmp_path / ".env.happyfox.runtime"
    runtime.write_text(
        "WEBHOOK_HOST='https://alena.chillcreative.ru'\n"
        "MINI_APP_URL='https://old.example/mini-app/'\n"
        "PRODUCT_ID='happyfox'\n",
        encoding="utf-8",
    )

    result = canonicalize(runtime)
    content = runtime.read_text(encoding="utf-8")

    assert result == "https://alena.chillcreative.ru/mini-app/"
    assert "MINI_APP_URL='https://alena.chillcreative.ru/mini-app/'" in content
    assert "old.example" not in content


def test_runtime_defaults_preserve_explicit_happyfox_url(monkeypatch) -> None:
    monkeypatch.setenv("WEBHOOK_HOST", "https://alena.chillcreative.ru")
    monkeypatch.setenv("MINI_APP_URL", "https://app.happyfox.example/mini-app/")

    _apply_runtime_defaults()

    assert os.environ["MINI_APP_URL"] == "https://app.happyfox.example/mini-app/"


def test_runtime_defaults_repair_source_product_url(monkeypatch) -> None:
    monkeypatch.setenv("WEBHOOK_HOST", "https://alena.chillcreative.ru")
    monkeypatch.setenv(
        "MINI_APP_URL",
        "https://tanyapp.xn--e1aikcel5c5a.online/mini-app/",
    )

    _apply_runtime_defaults()

    assert os.environ["MINI_APP_URL"] == "https://alena.chillcreative.ru/mini-app/"


def test_runtime_env_has_no_hardcoded_source_product_frontend() -> None:
    source = Path("bot/env.py").read_text(encoding="utf-8")
    assert "tanyapp.xn--" not in source
    assert "DEFAULT_MINI_APP_URL" not in source


def test_production_image_bundles_happyfox_static_export() -> None:
    dockerfile = Path("Dockerfile").read_text(encoding="utf-8")
    assert "FROM node:22-alpine AS miniapp-builder" in dockerfile
    assert "NEXT_PUBLIC_PRODUCT_ID=happyfox" in dockerfile
    assert "ARG NEXT_PUBLIC_MINIAPP_API_ORIGIN=https://api.happy-fox.online" in dockerfile
    api_source = Path("frontend/miniapp-v0/lib/api.ts").read_text(encoding="utf-8")
    assert "MINIAPP_API_ORIGIN" in api_source
    assert "tanyapi.chillcreative.ru" not in api_source
    assert "cdn.chillcreative.ru" not in api_source
    assert "COPY --from=miniapp-builder" in dockerfile
    assert "/app/frontend/miniapp-v0/out" in dockerfile
    assert "revision.txt" in dockerfile
    assert 'HAPPYFOX_RELEASE="${VCS_REF}"' in dockerfile


def test_product_normalizer_versions_telegram_webapp_launch() -> None:
    normalizer = Path("scripts/apply_happyfox_product_copy.py").read_text(
        encoding="utf-8"
    )
    main_menu_patch = Path("scripts/apply_happyfox_main_menu.py").read_text(
        encoding="utf-8"
    )

    assert 'query["release"] = release' in normalizer
    assert 'os.getenv("HAPPYFOX_RELEASE", "")' in normalizer
    assert "apply_happyfox_main_menu()" in normalizer
    assert "COMMANDS_SYSTEM_MENU" in main_menu_patch
    assert "LEGACY_COMMANDS_SYSTEM_MENU" in main_menu_patch
    assert "HappyFox Telegram system menu does not expose quick commands" in main_menu_patch


def test_normalized_runtime_versions_webapp_and_uses_native_commands_menu() -> None:
    keyboards = Path("bot/keyboards.py").read_text(encoding="utf-8")
    main = Path("bot/main.py").read_text(encoding="utf-8")
    helper = main.split("async def _set_commands_chat_menu_button() -> None:", 1)[1]
    helper = helper.split("\nasync def ", 1)[0]

    assert 'os.getenv("HAPPYFOX_RELEASE", "")' in keyboards
    assert 'query["release"] = release' in keyboards
    assert 'json={"menu_button": {"type": "commands"}}' in helper
    assert '"type": "web_app"' not in helper

def test_production_miniapp_wrapper_publishes_and_verifies_exact_bundled_release() -> None:
    wrapper = Path("scripts/deploy_happyfox_miniapp.sh").read_text(encoding="utf-8")

    assert "deploy_miniapp_local.sh" not in wrapper
    assert 'BUNDLED_ROOT="/app/frontend/miniapp-v0/out"' in wrapper
    assert 'docker cp "${BACKEND_CONTAINER}:${BUNDLED_ROOT}/." "$bundle_dir/"' in wrapper
    assert 'docker exec "$NGINX_CONTAINER" nginx -T' in wrapper
    assert "resolve_happyfox_miniapp_nginx_path.py" in wrapper
    assert "--proxy-container" in wrapper
    assert "resolve_static_bind_source" in wrapper
    assert 'mount.get("Type") != "bind"' in wrapper
    assert 'destination.endswith("/mini-app")' in wrapper
    assert 'cp -a "$bundle_dir/." "$static_root/"' in wrapper
    assert 'chmod 0755 "$static_root"' in wrapper
    assert 'find "$static_root" -type d -exec chmod 0755 {} +' in wrapper
    assert 'find "$static_root" -type f -exec chmod a+r {} +' in wrapper
    assert "STATIC_PROXY_RELEASE_OK" in wrapper
    assert "NGINX_STATIC_RELEASE_OK" in wrapper
    assert "container bundle revision mismatch" in wrapper
    assert "revision.txt?revision=" in wrapper
    assert "MOBILE_SAFARI_UA" in wrapper
    assert "iPhone" in wrapper
    assert "LANDING_OK" in wrapper
    assert "happyfox-brand.webp" in wrapper
    assert "happyfox-icon.webp" in wrapper
    assert "startapp" in wrapper
    assert '"${BASE_URL}/api/bootstrap"' in wrapper
    assert "400|401|403" in wrapper
    assert "bootstrap ingress failed" in wrapper
    assert "MOBILE_SAFARI_OK" in wrapper


def test_miniapp_loader_shows_icon_and_full_brand() -> None:
    loader = Path("frontend/miniapp-v0/components/mini-app-loader.tsx").read_text(
        encoding="utf-8"
    )

    assert "BRAND_LOGO" in loader
    assert "BRAND_SITE_LOGO" in loader
    assert "AI Regeneration" in loader
    assert "Подготавливаем вашу студию" in loader


def test_release_keeps_seedance_25_in_happyfox_telegram_video_selector() -> None:
    source = Path("bot/happyfox_video_ui.py").read_text(encoding="utf-8")
    dockerfile = Path("Dockerfile").read_text(encoding="utf-8")
    smoke = Path("scripts/smoke_happyfox_telegram_seedance25.py").read_text(
        encoding="utf-8"
    )

    assert '"seedance_2_5": "🔥🆕 Seedance 2.5"' in source
    assert source.count('"seedance_2_5",') >= 3
    assert 'callback_data=f"v_model_{model}"' in source
    assert "TELEGRAM_SEEDANCE25_MENU_OK" in smoke
    assert "get_create_video_keyboard" in smoke
    assert "python -m scripts.smoke_happyfox_telegram_seedance25" in dockerfile
    assert "python scripts/smoke_happyfox_telegram_seedance25.py" not in dockerfile


def test_happyfox_login_gate_uses_active_brand() -> None:
    gate = Path("frontend/miniapp-v0/components/telegram-open-gate.tsx").read_text(
        encoding="utf-8"
    )
    assert "Открыть {BRAND_NAME} в Telegram" in gate
    assert "Открыть NEUROMIX" not in gate
