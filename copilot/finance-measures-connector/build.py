"""Generate script.csx and apiDefinition.swagger.json from views.py."""
import json
from views import VIEWS

DESCR = {
    "october_variance": "October 2026 month-end labour actual vs budget for the hospital total and each unit, with variance by cost line (regular, overtime, float pool, agency) and driver hours (vacancy, float pool, overtime, constant observation, sick calls).",
    "pay_period": "Current illustrative pay period 8-21 Nov 2026 (as of 15 Nov): budget, actual to date, projected cost, projected variance and %, agency commitments, hospital total and units.",
    "november_forecast": "November 2026 month-end: budget, actual MTD, simple run-rate forecast and variance %, demand-driven Low/Base/High forecasts and variance %, hospital total and units.",
    "scenarios": "Illustrative options S1-S5 for the rest of November with assumption, constraints, required approvals and modelled effect vs baseline (hospital).",
    "demand_signal": "Respiratory demand signal: admissions per day and share aged 75+ for the last 7 days (9-15 Nov) vs the prior 28 days.",
}
cs_entries = ",\n".join(f'            ["{k}"] = @"{v.replace(chr(34), chr(34)*2)}"' for k, v in VIEWS.items())
script = '''public class Script : ScriptBase
{
    private static readonly Dictionary<string, string> Views = new Dictionary<string, string>
    {
%s
    };

    public override async Task<HttpResponseMessage> ExecuteAsync()
    {
        var input = JObject.Parse(await this.Context.Request.Content.ReadAsStringAsync().ConfigureAwait(false));
        var view = (string)input["view"] ?? "";
        if (!Views.ContainsKey(view))
        {
            var bad = new HttpResponseMessage(HttpStatusCode.BadRequest);
            bad.Content = CreateJsonContent(new JObject { ["error"] = "Unknown view. Use one of: " + string.Join(", ", Views.Keys) }.ToString());
            return bad;
        }
        var body = new JObject
        {
            ["queries"] = new JArray(new JObject { ["query"] = Views[view] }),
            ["serializerSettings"] = new JObject { ["includeNulls"] = true }
        };
        this.Context.Request.Content = CreateJsonContent(body.ToString());
        var response = await this.Context.SendAsync(this.Context.Request, this.CancellationToken).ConfigureAwait(false);
        if (!response.IsSuccessStatusCode)
        {
            return response;
        }
        var parsed = JObject.Parse(await response.Content.ReadAsStringAsync().ConfigureAwait(false));
        var rows = new JArray();
        foreach (JObject row in parsed.SelectToken("results[0].tables[0].rows") ?? new JArray())
        {
            var outRow = new JObject();
            foreach (var p in row.Properties())
            {
                var name = p.Name;
                var i = name.LastIndexOf('[');
                if (i >= 0) { name = name.Substring(i + 1).TrimEnd(']'); }
                var v = p.Value;
                if (v.Type == JTokenType.Float || v.Type == JTokenType.Integer)
                {
                    var d = v.Value<double>();
                    if (name.Contains("%%") || name.Contains("Share"))
                    {
                        outRow[name] = Math.Round(d * 100, 1).ToString("0.0") + "%%";
                    }
                    else
                    {
                        outRow[name] = Math.Round(d, 2);
                    }
                }
                else
                {
                    outRow[name] = v;
                }
            }
            rows.Add(outRow);
        }
        var result = new HttpResponseMessage(HttpStatusCode.OK);
        result.Content = CreateJsonContent(new JObject
        {
            ["view"] = view,
            ["source"] = "Fabric semantic model governed measures (synthetic demonstration data - not AHS results)",
            ["currency"] = "CAD",
            ["rows"] = rows.ToString(Newtonsoft.Json.Formatting.None)
        }.ToString());
        return result;
    }
}
''' % cs_entries
open("script.csx", "w").write(script)

swagger = {
    "swagger": "2.0",
    "info": {"title": "HSS Finance Measures", "version": "1.0",
             "description": "Synthetic PoC: fast, fixed governed views over the Fabric semantic model '05 - HSS Shared Services Model' (Power BI executeQueries) as the signed-in user. Returns exact measure values in about 2 seconds."},
    "host": "api.powerbi.com", "basePath": "/", "schemes": ["https"],
    "consumes": ["application/json"], "produces": ["application/json"],
    "paths": {"/v1.0/myorg/groups/{groupId}/datasets/{datasetId}/executeQueries": {"post": {
        "operationId": "GetFinanceView",
        "summary": "Get a governed finance view",
        "description": "Fast governed finance numbers (synthetic) from the Fabric semantic model. Choose a view: october_variance, pay_period, november_forecast, scenarios or demand_signal. Report values exactly as returned.",
        "x-ms-visibility": "important",
        "parameters": [
            {"name": "groupId", "in": "path", "required": True, "type": "string", "default": "7feab92a-3dfc-44e7-979a-b4aeec04ef90", "x-ms-visibility": "internal"},
            {"name": "datasetId", "in": "path", "required": True, "type": "string", "default": "06099ef0-5441-45da-9745-a9607299f7dc", "x-ms-visibility": "internal"},
            {"name": "body", "in": "body", "required": True, "schema": {"type": "object", "required": ["view"], "properties": {
                "view": {"type": "string", "title": "View", "enum": list(VIEWS), "description": "october_variance = Oct actual vs budget, cost lines, driver hours; pay_period = 8-21 Nov projection; november_forecast = run-rate vs demand-driven Low/Base/High; scenarios = options S1-S5; demand_signal = respiratory admissions/day and 75+ share."}}}}],
        "responses": {"200": {"description": "Rows", "schema": {"type": "object", "properties": {
            "view": {"type": "string"}, "source": {"type": "string"}, "currency": {"type": "string"},
            "rows": {"type": "array", "items": {"type": "object"}}}}}}}}},
    "securityDefinitions": {"oauth2-auth": {"type": "oauth2", "flow": "accessCode", "authorizationUrl": "https://login.microsoftonline.com/common/oauth2/authorize", "tokenUrl": "https://login.windows.net/common/oauth2/authorize", "scopes": {}}},
    "security": [{"oauth2-auth": []}],
}
json.dump(swagger, open("apiDefinition.swagger.json", "w"), indent=2)
print("built", len(script), "chars")
