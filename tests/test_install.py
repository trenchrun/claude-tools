import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "install.sh"


class InstallTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(os.path.realpath(folder.name))
        self.repo = self.tmp / "repo"
        (self.repo / "scripts").mkdir(parents=True)
        shutil.copy2(SCRIPT, self.repo / "scripts" / "install.sh")
        for name in ("a", "b"):
            (self.repo / "skills" / name).mkdir(parents=True)
            (self.repo / "skills" / name / "SKILL.md").write_text(f"{name}\n", encoding="utf-8")
        (self.repo / "skills" / "c").mkdir()
        self.home = self.tmp / "home"
        self.skills = self.home / ".claude" / "skills"
        (self.home / ".claude").mkdir(parents=True)

    def install(self, **env):
        env = {"PATH": os.environ["PATH"], "HOME": str(self.home), **env}
        return subprocess.run([str(self.repo / "scripts" / "install.sh")], env=env, capture_output=True, text=True, timeout=30)

    def assertLinked(self, *names):
        for name in names:
            link = self.skills / name
            self.assertTrue(link.is_symlink(), link)
            self.assertEqual(os.readlink(link), str(self.repo / "skills" / name))

    def test_skills_with_a_skill_file_are_linked_into_the_default_config(self):
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLinked("a", "b")
        self.assertEqual(sorted(os.listdir(self.skills)), ["a", "b"])

    def test_the_config_dir_variable_gets_no_links(self):
        other = self.tmp / "other-config"
        other.mkdir()
        result = self.install(CLAUDE_CONFIG_DIR=str(other))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLinked("a", "b")
        self.assertEqual(os.listdir(other), [])

    def test_a_missing_default_config_fails_and_links_nothing(self):
        (self.home / ".claude").rmdir()
        result = self.install()
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"install: {self.home / '.claude'} does not exist; run claude once first.", result.stderr)
        self.assertEqual(os.listdir(self.home), [])

    def test_an_entry_that_is_not_a_link_is_left_alone_and_fails_the_run_after_the_rest(self):
        entry = self.skills / "a"
        entry.mkdir(parents=True)
        (entry / "SKILL.md").write_text("mine\n", encoding="utf-8")
        result = self.install()
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"{entry} exists and isn't a link; left alone.", result.stderr)
        self.assertFalse(entry.is_symlink())
        self.assertEqual((entry / "SKILL.md").read_text(encoding="utf-8"), "mine\n")
        self.assertLinked("b")

    def test_a_rerun_replaces_its_links_and_leaves_other_links_alone(self):
        other = self.skills / "other"
        self.skills.mkdir()
        other.symlink_to(self.tmp)
        self.assertEqual(self.install().returncode, 0)
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLinked("a", "b")
        self.assertEqual(sorted(os.listdir(self.skills)), ["a", "b", "other"])
        self.assertEqual(os.readlink(other), str(self.tmp))


if __name__ == "__main__":
    unittest.main()
