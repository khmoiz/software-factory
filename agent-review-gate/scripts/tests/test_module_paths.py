"""Guard: no script keeps a home-derived value from import time.

Modules load before setUp, so a constant built from HOME at import time escapes the sandbox.
This test loads every script with HOME set back to the real home (the import-time state),
then fails on any module-level str or Path value that holds the real home outside the repo.
"""

import glob
import importlib.util
import os
from pathlib import Path
from unittest import mock

from sandbox import REAL_HOME, SandboxTestCase

SCRIPTS = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
REPO = os.path.dirname(os.path.dirname(SCRIPTS))  # checkout root: may live under the real home
# Runs its CLI body at import (Image.open(sys.argv[1])); it has no home-derived value to check.
RUNS_ON_IMPORT = {"corner_check.py"}


class ModuleHomePathGuardTest(SandboxTestCase):
    def test_no_module_level_value_holds_real_home(self):
        leaks = []
        with mock.patch.dict(os.environ, {"HOME": REAL_HOME}):
            for path in sorted(glob.glob(os.path.join(SCRIPTS, "*.py"))):
                if os.path.basename(path) in RUNS_ON_IMPORT:
                    continue
                name = "guard_" + os.path.splitext(os.path.basename(path))[0]
                spec = importlib.util.spec_from_file_location(name, path)
                module = importlib.util.module_from_spec(spec)
                try:
                    spec.loader.exec_module(module)
                except ModuleNotFoundError as e:
                    # Pillow is optional (heatmap, visual_qa, corner_check). Without it the module cannot load here.
                    if e.name != "PIL":
                        raise
                    continue
                for key, value in vars(module).items():
                    if key.startswith("__") or not isinstance(value, (str, Path)):
                        continue
                    text = str(value)
                    if REAL_HOME in text and not text.startswith(REPO):
                        leaks.append(f"{os.path.basename(path)}:{key}={text}")
        self.assertEqual(leaks, [])
