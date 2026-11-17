# Copilot Studio wiring: the remaining UI steps (about 15 minutes)

Everything else is deployed by script. These steps need an interactive sign-in or consent, so they're done in the UI.
Environment: **Caldova (default)** · Agent: **HSS CFO Orchestrator** (`e305410f-09f0-4bd3-82cd-34e33608ed8a`)

## 1. Snowflake connector: client secret and connection
1. Get the secret (it never leaves Key Vault until you paste it):
   ```bash
   az keyvault secret show --vault-name kv-hssfin-923221 -n snowflake-connector-client-secret \
     --subscription ME-Caldova63232896-dicasati-1 --query value -o tsv | pbcopy
   ```
2. Go to make.powerapps.com → Caldova (default) → **Custom connectors** → *HSS Snowflake Clinical Demand* → Edit → **Security**.
   Confirm: OAuth 2.0 · Microsoft Entra ID · Client ID `d66dfe34-32eb-4bda-858c-c98a6dfd3edc` · Resource URL `api://b7b2a1a9-e8af-4fbc-adcb-352a11e5025a` · Tenant `95287129-…`. Paste the **client secret**, then **Update connector**.
   If sign-in fails with AADSTS50011, the connector is using its per-connector redirect URI. Add the URI quoted in the error to the client app's web redirect URIs (`az ad app update --id d66dfe34-… --web-redirect-uris <global> <per-connector>`).
3. **Test** tab → New connection → sign in as `admin@caldova63232896.onmicrosoft.com` → run `AskClinicalDemand` with
   `{"messages":[{"role":"user","content":[{"type":"text","text":"Respiratory admissions per day Nov 9-15 2026"}]}]}`, then `RunClinicalQuery` with the returned `statement`.

## 2. Add the tools to the orchestrator
> **Browser:** use Edge. Safari never loads the Fabric agent picker (an embedded app.powerbi.com page), even with cross-site tracking prevention off.
> **Publish in the Fabric UI (confirmed):** agents published only through the definition API do not appear in the picker. Open the agent in Fabric and click **Publish** with a description.
> **Prerequisite:** if the Fabric "Select agent to connect" list is empty, turn on the tenant settings `AllowSendAOAIDataToOtherRegions` and `AllowStoreAOAIDataInOtherRegions`. Use Fabric Admin portal → Tenant settings, or `POST /v1/admin/tenantsettings/<name>/update {"enabled":true}`. Changes can take about 15 minutes to apply.
 (copilotstudio.microsoft.com → HSS CFO Orchestrator)
| Tool | How |
|---|---|
| **Fabric Finance Predictive agent** | Agents → *Add an agent* → **Microsoft Fabric** → workspace *HSS Data & AI Ecosystem* → **07 - HSS Finance Predictive Agent**. Description: "Governed labour cost, budget, variance, pay-period and month-end forecasts, scenarios and commentary across Snowflake clinical and Oracle workforce/finance data." |
| **Snowflake clinical demand** | Tools → *Add a tool* → **Custom connector** → *HSS Snowflake Clinical Demand* → add **AskClinicalDemand** and **RunClinicalQuery** (use the connection from step 1, authentication *End user credentials*). |
| **Work IQ** | Tools → *Add a tool* → **Model Context Protocol** → *Work IQ* (Microsoft 365: mail, Teams, files). If it isn't listed, add **Knowledge → SharePoint/OneDrive** for the staged documents. |

Leave the instructions as deployed (routing and guardrails are already set). Turn **web search off**.

## 3. Publish
- **Publish**, then go to Channels → **Teams and Microsoft 365 Copilot** → turn on *Make agent available in Microsoft 365 Copilot* → Add → *Availability options* → share with the demo users (or submit for admin approval).
- In M365 Copilot (copilot.microsoft.com or Teams), open the agent from the **Agents** list.

## 4. Optional: Snowflake Cortex Agent (after upgrading the trial)
The trial blocks Cortex Agent runs and SQL-executing MCP tools. After upgrading to on-demand: Tools → *Add a tool* → **Model Context Protocol** → URL
`https://ssthvar-vt17452.snowflakecomputing.com/api/v2/databases/CLINICAL_DEMO/schemas/AGENTS/mcp-servers/HSS_CLINICAL_MCP`,
OAuth 2.0 using the same Entra apps. Tool `acute-care-clinical-agent` then replaces the two connector actions.

## Verification
- `python snowflake/test_entra_path.py`: Entra → Snowflake path (Analyst + SQL API as the signed-in user).
- `python fabric/ask_agent.py 2293bc06-3d1f-4457-8273-8fc348c4e072 "<question>"`: Fabric agent.
- `python fabric/validate_measures.py`: 75 measure checks against independent reference answers.

## M365 Copilot channel: use non-MCP tools
MCP tools (Work IQ Mail, Teams, Calendar and SharePoint, and the connected Fabric agent) fail in Microsoft 365 Copilot with "Sorry, I wasn't able to respond to that". They work in the test pane and in Teams. For M365 Copilot, swap them for custom connectors:
- **HSS Fabric Finance Agent** → action *Ask the governed finance agent* (`AskFinanceAgent`). Same Fabric data agent, called as the user. Client app `b2701470-…`.
- **HSS Microsoft 365 Search** → action *Search Microsoft 365* (`SearchM365`). Graph search over mail, Teams chats, calendar and files, permission-trimmed. Client app `63864a6d-…`.
- Knowledge: SharePoint site `https://caldova63232896.sharepoint.com/sites/wiqs-prairie-valley-labour-site`.
Secrets are in Key Vault (`fabric-connector-client-secret`, `m365-search-connector-client-secret`). Each connector's per-connector redirect URI is already registered.

## Access model (who can use the agent)
- Entra security group **HSS CFO Demo Users** (`7c793464-7f36-4a98-bdb9-3cad53b8abe2`) contains the CFO, Claudia and David. To give someone access, add them to this group.
- The group grants Fabric workspace Viewer and semantic-model Build. A Dataverse Entra-group team (Basic User) gives read access to the Microsoft 365 Search connector and its connection reference.
- **HSS Finance Views** and the two **Snowflake** tools use **maker credentials** (the admin's connections), so users get no prompts. The data is synthetic and shared.
- **HSS Microsoft 365 Search** uses **end-user credentials**: each user connects once (Allow → Connect), so mail and Teams results are their own.
- Share the agent with the group in Copilot Studio (**Share** → add *HSS CFO Demo Users*).
