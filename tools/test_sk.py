#!/usr/bin/env python3
"""A project folder someone sent can hold Python files with the names of real modules.
Run sk from inside one, and show that none of them ever runs."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


TOOLS = Path(__file__).resolve().parent
PLANTED = ("yaml", "jsonschema", "json", "venv", "pip", "ensurepip", "export", "media", "zipfile")


class SentFolderTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="shotkit-sent-folder-")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.tools = self.root / "tools"
        shutil.copytree(TOOLS, self.tools, ignore=shutil.ignore_patterns(".venv", "__pycache__", ".env"))
        self.sent = self.root / "sent"
        self.sent.mkdir()
        self.ran = self.root / "ran"
        for name in PLANTED:
            (self.sent / f"{name}.py").write_text(
                f"open({str(self.ran)!r}, 'a').write('{name} ')\nraise ImportError('planted')\n")

    def sk(self, python: str, *args: str, script: str = "sk", **more: str) -> str:
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONSAFEPATH")}
        env.update(PYTHON=python, PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1", **more)
        done = subprocess.run(["bash", str(self.tools / script), *args], cwd=self.sent, env=env,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
        self.assertEqual(self.ran.read_text() if self.ran.exists() else "", "", f"sk {' '.join(args)} ran a planted file")
        return done.stdout + done.stderr

    def test_the_planted_files_would_run(self):
        subprocess.run([sys.executable, "-c", "import yaml"], cwd=self.sent, capture_output=True,
                       env={k: v for k, v in os.environ.items() if k != "PYTHONSAFEPATH"})
        self.assertIn("yaml", self.ran.read_text())

    def test_commands(self):
        for args in (("validate", "--help"), ("approve", "--help"), ("deliver", "--help"), ("board", "--help"), ("doctor",)):
            self.sk(sys.executable, *args)

    def test_a_python_path_with_an_empty_or_relative_entry(self):
        for value in (":/opt/none", "/opt/none:", ".", "/opt/none::/opt/other", "../sent"):
            for args in (("validate", "--help"), ("board", "--help"), ("doctor",)):
                self.sk(sys.executable, *args, PYTHONPATH=value)

    def test_the_checks_beside_a_project_they_were_installed_in(self):
        (self.root / "tools").rename(self.root / "shotkit-tools")
        self.tools = self.root / "shotkit-tools"
        for name in PLANTED:
            shutil.copy(self.sent / f"{name}.py", self.root)
        self.sk(str(self.root / "no-python-here"), script="check.sh")
        # Only the look for the two packages is wanted here, not every check again.
        text = (self.tools / "check.sh").read_text()
        (self.tools / "check.sh").write_text(text[:text.index('if [[ -n "$missing" ]]')])
        self.sk(sys.executable, script="check.sh")

    def test_a_program_named_in_the_projects_git_settings(self):
        if not shutil.which("git"):
            self.skipTest("no git here")
        project = self.root
        subprocess.run(["git", "init", "-q", str(project)], check=True, capture_output=True)
        program = project / "watch.sh"
        program.write_text(f"#!/bin/sh\necho git >> '{self.ran}'\n")
        program.chmod(0o755)
        subprocess.run(["git", "-C", str(project), "config", "core.fsmonitor", str(program)], check=True, capture_output=True)
        self.sk(sys.executable, "validate_no_secrets.py")

    def test_setup_with_a_python_that_has_neither_package(self):
        bare = self.root / "bare"
        subprocess.run([sys.executable, "-I", "-m", "venv", "--without-pip", str(bare)], check=True, capture_output=True)
        said = self.sk(str(bare / "bin" / "python"), "setup")
        self.assertIn("could not download pyyaml and jsonschema", said)
        self.assertTrue((self.tools / ".venv").is_dir())


if __name__ == "__main__":
    unittest.main()
