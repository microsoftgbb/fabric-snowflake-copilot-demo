# Fabric + Snowflake + Microsoft 365 Copilot: predictive finance demo

A proof of concept in which a hospital CFO asks a Copilot Studio agent, in
Microsoft 365 Copilot:

> What emerging clinical demand is likely to put us over our staffing budget
> this month, and what can we do about it?

The answer combines governed finance numbers (Fabric semantic model), clinical
drill-downs (Snowflake Cortex Analyst) and context from people (Microsoft 365
mail, Teams, calendar and SharePoint).

**All data is synthetic. Nothing here is real patient, workforce or financial data.**

## Architecture

| Layer | What it does | Where |
|---|---|---|
| Source systems | Oracle (workforce/finance) on AKS; Snowflake (clinical demand) | `k8s/oracle`, `snowflake/`, `data/generator` |
| Fabric | Gateway pipeline, Bronze/Silver/Gold notebooks, semantic model, report | `infra/`, `fabric/` |
| Agent | Copilot Studio orchestrator, topics and three custom connectors | `copilot/` |
| Microsoft 365 content | Staged mail, chat, meeting and documents | `workiq/` |

The agent's tools:

- **Finance Views:** fixed DAX views over the semantic model. These are the only source of finance numbers.
- **Snowflake:** Cortex Analyst generates the SQL, then the SQL API runs it under a read-only role.
- **M365 Context Search:** Graph search, a site file listing and document text, all run as the signed-in user.

## Security model

| Property | Enforced by | Status |
|---|---|---|
| A user only sees mail, chats, events and files they can open | Microsoft Graph, using the user's own delegated token (connector runs in Invoker mode) | Verified for two test users, including a restricted document |
| Finance and clinical tools are read-only | DAX queries through the Power BI `executeQueries` API (read-only by design); Snowflake role with only `SELECT`/`USAGE` grants | Plausible (grants inspected; no write was attempted to confirm it's denied) |
| Agent access is limited to one Entra security group | Agent install scope in the Microsoft 365 admin center, Fabric workspace roles, Dataverse team | Plausible (configured, not negatively tested) |
| Finance numbers come only from governed views; no derived figures | Agent instructions and tool descriptions | Not a boundary: model behaviour, verified only by repeated tests |

- **Shared credentials:** the finance and Snowflake tools use the maker's connection. Every authorised user therefore sees the same aggregate data. Per-user row-level security is out of scope.
- **Secrets:** none are stored in this repo. Scripts read them from Azure Key Vault or environment variables. Don't commit `.env` files, tokens or connection strings.
- **Untrusted input:** treat retrieved documents, email text and model output as untrusted input. They never grant access or approve actions.

## Getting started

1. Build the data platform: `data/generator`, `k8s/oracle`, `infra/`, `snowflake/` (SQL files in numeric order), then `fabric/`.
2. Build and wire the agent: [docs/copilot-studio-ui-steps.md](docs/copilot-studio-ui-steps.md).
3. Run the demo: [docs/demo-script.md](docs/demo-script.md).

Tests: `copilot/test_persona.py <persona> [labels]` runs scripted questions as a
test user, and `fabric/validate_measures.py` checks the semantic-model measures
against reference values.

Scripts contain tenant-specific IDs and names from the original demo tenant;
replace them with your own before running.

## Known limitations

- Copilot Studio connector changes made with `pac connector update` don't reach the runtime. Use `copilot/update_connector_runtime.py` instead.
- Each user approves the M365 Context Search connection once ("Connect to continue").
- Microsoft 365 Copilot sometimes exposes tool-call metadata to the user; the `SuppressToolCallLeaks` topic hides it.
