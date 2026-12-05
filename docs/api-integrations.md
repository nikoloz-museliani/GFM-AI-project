# External integrations and credentials

## LLM planner

The app uses an OpenAI-compatible Chat Completions request with tool schemas. Set
`LLM_BASE_URL`, `LLM_API_KEY`, and `LLM_MODEL` in `.env`; these values are not
hardcoded. The configured endpoint and model must support tool calling for the
planner path. If the configuration is absent or the request fails, the backend
reports and uses the deterministic planner. Live tool calling is not verified by
the repository test suite. The workflow is implemented in ordinary Python; this
repository does not currently use LangGraph.

## TBC developer portal status provided by the owner

Developer app ID: `f81c5690-2cdb-430f-8d71-411dcfaa302d`.

The owner reports that the developer app currently has these products enabled:

| Portal product | Portal status | FAMILY AI implementation status |
|---|---|---|
| TBC E-Commerce | Enabled | Checkout adapter exists, but it is disabled until sandbox URL, API key, client ID and client secret are configured; live sandbox is unverified. |
| Online Installments - Test | Enabled | Not integrated. No endpoint or approval flow is assumed from the portal status alone. |
| BIS - Accounts - Test | Enabled | Not integrated; no account-history fetch is implemented. |
| BIS - Transfers - Test | Enabled | Not integrated; family money requests remain demo/manual instructions. |
| Exchange Rates | Enabled | Not used by the GEL-only demo. |
| Exchange Rates Extended | Enabled | Not used by the GEL-only demo. |
| TBC QR Payments | Enabled | Not integrated. |
| Online Mortgages - Test | Not enabled | Out of scope. |

An active developer API key does not by itself provide the Checkout merchant
`client_id`, `client_secret`, or official sandbox base URL required by the current
adapter. These must be obtained from the TBC merchant/sandbox onboarding flow.
The key pasted into chat is considered exposed: revoke it and create a replacement.
Do not copy the exposed key into this repository. Put replacement credentials only
in a local, ignored `.env` file after verifying the sandbox values with TBC.

No official TBC sandbox base URL, client credentials, or merchant account was
available during implementation. The TBC adapter stays disabled unless all
configuration is explicitly provided. Do not infer a sandbox URL from the
production host.

The code documents these public Checkout operations:

- `POST /v1/tpay/access-token`
- `POST /v1/tpay/payments`
- `GET /v1/tpay/payments/{payId}`
- `POST /v1/tpay/payments/{payId}/cancel`

The cancel operation is not represented as a general refund API. A returned
provider response remains pending until status is verified. TBC callbacks must be
verified by querying provider state; they are not trusted as proof by themselves.

## Merchant data

Merchant search currently reads a seeded local catalog through the separate MCP
stdio server. It has no production merchant credentials or live inventory feed.
All seeded retail prices, stock and delivery terms are demo data. The prompt's
required source-cited real retail price has not yet been added because the current
public search results did not allow a fresh price observation to be verified.

## Banking and family transfers

The family money request flow is a demo request and manual transfer instruction.
It does not connect to bank accounts, initiate transfers, or assume funds arrived.
Any bank-style history used for demonstration must be synthetic and separately
labelled; never collect banking passwords or scrape accounts.

## Image evidence

Image uploads are stored as evidence for human review. No vision analysis is
implemented: `VISION_MODEL` does not currently activate a vision pipeline. The API
reports this as manual review rather than claiming image classification.
