"""TifloLate: aplicación de escritorio accesible para Weblate."""
from threading import Thread
import webbrowser
import wx
from weblate_api import (WeblateClient, DemoClient, ApiError, FILTERS, forms,
                         target_forms, editable, state_name, validate_save)

from session_store import SessionStore, SavedSession, SessionStoreError
from reader_feedback import ReaderFeedback

from drafts import DraftQueue, save_batch

from version import VERSION
from updates import (Preferences, UpdateError, load_preferences, save_preferences,
                     check_updates, current_install, prepare_update, launch_update)
APP = "TifloLate"


def label(parent, sizer, text, control):
    sizer.Add(wx.StaticText(parent, label=text), 0, wx.TOP | wx.BOTTOM, 3)
    control.SetName(text.replace("&", ""))
    sizer.Add(control, 0, wx.EXPAND | wx.BOTTOM, 5)
    return control


class ConnectionDialog(wx.Dialog):
    def __init__(self, parent, server, remember=False):
        super().__init__(parent, title="Conectar a Weblate")
        s = wx.BoxSizer(wx.VERTICAL)
        self.server = label(self, s, "&Servidor Weblate:", wx.TextCtrl(self, value=server))
        self.token = label(self, s, "&Clave API:", wx.TextCtrl(self, style=wx.TE_PASSWORD))
        self.remember = wx.CheckBox(self, label="&Recordar sesión en este equipo")
        self.remember.SetValue(remember)
        self.remember.SetName("Recordar sesión en este equipo")
        s.Add(self.remember, 0, wx.BOTTOM, 6)
        info = wx.StaticText(self, label="Si activas esta opción, Windows protegerá la clave mediante su Administrador de credenciales o DPAPI.")
        info.Wrap(460)
        s.Add(info, 0, wx.BOTTOM, 10)
        ok = wx.Button(self, wx.ID_OK, "&Conectar")
        cancel = wx.Button(self, wx.ID_CANCEL, "Cancelar")
        buttons = wx.StdDialogButtonSizer()
        buttons.AddButton(ok)
        buttons.AddButton(cancel)
        buttons.Realize()
        s.Add(buttons, 0, wx.EXPAND | wx.TOP, 6)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(s, 1, wx.EXPAND | wx.ALL, 15)
        self.SetSizerAndFit(outer)
        self.SetMinSize((480, self.GetSize().height))
        self.SetSize((490, self.GetSize().height))
        ok.SetDefault()
        self.server.SetFocus()
        self.server.SelectAll()


class Picker(wx.Dialog):
    """Lista nativa filtrable; elegir requiere Enter o Aceptar."""
    def __init__(self, parent, title, rows, formatter):
        super().__init__(parent, title=title, style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.rows = rows
        self.labels = [formatter(r) for r in rows]
        self.visible = []
        self.value = None
        s = wx.BoxSizer(wx.VERTICAL)
        self.query = label(self, s, "&Filtrar lista:", wx.TextCtrl(self))
        s.Add(wx.StaticText(self, label="&Resultados:"), 0, wx.BOTTOM, 3)
        self.items = wx.ListBox(self, style=wx.LB_SINGLE)
        self.items.SetName("Resultados: " + title)
        s.Add(self.items, 1, wx.EXPAND | wx.BOTTOM, 8)
        ok = wx.Button(self, wx.ID_OK, "&Aceptar")
        self.ok = ok
        cancel = wx.Button(self, wx.ID_CANCEL, "Cancelar")
        b = wx.StdDialogButtonSizer()
        b.AddButton(ok)
        b.AddButton(cancel)
        b.Realize()
        s.Add(b, 0, wx.EXPAND)
        self.SetSizer(s)
        self.SetSize((600, 420))
        self.query.Bind(wx.EVT_TEXT, self.update)
        self.items.Bind(wx.EVT_LISTBOX_DCLICK, self.accept)
        ok.Bind(wx.EVT_BUTTON, self.accept)
        ok.SetDefault()
        self.update(None)
        self.items.SetFocus()

    def update(self, _):
        q = self.query.GetValue().casefold()
        self.visible = [i for i, name in enumerate(self.labels) if q in name.casefold()]
        self.items.Set([self.labels[i] for i in self.visible])
        self.ok.Enable(bool(self.visible))
        if self.visible:
            self.items.SetSelection(0)

    def accept(self, _):
        index = self.items.GetSelection()
        if index != wx.NOT_FOUND and index < len(self.visible):
            self.value = self.rows[self.visible[index]]
            self.EndModal(wx.ID_OK)


def language_label(row):
    lang = row.get("language") or {}
    name = lang.get("name") or row.get("language_code", "Idioma")
    code = row.get("language_code") or lang.get("code", "")
    percent = row.get("translated_percent")
    progress = f" — {percent}% traducido" if percent is not None else ""
    return f"{name} ({code}){progress}"


class MainFrame(wx.Frame):
    def __init__(self):
        super().__init__(None, title=f"{APP} {VERSION}", size=(1060, 760))
        self.SetMinSize((740, 560))
        self.client = None
        self.session_store = SessionStore()
        self.reader_feedback = ReaderFeedback()
        self.remembered = False
        self.translation = None
        self.path = ""
        self.server = "https://hosted.weblate.org"
        self.current_page = None
        self.units = []
        self.index = -1
        self.form_index = 0
        self.draft = []
        self.pending = DraftQueue()
        self.baseline = []
        self.baseline_needs = False
        self.busy = False
        self.loading = False
        self.closing = False
        self.update_preferences = load_preferences()
        self.update_checking = False
        self.plural_number = 0
        self.last_filter = 0
        self.last_search = ""
        self.status = self.CreateStatusBar()
        self._create_menu()
        self._create_ui()
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.set_status("Sin conexión. Conecta a Weblate o inicia la demostración.")
        self.update_controls()
        self.Centre()
        self.connect_button.SetFocus()

    def _create_menu(self):
        bar = wx.MenuBar()
        def menu(title, entries):
            m = wx.Menu()
            for text, action in entries:
                if text is None:
                    m.AppendSeparator()
                    continue
                item = m.Append(wx.ID_ANY, text)
                self.Bind(wx.EVT_MENU, lambda evt, fn=action: fn(), item)
                if action == self.toggle_connection:
                    self.connection_item = item
            bar.Append(m, title)
        menu("&Archivo", [
            ("&Conectar a Weblate\tCtrl+L", self.toggle_connection),
            ("&Abrir traducción\tCtrl+O", self.open_translation),
            ("Modo de &demostración\tCtrl+D", self.demo),
            ("&Olvidar sesión guardada", self.forget_remembered_session),
            (None, None),
            ("&Salir\tAlt+F4", self.Close)])
        menu("&Traducción", [
            ("&Guardar todos los cambios\tCtrl+S", self.save),
            ("Guardar todos y avanzar\tCtrl+Enter", lambda: self.save(True)),
            ("Descartar borrador de esta cadena", self.discard_current),
            ("Descartar todos los borradores", self.discard_all),
            ("Cadena &anterior\tCtrl+PgUp", lambda: self.move(-1)),
            ("Cadena &siguiente\tCtrl+PgDn", lambda: self.move(1)),
            ("Página anterior\tCtrl+Shift+PgUp", lambda: self.turn_page(-1)),
            ("Página siguiente\tCtrl+Shift+PgDn", lambda: self.turn_page(1)),
            ("&Recargar búsqueda\tF5", self.apply_filter)])
        menu("&Navegación", [
            ("Lista de cadenas\tF6", lambda: self.focus(self.unit_list)),
            ("Lista de cadenas (alternativo)\tAlt+1", lambda: self.focus(self.unit_list)),
            ("Texto original\tF7", lambda: self.focus(self.source)),
            ("Estado de la operación\tF8", self.read_status),
            ("Campo de traducción\tF9", lambda: self.focus(self.target)),
            ("Campo de traducción (alternativo)\tAlt+2", lambda: self.focus(self.target)),
            ("Forma de traducción anterior\tCtrl+Alt+PgUp", lambda: self.move_form(-1)),
            ("Forma de traducción siguiente\tCtrl+Alt+PgDn", lambda: self.move_form(1))])
        menu("A&yuda", [("&Atajos y uso\tF1", self.help),
                         ("&Buscar actualizaciones", self.manual_update),
                         ("&Preferencias de actualización", self.configure_updates),
                         ("&Acerca de", self.about)])
        self.SetMenuBar(bar)

    def make_button(self, parent, row, text, action):
        button = wx.Button(parent, label=text)
        button.Bind(wx.EVT_BUTTON, lambda e: action())
        row.Add(button, 0, wx.RIGHT, 7)
        return button

    def _create_ui(self):
        self.panel = p = wx.Panel(self)
        layout = wx.BoxSizer(wx.VERTICAL)
        top = wx.BoxSizer(wx.HORIZONTAL)
        self.connect_button = self.make_button(p, top, "&Conectar", self.toggle_connection)
        self.open_button = self.make_button(p, top, "&Abrir traducción", self.open_translation)
        self.demo_button = self.make_button(p, top, "&Demostración", self.demo)
        layout.Add(top, 0, wx.EXPAND | wx.ALL, 8)
        self.where = wx.StaticText(p, label="Ninguna traducción abierta")
        layout.Add(self.where, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        filterrow = wx.BoxSizer(wx.HORIZONTAL)
        filterrow.Add(wx.StaticText(p, label="&Filtro:"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 5)
        self.filter = wx.Choice(p, choices=[f[0] for f in FILTERS])
        self.filter.SetName("Filtro de cadenas")
        self.filter.SetSelection(0)
        filterrow.Add(self.filter, 0, wx.RIGHT, 12)
        filterrow.Add(wx.StaticText(p, label="&Buscar:"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 5)
        self.search = wx.TextCtrl(p, style=wx.TE_PROCESS_ENTER)
        self.search.SetName("Buscar en Weblate")
        filterrow.Add(self.search, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 5)
        self.search.Bind(wx.EVT_TEXT_ENTER, lambda e: self.apply_filter())
        self.filter_button = self.make_button(p, filterrow, "&Aplicar filtro", self.apply_filter)
        layout.Add(filterrow, 0, wx.EXPAND | wx.ALL, 8)
        self.page_text = wx.StaticText(p, label="Sin cadenas")
        layout.Add(self.page_text, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        self.pending_text = wx.StaticText(p, label="Borradores pendientes: 0")
        layout.Add(self.pending_text, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        body = wx.BoxSizer(wx.HORIZONTAL)
        left = wx.BoxSizer(wx.VERTICAL)
        left.Add(wx.StaticText(p, label="&Cadenas de traducción (F6 / Alt+1):"), 0, wx.BOTTOM, 4)
        self.unit_list = wx.ListBox(p, style=wx.LB_SINGLE | wx.LB_HSCROLL)
        self.unit_list.SetName("Cadenas de traducción")
        self.unit_list.Bind(wx.EVT_LISTBOX, self.on_unit)
        left.Add(self.unit_list, 1, wx.EXPAND | wx.BOTTOM, 7)
        pages = wx.BoxSizer(wx.HORIZONTAL)
        self.prev_page = self.make_button(p, pages, "Página anterior", lambda: self.turn_page(-1))
        self.next_page = self.make_button(p, pages, "Página siguiente", lambda: self.turn_page(1))
        left.Add(pages, 0, wx.EXPAND)
        body.Add(left, 4, wx.EXPAND | wx.RIGHT, 14)

        right = wx.BoxSizer(wx.VERTICAL)
        self.detail = wx.StaticText(p, label="Selecciona una cadena.")
        right.Add(self.detail, 0, wx.EXPAND | wx.BOTTOM, 5)
        right.Add(wx.StaticText(p, label="&Texto original:"), 0, wx.BOTTOM, 3)
        self.source = wx.TextCtrl(p, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 94))
        self.source.SetName("Texto original, solo lectura")
        right.Add(self.source, 2, wx.EXPAND | wx.BOTTOM, 6)
        right.Add(wx.StaticText(p, label="Contexto y notas:"), 0, wx.BOTTOM, 3)
        self.context = wx.TextCtrl(p, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 55))
        self.context.SetName("Contexto y notas, solo lectura")
        right.Add(self.context, 1, wx.EXPAND | wx.BOTTOM, 6)
        formrow = wx.BoxSizer(wx.HORIZONTAL)
        formrow.Add(wx.StaticText(p, label="&Forma de traducción:"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        self.form_choice = wx.Choice(p)
        self.form_choice.SetName("Forma de traducción")
        self.form_choice.Bind(wx.EVT_CHOICE, self.on_form)
        formrow.Add(self.form_choice, 1, wx.EXPAND)
        right.Add(formrow, 0, wx.EXPAND | wx.BOTTOM, 5)
        right.Add(wx.StaticText(p, label="&Traducción (F9 / Alt+2):"), 0, wx.BOTTOM, 3)
        self.target = wx.TextCtrl(p, style=wx.TE_MULTILINE, size=(-1, 115))
        self.target.SetName("Traducción editable")
        self.target.Bind(wx.EVT_TEXT, self.on_edit)
        self.target.Bind(wx.EVT_KILL_FOCUS, self.on_draft_leave)
        right.Add(self.target, 3, wx.EXPAND | wx.BOTTOM, 6)
        self.needs = wx.CheckBox(p, label="&Necesita edición")
        self.needs.Bind(wx.EVT_CHECKBOX, self.on_state_edit)
        self.needs.Bind(wx.EVT_KILL_FOCUS, self.on_draft_leave)
        right.Add(self.needs, 0, wx.BOTTOM, 6)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.prev_unit = self.make_button(p, buttons, "Anterior", lambda: self.move(-1))
        self.save_button = self.make_button(p, buttons, "&Guardar todo", self.save)
        self.next_unit = self.make_button(p, buttons, "Siguiente", lambda: self.move(1))
        right.Add(buttons, 0, wx.EXPAND)
        body.Add(right, 6, wx.EXPAND)
        layout.Add(body, 1, wx.EXPAND | wx.ALL, 8)
        p.SetSizer(layout)

    def set_status(self, message):
        self.status.SetStatusText(message)
        self.last_status = message

    def read_status(self):
        message = self.last_status
        if self.index >= 0:
            message += f"\n{self.detail.GetLabel()}"
        message += f"\nBorradores pendientes: {len(self.pending)}."
        wx.MessageBox(message, "Estado", wx.OK | wx.ICON_INFORMATION, self)

    def error(self, message):
        self.set_status("Error. " + message)
        wx.MessageBox(message, "TifloLate: error", wx.OK | wx.ICON_ERROR, self)

    def focus(self, control):
        if not self.busy and control.IsEnabled() and wx.Window.FindFocus() is not control:
            control.SetFocus()

    def run_task(self, message, work, completed, failure=None, *, restore_focus=True):
        if self.busy:
            return
        old_focus = wx.Window.FindFocus()
        self.busy = True
        self.set_status(message)
        self.update_controls()
        def finish(result, error):
            self.busy = False
            self.update_controls()
            if (restore_focus or error) and old_focus and old_focus.IsEnabled():
                self.focus(old_focus)
            if error:
                self.error(error)
                if failure:
                    failure()
                return
            try:
                completed(result)
            except (ApiError, KeyError, ValueError, TypeError) as exc:
                if not restore_focus and old_focus and old_focus.IsEnabled():
                    self.focus(old_focus)
                self.error(str(exc))
        def runner():
            try:
                result = work()
                wx.CallAfter(finish, result, None)
            except (ApiError, UpdateError) as exc:
                wx.CallAfter(finish, None, str(exc))
            except (KeyError, TypeError, ValueError) as exc:
                wx.CallAfter(finish, None, "Respuesta inesperada del servidor: " + type(exc).__name__)
            except Exception as exc:
                wx.CallAfter(finish, None, "Error inesperado: " + type(exc).__name__)
        Thread(target=runner, daemon=True).start()

    def update_controls(self):
        # No reenviar cambios de estado al control nativo si ya está igual.
        # Así evitamos notificaciones de accesibilidad innecesarias mientras
        # el lector de pantalla recorre la lista con las flechas.
        def enable(control, value):
            enabled = bool(value)
            if control.IsEnabled() != enabled:
                control.Enable(enabled)

        enable(self.panel, not self.busy)
        if self.busy:
            return
        has_translation = self.translation is not None
        has_unit = 0 <= self.index < len(self.units)
        unit = self.units[self.index] if has_unit else None
        can_edit = bool(has_unit and editable(unit))
        enable(self.open_button, self.client is not None)
        for c in (self.filter, self.search, self.filter_button):
            enable(c, has_translation)
        enable(self.unit_list, bool(self.units))
        enable(self.source, has_unit)
        enable(self.context, has_unit)
        enable(self.form_choice, has_unit and len(self.draft) > 1)
        enable(self.target, has_unit)
        if self.target.IsEditable() != can_edit:
            self.target.SetEditable(can_edit)
        enable(self.needs, can_edit)
        enable(self.save_button, len(self.pending) > 0)
        page = self.current_page
        enable(self.prev_page, page and page.previous is not None)
        enable(self.next_page, page and page.next is not None)
        enable(self.prev_unit, has_unit and (self.index > 0 or (page and page.previous is not None)))
        enable(self.next_unit, has_unit and (self.index + 1 < len(self.units) or (page and page.next is not None)))

    def dirty(self):
        return self.index >= 0 and self.pending.get(self.units[self.index]["id"]) is not None

    def update_pending_count(self):
        text = f"Borradores pendientes: {len(self.pending)}"
        if self.pending_text.GetLabel() != text:
            self.pending_text.SetLabel(text)

    def stage_current(self):
        if self.loading or self.index < 0:
            return
        unit = self.units[self.index]
        if not editable(unit):
            return
        self.pending.stage(unit, self.draft, self.needs.GetValue(), self.plural_number)
        self.update_pending_count()

    def refresh_row(self, index):
        if self.current_page is None or not 0 <= index < len(self.units):
            return
        label = self.pending.label(self.current_page, index)
        if self.unit_list.GetString(index) == label:
            return
        selected = self.unit_list.GetSelection()
        self.unit_list.SetString(index, label)
        if selected != wx.NOT_FOUND and self.unit_list.GetSelection() != selected:
            self.unit_list.SetSelection(selected)

    def on_draft_leave(self, event):
        if not self.loading:
            self.refresh_row(self.index)
        event.Skip()

    def discard_ok(self):
        n = len(self.pending)
        if not n:
            return True
        return wx.MessageBox(f"Hay {n} borradores sin guardar. ¿Descartarlos? "
                             "Pulsa No y Ctrl+S si quieres guardarlos primero.",
                             "Borradores pendientes", wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING,
                             self) == wx.YES

    def discard_current(self):
        if self.busy or not self.dirty():
            return
        if wx.MessageBox("¿Descartar el borrador de esta cadena?", "Descartar borrador",
                         wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING, self) != wx.YES:
            return
        i = self.index
        self.pending.discard(self.units[i]["id"])
        self.refresh_row(i)
        self.show_unit(i)
        self.update_pending_count()
        self.set_status("Borrador descartado.")

    def discard_all(self):
        if self.busy or not len(self.pending) or not self.discard_ok():
            return
        self.pending.clear()
        self.update_pending_count()
        if self.current_page:
            self.show_page(self.current_page, self.index, focus=False)
        self.update_controls()
        self.set_status("Se descartaron todos los borradores.")

    def toggle_connection(self):
        if self.busy:
            return
        if self.client is not None:
            self.disconnect()
        else:
            self.connect()

    def refresh_connection_action(self):
        connected = self.client is not None
        label = "&Desconectar" if connected else "&Conectar"
        self.connect_button.SetLabel(label)
        self.connect_button.SetName(label.replace("&", ""))
        self.connection_item.SetItemLabel(("&Desconectar" if connected else "&Conectar a Weblate") + "\tCtrl+L")
        self.panel.Layout()

    def restore_saved_session(self):
        if self.busy or self.client is not None:
            return
        try:
            session = self.session_store.load()
        except SessionStoreError as exc:
            self.set_status(str(exc))
            return
        if session is None:
            return
        self.remembered = True
        self.server = session.server
        self.start_connection(session.server, session.token, remember=True, restoring=True)

    def connect(self):
        if self.busy or not self.discard_ok():
            return
        with ConnectionDialog(self, self.server, self.remembered) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            server = dlg.server.GetValue()
            token = dlg.token.GetValue()
            remember = dlg.remember.GetValue()
            dlg.token.ChangeValue("")
        self.start_connection(server, token, remember)

    def start_connection(self, server, token, remember, restoring=False):
        try:
            client = WeblateClient(server, token)
        except ApiError as exc:
            self.error(str(exc))
            return
        def connected(projects):
            self.reset_session(client)
            self.server = client.server
            self.set_status(f"Conectado. {len(projects)} proyectos disponibles.")
            if not restoring:
                try:
                    if remember:
                        self.session_store.save(SavedSession(client.server, token.strip()))
                        self.remembered = True
                        self.set_status(f"Conectado. Sesión recordada. {len(projects)} proyectos disponibles.")
                    else:
                        self.session_store.forget()
                        self.remembered = False
                except SessionStoreError as exc:
                    self.error(str(exc))
            self.choose_project(projects)
        self.run_task("Restaurando sesión de Weblate…" if restoring else "Conectando a Weblate…",
                      client.projects, connected)

    def forget_remembered_session(self):
        if self.busy:
            return
        try:
            self.session_store.forget()
            self.remembered = False
            self.set_status("Sesión recordada eliminada. La conexión actual no cambia.")
        except SessionStoreError as exc:
            self.error(str(exc))

    def demo(self):
        if self.busy or not self.discard_ok():
            return
        client = DemoClient()
        self.reset_session(client)
        self.set_status("Demostración: ningún cambio se envía a Internet.")
        self.choose_project(client.projects())

    def disconnect(self):
        if self.busy or not self.discard_ok():
            return
        from_real_server = isinstance(self.client, WeblateClient)
        self.reset_session(None)
        self.set_status("Desconectado.")
        if from_real_server:
            try:
                self.session_store.forget()
                self.remembered = False
                self.set_status("Desconectado. No se recordará la sesión en el próximo inicio.")
            except SessionStoreError as exc:
                self.error(str(exc))
        self.connect_button.SetFocus()

    def reset_session(self, client):
        self.client = client
        self.pending.clear()
        self.update_pending_count()
        self.translation = None
        self.path = ""
        self.current_page = None
        self.units = []
        self.plural_number = 0
        self.index = -1
        self.filter.SetSelection(0)
        self.search.ChangeValue("")
        self.unit_list.Clear()
        self.where.SetLabel("Ninguna traducción abierta" if not client else client.server)
        self.page_text.SetLabel("Sin cadenas")
        self.show_unit(-1)
        self.refresh_connection_action()

    def pick(self, title, rows, formatter):
        if not rows:
            wx.MessageBox("No hay elementos disponibles.", title, wx.OK | wx.ICON_INFORMATION, self)
            return None
        with Picker(self, title, rows, formatter) as dialog:
            if dialog.ShowModal() == wx.ID_OK:
                return dialog.value
        return None

    def open_translation(self):
        if self.busy:
            return
        if self.client is None:
            self.connect()
            return
        if not self.discard_ok():
            return
        self.run_task("Cargando proyectos…", self.client.projects, self.choose_project)

    def choose_project(self, projects):
        project = self.pick("Seleccionar proyecto", projects, lambda r: f'{r.get("name", "")} ({r.get("slug", "")})')
        if project is None:
            self.set_status("Selección cancelada.")
            return
        self.run_task("Cargando componentes…", lambda: self.client.components(project),
                      lambda rows: self.choose_component(project, rows))

    def choose_component(self, project, components):
        component = self.pick("Seleccionar componente", components,
                              lambda r: f'{r.get("name", "")} ({r.get("slug", "")})')
        if component is None:
            self.set_status("Selección cancelada.")
            return
        self.run_task("Cargando idiomas…", lambda: self.client.translations(component),
                      lambda rows: self.choose_language(project, component, rows))

    def choose_language(self, project, component, translations):
        translation = self.pick("Seleccionar idioma", translations, language_label)
        if translation is None:
            self.set_status("Selección cancelada.")
            return
        def loaded(page):
            self.pending.clear()
            self.update_pending_count()
            self.translation = translation
            self.path = f'{project.get("name")} / {component.get("name")} / {language_label(translation)}'
            self.where.SetLabel(self.client.server + " — " + self.path)
            self.filter.SetSelection(0)
            self.search.ChangeValue("")
            self.last_filter, self.last_search = 0, ""
            lang = translation.get("language") or {}
            plural = lang.get("plural") or {}
            self.plural_number = plural.get("number", 0) if isinstance(plural, dict) else 0
            self.show_page(page, 0)
        self.run_task("Cargando cadenas…", lambda: self.client.units(translation, 0, ""), loaded)

    def apply_filter(self):
        if self.busy or self.translation is None:
            return
        self.stage_current()
        f, q = self.filter.GetSelection(), self.search.GetValue()
        def loaded(page):
            self.last_filter, self.last_search = f, q
            self.show_page(page, 0)
        self.run_task("Buscando cadenas…", lambda: self.client.units(self.translation, f, q), loaded)

    def show_page(self, page, index=0, focus=True):
        self.current_page = page
        self.units = page.results
        self.unit_list.Set([self.pending.label(page, i) for i in range(len(self.units))])
        self.page_text.SetLabel(page.range_label())
        self.show_unit(min(index, len(self.units)-1) if self.units else -1)
        self.set_status(page.range_label())
        if focus and self.units:
            self.focus(self.unit_list)

    def show_unit(self, index):
        self.loading = True
        self.index = index
        self.form_index = 0
        if index < 0:
            self.draft, self.baseline = [], []
            self.baseline_needs = False
            self.source.ChangeValue("")
            self.context.ChangeValue("")
            self.target.ChangeValue("")
            self.form_choice.Clear()
            self.needs.SetValue(False)
            self.detail.SetLabel("No hay cadena seleccionada.")
        else:
            unit = self.units[index]
            # EVT_LISTBOX ya ha cambiado la selección al pulsar una flecha.
            # Volver a seleccionarla provoca otro evento nativo de selección,
            # que puede hacer que JAWS repita el mismo elemento.
            if self.unit_list.GetSelection() != index:
                self.unit_list.SetSelection(index)
            sources = forms(unit.get("source", []))
            display = sources[0] if len(sources) == 1 else "\n\n".join(f"Forma original {i+1}:\n{s}" for i, s in enumerate(sources))
            self.source.ChangeValue(display)
            info = []
            for key, title in (("context", "Contexto"), ("note", "Nota"), ("explanation", "Explicación"),
                               ("location", "Ubicación"), ("flags", "Indicadores")):
                if unit.get(key):
                    info.append(f"{title}: {unit[key]}")
            for key, caption in (("has_suggestion", "Tiene sugerencias"), ("has_comment", "Tiene comentarios"),
                                 ("has_failing_check", "Tiene comprobaciones fallidas")):
                if unit.get(key):
                    info.append(caption)
            self.context.ChangeValue("\n".join(info) or "Sin contexto ni notas.")
            pending = self.pending.get(unit["id"])
            base_unit = pending.unit if pending else unit
            number = pending.plural_number if pending else self.plural_number
            self.baseline = target_forms(base_unit, number)
            self.baseline_needs = base_unit.get("state") == 10
            self.draft = list(pending.values) if pending else self.baseline.copy()
            self.needs.SetValue(pending.needs_editing if pending else self.baseline_needs)
            self.form_choice.Set([f"Forma {i + 1} de {len(self.draft)}" for i in range(len(self.draft))])
            self.form_choice.SetSelection(0)
            self.target.ChangeValue(self.draft[0])
            self.refresh_detail()
        self.loading = False
        self.update_controls()
        self.panel.Layout()

    def refresh_detail(self):
        if self.index < 0:
            return
        unit = self.units[self.index]
        text = f"Cadena {self.current_page.position_label(self.index)}. {state_name(unit)}."
        if not editable(unit):
            text += " No editable."
        if self.dirty():
            text += " Cambios sin guardar."
        self.detail.SetLabel(text)

    def on_edit(self, _):
        if self.loading or self.index < 0:
            return
        self.draft[self.form_index] = self.target.GetValue()
        self.stage_current()
        self.refresh_detail()
        self.update_controls()

    def on_state_edit(self, _):
        if not self.loading and self.index >= 0:
            self.stage_current()
            self.refresh_detail()
            self.update_controls()

    def on_form(self, _):
        if self.loading or self.index < 0 or self.busy:
            return
        index = self.form_choice.GetSelection()
        if 0 <= index < len(self.draft):
            self.form_index = index
            self.target.ChangeValue(self.draft[index])
            self.target.SetInsertionPoint(0)

    def move_form(self, delta):
        if self.busy or self.index < 0:
            return
        next_index = self.form_index + delta
        if 0 <= next_index < len(self.draft):
            self.form_choice.SetSelection(next_index)
            self.on_form(None)
            self.form_choice.SetFocus()

    def on_unit(self, _):
        selected = self.unit_list.GetSelection()
        if self.loading or self.busy or selected == self.index or selected == wx.NOT_FOUND:
            return
        self.stage_current()
        self.refresh_row(self.index)
        self.show_unit(selected)

    def turn_page(self, direction, select_last=False, edit_focus=False, after=None, failed=None):
        if self.busy or not self.current_page:
            if after:
                after()
            return
        self.stage_current()
        current = self.current_page
        url = current.next if direction > 0 else current.previous
        if url is None:
            if after:
                after()
            return
        def loaded(page):
            positioned = current.adjacent(page, direction)
            # Cargar la lista y el editor antes de asignar el foco definitivo.
            # Evitar enfocar primero la lista si la navegación viene del editor.
            self.show_page(positioned, len(positioned.results) - 1 if select_last else 0, focus=False)
            self.focus_after_page(edit_focus)
            if after:
                after()
        self.run_task("Cargando página…", lambda: self.client.page(url), loaded, failed, restore_focus=False)

    def focus_after_page(self, edit_focus):
        page, index = self.current_page, self.index
        if index < 0:
            control = self.next_page if self.next_page.IsEnabled() else self.prev_page
            if not control.IsEnabled():
                control = self.filter
            message = page.range_label()
        else:
            control = self.target if edit_focus else self.unit_list
            # Si el foco ya estaba ahí, el lector podría no recibir un evento
            # nativo de foco nuevo. En ese caso leer la etiqueta completa.
            same_focus = wx.Window.FindFocus() is control
            name = "Campo de traducción" if edit_focus else "Lista de cadenas"
            if same_focus:
                message = f"{name}. Cadena {self.pending.label(page, index)}"
            else:
                # El control nativo anuncia su contenido al recibir foco.
                # Añadir solo la ubicación global, sin repetir toda la cadena.
                message = f"{name}. Cadena {page.position_label(index)}."
        self.focus(control)

        def speak():
            # No anunciar una ubicación antigua si el usuario siguió navegando
            # antes de que el lector pudiera recibir la notificación.
            if (self.closing or self.busy or self.current_page is not page
                    or self.index != index or wx.Window.FindFocus() is not control):
                return
            self.reader_feedback.speak(message)

        # Dejar que se procesen primero los eventos nativos de foco y selección.
        wx.CallLater(150, speak)

    def move(self, delta, edit_focus=None, after=None, failed=None):
        if self.busy or self.index < 0:
            if after:
                after()
            return
        self.stage_current()
        if edit_focus is None:
            # Desde el campo editable, conserva el flujo de trabajo al avanzar.
            edit_focus = wx.Window.FindFocus() is self.target
        pos = self.index + delta
        if 0 <= pos < len(self.units):
            self.refresh_row(self.index)
            self.show_unit(pos)
            self.focus(self.target if edit_focus else self.unit_list)
            if after:
                after()
        else:
            self.turn_page(delta, select_last=delta < 0, edit_focus=edit_focus, after=after, failed=failed)

    def save(self, advance=False):
        if self.busy or self.client is None:
            return
        self.stage_current()
        drafts = self.pending.snapshot()
        if not drafts:
            self.set_status("No hay borradores que guardar.")
            if advance:
                self.move(1, edit_focus=True)
            return
        erasures = sum(d.removes_existing_translation for d in drafts)
        if erasures:
            if wx.MessageBox(f"{erasures} borradores borrarán traducciones existentes. ¿Guardar todos los cambios?",
                             "Confirmar borrado", wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING, self) != wx.YES:
                return
        client = self.client
        def completed(result):
            for uid in result.confirmed:
                self.pending.discard(uid)
            if self.current_page is not None:
                for i, unit in enumerate(self.units):
                    uid = int(unit["id"])
                    if uid in result.confirmed:
                        self.units[i] = result.confirmed[uid]
                    if uid in result.confirmed or uid in result.failed:
                        self.refresh_row(i)
                if 0 <= self.index < len(self.units):
                    self.show_unit(self.index)
            self.update_pending_count()
            self.update_controls()
            summary = result.summary(isinstance(client, DemoClient))
            message = summary
            if self.last_filter or self.last_search:
                message += " Pulsa F5 para actualizar los resultados del filtro."
            def notify():
                self.set_status(message)
                self.announce_save(summary)
            if result.failed:
                self.set_status(message)
                self.show_save_report(summary, result.report())
            elif advance:
                self.move(1, edit_focus=True, after=notify, failed=notify)
            else:
                notify()
        self.run_task(f"Guardando {len(drafts)} borradores…", lambda: save_batch(client, drafts), completed)

    def show_save_report(self, summary, details):
        text = summary + "\n\n" + details + (
            "\n\nLos borradores pendientes siguen en memoria. Revisa las cadenas indicadas: "
            "en el cuadro Buscar puedes usar id: seguido de su número, con filtro Todas. "
            "Si hubo un conflicto, copia tu borrador, descártalo, recarga con F5 y vuelve a editarlo.")
        with wx.Dialog(self, title="Resultado del guardado", style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER) as dlg:
            sizer = wx.BoxSizer(wx.VERTICAL)
            sizer.Add(wx.StaticText(dlg, label=summary), 0, wx.EXPAND | wx.ALL, 6)
            body = wx.TextCtrl(dlg, value=text, style=wx.TE_MULTILINE | wx.TE_READONLY)
            body.SetName("Informe del guardado")
            sizer.Add(body, 1, wx.EXPAND | wx.ALL, 6)
            close = wx.Button(dlg, wx.ID_OK, "Cerrar")
            sizer.Add(close, 0, wx.ALIGN_RIGHT | wx.ALL, 6)
            dlg.SetSizer(sizer)
            dlg.SetSize((650, 450))
            body.SetInsertionPoint(0)
            body.SetFocus()
            dlg.ShowModal()

    def announce_save(self, message):
        def speak():
            if self.closing:
                return
            if not self.reader_feedback.speak(message):
                wx.MessageBox(message, "Confirmación de guardado", wx.OK | wx.ICON_INFORMATION, self)
        # Tras guardar y avanzar, el foco ya está en la cadena siguiente.
        wx.CallLater(150, speak)

    def configure_updates(self):
        if self.busy or self.update_checking:
            return
        with wx.Dialog(self, title="Preferencias de actualización") as dlg:
            sizer = wx.BoxSizer(wx.VERTICAL)
            automatic = wx.CheckBox(dlg, label="&Buscar actualizaciones al iniciar")
            automatic.SetValue(self.update_preferences.automatic)
            betas = wx.CheckBox(dlg, label="&Incluir versiones preliminares (beta)")
            betas.SetValue(self.update_preferences.betas)
            sizer.Add(automatic, 0, wx.ALL, 8)
            sizer.Add(betas, 0, wx.ALL, 8)
            sizer.Add(dlg.CreateButtonSizer(wx.OK | wx.CANCEL), 0, wx.EXPAND | wx.ALL, 8)
            dlg.SetSizerAndFit(sizer)
            automatic.SetFocus()
            if dlg.ShowModal() != wx.ID_OK:
                return
            prefs = Preferences(automatic.GetValue(), betas.GetValue())
        try:
            save_preferences(prefs)
        except (OSError, UpdateError):
            self.error("No se pudieron guardar las preferencias de actualización.")
            return
        self.update_preferences = prefs
        self.set_status("Preferencias de actualización guardadas.")

    def update_dialog_active(self):
        return any(isinstance(window, wx.Dialog) and window.IsModal()
                   for window in wx.GetTopLevelWindows())

    def startup_update(self):
        if self.closing or not self.update_preferences.automatic:
            return
        if self.busy or self.update_dialog_active():
            wx.CallLater(1500, self.startup_update)
            return
        self.search_updates(manual=False)

    def manual_update(self):
        self.search_updates(manual=True)

    def search_updates(self, manual):
        if self.busy or self.closing:
            return
        if self.update_checking:
            if manual:
                wx.MessageBox("Ya se están buscando actualizaciones.", "Actualizaciones",
                              wx.OK | wx.ICON_INFORMATION, self)
            return
        self.update_checking = True
        if manual:
            self.set_status("Buscando actualizaciones…")
        betas = self.update_preferences.betas

        def complete(release, error):
            if self.closing:
                return
            if self.busy or self.update_dialog_active():
                wx.CallLater(1000, complete, release, error)
                return
            self.update_checking = False
            if error:
                if manual:
                    self.error(error)
                return
            if release is None:
                if manual:
                    text = "No hay una actualización compatible disponible."
                    self.set_status(text)
                    wx.MessageBox(text, "Actualizaciones", wx.OK | wx.ICON_INFORMATION, self)
                return
            self.show_update(release)

        def runner():
            try:
                release = check_updates(betas)
                wx.CallAfter(complete, release, None)
            except Exception as exc:
                error = str(exc) if isinstance(exc, UpdateError) else "No se pudo consultar GitHub."
                wx.CallAfter(complete, None, error)

        Thread(target=runner, daemon=True).start()

    def show_update(self, release):
        if self.closing:
            return
        install = current_install()
        with wx.Dialog(self, title="Actualización disponible",
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER) as dlg:
            sizer = wx.BoxSizer(wx.VERTICAL)
            summary = (f"Nueva versión: {release.tag.removeprefix('v')}. "
                       f"Versión instalada: {VERSION}. "
                       f"Descarga: {release.size / (1024 * 1024):.1f} MB.")
            info = wx.StaticText(dlg, label=summary)
            info.Wrap(540)
            sizer.Add(info, 0, wx.EXPAND | wx.ALL, 8)
            sizer.Add(wx.StaticText(dlg, label="&Novedades de la versión:"), 0, wx.LEFT | wx.RIGHT, 8)
            notes = wx.TextCtrl(dlg, value=release.notes or "No se publicaron notas.",
                                style=wx.TE_MULTILINE | wx.TE_READONLY)
            notes.SetName("Novedades de la versión")
            sizer.Add(notes, 1, wx.EXPAND | wx.ALL, 8)
            action = wx.Button(dlg, wx.ID_OK, "&Descargar e instalar" if install else "&Abrir página de descarga")
            cancel = wx.Button(dlg, wx.ID_CANCEL, "&Más tarde")
            buttons = wx.StdDialogButtonSizer()
            buttons.AddButton(action)
            buttons.AddButton(cancel)
            buttons.Realize()
            sizer.Add(buttons, 0, wx.EXPAND | wx.ALL, 8)
            dlg.SetSizer(sizer)
            dlg.SetSize((640, 450))
            notes.SetInsertionPoint(0)
            notes.SetFocus()
            if dlg.ShowModal() != wx.ID_OK:
                return
        if not install:
            webbrowser.open(release.page)
            return
        self.stage_current()
        if len(self.pending):
            wx.MessageBox("Hay traducciones pendientes. Guarda los borradores con Ctrl+S antes de "
                          "actualizar. No se ha descartado ningún cambio. Luego vuelve a buscar actualizaciones.",
                          "Borradores pendientes", wx.OK | wx.ICON_WARNING, self)
            return
        if wx.MessageBox("TifloLate se cerrará y volverá a abrir después de actualizar. "
                         "Cierra antes otras instancias del programa. Se conservará una carpeta de "
                         "respaldo de la versión anterior y tu sesión recordada. ¿Continuar?",
                         "Confirmar actualización", wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
            return
        self.run_task("Descargando y verificando la actualización…",
                      lambda: prepare_update(release, install),
                      lambda work: self.install_prepared_update(work, install, release.tag))

    def install_prepared_update(self, work, install, tag):
        # Comprobar de nuevo antes de cerrar, incluso si el estado cambió.
        self.stage_current()
        if len(self.pending):
            self.error("Han quedado borradores pendientes. Guarda antes de instalar. No se ha cerrado el programa.")
            return
        try:
            launch_update(work, install, tag)
        except UpdateError as exc:
            self.error(str(exc))
            return
        self.closing = True
        self.Destroy()

    def on_close(self, event):
        if self.busy:
            if event.CanVeto():
                event.Veto()
                self.set_status("Espera a que termine la operación antes de cerrar.")
                return
        if event.CanVeto() and not self.discard_ok():
            event.Veto()
            return
        self.closing = True
        self.Destroy()

    def help(self):
        wx.MessageBox("Ctrl+L: conectar o desconectar. Ctrl+O: abrir traducción. Ctrl+D: demostración.\n"
                      "F6 o Alt+1: lista de cadenas. F7: original. F8: estado. F9 o Alt+2: traducción.\n"
                      "Ctrl+S: guardar todos los borradores. Ctrl+Enter: guardar todos y avanzar.\n"
                      "Ctrl+AvPág / RePág: cadena siguiente / anterior.\n"
                      "Ctrl+Mayús+AvPág / RePág: página siguiente / anterior.\n"
                      "Ctrl+Alt+AvPág / RePág: forma plural siguiente / anterior.\n"
                      "F5: aplicar filtro o recargar. Usa Tab y Mayús+Tab para navegar.\n\n"
                      "Para iniciar sesión, crea una clave API en tu perfil de Weblate. "
                      "No la compartas. Puedes traducir varias cadenas y navegar sin guardar. "
                      "Ctrl+S guarda el lote. Los borradores se mantienen en memoria hasta guardarlos.",
                      "Ayuda de TifloLate", wx.OK | wx.ICON_INFORMATION, self)

    def about(self):
        wx.MessageBox(f"{APP} {VERSION}\nCliente no oficial de Weblate.\n"
                      "Versión estable con controles wxPython nativos y actualizaciones desde GitHub.\n"
                      "La accesibilidad sigue en mejora continua.",
                      "Acerca de TifloLate", wx.OK | wx.ICON_INFORMATION, self)


def main():
    app = wx.App(False)
    app.SetAppName(APP)
    frame = MainFrame()
    frame.Show()
    wx.CallAfter(frame.restore_saved_session)
    wx.CallLater(2000, frame.startup_update)
    app.MainLoop()


if __name__ == "__main__":
    main()
