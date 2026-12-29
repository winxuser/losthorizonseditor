#!/usr/bin/env python3
"""Launch Lost Horizons Studio."""

import argparse
import sys


def main():
    parser = argparse.ArgumentParser(description="Lost Horizons Studio")
    parser.add_argument("project", nargs="?", help="Source disassembly folder")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--qt", action="store_true", help="Open the experimental Qt workspace")
    mode.add_argument("--legacy-editor", metavar="EDITOR", help=argparse.SUPPRESS)
    parser.add_argument("--profile", help=argparse.SUPPRESS)
    parser.add_argument("--theme", choices=("light", "dark"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.legacy_editor:
        if not args.project or not args.profile:
            parser.error("--legacy-editor requires a project and profile")
        from lost_horizons.studio import launch_single_editor
        launch_single_editor(args.project, args.profile, args.legacy_editor, args.theme)
    elif args.qt:
        if getattr(sys, "frozen", False):
            parser.error("The experimental Qt workspace is currently available from source only.")
        try:
            from lost_horizons.qt_workspace import launch_workspace
        except ModuleNotFoundError as exc:
            if exc.name == "PySide6" or (exc.name or "").startswith("PySide6."):
                parser.error("Qt preview requires: python -m pip install -r requirements-qt.txt")
            raise
        launch_workspace(args.project)
    else:
        from lost_horizons.studio import launch_studio
        launch_studio()


if __name__ == "__main__":
    main()
