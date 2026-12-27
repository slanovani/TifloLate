namespace TifloLate;
internal static class Program
{
    [STAThread]
    private static int Main(string[] args)
    {
        ApplicationConfiguration.Initialize();
        using var form = new MainForm();
        if (args.SequenceEqual(new[] { "--smoke-test" }))
        {
            try { form.SmokeTest(); return 0; } catch (Exception e) { Console.Error.WriteLine(e); return 1; }
        }
        Application.Run(form); return 0;
    }
}
