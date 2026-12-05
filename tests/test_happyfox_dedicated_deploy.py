from pathlib import Path


def test_dedicated_deploy_pins_four_public_origins_and_runtime_db() -> None:
    deploy = Path("scripts/deploy_happyfox_dedicated.sh").read_text(encoding="utf-8")

    assert 'API_ORIGIN="${HAPPYFOX_API_ORIGIN:-}"' in deploy
    assert 'APP_ORIGIN="${HAPPYFOX_APP_ORIGIN:-}"' in deploy
    assert 'MAX_APP_ORIGIN="${HAPPYFOX_MAX_APP_ORIGIN:-$APP_ORIGIN}"' in deploy
    assert 'LANDING_ORIGIN="${HAPPYFOX_LANDING_ORIGIN:-}"' in deploy
    assert "happy-fox.online" not in deploy
    assert "HAPPYFOX_DATABASE_NAME:-happyfox_cutover" in deploy
    assert "recover_happyfox_channel_runtime.py" in deploy
    assert "scripts/prepare_happyfox_production.py" in deploy
    assert 'HAPPYFOX_PUBLIC_ORIGIN="$API_ORIGIN"' in deploy
    infra_index = deploy.index("docker compose -f compose.infra.yml up -d")
    prepare_index = deploy.index("scripts/prepare_happyfox_production.py")
    validate_index = deploy.index("scripts/validate_happyfox_env.py")
    backend_index = deploy.index("docker compose -f compose.backend.yml up -d --no-build bot")
    assert infra_index < prepare_index < validate_index < backend_index
    assert "/etc/letsencrypt/live/happyfox/fullchain.pem" in deploy
    assert "https://api.telegram.org/" in deploy
    assert deploy.index("fullchain.pem") < backend_index
    assert "install_russian_trusted_ca.sh" in deploy
    assert "check_max_connectivity" in deploy
    assert "chown -R 10001:10001" in deploy
    assert "ensure_telegram_webhook.py" in deploy
    assert "TELEGRAM_WEBHOOK_URL" in deploy
    assert "TELEGRAM_WEBHOOK_IP_ADDRESS" in deploy
    assert 'NEXT_PUBLIC_MINIAPP_API_ORIGIN=$API_ORIGIN' in deploy
    assert "HAPPYFOX_TELEGRAM_WEBHOOK_IP:-94.26.90.168" in deploy
    workflow = Path(".github/workflows/deploy-production.yml").read_text(encoding="utf-8")
    assert "HAPPYFOX_TELEGRAM_WEBHOOK_IP" in workflow
    assert "HAPPYFOX_LANDING_ORIGIN" in workflow
    assert "API_ORIGIN: 'https://api.happy-fox.online'" in workflow
    assert "APP_ORIGIN: 'https://app.happy-fox.online'" in workflow
    assert "MAX_APP_ORIGIN: 'https://max.happy-fox.online'" in workflow
    assert "LANDING_ORIGIN: 'https://happy-fox.online'" in workflow
    assert 'HAPPYFOX_LANDING_ORIGIN="$landing_origin"' in workflow
    assert 'HAPPYFOX_TELEGRAM_WEBHOOK_IP="$telegram_webhook_ip"' in workflow
    assert "LANDING_ORIGIN: 'https://happy-fox.online'" in workflow
    assert 'if [ -n "$LANDING_ORIGIN" ]; then' in workflow
    assert 'echo "- Landing: \\`$LANDING_ORIGIN/\\`"' in workflow
    assert "Separate landing: not configured" in workflow
    assert 'values["TELEGRAM_WEBHOOK_URL"] = f"{api}/webhook"' in deploy
    assert 'telegram_webhook_url = values.get("TELEGRAM_WEBHOOK_URL", "").strip()' not in deploy
    assert 'values["TELEGRAM_WEBHOOK_IP_ADDRESS"] = telegram_webhook_ip' in deploy
    assert 'values["PERSIST_PROVIDER_RESULTS"] = "1"' in deploy
    assert 'origin_url="$(git remote get-url origin)"' in deploy
    assert 'git ls-remote "$origin_url" refs/heads/main' in deploy
    assert "docker compose version" in deploy
    assert "docker buildx version" in deploy
    assert "gh auth" not in deploy
    assert "GITHUB_REPO" not in deploy
    assert '"$API_ORIGIN/yookassa/webhook"' in deploy
    assert '/var/www/happyfox-landing/mini-app/${seo_file}' in deploy
    assert '/var/www/happyfox-landing/${seo_file}' in deploy
    assert '$LANDING_ORIGIN/robots.txt' in deploy
    assert '$LANDING_ORIGIN/sitemap.xml' in deploy
    assert 'Sitemap: ${LANDING_ORIGIN}/sitemap.xml' in deploy
    assert '<loc>${LANDING_ORIGIN}/</loc>' in deploy
    assert 'if [[ -n "$LANDING_ORIGIN" ]]; then' in deploy
    assert "backup_db.sh" in deploy
    assert "scripts/happyfox_docker_prune.sh" in deploy
    assert "happyfox-docker-prune.service" in deploy
    assert "happyfox-docker-prune.timer" in deploy
    assert "systemctl enable --now happyfox-docker-prune.timer" in deploy
    assert '--build-arg "NEXT_PUBLIC_MINIAPP_ORIGIN=$APP_ORIGIN"' in deploy


def test_happyfox_runtime_uses_configurable_public_dns() -> None:
    compose = Path("compose.backend.yml").read_text(encoding="utf-8")

    assert "HAPPYFOX_DNS_PRIMARY:-1.1.1.1" in compose
    assert "HAPPYFOX_DNS_SECONDARY:-8.8.8.8" in compose



def test_production_workflow_targets_neuron_without_server_side_gh() -> None:
    workflow = Path(".github/workflows/deploy-production.yml").read_text(encoding="utf-8")

    assert "94.26.90.168" in workflow
    assert "/opt/happyfox/repo" in workflow
    assert "SHA256:PnE3gIjCGmuMMnVJGzPcUm4v5BHLSg4U5MLMBOkfHYc" in workflow
    assert "Sync exact main on HappyFox host" in workflow
    assert "gh auth" not in workflow
    assert "public git ls-remote + exact main SHA verification" in workflow
    assert "git ls-remote" in workflow
    sync_step = workflow.split("Sync exact main on HappyFox host", 1)[1].split("Deploy exact HappyFox commit to dedicated host", 1)[0]
    assert "gh api" not in sync_step
    assert "deploy_happyfox_dedicated.sh" in workflow
    assert "2.27.160.11" not in workflow
    assert "HAPPYFOX_DATABASE_NAME=happyfox_cutover" in workflow
    assert "DEPLOY_KNOWN_HOSTS" not in workflow
    assert "ssh-keyscan" in workflow
    assert "HAPPYFOX_RUNTIME_ENV" not in workflow
    assert "Sync protected HappyFox runtime overlay" not in workflow


def test_telegram_webhook_reconciliation_preserves_pending_updates() -> None:
    script = Path("scripts/ensure_telegram_webhook.py").read_text(encoding="utf-8")

    assert "set_webhook" in script
    assert '"drop_pending_updates": False' in script
    assert "get_webhook_info" in script
    assert "set_chat_menu_button" in script
    assert "MenuButtonCommands" in script
    assert "MenuButtonDefault" in script
    assert "MenuButtonWebApp" not in script
    assert "WEBHOOK_HOST" in script
    assert "TELEGRAM_WEBHOOK_URL" in script
    assert "WEBHOOK_SECRET_TOKEN" in script
    assert "INTERNAL_API_SECRET" in script
    assert "TELEGRAM_WEBHOOK_IP_ADDRESS" in script
    assert "secret_token" in script
    assert "ip_address" in script


def test_russian_trusted_ca_is_installed_without_tls_bypass() -> None:
    installer = Path("scripts/install_russian_trusted_ca.sh").read_text(encoding="utf-8")
    dockerfile = Path("Dockerfile").read_text(encoding="utf-8")

    assert "Russian_Trusted_Root_CA.crt" in installer
    assert "Russian_Trusted_Sub_CA.crt" in installer
    assert "Russian Trusted Root CA" in installer
    assert "Russian Trusted Sub CA" in installer
    assert "update-ca-certificates" in installer
    assert "openssl verify" in installer
    assert "/usr/local/share/ca-certificates/" in installer
    assert "--insecure" not in installer
    assert " -k " not in installer

    assert "COPY deploy/certs/ /usr/local/share/ca-certificates/rus/" in dockerfile
    assert "RUN update-ca-certificates" in dockerfile


def test_max_connectivity_smoke_uses_authenticated_client_and_system_tls() -> None:
    script = Path("scripts/check_max_connectivity.py").read_text(encoding="utf-8")

    assert "MaxSettings.from_env()" in script
    assert "MaxClient(settings)" in script
    assert "get_subscriptions()" in script
    assert "max_api_ok=1" in script
    assert "ssl=False" not in script
    assert "CERT_NONE" not in script


def test_minio_is_optional_in_happyfox_infrastructure() -> None:
    compose = Path("compose.infra.yml").read_text(encoding="utf-8")

    assert "  minio:\n    profiles:\n      - minio" in compose