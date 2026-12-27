using System.Reflection;
namespace TifloLate.Core;
public static class BuildInfo
{
    public static readonly string Version = (typeof(BuildInfo).Assembly.GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion ?? "0.2.0-beta.1").Split('+')[0];
    public static string ConfigDirectory => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "TifloLate");
}
