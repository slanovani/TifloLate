using System.Diagnostics;
using TifloLate.Core;
namespace TifloLate.Updater;
internal static class Program
{
    [STAThread]
    private static void Main(string[] args)
    {
        try
        {
            if (args.Length != 5 || !int.TryParse(args[2], out int pid) || pid <= 0)
                throw new UpdateError("El actualizador debe iniciarse desde TifloLate.");
            var install = Path.GetFullPath(args[0]); var work = Path.GetFullPath(args[1]);
            if (!string.Equals(Path.GetDirectoryName(install), Path.GetDirectoryName(work), StringComparison.OrdinalIgnoreCase) ||
                !Path.GetFileName(work).StartsWith(".tiflolate-update-", StringComparison.Ordinal) || Updates.IsReparse(work))
                throw new UpdateError("La carpeta de preparación no es válida.");
            try { using var process = Process.GetProcessById(pid); if (!process.WaitForExit(60000)) throw new UpdateError("TifloLate no terminó a tiempo."); }
            catch (ArgumentException) { }
            var backup = Updates.ReplaceInstall(install, Path.Combine(work, "package", "TifloLate"), args[3], args[4]);
            MessageBox.Show($"Se instaló TifloLate {args[4].TrimStart('v')}. La copia anterior se conservó en {backup}.", "Actualización de TifloLate", MessageBoxButtons.OK, MessageBoxIcon.Information);
        }
        catch (Exception e)
        {
            MessageBox.Show("No se pudo completar la actualización. Si TifloLate no abre, busca la carpeta de respaldo junto a su carpeta original. Detalle: " + (e is UpdateError ? e.Message : e.GetType().Name), "Actualización de TifloLate", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}
