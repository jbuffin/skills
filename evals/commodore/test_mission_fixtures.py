"""Runs the shared cases in `fixtures/mission-files/` against `mission.py list`."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from crew_world import BASE_PATH, host_env

from evals.helpers import run_script

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SCRIPTS = REPO / "skills" / "engineering" / "commodore" / "scripts"
CASES = REPO / "fixtures" / "mission-files" / "cases"

ERROR_CODES = {
    "bad-field",
    "bad-frontmatter",
    "bad-name",
    "checker-is-builder",
    "missing-field",
    "name-mismatch",
    "no-checker",
    "outside-layer",
    "too-large",
    "unreadable",
}
WARNING_CODES = {"builtin-name", "unknown-field"}


def case_names():
    return sorted(p.name for p in CASES.iterdir() if p.is_dir()) if CASES.is_dir() else []


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def without_machine_text(out):
    """Drop every `message` and `path`, as the fixtures README says to compare."""
    for key, drop in (("errors", "message"), ("warnings", "message"), ("missions", "path")):
        if key in out:
            out[key] = [{k: v for k, v in item.items() if k != drop} for item in out[key]]
    return out


class FixtureCases(unittest.TestCase):
    def run_case(self, name):
        tmp = tempfile.mkdtemp(prefix="mission-fixture-")
        self.addCleanup(shutil.rmtree, tmp, True)
        tmp = Path(tmp).resolve()
        case = tmp / "case"
        shutil.copytree(CASES / name, case, symlinks=True)
        meta, expected = read_json(case / "case.json"), read_json(case / "expected.json")
        layers = case / "layers"

        # mission.py takes the built-in directory from its own location.
        scripts = tmp / "skill" / "scripts"
        scripts.mkdir(parents=True)
        for script in ("mission.py", "crew.py", "host_os.py"):
            shutil.copy2(SCRIPTS / script, scripts)
        if (layers / "built-in").is_dir():
            shutil.copytree(layers / "built-in", tmp / "skill" / "missions", symlinks=True)

        xdg, repo = tmp / "xdg", tmp / "repo"
        for label, dest in (("user-global", xdg / "commodore"), ("repo", repo / ".commodore")):
            if (layers / label).is_dir():
                shutil.copytree(layers / label, dest / "missions", symlinks=True)
        env = {"PATH": BASE_PATH, "HOME": str(tmp), "LANG": "en_US.UTF-8", **host_env(tmp)}
        env["XDG_CONFIG_HOME"] = str(xdg)
        env["ADMIRAL_MISSIONS_DIR"] = str(layers / "fleet")
        if meta["admiral"]:
            env["ADMIRAL_SHIP"] = "ship-1"

        proc = run_script(
            scripts / "mission.py",
            "list",
            "--repo-dir",
            str(repo),
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            check=False,
            cwd=tmp,
        )
        self.assertEqual(proc.returncode, expected.pop("exit"), proc.stdout + proc.stderr)
        self.assertEqual(without_machine_text(json.loads(proc.stdout)), expected)


def make_case_test(name):
    def test(self):
        self.run_case(name)

    return test


for _name in case_names():
    setattr(FixtureCases, "test_" + _name.replace("-", "_"), make_case_test(_name))


class Coverage(unittest.TestCase):
    def test_the_cases_cover_every_error_and_warning_code(self):
        self.assertTrue(case_names(), f"no cases in {CASES}")
        errors, warnings = set(), set()
        for name in case_names():
            expected = read_json(CASES / name / "expected.json")
            errors.update(item["code"] for item in expected.get("errors", []))
            warnings.update(item["code"] for item in expected["warnings"])
        self.assertEqual((errors, warnings), (ERROR_CODES, WARNING_CODES))


if __name__ == "__main__":
    unittest.main()
