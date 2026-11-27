# Repository handover

Create a private repository under davethantech named davethan-jarvis. Keep existing production repositories unchanged. For the simplest Git import, create an empty repository (no README). If already initialised with a README, clone it and copy this source tree into it, retaining its .git directory. Never force push.

The CI workflow runs tests and syntax checks only; it does not deploy. Configure branch protections manually after the first successful CI run. Require pull requests and passing CI for main; use develop for integration and feature branches for changes. Give the ChatGPT GitHub connection access to the new repository only as needed.

Remaining implementation: PostgreSQL/Alembic, full RAG, governed agent execution, operational n8n workflows, live integration tests, infrastructure inventory and separate staging/production approval. Current source remains an isolated pilot.
