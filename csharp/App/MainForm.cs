using System.Diagnostics;
using System.Text.Json.Nodes;
using TifloLate.Core;
namespace TifloLate;
internal sealed class MainForm : Form
{
    private IWeblate? client;
    private JsonObject? translation;
    private Page? page;
    private readonly SessionStore sessions = new();
    private readonly DraftQueue pending = new();
    private UpdatePreferences preferences = UpdatePreferences.Load();
    private bool remembered, busy, loading, closing, updateChecking;
    private int index = -1, formIndex, pluralNumber, lastFilter;
    private string[] draft = [];
    private string server = "https://hosted.weblate.org", lastSearch = "", lastStatus = "";
    private readonly TableLayoutPanel body = Dialogs.Layout();
    private readonly Label where = Dialogs.Label("Ninguna traducción abierta"), range = Dialogs.Label("Sin cadenas"),
        detail = Dialogs.Label("Selecciona una cadena."), pendingText = Dialogs.Label("Borradores pendientes: 0");
    private readonly Button connect = Dialogs.Button("&Conectar"), open = Dialogs.Button("&Abrir traducción"),
        filterButton = Dialogs.Button("&Buscar / recargar"), prevPage = Dialogs.Button("Página anterior"), nextPage = Dialogs.Button("Página siguiente"),
        prevUnit = Dialogs.Button("Anterior"), nextUnit = Dialogs.Button("Siguiente"), save = Dialogs.Button("&Guardar todo");
    private readonly ComboBox filter = new() { DropDownStyle = ComboBoxStyle.DropDownList, AccessibleName = "Filtro de cadenas", Width = 175 };
    private readonly TextBox search = Dialogs.Textbox("Buscar cadenas"),
        source = Dialogs.Textbox("Texto original, solo lectura", true, true), context = Dialogs.Textbox("Contexto y notas, solo lectura", true, true),
        target = Dialogs.Textbox("Traducción editable", false, true);
    private readonly ChainListBox list = new() { Dock = DockStyle.Fill };
    private readonly ComboBox forms = new() { DropDownStyle = ComboBoxStyle.DropDownList, AccessibleName = "Forma de traducción", Dock = DockStyle.Fill };
    private readonly CheckBox needs = new() { Text = "&Necesita edición", AutoSize = true };
    private readonly ToolStripStatusLabel status = new() { Spring = true, TextAlign = ContentAlignment.MiddleLeft };
    private ToolStripMenuItem? connectionMenu;
    private bool HasUnit => page != null && index >= 0 && index < page.Results.Count;
    private JsonObject Unit => page!.Results[index];
    private bool Dirty => HasUnit && pending.Get(Unit.Id()) != null;

    public MainForm()
    {
        Text = $"TifloLate {BuildInfo.Version}"; Size = new(1100, 780); MinimumSize = new(760, 540);
        StartPosition = FormStartPosition.CenterScreen; AutoScaleMode = AutoScaleMode.Font; KeyPreview = true;
        var menu = CreateMenu(); var bar = new StatusStrip(); bar.Items.Add(status);
        BuildInterface(); Controls.Add(body); Controls.Add(bar); Controls.Add(menu); MainMenuStrip = menu;
        filter.Items.AddRange(Data.Filters.Select(f => (object)f.Caption).ToArray()); filter.SelectedIndex = 0;
        connect.Click += async (_, _) => await ToggleConnection(); open.Click += async (_, _) => await OpenTranslation();
        filterButton.Click += async (_, _) => await ApplyFilter(); search.KeyDown += async (_, e) => { if (e.KeyCode == Keys.Enter) { e.SuppressKeyPress = true; await ApplyFilter(); } };
        prevPage.Click += async (_, _) => await TurnPage(-1); nextPage.Click += async (_, _) => await TurnPage(1);
        prevUnit.Click += async (_, _) => await MoveUnit(-1); nextUnit.Click += async (_, _) => await MoveUnit(1);
        save.Click += async (_, _) => await Save();
        list.SelectedIndexChanged += (_, _) => OnSelection();
        target.TextChanged += (_, _) => { if (!loading && !busy && HasUnit && Data.Editable(Unit)) { draft[formIndex] = target.Text.Replace("\r\n", "\n"); Stage(); RefreshDetail(); } };
        needs.CheckedChanged += (_, _) => { if (!loading && !busy && HasUnit) { Stage(); RefreshDetail(); } };
        forms.SelectedIndexChanged += (_, _) => ChangeForm();
        target.Leave += (_, _) => { if (!loading && !busy) RefreshRow(index); };
        needs.Leave += (_, _) => { if (!loading && !busy) RefreshRow(index); };
        FormClosing += OnClosing; FormClosed += (_, _) => client?.Dispose();
        Shown += async (_, _) => { FocusControl(connect); await RestoreSession(); if (preferences.Automatic && !closing) await SearchUpdates(false); };
        SetStatus("Sin conexión. Conecta a Weblate o inicia la demostración."); RefreshControls();
    }

    private MenuStrip CreateMenu()
    {
        var menu = new MenuStrip();
        ToolStripMenuItem Add(ToolStripMenuItem parent, string caption, Func<Task> action, Keys shortcut = Keys.None)
        {
            var item = new ToolStripMenuItem(caption);
            // ProcessCmdKey maneja incluso los atajos absorbidos por campos multilínea.
            if (shortcut != Keys.None) item.ShortcutKeyDisplayString = ShortcutText(shortcut);
            item.Click += async (_, _) => await action(); parent.DropDownItems.Add(item); return item;
        }
        static Func<Task> Sync(Action a) => () => { a(); return Task.CompletedTask; };
        var archivo = new ToolStripMenuItem("&Archivo");
        connectionMenu = Add(archivo, "&Conectar a Weblate", ToggleConnection, Keys.Control | Keys.L);
        Add(archivo, "&Abrir traducción", OpenTranslation, Keys.Control | Keys.O);
        Add(archivo, "Modo de &demostración", Demo, Keys.Control | Keys.D);
        Add(archivo, "&Olvidar sesión guardada", Sync(Forget)); archivo.DropDownItems.Add(new ToolStripSeparator()); Add(archivo, "&Salir", Sync(Close), Keys.Alt | Keys.F4);
        var traduc = new ToolStripMenuItem("&Traducción");
        Add(traduc, "&Guardar todos los cambios", () => Save(), Keys.Control | Keys.S);
        Add(traduc, "Guardar todos y avanzar", () => Save(true), Keys.Control | Keys.Enter);
        Add(traduc, "Descartar borrador de esta cadena", Sync(DiscardCurrent)); Add(traduc, "Descartar todos los borradores", Sync(DiscardAll));
        Add(traduc, "Cadena &anterior", () => MoveUnit(-1), Keys.Control | Keys.PageUp); Add(traduc, "Cadena &siguiente", () => MoveUnit(1), Keys.Control | Keys.PageDown);
        Add(traduc, "Página anterior", () => TurnPage(-1), Keys.Control | Keys.Shift | Keys.PageUp);
        Add(traduc, "Página siguiente", () => TurnPage(1), Keys.Control | Keys.Shift | Keys.PageDown);
        Add(traduc, "&Recargar búsqueda", ApplyFilter, Keys.F5);
        var nav = new ToolStripMenuItem("&Navegación");
        Add(nav, "Lista de cadenas", Sync(() => FocusControl(list)), Keys.F6);
        Add(nav, "Lista de cadenas (alternativo)", Sync(() => FocusControl(list)), Keys.Alt | Keys.D1);
        Add(nav, "Texto original", Sync(() => FocusControl(source)), Keys.F7);
        Add(nav, "Leer estado", Sync(ReadStatus), Keys.F8);
        Add(nav, "Campo de traducción", Sync(() => FocusControl(target)), Keys.F9);
        Add(nav, "Campo de traducción (alternativo)", Sync(() => FocusControl(target)), Keys.Alt | Keys.D2);
        Add(nav, "Forma de traducción anterior", Sync(() => MoveForm(-1)), Keys.Control | Keys.Alt | Keys.PageUp);
        Add(nav, "Forma de traducción siguiente", Sync(() => MoveForm(1)), Keys.Control | Keys.Alt | Keys.PageDown);
        var help = new ToolStripMenuItem("A&yuda");
        Add(help, "&Ayuda de TifloLate", Sync(Help), Keys.F1);
        Add(help, "&Buscar actualizaciones", () => SearchUpdates(true));
        Add(help, "&Preferencias de actualización", Sync(ConfigureUpdates));
        Add(help, "&Acerca de", Sync(() => Info($"TifloLate {BuildInfo.Version}\nCliente no oficial de Weblate.\nVersión estable. C# / Windows Forms.", "Acerca de TifloLate")));
        menu.Items.AddRange([archivo, traduc, nav, help]); return menu;
    }
    private static string ShortcutText(Keys keys) => new KeysConverter().ConvertToString(keys) ?? "";
    protected override bool ProcessCmdKey(ref Message msg, Keys keyData)
    {
        Func<Task>? action = keyData switch
        {
            Keys.Control | Keys.L => ToggleConnection, Keys.Control | Keys.O => OpenTranslation, Keys.Control | Keys.D => Demo,
            Keys.Control | Keys.S => () => Save(), Keys.Control | Keys.Enter => () => Save(true),
            Keys.Control | Keys.PageDown => () => MoveUnit(1), Keys.Control | Keys.PageUp => () => MoveUnit(-1),
            Keys.Control | Keys.Shift | Keys.PageDown => () => TurnPage(1), Keys.Control | Keys.Shift | Keys.PageUp => () => TurnPage(-1),
            Keys.F5 => ApplyFilter, _ => null
        };
        if (action != null) { if (!busy) _ = action(); return true; }
        switch (keyData)
        {
            case Keys.F6: case Keys.Alt | Keys.D1: FocusControl(list); return true;
            case Keys.F7: FocusControl(source); return true;
            case Keys.F8: if (!busy) ReadStatus(); return true;
            case Keys.F9: case Keys.Alt | Keys.D2: FocusControl(target); return true;
            case Keys.Control | Keys.Alt | Keys.PageUp: MoveForm(-1); return true;
            case Keys.Control | Keys.Alt | Keys.PageDown: MoveForm(1); return true;
            case Keys.F1: if (!busy) Help(); return true;
        }
        return base.ProcessCmdKey(ref msg, keyData);
    }
    private void BuildInterface()
    {
        Dialogs.AddRow(body, Dialogs.Buttons(connect, open)); Dialogs.AddRow(body, where);
        var filters = new TableLayoutPanel { Dock = DockStyle.Fill, AutoSize = true, ColumnCount = 5, RowCount = 1 };
        filters.ColumnStyles.Add(new(SizeType.AutoSize)); filters.ColumnStyles.Add(new(SizeType.AutoSize)); filters.ColumnStyles.Add(new(SizeType.AutoSize));
        filters.ColumnStyles.Add(new(SizeType.Percent, 100)); filters.ColumnStyles.Add(new(SizeType.AutoSize));
        filters.Controls.Add(Dialogs.Label("&Filtro:"), 0, 0); filters.Controls.Add(filter, 1, 0);
        filters.Controls.Add(Dialogs.Label("&Buscar:"), 2, 0); filters.Controls.Add(search, 3, 0); filters.Controls.Add(filterButton, 4, 0);
        Dialogs.AddRow(body, filters); Dialogs.AddRow(body, pendingText);
        var panes = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 2, RowCount = 1 };
        panes.ColumnStyles.Add(new(SizeType.Percent, 44)); panes.ColumnStyles.Add(new(SizeType.Percent, 56)); panes.RowStyles.Add(new(SizeType.Percent, 100));
        var left = Dialogs.Layout(); left.Padding = new(0, 0, 8, 0);
        Dialogs.AddRow(left, Dialogs.Label("Cadenas de traducción (F6 / Alt+1):")); Dialogs.AddRow(left, range);
        Dialogs.AddRow(left, list, true); Dialogs.AddRow(left, Dialogs.Buttons(prevPage, nextPage));
        var right = Dialogs.Layout(); right.Padding = new(6, 0, 0, 0);
        void Row(Control c, float pct = 0)
        {
            int r = right.RowCount++; right.RowStyles.Add(new(pct == 0 ? SizeType.AutoSize : SizeType.Percent, pct)); right.Controls.Add(c, 0, r);
        }
        Row(detail); Row(Dialogs.Label("&Texto original (F7):")); Row(source, 32);
        Row(Dialogs.Label("Contexto y notas:")); Row(context, 23);
        Row(Dialogs.Label("Forma de traducción:")); Row(forms); Row(Dialogs.Label("Traducción (F9 / Alt+2):")); Row(target, 45);
        Row(needs); Row(Dialogs.Buttons(prevUnit, save, nextUnit)); panes.Controls.Add(left, 0, 0); panes.Controls.Add(right, 1, 0);
        Dialogs.AddRow(body, panes, true);
    }

    private void SetStatus(string message) { if (lastStatus != message) { lastStatus = message; status.Text = message; } }
    private void Info(string message, string title = "TifloLate") => MessageBox.Show(this, message, title, MessageBoxButtons.OK, MessageBoxIcon.Information);
    private void Error(string message) { SetStatus("Error. " + message); MessageBox.Show(this, message, "TifloLate: error", MessageBoxButtons.OK, MessageBoxIcon.Error); }
    private bool Confirm(string message, string title) => MessageBox.Show(this, message, title, MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) == DialogResult.Yes;
    private void ReadStatus() => Info($"{lastStatus}\n{(HasUnit ? $"Cadena {page!.Position(index)}. {detail.Text}\n" : "")}{(page != null ? page.Range + "\n" : "")}Borradores pendientes: {pending.Count}.", "Estado");
    private void FocusControl(Control c) { if (!busy && c.Enabled && !c.Focused) c.Focus(); }
    private Control? CurrentFocus()
    {
        Control? current = ActiveControl; while (current is ContainerControl container && container.ActiveControl != null) current = container.ActiveControl;
        return current;
    }
    private async Task<bool> Run<T>(string message, Func<Task<T>> work, Action<T> completed, bool restore = true)
    {
        if (busy || closing) return false;
        var old = CurrentFocus();
        busy = true; SetStatus(message); body.Enabled = false;
        bool success = false;
        try
        {
            T result = await Task.Run(work);
            // No restaurar el foco anterior cuando la operación tiene un destino nuevo.
            busy = false;
            body.Enabled = true;
            if (restore && old != null) FocusControl(old);
            completed(result); success = true;
        }
        catch (Exception ex)
        {
            busy = false; body.Enabled = true; RefreshControls(); if (old != null) FocusControl(old);
            Error(ex is ApiError or UpdateError or SessionStoreError ? ex.Message : $"Error inesperado: {ex.GetType().Name}.");
        }
        finally { busy = false; if (!closing) { body.Enabled = true; RefreshControls(); } }
        return success;
    }
    private void RefreshControls()
    {
        if (busy || closing) return;
        void Enable(Control c, bool b) { if (c.Enabled != b) c.Enabled = b; }
        Enable(open, client != null); Enable(filter, translation != null); Enable(search, translation != null); Enable(filterButton, translation != null);
        Enable(list, page?.Results.Count > 0); Enable(source, HasUnit); Enable(context, HasUnit); Enable(target, HasUnit);
        Enable(forms, HasUnit && draft.Length > 1); Enable(needs, HasUnit && Data.Editable(Unit));
        if (target.ReadOnly != (!HasUnit || !Data.Editable(Unit))) target.ReadOnly = !HasUnit || !Data.Editable(Unit);
        Enable(prevPage, page?.Previous != null); Enable(nextPage, page?.Next != null);
        Enable(prevUnit, HasUnit && (index > 0 || page!.Previous != null));
        Enable(nextUnit, HasUnit && (index < page!.Results.Count - 1 || page.Next != null)); Enable(save, pending.Count > 0);
        string label = client == null ? "&Conectar" : "&Desconectar";
        if (connect.Text != label) { connect.Text = label; connect.AccessibleName = label.Replace("&", ""); }
        if (connectionMenu != null) connectionMenu.Text = client == null ? "&Conectar a Weblate" : "&Desconectar";
        string count = $"Borradores pendientes: {pending.Count}"; if (pendingText.Text != count) pendingText.Text = count;
    }
    private bool DiscardOk() => pending.Count == 0 || Confirm($"Hay {pending.Count} borradores sin guardar. ¿Descartarlos? Pulsa No y Ctrl+S para guardarlos primero.", "Borradores pendientes");
    private void Stage()
    {
        if (loading || !HasUnit || !Data.Editable(Unit)) return;
        pending.Stage(Unit, draft, needs.Checked, pluralNumber); RefreshControls();
    }
    private void RefreshRow(int i)
    {
        if (page == null || i < 0 || i >= page.Results.Count || i >= list.Items.Count) return;
        var label = pending.Entry(page, i); if (Equals(list.Items[i], label)) return;
        bool previous = loading; loading = true;
        try { int selected = list.SelectedIndex; list.Items[i] = label; if (list.SelectedIndex != selected) list.SelectedIndex = selected; list.UpdateHorizontalExtent(); }
        finally { loading = previous; }
    }
    private void Reset(IWeblate? next)
    {
        client?.Dispose(); client = next; pending.Clear(); translation = null; page = null; index = -1; pluralNumber = 0;
        loading = true; filter.SelectedIndex = 0; search.Clear(); list.Items.Clear(); loading = false;
        where.Text = client?.Server ?? "Ninguna traducción abierta"; range.Text = "Sin cadenas"; ShowUnit(-1); RefreshControls();
    }
    private async Task ToggleConnection()
    {
        if (busy || !DiscardOk()) return;
        if (client != null)
        {
            bool real = client is WeblateClient; Reset(null); SetStatus("Desconectado.");
            if (real) try { sessions.Forget(); remembered = false; SetStatus("Desconectado. No se recordará la sesión en el próximo inicio."); } catch (SessionStoreError e) { Error(e.Message); }
            FocusControl(connect); return;
        }
        var input = Dialogs.Connect(this, server, remembered);
        if (input is { } session) await StartConnection(session.Server, session.Token, session.Remember, false);
    }
    private async Task RestoreSession()
    {
        try { var s = sessions.Load(); if (s != null) { remembered = true; server = s.Server; await StartConnection(s.Server, s.Token, true, true); } }
        catch (SessionStoreError e) { SetStatus(e.Message); }
    }
    private async Task StartConnection(string address, string token, bool remember, bool restoring)
    {
        WeblateClient candidate;
        try { candidate = new(address, token); } catch (ApiError e) { Error(e.Message); return; }
        List<JsonObject>? projects = null;
        if (!await Run(restoring ? "Restaurando sesión de Weblate…" : "Conectando a Weblate…", candidate.Projects, p => projects = p))
        { candidate.Dispose(); return; }
        Reset(candidate); server = candidate.Server; SetStatus($"Conectado. {projects!.Count} proyectos disponibles.");
        if (!restoring)
        {
            try { if (remember) sessions.Save(new(server, token.Trim())); else sessions.Forget(); remembered = remember; if (remember) SetStatus("Conectado. Sesión recordada."); }
            catch (SessionStoreError e) { Error(e.Message); }
        }
        await ChooseProject(projects!);
    }
    private void Forget()
    {
        if (busy) return;
        try { sessions.Forget(); remembered = false; SetStatus("Sesión recordada eliminada. La conexión actual no cambia."); } catch (SessionStoreError e) { Error(e.Message); }
    }
    private async Task Demo()
    {
        if (busy || !DiscardOk()) return;
        var demo = new DemoClient(); Reset(demo); SetStatus("Demostración: ningún cambio se envía a Internet.");
        await ChooseProject(await demo.Projects());
    }
    private async Task OpenTranslation()
    {
        if (busy || client == null || !DiscardOk()) return;
        List<JsonObject>? projects = null;
        if (await Run("Cargando proyectos…", client.Projects, r => projects = r)) await ChooseProject(projects!);
    }
    private static string ProjectLabel(JsonObject n) => $"{n.Text("name")} ({n.Text("slug")})";
    private async Task ChooseProject(List<JsonObject> projects)
    {
        if (client == null || closing) return;
        var p = Dialogs.Pick(this, "Seleccionar proyecto", projects, ProjectLabel);
        if (p == null) { SetStatus("Selección cancelada."); return; }
        List<JsonObject>? components = null; if (!await Run("Cargando componentes…", () => client.Components(p), r => components = r)) return;
        var c = Dialogs.Pick(this, "Seleccionar componente", components!, ProjectLabel); if (c == null) return;
        List<JsonObject>? translations = null; if (!await Run("Cargando idiomas…", () => client.Translations(c), r => translations = r)) return;
        var t = Dialogs.Pick(this, "Seleccionar idioma", translations!, Data.Language); if (t == null) return;
        await Run("Cargando cadenas…", () => client.Units(t, 0, ""), result =>
        {
            pending.Clear(); translation = t; pluralNumber = (t["language"]?["plural"]).Int("number", 0);
            // Evitar cantidades anómalas de formas enviadas por el servidor.
            if (pluralNumber < 0 || pluralNumber > 100) pluralNumber = 0;
            where.Text = $"{client.Server} — {p.Text("name")} / {c.Text("name")} / {Data.Language(t)}";
            loading = true; filter.SelectedIndex = 0; search.Clear(); loading = false; lastFilter = 0; lastSearch = ""; ShowPage(result, 0); FocusControl(list);
        }, false);
    }
    private async Task ApplyFilter()
    {
        if (busy || translation == null || client == null) return; Stage();
        int f = Math.Max(0, filter.SelectedIndex); string q = search.Text;
        await Run("Buscando cadenas…", () => client.Units(translation, f, q), result =>
        { lastFilter = f; lastSearch = q; ShowPage(result, 0); FocusControl(list.Enabled ? list : search); }, false);
    }
    private void ShowPage(Page p, int position)
    {
        loading = true; page = p; list.BeginUpdate();
        try
        {
            list.Items.Clear(); list.Items.AddRange(p.Results.Select((_, i) => (object)pending.Entry(p, i)).ToArray());
            list.UpdateHorizontalExtent();
            index = p.Results.Count == 0 ? -1 : Math.Clamp(position, 0, p.Results.Count - 1);
            if (list.SelectedIndex != index) list.SelectedIndex = index;
            range.Text = p.Results.Count == 0 ? "Sin cadenas en esta página" : "Página de resultados";
        }
        finally { list.EndUpdate(); loading = false; }
        ShowUnit(index); SetStatus(p.Results.Count == 0 ? "Sin cadenas en esta página." : "Página cargada.");
    }
    private void ShowUnit(int i)
    {
        loading = true; index = i; formIndex = 0;
        try
        {
            if (list.SelectedIndex != i) list.SelectedIndex = i;
            if (!HasUnit)
            { source.Clear(); context.Clear(); target.Clear(); forms.Items.Clear(); needs.Checked = false; draft = []; detail.Text = "No hay cadena seleccionada."; }
            else
            {
                var u = Unit; var originals = Data.Source(u);
                source.Text = originals.Length == 1 ? originals[0] : string.Join("\r\n\r\n", originals.Select((s, n) => $"Forma original {n + 1}:\r\n{s}"));
                var notes = new List<string>();
                foreach (var (key, caption) in new[] { ("context", "Contexto"), ("note", "Nota"), ("explanation", "Explicación"), ("location", "Ubicación"), ("flags", "Indicadores") })
                    if (u[key] is { } value && value.ToString().Length > 0) notes.Add($"{caption}: {value}");
                foreach (var (key, caption) in new[] { ("has_suggestion", "Tiene sugerencias"), ("has_comment", "Tiene comentarios"), ("has_failing_check", "Tiene comprobaciones fallidas") })
                    if (u.Bool(key)) notes.Add(caption);
                context.Text = notes.Count == 0 ? "Sin contexto ni notas." : string.Join("\r\n", notes);
                var d = pending.Get(u.Id()); draft = d?.Values.ToArray() ?? Data.TargetForms(u, pluralNumber);
                needs.Checked = d?.Needs ?? u.Int("state") == 10;
                forms.Items.Clear(); forms.Items.AddRange(draft.Select((_, n) => (object)$"Forma {n + 1} de {draft.Length}").ToArray()); forms.SelectedIndex = 0;
                target.Text = draft[0]; target.SelectionStart = 0; RefreshDetail();
            }
        }
        finally { loading = false; RefreshControls(); }
    }
    private void RefreshDetail() { if (HasUnit) detail.Text = $"{Data.StateName(Unit)}." + (!Data.Editable(Unit) ? " No editable." : "") + (Dirty ? " Cambios sin guardar." : ""); }
    private void OnSelection()
    {
        if (loading || busy || list.SelectedIndex < 0 || list.SelectedIndex == index) return;
        int selected = list.SelectedIndex; Stage(); RefreshRow(index); ShowUnit(selected);
    }
    private void ChangeForm()
    {
        if (loading || busy || !HasUnit || forms.SelectedIndex < 0 || forms.SelectedIndex >= draft.Length) return;
        formIndex = forms.SelectedIndex; loading = true;
        try { target.Text = draft[formIndex]; target.SelectionStart = 0; } finally { loading = false; }
    }
    private void MoveForm(int delta)
    {
        int next = formIndex + delta;
        if (!busy && HasUnit && next >= 0 && next < draft.Length) { forms.SelectedIndex = next; FocusControl(forms); }
    }
    private async Task<bool> TurnPage(int direction, bool selectLast = false, bool editFocus = false)
    {
        if (busy || page == null || client == null) return false; Stage();
        var current = page; string? url = direction > 0 ? current.Next : current.Previous; if (url == null) return false;
        return await Run("Cargando página…", () => client.GetPage(url), result =>
        {
            var positioned = current.Adjacent(result, direction); ShowPage(positioned, selectLast ? positioned.Results.Count - 1 : 0);
            Control control = HasUnit ? (editFocus ? target : list) : nextPage.Enabled ? nextPage : prevPage.Enabled ? prevPage : filter;
            bool sameFocus = control.Focused; FocusControl(control);
            var selectedPage = page; int selected = index;
            var message = HasUnit ? $"{(editFocus ? "Campo de traducción" : "Lista de cadenas")}. Cadena {(sameFocus ? pending.Label(page!, index) : page!.Position(index) + ".")}" : positioned.Range;
            _ = AnnouncePage(control, selectedPage, selected, message);
        }, false);
    }
    private async Task AnnouncePage(Control control, Page? selectedPage, int selected, string message)
    {
        await Task.Delay(150);
        if (!closing && !busy && ReferenceEquals(page, selectedPage) && selected == index && control.Focused) ReaderFeedback.Speak(control, message);
    }
    private async Task MoveUnit(int delta, bool? edit = null)
    {
        if (busy || !HasUnit) return; Stage();
        bool editFocus = edit ?? target.Focused; int pos = index + delta;
        if (pos >= 0 && pos < page!.Results.Count) { RefreshRow(index); ShowUnit(pos); FocusControl(editFocus ? target : list); }
        else await TurnPage(delta, delta < 0, editFocus);
    }
    private void DiscardCurrent()
    {
        if (busy || !Dirty || !Confirm("¿Descartar el borrador de esta cadena?", "Descartar borrador")) return;
        pending.Discard(Unit.Id()); RefreshRow(index); ShowUnit(index); SetStatus("Borrador descartado.");
    }
    private void DiscardAll()
    {
        if (busy || pending.Count == 0 || !DiscardOk()) return;
        pending.Clear(); if (page != null) ShowPage(page, index); RefreshControls(); SetStatus("Se descartaron todos los borradores.");
    }
    private async Task Save(bool advance = false)
    {
        if (busy || client == null) return; Stage(); var drafts = pending.Snapshot();
        if (drafts.Length == 0) { SetStatus("No hay borradores que guardar."); if (advance) await MoveUnit(1, true); return; }
        int erasures = drafts.Count(d => d.Erases);
        if (erasures > 0 && !Confirm($"{erasures} borradores borrarán traducciones existentes. ¿Guardar todos los cambios?", "Confirmar borrado")) return;
        BatchResult? result = null;
        var activeClient = client;
        if (!await Run($"Guardando {drafts.Length} borradores…", () => BatchResult.SaveAll(activeClient, drafts), r =>
        {
            result = r;
            foreach (var id in r.Confirmed.Keys) pending.Discard(id);
            if (page != null)
            {
                for (int i = 0; i < page.Results.Count; i++)
                {
                    var id = page.Results[i].Id();
                    if (r.Confirmed.TryGetValue(id, out var u)) page.Results[i] = u;
                    if (r.Confirmed.ContainsKey(id) || r.Failed.ContainsKey(id)) RefreshRow(i);
                }
                if (HasUnit) ShowUnit(index);
            }
        })) return;
        var summary = result!.Summary(activeClient is DemoClient);
        if (result.Failed.Count > 0)
        {
            SetStatus(summary);
            Dialogs.ReadText(this, "Resultado del guardado", summary, summary + "\r\n\r\n" + result.Report() +
                "\r\n\r\nLos borradores pendientes siguen en memoria. Usa el filtro Todas y busca id: seguido del número. Si hubo un conflicto, copia el borrador, descártalo, recarga con F5 y vuelve a editar.");
            return;
        }
        if (advance) await MoveUnit(1, true);
        SetStatus(summary + (lastFilter != 0 || lastSearch.Length > 0 ? " Pulsa F5 para actualizar los resultados del filtro." : ""));
        await Task.Delay(150);
        if (!closing && !ReaderFeedback.Speak(CurrentFocus() ?? this, summary)) Info(summary, "Confirmación de guardado");
    }
    private void ConfigureUpdates()
    {
        if (busy || updateChecking) return;
        var prefs = Dialogs.Preferences(this, preferences); if (prefs == null) return;
        try { prefs.Save(); preferences = prefs; SetStatus("Preferencias de actualización guardadas."); }
        catch { Error("No se pudieron guardar las preferencias de actualización."); }
    }
    private async Task SearchUpdates(bool manual)
    {
        if (busy || closing) return;
        if (updateChecking) { if (manual) Info("Ya se están buscando actualizaciones.", "Actualizaciones"); return; }
        updateChecking = true; if (manual) SetStatus("Buscando actualizaciones…");
        Release? release = null; string? error = null;
        try { release = await Task.Run(() => Updates.Check(preferences.Betas)); }
        catch (Exception e) { error = e is UpdateError ? e.Message : "No se pudo consultar GitHub."; }
        // No interrumpir diálogos de proyecto ni una operación de guardado.
        while (!closing && (busy || Application.OpenForms.Cast<Form>().Any(f => f != this && f.Modal))) await Task.Delay(500);
        updateChecking = false; if (closing) return;
        if (error != null) { if (manual) Error(error); return; }
        if (release == null) { if (manual) { SetStatus("No hay una actualización compatible disponible."); Info(lastStatus, "Actualizaciones"); } return; }
        await ShowUpdate(release);
    }
    private async Task ShowUpdate(Release release)
    {
        var install = Path.GetFullPath(AppContext.BaseDirectory).TrimEnd(Path.DirectorySeparatorChar);
        bool compatible = Updates.ValidateInstall(install, BuildInfo.Version);
        if (!Dialogs.ReadText(this, "Actualización disponible", $"Nueva versión: {release.Tag.TrimStart('v')}. Instalada: {BuildInfo.Version}. Descarga: {release.Size / 1048576.0:F1} MB.",
            release.Notes.Length == 0 ? "No se publicaron notas." : release.Notes, compatible ? "&Descargar e instalar" : "&Abrir página de descarga", true)) return;
        if (!compatible) { try { Process.Start(new ProcessStartInfo(release.Page) { UseShellExecute = true }); } catch { Error("No se pudo abrir la página de descarga."); } return; }
        Stage();
        if (pending.Count > 0) { Info("Hay traducciones pendientes. Guarda con Ctrl+S antes de actualizar. No se descartó ningún cambio.", "Borradores pendientes"); return; }
        if (!Confirm("TifloLate se cerrará y volverá a abrir. Cierra antes otras instancias. Se conservará una copia de la versión anterior y tu sesión. ¿Continuar?", "Confirmar actualización")) return;
        await Run("Descargando y verificando la actualización…", () => Updates.Prepare(release, install), work =>
        {
            Stage(); if (pending.Count > 0) { Error("Guarda los borradores antes de instalar."); return; }
            Updates.Launch(work, install, release.Tag); closing = true; Close();
        });
    }
    private void OnClosing(object? sender, FormClosingEventArgs e)
    {
        if (closing) return;
        if (busy) { e.Cancel = true; SetStatus("Espera a que termine la operación antes de cerrar."); return; }
        Stage(); if (!DiscardOk()) { e.Cancel = true; return; } closing = true;
    }
    [System.Runtime.InteropServices.DllImport("user32.dll", EntryPoint = "SendMessageW")]
    private static extern IntPtr SendMessage(IntPtr window, uint message, IntPtr wParam, IntPtr lParam);
    private void TestKey(char initial) => SendMessage(list.Handle, 0x0102, (IntPtr)initial, (IntPtr)1);
    // Prueba sin red ni diálogos, invocada únicamente por CI.
    internal void SmokeTest()
    {
        var demo = new DemoClient(); Reset(demo); translation = new JsonObject();
        var p = demo.Units(translation, 0, "").GetAwaiter().GetResult();
        ShowPage(p, 0);
        if (index != 0 || list.Items.Count != 4 || !list.Items[0]!.ToString()!.Contains("1 de 7")) throw new InvalidOperationException("Lista inicial");
        _ = list.Handle;
        if (list.Items[0] is not ChainListEntry entry || !entry.VisibleText.StartsWith("Open file") || entry.VisibleText.Contains("1 de 7") ||
            detail.Text.Contains("1 de 7") || range.Text.Contains("de 7"))
            throw new InvalidOperationException("Separación de texto visual y accesible");
        string? name = list.AccessibilityObject.GetChild(0)?.Name;
        if (name == null || !name.Contains("1 de 7") || !name.Contains("Original: Open file"))
            throw new InvalidOperationException("Nombre accesible nativo: " + name);
        target.Text = "Abrir archivo";
        if (pending.Count != 1 || pending.Get(1)?.Values[0] != "Abrir archivo") throw new InvalidOperationException("Borrador");
        TestKey('s');
        if (index != 1 || target.Text != "Guardar cambios") throw new InvalidOperationException("Búsqueda por inicial");
        TestKey('O');
        if (index != 0 || target.Text != "Abrir archivo") throw new InvalidOperationException("Búsqueda circular y borrador");
        TestKey('z');
        if (index != 0) throw new InvalidOperationException("La búsqueda sin coincidencias cambió la selección");
        var next = p.Adjacent(demo.GetPage(p.Next!).GetAwaiter().GetResult(), 1);
        ShowPage(next, 0);
        if (!list.Items[0]!.ToString()!.Contains("5 de 7") || pending.Count != 1 || !target.ReadOnly) throw new InvalidOperationException("Paginación");
        ShowPage(p, 0);
        if (target.Text != "Abrir archivo") throw new InvalidOperationException("Restauración del borrador");
        pending.Clear();
        var digits = new Page([
            new JsonObject { ["id"] = 101L, ["source"] = "1 option", ["target"] = "", ["state"] = 0 },
            new JsonObject { ["id"] = 102L, ["source"] = "2 options", ["target"] = "", ["state"] = 0 },
            new JsonObject { ["id"] = 103L, ["source"] = "1 more option", ["target"] = "", ["state"] = 0 }
        ], 2000, null, null, "", 700);
        ShowPage(digits, 0);
        TestKey('1');
        if (index != 2 || list.AccessibilityObject.GetChild(2)?.Name?.Contains("703 de 2000") != true)
            throw new InvalidOperationException("Búsqueda numérica y posición global");
        TestKey('1');
        if (index != 0) throw new InvalidOperationException("Búsqueda numérica circular");
        TestKey('2');
        if (index != 1) throw new InvalidOperationException("Segunda inicial numérica");
        pending.Clear(); closing = true;
    }
    private void Help()
    {
        Dialogs.ReadText(this, "Ayuda de TifloLate", "Atajos de teclado",
            "Ctrl+L: conectar o desconectar. Ctrl+O: abrir traducción. Ctrl+D: demostración.\r\nF6 o Alt+1: lista de cadenas. En la lista, pulsa una letra o número para saltar al original que empiece por ese carácter. F7: original. F8: estado. F9 o Alt+2: traducción.\r\nCtrl+S: guardar todos los borradores. Ctrl+Enter: guardar todos y avanzar.\r\nCtrl+AvPág / RePág: cadena siguiente / anterior.\r\nCtrl+Mayús+AvPág / RePág: página siguiente / anterior.\r\nCtrl+Alt+AvPág / RePág: forma plural siguiente / anterior.\r\nF5: aplicar filtro o recargar. Usa Tab y Mayús+Tab para navegar.\r\n\r\nCrea una clave API en tu perfil de Weblate. Puedes traducir varias cadenas y navegar sin guardar. Ctrl+S guarda el lote. Los borradores se mantienen en memoria hasta guardarlos.");
    }
}
