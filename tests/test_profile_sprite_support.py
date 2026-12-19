import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from lost_horizons import profiles, sprite_editor, studio
from lost_horizons.games import ADAPTERS
from lost_horizons.graphics import read_sprite, sprite_png
from lost_horizons.project_dialog import validate_source_folder

PROFILE_MARKERS = {
    "vanilla": (),
    "yellow": ("gfx/pikachu.asm",),
    "gbc": ("color/data/spritepalettes.asm",),
    "attributes": ("gfx/blocksets/overworld.attr",),
}


class Variable:
    def __init__(self, value=""):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value

    def trace_add(self, *args):
        pass


class ProfileSpriteTests(unittest.TestCase):
    def test_vanilla_passes_project_validation(self):
        self.assertIn("vanilla", ADAPTERS)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_project(root, "vanilla")
            validate_source_folder(root, "vanilla")
            self.assertEqual(profiles.detect_profile(root), "vanilla")

    def test_sprite_menu_available_for_every_registered_profile(self):
        for profile in ADAPTERS:
            with self.subTest(profile=profile), patch.object(studio.tk, "Toplevel"), \
                 patch.object(studio, "ttk") as widgets, patch.object(studio, "modal_grab"):
                studio.editor_dialog(MagicMock(), Path("."), profile)
                sprite = next(call.kwargs for call in widgets.Button.call_args_list
                              if call.kwargs["text"] == "Sprite Editor")
                self.assertEqual(sprite["state"], "normal")

    def test_source_sprite_open_and_save_for_all_main_profiles(self):
        for profile in PROFILE_MARKERS:
            with self.subTest(profile=profile), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                source = self.make_project(root, profile)
                validate_source_folder(root, profile)
                self.assertEqual(profiles.detect_profile(root), profile)
                tk = MagicMock(StringVar=Variable, IntVar=Variable, BooleanVar=Variable)
                tk.Listbox.return_value.curselection.return_value = (0,)
                with patch.object(sprite_editor, "tk", tk), patch.object(sprite_editor, "ttk"), \
                     patch.object(sprite_editor, "settings_menu"), \
                     patch.object(sprite_editor.ImageTk, "PhotoImage"), \
                     patch.object(sprite_editor.pokered_gbc, "gbc_overworld_choices",
                                  side_effect=ValueError("Malformed palette fixture")):
                    editor = sprite_editor.SpriteEditor(MagicMock(), root)
                    self.assertEqual(editor.path, source)
                    if profile == "gbc":
                        self.assertIn("Palette source unavailable", editor.assignment_status.get())
                        self.assertEqual(editor.palette.get(), "DMG grayscale")
                    editor.pixels[0] = 3
                    self.assertTrue(editor.save())
                self.assertEqual(read_sprite(source.read_bytes())[2][0], 3)

    @staticmethod
    def make_project(root, profile):
        for directory in ("gfx/blocksets", "gfx/tilesets", "maps", "data/maps/headers"):
            (root / directory).mkdir(parents=True, exist_ok=True)
        for filename in ("constants/map_constants.asm", "gfx/blocksets/overworld.bst", *PROFILE_MARKERS[profile]):
            path = root / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        source = root / "gfx/sprites/red.png"
        source.parent.mkdir()
        source.write_bytes(sprite_png(16, 16, bytes(256)))
        return source


if __name__ == "__main__":
    unittest.main()
