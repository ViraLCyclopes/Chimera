using System.Text.Json;
using System.Text.Json.Nodes;

namespace Chimera.Core.Library;

/// <summary>The program that reads the game's files: a Python and the script it runs.</summary>
public sealed record ReaderProgram(string Python, string Script);

/// <summary>Where things are on this PC. core/places.py reads the same settings.</summary>
public static class Places
{
    /// <summary>For the settings and the imported dinosaurs. CHIMERA_DATA moves it.</summary>
    public static readonly string Data = Environment.GetEnvironmentVariable("CHIMERA_DATA") is { Length: > 0 } set ? set
        : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Chimera");
    static readonly string SettingsFile = Path.Combine(Data, "settings.json");

    /// <summary>Chimera's own folder: the one with chimera.py.</summary>
    public static readonly string Home = FindHome(AppContext.BaseDirectory);

    public static string Library => Setting("library") ?? Path.Combine(Data, "models");

    /// <summary>The finished program brings its own Python; without one, the PC's is used.</summary>
    public static ReaderProgram Reader
    {
        get
        {
            var own = Path.Combine(Home, "python", "python.exe");
            return new(File.Exists(own) ? own : "python", Path.Combine(Home, "import_dinosaurs.py"));
        }
    }

    public static string ExportScript => Path.Combine(Home, "chimera.py");

    /// <summary>Where animations are kept once they were read from the game.</summary>
    public static string Animations => Path.Combine(Data, "animations");
    public static ReaderProgram AnimationReader => Reader with { Script = Path.Combine(Home, "read_animations.py") };

    /// <summary>The part of cobra-tools that unpacks an animation.</summary>
    public static string Decoder => Path.Combine(Setting("cobra") ?? Path.Combine(Home, "cobra-tools"), "bin", "jwe3_acl_decode.exe");

    /// <summary>A setting: game, blender, cobra, library or originals. An environment variable such as CHIMERA_GAME goes first.</summary>
    public static string? Setting(string name) => Environment.GetEnvironmentVariable("CHIMERA_" + name.ToUpperInvariant()) is { Length: > 0 } set ? set : (string?)Read()[name];

    public static void Set(string name, string? value)
    {
        var all = Read();
        all[name] = value;
        Directory.CreateDirectory(Data);
        File.WriteAllText(SettingsFile, all.ToJsonString(new JsonSerializerOptions { WriteIndented = true }));
    }

    static JsonObject Read()
    {
        try
        {
            return JsonNode.Parse(File.ReadAllText(SettingsFile)) as JsonObject ?? [];
        }
        catch (Exception e) when (e is IOException or JsonException)
        {
            return [];
        }
    }

    static string FindHome(string? folder)
    {
        for (var at = folder; at is not null; at = Path.GetDirectoryName(at))
            if (File.Exists(Path.Combine(at, "chimera.py"))) return at;
        return folder!;
    }
}
