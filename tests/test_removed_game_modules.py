import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


PROFILES = {
    "vanilla": "vanilla",
    "pokemon_yellow": "yellow",
    "pokered_gbc": "gbc",
    "lost_horizons": "attributes",
}

CHECK_PICKER = """
from pathlib import Path
import sys
from unittest.mock import MagicMock, patch
from lost_horizons import project_dialog, studio
from lost_horizons.games import ADAPTERS, PROFILE_LABELS

expected = set(sys.argv[1:])
assert set(ADAPTERS) == expected, ADAPTERS
with patch.object(project_dialog.tk, 'Toplevel'), patch.object(project_dialog.tk, 'StringVar'), \\
     patch.object(project_dialog, 'ttk') as widgets, patch.object(project_dialog, 'modal_grab'):
    project_dialog.project_dialog(MagicMock(), Path('.'))
    buttons = {call.kwargs['text'] for call in widgets.Button.call_args_list}
    assert buttons - {'Settings', 'Cancel'} == set(PROFILE_LABELS.values()), buttons
"""


class RemovedGameModuleTests(unittest.TestCase):
    def test_each_profile_can_be_removed_independently(self):
        for name, profile in PROFILES.items():
            with self.subTest(profile=profile):
                self.check_fresh_launch([name], set(PROFILES.values()) - {profile})

    def test_launcher_opens_when_no_profiles_are_installed(self):
        self.check_fresh_launch(PROFILES, set())

    def check_fresh_launch(self, removed, expected):
        package = Path(__file__).resolve().parents[1] / "lost_horizons"
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / package.name
            shutil.copytree(package, target, ignore=shutil.ignore_patterns("__pycache__"))
            for name in removed:
                (target / "games" / f"{name}.py").unlink()
            result = subprocess.run(
                [sys.executable, "-Werror", "-c", CHECK_PICKER, *sorted(expected)],
                cwd=folder,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
