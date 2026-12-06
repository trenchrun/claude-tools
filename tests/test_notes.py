import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "skills" / "tdd" / "notes.sh"
NOTES = "### Policy\n\n- Unit tests: `tests/`.\n\n\tTabs, trailing spaces   \nand no final newline"


class NotesTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(os.path.realpath(folder.name))
        self.project = self.tmp / "project"
        self.notes = self.project / ".claude" / "skill-notes"
        self.notes.mkdir(parents=True)

    def run_notes(self, *args):
        env = {"PATH": os.environ["PATH"], "HOME": str(self.tmp)}
        return subprocess.run([str(SCRIPT), *args], env=env, capture_output=True, timeout=10)

    def assertOneLine(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count(b"\n"), 1, result.stdout)
        self.assertTrue(result.stdout.endswith(b"\n"), result.stdout)
        return result.stdout.decode()

    def test_a_notes_file_is_printed_byte_for_byte(self):
        (self.notes / "tdd.md").write_bytes(NOTES.encode())
        result = self.run_notes(str(self.project), "tdd")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, NOTES.encode())

    def test_without_a_notes_file_one_line_names_the_skill(self):
        line = self.assertOneLine(self.run_notes(str(self.project), "plan-feature"))
        self.assertIn("plan-feature", line)

    def test_the_skill_name_selects_the_file(self):
        (self.notes / "plan-feature.md").write_text("plan-feature notes\n", encoding="utf-8")
        line = self.assertOneLine(self.run_notes(str(self.project), "tdd"))
        self.assertNotIn("plan-feature notes", line)
        self.assertIn("tdd", line)

    def test_malformed_calls_print_one_line_and_nothing_outside_the_notes_folder(self):
        (self.project / ".claude" / "x.md").write_text("outside\n", encoding="utf-8")
        (self.notes / "tdd.md").write_text("tdd notes\n", encoding="utf-8")
        calls = {
            "one argument": [str(self.project)],
            "three arguments": [str(self.project), "tdd", "extra"],
            "an empty project dir": ["", "tdd"],
            "a path as the skill": [str(self.project), "../x"],
            "an empty skill": [str(self.project), ""],
        }
        for name, args in calls.items():
            with self.subTest(name):
                line = self.assertOneLine(self.run_notes(*args))
                self.assertNotIn("outside", line)
                self.assertNotIn("tdd notes", line)

    @unittest.skipIf(os.geteuid() == 0, "root reads a file of mode 000")
    def test_an_unreadable_notes_file_is_named_in_one_line(self):
        notes = self.notes / "tdd.md"
        notes.write_text("secret\n", encoding="utf-8")
        notes.chmod(0)
        self.addCleanup(notes.chmod, 0o644)
        line = self.assertOneLine(self.run_notes(str(self.project), "tdd"))
        self.assertIn(str(notes), line)
        self.assertNotIn("secret", line)


if __name__ == "__main__":
    unittest.main()
