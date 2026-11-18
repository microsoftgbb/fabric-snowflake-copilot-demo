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
        if (entityType == "docText")
        {
            return await DocText((string)input["query"] ?? "").ConfigureAwait(false);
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

    // Reads a .docx as the signed-in user: the file is located by listing the site with their permissions, so a file they can't open is never read.
    private async Task<HttpResponseMessage> DocText(string link)
    {
        var hits = new JArray();
        var u = new Uri(link);
        var segments = u.AbsolutePath.Split(new[] { '/' }, StringSplitOptions.RemoveEmptyEntries);
        var siteUrl = segments.Length >= 2 ? u.Scheme + "://" + u.Host + "/" + segments[0] + "/" + segments[1] : "";
        var site = siteUrl == "" ? null : await GraphGet("https://graph.microsoft.com/v1.0/sites/" + u.Host + ":/" + segments[0] + "/" + segments[1]).ConfigureAwait(false);
        JToken match = null;
        if (site != null)
        {
            var queue = new Queue<string>();
            queue.Enqueue("https://graph.microsoft.com/v1.0/sites/" + (string)site["id"] + "/drive/root/children?$select=id,name,webUrl,lastModifiedDateTime,folder,file&$top=200");
            var pages = 0;
            while (queue.Count > 0 && pages < 15 && match == null)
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
                    else if (string.Equals((string)item["webUrl"], link, StringComparison.OrdinalIgnoreCase))
                    {
                        match = item;
                        break;
                    }
                }
            }
        }
        var name = match == null ? "" : (string)match["name"] ?? "";
        if (match != null && name.EndsWith(".docx", StringComparison.OrdinalIgnoreCase))
        {
            var meta = await GraphGet("https://graph.microsoft.com/v1.0/sites/" + (string)site["id"] + "/drive/items/" + (string)match["id"] + "").ConfigureAwait(false);
            var download = meta == null ? null : (string)meta["@microsoft.graph.downloadUrl"];
            if (download != null)
            {
                var resp = await this.Context.SendAsync(new HttpRequestMessage(HttpMethod.Get, download), this.CancellationToken).ConfigureAwait(false);
                if (resp.IsSuccessStatusCode)
                {
                    var text = DocxText(await resp.Content.ReadAsByteArrayAsync().ConfigureAwait(false));
                    hits.Add(new JObject { ["title"] = name, ["summary"] = text.Length > 15000 ? text.Substring(0, 15000) : text, ["from"] = "", ["date"] = (string)match["lastModifiedDateTime"], ["link"] = link, ["type"] = "docText" });
                }
            }
        }
        var result = new HttpResponseMessage(HttpStatusCode.OK);
        result.Content = CreateJsonContent(new JObject { ["total"] = hits.Count, ["hits"] = hits }.ToString());
        return result;
    }

    private static string DocxText(byte[] bytes)
    {
        XNamespace w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main";
        using (var zip = new System.IO.Compression.ZipArchive(new MemoryStream(bytes), System.IO.Compression.ZipArchiveMode.Read))
        {
            var entry = zip.GetEntry("word/document.xml");
            if (entry == null) { return ""; }
            XDocument doc;
            using (var s = entry.Open()) { doc = XDocument.Load(s); }
            var lines = new List<string>();
            var body = doc.Root.Element(w + "body");
            foreach (var block in body.Elements())
            {
                if (block.Name == w + "p")
                {
                    var t = string.Concat(block.Descendants(w + "t").Select(x => x.Value)).Trim();
                    if (t.Length > 0) { lines.Add(t); }
                }
                else if (block.Name == w + "tbl")
                {
                    foreach (var row in block.Elements(w + "tr"))
                    {
                        lines.Add(string.Join(" | ", row.Elements(w + "tc").Select(c => string.Join(" ", c.Descendants(w + "p").Select(p => string.Concat(p.Descendants(w + "t").Select(x => x.Value)).Trim())).Trim())));
                    }
                }
            }
            return string.Join("\n", lines);
        }
    }
}
