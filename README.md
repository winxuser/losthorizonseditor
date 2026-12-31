# Lost Horizons Studio

**A Pokémon disassembly editing toolkit for Generation I and the 1997 Space World prototype.**

![Version](https://img.shields.io/badge/version-0.0.29-blue)
![Status](https://img.shields.io/badge/status-in%20development-orange)
![Python](https://img.shields.io/badge/Python-3-blue)
![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux-lightgrey)

## About

Lost Horizons Studio is a graphical development toolkit for editing Pokémon disassembly source files.

Originally developed as an internal map editing tool for Pokémon Lost Horizons, the project has since grown into an integrated development environment featuring map, tileset, sprite, palette and town map editing.

Unlike traditional binary ROM hacking tools, Lost Horizons Studio works directly with disassembly source files, allowing developers to make visual changes while maintaining control over their project's source code.

The goal is to reduce the need to switch between multiple external tools and provide a central application for supported disassemblies.

Please note, this toolkit has been built with AI.

## Supported disassemblies

| Disassembly | Support |
|---|---|
| Pokémon Red and Blue (pret/pokered) | Supported |
| Pokémon Yellow (pret/pokeyellow) | Supported |
| PokéRed-GBC (dannye/pokered-gbc) | Supported |
| Pokémon Lost Horizons | Available when running from source |
| Pokémon Red: Kanto Refined | Available when running from source |
| Pokémon Gold / Silver Space World 1997 (pret/pokegold-spaceworld) | Initial prototype-specific support |

Support may vary depending on the features and engine modifications present in each disassembly.

### Module-specific features

| Capability | Red / Blue | Yellow | PokéRed-GBC | Lost Horizons |
|---|---|---|---|---|
| Edit existing maps, tilesets, sprites and town map | Yes | Yes | Yes | Yes |
| New, duplicate or delete maps | No | No | No | Grouped map engine |
| Expand blocksets (up to 256 metatiles) | Yes | Yes | Yes | Yes |
| Physically shrink blocksets | Yes | No | No | Yes |
| Edit source RGB colours | No (preview only) | No (preview only) | Yes | Yes |
| Shared tile palette assignments | No | No | Yes | No |
| Per-cell attributes and VRAM bank 1 | No | No | No | Yes |
| In-context lighting preview | DMG / SGB | DMG / SGB | Simulated | Source palettes |
| Weather and map palette slots | No | No | No | Where supported |
| Party Icon Editor | No | No | No | Yes |
| Register or delete custom overworld sprites | Yes | No | Yes | No |
| Outdoor sprite sets | Compatible source layout only | Compatible source layout only | Compatible source layout only | No |
| Wild encounters | Yes | Yes | Yes | Yes |

Unsupported write actions are disabled, and their handlers check the same module permissions.
Block clearing (without renumbering) remains available even when physical shrinking is disabled. Expanding a blockset appends metatiles without changing existing IDs or graphics banks. Rebuild the ROM after expansion to check available bank space. Third-party modules can opt in to expansion only with `Features(expand_blocksets=True)`; `resize_blocksets=True` continues to permit both expansion and shrinking.
PokéRed-GBC lighting previews do not add a day/night cycle to the ROM.
Third-party modules can opt into sprite set editing using `Features(edit_sprite_sets=True)` or supply their own `show_sprite_sets` hook.


## Space World 1997

The optional `spaceworld_97` game module reads the prototype source layout directly. It supports existing map painting and event positions, metatile and collision editing (including appending a duplicate block), source sprite pixels and Pokémon palette assignments, SGB RGB palettes, town-map RLE layouts and landmark positions, and grass encounter tables. Exterior graphics combine the shared 32-tile sheet with the local 64-tile sheet. Tile graphics can be edited in the Sprite Editor.

Map creation, resizing, connection changes, sprite registration, destructive unused-asset cleanup, and engine-specific features not supported by the prototype remain unavailable. The usage report is read-only because script references and shared graphics must also be considered. These are initial source-level features; check your changes by rebuilding and testing in an emulator.

## Engine Capacity

Open **Engine Capacity** from the editor picker or the menu in an editor.
The dashboard scans saved assembly constants, map layouts and source graphics.
It distinguishes used resources from allocated slots and the numeric ceiling.
**Room** is the distance from the allocated count to the known ceiling, not a promise that the engine, pointer tables or ROM banks can safely grow. **Load %** is allocated capacity divided by that ceiling. Fixed encounter widths and candidate-only Pokémon inventories are not treated as expansion limits.

The scanner reports registered species, maps, tilesets, moves, items, trainers, sprites, types, palettes and encounter widths. It distinguishes existing slot candidates from reserved IDs; the Pokémon inventory cross-checks empty constant indexes with zero Pokédex mappings.
Metatile usage includes resolved map layouts and border references on Gen I, with conservative script-protected IDs and shared blocksets. Prototype usage counts resolved layout references only. Tile graphics show mapped tile references separately from stored slots and account for shared sheets and Lost Horizons VRAM bank 1 attributes. Incomplete ownership, missing layouts and invalid references are flagged, not treated as unused space.

Map runtime capacity reports the largest padded map against its declared buffer, plus the busiest literal warp, background and object event tables against source limits where available. Lost Horizons additionally checks the overworld palette library's count assertion and the lighting-stage table widths.

A ceiling always has a stated basis. For example, recognised Red/Blue and PokéRed-GBC tileset-header arithmetic addresses 32 IDs, while Yellow addresses 64; the widened Lost Horizons loader accepts byte-sized IDs without that intermediate overflow. These are loader ceilings, not guarantees that other tables or the current ROM bank can grow. Unrecognised or conditional source without a resolved configuration reports an unknown ceiling.

Select an RGBDS `.map` link report to inspect its recorded ROM/RAM totals, individual banks, total remaining bytes and largest contiguous reported free gap. The report may be stale, and unreported banks are not assumed free. Rebuild and refresh after changing source.
The Qt capacity tab provides sortable columns, area/status filters, source search and problem highlighting. Both interfaces can export the displayed records as CSV.

The manager is read-only. Pokémon registration and new allocation workflows will be implemented separately, with validation of related engine tables.

## Features

### Wild Encounters

- Select a map and Pokémon from source-driven dropdowns.
- Edit encounter rates and levels, including grass and water tables in the Generation I engines.
- Create independent tables for maps that have no encounters or use shared tables.
- Read the configured slot count rather than assuming all engines use ten slots.
- Space World 97 supports its morning/day/night rates and version-specific Gold/Silver source rows.
- Save directly to assembly with backups; shared tables require confirmation.

The editor handles the supported grass/water formats, not fishing, scripted/static encounters, or arbitrary custom encounter engines. Third-party modules can opt in to the shared Gen I format using `Features(wild_encounters=True)` or provide their own custom editor.


### Map Editor

- Visual map editing.
- Metatile placement and selection.
- Map resizing.
- Map connection editing.
- Warp and object event editing.
- Map duplication and deletion where supported.
- Collision and walkability previews.
- Map validation and block usage inspection.
- Day and night palette previews for compatible projects.

### Tileset Editor

- Individual 8×8 tile pixel editing.
- 32×32 metatile editing.
- Pencil, eraser, fill and colour picker tools.
- Copy, paste and horizontal/vertical flipping.
- Undo and redo functionality.
- Collision permission editing.
- Live metatile previews.
- PNG graphics importing.
- Direct source PNG saving.
- Tile palette assignment editing for compatible engines.
- Unused asset scan and cleanup with previews and backups. **Scan all / preview cleanup** indexes map layouts (including nested and unregistered `.blk` files), resolves assembly aliases, plans every blockset cleanup, then identifies unused graphics across all surviving blocks, including shared sheets and supported VRAM Bank 1 pointers. Apply the project-wide preview in one operation or preview a single tileset. Existing IDs and PNG dimensions are preserved; unused tile slots receive a black X. Borders, recognised engine/script references, unregistered layout IDs and manually protected IDs are retained. Dynamic assembly references still require manual review. **Inspect tile usage** lists every source tile slot for the selected tileset, separately by graphics sheet and VRAM bank. See current metatile cell counts, projected counts after project-wide block cleanup, possible references from unresolved owners, protected IDs, existing X markers, trimmed build padding and identical-pixel groups. This inventory is read-only; duplicate graphics are not automatically merged.

### Sprite Editor

- Pokémon front and back sprite editing.
- Trainer and player sprite editing.
- Overworld sprite editing.
- Live pixel editing.
- Pencil, eraser, fill and colour picker tools.
- Copy, paste, flipping and undo/redo functionality.
- PNG importing and exporting.
- Sprite creation and deletion for supported disassemblies.
- Walking animation previews.
- Front and back sprite previews.
- Existing in-game palette assignment editing.
- Generation I and Generation II graphics selection where supported.
- Overworld sprite set management.
- Experimental in-context sprite previews.

### Palette Editor

- Game Boy Color RGB555 palette editing.
- Pokémon and trainer palette editing.
- Custom RGB palette support.
- Overworld and player palette editing.
- Live sprite previews while modifying colours.
- Preview multiple sprites affected by a shared palette.
- Single-sprite and manual PNG preview modes.
- Palette copying, pasting, resetting, undo and redo.
- Direct access from the Sprite Editor.
- Source-aware palette loading and saving.

Original Red, Blue and Yellow projects can browse palette colours and preview sprites in the Palette Editor. Use the Sprite Editor to change supported in-game palette assignments.

### Town Map Editor

- Visual town map graphics editing.
- Town map tile painting.
- Location marker placement.
- Location name editing.
- Fly destination coordinate editing.
- Individual town map tile pixel editing.
- Direct saving to supported disassembly formats.

### Application features

- Unified game and editor selection interface.
- Light and Dark themes.
- Persistent application settings.
- Automatic source file backups.
- Built-in backup cleanup.
- Source file validation.
- Direct disassembly editing without modifying compiled ROMs.

## Getting Started

### Windows and Linux desktop builds

Download the appropriate x86-64 archive from the [v0.0.29 prerelease](https://github.com/winxuser/losthorizonseditor/releases/tag/v0.0.29).

| Platform | Launch |
|---|---|
| Windows | Extract the ZIP, open the `LostHorizonsStudio` folder, and double-click `LostHorizonsStudio.exe`. |
| Linux | Run `tar -xzf LostHorizonsStudio-linux-x86_64.tar.gz`, then `./LostHorizonsStudio/LostHorizonsStudio`. |

Keep the `_internal` folder alongside the executable. Both builds include Python, Tk and Pillow. You still need a supported disassembly, plus RGBDS and the appropriate build tools if you compile your modified game.

The public executables include Red/Blue, Yellow and PokéRed-GBC. The Lost Horizons and Kanto Refined adapters are available in the source checkout and excluded from public release packages.

The source-only Kanto Refined adapter detects its extended SGB palette library and uses the retail map, tileset, town map, sprite and encounter editors. It adds individual normal/shiny and trainer RGB palettes, artwork-specific normal/shiny pairs (resolved separately for front/back graphics from the SGB style selector when present), alternate graphics-set filtering and an independent front/back artwork picker, direct four-slot RGB editing from the Sprite Editor, per-map SGB palette assignments, move damage categories, signed move priorities and gender ratios. SGB map lighting is a shared colour preview rather than CGB per-tile attributes; alternate artwork availability still depends on the game's own build checks. The engine capacity view reports the fixed 512-entry SGB library. New map registration, VRAM bank 1 and the Lost Horizons party-icon editor remain disabled.

The source-only Lost Horizons Party Icon Editor previews a six-member party, edits both icon animation frames, creates species-specific icons from the game’s fallback artwork, and edits normal/shiny Pokémon palettes. Party icons share their palettes with battle sprites. Rebuild the disassembly after saving; its existing icon generator registers new PNGs automatically.

Lost Horizons map editing supports the expanded 64-source-palette library and all twelve lighting stages. In the Map or Tileset Editor, use **Palette slots** to select which source palette each of the eight hardware BG slots uses. RGB colours can be edited in the Palette Editor. Assignments are saved to the disassembly; per-tile attributes remain unchanged.

Game profiles in a desktop build live in `_internal/lost_horizons/games/`. Remove a profile's folder and restart to hide it from the game picker.

To build a copy locally, install Python 3.12 with Tkinter on the target platform, then run these commands from the repository root. On Windows, `py -3.12` can be used in place of `python`.

```sh
python -m pip install -r requirements-build.txt
python -m PyInstaller --noconfirm LostHorizonsStudio.spec
```

The output is in `dist/LostHorizonsStudio/`. GitHub Actions can build both platforms from the same source checkout, including when triggered from Linux.

### Running from source

- Python 3
- Tkinter
- Pillow
- A supported Pokémon disassembly

RGBDS and the appropriate build tools are also required if you intend to compile your modified game.

Clone the repository:

```bash
git clone --branch v0.0.29 https://github.com/winxuser/losthorizonseditor.git
cd losthorizonseditor
```

Install Pillow if it is not already installed:

```bash
python3 -m pip install Pillow
```

On Arch-based Linux distributions, including CachyOS, the dependencies can also be installed using:

```bash
sudo pacman -S python tk python-pillow
```

Launch the application:

```bash
python3 lost_horizons_editor.py
```

Keep the `lost_horizons/` package folder next to the main editor script. The selectable game profiles live in `lost_horizons/games/`. Remove a profile's folder and restart to hide it from the game picker. Each built-in game is a self-contained package with its own adapter and supporting files. Third-party single-file adapters still work.

### Using the Editor

1. Launch Lost Horizons Studio.
2. Select your game's disassembly format.
3. Select the root folder of your disassembly.
4. Choose the editor you wish to use.
5. Make and save your changes.
6. Rebuild your game using its normal build process.
7. Test your changes in an emulator.

## Development Status

Lost Horizons Studio is currently in active development.

**Current development version: v0.0.29**

Many features have been tested directly against supported disassemblies and verified in-game. However, not every feature has been fully tested across every supported engine.

Custom disassembly modifications may require additional compatibility work.

It is strongly recommended that developers use Git or another version control system alongside the editor to protect their projects.

## Future Development

Planned improvements include:

- Expanded tileset management.
- Improved live map and sprite previews.
- Additional source code validation.
- Pokémon base stat editing.
- Move and learnset editing.
- Evolution editing.
- Wild encounter editing.
- Trainer party editing.
- Item and shop editing.
- Expanded event and script editing.
- Additional application preferences.
- Standalone Linux and Windows builds.
- Improved compatibility with custom Generation I engines.

## Contributing

Contributions, suggestions, bug reports and compatibility improvements are welcome.

When reporting an issue, please include:

- The editor version.
- The disassembly you are using.
- The editor or feature affected.
- Steps to reproduce the issue.
- Screenshots or terminal output where applicable.

## Credits

- **winxuser/hellraiser** — Project creator and development.
- **pret** — Pokémon Generation I disassembly projects.
- **dannye** — PokéRed-GBC.
- The Pokémon ROM hacking and disassembly community.

## Disclaimer

Lost Horizons Studio is an unofficial, fan-developed tool created for educational and ROM hacking purposes.

This project is not affiliated with Nintendo, Game Freak or The Pokémon Company.

No Pokémon ROM files are distributed with this toolkit. Users must supply their own compatible disassembly projects.

---

**Created by a ROM hacker, for ROM hackers.**

## Experimental Qt workspace

The next-generation desktop interface is being developed alongside the existing
Tkinter toolkit. The source formats, parsers, game adapters and editor permissions
are shared; no disassembly conversion is required.

From a source checkout (Python 3.10 or later with Tk available):

```sh
python3 -m venv .venv-qt
.venv-qt/bin/python -m pip install -r requirements-qt.txt
.venv-qt/bin/python lost_horizons_editor.py --qt
```

On Windows, use `.venv-qt\Scripts\python.exe` in place of
`.venv-qt/bin/python`. You may also pass the source folder after `--qt`.

The preview includes a dockable project explorer, recent project folders, native
overview and engine capacity tabs, background source scans, and persistent
light/dark themes and window layout. It only lists editors supported by the
selected installed game module. Capacity displays saved source only; open an RGBDS
link map to inspect reported bank usage.

The native **Map Editor** is available for the built-in Red/Blue, Yellow,
PokéRed-GBC, Lost Horizons, Kanto Refined and Space World 1997 modules when present. Its first
migration includes:

- Searchable map explorer, grouped by source region where applicable and by area type.
- Multiple map tabs with independent layout undo/redo, paint, flood fill,
  rectangle selection, copy/paste, pan, zoom and right-click block sampling.
  Brush sizes from 1×1 to 8×8 have a clipped footprint preview; Ctrl+wheel
  changes canvas zoom. Each drag is one undo operation.
- Dockable block palette, map properties, block usage and engine limits.
  Filter the palette by hexadecimal ID or usage in the current map, and choose
  its thumbnail size up to 128px. Tile collision mode also tints block thumbnails
  and shows their passable tile counts in tooltips. Replace matching block IDs in the map or selection from
  Map tools (one layout undo operation).
- Tile collision tint and base walking overlays where the source collision table
  is recognised.
- Clickable minimap of the current layout with visible-canvas outline.
- Source-resolved, stationary NPC sprite previews with directional frames and
  module palette previews where supported; missing graphics keep their event markers.
  Unresolved palettes fall back to grayscale.
- Warp, sign, NPC and connection overlays; optional player sprite preview
  (Shift-click to position it). Events with unsupported source expressions may
  not be shown.
- Source-backed palette previews, simulated GBC lighting, and Lost Horizons
  time-of-day/weather choices where available. Space World uses sample palettes.
- Save map / Save all with backups, external-change checks, shared-layout
  protection and unsaved-change prompts.

Layout painting writes the existing .blk files, not a compiled ROM.
The **Map tools** menu now includes:

- An Events & connections dock lists event coordinates and neighbours.
  Click a tile in Events mode to select its marker, use Edit to change supported
  arguments, or Go to destination to open a recognised connected map or fixed
  warp target. Runtime LAST_MAP and ambiguous/conditional warp tables are not
  guessed. Text IDs and event numbering are preserved. Space World supports
  coordinate edits only. Select an event and choose Move, then click an empty
  square to relocate it without changing the event order or other arguments.
  Relocation uses the same confirmed source-write and backup workflow as other
  structural edits, and refuses conditional tables.
- Add NPC/sign/warp events (trainer and item templates are inert placeholders),
  create reciprocal warp pairs using clickable map previews, and edit reciprocal
  map connections with an offset/alignment preview for retail Gen I-style
  sources. The previews show layout geometry; the source writer still validates
  the connection rules.
- World connections displays the source-derived layout of a connected area,
  with map thumbnails, zoom/pan, inconsistent geometry and overlap warnings.
  Select a map to open its editor or the existing reciprocal connection editor.
  The overview does not write town-map coordinates or freely reposition maps;
  unsupported connection formats are not inferred.
- Validate project: read-only background scan of saved layouts, invalid block IDs,
  event bounds, fixed warp destinations and retail-style connections. Filter
  findings and open affected maps. Unsupported source tables are marked unverified;
  Space World checks layouts and literal event coordinates only. This does not
  replace building the ROM or testing scripts.
- Resize from each edge, with map-buffer, event-coordinate and connection
  validation; edit the tileset, border block and existing music assignment.
- Open wild encounter tables for the current map in supported modules;
  edit rates, levels and species or create an independent table.
- Lost Horizons only: edit eight BG palette slot assignments with a live map
  and selected-block preview before saving; create interiors
  or Region 2 outdoor maps, duplicate and delete maps, using existing
  source-registration rules.

Structural operations require saved layouts first, show a confirmation, and
write source changes with backups. They are not part of layout Undo.
Unsupported conditional event tables, shared-layout resizing and unknown
source formats are refused rather than guessed. Review scripts and rebuild
after structural changes. **Legacy…** remains available for advanced
operations and unsupported formats with the original module permissions.
Other editors still open in separate Tkinter windows. Switching to these
requires saving or discarding open native map changes; close the legacy
editor before switching projects or opening another editor. Custom modules
can stay on the legacy map editor until they provide a native map source
adapter.

The normal command `python3 lost_horizons_editor.py` still opens the original
interface. Existing Windows/Linux release packaging is unchanged and excludes the
experimental Qt frontend. Qt packaging and individual native editor migrations
will follow after the workspace is tested.
