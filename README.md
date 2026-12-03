# Telegram Access Shop · Практика

[Русский](README.ru.md) · [UI licenses](THIRD_PARTY_NOTICES.md)

A working course purchase demo: inspect the syllabus and free preview, confirm
checkout without charges, then play the purchased video lessons inside the shop.
The sample course is **Product Photos on Your Phone**, with three original
32-second demonstration lessons and captions. This is a demonstration project,
not a client case or a commercial training program.

The default storefront is the guided course journey. Python/Django, PostgreSQL 17
and the Telegram Mini App share the same orders and access checks. Each video and
caption request verifies the buyer and paid access. Telegram opens the purchased
course directly from the bot; old purchases remain in the buyer's history.

![Course purchase](docs/guided-purchase.png)

![Purchased lesson](docs/course-lesson.png)

## Run

```sh
docker compose up --build
```

Open http://127.0.0.1:8097/. No accounts or payment credentials are needed for
the browser demo. It uses real PostgreSQL and server-side access checks;
payment events are explicitly simulated. Each browser session gets its own
workspace and seller dashboard. Downloads contain small fictional examples.

The public catalog contains three mini-courses on product photos, product videos,
and product listings. Each comes with a cover, a free excerpt and its own lesson
access. Earlier technical fixtures
are retired automatically only when they still match the original demo values;
merchant edits and old purchase downloads are preserved. For compatibility tests,
`python manage.py seed_catalog --include-legacy` enables the earlier fixtures.
`/?advanced=1` opens the full seller and payment-testing interface. Temporary
anonymous demo sessions are cleaned after two days; Telegram purchase history is
retained.

The course illustration was generated for this demo. Video assets are bundled
with the public source for reproducibility; the application endpoints enforce
purchase ownership. The free twelve-second preview is public by design.

## Telegram bot

The bot has two independent switches: Telegram's environment and payment simulation.
The safe default is `TELEGRAM_DEMO_MODE=1`: no Stars invoice is sent, and every
checkout explicitly says that no Stars are debited. Confirming a demo purchase
grants real downloadable ZIPs; cancellation, order history and manual renewal work.

| Use | TELEGRAM_TEST_MODE | TELEGRAM_DEMO_MODE |
| --- | --- | --- |
| Public demo with an ordinary BotFather bot | `0` | `1` |
| Native test Stars with a test-environment bot | `1` | `0` |
| Real Stars (merchant setup required) | `0` | `0` |

1. Copy `.env.example` to `.env`, add `TELEGRAM_TOKEN` from your own bot.
2. Set both switches using the table. Android users can use the public demo.
3. Configure `SUPPORT_CONTACT`. Set your own `SECRET_KEY` for bot-only operation.
4. Run `docker compose --profile telegram up --build` and send `/start` to that bot.

Native payments use Stars (`XTR`), an empty provider token and one price item.
In this mode, delivery requires `successful_payment`; pre-checkout validates the
buyer, amount, currency and invoice lifetime. Demo buttons cannot settle native
orders. The same buyer has separate demo and Stars workspaces and histories.
Demo receipts use a `demo:` prefix and their audit records explicitly disclose
simulation. A verified late native receipt is still handled after a mode switch.

Native test Stars require a separate bot created with BotFather inside the
[Telegram test environment](https://core.telegram.org/bots/webapps#using-bots-in-the-test-environment).
Registering a new test account can require the official iOS app; Desktop/Web login
alone does not guarantee registration ([TDLib maintainer explanation](https://github.com/tdlib/td/issues/3370)).

The adapter calls `/bot<token>/test/METHOD_NAME` when `TELEGRAM_TEST_MODE=1`. Real Telegram
access requires that external account and token. Automated tests use a fake
Bot API client; a live test payment is not claimed without those credentials.
No Telegram token is included in this repository. Browser simulation never
calls Telegram and never debits Stars. `/terms`, `/support` and `/paysupport`
are implemented. Before accepting real money, replace the demonstration
content and terms, configure merchant support and verify the full live flow.

See [Telegram's digital payments documentation](https://core.telegram.org/bots/payments-stars).
Checked 1 December 2026. Cards/SBP for digital goods inside Telegram are not
implemented. This MVP has a fixed access period, not automatic recurring billing.

## Telegram Mini App

`/miniapp/` is a light mobile storefront with product previews, category filters
and search. Categories are stored on products, can be edited in Django admin,
and are returned by the shared catalog API with active-product counts.
The seven fictional products include real downloadable examples; the original
SKUs/prices and existing purchases are preserved when categories are migrated.
It uses the same buyer workspace and orders as the chat bot. Signed Telegram
`initData` is verified on every request using HMAC-SHA-256 and a one-hour age limit;
user IDs from JavaScript or browser sessions are never trusted. Opening the page
outside Telegram shows an entry message and does not expose orders.

1. Deploy this service behind HTTPS, including its `/miniapp/` and `assets/` paths.
2. Set `TELEGRAM_WEBAPP_URL` to the full public `/miniapp/` URL and
   `TELEGRAM_BOT_USERNAME` to the bot's username without `@`.
3. Give both the web service and the polling bot the same token, payment mode and
   database. Keep one polling process per token.
4. Run `docker compose exec bot python manage.py configurebot` to set the menu.
   New `/start` replies also include an inline Mini App button.

Demo checkout explicitly charges nothing. Native checkout uses `createInvoiceLink`
and `Telegram.WebApp.openInvoice`; access still requires a server-side receipt.
The “Get ZIP in chat” action rechecks ownership/expiry and sends the real archive
to the verified buyer via the bot. Browser-only controls such as time travel,
seller data and reset are not exposed by the Mini App API. The official SDK is
loaded from `telegram.org`; brand fonts are local and include their OFL licenses.

The Mini App API uses a signed authorization header instead of session cookies;
it allows no cross-origin requests. Its frame policy allows Telegram Web while
the standalone storefront retains its same-origin frame restriction.

For servers where Telegram is unreachable, use `TELEGRAM_API_URL` for your trusted
Bot API relay or `TELEGRAM_PROXY` for an HTTP proxy. Both JSON requests and ZIP
uploads use the same route. Error messages omit tokens, request URLs and proxy
credentials. `WEB_CONCURRENCY=1` reduces web-worker memory on a small VPS.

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
The bot process should have one polling instance per token and a separate database
per bot/environment. Failed Telegram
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

Mini App browser checks use the fixed fake token `123:miniapp-test-token` in a
separate QA instance, never the owner's token. Set `TELEGRAM_TOKEN` to that value
for the QA server, then run `node tests/miniapp-browser.mjs`. The official SDK is
stubbed only in browser tests; server-side signature checks and purchases are real.

Backend tests cover payments, concurrent replay, downloads, expiry, renewal,
isolation, CSRF, reset generation and Bot API messages. Browser checks exercise
the complete purchase and seller flows at desktop, mobile and short heights,
and run axe WCAG A/AA checks. CI also builds and publishes the versioned image.

## Source map

`shop/services.py` owns orders, receipts, grants and downloads; `shop/views.py`
contains the demo-only HTTP API; `shop/telegram.py` is the real Bot API adapter;
`runbot` polls Telegram; `shop/catalog.py` contains fictional downloadable files.
The storefront adapts Start Bootstrap Shop Item 5.0.6 (Bootstrap 5.2.3, MIT):
product gallery, purchase panel, order summary and a course library. The Mini App
uses the same visual language. Upstream CSS and licenses are vendored locally;
the advanced seller interface retains Tabler 1.7.5. The Mini App loads
the official Telegram SDK; the standalone storefront has no remote assets.
No analytics, client data or invented commercial results. The fictional course
cover is AI-generated; see THIRD_PARTY_NOTICES.md for asset provenance.

MIT.
