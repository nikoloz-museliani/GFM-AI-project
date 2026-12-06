# GFM — Georgian Family Shopping Agent

**Hackathon MVP · AI-assisted family shopping and financial safety**

GFM helps Georgian families plan groceries and eligible pharmacy purchases, compare prices and delivery across a curated merchant catalog, and complete simulated purchases within a family-defined budget.

> Demo only: catalog prices, stock, delivery and payments are simulated. No real money moves. TBC Checkout adapter is implemented but disabled by default; real sandbox connectivity and financing APIs are not verified.

## Problem and solution

Families spend time comparing shops, remembering recurring needs and controlling expenses. GFM combines natural-language shopping, family purchase memory and independent spending controls in one interface. When a complete basket cannot fit the budget, it proposes a prioritized partial basket rather than abandoning every item. If an explicitly entered demo cash balance is insufficient for available essential products within the permitted spending limit, it can show financial assistance options. It does not apply for credit or increase spending limits.

## Features

- Georgian and English shopping requests using Google Gemini; a limited deterministic fallback when the model is unavailable.
- Curated demo grocery stores and pharmacies with different prices, inventory, package sizes and delivery fees.
- Priority-based basket optimization, including partial quantities and single-/multi-store comparison.
- Family purchase history, recurring needs and estimated purchase intervals; this is history-based personalization, not model training or actual pantry monitoring.
- Independent Python security firewall, user approval, one-time payment mandates, audit log and payment status verification.
- Integrated TBC financial assistance concept, only for qualifying demo cash shortages; no real loan application or automatic borrowing.
- Mock payment, failure recovery, delivery and refund simulation.
- Georgian UI with keyboard navigation and expandable technical details.

## Technologies

| Layer | Technology | Purpose |
| --- | --- | --- |
| Frontend | Next.js 16, React 19, TypeScript | Responsive application and typed UI |
| Styling | Tailwind CSS, clsx, Lucide React | Layout, reusable styles and icons |
| Charts | Recharts | Family spending and dashboard charts |
| Backend | Python, FastAPI, Uvicorn | REST API, orchestration and SSE updates |
| Validation | Pydantic, Pydantic Settings | Request validation and environment configuration |
| Database | SQLite, SQLAlchemy | Catalog, orders, family history and audit records |
| Optional database | PostgreSQL, psycopg, Docker Compose | Alternative database configuration (not verified) |
| AI | Google Gemini via OpenAI-compatible API, HTTPX | Natural-language understanding and structured shopping plans |
| Merchant tools | MCP-style JSON-RPC over stdio | Separate merchant-tool process and catalog queries |
| Security | Python rules, SHA-256 audit chain, idempotency keys, AP2-inspired mandates | Enforce spending controls independently of the LLM |
| Payments | Mock provider, TBC Checkout adapter | Simulated payment lifecycle; TBC adapter disabled by default |
| Testing | pytest | Backend regression and security tests |

## Architecture

```mermaid
flowchart TD
 A[User request / Family memory] --> B[Gemini shopping planner]
 B --> C[Merchant catalog / MCP tools]
 C --> D[Python basket optimizer]
 D --> E{Essential items affordable?}
 E -->|Yes| F[Independent security firewall]
 E -->|Explicit demo cash shortage| G[Financial assistance options - demo]
 G --> F
 E -->|Policy limit or stock issue| F
 F --> H[Human approval when required]
 H --> I[Mock payment and verification]
 I --> J[Order history / Family memory]
```

The LLM proposes products; it does not authorize payments or modify family policy. Curated merchants are verified in the seeded catalog, while family merchant permissions and independent verification checks remain enforced.

## Run locally (Windows Git Bash)

Prerequisites: Git, Python and Node.js. SQLite requires no separate database server.

```bash
git clone https://github.com/nikoloz-museliani/GFM-AI-project.git
cd GFM-AI-project
py -m venv .venv
source .venv/Scripts/activate
python -m pip install -r backend/requirements.txt
cp .env.example .env
# Edit .env with your own working Gemini key and model; never commit it.
cd backend
python -m uvicorn app.main:app --port 8000
```

Second terminal, from the project root:

```bash
cd frontend
npm install
npm run build
npm run start
```

- UI: http://localhost:3000
- Health: http://localhost:8000/health
- Swagger: http://localhost:8000/docs

Keep `TBC_ENABLED=false` for the mock demo. Gemini requires a valid API key, enabled model and available quota. Configure `LLM_PROVIDER=gemini`, `LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/`, `LLM_API_KEY` and `LLM_MODEL` locally.

## Presentation demo

1. Show family spending limits and recurring purchase history.
2. Ask for a grocery basket in Georgian with a spending cap.
3. Show the selected products, delivery cost and security checks.
4. Try a large basket with a low explicit demo cash balance and a missing essential item. Explain the TBC assistance concept if eligible.
5. Review and approve a proposed basket; verify the mock payment and updated history.
6. Demonstrate a blocked policy override or an unknown payment status.

## Verification

```bash
# From repository root
source .venv/Scripts/activate
cd backend
python -m pytest tests -v
cd ../frontend
npm run build
```

A previous version passed 43 backend tests and the frontend build. Recent catalog, planning and financial UI updates require a new regression run. The user previously confirmed live Gemini planning on a configured laptop. Real TBC sandbox, live merchant APIs, production authentication and deployment have not been verified.

## Business model and next steps

Potential value: reduced family shopping effort, responsible budget optimization, merchant integrations, premium family features and bank partnership. These are proposed commercial opportunities, not existing partnerships or revenue.

Future work: real merchant feeds, verified TBC sandbox payment integration, consent-based recurring shopping scheduling, real authentication and deployment hardening. Current family memory updates from purchases; independent periodic purchasing is not implemented.

## Documentation

- [Architecture](docs/architecture.md)
- [Security](docs/security.md)
- [MCP and AP2-inspired mandates](docs/mcp-ap2.md)
- [Recovery](docs/recovery.md)
- [API](docs/api.md)
- [TBC developer documentation](https://developers.tbcbank.ge/llms.txt)

Never commit API keys, certificates or real financial data. The demo identity header is not production authentication.

## Optional recurring shopping and Flitt sandbox (experimental branch)
Set `AUTO_SHOPPING_ENABLED=true` and `FLITT_ENABLED=true` in local `.env`, restart the backend. Family owners select exact catalog products, quantity, fallback interval and per-order cap. Scheduler runs every minute while backend is running; learned intervals override fallback after sufficient confidence. Requires family auto_execute policy. Mock mode can automatically pay eligible orders; Flitt mode requires hosted checkout confirmation. Pharmacy requires approval; prescription products excluded. Public test merchant only, no saved cards, live payments, callbacks or refunds. Verify status manually in Orders after checkout. Integration is not yet end-to-end tested.

## Flitt recurring demo
With `FLITT_ENABLED=true`, family owner connects a test card in Family, completes verification on Flitt and clicks confirm. Token is held only in backend process memory and is lost on restart or disconnect. Never use real cards. Scheduled exact-product purchases can debit automatically within family policy; ambiguous/partial AI baskets and pharmacy remain subject to approval. The status endpoint is `/api/status/order_id`. No real funds, persistent token vault, or production support. End-to-end recurring payment remains unverified.
