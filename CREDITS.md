# Credits

Chimera is a program of its own, and free software under the GNU General Public License, version 3 (see LICENSE). It comes with its whole source.

- **Joining parts:** the code in `src/Chimera.Core` that cuts, sizes, joins, colours and animates was newly written in December 2026, based on that of Hybrid Lab 1.1.0 (GPL-3.0).
- **Reading the game's files:** cobra-tools by OpenNaja and contributors (GPL-3.0), in a changed version, in `cobra-tools/`. It brings meshoptimizer
  (MIT) and texconv by Microsoft (MIT).
- **Unpacking animations:** `cobra-tools/bin/jwe3_acl_decode.exe`, made with the Animation Compression Library and Realtime Math by Nicholas Frechette
  and contributors (MIT). Its source and their licences are in `source/tools/decoder/`.
- **Window:** .NET (MIT), HelixToolkit (MIT), SharpDX (MIT), CommunityToolkit.Mvvm (MIT), Cyotek.Drawing.BitmapFont (MIT).
- **Exports:** Python (PSF licence, `python/LICENSE.txt`), NumPy (BSD), SciPy (BSD), imageio (BSD) and Pillow (MIT-CMU). Their licences are beside them in
  `python/Lib/site-packages`.

`cobra-tools/modules/formats/utils/oodle/oo2core_8_win64.dll` is the Oodle library by RAD Game Tools (Epic Games), as it comes with cobra-tools. It is
not free software, and the licence of Chimera does not cover it. If you delete it, Chimera uses the one in your game's folder.
