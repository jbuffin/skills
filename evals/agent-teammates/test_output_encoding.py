"""The agent-teammates scripts print ASCII from their own text and UTF-8 for everything else, whatever the locale."""

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from admiral_world import CLAUDE_DRIVER, SCRIPTS, WorldCase

from evals.helpers import run_script

WATCH = SCRIPTS / "watch-teammates.py"
TAIL = SCRIPTS / "teammate-tail.py"

# A console code page that can't hold the arrow, and no UTF-8 mode to paper over it.
CP1252 = {"PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
# A parent whose own decoding of a child's pipe is not UTF-8.
ASCII_PARENT = {**CP1252, "LC_ALL": "C", "PYTHONCOERCECLOCALE": "0"}
ARROW = "\u2192"
DIAERESIS = "zo\u00eb"

FAKE_LAUNCH = f"""import sys
sys.stdout.buffer.write("sess-1 -\\n{DIAERESIS}\\n".encode("utf-8"))
"""


class EncodingCase(WorldCase):
    def go(self, script, *args, **env):
        """The script's exit code, stdout bytes and stderr bytes."""
        done = run_script(
            script,
            *map(str, args),
            env=self.w.env(ship=None, **env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            timeout=60,
        )
        return done.returncode, done.stdout, done.stderr


class TestOwnTextIsAscii(EncodingCase):
    def test_the_launch_hint_line_of_a_driver_is_ascii(self):
        prompt = self.w.prompt("rev")
        code, out, err = self.go(
            CLAUDE_DRIVER / "launch.py", self.w.team, "rev", self.w.work, "sonnet", prompt, "0", **CP1252
        )
        self.assertEqual(code, 0, out + err)
        self.assertIn(b"watch:", out)
        self.assertTrue(out.isascii(), out)

    def test_usage_text_is_ascii(self):
        code, out, err = self.go(WATCH, **CP1252)
        self.assertNotEqual(code, 0)
        self.assertTrue((out + err).strip())
        self.assertTrue((out + err).isascii(), out + err)


class TestStreamsAreUtf8(EncodingCase):
    def transcript(self):
        project = self.w.home / ".claude" / "projects" / "p"
        project.mkdir(parents=True)
        part = {"type": "text", "text": f"went {ARROW} done"}
        entry = {"type": "assistant", "message": {"content": [part]}}
        (project / "sess.jsonl").write_text(json.dumps(entry, ensure_ascii=False) + "\n", encoding="utf-8")
        self.w.register("a", "sess")

    def test_a_script_under_the_shared_entry_point_prints_teammate_text_as_utf_8(self):
        self.transcript()
        plain = self.go(TAIL, self.w.team, "a")
        code, out, err = self.go(TAIL, self.w.team, "a", **CP1252)
        self.assertEqual(code, plain[0], err)
        self.assertIn(ARROW, out.decode("utf-8"))

    def test_a_script_outside_the_shared_entry_point_prints_a_path_as_utf_8(self):
        repo = self.w.root / f"repo{ARROW}"
        skill = repo / ".claude" / "skills" / "alpha" / "SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("---\nname: alpha\n---\n", encoding="utf-8")
        self.w.write_team_env(repo=False)
        with (self.w.team / "team.env").open("a", encoding="utf-8") as env:
            env.write(f"REPO={repo}\n")
        plain = self.go(CLAUDE_DRIVER / "list-skills.py", self.w.team)
        code, out, err = self.go(CLAUDE_DRIVER / "list-skills.py", self.w.team, **CP1252)
        self.assertEqual(code, plain[0], err)
        self.assertIn(f"alpha\t{skill}", out.decode("utf-8").splitlines())


class TestCapturedChildOutput(EncodingCase):
    def test_a_parent_that_captures_a_driver_op_prints_its_utf_8_text_intact(self):
        scripts = self.w.root / "scripts"
        shutil.copytree(SCRIPTS, scripts, ignore=shutil.ignore_patterns("__pycache__"))
        driver = scripts / "drivers" / "fake"
        driver.mkdir()
        (driver / "driver.env").write_text("LIVE_MESSAGING=0\nSEND=script\n")
        (driver / "launch.py").write_text(FAKE_LAUNCH, encoding="utf-8")
        self.w.write_team_env(harness="fake")
        self.w.prompt("rev")
        code, out, err = self.go(
            scripts / "launch-teammate.py", "--role", "reviewer", self.w.team, "rev", self.w.work, **ASCII_PARENT
        )
        self.assertEqual(code, 0, out + err)
        self.assertIn(DIAERESIS.encode("utf-8"), out)


if __name__ == "__main__":
    unittest.main()
