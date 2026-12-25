"""Pruebas de coordinación de la ventana usando objetos simulados, sin GUI."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace, ModuleType
import sys
import unittest
from unittest.mock import Mock, patch

from weblate_api import ApiError, DemoClient, Page, WeblateClient
from session_store import SavedSession
from drafts import DraftQueue


# Importar únicamente la lógica de MainFrame; no se construye una ventana wx.
# Se carga con un nombre distinto para no alterar un módulo main real.
fake_wx = ModuleType("wx")
fake_wx.Dialog = type("Dialog", (), {})
fake_wx.Frame = type("Frame", (), {})
fake_wx.NOT_FOUND = -1
fake_wx.Window = Mock()
spec = importlib.util.spec_from_file_location(
    "tiflolate_workflow", Path(__file__).resolve().parents[1] / "main.py")
desktop = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {"wx": fake_wx}):
    spec.loader.exec_module(desktop)


class WorkflowTests(unittest.TestCase):
    def test_update_refuses_to_close_if_drafts_pending(self):
        frame = self.make_save_frame()
        frame.Destroy = Mock()
        with patch.object(desktop, "launch_update") as launch:
            desktop.MainFrame.install_prepared_update(frame, "work", "install", "v0.2.0")
        launch.assert_not_called()
        frame.Destroy.assert_not_called()
        frame.error.assert_called_once()
        self.assertEqual(len(frame.pending), 1)

    def test_update_launches_external_helper_only_with_no_drafts(self):
        frame = self.make_save_frame()
        frame.pending.clear()
        frame.Destroy = Mock()
        with patch.object(desktop, "launch_update") as launch:
            desktop.MainFrame.install_prepared_update(frame, "work", "install", "v0.2.0")
        launch.assert_called_once_with("work", "install", "v0.2.0")
        self.assertTrue(frame.closing)
        frame.Destroy.assert_called_once()

    def test_connect_button_toggles(self):
        frame = SimpleNamespace(busy=False, client=None, connect=Mock(), disconnect=Mock())
        desktop.MainFrame.toggle_connection(frame)
        frame.connect.assert_called_once_with()
        frame.client = DemoClient()
        desktop.MainFrame.toggle_connection(frame)
        frame.disconnect.assert_called_once_with()

    def test_button_and_menu_label_after_connect(self):
        frame = SimpleNamespace(client=DemoClient(), connect_button=Mock(), connection_item=Mock(), panel=Mock())
        desktop.MainFrame.refresh_connection_action(frame)
        frame.connect_button.SetLabel.assert_called_once_with("&Desconectar")
        frame.connection_item.SetItemLabel.assert_called_once_with("&Desconectar\tCtrl+L")
        frame.client = None
        desktop.MainFrame.refresh_connection_action(frame)
        self.assertEqual(frame.connect_button.SetLabel.call_args.args[0], "&Conectar")

    def test_restore_requests_same_instance(self):
        frame = SimpleNamespace(busy=False, client=None, session_store=Mock(), start_connection=Mock())
        frame.session_store.load.return_value = SavedSession("https://example.org/weblate", "secret")
        desktop.MainFrame.restore_saved_session(frame)
        self.assertTrue(frame.remembered)
        frame.start_connection.assert_called_once_with("https://example.org/weblate", "secret", remember=True, restoring=True)

    def test_real_disconnect_forgets_credentials(self):
        frame = SimpleNamespace(busy=False, client=WeblateClient("https://example.org", "fake"),
                                discard_ok=lambda: True, reset_session=Mock(), set_status=Mock(),
                                session_store=Mock(), connect_button=Mock(), remembered=True)
        desktop.MainFrame.disconnect(frame)
        frame.reset_session.assert_called_once_with(None)
        frame.session_store.forget.assert_called_once_with()
        self.assertFalse(frame.remembered)

    def make_save_frame(self, failure=False, demo=False):
        unit = {"id": 1, "source": ["Open"], "target": [""], "state": 0}
        updated = dict(unit, target=["Abrir"], state=20)
        page = Page([unit], 1, None, None, "")
        client = DemoClient() if demo else Mock()
        if failure:
            client.save = Mock(side_effect=ApiError("No se pudo guardar"))
        else:
            client.save = Mock(return_value=updated)
        queue = DraftQueue()
        queue.stage(unit, ["Abrir"], False, 0)
        frame = SimpleNamespace(busy=False, index=0, units=page.results, current_page=page,
                                client=client, pending=queue, stage_current=Mock(),
                                unit_list=Mock(), show_unit=Mock(), set_status=Mock(),
                                last_filter=0, last_search="", refresh_row=Mock(),
                                update_pending_count=Mock(), update_controls=Mock(),
                                announce_save=Mock(), error=Mock(), move=Mock(), show_save_report=Mock())
        def run_task(message, work, completed, failure=None):
            try:
                result = work()
            except ApiError as exc:
                frame.error(str(exc))
                return
            completed(result)
        frame.run_task = run_task
        return frame

    def test_confirmed_save_is_announced_and_updates_list(self):
        frame = self.make_save_frame()
        desktop.MainFrame.save(frame)
        frame.announce_save.assert_called_once_with("1 traducción guardada correctamente en el servidor.")
        self.assertEqual(len(frame.pending), 0)
        self.assertEqual(frame.units[0]["target"], ["Abrir"])
        frame.refresh_row.assert_called_once_with(0)

    def test_failed_save_never_announces_success(self):
        frame = self.make_save_frame(failure=True)
        desktop.MainFrame.save(frame)
        frame.show_save_report.assert_called_once()
        frame.announce_save.assert_not_called()
        self.assertEqual(len(frame.pending), 1)
        self.assertIn("0 traducciones guardadas", frame.show_save_report.call_args.args[0])

    def test_demo_does_not_claim_server_saved(self):
        frame = self.make_save_frame(demo=True)
        desktop.MainFrame.save(frame)
        frame.announce_save.assert_called_once_with("1 traducción guardada en la demostración (sin envío al servidor).")

    def test_save_and_advance_confirms_after_moving(self):
        frame = self.make_save_frame()
        desktop.MainFrame.save(frame, advance=True)
        frame.announce_save.assert_not_called()
        args = frame.move.call_args
        self.assertTrue(args.kwargs["edit_focus"])
        args.kwargs["after"]()
        frame.announce_save.assert_called_once_with("1 traducción guardada correctamente en el servidor.")

    def test_save_all_applies_offscreen_drafts_and_reports_partial_success(self):
        frame = self.make_save_frame()
        unit2 = {"id": 2, "source": ["Save"], "target": [""], "state": 0}
        unit3 = {"id": 3, "source": ["Close"], "target": [""], "state": 0}
        frame.pending.stage(unit2, ["Guardar"], False, 0)
        frame.pending.stage(unit3, ["Cerrar"], False, 0)
        def save(unit, values, needs, n):
            if unit["id"] == 2:
                raise ApiError("Permiso denegado")
            return dict(unit, target=values, state=20)
        frame.client.save.side_effect = save
        desktop.MainFrame.save(frame)
        self.assertEqual(frame.client.save.call_count, 3)
        self.assertEqual(len(frame.pending), 1)
        self.assertEqual(frame.pending.get(2).values, ("Guardar",))
        summary, details = frame.show_save_report.call_args.args
        self.assertIn("2 traducciones guardadas correctamente en el servidor.", summary)
        self.assertIn("1 borrador pendiente", summary)
        self.assertIn("Permiso denegado", details)


class ListNavigationTests(unittest.TestCase):
    def make_frame(self, selection=1):
        units = [{"id": 1, "source": ["First"], "target": ["Primera"], "state": 20},
                 {"id": 2, "source": ["Second"], "target": ["Segunda"], "state": 20}]
        frame = SimpleNamespace(busy=False, loading=False, index=0, form_index=0,
                                units=units, plural_number=0, unit_list=Mock(), source=Mock(),
                                context=Mock(), target=Mock(), form_choice=Mock(), needs=Mock(),
                                detail=Mock(), panel=Mock(), refresh_detail=Mock(),
                                update_controls=Mock(), discard_ok=Mock(return_value=True),
                                pending=DraftQueue(), refresh_row=Mock(), stage_current=Mock())
        frame.unit_list.GetSelection.return_value = selection
        frame.show_unit = lambda index: desktop.MainFrame.show_unit(frame, index)
        return frame

    def test_arrow_selection_does_not_reselect_or_refocus_native_list(self):
        frame = self.make_frame(selection=1)
        desktop.MainFrame.on_unit(frame, None)
        self.assertEqual(frame.index, 1)
        frame.unit_list.SetSelection.assert_not_called()
        frame.unit_list.SetFocus.assert_not_called()
        frame.source.ChangeValue.assert_called_once_with("Second")
        frame.target.ChangeValue.assert_called_once_with("Segunda")
        self.assertEqual(frame.draft, ["Segunda"])

    def test_control_page_down_keeps_editing_focus_without_saving(self):
        frame = self.make_frame(selection=0)
        frame.focus = Mock()
        frame.save = Mock()
        fake_wx.Window.FindFocus.return_value = frame.target
        desktop.MainFrame.move(frame, 1)
        self.assertEqual(frame.index, 1)
        frame.focus.assert_called_once_with(frame.target)
        frame.stage_current.assert_called_once()
        frame.save.assert_not_called()

    def test_programmatic_navigation_changes_selection_once(self):
        frame = self.make_frame(selection=0)
        frame.show_unit(1)
        frame.unit_list.SetSelection.assert_called_once_with(1)
        self.assertEqual(frame.index, 1)

    def test_arrow_navigation_preserves_pending_and_does_not_ask_discard(self):
        frame = self.make_frame(selection=1)
        frame.pending.stage(frame.units[0], ["Borrador"], False, 0)
        frame.discard_ok.return_value = False
        desktop.MainFrame.on_unit(frame, None)
        frame.discard_ok.assert_not_called()
        frame.unit_list.SetSelection.assert_not_called()
        self.assertEqual(frame.index, 1)
        self.assertEqual(frame.pending.get(1).values, ("Borrador",))
        frame.unit_list.GetSelection.return_value = 0
        desktop.MainFrame.on_unit(frame, None)
        self.assertEqual(frame.draft, ["Borrador"])
        self.assertEqual(frame.baseline, ["Primera"])

    def test_selection_events_during_editor_update_are_ignored(self):
        frame = self.make_frame(selection=1)
        frame.loading = True
        desktop.MainFrame.on_unit(frame, None)
        frame.unit_list.SetSelection.assert_not_called()
        frame.source.ChangeValue.assert_not_called()
        frame.discard_ok.assert_not_called()

    def test_focus_shortcut_does_not_refocus_current_control(self):
        control = Mock()
        control.IsEnabled.return_value = True
        frame = SimpleNamespace(busy=False)
        fake_wx.Window.FindFocus.return_value = control
        desktop.MainFrame.focus(frame, control)
        control.SetFocus.assert_not_called()
        fake_wx.Window.FindFocus.return_value = None
        desktop.MainFrame.focus(frame, control)
        control.SetFocus.assert_called_once_with()

    def make_page_frame(self, index=0, focus_in_editor=False):
        frame = self.make_frame()
        frame.closing = False
        frame.index = index
        frame.current_page = Page(frame.units, 2000, "next", "previous", "", offset=650)
        frame.reader_feedback = Mock()
        frame.set_status = Mock()
        frame.page_text = Mock()
        frame.focus = Mock()
        frame.next_page = Mock()
        frame.prev_page = Mock()
        frame.filter = Mock()
        fake_wx.Window.FindFocus.return_value = frame.target if focus_in_editor else frame.unit_list
        return frame

    def test_pagination_announces_full_label_if_list_already_focused(self):
        frame = self.make_page_frame(index=1)
        with patch.object(fake_wx, "CallLater", create=True) as later:
            desktop.MainFrame.focus_after_page(frame, False)
            frame.focus.assert_called_once_with(frame.unit_list)
            frame.reader_feedback.speak.assert_not_called()
            later.call_args.args[1]()
        message = frame.reader_feedback.speak.call_args.args[0]
        self.assertIn("Lista de cadenas. Cadena 652 de 2000.", message)
        self.assertIn("Second", message)
        self.assertIn("Segunda", message)
        frame.reader_feedback.speak.assert_called_once()

    def test_pagination_focus_change_announces_position_without_repeating_contents(self):
        frame = self.make_page_frame(index=0)
        with patch.object(fake_wx, "CallLater", create=True) as later:
            desktop.MainFrame.focus_after_page(frame, True)
            frame.focus.assert_called_once_with(frame.target)
            fake_wx.Window.FindFocus.return_value = frame.target
            later.call_args.args[1]()
        frame.reader_feedback.speak.assert_called_once_with("Campo de traducción. Cadena 651 de 2000.")

    def test_pagination_pending_announcement_is_cancelled_when_selection_moves(self):
        frame = self.make_page_frame()
        with patch.object(fake_wx, "CallLater", create=True) as later:
            desktop.MainFrame.focus_after_page(frame, False)
            frame.index = 1
            later.call_args.args[1]()
        frame.reader_feedback.speak.assert_not_called()

    def test_pagination_pending_announcement_is_cancelled_when_focus_moves(self):
        frame = self.make_page_frame()
        with patch.object(fake_wx, "CallLater", create=True) as later:
            desktop.MainFrame.focus_after_page(frame, False)
            fake_wx.Window.FindFocus.return_value = frame.target
            later.call_args.args[1]()
        frame.reader_feedback.speak.assert_not_called()

    def test_turn_page_updates_list_before_focusing_and_preserves_editor(self):
        frame = self.make_page_frame(index=0, focus_in_editor=True)
        frame.client = Mock()
        frame.client.page.return_value = Page(frame.units, 2000, "next", "previous", "")
        order = []
        frame.show_page = Mock(side_effect=lambda *args, **kwargs: order.append("page"))
        frame.focus_after_page = Mock(side_effect=lambda *args: order.append("focus"))
        def run_task(message, work, completed, failed, *, restore_focus):
            self.assertFalse(restore_focus)
            completed(work())
        frame.run_task = run_task
        desktop.MainFrame.turn_page(frame, -1, select_last=True, edit_focus=True)
        page, index = frame.show_page.call_args.args
        self.assertEqual(page.offset, 648)
        self.assertEqual(index, 1)
        self.assertFalse(frame.show_page.call_args.kwargs["focus"])
        frame.focus_after_page.assert_called_once_with(True)
        self.assertEqual(order, ["page", "focus"])

    def test_empty_page_announces_no_chains(self):
        frame = self.make_page_frame(index=-1)
        frame.current_page = Page([], 0, None, None, "")
        frame.next_page.IsEnabled.return_value = False
        frame.prev_page.IsEnabled.return_value = False
        with patch.object(fake_wx, "CallLater", create=True) as later:
            desktop.MainFrame.focus_after_page(frame, False)
            frame.focus.assert_called_once_with(frame.filter)
            fake_wx.Window.FindFocus.return_value = frame.filter
            later.call_args.args[1]()
        frame.reader_feedback.speak.assert_called_once_with("Sin cadenas en esta página. Total de resultados: 0.")

    def test_task_with_deferred_focus_restores_original_focus_on_error(self):
        frame = self.make_page_frame()
        frame.error = Mock()
        failed = Mock()
        completed = Mock()
        def fail():
            raise ApiError("Sin conexión")
        with patch.object(desktop, "Thread", side_effect=lambda target, **kw:
                          SimpleNamespace(start=target)), patch.object(
                              fake_wx, "CallAfter", side_effect=lambda fn, *args: fn(*args), create=True):
            desktop.MainFrame.run_task(frame, "Cargando", fail, completed, failed, restore_focus=False)
        frame.focus.assert_called_once_with(frame.unit_list)
        frame.error.assert_called_once_with("Sin conexión")
        failed.assert_called_once()
        completed.assert_not_called()

    def test_task_with_deferred_focus_does_not_restore_old_focus_on_success(self):
        frame = self.make_page_frame()
        completed = Mock()
        with patch.object(desktop, "Thread", side_effect=lambda target, **kw:
                          SimpleNamespace(start=target)), patch.object(
                              fake_wx, "CallAfter", side_effect=lambda fn, *args: fn(*args), create=True):
            desktop.MainFrame.run_task(frame, "Cargando", lambda: "result", completed, restore_focus=False)
        frame.focus.assert_not_called()
        completed.assert_called_once_with("result")

    def test_controls_do_not_repeat_unchanged_enable_or_editable_state(self):
        page = Page([{"id": 1, "source": ["One"], "target": ["Uno"], "state": 20},
                     {"id": 2, "source": ["Two"], "target": ["Dos"], "state": 20},
                     {"id": 3, "source": ["Three"], "target": ["Tres"], "state": 20}], 3, None, None, "")
        frame = SimpleNamespace(busy=False, translation={}, client=DemoClient(), index=1,
                                units=page.results, current_page=page, draft=["Segunda"],
                                pending=DraftQueue(), dirty=lambda: False)
        states = {"panel": True, "open_button": True, "filter": True, "search": True,
                  "filter_button": True, "unit_list": True, "source": True, "context": True,
                  "form_choice": False, "target": True, "needs": True, "save_button": False,
                  "prev_page": False, "next_page": False, "prev_unit": True, "next_unit": True}
        for name, enabled in states.items():
            ctrl = Mock()
            ctrl.IsEnabled.return_value = enabled
            setattr(frame, name, ctrl)
        frame.target.IsEditable.return_value = True
        desktop.MainFrame.update_controls(frame)
        for name in states:
            getattr(frame, name).Enable.assert_not_called()
        frame.target.SetEditable.assert_not_called()
        # Si cambia realmente el estado, sí debe modificarse el control.
        frame.target.IsEditable.return_value = False
        frame.save_button.IsEnabled.return_value = False
        frame.pending.stage(page.results[1], ["Dos, nuevo"], False, 0)
        desktop.MainFrame.update_controls(frame)
        frame.target.SetEditable.assert_called_once_with(True)
        frame.save_button.Enable.assert_called_once_with(True)


if __name__ == "__main__":
    unittest.main()
