using System.Diagnostics;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
namespace TifloLate.Core;
public sealed class UpdateError(string message) : Exception(message);
public sealed record UpdatePreferences(bool Automatic = true, bool Betas = false)
{
    public static UpdatePreferences Load(string? path = null)
    {
        try
        {
            path ??= Path.Combine(BuildInfo.ConfigDirectory, "updates.json");
            if (new FileInfo(path).Length > 4096) return new();
            var n = JsonNode.Parse(File.ReadAllText(path));
            if (n?["automatic"] is JsonValue a && a.TryGetValue<bool>(out var auto) &&
                n["betas"] is JsonValue b && b.TryGetValue<bool>(out var betas)) return new(auto, betas);
        }
        catch { }
        return new();
    }
    public void Save(string? path = null)
    {
        path ??= Path.Combine(BuildInfo.ConfigDirectory, "updates.json");
        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(path))!);
        var tmp = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try { File.WriteAllText(tmp, new JsonObject { ["automatic"] = Automatic, ["betas"] = Betas }.ToJsonString()); File.Move(tmp, path, true); }
        finally { if (File.Exists(tmp)) File.Delete(tmp); }
    }
}
public sealed record Release(string Tag, string Notes, string Url, string Digest, long Size)
{
    public string Page => Updates.Releases + "/tag/" + Tag;
}
public static class Updates
{
    public const string Repo = "slanovani/TifloLate", Releases = "https://github.com/" + Repo + "/releases";
    public const string Marker = "tiflolate-version.txt", App = "TifloLate.exe", Helper = "TifloLateUpdater.exe";
    public const long MaxArchive = 300L * 1024 * 1024, MaxExtract = 900L * 1024 * 1024;
    public static (int, int, int, int, int) VersionKey(string version)
    {
        var m = Regex.Match(version, @"^v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-(alpha|beta|rc)\.(0|[1-9][0-9]*))?\z");
        if (version.Length > 64 || !m.Success || !int.TryParse(m.Groups[1].Value, out var a) || !int.TryParse(m.Groups[2].Value, out var b) ||
            !int.TryParse(m.Groups[3].Value, out var c)) throw new UpdateError("La versión no tiene un formato compatible.");
        int n = 0; if (m.Groups[5].Success && !int.TryParse(m.Groups[5].Value, out n)) throw new UpdateError("Versión inválida.");
        return (a, b, c, m.Groups[4].Value switch { "alpha" => 0, "beta" => 1, "rc" => 2, _ => 3 }, n);
    }
    public static Release? SelectRelease(JsonNode? data, string current, bool betas)
    {
        if (data is not JsonArray list) throw new UpdateError("La respuesta de GitHub no tiene el formato esperado.");
        Release? best = null; var currentKey = VersionKey(current);
        foreach (var item in list.OfType<JsonObject>())
        {
            if (item["draft"] is not JsonValue d || !d.TryGetValue<bool>(out var draft) || draft) continue;
            var tag = item.Text("tag_name"); if (!tag.StartsWith('v')) continue;
            (int, int, int, int, int) key; try { key = VersionKey(tag); } catch (UpdateError) { continue; }
            if (key.CompareTo(currentKey) <= 0 || !betas && (key.Item4 != 3 || item["prerelease"] is not JsonValue p || !p.TryGetValue<bool>(out var pre) || pre)) continue;
            var name = $"TifloLate-{tag}-Windows-x64.zip"; var url = $"{Releases}/download/{tag}/{name}";
            if (item["assets"] is not JsonArray assets) continue;
            foreach (var asset in assets.OfType<JsonObject>())
            {
                if (asset.Text("name") != name || asset.Text("state") != "uploaded" || asset.Text("browser_download_url") != url ||
                    asset["size"] is not JsonValue s || !s.TryGetValue<long>(out var size) || size <= 0 || size > MaxArchive) continue;
                var digest = asset.Text("digest"); if (!Regex.IsMatch(digest, @"^sha256:[a-fA-F0-9]{64}\z")) continue;
                if (best == null || key.CompareTo(VersionKey(best.Tag)) > 0)
                { var notes = item.Text("body"); best = new(tag, notes[..Math.Min(24000, notes.Length)], url, digest[7..].ToLowerInvariant(), size); }
            }
        }
        return best;
    }
    static readonly HashSet<string> ApiHosts = new(StringComparer.OrdinalIgnoreCase) { "api.github.com" };
    static readonly HashSet<string> CdnHosts = new(StringComparer.OrdinalIgnoreCase) { "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com", "github-releases.githubusercontent.com" };
    public static bool SafeUrl(Uri u, ISet<string> hosts) => u.IsAbsoluteUri && u.Scheme == "https" && u.Port == 443 && u.UserInfo.Length == 0 && u.Fragment.Length == 0 && hosts.Contains(u.IdnHost);
    private static async Task<HttpResponseMessage> Open(HttpClient http, string address, HashSet<string> hosts, string accept, CancellationToken ct)
    {
        var uri = new Uri(address);
        for (int i = 0; i < 6; i++)
        {
            if (!SafeUrl(uri, hosts)) throw new UpdateError("Se rechazó una dirección fuera de GitHub por seguridad.");
            using var req = new HttpRequestMessage(HttpMethod.Get, uri);
            req.Headers.UserAgent.ParseAdd("TifloLate/" + BuildInfo.Version); req.Headers.Accept.ParseAdd(accept);
            var r = await http.SendAsync(req, HttpCompletionOption.ResponseHeadersRead, ct).ConfigureAwait(false);
            if ((int)r.StatusCode is >= 300 and < 400)
            {
                var location = r.Headers.Location; r.Dispose();
                if (location == null) throw new UpdateError("Redirección inválida.");
                uri = new Uri(uri, location); continue;
            }
            if (!r.IsSuccessStatusCode) { r.Dispose(); throw new UpdateError("GitHub rechazó la solicitud."); }
            return r;
        }
        throw new UpdateError("Demasiadas redirecciones.");
    }
    private static HttpClient Http() => new(new HttpClientHandler { AllowAutoRedirect = false, UseCookies = false }) { Timeout = TimeSpan.FromSeconds(25) };
    public static async Task<Release?> Check(bool betas)
    {
        using var http = Http(); using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(40)); var ct = cts.Token;
        using var response = await Open(http, "https://api.github.com/repos/" + Repo + "/releases?per_page=50", ApiHosts, "application/vnd.github+json", ct).ConfigureAwait(false);
        await using var input = await response.Content.ReadAsStreamAsync(ct).ConfigureAwait(false);
        using var output = new MemoryStream();
        await CopyBounded(input, output, 4 * 1024 * 1024, ct).ConfigureAwait(false);
        return SelectRelease(JsonNode.Parse(output.ToArray()), BuildInfo.Version, betas);
    }
    private static async Task<long> CopyBounded(Stream input, Stream output, long limit, CancellationToken ct, IncrementalHash? hash = null)
    {
        byte[] buffer = new byte[128 * 1024]; long total = 0;
        while (true)
        {
            var n = await input.ReadAsync(buffer.AsMemory(), ct).ConfigureAwait(false); if (n == 0) break;
            total += n; if (total > limit) throw new UpdateError("El contenido supera el tamaño permitido.");
            hash?.AppendData(buffer, 0, n); await output.WriteAsync(buffer.AsMemory(0, n), ct).ConfigureAwait(false);
        }
        return total;
    }
    public static async Task Download(Release r, string file)
    {
        VersionKey(r.Tag);
        if (r.Url != $"{Releases}/download/{r.Tag}/TifloLate-{r.Tag}-Windows-x64.zip" ||
            !Regex.IsMatch(r.Digest, @"^[a-f0-9]{64}\z") || r.Size <= 0 || r.Size > MaxArchive) throw new UpdateError("Metadatos de descarga no válidos.");
        using var http = Http(); using var timeout = new CancellationTokenSource(TimeSpan.FromMinutes(15)); var ct = timeout.Token;
        using var response = await Open(http, r.Url, CdnHosts, "application/octet-stream", ct).ConfigureAwait(false);
        await using var input = await response.Content.ReadAsStreamAsync(ct).ConfigureAwait(false);
        await using var output = new FileStream(file, FileMode.CreateNew, FileAccess.Write, FileShare.None);
        using var hash = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        var size = await CopyBounded(input, output, r.Size, ct, hash).ConfigureAwait(false);
        if (size != r.Size || !CryptographicOperations.FixedTimeEquals(hash.GetHashAndReset(), Convert.FromHexString(r.Digest)))
            throw new UpdateError("La descarga no coincide con el tamaño o SHA-256 publicado por GitHub.");
    }
    public static bool ValidPart(string part)
    {
        var stem = part.Split('.')[0].ToUpperInvariant();
        return part.Length is > 0 and <= 255 && part is not "." and not ".." && !part.EndsWith(' ') && !part.EndsWith('.') &&
            !part.Any(c => c < 32 || "<>:\"\\|?*".Contains(c)) &&
            stem is not ("CON" or "PRN" or "AUX" or "NUL" or "CONIN$" or "CONOUT$") &&
            !Regex.IsMatch(stem, @"^(COM|LPT)[1-9¹²³]$");
    }
    public static bool IsReparse(string path) => (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0;
    public static bool ValidateInstall(string folder, string version)
    {
        try
        {
            if (!Directory.Exists(folder) || IsReparse(folder)) return false;
            var marker = Path.Combine(folder, Marker); var inner = Path.Combine(folder, "_internal");
            if (!File.Exists(marker) || IsReparse(marker) || new FileInfo(marker).Length > 128 ||
                File.ReadAllText(marker).Trim() != version.TrimStart('v')) return false;
            return new[] { App, Helper }.All(n => File.Exists(Path.Combine(folder, n)) && !IsReparse(Path.Combine(folder, n))) &&
                Directory.Exists(inner) && !IsReparse(inner);
        }
        catch { return false; }
    }
    public static string Extract(string archive, string destination, string tag)
    {
        using var zip = ZipFile.OpenRead(archive);
        if (zip.Entries.Count is 0 or > 15000 || zip.Entries.Sum(e => e.Length) > MaxExtract) throw new UpdateError("El ZIP excede los límites de seguridad.");
        var paths = new Dictionary<string, (ZipArchiveEntry Entry, bool Directory)>(StringComparer.OrdinalIgnoreCase);
        foreach (var entry in zip.Entries)
        {
            var isDir = entry.FullName.EndsWith('/');
            var name = isDir ? entry.FullName[..^1] : entry.FullName; var parts = name.Split('/');
            var mode = (entry.ExternalAttributes >> 16) & 0xF000;
            if (parts[0] != "TifloLate" || parts.Any(p => !ValidPart(p)) || (parts.Length == 1 && !isDir) ||
                mode is not (0 or 0x8000 or 0x4000) || (entry.ExternalAttributes & 0x400) != 0 ||
                !paths.TryAdd(name, (entry, isDir))) throw new UpdateError("El ZIP contiene rutas, enlaces o nombres duplicados no permitidos.");
        }
        foreach (var path in paths.Keys)
        {
            var parts = path.Split('/');
            for (int i = 1; i < parts.Length; i++)
                if (paths.TryGetValue(string.Join('/', parts.Take(i)), out var parent) && !parent.Directory)
                    throw new UpdateError("El ZIP contiene una estructura incompatible.");
        }
        if (Directory.Exists(destination) || File.Exists(destination)) throw new UpdateError("La carpeta de extracción ya existe.");
        Directory.CreateDirectory(destination); var root = Path.GetFullPath(destination);
        foreach (var (name, value) in paths)
        {
            var target = Path.GetFullPath(Path.Combine(root, name.Replace('/', Path.DirectorySeparatorChar)));
            if (!target.StartsWith(root + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase)) throw new UpdateError("Ruta fuera del paquete.");
            if (value.Directory) Directory.CreateDirectory(target);
            else { Directory.CreateDirectory(Path.GetDirectoryName(target)!); using var input = value.Entry.Open(); using var output = new FileStream(target, FileMode.CreateNew); input.CopyTo(output); if (output.Length != value.Entry.Length) throw new UpdateError("Tamaño de archivo inesperado."); }
        }
        var install = Path.Combine(root, "TifloLate");
        if (!ValidateInstall(install, tag)) throw new UpdateError("El paquete no contiene la instalación solicitada.");
        return install;
    }
    public static async Task<string> Prepare(Release release, string install)
    {
        if (!ValidateInstall(install, BuildInfo.Version) || VersionKey(release.Tag).CompareTo(VersionKey(BuildInfo.Version)) <= 0) throw new UpdateError("La instalación o versión no admite actualización.");
        var work = Path.Combine(Path.GetDirectoryName(install)!, ".tiflolate-update-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(work);
        try
        {
            var archive = Path.Combine(work, "update.zip");
            await Download(release, archive).ConfigureAwait(false);
            await Task.Run(() => Extract(archive, Path.Combine(work, "package"), release.Tag)).ConfigureAwait(false);
            File.Delete(archive); File.Copy(Path.Combine(install, Helper), Path.Combine(work, Helper)); return work;
        }
        catch { try { Directory.Delete(work, true); } catch { } throw; }
    }
    public static void Launch(string work, string install, string tag)
    {
        if (!ValidateInstall(install, BuildInfo.Version) || !ValidateInstall(Path.Combine(work, "package", "TifloLate"), tag))
            throw new UpdateError("La actualización preparada ya no es válida.");
        var info = new ProcessStartInfo(Path.Combine(work, Helper)) { WorkingDirectory = work, UseShellExecute = false };
        foreach (var arg in new[] { install, work, Environment.ProcessId.ToString(), BuildInfo.Version, tag }) info.ArgumentList.Add(arg);
        using var launched = Process.Start(info) ?? throw new UpdateError("No se pudo iniciar el actualizador.");
    }
    public static string ReplaceInstall(string install, string stage, string oldVersion, string newVersion, Action<string>? start = null)
    {
        if (VersionKey(newVersion).CompareTo(VersionKey(oldVersion)) <= 0 || !ValidateInstall(install, oldVersion) || !ValidateInstall(stage, newVersion))
            throw new UpdateError("No se pudo validar la instalación y el paquete preparado.");
        var backup = install + "-respaldo-" + Guid.NewGuid().ToString("N")[..10];
        Directory.Move(install, backup);
        try { Directory.Move(stage, install); }
        catch { Directory.Move(backup, install); throw; }
        try
        {
            if (start != null) start(Path.Combine(install, App));
            else { using var process = Process.Start(new ProcessStartInfo(Path.Combine(install, App)) { WorkingDirectory = install, UseShellExecute = false }) ?? throw new IOException(); }
        }
        catch { Directory.Move(install, install + "-actualizacion-fallida-" + Guid.NewGuid().ToString("N")[..10]); Directory.Move(backup, install); throw; }
        return backup;
    }
}
