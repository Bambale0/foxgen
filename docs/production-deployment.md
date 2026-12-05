# HappyFox production deployment

Production source of truth: `Bambale0/foxgen:main`.

This document describes the accepted production path. Historical NEUROMIX service names, `tanyapi` branch instructions and old domains are not valid HappyFox deploy commands.

## Production identity

```text
Product:          happyfox
Production host:  neuron (94.26.90.168)
API:               https://api.happy-fox.online
Telegram Mini App: https://app.happy-fox.online/mini-app/
MAX Mini App:      https://max.happy-fox.online/mini-app/
Landing:           https://happy-fox.online
Compose project:   foxgen-happyfox
Container:        foxgen-happyfox-bot
Database:         happyfox_cutover
Redis prefix:     foxgen_happyfox
Branch:           main
```

Runtime secrets and host-specific paths are supplied through production environment/GitHub configuration and must not be committed.

## Preconditions

Before deploy:

- exact `main` SHA has successful CI;
- production environment passes `scripts/validate_happyfox_env.py`;
- PostgreSQL/Redis are HappyFox-isolated;
- public domain/TLS are valid;
- provider/payment credentials selected for runtime are complete;
- no NEUROMIX/Tanya domains or shared data plane are configured;
- deployment SSH uses pinned host keys;
- .env.happyfox.runtime contains a valid Telegram bot token, KIE.ai API key, and the selected payment-provider credentials;
- the initial Let’s Encrypt certificate and HappyFox Nginx vhost exist for all four public hostnames.

Before the first application deploy, provision TLS on neuron with the host bootstrap helper at /root/finish_happyfox_tls.sh. Set CERTBOT_EMAIL to an operator-controlled renewal address; the helper verifies the HTTP-01 challenge path, issues one certificate covering API/App/MAX/landing, installs a renewal reload hook, and checks that App/MAX static revisions match. The deployment script refuses to start the bot unless the certificate, Nginx site and direct Telegram Bot API egress are ready.

Each deploy starts the isolated PostgreSQL/Redis data plane, runs scripts/prepare_happyfox_production.py to take a pre-cutover PostgreSQL dump and ensure the happyfox_cutover database/schema, canonicalizes the runtime origins, then validates the protected environment before building or starting the application.

## Deployment workflow

Canonical workflow:

```text
.github/workflows/deploy-production.yml
```

Expected sequence:

```text
main CI success
 -> resolve verified SHA
 -> validate deployment configuration
 -> checkout exact SHA
 -> verify repository provenance
 -> configure pinned SSH
 -> pin dedicated HappyFox SSH host
 -> isolated runtime preflight
 -> deploy exact backend + static Mini App/landing
 -> reconcile Telegram webhook + Mini App menu and MAX subscription + quick commands
 -> public health/revision/payment-webhook smoke
 -> publish deployment status
```

Never deploy an arbitrary branch head or dirty server checkout.

## Neironych Primary provider routing

The partner adapter is fail-closed. Merely deploying the code or placing the secret
does not move traffic. The current live catalogue contains 54 model IDs: 33 text,
12 image and 9 video. The dated live response and endpoint map are retained in
docs/providers/neironych-models-20261205.json and
docs/providers/neironych-model-endpoints-20261205.json.

Protected runtime configuration:

~~~dotenv
NEURONYCH_API_ENABLED=1
NEURONYCH_API_KEY_FILE=/run/secrets/neironych_api_key
~~~

NEURONYCH_API_KEY is supported when a protected secret file cannot be mounted.
New configuration should use the NEURONYCH_* spelling. The API key must never be
stored in the DB-backed routing setting.

Routine routing is DB-backed and audited through the Telegram admin command:

~~~text
/neironych
/neironych media on
/neironych text on
/neironych model glm-5.3-flash
/neironych model gpt-6.2-sol
/neironych route banana_pro nano-banana-pro
/neironych route flux_pro gpt-image-2.6-flare
/neironych route seedance_2_5 kling-4.0
/neironych routes
~~~

/neironych model selects a text model. /neironych route assigns any live image
model to an image product or any live video model to a video product; cross-family
routes are rejected. The existing product UI, wallet charge/refund flow, retail
prices, balances, history and channel ownership remain authoritative.

media on succeeds only when the protected key is loaded and the live /v1/models
catalogue contains all 21 image/video models. text on requires all 33 text models.
Every request also checks the live catalogue. If an enabled route's model is missing
or the provider is unavailable, the request fails closed; it is not silently sent to
KIE or another provider.

Model-specific parameters are not normalized across families: Claude uses Messages;
GPT/Grok text uses Responses where documented; other text models use Chat
Completions. GPT Image, Nano Banana and Seedream have separate size/quality/reference
limits. Video contracts validate each model's duration, resolution, aspect ratio,
reference limits, frame/edit modes and audio controls before submission.

Schema migration v4 upgrades the previous DB-backed provider setting from version 1
to version 2 and adds the per-product model-route map. It preserves current enable
flags and actor metadata, normalizes a retired text model to the active default, and
does not change user balances, transactions, generation records or retail prices.

The live model catalogue does not authorize new customer-facing products or tariffs.
New models can be selected by an admin route, but adding new paid menu items requires
a separate tariff/UI review. gpt-5.6-luna is retained only for reconciliation of
previously persisted operations and is not selectable for new requests.

Unknown synchronous image/text submission outcomes are held for reconciliation and
are never silently retried against another provider. Video retries reuse the exact
persisted request body and idempotency key. Authenticated video content is downloaded
from the configured API origin with redirects disabled before normal HappyFox delivery.
GET /v1/balance is read-only and does not create a paid operation.

Current runtime state (2026-12-05): the partner key is provisioned in
/opt/happyfox/repo/.env.happyfox.runtime with mode 0600, NEURONYCH_API_ENABLED=1,
and authenticated read-only GET /v1/balance returned HTTP 200. No paid generation
was submitted. The production bot container is currently stopped and the
happyfox_cutover database remains empty pending the exact-main deploy and verified
legacy restore gates. Keep DB-backed text/media routes off until schema migration
v4 has completed and the admin explicitly enables the required route family.

The 2026-12-05 legacy media preflight against an isolated restored database found
9 references to the retired media origin and 8 missing files (7 PNG, 1 MP4).
The retained media archive is checksummed but incomplete; no old-origin URL rewrite
or production startup is allowed until every referenced file is recovered. A local
search on neuron found no additional Foxgen media archive or matching file copies.
The production environment validator also currently requires BOT_TOKEN,
KIE_AI_API_KEY, YOOKASSA_SHOP_ID and YOOKASSA_SECRET_KEY; the YooKassa secret
provided in chat has not been installed because the host rejected the secure write path.

## Runtime validation

Post-deploy checks should include:

```text
container/service healthy
$HAPPYFOX_API_ORIGIN/health succeeds
Mini App static revision equals expected SHA
public landing checks validate https://happy-fox.online
PostgreSQL 17 reachable and pre/post backup verified
Redis namespace isolated
happyfox-docker-prune.timer enabled and waiting
Telegram webhook URL is $HAPPYFOX_API_ORIGIN/webhook
Telegram pending_update_count = 0 and last_error_message is empty
Telegram native chat menu type = commands
MAX has exactly one subscription, matching the configured MAX_WEBHOOK_URL
MAX native quick commands are /start, /feed, /prompts, /help, /ref, /earn
YooKassa/provider webhook routes are live
```

### Direct Telegram webhook

The HappyFox application, data plane, Telegram webhook ingress and outbound Bot API calls run directly on `neuron` (`94.26.90.168`). No APiX relay or SSH tunnel is part of the production path.

```dotenv
TELEGRAM_WEBHOOK_URL=$HAPPYFOX_API_ORIGIN/webhook
TELEGRAM_WEBHOOK_IP_ADDRESS=94.26.90.168
```

`setWebhook` must use `drop_pending_updates=False`. The API hostname `api.happy-fox.online` resolves to the neuron origin and its Let's Encrypt certificate is maintained on neuron by the local Certbot renewal timer. Nginx terminates TLS and proxies to the HappyFox backend on `127.0.0.1:1888`. Verify outbound `api.telegram.org:443` connectivity from neuron before reconciling the webhook.

After each deploy, the system menu must be reconciled to the native quick-command launcher (`MenuButtonCommands`). The registered quick commands are `/photo`, `/video`, `/music`, `/motion`, `/feed`, `/trends`, `/balance`, `/start`; creator commands must interrupt stale FSM/assistant state and route directly to their product flow.

CI already validates production Docker image/runtime imports before the deploy workflow is allowed to act.
Neuron must provide Docker Engine, Docker Compose v2 and the Docker Buildx CLI plugin; the deploy script checks all three before changing the runtime.

### Docker/containerd retention

Neuron runs `happyfox-docker-prune.timer` once per day. Its service removes only stopped Foxgen containers and unused Foxgen release images older than five days (`120h`). It does not prune other projects, images without the Foxgen source label, or the shared BuildKit cache.

The cleanup must never call `docker volume prune`, `docker builder prune`, or pass `--volumes`. PostgreSQL and Redis named volumes are persistent production data; MinIO is optional and is started only with the explicit `minio` Compose profile.

Canonical implementation:

```text
scripts/happyfox_docker_prune.sh
deploy/systemd/happyfox-docker-prune.service
deploy/systemd/happyfox-docker-prune.timer
```

Production deploy installs and enables these units idempotently. The script logs disk usage before and after cleanup plus Docker disk accounting; inspect it with `journalctl -u happyfox-docker-prune.service`.


## Instagram deployment state

Instagram implementation can be present in the production image while the channel remains disabled.

Safe default:

```dotenv
INSTAGRAM_ENABLED=0
```

When disabled, `bot/internal_api.py` does not register Instagram webhook routes/worker.

### Activating Instagram live

Configure outside Git:

```dotenv
INSTAGRAM_ENABLED=1
INSTAGRAM_APP_ID=...
INSTAGRAM_APP_SECRET=...
INSTAGRAM_VERIFY_TOKEN=...
INSTAGRAM_ACCESS_TOKEN=...
INSTAGRAM_IG_USER_ID=...
INSTAGRAM_API_VERSION=v24.0
INSTAGRAM_WEBHOOK_PATH=/instagram/webhook
INSTAGRAM_SUBSCRIBED_FIELDS=messages,messaging_postbacks,comments
```

Before flipping the flag:

1. Meta app/account access is ready for Instagram Login.
2. Required permissions are granted.
3. Public HTTPS webhook points to this HappyFox production origin.
4. GET verification succeeds.
5. Invalid HMAC POST is rejected; valid signed POST is accepted.
6. `subscribed_apps` contains required fields.
7. YooKassa/Lava top-up flow is configured for paid Instagram actions.
8. Telegram CryptoBot configuration is left untouched unless a separate Telegram task explicitly changes it.

After enabling and deploying, smoke both languages and both creator branches.

## Instagram live smoke

Minimum:

```text
RU Direct -> Фото -> reference -> prompt -> first free result
EN Direct -> Photo -> English result/copy
Second photo -> linked balance/payment confirmation
Video -> immediate paywall before reference
Top-up -> Telegram -> YooKassa path
Top-up -> Telegram -> Lava Top card/SBP path
Return -> Продолжить/Continue -> video reference requested
Comment acquisition -> private invite -> Direct Photo/Video chooser
Duplicate webhook -> no duplicate charge/provider task/delivery
```

Do not perform a real paid generation in smoke unless production change control permits it; provider/payment sandbox or controlled low-value account may be used when available.

## Rollback

### General rollback

Redeploy a previously verified HappyFox `main` SHA compatible with current schema/data.

Do not restore a NEUROMIX database/runtime as rollback target.

### Instagram-only containment

If Instagram is unhealthy while Telegram is healthy:

```dotenv
INSTAGRAM_ENABLED=0
```

Redeploy/restart the same verified application version. This removes Instagram route registration while preserving Telegram/Mini App functionality.

## Payment safety

Instagram paid flow reuses the shared HappyFox ledger and existing YooKassa/Lava production handlers. There is no independent Instagram balance.

Provider presentation:

- Instagram handoff: YooKassa + Lava Top;
- Telegram general balance menu: configured Telegram providers, including CryptoBot when enabled.

Do not globally delete a Telegram provider to satisfy an Instagram UX requirement.

## Release evidence

Record for every significant production deployment:

```text
PR number
PR exact head SHA + CI run
main merge SHA + CI run
production deploy run
health/revision result
channel-specific smoke result
```

## Related docs

- `happyfox-production-cutover.md`
- `happyfox-handoff.md`
- `environment.md`
- `instagram-channel.md`
- `development-deployment.md`
- `../QA_AUDIT_CHECKLIST.md`

### MAX subscription verification

`scripts/check_max_connectivity.py` requires exactly one configured canonical
subscription, as well as the native quick-command contract. An extra historical
endpoint fails deployment verification: two listeners on the same HappyFox bot
can process the same update independently. The check never deletes subscriptions.
Before changing a binding, verify the native bot identity, preserve subscription
metadata outside Git, and target only the identified obsolete HappyFox binding.
Subscription secrets are not returned by MAX; restoration needs the receiving
service's original secret and a POST subscription request. Never clean bindings
on another bot or rotate credentials as an automatic remedy.
