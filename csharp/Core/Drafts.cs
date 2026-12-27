using System.Text.Json.Nodes;
namespace TifloLate.Core;
public sealed record Draft(JsonObject Unit, string[] Values, bool Needs, int Number)
{
    public long Id => Unit.Id();
    public bool Erases => Values.All(string.IsNullOrEmpty) && Data.TargetForms(Unit, Number).Any(s => s.Length > 0);
}
public sealed class DraftQueue
{
    private readonly Dictionary<long, Draft> drafts = [];
    public int Count => drafts.Count;
    public Draft? Get(long id) => drafts.GetValueOrDefault(id);
    public void Discard(long id) => drafts.Remove(id);
    public void Clear() => drafts.Clear();
    public Draft[] Snapshot() => drafts.Values.ToArray();
    public void Stage(JsonObject u, string[] values, bool needs, int number)
    {
        var existing = Get(u.Id()); var original = existing?.Unit ?? u.Clone(); number = existing?.Number ?? number;
        if (values.SequenceEqual(Data.TargetForms(original, number)) && needs == (original.Int("state") == 10))
        { Discard(u.Id()); return; }
        drafts[u.Id()] = new(original, values.ToArray(), needs, number);
    }
    public string Label(Page page, int index)
    {
        var unit = page.Results[index]; var d = Get(unit.Id());
        if (d == null) return page.Label(index);
        var preview = unit.Clone(); preview["target"] = Data.Array(d.Values);
        return $"{page.Position(index)}. Borrador sin guardar. {Data.Label(preview)}";
    }
}
public sealed class BatchResult
{
    public Dictionary<long, JsonObject> Confirmed { get; } = [];
    public Dictionary<long, (Draft Draft, string Error)> Failed { get; } = [];
    public string Summary(bool demo)
    {
        var n = Confirmed.Count; var m = Failed.Count;
        return (n == 1 ? "1 traducción guardada" : $"{n} traducciones guardadas") +
            (demo ? " en la demostración (sin envío al servidor)." : " correctamente en el servidor.") +
            (m == 0 ? "" : m == 1 ? " 1 borrador pendiente sin guardar." : $" {m} borradores pendientes sin guardar.");
    }
    public string Report() => string.Join("\n\n", Failed.Select(x =>
    { var s = string.Join(" ", Data.Source(x.Value.Draft.Unit)); return $"Cadena {x.Key}: {s[..Math.Min(160, s.Length)]}\n{x.Value.Error}"; }));
    public static async Task<BatchResult> SaveAll(IWeblate client, IEnumerable<Draft> drafts)
    {
        var result = new BatchResult(); bool halted = false;
        foreach (var d in drafts)
        {
            if (halted) { result.Failed[d.Id] = (d, "No se intentó guardar: se detuvo el lote por un problema de conexión, autenticación o disponibilidad."); continue; }
            try { Data.ValidateSave(d.Unit, d.Values, d.Needs, d.Number); result.Confirmed[d.Id] = await client.Save(d.Unit, d.Values, d.Needs, d.Number).ConfigureAwait(false); }
            catch (BatchHaltError e) { result.Failed[d.Id] = (d, e.Message); halted = true; }
            catch (ApiError e) { result.Failed[d.Id] = (d, e.Message); }
            catch (Exception e) { result.Failed[d.Id] = (d, $"Error inesperado: {e.GetType().Name}. Comprueba la cadena antes de volver a guardar."); }
        }
        return result;
    }
}
