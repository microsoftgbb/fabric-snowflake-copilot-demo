"""Offline regression checks for sanitized configuration and deployment templates."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from demo_config import render_document, required


class ConfigurationTests(unittest.TestCase):
    def test_missing_and_placeholder_values_fail_closed(self):
        for value in ("", " ", "${FABRIC_WORKSPACE_ID}", "<workspace-id>"):
            with self.subTest(value=value), patch.dict(os.environ, {"FABRIC_WORKSPACE_ID": value}):
                with self.assertRaisesRegex(ValueError, "FABRIC_WORKSPACE_ID"):
                    required("FABRIC_WORKSPACE_ID")

    def test_bad_ids_and_template_injection_are_rejected(self):
        for value in ("not-a-uuid", str(uuid.UUID(int=0)), "a'; SELECT 1;--", "one\ntwo"):
            with self.subTest(value=value), patch.dict(os.environ, {"ENTRA_TENANT_ID": value}):
                with self.assertRaises(ValueError):
                    required("ENTRA_TENANT_ID")

    def test_connector_json_renders_all_targets(self):
        workspace, model = str(uuid.uuid4()), str(uuid.uuid4())
        with patch.dict(os.environ, {"FABRIC_WORKSPACE_ID": workspace, "FABRIC_MODEL_ID": model}):
            doc = json.loads(render_document(ROOT / "copilot/finance-measures-connector/apiDefinition.swagger.json"))
        parameters = next(iter(doc["paths"].values()))["post"]["parameters"]
        self.assertEqual([p["default"] for p in parameters[:2]], [workspace, model])

    def test_identity_url_and_host_validation(self):
        for key, value in (("TEST_USER_UPN", "admin"), ("DATAVERSE_URL", "http://tenant.crm.dynamics.com"),
                           ("DATAVERSE_URL", "https://user:pass@tenant.crm.dynamics.com"),
                           ("SNOWFLAKE_HOST", "unexpected-host.invalid"),
                           ("COPILOT_SCHEMA_NAME", "invalid-publisher_Agent")):
            with self.subTest(key=key), patch.dict(os.environ, {key: value}):
                with self.assertRaises(ValueError):
                    required(key)

    def test_content_render_preserves_stager_references(self):
        values = {"M365_TENANT_DOMAIN": "contoso.onmicrosoft.com", "CFO_UPN": "cfo@contoso.com",
                  "FINANCE_ANALYST_UPN": "analyst@contoso.com", "UNIT_MANAGER_UPN": "manager@contoso.com"}
        with patch.dict(os.environ, values):
            doc = json.loads(render_document(ROOT / "workiq/prairie-valley-labour/manifest.json"))
        self.assertIn("{{doclink:oct-commentary}}", doc["mail"][0]["body"])
        self.assertEqual(doc["people"][0]["upn"], values["CFO_UPN"])
        self.assertEqual(doc["sharepoint"]["documents"][-1]["restrictTo"], ["cfo", "claudia"])

    def test_missing_config_writes_no_partial_output(self):
        destination = ROOT / ".local-validation" / "must-not-exist"
        environment = dict(os.environ)
        environment.pop("FABRIC_WORKSPACE_ID", None)
        environment.pop("FABRIC_MODEL_ID", None)
        result = subprocess.run(
            [sys.executable, "configure.py", "--out", str(destination),
             "copilot/finance-measures-connector/apiDefinition.swagger.json"],
            cwd=ROOT, env=environment, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("FABRIC_WORKSPACE_ID", result.stderr)
        self.assertFalse(destination.exists())

    def test_document_topic_keeps_invoker_on_both_calls(self):
        with patch.dict(os.environ, {"M365_CONNECTION_REFERENCE": "heath_HeathServicesCFOOrchestrator.shared_m365",
                                    "SHAREPOINT_SITE_URL": "https://contoso.sharepoint.com/sites/demo"}):
            text = render_document(ROOT / "copilot/orchestrator/topics/FindDocument.mcs.yml")
        self.assertEqual(text.count("mode: Invoker"), 2)
        self.assertNotIn("${", text)
        self.assertIn('value: ="not_found"', text)
        self.assertIn('"unreadable", "found"', text)

    def test_sql_preview_never_needs_credentials_or_connector_dependency(self):
        environment = dict(os.environ)
        environment.pop("SNOWFLAKE_PASSWORD", None)
        result = subprocess.run(
            [sys.executable, "snowflake/run_sql.py", "--render-only", "snowflake/03_cortex.sql"],
            cwd=ROOT, env=environment, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("CREATE OR REPLACE SEMANTIC VIEW", result.stdout)
        self.assertNotIn("CREATE OR REPLACE MCP SERVER", result.stdout)

    def test_sql_multiline_instructions_are_one_statement(self):
        spec = importlib.util.spec_from_file_location("demo_run_sql", ROOT / "snowflake/run_sql.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        sql = "SELECT $$\nA sentence;\nAnother sentence.\n$$;\nSELECT 2;\n"
        self.assertEqual(len(list(module.statements(sql))), 2)

    def test_notebook_injection_imports_the_renamed_package(self):
        values = {"FABRIC_WORKSPACE_ID": str(uuid.uuid4()),
                  "FABRIC_LAKEHOUSE_ID": str(uuid.uuid4()),
                  "FABRIC_LAKEHOUSE_NAME": "HeathServicesLakehouse"}
        spec = importlib.util.spec_from_file_location("demo_notebooks", ROOT / "fabric/deploy_notebooks.py")
        module = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, values):
            spec.loader.exec_module(module)
        namespace = {}
        exec(compile(module.injector(), "<notebook-package-injection>", "exec"), namespace)
        from heath_services_fin.build import build_all
        observed, holdout, dimensions = build_all()
        self.assertTrue(observed["clinical_demand"])
        self.assertTrue(holdout["clinical_demand"])
        self.assertTrue(dimensions["dim_unit"])


if __name__ == "__main__":
    unittest.main()
