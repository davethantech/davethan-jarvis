# Model-directed agents

Agent profiles can represent executive, operations, DevOps, sales, support, HR, projects, knowledge and finance work. The existing manual tools remain available.

An administrator can POST a prompt to `/api/agent-profiles/{id}/tasks` when `JARVIS_AGENT_MODEL_ENABLED` and `JARVIS_AI_ENABLED` are both enabled and an OpenAI model with structured output support is configured. Use an isolated provider project and synthetic prompts. The model can request a scoped record summary, search staff knowledge, signal human review, or finish. Only the prompt, department, allowed module names and step metadata go to the model. Document excerpts and records stay in Jarvis.

The server validates every choice, enforces departmental scope and caps each run at four selections. Repeated calls stop the task. A request for review stops execution and requires the user to invoke the human review tool separately. No provider action can execute an external operation. The caller receives local results and can see task status through `/api/agent-tasks`. Audit entries track task and tool outcomes without retaining prompts.

Tests simulate structured model responses and timeouts. Live provider verification and provider-side rate or spend limits are outstanding.

For durable work, POST a prompt to `/api/agent-profiles/{id}/jobs` and poll `/api/agent-jobs/{id}` as the job owner. Run `python -m agent_queue` under the staging service identity and environment to dispatch one eligible job. Schedule that command in an isolated worker supervisor. The queue limits each administrator to five pending jobs and permits two attempts with a three-minute lease. A provider failure retries once after 30 seconds. An expired lease can be reclaimed, and a stale worker cannot overwrite the newer worker's result. Provider requests may run again after interruption. Each attempt retains the existing four-selection limit.

Prompts remain in the database while queued or running and are removed on terminal completion. The queue retains task IDs and status. Tool results are not persisted by the worker. Scheduled worker supervision, an interactive queue UI and provider-enforced monetary budgets remain outstanding.
