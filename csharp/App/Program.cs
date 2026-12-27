namespace TifloLate;
internal static class Program
{
    [STAThread]
    private static int Main(string[] args)
    {
        if (args.SequenceEqual(new[] { "--smoke-test" }))
        {
            try
            {
                ApplicationConfiguration.Initialize();
                using var form = new MainForm();
                form.SmokeTest();
                return 0;
            }
            catch (Exception e)
            {
                File.WriteAllText(Path.Combine(Path.GetTempPath(), "TifloLate-smoke-test.log"), e.ToString());
                Console.Error.WriteLine(e);
                return 1;
            }
        }
        ApplicationConfiguration.Initialize();
        using var main = new MainForm();
        Application.Run(main);
        return 0;
    }
}
