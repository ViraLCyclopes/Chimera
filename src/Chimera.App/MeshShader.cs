using HelixToolkit.SharpDX.Core;
using HelixToolkit.SharpDX.Core.Shaders;
using SharpDX.D3DCompiler;

namespace Chimera.App;

/// <summary>Puts Mesh.hlsl in the place of Helix Toolkit's own way to colour a model, which knows no feathers.</summary>
static class MeshShader
{
    static readonly Lazy<byte[]> Compiled = new(() =>
    {
        using var source = new StreamReader(typeof(MeshShader).Assembly.GetManifestResourceStream("Mesh.hlsl")!);
        using var made = ShaderBytecode.Compile(source.ReadToEnd(), "main", "ps_5_0", ShaderFlags.OptimizationLevel3);
        return made.Bytecode?.Data ?? throw new InvalidOperationException(made.Message);
    });

    /// <summary>Before anything is drawn.</summary>
    public static void UseIn(IEffectsManager effects) => effects.GetTechnique(DefaultRenderTechniqueNames.Mesh).GetPass(DefaultPassNames.Default)
        .SetShader(effects.ShaderManager.RegisterShader(new("Chimera", ShaderStage.Pixel, new ShaderReflector(), Compiled.Value)));
}
