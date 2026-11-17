public class Script : ScriptBase
{
    public override async Task<HttpResponseMessage> ExecuteAsync()
    {
        var input = JObject.Parse(await this.Context.Request.Content.ReadAsStringAsync().ConfigureAwait(false));
        var entityType = (string)input["entityType"] ?? "message";
        var size = Math.Max(1, Math.Min(25, (int?)input["size"] ?? 8));
        var request = new JObject
        {
            ["entityTypes"] = new JArray(entityType),
            ["query"] = new JObject { ["queryString"] = (string)input["query"] ?? "" },
            ["from"] = 0,
            ["size"] = size
        };
        if (entityType == "driveItem")
        {
            request["fields"] = new JArray("name", "webUrl", "lastModifiedDateTime", "lastModifiedBy");
        }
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
                string title = (string)r["subject"] ?? (string)r["name"] ?? (string)r.SelectToken("channelIdentity.channelId") ?? "";
                hits.Add(new JObject
                {
                    ["title"] = title,
                    ["summary"] = entityType == "message"
                        ? "Sender's own words (start of the message, quoted earlier messages excluded): " + Regex.Split((string)r["bodyPreview"] ?? "", "(From:|-----Original|On .{5,60} wrote:|________________)")[0].Trim()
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
}
