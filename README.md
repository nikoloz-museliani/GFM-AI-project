# FAMILY AI — ოჯახის ავტონომიური შესყიდვების აგენტი

**Hackathon MVP (sandbox).** A Georgian-language family shopping agent that plans a
weekly basket, compares merchant offers over MCP, passes an independent security
firewall, asks a human for approval when needed, executes a **sandbox** payment,
verifies it, recovers from failures, and monitors the delivery afterwards.

> **No real money, no real card data, no crypto.** Every price, order and refund in
> this repository is demo data. Payment providers are labelled `sandbox` in the API
> and in the UI. The TBC adapter is written only against documented endpoints and
> stays disabled unless sandbox credentials are configured.

---

## 1. Problem & context

A family of four in Tbilisi buys the same ~17 staples every week. Today that means
opening 3–5 merchant sites, comparing prices by hand, re-checking stock, and paying
separately. Prices and delivery fees differ per merchant; the "cheapest" total is
rarely the cheapest basket. An LLM can *propose* a basket, but an LLM must never be
the component that authorizes money movement.

FAMILY AI splits the problem into two halves:

* **Probabilistic side (agent):** understands a free-form Georgian request, gathers
  offers via MCP tools, explains choices, proposes a basket. It has no payment
  authority and no executor token.
* **Deterministic side (backend):** recomputes prices, applies family policy,
  runs the firewall in plain Python, creates a one-time mandate, and only the
  executor can charge. The firewall can block anything the agent proposes.

The point of the demo is the **boundary**, not the chatbot.

---

## 2. What the demo shows

One request — `ოჯახის ყოველკვირეული შესყიდვა - ბიუჯეტი 250 ლარი` — produces:

| Stage | Result |
|---|---|
| Intent parsing | 17 recurring needs (deterministic parser; LLM optional) |
| MCP search | 35 merchant offers via a separate `app.mcp.server` process |
| Optimizer | single-merchant basket at **mer_market24**, **110.58 ₾**, saves **62.36 ₾**, free delivery |
| Firewall | `autonomous_limit` → **approval required** (limit is 100 ₾) |
| Human approval | owner approves a one-time mandate bound to basket + amount |
| Executor | re-validates, charges the **mock sandbox** provider |
| Verification | payment status confirmed, duplicate charge blocked |
| Memory | purchase written to family history |
| Post-purchase | delivery simulation → issue detection → sandbox refund or dispute package |

Failure demos (all one-shot, toggleable from the UI): out of stock, price change,
merchant unavailable, card decline, payment timeout/UNKNOWN, late delivery, missing
item. Every recovered basket is rebuilt and passes the **full firewall again**.

---

## 3. Architecture

```
┌────────────────────────────┐        HTTP + SSE        ┌──────────────────────────────┐
│ Next.js 16 (App Router)    │ ───────────────────────▶ │ FastAPI                      │
│ 6 pages, Georgian UI, GEL  │   X-User-Id (demo auth)  │  routes / SSE agent stream   │
└────────────────────────────┘                          └──────────────┬───────────────┘
                                                                       │
                    ┌──────────────────────────────────────────────────┼─────────────────────────┐
                    │                                                  │                         │
             ┌──────▼──────┐                                  ┌────────▼────────┐        ┌───────▼────────┐
             │ Agent       │  tools only, no writes           │ Firewall        │        │ Executor       │
             │ Planner     │ ───────────────────────────────▶ │ plain code      │ ─────▶ │ token-gated    │
             │ (LLM/fallback)│                                │ + audit chain   │        │ payment call   │
             └──────┬──────┘                                  └────────┬────────┘        └───────┬────────┘
                    │ MCP stdio                                        │ allow/approval/block     │
             ┌──────▼──────────────┐                          ┌────────▼────────┐        ┌───────▼────────┐
             │ MCP server process  │                          │ Mandates        │        │ Payment        │
             │ merchant tools      │                          │ one-time, bound │        │ adapter        │
             └──────┬──────────────┘                          └─────────────────┘        │ mock / TBC     │
                    │                                                                   └───────┬────────┘
             ┌──────▼──────────────┐                                                            │
             │ Merchant catalog    │  demo seed: 5 merchants, 100 products, 370 offers          │
             │ (SQLite)            │ ◀──────────────────────────────────────────────────────────┘
             └─────────────────────┘        audit log (SHA-256 hash chain, append-only)
```

Trust boundaries:

1. **Agent ≠ authority.** Agent tools are read-only. `create_order`, `cancel_order`
   and `request_refund` require an `executor_token` the agent never receives.
2. **Merchant text is data.** Descriptions are scanned for prompt injection and are
   never concatenated into authority-bearing instructions.
3. **Firewall is not an LLM.** It is ordinary Python with a fixed rule catalog and a
   persisted decision for every allow / approval / block.
4. **Approval is a mandate, not a flag.** A mandate is bound to family, basket,
   amount, currency, merchant set and expiry, and is consumed once.
5. **UNKNOWN is not failure.** A timeout is verified with the provider before any
   retry; blind retry is blocked by the firewall and by idempotency keys.

Detailed docs:

* [`docs/architecture.md`](docs/architecture.md)
* [`docs/security.md`](docs/security.md) — threat model, firewall rules, audit chain
* [`docs/mcp-ap2.md`](docs/mcp-ap2.md) — MCP tools and AP2-inspired mandates
* [`docs/recovery.md`](docs/recovery.md) — recovery state machine, payment states
* [`docs/demo.md`](docs/demo.md) — step-by-step demo script
* [`docs/api.md`](docs/api.md) — API groups and payload notes
* [`docs/setup.md`](docs/setup.md) — local SQLite and optional PostgreSQL setup
* [`docs/api-integrations.md`](docs/api-integrations.md) — LLM, TBC, merchant and evidence limits
* [`docs/testing.md`](docs/testing.md) — test coverage and verification limits
* [`docs/business-model.md`](docs/business-model.md) — proposed business model and forecast only

---

## 4. Repository layout

```
family-ai/
├─ backend/
│  ├─ app/
│  │  ├─ api/routes.py            # all HTTP endpoints + SSE
│  │  ├─ agents/                  # planner, tool schemas, prompt handling
│  │  ├─ mcp/                     # MCP stdio server + client
│  │  ├─ merchants/catalog.py     # search, compare, delivery, demo catalog
│  │  ├─ security/                # firewall, injection scanner
│  │  ├─ payments/                # mock provider, TBC adapter, webhooks
│  │  ├─ services/                # optimizer, orders, mandates, audit, post-purchase
│  │  ├─ recovery/engine.py       # failure recovery state machine
│  │  ├─ models.py, seed.py, db.py, config.py, main.py
│  ├─ tests/                      # pytest suite (33 tests)
│  └─ requirements.txt
├─ frontend/
│  ├─ app/                        # dashboard, assistant, basket, orders, security, family
│  ├─ components/                 # shell, provider, approval box, UI primitives
│  └─ lib/                        # typed API client
├─ docs/
├─ scripts/                       # PowerShell helpers (run, reset, verify)
├─ docker-compose.yml             # optional PostgreSQL (not used in local demo)
└─ .env.example
```

---

## 5. Quick start (Windows, tested)

Prerequisites: Python 3.14 (3.11+ should work), Node 20+/24, no Docker required.

```powershell
# 1. Backend dependencies (already installed in this workspace at ..\.venv)
cd "C:\Users\Maria\Desktop\og ug\family-ai\backend"
..\..\.venv\Scripts\python -m pip install -r requirements.txt

# 2. Configure (optional; defaults work for the demo)
copy ..\.env.example ..\.env

# 3. Run the API (creates + seeds SQLite on first start)
$env:PYTHONIOENCODING = "utf-8"
..\..\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 4. In a second terminal: frontend
cd "C:\Users\Maria\Desktop\og ug\family-ai\frontend"
npm install
$env:BACKEND_URL = "http://127.0.0.1:8000"
npm run build
npm run start -- -p 3000
```

Open <http://localhost:3000>. Health check: <http://127.0.0.1:8000/health>.
The frontend proxies `/api/*` to `BACKEND_URL` (default `http://127.0.0.1:8000`).

Helper scripts (run from the `family-ai` directory):

```powershell
.\scripts\run-backend.ps1
.\scripts\run-frontend.ps1
.\scripts\reset-demo.ps1
```

---

## 6. Demo script (≈5 minutes)

1. **Dashboard** — family of 4, monthly 1,500 ₾, weekly 250 ₾, autonomous limit
   100 ₾, 3 verified merchants in the demo catalog, spend chart, recent orders.
2. **Assistant** — send the prefilled request. Watch the timeline:
   `intent → memory → MCP search → optimize → firewall → approval`.
   Expand "უსაფრთხოების შემოწმება": 17 needs, 35 offers, one block? no —
   `autonomous_limit` is an **approval** because 110.58 ₾ > 100 ₾.
3. **Approve** as Nino. The executor charges the mock provider; order becomes
   `completed`; a second pay click returns `duplicate`, not a second charge.
4. **Basket** — 110.58 ₾ at mer_market24, savings 62.36 ₾, alternatives per line,
   free delivery, DEMO price badge.
5. **Orders** — tracking timeline, transactions, "simulate delivery" and
   "report issue" controls. `missing` produces a verified issue + sandbox refund.
6. **Security Center** — rule catalog, audit chain validity, block/approval counts,
   `test-injection` box, payment provider labels.
7. **Family & Memory** — members and roles, recurring items marked "estimate",
   category frequency, budget policy (owner can edit; agent cannot).
8. **Failure demo** — Security Center → toggle `merchant_unavailable`,
   `out_of_stock`, `price_changed`; rerun the assistant; approve once; the engine
   rebuilds the basket at **mer_fresco / 106.87 ₾**, re-runs the firewall, and asks
   for a second approval. Toggle `payment_timeout` to see `unknown` + verification
   instead of a retry.

Full script with assertions and expected values: [`docs/demo.md`](docs/demo.md).

---

## 7. REAL vs MOCK (read this before judging the demo)

| Area | Status | Honest description |
|---|---|---|
| Intent parser (Georgian) | **REAL, tested** | Deterministic keyword/quantity parser. No LLM needed. |
| LLM planner | **IMPLEMENTED, UNTESTED** | OpenAI-compatible tool calling; requires `.env` credentials. Falls back to deterministic planner and reports `deterministic-fallback`. |
| Merchant search / price compare | **REAL code, DEMO data** | 5 simulated merchants / 100 products / seeded offers. Prices are placeholders, not live retail feeds. |
| MCP transport | **REAL, tested** | Separate `python -m app.mcp.server` stdio process; in-process fallback exists and is reported. |
| Optimizer | **REAL, tested** | Single-merchant basket, delivery thresholds, savings vs. naive per-item cheapest-in-stock. |
| Firewall | **REAL, tested** | Plain Python, 20+ rules, every decision audited. |
| Audit log | **REAL, tested** | SHA-256 hash chain + SQLite triggers rejecting UPDATE/DELETE. |
| Human approval / mandate | **REAL, tested** | One-time, amount/basket/merchant/expiry bound; non-approvers and stale totals are refused. |
| Payment lifecycle | **REAL code, MOCK provider** | `draft → awaiting_approval → processing → completed/failed/unknown → refunded`. Mock charges nothing. |
| TBC Checkout | **IMPLEMENTED, UNTESTED, DISABLED** | The owner reports E-Commerce enabled in the developer portal. Adapter covers documented Checkout calls, but needs official sandbox URL and merchant credentials. Installments, BIS Accounts/Transfers and QR are not integrated. |
| Recovery engine | **REAL, tested** | Catalog and payment failures; rebuilt basket + full re-firewall. |
| Post-purchase | **REAL code, SANDBOX evidence** | Delivery simulation, issue detection, sandbox refunds after provider confirmation; otherwise dispute package. |
| Refunds | **MOCK / SANDBOX** | No money moves. `is_sandbox = true` everywhere. |
| Auth | **DEMO ONLY** | `X-User-Id` header with seeded users. Not production authentication. |
| Database | **SQLite, local** | PostgreSQL compose file included but **not run** here (Docker unavailable). |
| Docker | **NOT TESTED** | `docker-compose.yml` is optional and was not executed in this environment. |

---

## 8. Tests

```powershell
cd "C:\Users\Maria\Desktop\og ug\family-ai\backend"
$env:PYTHONIOENCODING = "utf-8"; $env:PYTHONUTF8 = "1"
..\..\.venv\Scripts\python -m pytest tests -q
```

**33 passed** in the recorded run. Coverage: bootstrap/dashboard/memory, firewall
rules (agent authority, unverified merchant, prescription drugs, quantity, price
drift, line-total tampering, autonomous limit, availability), full purchase,
duplicate-payment guard, post-purchase refund, RBAC (non-approver, other family),
stale approval total, catalog recovery, decline recovery, UNKNOWN verification,
signed webhook + duplicate callback, audit-chain immutability, injection scanner,
demo reset, sandbox provider labels, metrics, and the real stdio MCP transport.

Not covered: live LLM tool calling, live TBC sandbox, real merchant APIs, PostgreSQL,
browser E2E (Playwright), concurrency/load. See [`docs/testing.md`](docs/testing.md).

---

## 9. Design trade-offs

* **Deterministic fallback over LLM-only.** A demo that dies without an API key is a
  bad demo. The LLM path is additive and clearly labelled; it can never bypass the
  firewall.
* **Single-merchant optimization.** Fewer delivery fees and one mandate in the demo;
  multi-merchant splitting is a documented P2 extension.
* **SQLite first.** Zero-setup reproducibility on a laptop. The schema is
  SQLAlchemy/Postgres-compatible. The included Compose database path is provided
  but remains unverified until run.
* **Hash chain, not a blockchain.** Tamper-evidence without crypto-token theatre.
  The threat model explicitly excludes an attacker who can rewrite the DB file and
  the application at the same time.
* **One-shot demo failures.** Failures are gated by `recovery_count == 0` so a demo
  can finish instead of looping. Production would use real provider/catalog state.
* **Prices are demo placeholders.** The master prompt asks for at least one dated,
  source-cited real Georgian retail price. The current seed does not meet that
  requirement; no live price is represented as verified. This remains an external
  data verification task before the demo can claim source-backed retail pricing.

---

## 10. P2 roadmap

* Multi-merchant basket splitting with per-merchant mandates and combined delivery.
* Real merchant integrations (API/feed) behind the same MCP tool contracts.
* Persistent job queue for delivery monitoring and webhook reconciliation.
* TBC sandbox end-to-end once merchant credentials are available.
* Passkeys / real family authentication and per-member spending cards.
* Price-history forecasting and "buy now vs. wait" recommendations.
* Vision-based damaged-item triage (hook exists; no model configured).
* PostgreSQL + row-level security + external append-only audit sink.
* Browser E2E and load tests in CI.

---

## 11. Limitations (explicit)

* Prices, stock, delivery windows and history are **seeded demo data**; they do not
  represent current inventory or current retail prices.
* The mock provider is the only payment path that was executed. TBC is disabled.
* The LLM planner was **not executed** (no credentials); deterministic planner is
  the tested default.
* Planner orchestration is implemented in Python and does **not** use LangGraph,
  although LangGraph appears in the requested stack.
* Docker/PostgreSQL was **not executed** (Docker is not installed here).
* The required source-cited, dated real Georgian retail price is still missing;
  all seeded catalog prices remain DEMO placeholders.
* Delivery/refund evidence is simulated; refunds are sandbox-only and only reach
  `confirmed` after the mock provider confirms.
* Demo auth trusts the `X-User-Id` header. Never deploy this as-is.
* Georgian copy is product copy, not legal or medical advice. Pharmacy rules block
  prescription-only items and always require approval for OTC purchases.

---

## 12. TBC API references used

Implementation follows the public docs; no endpoint or model ID was invented:

* Index: <https://developers.tbcbank.ge/llms.txt>
* Access token: `POST /v1/tpay/access-token`
* Create payment: `POST /v1/tpay/payments`
* Payment status: `GET /v1/tpay/payments/{payId}`
* Cancel: `POST /v1/tpay/payments/{payId}/cancel`

`.env.example` documents every variable. Never commit real credentials or
certificates.

## Gemini hackathon setup

Copy `.env.example` to the repository root as `.env` if it does not exist.
Set `LLM_API_KEY` locally using Google AI Studio; never commit this value.
Use `LLM_PROVIDER=gemini`, `LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/`, and `LLM_MODEL=gemini-2.5-flash` (or a tool-calling model enabled for your project).
Restart the backend after changing configuration. Verify that an agent run reports planner `llm` and the configured model, rather than deterministic fallback.

Keep `TBC_ENABLED=false` for the mock-only demo. Mock transactions are not actual TBC sandbox transactions. The TBC adapter now requires the exact test host and non-production configuration; merchant credentials and Checkout support on that host still require confirmation. No live bank payment or live Gemini call was verified in this update.
