from pathlib import Path
import os
import sys

from PyInstaller.utils.hooks import collect_submodules


root = Path(SPECPATH)
games = "lost_horizons.games"
excluded_games = []
if os.environ.get("LOST_HORIZONS_PUBLIC_BUILD") == "1":
    excluded_games = [f"{games}.lost_horizons", f"{games}.kanto_refined"]

analysis = Analysis(
    [str(root / "lost_horizons_editor.py")],
    pathex=[str(root)],
    hiddenimports=(
        collect_submodules(games, filter=lambda name: not any(name == game or name.startswith(game + ".")
                                                               for game in excluded_games))
        if (root / "lost_horizons/games").is_dir() else []
    ),
    excludes=excluded_games + ["PySide6", "lost_horizons.qt_workspace"],
    # Keep discovery file-based and allow users to remove optional adapters.
    module_collection_mode={games: "py"},
)
bundle = PYZ(analysis.pure)
program = EXE(
    bundle,
    analysis.scripts,
    [("X utf8", None, "OPTION")],
    exclude_binaries=True,
    name="LostHorizonsStudio",
    console=sys.platform != "win32",
    upx=False,
)
app = COLLECT(
    program,
    analysis.binaries,
    analysis.datas,
    name="LostHorizonsStudio",
    upx=False,
)
