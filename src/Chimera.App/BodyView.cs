using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Media3D;
using Chimera.Core.Animation;
using Chimera.Core.Hybrids;
using Chimera.Core.Painting;
using HelixToolkit.SharpDX.Core;
using HelixToolkit.Wpf.SharpDX;
using SharpDX;
using SharpDX.Direct3D11;
using SharpDX.DXGI;
using Camera = HelixToolkit.Wpf.SharpDX.PerspectiveCamera;
using Color = System.Windows.Media.Color;

namespace Chimera.App;

/// <summary>The 3D view. Drag to turn, drag with the right button to move, roll the wheel to come closer.</summary>
public sealed class BodyView : Grid
{
    public static readonly DependencyProperty ShownProperty = DependencyProperty.Register(nameof(Shown), typeof(ShownHybrid), typeof(BodyView),
        new(null, (view, change) => ((BodyView)view).Show((ShownHybrid?)change.OldValue)));
    public static readonly DependencyProperty PlayingProperty = DependencyProperty.Register(nameof(Playing), typeof(PlayedClip), typeof(BodyView),
        new(null, (view, _) => ((BodyView)view).Move()));
    public static readonly DependencyProperty IsPausedProperty = DependencyProperty.Register(nameof(IsPaused), typeof(bool), typeof(BodyView),
        new(false, (view, _) => ((BodyView)view).Move()));

    static readonly (Vector3D Direction, Color Colour)[] Lights =
    [
        (new(-0.6, 0.7, -0.9), Color.FromRgb(255, 246, 232)),       // the sun, from the front and above
        (new(-0.7, -0.8, 0.1), Color.FromRgb(104, 116, 134)),
        (new(1, 0.1, -0.2), Color.FromRgb(74, 82, 96)),
        (new(-0.2, 0.2, 1), Color.FromRgb(44, 44, 50)),
    ];

    static readonly Color Ground = Color.FromRgb(0x13, 0x14, 0x16);        // as in Theme.xaml

    readonly Viewport3DX? viewport;
    readonly Camera camera = new() { FieldOfView = 35, UpDirection = new(0, 0, 1) };
    readonly GroupModel3D body = new();
    readonly List<(PhongMaterial Material, byte[]? Skin, string? From)> skins = [];
    readonly Dictionary<(int Source, string Material), (PhongMaterial Material, byte[] Colours, string? Cards)> coats = [];
    readonly PhongMaterial plain = NewMaterial();
    readonly Player player = new();
    TimeSpan? lastFrame;
    bool isMoving;

    public BodyView()
    {
        Background = Brushes.Transparent;
        try
        {
            var effects = new DefaultEffectsManager();
            MeshShader.UseIn(effects);
            viewport = new()
            {
                EffectsManager = effects, Camera = camera, ModelUpDirection = new(0, 0, 1), BackgroundColor = Ground,
                MSAA = MSAALevel.Four, ShowViewCube = false, ShowCoordinateSystem = false, IsInertiaEnabled = false, ZoomExtentsWhenLoaded = false,
                CameraRotationMode = CameraRotationMode.Turntable, Focusable = false,
            };
            viewport.InputBindings.Clear();
            viewport.InputBindings.Add(new MouseBinding(ViewportCommands.Rotate, new MouseGesture(MouseAction.LeftClick)));
            viewport.InputBindings.Add(new MouseBinding(ViewportCommands.Pan, new MouseGesture(MouseAction.RightClick)));
            viewport.RenderExceptionOccurred += (_, e) =>
            {
                e.Handled = true;
                Dispatcher.BeginInvoke(ShowProblem);
            };
            foreach (var (direction, colour) in Lights) viewport.Items.Add(new DirectionalLight3D { Direction = direction, Color = colour });
            viewport.Items.Add(body);
            Children.Add(viewport);
            Loaded += (_, _) => ResetView();
            Unloaded += (_, _) => Rest();
        }
        catch (Exception e) when (e is SharpDXException or DllNotFoundException or InvalidOperationException or NotSupportedException)
        {
            viewport = null;
            ShowProblem();
        }
    }

    public ShownHybrid? Shown
    {
        get => (ShownHybrid?)GetValue(ShownProperty);
        set => SetValue(ShownProperty, value);
    }

    /// <summary>What the hybrid does; null for its default pose.</summary>
    public PlayedClip? Playing
    {
        get => (PlayedClip?)GetValue(PlayingProperty);
        set => SetValue(PlayingProperty, value);
    }

    public bool IsPaused
    {
        get => (bool)GetValue(IsPausedProperty);
        set => SetValue(IsPausedProperty, value);
    }

    void ShowProblem()
    {
        Children.Clear();
        Children.Add(new TextBlock
        {
            Text = "The 3D view needs graphics with DirectX 11. Everything else still works.", TextWrapping = TextWrapping.Wrap, MaxWidth = 320,
            TextAlignment = TextAlignment.Center, HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center,
        });
    }

    void Show(ShownHybrid? before)
    {
        if (viewport is null) return;
        DressUp();
        if (Shown?.Pieces != before?.Pieces)
        {
            body.Children.Clear();
            foreach (var piece in Shown?.Pieces ?? [])
                body.Children.Add(new BoneSkinMeshGeometryModel3D { Geometry = piece.Geometry, Material = MaterialOf(piece), CullMode = CullMode.None });
            player.Show(Shown?.Hybrid.Body.Skeleton);
            Move();
        }
        if (Shown?.Look.Body != before?.Look.Body) ResetView();
    }

    PhongMaterial MaterialOf(ShownPiece piece) => piece.Source is { } source ? skins[source].Material
        : piece.Coat.Material is not null && coats.TryGetValue(piece.Coat, out var coat) ? coat.Material : plain;

    /// <summary>Draws a new picture for every frame of the screen, until nothing moves any more.</summary>
    void Move()
    {
        if (viewport is null) return;
        player.Play(Playing);
        player.IsPaused = IsPaused;
        if (isMoving) return;
        (isMoving, lastFrame) = (true, null);
        CompositionTarget.Rendering += OnFrame;
    }

    void Rest()
    {
        if (isMoving) CompositionTarget.Rendering -= OnFrame;
        isMoving = false;
    }

    void OnFrame(object? sender, EventArgs e)
    {
        var now = ((RenderingEventArgs)e).RenderingTime;
        if (now == lastFrame) return;                   // the same frame can be announced twice
        var passed = lastFrame is null ? 0 : (now - lastFrame.Value).TotalSeconds;
        lastFrame = now;
        if (!player.Step((float)passed))
        {
            Rest();
            return;
        }
        var joints = MemoryMarshal.Cast<System.Numerics.Matrix4x4, SharpDX.Matrix>(player.Joints).ToArray();
        foreach (var piece in body.Children.OfType<BoneSkinMeshGeometryModel3D>()) piece.BoneMatrices = joints;
    }

    void DressUp()
    {
        if (Shown is not { } shown) return;
        if (skins.Count > shown.Skins.Count) skins.RemoveRange(shown.Skins.Count, skins.Count - shown.Skins.Count);
        foreach (var gone in coats.Keys.Except(shown.Coats.Keys).ToList()) coats.Remove(gone);
        plain.DiffuseColor = Colour(shown.Plain);
        for (var i = 0; i < shown.Skins.Count; i++)
        {
            if (skins.Count == i) skins.Add((NewMaterial(), null, null));
            var ((material, skin, from), source) = (skins[i], shown.Hybrid.Sources[i]);
            if (shown.Skins[i] != skin || from is null)
            {
                material.DiffuseMap = shown.Skins[i] is { } pixels ? Texture(source.Skin!, pixels) : null;
                material.DiffuseColor = material.DiffuseMap is null ? Colour(shown.Plain) : Color4.White;
            }
            if (source.Entry.ModelId != from) material.NormalMap = source.NormalMap is { } file ? new TextureModel(new MemoryStream(File.ReadAllBytes(file))) : null;
            skins[i] = (material, shown.Skins[i], source.Entry.ModelId);
        }
        foreach (var (key, pixels) in shown.Coats)
        {
            var (material, before, cards) = coats.GetValueOrDefault(key, (NewMaterial(), [], null));
            var coat = shown.Hybrid.Sources[key.Source].Coats[key.Material];
            if (pixels != before) material.DiffuseMap = Texture(coat.Colour, pixels);
            if (coat.Cards != cards) material.DiffuseAlphaMap = coat.Cards is { } file && SkinImages.LoadPicture(file) is { } picture ? Texture(picture, picture.Diffuse) : null;
            coats[key] = (material, pixels, coat.Cards);
        }
    }

    /// <summary>Puts the whole animal in view, from its front and a little above.</summary>
    public void ResetView()
    {
        Vector3[] points = [.. (Shown?.Pieces ?? []).SelectMany(p => p.Geometry.Positions)];
        if (points.Length == 0 || ActualHeight < 1) return;
        var (low, high) = (points.Aggregate(Vector3.Min), points.Aggregate(Vector3.Max));
        var centre = (low + high) / 2;
        var ahead = Vector3.Normalize(new(-1, 0.75f, -0.18f));
        var right = Vector3.Normalize(Vector3.Cross(ahead, Vector3.UnitZ));
        var up = Vector3.Cross(right, ahead);
        var across = MathF.Tan((float)camera.FieldOfView / 2 * MathF.PI / 180) * 0.86f;
        var tall = across * (float)(ActualHeight / ActualWidth);
        var away = points.Max(p => MathF.Max(MathF.Abs(Vector3.Dot(p - centre, right)) / across, MathF.Abs(Vector3.Dot(p - centre, up)) / tall) - Vector3.Dot(p - centre, ahead));
        var look = ahead * away;
        (camera.Position, camera.LookDirection, camera.UpDirection) = ((centre - look).ToPoint3D(), look.ToVector3D(), new(0, 0, 1));
        (camera.NearPlaneDistance, camera.FarPlaneDistance) = (away / 200, away * 100);
    }

    static TextureModel Texture(SkinImages size, byte[] pixels) => new(pixels, Format.B8G8R8A8_UNorm, size.Width, size.Height);

    static Color4 Colour(Rgb c) => new(c.R / 255f, c.G / 255f, c.B / 255f, 1);

    static PhongMaterial NewMaterial() => new() { AmbientColor = Color4.Black, DiffuseColor = Color4.White, SpecularColor = new(0.08f, 0.08f, 0.08f, 1), SpecularShininess = 20 };
}
