# CFO Predictive Finance demo: 10-minute executive script

**Audience:** CFOs, CIOs, SVPs. **Persona:** "the CFO" (unnamed), plus a Finance analyst and a clinical budget holder.
**Opening line:** *"Today Finance looks backward. Let's show what it looks like to act earlier."*
**Safety line (say once):** *"Everything you'll see is synthetic data for a fictional hospital. It's fictional Heath Services data, and none of the options are recommendations."*

Assets: M365 Copilot (agent *Heath Services CFO Orchestrator*), the fixed Fabric Finance Views connector, the Snowflake clinical connector, user-delegated M365 Context Search, and the report *09 - CFO Predictive Finance* (one fallback page per beat). AsOfDate is **15 Nov 2026**.

| Time | Beat | Ask (type this) | What they should see (reference numbers) | Fallback |
|---|---|---|---|---|
| 0:00 | Frame | (show the report's Lineage page for 20 s) | Clinical demand in Snowflake (read in place, no copy), workforce/finance in Oracle (on-prem), governed in Fabric | Report → Lineage |
| 0:30 | **1 Look back (#4)** | "Show me the October variance commentary for each unit." | Hospital +$30,700 (1.5%) over budget. Respiratory/Isolation **+$43,125 (7.8%)**; Medicine 1 −$12,289; Medicine 2 −$136 (*on budget*, but $49,618 under on regular labour because of vacancies, with float +$31,749 and OT +$27,158). Status: *Draft, awaiting Finance analyst review* | Report page 1 |
| 2:00 | Analyst reviews | Explain the separate human review step; do not imply approval occurred unless the authorized reviewer completed it | Commentary remains draft until explicitly reviewed; the notebook's status field is not an authorization control | Narrate |
| 2:30 | **2 Ask (#6)** | (budget holder) "Why was Medicine 2 on budget in October when we used so much overtime?" | Vacancy hours 744 masked premium use: float pool 662 h, OT 492 h, 1:1 observation 744 h | Report page 2 |
| 4:00 | **3 Warn (#1)** | "Which units are projected to exceed their labour budget this pay period, and why?" | Pay period 8–21 Nov (illustrative): projected **$1.24M vs $1.03M budget (+21.0%)**. Respiratory/Isolation +30.0%, Medicine 2 +19.2%, Medicine 1 +16.5%. $22,515 of agency already booked. Drivers: occupancy ~110%, rising sick calls, vacancies, constant observation, incentive shifts from 9 Nov | Report page 3 |
| 6:00 | **4 Anticipate (#3) – the finale** | **"What emerging clinical demand is likely to put us over our staffing budget this month, and what can we do about it?"** | Respiratory admissions 4.3/day (prior 28 days) → **6.4/day** (last 7 days), **64% aged 75+** (was 56%). Occupancy above staffed beds, with surge beds open. Nov budget **$2.20M**: run-rate says $2.34M (+6.5%), but the demand-driven forecast says **$2.65M (+20.5%)**, range $2.55M–$2.70M. **Medicine 2 looks fine on run-rate (−1.3%) but is +20.3% demand-driven.** Options (illustrative, rest of Nov): discharge-barrier action −$27.1k · earlier scheduling −$15.5k · pre-planned incentive shifts −$8.5k · float pool −$7.2k · demand surge stress test +$32.6k. Each comes with constraints and the human approvals required | Report page 4 |
| 9:00 | Close | "What would need to be true to trust this?" | Every number is a governed measure; forecasts are transparent and back-tested; options need human approval and must respect staffing requirements and labour agreements | Report → Lineage |

## Talking points for the "aha" moments
- **The run-rate trap:** Medicine 2 is −1.3% on the run-rate and +20.3% on the demand-driven forecast. The same data, read forward, shows a different decision.
- **Connected data, no migration:** the clinical tables stay in Snowflake; Fabric reads the same Iceberg files in OneLake. Oracle stays the system of record for HR/Finance.
- **Governed AI:** fixed finance views return governed measures. Prompt rules ask the model to quote them without arithmetic, but are not an enforcement boundary. Notebook commentary rejects drafts containing numbers outside its supplied facts; measure checks compare results with independent reference answers.
- **Shift differentials and incentives** are visible cost lines, not buried in loaded rates.

## Technical walkthrough (separate session, 30 min)
1. Synthetic data generator, Gate-2 checks (115/115) and reference answers: `data/generator/`
2. Snowflake: Iceberg on OneLake, semantic view, Cortex Analyst, Entra External OAuth (`snowflake/`)
3. Oracle on AKS, on-prem data gateway, Fabric pipeline (`k8s/`, `infra/`, `fabric/oracle_pipeline.py`)
4. Fabric notebook 05 (rates, budget phasing, deterministic forecast) and the semantic model (Direct Lake over shortcuts)
5. Fixed DAX views and source attribution; notebook 06 commentary grounding
6. Copilot Studio orchestrator routing (`copilot/`)

## Roadmap slide (out of scope for the PoC)
- #9 cross-site unit cost (needs consistent costing and case-mix adjustment)
- Budget loading/reallocation automation; AI-assisted bottom-up budgeting
- Standards-based clinical lineage and synthetic record-level drill-through
- Statistical forecasting with a back-test history; production security (private networking, RLS by cost centre)

## Back-test (technical audience only)
Forecast as of 15 Nov vs held-out synthetic actuals for 16–30 Nov: hospital labour cost base **+5.3%**, inside the Low–High range; average occupied beds **+2.8%**. See `data/out/holdout/forecast_backtest.csv`. This is synthetic, so it's not a validated forecast.

Recreation and operational steps are in the
[Heath Services demo skill](../.github/skills/heath-services-demo/SKILL.md).
