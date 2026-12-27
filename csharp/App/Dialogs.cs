using System.Text.Json.Nodes;
using TifloLate.Core;
namespace TifloLate;
internal static class Dialogs
{
    public static Form Window(string title, int width = 600, int height = 400) => new()
    {
        Text = title, StartPosition = FormStartPosition.CenterParent, Size = new(width, height),
        MinimizeBox = false, MaximizeBox = false, ShowInTaskbar = false, AutoScaleMode = AutoScaleMode.Font,
        MinimumSize = new(400, 240)
    };
    public static FlowLayoutPanel Buttons(params Button[] buttons)
    {
        var row = new FlowLayoutPanel { AutoSize = true, Dock = DockStyle.Fill, FlowDirection = FlowDirection.LeftToRight, WrapContents = true };
        row.Controls.AddRange(buttons); return row;
    }
    public static Button Button(string text, DialogResult result = DialogResult.None) => new()
        { Text = text, AutoSize = true, DialogResult = result, AccessibleName = text.Replace("&", "") };
    public static Label Label(string text) => new() { Text = text, AutoSize = true, Anchor = AnchorStyles.Left };
    public static TextBox Textbox(string name, bool readOnly = false, bool multi = false) => new()
    {
        AccessibleName = name, ReadOnly = readOnly, Multiline = multi, Dock = DockStyle.Fill,
        ScrollBars = multi ? ScrollBars.Vertical : ScrollBars.None, AcceptsReturn = multi, WordWrap = true
    };
    public static TableLayoutPanel Layout(int columns = 1) => new()
    {
        Dock = DockStyle.Fill, ColumnCount = columns, AutoSize = false, Padding = new(10), GrowStyle = TableLayoutPanelGrowStyle.AddRows
    };
    public static void AddRow(TableLayoutPanel panel, Control c, bool fill = false)
    {
        var i = panel.RowCount++; panel.RowStyles.Add(new RowStyle(fill ? SizeType.Percent : SizeType.AutoSize, fill ? 100 : 0));
        panel.Controls.Add(c, 0, i); panel.SetColumnSpan(c, panel.ColumnCount);
    }
    public static (string Server, string Token, bool Remember)? Connect(IWin32Window owner, string server, bool remember)
    {
        using var dlg = Window("Conectar a Weblate", 620, 330);
        var layout = Layout(); var address = Textbox("Dirección base del servidor"); address.Text = server;
        var token = Textbox("Clave API de Weblate"); token.UseSystemPasswordChar = true;
        var check = new CheckBox { Text = "&Recordar sesión", AutoSize = true, Checked = remember };
        var ok = Button("&Conectar", DialogResult.OK); var cancel = Button("Cancelar", DialogResult.Cancel);
        AddRow(layout, Label("&Servidor de Weblate (dirección base HTTPS):")); AddRow(layout, address);
        AddRow(layout, Label("&Clave API de Weblate:")); AddRow(layout, token); AddRow(layout, check);
        AddRow(layout, Label("Obtén la clave API en tu perfil de Weblate. No compartas la clave."));
        AddRow(layout, Buttons(ok, cancel)); dlg.Controls.Add(layout); dlg.AcceptButton = ok; dlg.CancelButton = cancel;
        dlg.Shown += (_, _) => address.Focus();
        if (dlg.ShowDialog(owner) != DialogResult.OK) return null;
        var result = (address.Text, token.Text, check.Checked); token.Clear(); return result;
    }
    public static JsonObject? Pick(IWin32Window owner, string title, List<JsonObject> data, Func<JsonObject, string> formatter)
    {
        if (data.Count == 0) { MessageBox.Show(owner, "No hay elementos disponibles.", title, MessageBoxButtons.OK, MessageBoxIcon.Information); return null; }
        using var dlg = Window(title);
        var layout = Layout(); var search = Textbox("Buscar en la lista"); var list = new ListBox { Dock = DockStyle.Fill, AccessibleName = title, HorizontalScrollbar = true, IntegralHeight = false };
        var ok = Button("&Aceptar", DialogResult.OK); var cancel = Button("Cancelar", DialogResult.Cancel);
        var visible = new List<JsonObject>();
        void Refresh()
        {
            visible = data.Where(r => formatter(r).Contains(search.Text, StringComparison.CurrentCultureIgnoreCase)).ToList();
            list.BeginUpdate(); list.Items.Clear(); list.Items.AddRange(visible.Select(formatter).Cast<object>().ToArray());
            if (list.Items.Count > 0) list.SelectedIndex = 0; list.EndUpdate(); ok.Enabled = list.SelectedIndex >= 0;
        }
        search.TextChanged += (_, _) => Refresh(); list.SelectedIndexChanged += (_, _) => ok.Enabled = list.SelectedIndex >= 0;
        list.DoubleClick += (_, _) => { if (list.SelectedIndex >= 0) dlg.DialogResult = DialogResult.OK; };
        AddRow(layout, Label("&Buscar:")); AddRow(layout, search); AddRow(layout, list, true); AddRow(layout, Buttons(ok, cancel));
        dlg.Controls.Add(layout); dlg.AcceptButton = ok; dlg.CancelButton = cancel; Refresh(); dlg.Shown += (_, _) => list.Focus();
        return dlg.ShowDialog(owner) == DialogResult.OK && list.SelectedIndex >= 0 ? visible[list.SelectedIndex] : null;
    }
    public static bool ReadText(IWin32Window owner, string title, string intro, string text, string action = "Cerrar", bool cancel = false)
    {
        using var dlg = Window(title, 690, 480);
        var layout = Layout(); var body = Textbox(title, true, true); body.Text = text;
        var ok = Button(action, DialogResult.OK); var no = Button("Más tarde", DialogResult.Cancel);
        AddRow(layout, Label(intro)); AddRow(layout, body, true); AddRow(layout, cancel ? Buttons(ok, no) : Buttons(ok));
        dlg.Controls.Add(layout); dlg.AcceptButton = ok; dlg.CancelButton = cancel ? no : ok;
        dlg.Shown += (_, _) => { body.Focus(); body.SelectionStart = 0; body.SelectionLength = 0; };
        return dlg.ShowDialog(owner) == DialogResult.OK;
    }
    public static UpdatePreferences? Preferences(IWin32Window owner, UpdatePreferences prefs)
    {
        using var dlg = Window("Preferencias de actualización", 540, 260);
        var layout = Layout();
        var automatic = new CheckBox { Text = "&Buscar actualizaciones al iniciar", Checked = prefs.Automatic, AutoSize = true };
        var betas = new CheckBox { Text = "&Incluir versiones preliminares (beta)", Checked = prefs.Betas, AutoSize = true };
        var ok = Button("Guardar", DialogResult.OK); var cancel = Button("Cancelar", DialogResult.Cancel);
        AddRow(layout, automatic); AddRow(layout, betas); AddRow(layout, Buttons(ok, cancel));
        dlg.Controls.Add(layout); dlg.AcceptButton = ok; dlg.CancelButton = cancel;
        return dlg.ShowDialog(owner) == DialogResult.OK ? new(automatic.Checked, betas.Checked) : null;
    }
}
