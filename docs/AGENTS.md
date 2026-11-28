# Model-directed agents

Agent profiles can represent executive, operations, DevOps, sales, support, HR, projects, knowledge and finance work. The existing manual tools remain available.

An administrator can POST a prompt to `/api/agent-profiles/{id}/tasks` when `JARVIS_AGENT_MODEL_ENABLED` and `JARVIS_AI_ENABLED` are both enabled and an OpenAI model with structured output support is configured. Use an isolated provider project and synthetic prompts. The model can request a scoped record summary, search staff knowledge, signal human review, or finish. Only the prompt, department, allowed module names and step metadata go to the model. Document excerpts and records stay in Jarvis.

The server validates every choice, enforces departmental scope and caps each run at four selections. Repeated calls stop the task. A request for review stops execution and requires the user to invoke the human review tool separately. No provider action can execute an external operation. The caller receives local results and can see task status through `/api/agent-tasks`. Audit entries track task and tool outcomes without retaining prompts.

Tests simulate structured model responses and timeouts. Live provider verification, background resumption after a process interruption, and provider-side rate or spend limits are outstanding.
