# Phase 1 — AI intelligence foundation

## Scope in this change

- Adds an OpenAI Responses API adapter using the existing HTTPX dependency.
- Adds bounded conversational context from the last eight locally stored turns.
- Keeps conversation history in the JARVIS database; provider-side response storage is disabled with `store: false`.
- Does not expose tools or external actions to the model.
- Sends staff-visible document excerpts to the provider only when `JARVIS_RAG_EXTERNAL_ENABLED=1`; admin-only documents are never sent by this adapter.
- Keeps the current local retrieval behavior when hosted AI is disabled.
- Records the provider mode and source IDs in the existing audit trail.

## Configuration

The following must be configured by an authorised operator:

- `JARVIS_AI_ENABLED=1`
- `OPENAI_MODEL` set to a model enabled for the Responses API in the organisation's API project
- `OPENAI_API_KEY` supplied through systemd credentials, not committed to source control or placed in browser JavaScript

Keep `JARVIS_RAG_EXTERNAL_ENABLED=0` until the data owner explicitly approves sending staff-visible document excerpts to the configured provider. Do not enable external embeddings or other integrations as part of this change.

## Data handling

Conversation prompts and replies are stored in the existing JARVIS database so the application can rebuild bounded context on later turns. The adapter sends at most eight previous prompt/reply pairs and the current prompt. It sets `store=false` on Responses API requests. Provider API data handling and retention settings must still be reviewed by the organisation before confidential content is used.

## Limits and non-goals

- This is not unrestricted autonomous execution.
- No shell, browser, email, deployment, database-write, or other action tools are exposed to the model.
- The existing governed agent tools remain separate and permission-checked.
- The model may still make mistakes; outputs must be reviewed for consequential decisions.
- Provider usage and spending limits must be configured and monitored in the provider project before enabling hosted AI for users.
- Production security, identity, multi-tenant isolation, operational monitoring, and full evaluation remain separate work.
