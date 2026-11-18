---
name: heath-services-demo
description: 'Use this skill whenever recreating, configuring, wiring, staging content for, or validating the Heath Services predictive finance demo, including Fabric notebooks, Oracle ingestion, Snowflake clinical tools and Copilot Studio connectors. Use for "recreate the demo", "wire the agent", "stage the demo content" and "check the reference answers".'
---

# Recreate the Heath Services demonstration

## Scope and prerequisites

Use for a fresh demo deployment, a reviewed migration of renamed resources, or
local synthetic-data validation. This is a repository-local skill, not an
installed plugin. Paths and commands below are relative to the repository root.

- Python 3.12; local generation and configuration tests use only the standard library.
- For approved cloud operations: `az`, `kubectl`, Power Platform CLI, Fabric capacity,
  a schema-enabled lakehouse, and a Snowflake account in a compatible Azure region.
- Python dependencies by operation: `requests`, `msal`, `cryptography`,
  `oracledb`, `snowflake-connector-python`. Install only missing dependencies in a
  virtual environment using `https://packagefeedproxy.microsoft.io/pypi/simple/`.
- No MCP server is required in the runtime path. An authorized content-staging
  operator/tool may be used separately for Microsoft 365 content.
- Obtain appropriate Entra, Fabric, gateway and Snowflake setup permissions
  separately from read-only runtime identities. Use dedicated synthetic demo users.

Never provision, deploy, publish, spend credits or modify a tenant without an
explicitly approved operation. Render and review configuration/SQL first.
Never paste credentials into chat or put secrets or generated tenant exports in Git.

## Workflow

1. **Inventory and configure.** Read [the current architecture](../../../docs/architecture.md)
   and [configuration reference](../../../.env.example). Load only the settings for
   the operation into the shell explicitly. Every deployment target must be known;
   never guess IDs or substitute a previous tenant. Logical names were anonymized:
   this is not a drop-in update for an older deployment.
2. **Generate and validate locally.** Follow
   [local validation](references/OPERATIONS.md#local-validation). Preserve existing
   `data/out/` by using a dedicated output directory. Confirm all checks and
   independent reference values before uploading any data.
3. **Build the data platform.** Follow
   [data platform](references/OPERATIONS.md#data-platform) in order: workspace and
   lakehouse, Oracle/gateway, Snowflake external volume and clinical load, OneLake
   shortcuts, Gold notebooks, semantic model and report. Do not load held-out
   post-cutoff actuals into either runtime source.
4. **Wire the current agent.** Follow
   [connectors and orchestration](references/OPERATIONS.md#connectors-and-orchestration).
   There are exactly three runtime routes: fixed DAX Finance Views (shared maker),
   Cortex Analyst followed by SQL API (shared maker/read-only Snowflake role), and
   Microsoft 365 Context Search/FindDocument (Invoker). Do not add a Fabric data
   agent, Work IQ MCP runtime or agent-level SharePoint knowledge.
5. **Stage synthetic context.** Follow
   [Microsoft 365 content](references/OPERATIONS.md#microsoft-365-content).
   Render actual tenant identities only into ignored output; show the dry run and
   obtain approval before staging. Keep the restricted CFO briefing restricted.
6. **Validate the deployed paths.** Follow
   [live acceptance checks](references/OPERATIONS.md#live-acceptance-checks), only
   with approval. Distinguish configuration inspection from demonstrated denial.
   Never claim prompts enforce authorization or per-user finance RLS.

## Failure handling

| Failure | Required response |
|---|---|
| Missing/invalid configuration | Stop before contacting a service; set the named value explicitly |
| OAuth/consent error | Verify tenant, audience and registered redirect URI; do not broaden permissions blindly |
| Connector change not visible | Use the runtime update helper, then refresh/re-add affected tools and verify |
| Missing Iceberg shortcut or stale SQL metadata | Resolve actual generated table folder, refresh metadata; never copy data silently |
| No matching accessible document | Return `not_found`; absence does not prove nonexistence |
| Document found but unreadable | Return `unreadable` and its accessible link; do not substitute another source |
| Analyst or SQL API unavailable | Explain failure; do not invent SQL or route clinical questions to another identity |
| Local/measure validation fails | Stop the demo and reconcile grain, filters and configuration |

## Output

Report: operation and approval scope; local checks run; cloud changes made (or
none); exact pass/fail counts; configured identity modes; remaining prerequisites.
Do not include tokens, credentials, tenant IDs, user UPNs or private endpoints.

Example: “Local data checks passed. No cloud changes. Next: review the rendered
connectors and bind the deployed Invoker connection reference.”

## Post-Run Reflection

Record only reusable, sanitized lessons: what failed, the smallest fix, and the
test that demonstrated it. This is the repository-local equivalent of a shared
core post-run reflection protocol. Update this skill/reference rather than adding
operational recipes to README. Keep live identities and run logs out of the repo.

## References

| Reference | Load when |
|---|---|
| [§ Operations](references/OPERATIONS.md) | Executing a specific recreation or verification phase |
| [§ Configuration](../../../.env.example) | Selecting explicit deployment values |
| [§ Narrative](../../../docs/demo-script.md) | Running the executive story, not deploying resources |
