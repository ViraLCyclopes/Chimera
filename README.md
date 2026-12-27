# Chimera

Makes hybrids out of the dinosaurs of Jurassic World Evolution 3: a body, with the head, neck, legs or tail of others, in your own colours.
Then it turns them into real models for Blender, with one set of textures and scale layers for the game.

## Starting

You need Jurassic World Evolution 3 and [Blender](https://www.blender.org) 4.5 or newer. Everything else is in the folder.

1. Download the zip from [Releases](https://github.com/ViraLCyclopes/Chimera/releases). Unpack all of it into a folder of your own, not into `Program Files`, and start `Chimera.exe`.
2. Press **Import dinosaurs**, then **Import**. That takes a few minutes, once. The game's files are only read, never changed.
3. Choose a body on the left, then parts of other dinosaurs. The sliders change a part's size, length and thickness;
   you can also type the percentage, from 50 to 200.
4. Pick the colours on the right. Each sex has its own. Without a tick at **Show the pattern**, that sex has none, in the exports too.
5. Choose an animation in the bar under the hybrid to see how it moves. They are the ones its body has in the game. Exports have the default pose.
6. Press **Export**.

Hybrids are saved as `.hybrid.json`. Exports go to `Documents\Chimera\Exports`; the settings can change that. An existing folder is never overwritten.

## The exports

**On the game's rig** bends the hybrid to fit the body's own rig from the game. The rig itself is never changed. You get a `.blend` with the hybrid on
that rig, the preview beside it in grey and the game's own meshes hidden, plus pictures: three that compare it with the preview and one in a test pose.
`report.txt` says how much each part was resized and which bones took over from missing ones. Anything that deserves a second look, such as a neck
stretched seven times, is at the top of it.

**Exactly as shown** is the hybrid as you see it, in its default pose, with every dinosaur's own UVs and textures, as `.fbx` and `.blend`. Use this one
as a base to work from.

Both come in quads. The game only stores triangles, so the pairs are a good guess. A quad never crosses a UV seam or two dinosaurs, and its diagonal is
the original edge, so the surface is unchanged. The rings where two dinosaurs were joined stay triangles. UV seams are marked in the `.blend`.

**Combine the textures** makes a copy with one UV map, one skin material and one set of textures, in a new folder beside the export. It reads the
`.blend`, so changes you made there by hand are kept: use **Combine an earlier export** for that.

- `textures/`: 2048 colour, normal, roughness, pattern and blendweights, 1024 AO and warp, named after the body's skin. The colour has your colours; the
  dinosaurs' own are in `original colours/`, on the same map.
- UV islands are only moved and evenly resized. Mirrored halves stay on each other, and UVs outside the main square come back into it.
- The game allows 16 scale layers. `report.txt` says which ones stayed, which now look like another, and which were dropped; `layers.json` has the
  same with the settings each had on its own dinosaur. Mouths always keep a mouth layer; teeth and claws keep bone or nail.
- `layer files/`: the body's `.dinosaurmateriallayers` and the 16 layer `.fgm` files, rewritten so that every layer has the scale size and depth it had on
  its own dinosaur. They fit the size of the model they come with, so don't swap them between the two kinds of export. Also the body's own `.fgm` if it had
  room for fewer layers, and in `skins/` the body's skins, changed so that they leave the other dinosaurs' layers their own colours. The report says which
  files the body's archive doesn't have yet.
- Pattern maps are levels on a colour strip, so each part is brought to the level that means "plain" on the body.
- Feathers and quills stay a piece of their own, with their own material: the game draws them with another shader. Their pictures are in
  `textures/not skin`. The colour belongs on the first UV map and the cards, which cut out the single feathers, on the second (`UV1`). The `.blend` shows
  them that way. An `.fbx` can't, so there they are whole cards until you put the picture's opacity on the second UV map yourself.
- `compare_colour.png` (above before, below after) and `uv_map.png` are for checking.

## Getting it into the game

Chimera stops at the `.blend`, the textures and the layer files. The rest is done by hand, with Blender and
[cobra-tools](https://github.com/OpenNaja/cobra-tools):

1. Use the combined rig version. Put the hybrid into the collection of the body's finest mesh (`..._L0`) in place of the old one, and give its material
   the name the old one had. It already has the second UV map, the vertex colours and the properties that cobra-tools asks for.
2. Make the lower detail levels, `_L1` to `_L5`, for example with cobra-tools' automatic ones.
3. Export the `.ms2`.
4. Put it into a copy of the body's `.ovl`, with the textures and the layer files. Keep a backup of the original.

If you put a hybrid in the place of one of the game's own dinosaurs, Chimera can no longer read that dinosaur's original rig and textures there. Choose
the folder with your backup as **Original dinosaurs** in the settings, and it uses that instead.

## Without the window

    python\python.exe chimera.py preview "<hybrid.json>" [--sex female|male] [--out <folder>]
    python\python.exe chimera.py rig "<hybrid.json>" [--sex female|male] [--out <folder>]
    python\python.exe chimera.py combine "<folder of either export>" [--out <folder>]

## How it works

The zip has the whole source in `source/`, which is what this repository holds.

1. `src/Chimera.Core` joins the parts, paints the skins and reads and writes the hybrids, in C#. `src/Chimera.App` is the window.
2. `import_dinosaurs.py` and `core/gamefiles.py` take the models and textures out of the game's archives with cobra-tools.
3. `core/bend.py` moves each exchanged part's joints onto the rig's joints and carries the skin along. The joins stay put.
4. `core/pack.py` lays out the new UV map, `core/atlas.py` moves the pixels and evens out the joins, `core/layers.py` picks the 16 layers, and
   `core/combine.py` puts it together. `core/swatches.json` describes the game's scale patterns; `tools/measure_swatches.py` makes it again if an
   update of the game adds some.
5. `read_animations.py` takes a body's animations out of the game, cobra-tools unpacks them, and `src/Chimera.Core/Animation` moves the hybrid's joints.
   `core/coats.py` makes the pictures for feathers.
6. `blender/` builds the files and the pictures in a Blender without a window.

To build it you need the .NET 10 SDK, Python 3.11 with numpy, scipy and Pillow, and cobra-tools (the `cobra-tools/` folder from the zip will do; set `CHIMERA_COBRA` to it).

- `dotnet run --project src/Chimera.App -c Release` starts it.
- `dotnet run --project tests/Chimera.Core.Tests -c Release` and `python -m pytest` run the tests. They need the game, Blender and imported dinosaurs.
- `tools/decoder/` has the source of the program that unpacks animations. It needs a C++ 17 compiler and
  [ACL](https://github.com/nfrechette/acl) with its `includes` and `external/rtm/includes` folders.
- `python tools/release.py` makes the zip, and `python tools/release.py --try` tries it in an empty place.

Settings and imported dinosaurs are in `%LOCALAPPDATA%\Chimera`. An environment variable goes before a setting: `CHIMERA_GAME`, `CHIMERA_BLENDER`,
`CHIMERA_EXPORTS`, `CHIMERA_ORIGINALS`, `CHIMERA_LIBRARY`, `CHIMERA_COBRA`, and `CHIMERA_DATA` for that folder itself.

## Licence

GPL-3.0, see `LICENSE` and `CREDITS.md`. Chimera is not made or supported by Frontier Developments.
