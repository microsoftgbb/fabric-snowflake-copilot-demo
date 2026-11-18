# Heath Services: predictive finance with Fabric, Snowflake and Microsoft 365 Copilot

[![Heath Services solution: governed finance, clinical demand and Microsoft 365 context in Copilot](solution.png)](solution.png)

[Full-size solution](solution.png) · [Vector](solution.svg) ·
[Editable source](solution.excalidraw)

A fictional hospital CFO asks: **“What emerging clinical demand is likely to put
us over our staffing budget this month, and what can we do about it?”**

**All patient, workforce, financial and Microsoft 365 story content is synthetic.**
Observed data ends **15 November 2026**; later values are illustrative forecasts.

## Architecture

- [Technical architecture and document-access flow](docs/architecture.md)
- [Executive markitectures](docs/markitecture.md) (editable diagram sources included)
- [Ten-minute executive narrative and reference values](docs/demo-script.md)

Oracle on AKS simulates workforce/finance sources, copied through a gateway into
Fabric. Snowflake manages clinical Iceberg files in OneLake; Fabric shortcuts
read those same files. Gold notebooks materialize derived forecasts.

Microsoft 365 Copilot → Copilot Studio uses three routes:

| Route | Implementation | Identity |
|---|---|---|
| Finance | Five fixed DAX Finance Views over the semantic model | Shared maker |
| Clinical drill-down | Cortex Analyst → SQL API, read-only Snowflake role | Shared maker |
| Microsoft 365 context/documents | Graph Context Search and `FindDocument` | Invoker: requesting user |

Graph permissions enforce access to Microsoft 365 content. Finance and clinical
results are shared aggregates, **not per-user finance RLS**. Prompt rules guide
routing and attribution; they do not enforce authorization. No agent-level
SharePoint knowledge, Fabric data-agent route or Work IQ MCP runtime is used.
The `workiq/` folder holds synthetic content for staging, not a runtime service.

## Recreate and validate

Use the [Heath Services demo skill](.github/skills/heath-services-demo/SKILL.md)
for configuration, platform setup, agent wiring, content staging and validation.
It distinguishes local checks from approved cloud operations.

Deployment targets and identities must be explicitly configured: see
[`.env.example`](.env.example). `configure.py` renders templates into ignored
`deployment/`; missing or invalid values fail rather than targeting a previous
tenant. Keep credentials in an approved secret store, never in tracked files.

Logical resource, module and agent names have been anonymized. These sources
are **not a drop-in update for an existing deployment**: recreate or explicitly
map resources, OAuth apps, connectors and connection references first.
Only the worktree is sanitized; **prior Git history is not cleaned**.
