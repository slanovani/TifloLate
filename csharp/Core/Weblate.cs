using System.Net;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

namespace TifloLate.Core;
public class ApiError(string message) : Exception(message);
public sealed class BatchHaltError(string message) : ApiError(message);
public sealed class ConflictError(string message) : ApiError(message);

public static class Data
{
    public static string Text(this JsonNode? n, string key, string fallback = "") =>
        n?[key] is JsonValue v && v.TryGetValue<string>(out var s) ? s : fallback;
    public static int Int(this JsonNode? n, string key, int fallback = -1) =>
        n?[key] is JsonValue v && v.TryGetValue<int>(out var i) ? i : fallback;
    public static bool Bool(this JsonNode? n, string key) =>
        n?[key] is JsonValue v && v.TryGetValue<bool>(out var b) && b;
    public static long Id(this JsonObject n) => n["id"]?.GetValue<long>() ?? throw new ApiError("Una cadena no tiene identificador.");
    public static JsonObject Clone(this JsonObject n) => (JsonObject)n.DeepClone();
    public static string[] Forms(JsonNode? n)
    {
        if (n is JsonValue v && v.TryGetValue<string>(out var s)) return [s];
        if (n is JsonArray arr && arr.All(i => i is JsonValue x && x.TryGetValue<string>(out _)))
            return arr.Select(i => i!.GetValue<string>()).ToArray();
        throw new ApiError("Weblate devolvió un formato de cadena inesperado.");
    }
    public static JsonArray Array(IEnumerable<string> a) => new(a.Select(s => (JsonNode?)JsonValue.Create(s)).ToArray());
    public static string[] Source(JsonObject u) => Forms(u["source"] ?? new JsonArray());
    public static string[] Targets(JsonObject u) => Forms(u["target"] ?? new JsonArray(JsonValue.Create("")));
    public static string[] TargetForms(JsonObject u, int number = 0)
    {
        var a = Targets(u);
        if (Source(u).Length > 1 && number > a.Length && a.Length <= 1 && a.All(string.IsNullOrEmpty))
            a = Enumerable.Repeat("", number).ToArray();
        return a.Length == 0 ? [""] : a;
    }
    public static bool Editable(JsonObject u) => u.Int("state") is 0 or 10 or 20 && !u.Bool("approved");
    public static string StateName(JsonObject u) => u.Int("state") switch
    { 0 => "Sin traducir", 10 => "Necesita edición", 20 => "Traducida", 30 => "Aprobada", 100 => "Solo lectura", var i => $"Estado no compatible: {i}" };
    public static string Spoken(string[] a, string empty)
    {
        var normalized = a.Select(s => Regex.Replace(s.Trim(), @"\s+", " ")).ToArray();
        return normalized.Length <= 1 ? normalized.FirstOrDefault() is { Length: > 0 } s ? s : empty
            : string.Join("; ", normalized.Select((s, i) => $"Forma {i + 1}: {(s.Length == 0 ? "vacía" : s)}"));
    }
    public static string Label(JsonObject u) => $"{StateName(u)}. Original: {Spoken(Source(u), "cadena vacía")}. Traducción: {Spoken(Targets(u), "sin traducción")}.";
    public static readonly (string Caption, string Query)[] Filters =
        [("Todas", ""), ("Pendientes", "state:<translated"), ("Sin traducir", "state:empty"), ("Necesitan edición", "state:needs-editing"),
        ("Traducidas", "state:translated"), ("Aprobadas", "state:approved"), ("Con errores de validación", "has:check")];
    public static string Query(int filter, string search)
    {
        var cond = Filters[filter].Query; search = search.Trim();
        return cond.Length > 0 && search.Length > 0 ? $"({cond}) AND ({search})" : cond.Length > 0 ? cond : search;
    }
    public static bool SameVersion(JsonObject a, JsonObject b) =>
        a.Id() == b.Id() && Source(a).SequenceEqual(Source(b)) && Targets(a).SequenceEqual(Targets(b)) &&
        a.Int("state") == b.Int("state") && JsonNode.DeepEquals(a["content_hash"], b["content_hash"]) &&
        JsonNode.DeepEquals(a["last_updated"], b["last_updated"]);
    public static JsonObject ValidateSave(JsonObject unit, string[] values, bool needs, int number)
    {
        if (!Editable(unit)) throw new ApiError("Esta cadena no admite edición en esta versión.");
        if (values.Length != TargetForms(unit, number).Length || values.Any(v => v is null))
            throw new ApiError("La cantidad de formas de traducción no es válida.");
        if (!values.All(string.IsNullOrEmpty) && values.Any(string.IsNullOrEmpty) && !needs)
            throw new ApiError("Completa todas las formas o marca «Necesita edición».");
        return new JsonObject { ["target"] = Array(values), ["state"] = values.All(string.IsNullOrEmpty) ? 0 : needs ? 10 : 20 };
    }
    public static string Language(JsonObject t)
    {
        var lang = t["language"]; var name = lang.Text("name", t.Text("name", t.Text("language_code")));
        var code = lang.Text("code", t.Text("language_code"));
        var percent = t["translated_percent"]?.ToString();
        return $"{name} ({code})" + (percent is null ? "" : $". Traducido: {percent}%");
    }
}
public sealed record Page(List<JsonObject> Results, int Count, string? Next, string? Previous, string Url, int Offset = 0)
{
    public string Position(int index) => $"{Offset + index + 1} de {Count}";
    public string Label(int i) => ChainListEntry.Create(this, i).AccessibleText;
    public string Range => Results.Count == 0 ? $"Sin cadenas en esta página. Total de resultados: {Count}."
        : $"Cadenas {Offset + 1} a {Offset + Results.Count} de {Count} resultados.";
    public Page Adjacent(Page page, int direction) => page with { Offset = direction switch
    { 1 => Offset + Results.Count, -1 => Math.Max(0, Offset - page.Results.Count), _ => throw new ArgumentException("Dirección no válida.") } };
    public static Page Parse(JsonNode? n, string url)
    {
        var array = n is JsonArray a ? a : n is JsonObject o ? o["results"] as JsonArray : null;
        if (array == null || array.Any(x => x is not JsonObject)) throw new ApiError("La respuesta no es una lista de Weblate.");
        return new(array.Cast<JsonObject>().ToList(), n is JsonArray ? array.Count : n.Int("count", array.Count),
            n is JsonObject ? NullIfEmpty(n.Text("next")) : null, n is JsonObject ? NullIfEmpty(n.Text("previous")) : null, url);
    }
    private static string? NullIfEmpty(string s) => s.Length == 0 ? null : s;
}
public interface IWeblate : IDisposable
{
    string Server { get; }
    Task<List<JsonObject>> Projects();
    Task<List<JsonObject>> Components(JsonObject project);
    Task<List<JsonObject>> Translations(JsonObject component);
    Task<Page> Units(JsonObject translation, int filter, string query);
    Task<Page> GetPage(string url);
    Task<JsonObject> Save(JsonObject unit, string[] values, bool needs, int number);
}

public sealed class WeblateClient : IWeblate
{
    public string Server { get; }
    private readonly Uri api;
    private readonly string token;
    private readonly HttpClient http;
    public WeblateClient(string server, string token, HttpMessageHandler? handler = null)
    {
        server = server.Trim().TrimEnd('/');
        if (!Uri.TryCreate(server, UriKind.Absolute, out var u) ||
            !(u.Scheme == "https" || u.Scheme == "http" && u.IsLoopback) || u.Host.Length == 0 ||
            u.UserInfo.Length > 0 || u.Query.Length > 0 || u.Fragment.Length > 0)
            throw new ApiError("Usa la dirección base HTTPS del servidor, sin parámetros ni credenciales. HTTP solo está permitido en localhost.");
        token = token.Trim();
        if (token.Length == 0 || token.Any(char.IsWhiteSpace)) throw new ApiError("Introduce una clave API válida.");
        Server = server.EndsWith("/api", StringComparison.Ordinal) ? server[..^4] : server;
        api = new Uri(Server + "/api/");
        this.token = token;
        http = new HttpClient(handler ?? new HttpClientHandler { AllowAutoRedirect = false, UseCookies = false }) { Timeout = TimeSpan.FromSeconds(25) };
    }
    public Uri Resolve(string url, Uri? relative = null)
    {
        if (!Uri.TryCreate(relative ?? api, url, out var u) || u.Scheme != api.Scheme ||
            !string.Equals(u.IdnHost, api.IdnHost, StringComparison.OrdinalIgnoreCase) || u.Port != api.Port ||
            u.UserInfo.Length != 0 || u.Fragment.Length != 0 || !u.AbsolutePath.StartsWith(api.AbsolutePath, StringComparison.Ordinal) ||
            u.AbsolutePath.Contains("%2f", StringComparison.OrdinalIgnoreCase) || u.AbsolutePath.Contains("%5c", StringComparison.OrdinalIgnoreCase))
            throw new ApiError("Se rechazó una dirección fuera de la API del servidor.");
        return u;
    }
    private async Task<JsonNode?> Request(string url, HttpMethod? method = null, JsonObject? payload = null)
    {
        using var req = new HttpRequestMessage(method ?? HttpMethod.Get, Resolve(url));
        req.Headers.Authorization = new AuthenticationHeaderValue("Token", token);
        req.Headers.Accept.ParseAdd("application/json"); req.Headers.UserAgent.ParseAdd("TifloLate/" + BuildInfo.Version);
        if (payload != null) req.Content = new StringContent(payload.ToJsonString(), Encoding.UTF8, "application/json");
        try
        {
            using var response = await http.SendAsync(req).ConfigureAwait(false);
            int code = (int)response.StatusCode;
            if (code is >= 300 and < 400) throw new ApiError("El servidor redirigió la solicitud. Usa su dirección HTTPS definitiva.");
            var raw = await response.Content.ReadAsStringAsync().ConfigureAwait(false);
            if (!response.IsSuccessStatusCode)
            {
                var detail = "";
                try { if (raw.Length <= 8192) detail = (JsonNode.Parse(raw)?.ToJsonString() ?? "").Replace(token, "[oculto]"); } catch { }
                if (detail.Length > 1200) detail = detail[..1200];
                var message = $"HTTP {code}. " + (code switch { 401 => "Clave API no válida o caducada.", 403 => "Tu cuenta no tiene permiso para esta operación.", 404 => "No se encontró el recurso.", 429 => "Demasiadas solicitudes; espera un momento.", 423 => "El componente está bloqueado.", _ => "Weblate rechazó la solicitud." }) + " " + detail;
                throw code is 401 or 429 or 502 or 503 or 504 ? new BatchHaltError(message) : new ApiError(message);
            }
            return string.IsNullOrWhiteSpace(raw) ? null : JsonNode.Parse(raw);
        }
        catch (Exception e) when (e is HttpRequestException or TaskCanceledException or IOException)
        { throw new BatchHaltError("No se pudo conectar con Weblate o se agotó el tiempo de espera."); }
        catch (System.Text.Json.JsonException) { throw new ApiError("El servidor no devolvió JSON válido."); }
    }
    public async Task<Page> GetPage(string url)
    {
        var full = Resolve(url);
        var page = Page.Parse(await Request(full.AbsoluteUri).ConfigureAwait(false), full.AbsoluteUri);
        return page with { Next = page.Next == null ? null : Resolve(page.Next, full).AbsoluteUri, Previous = page.Previous == null ? null : Resolve(page.Previous, full).AbsoluteUri };
    }
    private async Task<List<JsonObject>> All(string url)
    {
        var result = new List<JsonObject>(); var seen = new HashSet<string>();
        string? next = Resolve(url).AbsoluteUri;
        while (next != null)
        {
            if (!seen.Add(next)) throw new ApiError("El servidor devolvió un ciclo de paginación.");
            var p = await GetPage(next).ConfigureAwait(false); result.AddRange(p.Results); next = p.Next;
        }
        return result;
    }
    public Task<List<JsonObject>> Projects() => All("projects/");
    private static string Required(JsonObject n, string key) => n.Text(key) is { Length: > 0 } s ? s : throw new ApiError("Falta un enlace en la respuesta del servidor.");
    public Task<List<JsonObject>> Components(JsonObject p) => All(Required(p, "components_list_url"));
    public Task<List<JsonObject>> Translations(JsonObject c) => All(Required(c, "translations_url"));
    public Task<Page> Units(JsonObject t, int filter, string query)
    {
        var url = Resolve(Required(t, "units_list_url")).AbsoluteUri;
        var q = Data.Query(filter, query);
        return GetPage(url + (q.Length == 0 ? "" : (url.Contains('?') ? "&" : "?") + "q=" + Uri.EscapeDataString(q)));
    }
    public async Task<JsonObject> Save(JsonObject unit, string[] values, bool needs, int number)
    {
        var payload = Data.ValidateSave(unit, values, needs, number);
        var path = $"units/{unit.Id()}/";
        var current = await Request(path).ConfigureAwait(false) as JsonObject ?? throw new ApiError("No se pudo consultar la cadena.");
        if (!Data.SameVersion(current, unit)) throw new ConflictError("La cadena cambió en el servidor. No se envió tu edición. Copia el borrador y recarga.");
        JsonObject updated;
        try
        {
            var result = await Request(path, HttpMethod.Patch, payload).ConfigureAwait(false);
            updated = result is JsonObject r && r["id"] != null && r.Id() == unit.Id() && r.ContainsKey("source") && r.ContainsKey("target") && r.ContainsKey("state") ? r
                : await Request(path).ConfigureAwait(false) as JsonObject ?? throw new ApiError("Respuesta incompleta.");
        }
        catch (ApiError e) { var m = "No se confirmó el guardado. Conserva tu borrador; comprueba la cadena antes de reintentar. " + e.Message; throw e is BatchHaltError ? new BatchHaltError(m) : new ApiError(m); }
        if (!Data.Targets(updated).SequenceEqual(values) || updated.Int("state") != payload.Int("state"))
            throw new ApiError("La respuesta del servidor no coincide con el texto o estado solicitado. Conserva tu borrador y recarga.");
        return updated;
    }
    public void Dispose() => http.Dispose();
}

public sealed class DemoClient : IWeblate
{
    public string Server => "Demostración sin conexión";
    private readonly List<JsonObject> rows = [];
    private (int Filter, string Search) query;
    public DemoClient()
    {
        Add(["Open file"], [""], 0, "menu.file.open");
        Add(["Save changes"], ["Guardar cambios"], 20, "menu.file.save");
        Add(["Delete %s?"], ["¿Eliminar %s?"], 10, "dialog.delete", "Conserva el marcador %s.");
        Add(["%d file selected", "%d files selected"], ["", ""], 0, "selection.count", "Conserva %d en ambas formas.");
        Add(["Screen reader"], ["Lector de pantalla"], 30, "settings.accessibility");
        Add(["Version 1.0"], ["Versión 1.0"], 100, "about.version");
        Add(["Connection lost.\nTry again."], [""], 0, "network.error", "Mensaje de dos líneas.");
    }
    private void Add(string[] s, string[] t, int state, string context, string note = "") => rows.Add(new JsonObject
        { ["id"] = (long)rows.Count + 1, ["source"] = Data.Array(s), ["target"] = Data.Array(t), ["state"] = state, ["context"] = context, ["note"] = note });
    public Task<List<JsonObject>> Projects() => Task.FromResult<List<JsonObject>>([new() { ["name"] = "Proyecto de demostración", ["slug"] = "demo" }]);
    public Task<List<JsonObject>> Components(JsonObject p) => Task.FromResult<List<JsonObject>>([new() { ["name"] = "Interfaz del programa", ["slug"] = "app" }]);
    public Task<List<JsonObject>> Translations(JsonObject c) => Task.FromResult<List<JsonObject>>([new() { ["language"] = new JsonObject { ["name"] = "Español", ["code"] = "es", ["plural"] = new JsonObject { ["number"] = 2 } }, ["language_code"] = "es", ["translated_percent"] = 57.1 }]);
    public Task<Page> Units(JsonObject t, int filter, string search) { query = (filter, search); return GetPage("0"); }
    public Task<Page> GetPage(string url)
    {
        int start = int.Parse(url);
        var data = rows.Where(u => (query.Filter switch { 0 => true, 1 => u.Int("state") is 0 or 10, 2 => u.Int("state") == 0, 3 => u.Int("state") == 10, 4 => u.Int("state") == 20, 5 => u.Int("state") == 30, _ => false })
            && (string.Join(" ", Data.Source(u).Concat(Data.Targets(u))) + " " + u.Text("context")).Contains(query.Search ?? "", StringComparison.OrdinalIgnoreCase)).ToList();
        return Task.FromResult(new Page(data.Skip(start).Take(4).Select(Data.Clone).ToList(), data.Count, start + 4 < data.Count ? (start + 4).ToString() : null, start > 0 ? (start - 4).ToString() : null, url));
    }
    public Task<JsonObject> Save(JsonObject unit, string[] values, bool needs, int number)
    {
        var payload = Data.ValidateSave(unit, values, needs, number);
        var current = rows.First(u => u.Id() == unit.Id());
        if (!Data.SameVersion(current, unit)) throw new ConflictError("La cadena ha cambiado. Recarga el proyecto.");
        current["target"] = payload["target"]!.DeepClone(); current["state"] = payload["state"]!.DeepClone();
        return Task.FromResult(current.Clone());
    }
    public void Dispose() { }
}
