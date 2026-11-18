# Current demo diagrams

These Heath Services diagrams describe the current connector-based design.
For executive-facing views, see [the markitectures](markitecture.md).
All data is synthetic; the observed-data
cutoff is **15 Nov 2026**.

## Solution at a glance

[![Heath Services solution overview](../solution.png)](../solution.png)

[Full-size PNG](../solution.png) | [SVG](../solution.svg) |
[Editable source](../solution.excalidraw)

The solution overview and supporting diagrams share one visual language:
numbered stages, consistent cards, official product stencils, and explicit
identity boundaries. [Icon sources and usage](architecture/icons/NOTICE.md).

## Platform and agent

![Current platform and agent architecture](architecture/current-architecture.svg)

[Editable Excalidraw source](architecture/current-architecture.excalidraw)

- Oracle simulates an on-premises source on AKS. The gateway pipeline **copies**
  its workforce and finance tables into the lakehouse.
- Snowflake manages clinical Iceberg tables whose files live in OneLake.
  Fabric shortcuts read those same files without a clinical-source copy.
  Notebook 05 **materializes derived Gold tables**; zero-copy does not mean
  that forecasts and conformed tables are never written.
- Finance Views runs five fixed DAX views against the Fabric semantic model.
  Finance and Snowflake use shared maker connections, not per-user RLS.
- M365 Context Search calls Graph with the requesting user's delegated token.
  Mail, Teams, calendar and document access follow that user's permissions.

The CFO's main question uses the `demand_signal`, `november_forecast` and
`scenarios` finance views plus Microsoft 365 context. The separate Snowflake
route supports detailed clinical drill-downs; it is not required for every
answer. Calling Analyst before SQL execution is an instruction/tool-description
contract, not a structurally enforced workflow.

## Named-document request

![Named-document retrieval and access outcomes](architecture/document-access-flow.svg)

[Editable Excalidraw source](architecture/document-access-flow.excalidraw)

The topic lists files and reads the selected document in **Invoker** mode.
It returns `found`, `not_found` or `unreadable`. A missing match does not prove
the document does not exist: it may be restricted. The agent must not substitute
another document or answer a named-document question from Finance Views.
Microsoft Graph enforces access; source attribution and response wording remain
agent behavior rather than authorization boundaries.

## Implementation references

- [Orchestrator routing and CFO question](../copilot/orchestrator/agent.mcs.yml)
- [Document retrieval topic](../copilot/orchestrator/topics/FindDocument.mcs.yml)
- [Governed finance views](../copilot/finance-measures-connector/views.py)
- [Snowflake connector actions](../copilot/snowflake-connector/apiDefinition.swagger.json)
- [Oracle ingestion](../fabric/oracle_pipeline.py)
- [Clinical Iceberg load](../snowflake/load_snowflake.py)
- [Predictive Gold notebook](../fabric/notebooks/05_build_predictive_gold.py)

Deployment and recreation procedures live in the
[repository skill](../.github/skills/heath-services-demo/SKILL.md).
