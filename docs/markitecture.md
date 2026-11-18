# Heath Services: executive markitectures

Two simplified views for executive conversations. These describe the synthetic
demo, not a production reference architecture or a claim of validated savings.
SVGs scale without losing quality; the accompanying Excalidraw files are editable
in [Microsoft Excalidraw](https://aka.ms/excalidraw).

## The complete solution

[![Heath Services solution overview](../solution.png)](../solution.png)

[Full-size PNG](../solution.png) | [SVG](../solution.svg) |
[Editable source](../solution.excalidraw)

## The business story

![From hindsight to earlier action](architecture/executive-story.svg)

[SVG](architecture/executive-story.svg) |
[Editable source](architecture/executive-story.excalidraw)

**Observe, anticipate, evaluate.** Clinical demand signals inform governed
forecasts; operational context helps people evaluate illustrative options.
Human approval remains required before action.

## The platform story

![One conversation, three perspectives](architecture/platform-value.svg)

[SVG](architecture/platform-value.svg) |
[Editable source](architecture/platform-value.excalidraw)

**Connect existing systems through a Copilot conversation.** Fabric supplies
governed finance measures, Snowflake supports clinical drill-downs, and Graph
retrieves Microsoft 365 context under the requesting user's permissions.
The Snowflake drill-down is a separate route, not a mandatory call for every
question.

The platform view is logical: clinical files in OneLake also feed Fabric through
shortcuts, while derived Gold tables are materialized. Finance and clinical
connections are shared; this demo does not implement per-user finance RLS.
For implementation detail, see [the technical diagrams](architecture.md).
All views use the same visual language as the solution overview.
[Icon sources and usage](architecture/icons/NOTICE.md).
