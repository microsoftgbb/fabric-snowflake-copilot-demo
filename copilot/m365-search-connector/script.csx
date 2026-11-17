public class Script : ScriptBase
{
    public override async Task<HttpResponseMessage> ExecuteAsync()
    {
        var input = JObject.Parse(await this.Context.Request.Content.ReadAsStringAsync().ConfigureAwait(false));
        var entityType = (string)input["entityType"] ?? "message";
        if (entityType == "siteFiles")
        {
            return await SiteFiles((string)input["siteUrl"] ?? (string)input["query"] ?? "", "").ConfigureAwait(false);
        }
        var size = Math.Max(1, Math.Min(25, (int?)input["size"] ?? 8));
        var request = new JObject
        {
            ["entityTypes"] = entityType == "driveItem" ? new JArray("driveItem", "listItem") : new JArray(entityType),
            ["query"] = new JObject { ["queryString"] = (string)input["query"] ?? "" },
            ["from"] = 0,
            ["size"] = size
        };

        var body = new JObject { ["requests"] = new JArray(request) };
        this.Context.Request.Content = CreateJsonContent(body.ToString());

        var response = await this.Context.SendAsync(this.Context.Request, this.CancellationToken).ConfigureAwait(false);
        var text = await response.Content.ReadAsStringAsync().ConfigureAwait(false);
        if (!response.IsSuccessStatusCode)
        {
            return response;
        }

        var hits = new JArray();
        var total = 0;
        foreach (var container in JObject.Parse(text)["value"]?[0]?["hitsContainers"] ?? new JArray())
        {
            total += (int?)container["total"] ?? 0;
            foreach (var hit in container["hits"] ?? new JArray())
            {
                var r = hit["resource"] ?? new JObject();
                string from = (string)r.SelectToken("from.emailAddress.name")
                    ?? (string)r.SelectToken("from.user.displayName")
                    ?? (string)r.SelectToken("organizer.emailAddress.name")
                    ?? (string)r.SelectToken("lastModifiedBy.user.displayName") ?? "";
                string date = (string)r["receivedDateTime"] ?? (string)r["createdDateTime"]
                    ?? (string)r.SelectToken("start.dateTime") ?? (string)r["lastModifiedDateTime"] ?? "";
                string title = (string)r["subject"] ?? (string)r["name"] ?? (string)r.SelectToken("fields.title") ?? (string)r.SelectToken("fields.fileLeafRef") ?? (string)r.SelectToken("channelIdentity.channelId") ?? "";
                hits.Add(new JObject
                {
                    ["title"] = title,
                    ["summary"] = entityType == "message"
                        ? "Sender's own words in this message: " + await OwnText((string)hit["hitId"] ?? (string)r["id"]).ConfigureAwait(false)
                        : Regex.Replace((string)hit["summary"] ?? (string)r["bodyPreview"] ?? "", "<[^>]+>", ""),
                    ["from"] = from,
                    ["date"] = date,
                    ["link"] = (string)r["webLink"] ?? (string)r["webUrl"] ?? "",
                    ["type"] = entityType
                });
            }
        }
        var result = new HttpResponseMessage(HttpStatusCode.OK);
        result.Content = CreateJsonContent(new JObject { ["total"] = total, ["hits"] = hits }.ToString());
        return result;
    }

    private async Task<string> OwnText(string id)
    {
        if (string.IsNullOrEmpty(id)) { return ""; }
        var req = new HttpRequestMessage(HttpMethod.Get, "https://graph.microsoft.com/v1.0/me/messages/" + Uri.EscapeDataString(id) + "?$select=uniqueBody");
        req.Headers.Authorization = this.Context.Request.Headers.Authorization;
        req.Headers.Add("Prefer", "outlook.body-content-type=\"text\"");
        var resp = await this.Context.SendAsync(req, this.CancellationToken).ConfigureAwait(false);
        if (!resp.IsSuccessStatusCode) { return ""; }
        var body = (string)JObject.Parse(await resp.Content.ReadAsStringAsync().ConfigureAwait(false)).SelectToken("uniqueBody.content") ?? "";
        body = Regex.Replace(body, "\\s+", " ").Trim();
        return body.Length > 700 ? body.Substring(0, 700) + "..." : body;
    }

    private async Task<JObject> GraphGet(string url)
    {
        var req = new HttpRequestMessage(HttpMethod.Get, url);
        req.Headers.Authorization = this.Context.Request.Headers.Authorization;
        var resp = await this.Context.SendAsync(req, this.CancellationToken).ConfigureAwait(false);
        if (!resp.IsSuccessStatusCode) { return null; }
        return JObject.Parse(await resp.Content.ReadAsStringAsync().ConfigureAwait(false));
    }

    private async Task<HttpResponseMessage> SiteFiles(string siteUrl, string query)
    {
        var hits = new JArray();
        var u = new Uri(siteUrl);
        var site = await GraphGet("https://graph.microsoft.com/v1.0/sites/" + u.Host + ":" + u.AbsolutePath.TrimEnd('/')).ConfigureAwait(false);
        if (site != null)
        {
            var queue = new Queue<string>();
            queue.Enqueue("https://graph.microsoft.com/v1.0/sites/" + (string)site["id"] + "/drive/root/children?$select=id,name,webUrl,lastModifiedDateTime,folder,file&$top=200");
            var pages = 0;
            while (queue.Count > 0 && pages < 15)
            {
                pages++;
                var page = await GraphGet(queue.Dequeue()).ConfigureAwait(false);
                if (page == null) { continue; }
                foreach (var item in page["value"] ?? new JArray())
                {
                    if (item["folder"] != null)
                    {
                        queue.Enqueue("https://graph.microsoft.com/v1.0/sites/" + (string)site["id"] + "/drive/items/" + (string)item["id"] + "/children?$select=id,name,webUrl,lastModifiedDateTime,folder,file&$top=200");
                    }
                    else
                    {
                        hits.Add(new JObject { ["title"] = (string)item["name"], ["summary"] = "", ["from"] = "", ["date"] = (string)item["lastModifiedDateTime"], ["link"] = (string)item["webUrl"], ["type"] = "siteFiles" });
                    }
                }
            }
        }
        var result = new HttpResponseMessage(HttpStatusCode.OK);
        result.Content = CreateJsonContent(new JObject { ["total"] = hits.Count, ["hits"] = hits }.ToString());
        return result;
    }
}
