using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Management.Automation;
using System.Security.Cryptography;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;

// Windows payload verification uses the installer host, even if Science Python is broken.
public sealed class SciencePayload : IDisposable
{
    private static readonly Regex UnsafePath = new Regex(
        @"[\\:*?""<>|\x00-\x1f]|(^|/)(\.{0,2}|[^/]*[. ]|(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\.[^/]*)?)(/|$)",
        RegexOptions.IgnoreCase | RegexOptions.CultureInvariant | RegexOptions.Compiled);
    private static readonly Regex Digest = new Regex(@"\A[0-9a-f]{64}\z", RegexOptions.Compiled);
    private static readonly Regex GeneratedSpyder = new Regex(
        @"\A(Menu/spyder-menu\.json|Scripts/(gui-64\.exe|spyder-script\.py))\z",
        RegexOptions.IgnoreCase | RegexOptions.CultureInvariant | RegexOptions.Compiled);
    // This post-link script moves the recorded GUI launcher over spyder.exe.
    private const string SpyderMoveHook = "30a7571f05abc8733be0b4d1b64bdd3fc652be4b53e004234772df1926ef1895";
    private const string PixbufCache = "Library/lib/gdk-pixbuf-2.0/2.10.0/loaders.cache";
    private static readonly HashSet<string> PathTypes = new HashSet<string>(StringComparer.Ordinal)
    {
        "hardlink", "softlink", "directory", "pyc_file", "unix_python_entry_point",
        "windows_python_entry_point_script", "windows_python_entry_point_exe"
    };

    private readonly string prefix;
    private readonly string[] prefixChain;
    private readonly ThreadLocal<SHA256> hashers = new ThreadLocal<SHA256>(SHA256.Create, true);
    private readonly ParallelOptions parallel;
    private IList entries;
    private int index;
    private string package;
    private HashSet<string> installed;
    private HashSet<string> seen;
    private Dictionary<string, string> aliases;
    private string spyderLauncher;

    private struct ReadRequest
    {
        public readonly string Path;
        public readonly string Expected;
        public readonly string Alternate;

        public ReadRequest(string path, string expected, string alternate = null)
        {
            Path = path;
            Expected = expected;
            Alternate = alternate;
        }
    }

    private struct ReadResult
    {
        public readonly bool Hashed;
        public readonly bool Differs;
        public readonly long Length;

        public ReadResult(bool hashed, bool differs, long length)
        {
            Hashed = hashed;
            Differs = differs;
            Length = length;
        }
    }

    private static readonly ReadResult Unreadable = new ReadResult(false, true, 0);

    public long HashesRead { get; private set; }
    public long BytesRead { get; private set; }
    public long Unverified { get; private set; }
    public long GeneratedCaches { get; private set; }
    public long Differences { get; private set; }
    public int PackagesProcessed { get; private set; }
    public Dictionary<string, long> PackageDifferences { get; private set; }

    public SciencePayload(string prefix, int readers)
    {
        this.prefix = Path.GetFullPath(prefix);
        parallel = new ParallelOptions { MaxDegreeOfParallelism = readers };
        var chain = new Stack<string>();
        for (var dir = new DirectoryInfo(this.prefix); dir != null; dir = dir.Parent)
            chain.Push(dir.FullName);
        prefixChain = chain.ToArray();
        PackageDifferences = new Dictionary<string, long>(StringComparer.Ordinal);
    }

    private static object Base(object value)
    {
        var wrapped = value as PSObject;
        return wrapped == null || wrapped.BaseObject is PSCustomObject ? value : wrapped.BaseObject;
    }

    private static object Field(object value, string name)
    {
        if (value == null) return null;
        var dictionary = Base(value) as IDictionary;
        if (dictionary != null) return Base(dictionary[name]);
        var property = PSObject.AsPSObject(value).Properties[name];
        return property == null ? null : Base(property.Value);
    }

    private static bool Safe(string path)
    {
        return !String.IsNullOrEmpty(path) && !UnsafePath.IsMatch(path) &&
            !path.Equals("conda-meta", StringComparison.OrdinalIgnoreCase) &&
            !path.StartsWith("conda-meta/", StringComparison.OrdinalIgnoreCase);
    }

    private void Difference()
    {
        Differences++;
        long count;
        PackageDifferences.TryGetValue(package, out count);
        PackageDifferences[package] = count + 1;
    }

    private static object ExpectedDigest(object entry)
    {
        var installedHash = Field(entry, "sha256_in_prefix");
        var placeholder = Field(entry, "prefix_placeholder");
        var fallback = placeholder == null || String.Empty.Equals(placeholder) ? Field(entry, "sha256") : null;
        return installedHash == null || String.Empty.Equals(installedHash) ? fallback : installedHash;
    }

    public void BeginPackage(string name, object record)
    {
        package = name;
        index = 0;
        installed = null;
        spyderLauncher = null;
        seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var manifest = Field(record, "paths_data");
        entries = Field(manifest, "paths") as IList;
        if (entries == null)
        {
            if (manifest != null) Difference();
            var files = Field(record, "files") as IList;
            if (files == null) Unverified++;
            else foreach (var file in files)
            {
                var nameInPrefix = Base(file) as string;
                if (!Safe(nameInPrefix == null ? null : nameInPrefix.Replace('\\', '/'))) Difference();
                Unverified++;
            }
            return;
        }
        if (name == "spyder-base")
        {
            bool approved = false;
            string launcher = null;
            foreach (var entry in entries)
            {
                var path = Field(entry, "_path") as string;
                if (path == "Scripts/.spyder-base-post-link.bat")
                    approved = SpyderMoveHook.Equals(ExpectedDigest(entry));
                else if (path == "Scripts/gui-64.exe")
                    launcher = ExpectedDigest(entry) as string;
            }
            if (approved && launcher != null && Digest.IsMatch(launcher)) spyderLauncher = launcher;
        }
        if ((Field(record, "noarch") as string) != "python") return;
        var inventory = Field(record, "files") as IList;
        if (inventory == null) return;
        installed = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        aliases = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        foreach (var file in inventory)
        {
            var path = Base(file) as string;
            if (path != null) path = path.Replace('\\', '/');
            if (!Safe(path) || !installed.Add(path)) { Difference(); continue; }
            string alias = null;
            if (path.StartsWith("Lib/site-packages/", StringComparison.Ordinal))
                alias = "site-packages/" + path.Substring(18);
            else if (path.StartsWith("Scripts/", StringComparison.Ordinal))
                alias = "python-scripts/" + path.Substring(8);
            if (alias != null) aliases[alias] = aliases.ContainsKey(alias) ? null : path;
        }
    }

    // A small bounded batch gives the console a chance to publish counters and
    // handle cancellation even during a package with many thousands of files.
    public bool ScanBatch(int size)
    {
        if (entries != null)
        {
            int limit = Math.Min(entries.Count, index + size);
            var files = new List<ReadRequest>(limit - index);
            while (index < limit) Inspect(entries[index++], files);
            if (files.Count > 0)
            {
                var results = new ReadResult[files.Count];
                if (parallel.MaxDegreeOfParallelism == 1 || files.Count == 1)
                    for (int i = 0; i < files.Count; i++) results[i] = Read(files[i]);
                else Parallel.For(0, files.Count, parallel, i => results[i] = Read(files[i]));
                foreach (var result in results)
                {
                    if (result.Hashed)
                    {
                        HashesRead++;
                        BytesRead += result.Length;
                    }
                    else if (!result.Differs)
                    {
                        GeneratedCaches++;
                        Unverified++;
                    }
                    if (result.Differs) Difference();
                }
            }
            if (index < entries.Count) return false;
        }
        PackagesProcessed++;
        return true;
    }

    private void Inspect(object entry, List<ReadRequest> files)
    {
        var path = Field(entry, "_path") as string;
        var kind = Field(entry, "path_type") as string;
        if (!Safe(path) || !PathTypes.Contains(kind) || !seen.Add(path))
        {
            Difference();
            return;
        }
        if (kind != "hardlink" || path.EndsWith(".pyc", StringComparison.OrdinalIgnoreCase) ||
            path.EndsWith(".pyo", StringComparison.OrdinalIgnoreCase) ||
            (package == "spyder-base" && GeneratedSpyder.IsMatch(path)))
        {
            Unverified++;
            return;
        }
        if (installed != null && !installed.Contains(path))
        {
            if (!aliases.TryGetValue(path, out path) || path == null) { Difference(); return; }
        }
        if (package == "gdk-pixbuf" && path == PixbufCache)
        {
            // Post-link generates this data file for the installed prefix.
            files.Add(new ReadRequest(path, null));
            return;
        }
        var expected = ExpectedDigest(entry);
        if (expected == null || String.Empty.Equals(expected))
        {
            Unverified++;
            return;
        }
        if (!(expected is string) || !Digest.IsMatch((string)expected))
        {
            Difference();
            return;
        }
        files.Add(new ReadRequest(path, (string)expected, path == "Scripts/spyder.exe" ? spyderLauncher : null));
    }

    private ReadResult Read(ReadRequest expected)
    {
        try
        {
            string current = prefix;
            foreach (var parent in prefixChain) RequireDirectory(parent);
            string[] parts = expected.Path.Split('/');
            for (int i = 0; i < parts.Length - 1; i++)
            {
                current = Path.Combine(current, parts[i]);
                RequireDirectory(current);
            }
            string file = Path.Combine(current, parts[parts.Length - 1]);
            if ((File.GetAttributes(file) & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != 0)
                throw new IOException("Expected a regular payload file.");
            if (expected.Expected == null) return new ReadResult(false, false, 0);
            using (var stream = new FileStream(file, FileMode.Open, FileAccess.Read, FileShare.Read, 65536,
                                               FileOptions.SequentialScan))
            {
                var observed = BitConverter.ToString(hashers.Value.ComputeHash(stream)).Replace("-", "");
                var differs = !String.Equals(observed, expected.Expected, StringComparison.OrdinalIgnoreCase) &&
                              !String.Equals(observed, expected.Alternate, StringComparison.OrdinalIgnoreCase);
                return new ReadResult(true, differs, stream.Position);
            }
        }
        catch (IOException) { return Unreadable; }
        catch (UnauthorizedAccessException) { return Unreadable; }
        catch (ArgumentException) { return Unreadable; }
        catch (NotSupportedException) { return Unreadable; }
    }

    private static void RequireDirectory(string path)
    {
        if ((File.GetAttributes(path) & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != FileAttributes.Directory)
            throw new IOException("Expected a plain payload directory.");
    }

    public void Dispose()
    {
        foreach (var sha in hashers.Values) sha.Dispose();
        hashers.Dispose();
    }
}
