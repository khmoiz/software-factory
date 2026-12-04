import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import install  # noqa: E402

SHA = "a" * 40
SHA2 = "b" * 40
RUN = Path("/cache/aaaa/baseline/hooks/run_checks.py")


def git(cwd, *args):
    subprocess.run(
        ["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


def done(code=0, stdout="", stderr=""):
    return subprocess.CompletedProcess([], code, stdout=stdout, stderr=stderr)


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name) / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        self.hooks = self.repo / ".git" / "hooks"
        # network-free: resolve and fetch are mocked for every test
        self.resolve = self.patch(install, "resolve_ref", return_value=SHA)
        self.ensure = self.patch(install, "ensure_checkout", return_value=RUN)

    def patch(self, obj, name, **kw):
        p = mock.patch.object(obj, name, **kw)
        self.addCleanup(p.stop)
        return p.start()

    def test_writes_stubs_that_call_cached_run_checks(self):
        install.install(self.repo, ref="v1.0")
        pre_commit = (self.hooks / "pre-commit").read_text()
        pre_push = (self.hooks / "pre-push").read_text()
        self.assertIn(f"exec python3 {RUN} pre-commit\n", pre_commit)
        self.assertIn(f'exec python3 {RUN} pre-push "$1"', pre_push)
        self.assertIn(f"# factory ref v1.0 = sha {SHA}\n", pre_push)
        self.assertTrue(os.access(self.hooks / "pre-push", os.X_OK))
        self.ensure.assert_called_once_with(SHA)

    def test_post_checkout_stub_passes_old_new_flag(self):
        install.install(self.repo, ref=SHA)
        self.assertIn(f'exec python3 {RUN} post-checkout "$1" "$2" "$3"\n', (self.hooks / "post-checkout").read_text())
        self.assertIn(f"exec python3 {RUN} post-rewrite\n", (self.hooks / "post-rewrite").read_text())

    def test_refuses_to_overwrite_foreign_hook(self):
        self.hooks.mkdir(exist_ok=True)
        (self.hooks / "pre-commit").write_text("#!/bin/sh\necho mine\n")
        with self.assertRaisesRegex(install.InstallError, "--force"):
            install.install(self.repo, ref=SHA)
        self.assertEqual((self.hooks / "pre-commit").read_text(), "#!/bin/sh\necho mine\n")
        self.assertFalse((self.hooks / "pre-push").exists())  # nothing written on refusal
        self.resolve.assert_not_called()  # nothing fetched on refusal

    def test_force_replaces_foreign_hook(self):
        self.hooks.mkdir(exist_ok=True)
        (self.hooks / "pre-commit").write_text("#!/bin/sh\necho mine\n")
        install.install(self.repo, ref=SHA, force=True)
        self.assertIn(install.MARK, (self.hooks / "pre-commit").read_text())

    def test_reinstall_over_own_stub_is_fine(self):
        install.install(self.repo, ref=SHA)
        install.install(self.repo, ref=SHA)

    def test_worktree_installs_into_common_dir(self):
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "init")
        wt = Path(self.tmp.name) / "wt"
        git(self.repo, "worktree", "add", "-q", str(wt), "-b", "feat")
        install.install(wt, ref=SHA)
        self.assertTrue((self.repo / ".git" / "hooks" / "pre-push").exists())

    def test_relative_hooks_path_is_used(self):
        git(self.repo, "config", "core.hooksPath", ".githooks")
        install.install(self.repo, ref=SHA)
        self.assertIn(install.MARK, (self.repo / ".githooks" / "pre-push").read_text())
        self.assertFalse((self.hooks / "pre-push").exists())

    def test_absolute_hooks_path_is_used_from_worktree(self):
        target = Path(self.tmp.name) / "shared-hooks"
        git(self.repo, "config", "core.hooksPath", str(target))
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "init")
        wt = Path(self.tmp.name) / "wt"
        git(self.repo, "worktree", "add", "-q", str(wt), "-b", "feat")
        install.install(wt, ref=SHA)
        self.assertIn(install.MARK, (target / "pre-commit").read_text())

    def test_unreadable_config_is_an_error(self):
        with mock.patch.object(
            install.subprocess,
            "run",
            side_effect=[done(0, ".git\n"), done(128, "", "fatal: bad config")],
        ):
            with self.assertRaisesRegex(install.InstallError, "bad config"):
                install.hooks_dir(self.repo)

    def test_pin_is_read_when_ref_absent(self):
        (self.repo / ".github").mkdir()
        (self.repo / ".github" / "local-checks.toml").write_text(f'factory_ref = "{SHA2}"\n')
        install.install(self.repo)
        self.resolve.assert_called_once_with(SHA2)

    def test_ref_flag_wins_over_pin(self):
        (self.repo / ".github").mkdir()
        (self.repo / ".github" / "local-checks.toml").write_text(f'factory_ref = "{SHA2}"\n')
        install.install(self.repo, ref="v9")
        self.resolve.assert_called_once_with("v9")

    def test_no_ref_and_no_pin_is_an_error(self):
        with self.assertRaisesRegex(install.InstallError, "--ref"):
            install.install(self.repo)
        self.resolve.assert_not_called()


class ResolveTests(unittest.TestCase):
    def test_sha_passes_through_without_network(self):
        with mock.patch.object(install.subprocess, "run", side_effect=AssertionError("no network")):
            self.assertEqual(install.resolve_ref(SHA), SHA)

    def test_tag_prefers_peeled_commit(self):
        out = f"{'c' * 40}\trefs/tags/v1.0\n{SHA}\trefs/tags/v1.0^{{}}\n"
        with mock.patch.object(install.subprocess, "run", return_value=done(0, out)) as run:
            self.assertEqual(install.resolve_ref("v1.0"), SHA)
        self.assertEqual(run.call_args.args[0], ["git", "ls-remote", install.REPO_URL, "v1.0"])

    def test_branch_resolves(self):
        out = f"{SHA2}\trefs/heads/feat/hooks\n"
        with mock.patch.object(install.subprocess, "run", return_value=done(0, out)):
            self.assertEqual(install.resolve_ref("feat/hooks"), SHA2)

    def test_unknown_ref_fails(self):
        with mock.patch.object(install.subprocess, "run", return_value=done(0, "")):
            with self.assertRaisesRegex(install.InstallError, "not found"):
                install.resolve_ref("nope")

    def test_ls_remote_failure_fails(self):
        with mock.patch.object(install.subprocess, "run", return_value=done(128, "", "network down")):
            with self.assertRaisesRegex(install.InstallError, "network down"):
                install.resolve_ref("v1.0")


class EnsureCheckoutTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(install, "CACHE", Path(self.tmp.name) / "cache")
        p.start()
        self.addCleanup(p.stop)

    def test_clones_once_per_sha(self):
        dest = Path(self.tmp.name) / "cache" / SHA
        calls = []

        def fake_run(argv, **kw):
            calls.append(argv)
            if argv[1] == "-C":  # checkout creates the tree
                (dest / "baseline" / "hooks").mkdir(parents=True)
                (dest / "baseline" / "hooks" / "run_checks.py").write_text("")
            return done(0)

        with mock.patch.object(install.subprocess, "run", side_effect=fake_run):
            first = install.ensure_checkout(SHA)
            second = install.ensure_checkout(SHA)
        self.assertEqual(first, second)
        self.assertEqual(len(calls), 2)  # one clone, one checkout; the second call is a cache hit
        self.assertEqual(
            calls[0],
            ["git", "clone", "-q", "--filter=blob:none", "--no-checkout", install.REPO_URL, str(dest)],
        )
        self.assertEqual(calls[1], ["git", "-C", str(dest), "checkout", "-q", SHA])

    def test_failed_clone_is_an_error(self):
        with mock.patch.object(install.subprocess, "run", return_value=done(128, "", "clone refused")):
            with self.assertRaisesRegex(install.InstallError, "clone refused"):
                install.ensure_checkout(SHA)

    def test_incomplete_cache_dir_is_an_error(self):
        (Path(self.tmp.name) / "cache" / SHA).mkdir(parents=True)
        with mock.patch.object(install.subprocess, "run", side_effect=AssertionError("no clone")):
            with self.assertRaisesRegex(install.InstallError, "incomplete"):
                install.ensure_checkout(SHA)


if __name__ == "__main__":
    unittest.main()
