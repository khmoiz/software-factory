"""Shared test base: every test runs in a sandbox home, never the real user state.

setUp points HOME, the XDG_* folders and every FACTORY_* variable into one temp
folder. Subprocesses get the same environment through sandbox_env().
"""

import os
import tempfile
import unittest
from unittest import mock

REAL_HOME = os.path.expanduser("~")
XDG_VARS = ("XDG_STATE_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME")


class SandboxTestCase(unittest.TestCase):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory(prefix="sf-sandbox-")
        self.addCleanup(tmp.cleanup)
        self.sandbox = tmp.name
        home = os.path.join(self.sandbox, "home")
        os.makedirs(home)
        env = {"HOME": home}
        for name in XDG_VARS:
            env[name] = os.path.join(self.sandbox, name.lower())
        names = {"FACTORY_VERDICTS"} | {k for k in os.environ if k.startswith("FACTORY_")}
        for name in names:
            env[name] = os.path.join(self.sandbox, name.lower() + ".jsonl")
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def sandbox_env(self, **extra):
        """Subprocess env: the sandboxed os.environ plus extra variables."""
        return dict(os.environ, **extra)
