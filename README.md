# Telegram Access Shop · Практика

[Русский](README.ru.md) · [Tabler attribution](THIRD_PARTY_NOTICES.md)

A working digital-goods shop: pick a template pack or a 30-day library pass,
pay, download a real ZIP and inspect the same order in the seller dashboard.
Python/Django, PostgreSQL 17 and a Telegram Stars Bot API adapter share one
order and access service. This is a demonstration project, not a client case.

![Storefront](docs/storefront.webp)

## Run

```sh
docker compose up --build
```

Open http://127.0.0.1:8097/. No accounts or payment credentials are needed for
the browser demo. It uses real PostgreSQL and server-side access checks;
payment events are explicitly simulated. Each browser session gets its own
workspace and seller dashboard. Downloads contain small fictional examples.

The products are two permanent template packs (49/79 test Stars) and a library
pass (149 test Stars). A pass lasts 30 days and is renewed **manually**. Another
purchase extends the current end date; replaying the same payment does not.

## Telegram bot

Digital goods inside Telegram use Stars (`XTR`), an empty provider token and
exactly one price item. Goods are delivered only after `successful_payment`;
pre-checkout checks the buyer, currency, amount and invoice lifetime.

1. Create a separate bot with BotFather in the [Telegram test environment](https://core.telegram.org/bots/webapps#using-bots-in-the-test-environment).
2. Copy `.env.example` to `.env`, add `TELEGRAM_TOKEN`, keep `TELEGRAM_TEST_MODE=1`.
3. Configure `SUPPORT_CONTACT`. Set your own `SECRET_KEY` for bot-only operation.
4. Run `docker compose --profile telegram up --build` and send `/start` to that bot.

The adapter calls `/bot<token>/test/METHOD_NAME` in test mode. Real Telegram
access requires that external account and token. Automated tests use a fake
Bot API client; a live test payment is not claimed without those credentials.
No Telegram token is included in this repository. Browser simulation never
calls Telegram and never debits Stars. `/terms`, `/support` and `/paysupport`
are implemented. Before accepting real money, replace the demonstration
content and terms, configure merchant support and verify the full live flow.

See [Telegram's digital payments documentation](https://core.telegram.org/bots/payments-stars).
Checked 1 December 2026. Cards/SBP for digital goods inside Telegram are not
implemented. This MVP has a fixed access period, not automatic recurring billing.

## Payment consistency

- PostgreSQL transactions lock the workspace and serialize grants/renewals.
- Charge IDs are unique. Replays produce one grant and one paid event.
- A second distinct charge for an already paid order is recorded for merchant
  review and does not issue another grant. It is not automatically refunded.
- A verified Telegram receipt takes precedence over a local expiry/cancel race;
  closed invoices reject new pre-checkouts. Browser simulation does not fabricate
  successful receipts for expired invoices.
- Price and access period are snapshotted at order creation.
- ZIP downloads check ownership, payment and access expiry on every request.
- Reset increments a server generation, rejecting in-flight stale mutations.

## Operations

The demo dashboard exposes only the visitor's workspace. The real merchant
uses Django admin with an authenticated staff account:

```sh
docker compose exec web python manage.py createsuperuser
```

Open `/admin/`. Orders and audit records are read-only; product prices and
availability can be edited. Back up the `shop_data` PostgreSQL volume for real
orders. Run `python manage.py purge_demo` daily: it removes only demo workspaces
older than two days and expired Django sessions. It also runs on web startup.
The bot process should have one polling instance per token. Failed Telegram
requests keep the polling cursor for retry; grants remain idempotent.

For embedding under a reverse proxy, set `APP_PREFIX=play/telegram-access-shop`,
preserve that prefix when proxying, and set `ALLOWED_HOSTS`,
`CSRF_TRUSTED_ORIGINS`, `SECURE_COOKIES=1`. `?embedded=1` hides the inner navigation;
the parent can switch panels/reset through same-origin `access-shop:*` messages.
The application serves its collected static assets; production can offload
`assets/` to a static server. `/health` checks PostgreSQL connectivity.

## Checks

```sh
docker compose exec web python manage.py test --noinput
npm ci
npx playwright install chromium
BASE_URL=http://127.0.0.1:8097/ node tests/browser.mjs
```

Backend tests cover payments, concurrent replay, downloads, expiry, renewal,
isolation, CSRF, reset generation and Bot API messages. Browser checks exercise
the complete purchase and seller flows at desktop, mobile and short heights,
and run axe WCAG A/AA checks. CI also builds and publishes the versioned image.

## Source map

`shop/services.py` owns orders, receipts, grants and downloads; `shop/views.py`
contains the demo-only HTTP API; `shop/telegram.py` is the real Bot API adapter;
`runbot` polls Telegram; `shop/catalog.py` contains fictional downloadable files.
Tabler 1.7.5 components are vendored with the MIT license. No remote assets,
analytics, generative artwork, client data or invented commercial results.

MIT.
