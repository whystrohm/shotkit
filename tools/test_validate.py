#!/usr/bin/env python3
"""Hold `sk validate` to its job as a gate: what must fail does, through the real command."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SK = Path(__file__).resolve().with_name("sk")
WORKED = SK.parent.parent / "skills" / "visual-asset-critic" / "examples" / "worked-run"


class ValidateGateTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="shotkit-validate-test-")
        self.addCleanup(folder.cleanup)
        self.run_dir = Path(folder.name) / "a run"
        shutil.copytree(WORKED, self.run_dir)

    def validate(self, *args):
        return subprocess.run([str(SK), "validate", *map(str, args)], text=True, capture_output=True, check=False)

    def test_a_finished_run_passes_with_the_option_on_either_side(self):
        for args in ((self.run_dir,), (self.run_dir, "--require-accept"), ("--require-accept", self.run_dir)):
            with self.subTest(args=args):
                result = self.validate(*args)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_a_run_with_no_run_json_fails(self):
        (self.run_dir / "run.json").unlink()
        for args in ((), ("--require-accept",)):
            with self.subTest(args=args):
                result = self.validate(self.run_dir, *args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("run.json is missing", result.stdout)

    def test_a_misspelled_option_fails(self):
        result = self.validate(self.run_dir, "--require-acept")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unknown option --require-acept", result.stdout)

    def test_an_option_that_ignores_the_folder_fails(self):
        (self.run_dir / "run.json").unlink()
        for option in ("--examples", "--selftest"):
            with self.subTest(option=option):
                self.assertNotEqual(self.validate(self.run_dir, "--require-accept", option).returncode, 0)

    def test_two_folders_are_refused(self):
        self.assertEqual(self.validate(self.run_dir, self.run_dir).returncode, 2)

    def test_a_canvas_draft_fails_in_plain_words(self):
        path = self.run_dir / "run.json"
        path.write_text(json.dumps({"version": "1.0", "run_id": "board_0", "editorialDraft": "script"}))
        result = self.validate(self.run_dir)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Canvas draft", result.stderr)
        self.assertNotIn("schema", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
