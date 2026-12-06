import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"
GUARD_TERMS = (
    "Swift",
    "AppKit",
    "WebKit",
    "Package.swift",
    "Godot",
    "GDScript",
    "gdUnit",
    "Lua",
    "Vitest",
)
ALLOWED_TOOLS = "allowed-tools: Bash(${CLAUDE_SKILL_DIR}/notes.sh *)"


def git_common_dir(root):
    dot_git = root / ".git"
    if not dot_git.is_file():
        return dot_git
    git_dir = root / dot_git.read_text(encoding="utf-8").removeprefix("gitdir:").strip()
    commondir = git_dir / "commondir"
    return git_dir / commondir.read_text(encoding="utf-8").strip() if commondir.is_file() else git_dir


def local_guard_terms(root):
    """The repo's own names to keep out of the skills, one per line in guard-terms.txt in its git folder, which is never committed."""
    path = git_common_dir(root) / "guard-terms.txt"
    if not path.is_file():
        return ()
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return tuple(line for line in lines if line and not line.startswith("#"))


def guard_pattern(terms):
    return re.compile("|".join(rf"(?<!\w){re.escape(term)}(?!\w)" for term in terms))


def prose_lines(text):
    fenced = False
    for number, line in enumerate(text.splitlines(), start=1):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced:
            yield number, line


def frontmatter(text):
    lines = text.splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        return []
    return lines[1 : lines.index("---", 1)]


class LocalGuardTermsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.common = self.tmp / "repo" / ".git"
        self.common.mkdir(parents=True)

    def test_a_checkout_reads_the_terms_file_in_its_git_folder(self):
        (self.common / "guard-terms.txt").write_text("# names\nalpha\n\nsrc/beta\n", encoding="utf-8")
        self.assertEqual(local_guard_terms(self.tmp / "repo"), ("alpha", "src/beta"))

    def test_a_linked_worktree_reads_the_terms_file_in_the_common_git_folder(self):
        (self.common / "guard-terms.txt").write_text("alpha\n", encoding="utf-8")
        git_dir = self.common / "worktrees" / "feat"
        git_dir.mkdir(parents=True)
        (git_dir / "commondir").write_text("../..\n", encoding="utf-8")
        worktree = self.tmp / "repo" / ".claude" / "worktrees" / "feat"
        worktree.mkdir(parents=True)
        (worktree / ".git").write_text(f"gitdir: {git_dir}\n", encoding="utf-8")
        self.assertEqual(local_guard_terms(worktree), ("alpha",))

    def test_without_a_terms_file_there_are_no_local_terms(self):
        self.assertEqual(local_guard_terms(self.tmp / "repo"), ())


class SharedSkillTests(unittest.TestCase):
    def test_shared_skills_name_no_project_specifics_outside_fenced_code(self):
        skill_files = sorted(SKILLS.glob("*/SKILL.md"))
        self.assertTrue(skill_files)
        guard = guard_pattern(GUARD_TERMS + local_guard_terms(ROOT))
        found = []
        for path in skill_files:
            for number, line in prose_lines(path.read_text(encoding="utf-8")):
                found += [f"{path.relative_to(SKILLS)}:{number}: {match.group()}" for match in guard.finditer(line)]
        self.assertEqual(found, [])

    def test_a_skill_with_notes_inserts_them_in_its_last_section(self):
        skills = sorted(path.parent for path in SKILLS.glob("*/notes.sh"))
        self.assertTrue(skills)
        for skill in skills:
            with self.subTest(skill.name):
                text = (skill / "SKILL.md").read_text(encoding="utf-8")
                self.assertIn(ALLOWED_TOOLS, frontmatter(text))
                heading, _, body = text.rpartition("\n## ")[2].partition("\n")
                self.assertEqual(heading, "This project")
                self.assertEqual(body.strip(), f'!`${{CLAUDE_SKILL_DIR}}/notes.sh "${{CLAUDE_PROJECT_DIR}}" {skill.name}`')


if __name__ == "__main__":
    unittest.main()
