using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Windows.Forms.Automation;
namespace TifloLate;
internal static class ReaderFeedback
{
    // Primero el puente de JAWS si ya está en ejecución; si no, un único aviso UIA.
    // No se reproduce voz propia y no se llama para cada flecha de la lista.
    public static bool Speak(Control control, string message)
    {
        object? jaws = null;
        try
        {
            var running = Process.GetProcessesByName("jfw");
            try
            {
                if (running.Length > 0 && Type.GetTypeFromProgID("FreedomSci.JawsApi") is Type type)
                {
                    jaws = Activator.CreateInstance(type);
                    if (jaws != null)
                    {
                        dynamic api = jaws;
                        var result = api.SayString(message, false);
                        if (result is not bool b || b) return true;
                    }
                }
            }
            finally { foreach (var p in running) p.Dispose(); }
        }
        catch { }
        finally { if (jaws != null && Marshal.IsComObject(jaws)) try { Marshal.FinalReleaseComObject(jaws); } catch { } }
        try
        {
            return control.AccessibilityObject.RaiseAutomationNotification(AutomationNotificationKind.Other,
                AutomationNotificationProcessing.ImportantMostRecent, message);
        }
        catch { return false; }
    }
}
