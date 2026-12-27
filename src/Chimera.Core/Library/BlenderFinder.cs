using System.Diagnostics;
using Microsoft.Win32;

namespace Chimera.Core.Library;

/// <summary>Finds Blender where it is usually installed.</summary>
public static class BlenderFinder
{
    /// <summary>The path of the newest blender.exe, or null.</summary>
    public static string? Find() => Newest(All());

    /// <summary>Every blender.exe, from blender.org and from Steam.</summary>
    public static IEnumerable<string> All()
    {
        var own = In(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Blender Foundation"));
        return Registry.GetValue(@"HKEY_CURRENT_USER\Software\Valve\Steam", "SteamPath", null) is not string steam ? own
            : own.Append(Path.GetFullPath(Path.Combine(steam, "steamapps", "common", "Blender", "blender.exe"))).Where(File.Exists);
    }

    /// <summary>In a folder with one for each version, such as "Blender 5.2".</summary>
    public static IEnumerable<string> In(string folder) => !Directory.Exists(folder) ? []
        : Directory.EnumerateDirectories(folder).Select(d => Path.Combine(d, "blender.exe")).Where(File.Exists);

    public static string? Newest(IEnumerable<string> all) => all.OrderByDescending(VersionOf).FirstOrDefault();

    /// <summary>As the program itself says, or else by the name of its folder.</summary>
    public static Version VersionOf(string blender)
    {
        var said = FileVersionInfo.GetVersionInfo(blender);
        return said.FileMajorPart > 0 ? new(said.FileMajorPart, said.FileMinorPart)
            : Version.TryParse(Path.GetFileName(Path.GetDirectoryName(blender))?.Split(' ')[^1], out var named) ? named : new(0, 0);
    }
}
