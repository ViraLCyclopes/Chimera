using System.Diagnostics;
using System.Text;

namespace Chimera.Core.Library;

/// <summary>Runs one of Chimera's Python programs to its end.</summary>
static class PythonProgram
{
    /// <exception cref="System.ComponentModel.Win32Exception">It didn't start.</exception>
    public static async Task<(bool Worked, string Said, string Problem)> Run(ReaderProgram program, IEnumerable<string> what, CancellationToken stop)
    {
        using var process = Process.Start(new ProcessStartInfo(program.Python, ["-I", "-X", "utf8", program.Script, .. what])
        {
            UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8,
        })!;
        try
        {
            var (said, problem) = (process.StandardOutput.ReadToEndAsync(stop), process.StandardError.ReadToEndAsync(stop));
            await process.WaitForExitAsync(stop);
            return (process.ExitCode == 0, await said, await problem);
        }
        finally
        {
            if (!process.HasExited)
            {
                process.Kill(entireProcessTree: true);
                process.WaitForExit(5000);
            }
        }
    }
}
