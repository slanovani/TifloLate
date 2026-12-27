using System.Globalization;
using System.Text.Json.Nodes;

namespace TifloLate.Core;

/// <summary>Texto de pantalla y nombre accesible independientes; la búsqueda usa el original.</summary>
public sealed record ChainListEntry(string SearchText, string VisibleText, string AccessibleText)
{
    // WinForms/MSAA/UIA reciben la cadena completa, incluida la posición global.
    public override string ToString() => AccessibleText;

    public static ChainListEntry Create(Page page, int index, Draft? draft = null)
    {
        var unit = page.Results[index];
        var source = Data.Source(unit);
        var search = source.FirstOrDefault()?.TrimStart() ?? "";
        var target = draft?.Values ?? Data.Targets(unit);
        string original = Data.Spoken(source, "cadena vacía");
        string translated = Data.Spoken(target, "sin traducción");
        // La primera forma se muestra sin un prefijo que interfiera con su inicial.
        string first = Data.Spoken(source.Take(1).ToArray(), "cadena vacía");
        string displayOriginal = first + (source.Length > 1
            ? "; " + string.Join("; ", source.Skip(1).Select((s, i) => $"Forma {i + 2}: {Data.Spoken([s], "vacía")}"))
            : "");
        string state = Data.StateName(unit);
        string pending = draft == null ? "" : "Borrador sin guardar. ";
        string visible = $"{displayOriginal} — Traducción: {translated} — {pending}{state}.";
        string accessible = $"{page.Position(index)}. {pending}{state}. Original: {original}. Traducción: {translated}.";
        return new(search, visible, accessible);
    }

    /// <summary>Busca la siguiente coincidencia circular en los elementos de la página.</summary>
    public static int FindNext(IReadOnlyList<ChainListEntry> entries, int selected, char initial)
    {
        if (entries.Count == 0 || !char.IsLetterOrDigit(initial)) return -1;
        var prefix = initial.ToString();
        var compare = CultureInfo.CurrentCulture.CompareInfo;
        int start = selected >= 0 && selected < entries.Count ? selected : -1;
        for (int step = 1; step <= entries.Count; step++)
        {
            int index = (start + step) % entries.Count;
            if (compare.IsPrefix(entries[index].SearchText, prefix, CompareOptions.IgnoreCase | CompareOptions.IgnoreNonSpace))
                return index;
        }
        return -1;
    }
}
