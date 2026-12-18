"""preflight.py reads a settings file as data and prints OK, WARN or FAIL per check."""

import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from secret_world import SCRIPTS, USER, VALUE, SecretCase, write_executable

from evals.helpers import write_fake

SERVICE = "agent-team/fake-test/token"
PREFIX = "agent-team/fake-test/"
BACKEND = "dpapi" if sys.platform == "win32" else "keychain"


class PreflightCase(SecretCase):
    def setUp(self):
        super().setUp()
        self.dir = self.root / "run"
        self.dir.mkdir()
        if sys.platform == "win32":
            # a bare-name launch can't start the sh keychain fake, so Windows runs against the DPAPI fake
            self.fake_windows(backend=BACKEND)

    def settings(self, *lines, name="team.env"):
        path = self.dir / name
        path.write_text("".join(f"{line}\n" for line in lines))
        return path

    def preflight(self, *args):
        self.done = self.run_script("preflight.py", *(args or [str(self.dir)]))
        return self.done

    def put(self, service, value, account=USER):
        if sys.platform == "win32":
            self.seed_windows(BACKEND, service, value)
        else:
            super().put(service, value, account)

    def lines(self, done, status):
        return [line for line in done.stdout.splitlines() if line.startswith(status.ljust(6))]

    def line(self, done, status, *parts):
        found = [line for line in self.lines(done, status) if all(part in line for part in parts)]
        self.assertEqual(len(found), 1, f"one {status} line with {parts}:\n{done.stdout}\n{done.stderr}")
        return found[0]

    def assert_passes(self, done):
        self.assert_exit(done, 0)
        self.assertEqual(self.lines(done, "FAIL"), [], done.stdout)

    def looked_up(self):
        """The services the last run looked up: the keychain fake's log, or on Windows the run's own lines."""
        if sys.platform != "win32":
            return [c["argv"][c["argv"].index("-s") + 1] for c in self.calls("find-generic-password")]
        found = (re.match(rf"(?:OK|FAIL)\s+{BACKEND} item (\S+)", line) for line in self.done.stdout.splitlines())
        return [m.group(1) for m in found if m]


class TestUsage(PreflightCase):
    def test_no_argument_or_a_missing_path_prints_usage_and_exits_5(self):
        for args in ([], [str(self.root / "nowhere")]):
            with self.subTest(args=args):
                done = self.run_script("preflight.py", *args)
                self.assert_exit(done, 5)
                self.assertEqual(done.stdout, "")
                self.assertIn("usage: preflight.py", done.stderr)


class TestSecrets(PreflightCase):
    def test_missing_item_fails_with_the_store_command(self):
        service = PREFIX + "missing"
        self.settings(f"SECRETS={service}")
        done = self.preflight()
        self.assert_exit(done, 1)
        line = self.line(done, "FAIL", service)
        command = re.search(rf"python3? '?([^']+)'? {re.escape(service)}$", line)
        self.assertIsNotNone(command, line)
        script = command.group(1)
        self.assertTrue(os.path.isabs(script), script)
        self.assertTrue(os.path.samefile(script, SCRIPTS / "secret-store.py"), script)

    def test_present_item_is_ok_and_its_value_is_never_read(self):
        self.put(SERVICE, VALUE, account="someone-else")
        self.settings(f"SECRETS={SERVICE}")
        done = self.preflight()
        self.assert_passes(done)
        self.line(done, "OK", SERVICE)
        self.assertEqual(self.looked_up(), [SERVICE])
        if sys.platform != "win32":
            self.assertNotIn("-w", self.calls()[0]["argv"])
        self.assert_hidden(done)

    @unittest.skipUnless(sys.platform == "win32", "the -w check in the test above covers the keychain")
    def test_present_item_that_could_not_be_decrypted_is_still_ok(self):
        self.put(SERVICE, VALUE)
        self.dpapi_file(SERVICE).write_bytes(b"not a dpapi blob")
        self.settings(f"SECRETS={SERVICE}")
        done = self.preflight()
        self.assert_passes(done)
        self.line(done, "OK", SERVICE)

    def test_secrets_with_no_backend_give_one_fail(self):
        self.env["AGENT_SECRET_BACKEND"] = "no-such-backend"
        self.settings(f'SECRETS="{PREFIX}a {PREFIX}b"')
        done = self.preflight()
        self.assert_exit(done, 1)
        self.assertEqual(len(self.lines(done, "FAIL")), 1, done.stdout)
        line = self.line(done, "FAIL", "secret")
        self.assertNotIn("keychain", line.lower())
        self.assertEqual(self.calls(), [])

    def test_no_secrets_still_need_a_backend(self):
        self.env["AGENT_SECRET_BACKEND"] = "no-such-backend"
        self.settings('SECRETS=""')
        done = self.preflight()
        self.assert_exit(done, 1)
        self.assertEqual(len(self.lines(done, "FAIL")), 1, done.stdout)
        self.line(done, "FAIL", "no-such-backend")
        self.line(done, "OK", "git found")


class TestSettingsFile(PreflightCase):
    def test_file_is_never_executed_or_expanded(self):
        markers = [self.root / name for name in ("substitution", "backtick", "bare")]
        self.settings(
            f'SECRETS="$(touch {markers[0]}) $HOME"',
            f"REPO=`touch {markers[1]}`",
            f"touch {markers[2]}",
        )
        done = self.preflight()
        self.assert_exit(done, 1)
        self.assertEqual(self.looked_up(), ["$(touch", f"{markers[0]})", "$HOME"], done.stdout + done.stderr)
        self.line(done, "FAIL", "repository `touch")
        self.assertEqual([m for m in markers if m.exists()], [])

    def test_export_quotes_and_comments(self):
        a, b = PREFIX + "a", PREFIX + "b"
        cases = {
            f'export SECRETS="{a} {b}"': [a, b],
            f"SECRETS='{a} {b}'": [a, b],
            f"SECRETS={a}   # {b}": [a],
            f"SECRETS={a}#{b}": [f"{a}#{b}"],
            f'SECRETS="{a} #{b}"': [a, f"#{b}"],
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.log_file.write_text("")
                self.settings("# SECRETS=commented-out", "", text)
                done = self.preflight()
                self.assertEqual(self.looked_up(), expected, done.stdout + done.stderr)

    def test_comment_after_an_empty_value_leaves_it_empty(self):
        repo = self.root / "plain"
        repo.mkdir()
        subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True, env=self.env)
        subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@example.com"], check=True, env=self.env)
        self.settings(f"REPO={repo}", "BASE_BRANCH=            # main | develop")
        done = self.preflight()
        self.assert_passes(done)
        self.line(done, "OK", "git identity set")
        self.assertNotIn("base origin/", done.stdout)

    def test_unset_key_comes_from_the_callers_environment(self):
        self.env["SECRETS"] = SERVICE
        self.settings("REQUIRED_TOOLS=git")
        done = self.preflight()
        self.assertEqual(self.looked_up(), [SERVICE], done.stdout + done.stderr)

    def test_file_beats_the_callers_environment_even_when_empty(self):
        self.env["SECRETS"] = SERVICE
        self.settings('SECRETS=""')
        done = self.preflight()
        self.assert_passes(done)
        self.line(done, "OK", "git found")
        self.assertEqual(self.looked_up(), [])

    def test_repo_falls_back_to_worktree(self):
        gone = self.root / "gone"
        self.settings(f"WORKTREE={gone}")
        done = self.preflight()
        self.assert_exit(done, 1)
        self.line(done, "FAIL", f"repository {gone} missing")

    def test_repo_beats_worktree(self):
        repo = self.root / "repo"
        self.settings(f"REPO={repo}", f"WORKTREE={self.root / 'worktree'}")
        done = self.preflight()
        self.assert_exit(done, 1)
        self.line(done, "FAIL", f"repository {repo} missing")

    def test_team_env_is_read_before_preflight_env(self):
        self.settings(f"SECRETS={PREFIX}team")
        self.settings(f"SECRETS={PREFIX}preflight", name="preflight.env")
        done = self.preflight()
        self.assertEqual(self.looked_up(), [PREFIX + "team"], done.stdout + done.stderr)

    def test_preflight_env_is_read_when_there_is_no_team_env(self):
        self.settings(f"SECRETS={SERVICE}", name="preflight.env")
        done = self.preflight()
        self.assertEqual(self.looked_up(), [SERVICE], done.stdout + done.stderr)

    def test_directory_with_no_settings_file_uses_the_defaults(self):
        done = self.preflight()
        self.assert_passes(done)
        self.assertEqual(len(self.lines(done, "OK")), 2, done.stdout)
        self.line(done, "OK", "git found")
        self.line(done, "OK", "secret backend", BACKEND)
        self.assertEqual(list(self.dir.iterdir()), [])


class TestScan(PreflightCase):
    def test_plaintext_env_file_fails_and_secret_literal_warns_without_the_value(self):
        self.settings("REQUIRED_TOOLS=git")
        self.settings("REQUIRED_TOOLS=git", name="preflight.env")
        self.settings("KEY=value", name="app.env")
        (self.dir / "notes.md").write_text("password: dummyliteral123\n")
        done = self.preflight()
        self.assert_exit(done, 1)
        self.assertEqual(len(self.lines(done, "FAIL")), 1, done.stdout)
        self.line(done, "FAIL", "plaintext env file app.env")
        self.line(done, "WARN", "possible secret literal in notes.md")
        self.assertNotIn("dummyliteral123", done.stdout + done.stderr)

    def test_file_argument_scans_its_directory_and_skips_itself(self):
        path = self.settings(f"SECRETS={SERVICE}", name="custom.env")
        self.settings("KEY=value", name="other.env")
        self.put(SERVICE, VALUE)
        done = self.preflight(str(path))
        self.assert_exit(done, 1)
        self.line(done, "OK", SERVICE)
        self.assertEqual(len(self.lines(done, "FAIL")), 1, done.stdout)
        self.line(done, "FAIL", "plaintext env file other.env")

    def test_scan_dir_setting_replaces_the_default(self):
        scan = self.root / "scan"
        scan.mkdir()
        (scan / "leak.env").write_text("KEY=value\n")
        self.settings("KEY=value", name="ignored.env")
        self.settings(f"SCAN_DIR={scan}")
        done = self.preflight()
        self.assert_exit(done, 1)
        self.assertEqual(len(self.lines(done, "FAIL")), 1, done.stdout)
        self.line(done, "FAIL", "plaintext env file leak.env")


class TestLiteralScan(PreflightCase):
    LITERAL = b"password: dummyliteral123\n"

    def warned_after_writing(self, name, data=LITERAL):
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return self.warnings()

    def warnings(self):
        done = self.preflight()
        self.assert_passes(done)
        return self.lines(done, "WARN")

    def test_subfolders_are_scanned(self):
        warned = self.warned_after_writing("a/b/notes.txt")
        self.assertEqual(len(warned), 1, warned)
        self.assertIn(os.path.join("a", "b", "notes.txt"), warned[0])

    def test_other_file_types_are_skipped(self):
        self.assertEqual(self.warned_after_writing("config.yml"), [])

    def test_file_with_a_nul_byte_is_skipped(self):
        self.assertEqual(self.warned_after_writing("notes.md", self.LITERAL + b"\0"), [])

    def test_symlink_is_skipped(self):
        target = self.root / "outside.md"
        target.write_bytes(self.LITERAL)
        (self.dir / "link.md").symlink_to(target)
        self.assertEqual(self.warnings(), [])


class TestTools(PreflightCase):
    def test_missing_required_tool_fails(self):
        self.settings('REQUIRED_TOOLS="git no-such-tool-for-this-test"')
        done = self.preflight()
        self.assert_exit(done, 1)
        self.line(done, "OK", "git found")
        self.line(done, "FAIL", "no-such-tool-for-this-test not on PATH")

    def fake_gh(self, code):
        if sys.platform != "win32":
            write_fake(self.bin, "gh", f"raise SystemExit({code})\n")
            return
        # a bare-name launch only starts a .exe; a copied python.exe runs the script named by its first argument,
        # which for `gh auth status` is the file `auth` in the working directory
        shutil.copy(sys.executable, self.bin / "gh.exe")
        (self.bin / "pyvenv.cfg").write_text(f"home = {os.path.dirname(sys.executable)}\n", encoding="utf-8")
        (self.root / "auth").write_text(f"raise SystemExit({code})\n", encoding="utf-8")

    def test_required_gh_must_be_authenticated(self):
        self.settings("REQUIRED_TOOLS=gh")
        for code, status, text in ((0, "OK", "gh authenticated"), (1, "FAIL", "gh not authenticated")):
            with self.subTest(code=code):
                self.fake_gh(code)
                done = self.preflight()
                self.assert_exit(done, code)
                self.line(done, status, text)

    def test_the_gh_fail_names_gh_token_only_without_credential_manager(self):
        self.settings("REQUIRED_TOOLS=gh")
        write_fake(self.bin, "gh", "raise SystemExit(1)\n")
        for session, hinted in (("ssh", True), ("console", False)):
            with self.subTest(session=session):
                self.fake_windows(session)
                done = self.preflight()
                self.assert_exit(done, 1)
                line = self.line(done, "FAIL", "gh not authenticated")
                self.assertEqual("GH_TOKEN" in line, hinted, line)


def fake_command(folder, name, *argv):
    """Put a command called `name` in `folder` that runs `argv` with the caller's arguments."""
    write_executable(folder / name, f'#!/bin/sh\nexec {shlex.join(argv)} "$@"\n')
    (folder / f"{name}.cmd").write_bytes(f"@{subprocess.list2cmdline(argv)} %*\r\n".encode())


class TestPython(PreflightCase):
    INSTALL = ("3.9", "winget install Python.Python.3.13")

    def script_command(self, name, source):
        script = self.root / f"fake_{name}.py"
        script.write_text(source)
        fake_command(self.bin, name, sys.executable, str(script))

    def recorder(self, name):
        """Fake `name` as a command that records that it ran and fails; return the record's path."""
        ran = self.root / f"{name}.ran"
        self.script_command(name, f"import sys\nopen({str(ran)!r}, 'w').close()\nsys.exit(99)\n")
        return ran

    def store_stub(self, name):
        message = (
            "Python was not found; run without arguments to install from the Microsoft Store, or disable this "
            "shortcut from Settings > Apps > Advanced app settings > App execution aliases."
        )
        self.script_command(name, f"import sys\nprint({message!r}, file=sys.stderr)\nsys.exit(49)\n")

    def python_fail(self, done, name):
        line = self.line(done, "FAIL", *self.INSTALL)
        self.assertRegex(line, rf"\b{name}\b")
        self.assert_exit(done, 1)

    def test_the_microsoft_store_stub_fails_with_the_install_command(self):
        launcher_ran = self.recorder("py")
        for name in ("python", "python3"):
            with self.subTest(name=name):
                self.store_stub(name)
                self.settings(f"REQUIRED_TOOLS={name}")
                done = self.preflight()
                self.python_fail(done, name)
                self.assertEqual(len(self.lines(done, "FAIL")), 1, done.stdout)
                self.assertFalse(launcher_ran.exists(), "py was run")

    def test_no_python_on_an_empty_path_fails_with_the_install_command(self):
        self.env["PATH"] = ""
        for name in ("python", "python3"):
            with self.subTest(name=name):
                self.settings(f"REQUIRED_TOOLS={name}")
                self.python_fail(self.preflight(), name)

    def test_a_working_python_is_ok(self):
        for name in ("python", "python3"):
            with self.subTest(name=name):
                fake_command(self.bin, name, sys.executable)
                self.settings(f"REQUIRED_TOOLS={name}")
                done = self.preflight()
                self.assert_passes(done)
                self.assertRegex(self.line(done, "OK", name), rf"\b{name}\b")

    def test_helpers_never_run_under_a_python_found_on_path(self):
        ran = [self.recorder(name) for name in ("python", "python3")]
        self.put(SERVICE, VALUE)
        self.settings(f"SECRETS={SERVICE}")
        done = self.preflight()
        self.assert_passes(done)
        self.line(done, "OK", "secret backend", BACKEND)
        self.line(done, "OK", SERVICE)
        self.assertEqual([path.name for path in ran if path.exists()], [])


class RepoCase(PreflightCase):
    def setUp(self):
        super().setUp()
        self.repo = self.root / "checkout"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.com")
        self.git("config", "user.name", "Test")
        self.git("commit", "-q", "--allow-empty", "-m", "start")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, env=self.env, capture_output=True)


class TestRepository(RepoCase):
    def test_identity_and_base_branch_are_checked(self):
        self.settings(f"REPO={self.repo}", "BASE_BRANCH=main")
        done = self.preflight()
        self.assert_passes(done)
        self.line(done, "OK", f"repository {self.repo}")
        self.line(done, "OK", "git identity set")
        self.line(done, "OK", "base origin/main exists")

    def test_missing_identity_and_base_branch_fail(self):
        self.git("config", "--unset", "user.email")
        self.settings(f"REPO={self.repo}", "BASE_BRANCH=release")
        done = self.preflight()
        self.assert_exit(done, 1)
        self.line(done, "FAIL", "git user.email not set")
        self.line(done, "FAIL", "base origin/release not found")


class TestCiWorkflow(RepoCase):
    def workflow(self, content, name="ci.yml"):
        folder = self.repo / ".github" / "workflows"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(content.encode() if isinstance(content, str) else content)

    def check(self, *lines):
        self.settings(f"REPO={self.repo}", *lines)
        return self.preflight()

    def test_workflow_found_by_literal_name_covers_the_base(self):
        write_executable(self.bin / "python3", "#!/bin/sh\nexit 99\n")
        self.workflow("name: Other\non: push\n", name="a.yml")
        self.workflow('name: "CI (iOS)"\non:\n  pull_request:\n    branches: [main]\n', name="ios.yml")
        done = self.check('CI_WORKFLOW="CI (iOS)"', "BASE_BRANCH=main")
        self.assert_passes(done)
        self.line(done, "OK", "CI ios.yml:", "covered")

    def test_stacked_run_fails_when_only_the_base_is_covered(self):
        self.workflow("name: CI\non:\n  pull_request:\n    branches: [main]\n")
        done = self.check("CI_WORKFLOW=CI", "BASE_BRANCH=main", "MODE=stack", "BRANCH_PREFIX=run/")
        self.assert_exit(done, 1)
        self.line(done, "FAIL", "CI ci.yml: NOT covered", "run/example")

    def test_workflow_without_a_pull_request_trigger_warns(self):
        self.workflow("name: CI\non: push\n")
        done = self.check("CI_WORKFLOW=ci", "BASE_BRANCH=main")
        self.assert_passes(done)
        self.line(done, "WARN", "CI ci.yml: no pull_request trigger")

    def test_branch_check_that_crashes_is_a_fail(self):
        self.workflow(b"name: CI\n# \xff\non: pull_request\n")
        done = self.check("CI_WORKFLOW=ci.yml", "BASE_BRANCH=main")
        self.assert_exit(done, 1)
        line = self.line(done, "FAIL", "CI ci.yml:", "the branch check itself failed")
        self.assertIn("UnicodeDecodeError", line)

    def test_exit_2_without_a_no_trigger_verdict_is_a_fail(self):
        # A copy with no ci-branch-check.py beside it: Python exits 2 for a script it can't open.
        copy = self.root / "preflight.py"
        copy.write_bytes((SCRIPTS / "preflight.py").read_bytes())
        self.workflow("name: CI\non: pull_request\n")
        self.settings(f"REPO={self.repo}", "CI_WORKFLOW=CI", "BASE_BRANCH=main")
        done = subprocess.run(
            [sys.executable, str(copy), str(self.dir)], capture_output=True, text=True, env=self.env, check=False
        )
        self.assert_exit(done, 1)
        self.line(done, "FAIL", "CI ci.yml:", "the branch check itself failed")

    def test_workflow_that_is_not_there_warns(self):
        self.workflow("name: CI\non: pull_request\n")
        done = self.check("CI_WORKFLOW=Release", "BASE_BRANCH=main")
        self.assert_passes(done)
        self.line(done, "WARN", "CI workflow Release not found")

    def test_without_a_base_branch_presence_is_enough(self):
        self.workflow("name: CI\non: push\n")
        done = self.check("CI_WORKFLOW=CI")
        self.assert_passes(done)
        self.line(done, "OK", "CI workflow ci.yml present")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        status = {"/ok": 200, "/locked": 401, "/moved": 302}.get(self.path, 404)
        self.send_response(status)
        if self.path == "/moved":
            self.send_header("Location", "/gone")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


class TestTarget(PreflightCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        cls.url = f"http://127.0.0.1:{server.server_address[1]}"

    def check(self, url):
        self.settings(f"TARGET_URL={url}")
        return self.preflight()

    def test_success_redirect_and_auth_answers_are_reachable(self):
        for path, status in (("/ok", 200), ("/moved", 302), ("/locked", 401)):
            with self.subTest(path=path):
                done = self.check(self.url + path)
                self.assert_passes(done)
                self.line(done, "OK", f"target {self.url}{path} reachable (HTTP {status})")

    def test_not_found_or_no_answer_fails(self):
        with socket.socket() as unused:
            unused.bind(("127.0.0.1", 0))
            closed = f"http://127.0.0.1:{unused.getsockname()[1]}/"
            for url in (self.url + "/gone", closed):
                with self.subTest(url=url):
                    done = self.check(url)
                    self.assert_exit(done, 1)
                    self.line(done, "FAIL", f"target {url} not reachable")


if __name__ == "__main__":
    unittest.main()
