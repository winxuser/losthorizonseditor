from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_submodules


root = Path(SPECPATH)
games = "lost_horizons.games"

analysis = Analysis(
    [str(root / "lost_horizons_editor.py")],
    pathex=[str(root)],
    hiddenimports=collect_submodules(games) if (root / "lost_horizons/games").is_dir() else [],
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
