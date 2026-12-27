using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json.Nodes;

namespace TifloLate.Core;
public sealed record SavedSession(string Server, string Token)
{
    public override string ToString() => "Sesión protegida de Weblate";
}
public sealed class SessionStoreError(string message) : Exception(message);
public sealed class SessionStore
{
    // Compartir los mismos formatos y ubicaciones de la versión Python.
    public const string Target = "TifloLate:Weblate:sesion-v1";
    private readonly string directory, credentialTarget;
    public SessionStore(string? directory = null, string? credentialTarget = null)
    { this.directory = directory ?? BuildInfo.ConfigDirectory; this.credentialTarget = credentialTarget ?? Target; }
    private string BackupPath => Path.Combine(directory, "session.dpapi");
    public static string Serialize(SavedSession session) => new JsonObject { ["server"] = session.Server, ["token"] = session.Token }.ToJsonString();
    public static SavedSession Deserialize(string text)
    {
        try
        {
            var n = JsonNode.Parse(text);
            var server = n.Text("server"); var token = n.Text("token");
            if (server.Length == 0 || token.Length == 0) throw new FormatException();
            return new(server, token);
        }
        catch { throw new SessionStoreError("La sesión recordada no es válida. Olvídala y vuelve a conectarte."); }
    }
    private static string Diagnostic(Exception ex) => ex is Win32Exception e ? $"código {e.NativeErrorCode}" : ex.GetType().Name;
    public SavedSession? Load() => LoadBackup() ?? LoadCredential();
    private SavedSession? LoadBackup()
    {
        try
        {
            if (!File.Exists(BackupPath)) return null;
            if (new FileInfo(BackupPath).Length > 1024 * 1024) throw new IOException();
            return Deserialize(Encoding.UTF8.GetString(Crypt(File.ReadAllBytes(BackupPath), false)));
        }
        catch (Exception ex) { throw new SessionStoreError("No se pudo recuperar la sesión cifrada con DPAPI (" + Diagnostic(ex) + ")."); }
    }
    private void SaveBackup(SavedSession session)
    {
        string? tmp = null;
        try
        {
            Directory.CreateDirectory(directory); tmp = Path.Combine(directory, $"session-{Guid.NewGuid():N}.tmp");
            var cipher = Crypt(Encoding.UTF8.GetBytes(Serialize(session)), true);
            using (var f = new FileStream(tmp, FileMode.CreateNew, FileAccess.Write)) { f.Write(cipher); f.Flush(true); }
            File.Move(tmp, BackupPath, true);
            if (LoadBackup() != session) throw new IOException();
        }
        catch (Exception ex) { throw new SessionStoreError("No se pudo recordar la sesión con DPAPI (" + Diagnostic(ex) + ")."); }
        finally { if (tmp != null) try { File.Delete(tmp); } catch { } }
    }
    private SavedSession? LoadCredential()
    {
        if (!CredRead(credentialTarget, 1, 0, out IntPtr ptr))
        {
            int error = Marshal.GetLastWin32Error();
            if (error == 1168) return null;
            throw new SessionStoreError($"No se pudo leer WinCred (código {error}).");
        }
        try
        {
            var c = Marshal.PtrToStructure<Credential>(ptr);
            if (c.CredentialBlobSize is 0 or > 1048576) throw new SessionStoreError("La credencial no es válida.");
            byte[] bytes = new byte[c.CredentialBlobSize]; Marshal.Copy(c.CredentialBlob, bytes, 0, bytes.Length);
            try
            {
                try { return Deserialize(Encoding.Unicode.GetString(bytes).TrimEnd('\0')); }
                catch (SessionStoreError) { return Deserialize(Encoding.UTF8.GetString(bytes).TrimEnd('\0')); }
            }
            finally { System.Security.Cryptography.CryptographicOperations.ZeroMemory(bytes); }
        }
        finally { CredFree(ptr); }
    }
    private void SaveCredential(SavedSession session)
    {
        var bytes = Encoding.Unicode.GetBytes(Serialize(session));
        var ptr = Marshal.AllocHGlobal(bytes.Length);
        try
        {
            Marshal.Copy(bytes, 0, ptr, bytes.Length);
            var c = new Credential { Type = 1, TargetName = credentialTarget, Comment = "Sesion recordada de Weblate", UserName = "TifloLate",
                CredentialBlobSize = (uint)bytes.Length, CredentialBlob = ptr, Persist = 2 };
            if (!CredWrite(ref c, 0)) throw new Win32Exception(Marshal.GetLastWin32Error());
        }
        finally { System.Security.Cryptography.CryptographicOperations.ZeroMemory(bytes); Marshal.Copy(bytes, 0, ptr, bytes.Length); Marshal.FreeHGlobal(ptr); }
    }
    public void Save(SavedSession session)
    {
        try
        {
            SaveCredential(session);
            if (LoadCredential() != session) throw new IOException();
            try { if (File.Exists(BackupPath)) File.Delete(BackupPath); } catch { SaveBackup(session); }
        }
        catch (Exception primary)
        {
            try { SaveBackup(session); }
            catch (SessionStoreError fallback) { throw new SessionStoreError($"No se pudo recordar la sesión. WinCred: {Diagnostic(primary)}. {fallback.Message}"); }
        }
    }
    public void Forget()
    {
        var errors = new List<string>();
        try { if (File.Exists(BackupPath)) File.Delete(BackupPath); } catch (Exception e) { errors.Add("DPAPI: " + Diagnostic(e)); }
        try { if (!CredDelete(credentialTarget, 1, 0) && Marshal.GetLastWin32Error() != 1168) throw new Win32Exception(Marshal.GetLastWin32Error()); }
        catch (Exception e) { errors.Add("WinCred: " + Diagnostic(e)); }
        if (errors.Count > 0) throw new SessionStoreError("No se pudo eliminar completamente la sesión recordada. " + string.Join("; ", errors));
    }
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct Credential
    {
        public uint Flags, Type;
        public string TargetName, Comment;
        public long LastWritten;
        public uint CredentialBlobSize;
        public IntPtr CredentialBlob;
        public uint Persist, AttributeCount;
        public IntPtr Attributes;
        public string? TargetAlias;
        public string UserName;
    }
    [DllImport("advapi32.dll", EntryPoint = "CredReadW", SetLastError = true, CharSet = CharSet.Unicode)]
    [return: MarshalAs(UnmanagedType.Bool)] private static extern bool CredRead(string target, uint type, uint flags, out IntPtr cred);
    [DllImport("advapi32.dll", EntryPoint = "CredWriteW", SetLastError = true, CharSet = CharSet.Unicode)]
    [return: MarshalAs(UnmanagedType.Bool)] private static extern bool CredWrite(ref Credential cred, uint flags);
    [DllImport("advapi32.dll", EntryPoint = "CredDeleteW", SetLastError = true, CharSet = CharSet.Unicode)]
    [return: MarshalAs(UnmanagedType.Bool)] private static extern bool CredDelete(string target, uint type, uint flags);
    [DllImport("advapi32.dll")] private static extern void CredFree(IntPtr ptr);
    [StructLayout(LayoutKind.Sequential)] private struct Blob { public int Size; public IntPtr Data; }
    [DllImport("crypt32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    [return: MarshalAs(UnmanagedType.Bool)] private static extern bool CryptProtectData(ref Blob input, string description, IntPtr entropy, IntPtr reserved, IntPtr prompt, int flags, out Blob output);
    [DllImport("crypt32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)] private static extern bool CryptUnprotectData(ref Blob input, IntPtr description, IntPtr entropy, IntPtr reserved, IntPtr prompt, int flags, out Blob output);
    [DllImport("kernel32.dll")] private static extern IntPtr LocalFree(IntPtr ptr);
    private static byte[] Crypt(byte[] bytes, bool protect)
    {
        var input = new Blob { Size = bytes.Length, Data = Marshal.AllocHGlobal(bytes.Length) }; Blob output = default;
        try
        {
            Marshal.Copy(bytes, 0, input.Data, bytes.Length);
            bool ok = protect ? CryptProtectData(ref input, "TifloLate Weblate", IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, 1, out output)
                : CryptUnprotectData(ref input, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, 1, out output);
            if (!ok) throw new Win32Exception(Marshal.GetLastWin32Error());
            var result = new byte[output.Size]; Marshal.Copy(output.Data, result, 0, result.Length); return result;
        }
        finally
        {
            System.Security.Cryptography.CryptographicOperations.ZeroMemory(bytes);
            Marshal.Copy(bytes, 0, input.Data, bytes.Length); Marshal.FreeHGlobal(input.Data);
            if (output.Data != IntPtr.Zero) { if (!protect && output.Size > 0) Marshal.Copy(new byte[output.Size], 0, output.Data, output.Size); LocalFree(output.Data); }
        }
    }
}
