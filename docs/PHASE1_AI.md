# Phase 1 — AI intelligence foundation

## Provider strategy

The default provider is a locally hosted Ollama instance on the same Ubuntu VPS. No OpenAI API key or ChatGPT subscription is required for local inference.

- `JARVIS_AI_ENABLED=1` enables the AI conversation path.
- `JARVIS_LLM_PROVIDER=ollama` selects the local provider (default).
- `JARVIS_OLLAMA_URL=http://127.0.0.1:11434` is the only accepted Ollama network location.
- `JARVIS_OLLAMA_MODEL=qwen2.5:1.5b` selects the initial small model.
- `JARVIS_LLM_PROVIDER=openai` selects the optional OpenAI Responses API adapter and requires an API key plus `OPENAI_MODEL`.

## Conversation context and data handling

- The last eight locally persisted prompt/reply pairs are sent to the selected provider as bounded context.
- Conversation history remains in the JARVIS database.
- Ollama inference runs on the VPS loopback interface; authorised excerpts selected by JARVIS may be supplied to the local model.
- For the optional OpenAI provider, staff-visible document excerpts are sent only when `JARVIS_RAG_EXTERNAL_ENABLED=1`; admin-only documents are never sent by this adapter.
- OpenAI Responses API requests set `store=false`.
- API credentials are never committed to source control or exposed to browser JavaScript.

## Safety boundaries

- No tools or external actions are exposed to the model in this phase.
- The model cannot access the shell, browser, email, deployment, or databases directly.
- Existing governed agent tools remain separately permission-checked.
- Model output may be wrong; consequential decisions require human review.
- Keep Ollama bound to loopback and do not publish port 11434 through Nginx or the firewall.

## VPS sizing

The initial target model is Qwen 2.5 1.5B quantized. It is a modest starting point for a shared CPU-only VPS, not a high-capability reasoning model. Measure actual memory, latency and concurrent load before considering a larger model. Do not load a 7B+ model on the current shared host without a capacity review.

## Non-goals

This change is not unrestricted autonomy, production certification, or a substitute for security review, identity hardening, monitoring, backup/restore testing, and load testing.
