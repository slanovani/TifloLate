using System.IO.Compression;
using System.Net;
using System.Text.Json.Nodes;
using TifloLate.Core;
// Comprobar también el ZIP real generado por CI con el actualizador de C#.
if (args.Length == 3 && args[0] == "--validate-package")
{
    var temporary = Path.Combine(Path.GetTempPath(), "tiflolate-package-" + Guid.NewGuid().ToString("N"));
    try
    {
        var folder = Updates.Extract(args[1], temporary, args[2]);
        if (!Updates.ValidateInstall(folder, args[2])) throw new Exception("Paquete real no válido.");
        Console.WriteLine("Paquete real validado con el actualizador de C#.");
    }
    finally { if (Directory.Exists(temporary)) Directory.Delete(temporary, true); }
    return;
}
int total = 0;
void Check(bool condition, string name)
{
    if (!condition) throw new Exception("FAIL: " + name);
    total++; Console.WriteLine("OK: " + name);
}
void Throws<T>(Action action, string name) where T : Exception
{
    try { action(); } catch (T) { Check(true, name); return; }
    throw new Exception("FAIL (no exception): " + name);
}
async Task ThrowsAsync<T>(Func<Task> action, string name) where T : Exception
{
    try { await action(); } catch (T) { Check(true, name); return; }
    throw new Exception("FAIL (no exception): " + name);
}
var demo = new DemoClient();
var project = (await demo.Projects())[0];
var component = (await demo.Components(project))[0];
var translation = (await demo.Translations(component))[0];
var page = await demo.Units(translation, 0, "");
Check(page.Results.Count == 4 && page.Count == 7, "página de demostración");
Check(page.Label(0).Contains("1 de 7") && page.Label(0).Contains("Original: Open file") && page.Label(0).Contains("sin traducción"), "posición global y etiqueta accesible");
var entry = ChainListEntry.Create(page, 0);
Check(entry.VisibleText.StartsWith("Open file") && entry.VisibleText.Contains("Traducción: sin traducción") &&
    !entry.VisibleText.Contains("1 de 7") && entry.ToString().Contains("1 de 7"), "texto visual sin posición; nombre accesible global");
var initialsPage = new Page([
    new JsonObject { ["id"] = 101L, ["source"] = "  Ábrir", ["target"] = "Prueba", ["state"] = 20 },
    new JsonObject { ["id"] = 102L, ["source"] = "2 items", ["target"] = "", ["state"] = 0 },
    new JsonObject { ["id"] = 103L, ["source"] = "Apple", ["target"] = "Manzana", ["state"] = 20 },
    new JsonObject { ["id"] = 104L, ["source"] = Data.Array(["Another", "Others"]), ["target"] = Data.Array(["Otro","Otros"]), ["state"] = 20 }
], 2000, null, null, "", 700);
var entries = initialsPage.Results.Select((_, i) => ChainListEntry.Create(initialsPage, i)).ToArray();
Check(ChainListEntry.FindNext(entries, -1, 'a') == 0, "inicial con espacio y acento");
Check(ChainListEntry.FindNext(entries, 0, 'A') == 2, "siguiente coincidencia, sin distinguir mayúsculas");
Check(ChainListEntry.FindNext(entries, 2, 'a') == 3 && entries[3].VisibleText.StartsWith("Another"), "primera forma plural");
Check(ChainListEntry.FindNext(entries, 3, 'a') == 0, "vuelta circular al inicio");
Check(ChainListEntry.FindNext(entries, 0, '2') == 1, "inicial numérica del original, no del índice");
Check(ChainListEntry.FindNext(entries, 1, '7') == -1, "no buscar en la posición accesible");
Check(ChainListEntry.FindNext(entries, 1, 'm') == -1, "no buscar en la traducción");
Check(ChainListEntry.FindNext(entries, 1, 'z') == -1 && ChainListEntry.FindNext([], -1, 'z') == -1, "sin coincidencia y lista vacía");
Check(entries[2].AccessibleText.StartsWith("703 de 2000.") && entries[2].VisibleText.StartsWith("Apple"), "posición global de otra página");
var next = page.Adjacent(await demo.GetPage(page.Next!), 1);
Check(next.Position(0) == "5 de 7" && next.Position(2) == "7 de 7", "página siguiente");
Check(next.Adjacent(await demo.GetPage(next.Previous!), -1).Position(3) == "4 de 7", "página anterior");
Check(!Data.Editable(next.Results[0]) && !Data.Editable(next.Results[1]), "aprobadas y solo lectura protegidas");
Check(Data.TargetForms(page.Results[3], 2).Length == 2, "formas plurales");
var emptyPlural = page.Results[3].Clone(); emptyPlural["target"] = "";
Check(Data.TargetForms(emptyPlural, 3).Length == 3, "ampliación de plurales vacíos");
Throws<ApiError>(() => Data.ValidateSave(page.Results[3], ["uno", ""], false, 2), "plural incompleto");
Check(Data.ValidateSave(page.Results[3], ["uno", ""], true, 2).Int("state") == 10, "plural marcado para edición");
Check(Data.ValidateSave(page.Results[3], ["", ""], false, 2).Int("state") == 0, "borrado explícito");
Check(Data.Query(2, "open") == "(state:empty) AND (open)", "filtro y búsqueda");
var queue = new DraftQueue();
queue.Stage(page.Results[0], ["Abrir"], false, 2);
queue.Stage(page.Results[3], ["%d archivo", "%d archivos"], false, 2);
Check(queue.Count == 2 && queue.Label(page, 0).Contains("Borrador sin guardar") && queue.Label(page, 0).Contains("Abrir"), "borradores y etiqueta");
var draftEntry = queue.Entry(page, 0);
Check(draftEntry.VisibleText.StartsWith("Open file") && draftEntry.VisibleText.Contains("Borrador sin guardar") && !draftEntry.VisibleText.Contains("1 de 7") &&
    draftEntry.AccessibleText.Contains("1 de 7") && draftEntry.AccessibleText.Contains("Abrir"), "borrador sin posición visible y con traducción accesible");
queue.Stage(page.Results[0], [""], false, 2);
Check(queue.Count == 1, "revertir elimina borrador");
queue.Stage(page.Results[0], ["Abrir"], false, 2);
var stored = await BatchResult.SaveAll(demo, queue.Snapshot());
Check(stored.Confirmed.Count == 2 && stored.Failed.Count == 0 && stored.Summary(true).Contains("sin envío al servidor"), "lote confirmado en demostración");
await ThrowsAsync<ConflictError>(() => demo.Save(page.Results[0], ["Otra"], false, 2), "conflicto de versión");
var failed = await BatchResult.SaveAll(demo, queue.Snapshot());
Check(failed.Confirmed.Count == 0 && failed.Failed.Count == 2, "conflictos conservados");
Check((await demo.Units(translation, 2, "")).Results.Count == 1, "filtro tras guardado");

using var client = new WeblateClient("https://example.org/weblate/", "secret");
Check(client.Resolve("units/1/").AbsoluteUri == "https://example.org/weblate/api/units/1/", "base con subruta");
Throws<ApiError>(() => client.Resolve("https://evil.test/weblate/api/units/"), "origen externo rechazado");
Throws<ApiError>(() => client.Resolve("../private/"), "ruta fuera de API rechazada");
Throws<ApiError>(() => new WeblateClient("http://example.org", "secret"), "HTTP remoto rechazado");
Throws<ApiError>(() => new WeblateClient("https://example.org", " spaced key "), "clave inválida");
var json = """{"id":1,"source":["Open"],"target":[""],"state":0}""";
var updated = """{"id":1,"source":["Open"],"target":["Abrir"],"state":20}""";
var handler = new FakeHandler((req, count) =>
{
    if (req.Headers.Authorization?.Parameter != "secret") throw new Exception("autorización");
    if (count == 1 && req.Method == HttpMethod.Get) return new(HttpStatusCode.OK) { Content = new StringContent(json) };
    if (count == 2 && req.Method == HttpMethod.Patch) return new(HttpStatusCode.OK) { Content = new StringContent(updated) };
    throw new Exception("solicitud adicional");
});
using var mocked = new WeblateClient("https://example.org", "secret", handler);
var unit = (JsonObject)JsonNode.Parse(json)!;
Check(Data.Targets(await mocked.Save(unit, ["Abrir"], false, 0))[0] == "Abrir" && handler.Count == 2, "GET de conflicto, PATCH y confirmación");
var deny = new FakeHandler((_, _) => new(HttpStatusCode.TooManyRequests));
using var limited = new WeblateClient("https://example.org", "secret", deny);
var batch = await BatchResult.SaveAll(limited, [new(unit, ["Abrir"], false, 0), new(page.Results[3], ["a","b"], false, 2)]);
Check(batch.Failed.Count == 2 && deny.Count == 1, "detener lote tras límite de API");
using var redirect = new WeblateClient("https://example.org", "secret", new FakeHandler((_, _) => new(HttpStatusCode.Redirect)));
await ThrowsAsync<ApiError>(async () => { await redirect.Projects(); }, "no seguir redirecciones autenticadas");

Check(Updates.VersionKey("0.2.0-beta.1").CompareTo(Updates.VersionKey("v0.1.2")) > 0, "semver migración");
Check(Updates.VersionKey("0.2.0").CompareTo(Updates.VersionKey("0.2.0-rc.1")) > 0, "semver estable");
Check(Environment.GetEnvironmentVariable("APP_VERSION") is not string expectedVersion || BuildInfo.Version == expectedVersion, "versión de distribución");
Throws<UpdateError>(() => Updates.VersionKey("1.0"), "semver inválida");
JsonObject ReleaseJson(string tag, bool beta, string digest = "") => new()
{
    ["draft"] = false, ["prerelease"] = beta, ["tag_name"] = tag, ["body"] = "Notas",
    ["assets"] = new JsonArray(new JsonObject {
        ["name"] = $"TifloLate-{tag}-Windows-x64.zip", ["state"] = "uploaded",
        ["browser_download_url"] = $"{Updates.Releases}/download/{tag}/TifloLate-{tag}-Windows-x64.zip",
        ["size"] = 123L, ["digest"] = digest == "" ? "sha256:" + new string('a',64) : digest
    })
};
var releases = new JsonArray(ReleaseJson("v0.2.0-beta.1", true), ReleaseJson("v0.1.3", false), ReleaseJson("v1.0.0", false, "invalid"));
Check(Updates.SelectRelease(releases, "0.1.2", false)?.Tag == "v0.1.3", "estable excluye beta y digest inválido");
Check(Updates.SelectRelease(releases, "0.1.2", true)?.Tag == "v0.2.0-beta.1", "canal beta");
var stable = new JsonArray(ReleaseJson("v0.2.0", false));
Check(Updates.SelectRelease(stable, "0.1.2", false)?.Tag == "v0.2.0", "actualización de Python a C# estable");
Check(Updates.SelectRelease(stable, "0.2.0-beta.1", false)?.Tag == "v0.2.0", "actualización de beta C# a C# estable");
Check(!Updates.ValidPart("..") && !Updates.ValidPart("CON.txt") && !Updates.ValidPart("a\\b") && !Updates.ValidPart("x.") && Updates.ValidPart("archivo.txt"), "nombres ZIP Windows");
var tmp = Path.Combine(Path.GetTempPath(), "tiflolate-tests-" + Guid.NewGuid().ToString("N")); Directory.CreateDirectory(tmp);
try
{
    var prefsPath = Path.Combine(tmp, "updates.json"); new UpdatePreferences(false, true).Save(prefsPath);
    Check(UpdatePreferences.Load(prefsPath) == new UpdatePreferences(false, true), "preferencias compatibles con Python");
    var saved = new SavedSession("https://example.org/weblate", "llave-ñ");
    Check(SessionStore.Deserialize(SessionStore.Serialize(saved)) == saved, "formato de sesión compatible");
    Check(!saved.ToString().Contains(saved.Token), "diagnóstico no contiene clave");
    if (OperatingSystem.IsWindows())
    {
        var testSessions = new SessionStore(Path.Combine(tmp, "session"), "TifloLate:test:" + Guid.NewGuid().ToString("N"));
        try { testSessions.Save(saved); Check(testSessions.Load() == saved, "credencial protegida Windows"); }
        finally { testSessions.Forget(); }
        Check(testSessions.Load() == null, "eliminar credencial de prueba");
    }
    void MakeInstall(string path, string version)
    { Directory.CreateDirectory(Path.Combine(path, "_internal")); File.WriteAllText(Path.Combine(path, Updates.Marker), version); File.WriteAllText(Path.Combine(path, Updates.App), "exe"); File.WriteAllText(Path.Combine(path, Updates.Helper), "helper"); }
    var old = Path.Combine(tmp, "old"); var staged = Path.Combine(tmp, "stage"); MakeInstall(old, "0.1.2"); MakeInstall(staged, "0.2.0-beta.1");
    Throws<IOException>(() => Updates.ReplaceInstall(old, staged, "0.1.2", "v0.2.0-beta.1", _ => throw new IOException()), "rollback si no se inicia");
    Check(Updates.ValidateInstall(old, "0.1.2"), "instalación anterior restaurada");
    var package = Path.Combine(tmp, "good.zip");
    using (var z = ZipFile.Open(package, ZipArchiveMode.Create))
    {
        z.CreateEntry("TifloLate/_internal/");
        foreach (var (name, contents) in new[] {(Updates.Marker, "0.2.0-beta.1"), (Updates.App, "exe"), (Updates.Helper, "helper")})
        { using var w = new StreamWriter(z.CreateEntry("TifloLate/" + name).Open()); w.Write(contents); }
    }
    Check(Updates.ValidateInstall(Updates.Extract(package, Path.Combine(tmp, "extract"), "v0.2.0-beta.1"), "v0.2.0-beta.1"), "paquete compatible");
    foreach (var bad in new[] { "TifloLate/../evil", "TifloLate\\evil", "TifloLate/CON", "TifloLate/evil." })
    {
        var zip = Path.Combine(tmp, Guid.NewGuid().ToString("N") + ".zip"); using (var z = ZipFile.Open(zip, ZipArchiveMode.Create)) z.CreateEntry(bad);
        Throws<UpdateError>(() => Updates.Extract(zip, Path.Combine(tmp, Guid.NewGuid().ToString("N")), "v0.2.0-beta.1"), "rechazar ZIP: " + bad);
    }
}
finally { Directory.Delete(tmp, true); }
Console.WriteLine($"{total} comprobaciones superadas.");

sealed class FakeHandler(Func<HttpRequestMessage, int, HttpResponseMessage> response) : HttpMessageHandler
{
    public int Count { get; private set; }
    protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken) => Task.FromResult(response(request, ++Count));
}
