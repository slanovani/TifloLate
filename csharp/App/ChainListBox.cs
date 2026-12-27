using TifloLate.Core;

namespace TifloLate;

/// <summary>
/// Lista nativa: solo personalizamos el dibujo y la búsqueda con iniciales.
/// El nombre accesible de cada elemento sigue siendo el texto nativo completo.
/// </summary>
internal sealed class ChainListBox : ListBox
{
    public ChainListBox()
    {
        DrawMode = DrawMode.OwnerDrawFixed;
        IntegralHeight = false;
        HorizontalScrollbar = true;
        ItemHeight = Math.Clamp(Font.Height + 2, 16, 255);
        AccessibleName = "Cadenas de traducción";
        AccessibleDescription = "Pulsa una letra o número para saltar a la siguiente cadena que empiece por ese carácter.";
    }

    protected override void OnFontChanged(EventArgs e)
    {
        base.OnFontChanged(e);
        ItemHeight = Math.Clamp(Font.Height + 2, 16, 255);
        if (IsHandleCreated) UpdateHorizontalExtent();
    }

    protected override void OnDrawItem(DrawItemEventArgs e)
    {
        e.DrawBackground();
        if (e.Index >= 0 && e.Index < Items.Count && Items[e.Index] is ChainListEntry item)
        {
            // No dibujar el nombre accesible: contiene la posición global.
            TextRenderer.DrawText(e.Graphics, item.VisibleText, e.Font ?? Font, e.Bounds, e.ForeColor,
                TextFormatFlags.Left | TextFormatFlags.VerticalCenter | TextFormatFlags.SingleLine | TextFormatFlags.NoPrefix);
        }
        e.DrawFocusRectangle();
        base.OnDrawItem(e);
    }

    internal void UpdateHorizontalExtent()
    {
        int width = 0;
        foreach (var entry in Items.OfType<ChainListEntry>())
            width = Math.Max(width, TextRenderer.MeasureText(entry.VisibleText, Font,
                new Size(int.MaxValue, int.MaxValue), TextFormatFlags.SingleLine | TextFormatFlags.NoPrefix).Width);
        HorizontalExtent = width;
    }

    protected override void OnKeyPress(KeyPressEventArgs e)
    {
        // Shift es válido; Ctrl/Alt conservan los atajos de la aplicación.
        if (char.IsLetterOrDigit(e.KeyChar) && (ModifierKeys & (Keys.Control | Keys.Alt)) == Keys.None)
        {
            JumpToInitial(e.KeyChar);
            e.Handled = true; // impedir una segunda búsqueda nativa por el prefijo del nombre accesible
            return;
        }
        base.OnKeyPress(e);
    }

    internal bool JumpToInitial(char initial)
    {
        if (!Enabled) return false;
        int next = ChainListEntry.FindNext(Items.Cast<ChainListEntry>().ToArray(), SelectedIndex, initial);
        if (next < 0) return false;
        if (SelectedIndex != next) SelectedIndex = next;
        // SelectedIndexChanged conserva el flujo habitual y el anuncio nativo.
        return true;
    }
}
