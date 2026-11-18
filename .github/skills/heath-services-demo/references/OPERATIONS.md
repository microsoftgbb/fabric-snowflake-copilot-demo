# Heath Services operations

All commands run from the repository root. Cloud steps require separate approval.
Credentials are supplied from an approved secret store immediately before use;
the Python helpers do not automatically read any credentials file.

## Local validation

Use dedicated directories instead of overwriting existing demo output:

```bash
python3 -m unittest discover -s tests -v
python3 data/generator/generate.py --out .local-validation/out
python3 data/generator/validate.py --out .local-validation/out --skip-repro
python3 data/generator/run_forecast.py --out .local-validation/out
python3 data/generator/reference_answers.py --out .local-validation/out
python3 copilot/finance-measures-connector/build.py
```

`--skip-repro` avoids the validator's OS-temporary-directory check. To verify
reproducibility without that directory, generate a second independent output under
`.local-validation/repro` and compare every source/reference CSV byte-for-byte.
The local Python package is `data/generator/heath_services_fin`; Fabric notebook
deployment injects that same package. Delete only your validation output afterward.
The executive narrative retains the expected financial reference values.

For intentional source loading, generate the reviewed dataset under `data/out/`
because loaders read that location. Do not replace existing output without consent.

## Data platform

1. **Fabric foundation.** Create/select a dedicated workspace and schema-enabled
   lakehouse; record IDs and deployed names in the shell using `.env.example`.
   Enable service-principal Fabric API access and external OneLake app access only
   within the approved demo scope. Snowflake and Fabric region/capacity compatibility
   must be verified before promising the Iceberg-in-OneLake path.
2. **Oracle source.** Create the `heath-services-onprem` namespace, supply
   `oracle-credentials` as a Kubernetes Secret using an approved secret mechanism
   (`ORACLE_PASSWORD`, `APP_USER=HRFIN`, `APP_USER_PASSWORD`).
   Review storage class/resources in `k8s/oracle/oracle-hrfin.yaml`, then apply it.
   Its SQL listener uses an internal load balancer. Obtain its actual address.
   Port-forward `svc/oracle-hrfin` on port 1521 for loading; set `ORACLE_DSN`,
   `ORACLE_USER=HRFIN` and the matching `ORACLE_PASSWORD`, then run
   `python k8s/oracle/load_oracle.py`. This loader replaces demo tables.
3. **Gateway.** If needed, review `infra/gateway-vm.sh -h`, CIDRs, subscription,
   resource groups and AKS VNet. Supply an existing vault secret
   `gateway-vm-admin-password`; the script does not generate credentials.
   With approval, `bash infra/gateway-vm.sh -x install` provisions the peered
   Windows VM with inbound traffic denied. On that VM,
   `infra/bootstrap-gateway.ps1` invokes `infra/install-gateway.ps1`: pass the
   approved registration app, tenant, secret, recovery key, gateway name,
   gateway administrator object ID and region through a secure operator channel.
   Do not log these arguments. The scripts install PowerShell, DataGateway and
   Oracle client prerequisites; review download/version policies first.
4. **Gateway connection and ingestion.** Record the real gateway ID and Oracle
   listener DSN. Set `FABRIC_TOKEN` to a short-lived Fabric API token, plus
   `ORACLE_PASSWORD`, then run `python fabric/create_oracle_connection.py`.
   Record its connection ID as `FABRIC_ORACLE_CONNECTION_ID`.
   `python fabric/oracle_pipeline.py` creates/updates and runs the copy pipeline,
   overwriting `oracle_hrfin` lakehouse tables. Check job success before proceeding.
5. **Snowflake setup.** Supply `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER` and
   `SNOWFLAKE_PASSWORD` for an approved setup identity, separate from runtime.
   Preview with `python snowflake/run_sql.py --render-only snowflake/01_setup.sql`.
   After approval, omit `--render-only` to execute. The XS warehouse auto-suspends
   after 60 seconds; the resource monitor suspends at its 50-credit quota.
   Setup needs administrative DDL privileges; runtime does not.
6. **External volume consent.** Inspect `DESC EXTERNAL VOLUME
   ONELAKE_HEATH_SERVICES_EXVOL` in the approved SQL client. Complete its returned
   Azure consent flow, grant its Snowflake service principal the necessary write
   access to this demo workspace only, and verify with
   `SELECT SYSTEM$VERIFY_EXTERNAL_VOLUME('ONELAKE_HEATH_SERVICES_EXVOL');`.
   This write authority is for Snowflake table storage, not the connector role.
7. **Clinical load and shortcuts.** `python snowflake/load_snowflake.py` replaces
   four clinical Iceberg tables from observed CSVs. Create lakehouse shortcuts under
   `Tables/snowflake_clinical/{clinical_demand,admission_allocation,inpatient_capacity,historical_pattern}`.
   Point each to its actual generated Delta-enabled folder below
   `Files/snowflake_iceberg/`; Snowflake adds random suffixes, so do not guess them.
   Re-resolve after table replacement. Confirm `_delta_log` exists and refresh
   lakehouse SQL endpoint metadata. Do not upload held-out rows.
8. **Reference files and Gold.** Upload the generated `data/out/reference/` CSV
   directory to lakehouse `Files/reference/` (preserving filenames).
   Set workspace/lakehouse IDs and `FABRIC_LAKEHOUSE_NAME`. Deploy/run
   `python fabric/deploy_notebooks.py --only "05 - Build Predictive Gold" --run "05 - Build Predictive Gold"`.
   It validates landed sources and materializes `fin_predictive` Gold/forecast tables.
   Notebook 06 additionally requires `KEY_VAULT_URL`, `AZURE_OPENAI_CHAT_URL` and
   the approved vault's `aoai-key` secret. Its `approve` action changes a demo status
   field; it is not a substitute for reviewer authorization or an approval system.
9. **Semantic model.** Create an initial Direct Lake model against the lakehouse
   in Fabric, with a named expression `DL_Lakehouse` using the lakehouse SQL
   endpoint and `Sql.Database(..., [CreateNavigationProperties=false])`.
   Export/unpack its definition locally under ignored `deployment/base-model/`,
   containing `definition/model.tmdl` and `definition/relationships.tmdl`.
   Set `SEMANTIC_MODEL_BASE_PATH` to that directory. If no relationships exist,
   include an empty relationships file. This replaces the original tenant's
   historical model backup; no original model is needed.
   Use `STORAGE_TOKEN` for `https://storage.azure.com/` and run
   `fabric/delta_schemas.py` for every `schema/entity` listed in `TABLES` in
   `fabric/extend_semantic_model.py`; save its JSON as `deployment/schemas.json`.
   Run `python fabric/extend_semantic_model.py --schemas deployment/schemas.json --dry-run`
   and inspect `fabric/semantic_model_build/`. Then, with approval, run without
   `--dry-run`, and `bash fabric/refresh_model.sh -x refresh`.
   Re-export a clean base before repeating extensions; do not accumulate duplicates.
10. **Report and clinical semantic view.** Set workspace/model deployed names;
    `python fabric/create_report.py` builds *09 - CFO Predictive Finance*.
    Preview/run `snowflake/03_cortex.sql` with `run_sql.py` to create the semantic
    view and grant its use. It does not create a Cortex Agent or MCP server.

## Connectors and orchestration

1. Register/configure Entra OAuth apps in your tenant with approved delegated
   permissions: Power BI query permissions for Finance Views; Graph permissions
   sufficient for intended mail, chat, calendar and SharePoint search/read paths
   for M365 Context Search. Delegated permissions never grant more than the user
   can access. Do not replace them with application-wide Graph permissions.
2. For Snowflake, configure a resource app/audience `api://<your resource app ID>`
   and delegated scope `session:role:HEATH_SERVICES_DEMO_ROLE`; the connector client
   app requires that scope and approved consent. Match the v1 access-token issuer
   to `05_entra_external_oauth.sql`. Set `SNOWFLAKE_MAKER_UPN`, preview/run that SQL,
   and verify the maker receives only the runtime read-only role.
3. Register each connector's actual redirect URI in its OAuth client app, including
   a per-connector URI if the platform reports one. Keep client secrets in your
   approved vault. Do not paste them into files.
4. Build Finance Views locally, then render the three connector directories:
   `python configure.py --out deployment copilot/finance-measures-connector/*.json copilot/m365-search-connector/*.json copilot/snowflake-connector/*.json`.
   Copy each adjacent `script.csx` into the corresponding output directory when
   importing rendered connector files; do not change its allowlisted queries.
   Review rendered hosts, IDs, OAuth resources, semantic view, warehouse and role.
   Create connectors using the approved Power Platform UI/CLI and record their
   generated API names. In the Security UI, supply each secret securely.
5. For updates, `python copilot/update_connector_runtime.py <deployed-api-name>
   <source-connector-dir> <vault-secret-name>` renders and validates templates before
   obtaining credentials, updates runtime registration, and uploads any C# script.
   Set `POWER_PLATFORM_ENVIRONMENT_ID`, `KEY_VAULT_NAME`, `AZURE_SUBSCRIPTION_ID`.
   A CLI record update alone may not refresh the runtime. Never log response bodies
   containing secrets, signed script URLs or complete connector registrations.
6. Create the agent *Heath Services CFO Orchestrator* with a valid publisher prefix
   and record its full schema name as `COPILOT_SCHEMA_NAME` (for example
   `heath_HeathServicesCFOOrchestrator`). Create the three connections and record
   the exact deployed M365 connection reference as `M365_CONNECTION_REFERENCE`.
   Set `SHAREPOINT_SITE_URL` to the staged demo site. Render every orchestrator YAML
   with `configure.py --out deployment`, then import/apply settings, instructions
   and topics in Copilot Studio. Never import unresolved `${...}` templates.
7. Add **GetFinanceView**, **AskClinicalDemand**, **RunClinicalQuery** and
   **SearchM365** as tools. Finance and both Snowflake actions use shared maker
   connections; SearchM365 and both connector calls in FindDocument use **Invoker**.
   Refresh/re-add tool metadata after connector changes. Keep web search off.
   Do not add agent-level SharePoint knowledge, Fabric data agents or Work IQ MCP.
   Analyst→SQL ordering and exact-number quoting are model instructions, not
   deterministic authorization controls; the Snowflake role is the boundary.
8. Limit agent distribution to an approved Entra demo group. Configure Copilot
   Studio sharing, Dataverse connector/connection-reference access and M365 admin
   installation scope as required. Give only the maker the Fabric model read/Build
   access needed by its connection; shared aggregates are visible to all agent users.
   Publish to the Teams and Microsoft 365 Copilot channel only after validation.

## Microsoft 365 content

`workiq/prairie-valley-labour/manifest.json` is a template, not a live tenant manifest.
Set the tenant domain and three persona UPNs. Render it with `configure.py` into
`deployment/workiq/prairie-valley-labour/manifest.json` and copy its `docs/` folder
adjacent to that rendered manifest so the relative Markdown paths still resolve.
The content-staging tool's `{{doclink:...}}` and date placeholders must remain intact.
Show the staging tool's dry run, get approval, then stage only synthetic content.
Preserve the CFO briefing's unique permissions (`cfo` and `claudia` persona keys);
the `claudia`/`david` keys are fictional story labels, not tenant login names.
Confirm actual membership/access in SharePoint, not just the manifest intent.
Each requesting user approves their M365 connector connection once. Clean up
staged content only using its reviewed staging manifest/state, never blanket deletion.

## Live acceptance checks

Only after explicit approval:

- Set `PBI_TOKEN`, then run `python fabric/validate_measures.py` against the generated
  `data/out/reference_answers.json`. Reconcile every mismatch before presenting.
- Set Snowflake host/resource app ID and sign in as the shared maker; run
  `python snowflake/test_entra_path.py "Respiratory admissions per day Nov 9-15 2026"`.
  This tests Analyst plus SQL API with that delegated identity, not invoker identity.
  Separately demonstrate that the runtime role denies a prohibited write using a
  safe rollback-controlled test approved by the operator.
- Configure the Copilot public test client for delegated Invoke, environment URL,
  tenant, schema name, bot ID and Dataverse URL. Run
  `python copilot/test_persona.py cfo` and `python copilot/test_persona.py manager`.
  Sign-in must match the explicitly configured full UPN; caches are owner-only.
  Tests use live APIs and may follow connection-consent cards; review this behavior.
- Confirm five Finance Views only; clinical route uses Analyst then SQL; Microsoft
  365 content reflects the signed-in user. Ask an authorized user for the CFO
  briefing, then an unauthorized user for the same document. Verify it returns no
  restricted content or fabricated substitute. Test both `not_found` and `unreadable`.
- Test tool outage/missing configuration and document injection: no permissions
  granted, no finance fallback from documents, no invented result.

Report evidence as local inspection, demonstrated live behavior, or untested
assumption. Do not reuse verification claims from another tenant. Git history
was not sanitized; use a separately authorized history-remediation process if needed.
