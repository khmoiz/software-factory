"""Guard: test writes to ~ land in the sandbox; the real home is never touched."""

import os
from pathlib import Path

from sandbox import REAL_HOME, SandboxTestCase


class SandboxGuardTest(SandboxTestCase):
    def test_home_paths_land_in_sandbox(self):
        for probe in (Path.home() / ".sf96-guard", Path(os.path.expanduser("~")) / ".sf96-guard"):
            self.assertTrue(probe.is_relative_to(self.sandbox), f"{probe} is outside the sandbox")
            probe.write_text("x")
        self.assertTrue((Path(self.sandbox) / "home" / ".sf96-guard").is_file())
        self.assertFalse((Path(REAL_HOME) / ".sf96-guard").exists())

    def test_state_env_points_into_sandbox(self):
        for name in ("HOME", "XDG_STATE_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "FACTORY_VERDICTS"):
            self.assertTrue(os.environ[name].startswith(self.sandbox), name)

    def test_subprocess_env_is_sandboxed(self):
        env = self.sandbox_env()
        self.assertTrue(env["HOME"].startswith(self.sandbox))
