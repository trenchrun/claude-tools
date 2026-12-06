import csv
import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "skills" / "run-plan" / "run_plan.sh"
PROTOCOL = (ROOT / "skills" / "run-plan" / "protocol.md").read_text(encoding="utf-8").strip()
FAKE_CLAUDE = Path(__file__).resolve().parent / "fake_claude"
PLAN = "feature-plans/feat"
TRAILER = "Co-Authored-By: Claude <noreply@anthropic.com>"
GIT_ENV = {
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_AUTHOR_DATE": "2026-01-01T12:00:00Z",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
    "GIT_COMMITTER_DATE": "2026-01-01T12:00:00Z",
}
GATE = """
[[gates]]
name = "tests"
run = "true"
"""
LAUNCH = """
[approval]
option = "--launch"
approved_by_default = false
help = "approves the launches the steps specify"
approved = "Launches are approved."
gated = "Each launch is a gate."
"""
REVIEW_GATES = """
[review_gates]
help = "passes the reviews on the sessions' own checks"
on = "Reviews are gates."
off = "Review gates are off."
"""
END_CHECKS = """
[end_checks]
section = "In-game checks"
"""


def done(body=f"Adds the feature.\n\n{TRAILER}", run=None, session="s1"):
    reply = {"session_id": session, "result": f"The step is done.\n\nstatus: DONE\n---\n{body}\n"}
    if run:
        reply["run"] = run
    return reply


def needs_input(body, session="s1"):
    return {"session_id": session, "result": f"status: NEEDS_INPUT\n---\n{body}\n"}


class RunPlanTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(os.path.realpath(folder.name))
        self.repo = self.tmp / "repo"
        for name in ("bin", "home", "state"):
            (self.tmp / name).mkdir()
        (self.tmp / "bin" / "claude").symlink_to(FAKE_CLAUDE)
        self.env = {
            "PATH": f"{self.tmp / 'bin'}:{os.environ['PATH']}",
            "HOME": str(self.tmp / "home"),
            "FAKE_CLAUDE_LOG": str(self.tmp / "calls.jsonl"),
            "FAKE_CLAUDE_STATE": str(self.tmp / "state"),
            "FAKE_CLAUDE_SCRIPT": str(self.tmp / "replies.json"),
            "FAKE_CLAUDE_PLUGINS": str(self.tmp / "plugins.json"),
            **GIT_ENV,
        }
        self.replies([])
        self.plugins("[]")

    def git(self, *args, cwd=None):
        result = subprocess.run(["git", *args], cwd=cwd or self.repo, env=self.env, capture_output=True, text=True, check=True)
        return result.stdout.strip()

    def make_repo(self, config, plan=PLAN, steps=("# Step 1: Add the feature\n",)):
        self.repo.mkdir()
        self.git("init", "--quiet", "-b", "main")
        if config is not None:
            (self.repo / ".claude").mkdir()
            (self.repo / ".claude" / "run-plan.toml").write_text(config, encoding="utf-8")
        plan_dir = self.repo / plan
        plan_dir.mkdir(parents=True)
        (plan_dir / "summary.md").write_text("# The plan\n", encoding="utf-8")
        for number, text in enumerate(steps, 1):
            (plan_dir / f"step{number}.md").write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "--quiet", "-m", "Start")

    def replies(self, replies):
        (self.tmp / "replies.json").write_text(json.dumps(replies), encoding="utf-8")

    def plugins(self, text):
        (self.tmp / "plugins.json").write_text(text, encoding="utf-8")

    def run_plan(self, *args):
        return subprocess.run(
            [str(SCRIPT), *args], cwd=self.repo, env=self.env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60
        )

    def calls(self):
        log = self.tmp / "calls.jsonl"
        if not log.exists():
            return []
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]

    def worktree(self, run_id="feat"):
        return self.repo / ".claude" / "worktrees" / run_id

    def run_dir(self, run_id="feat"):
        return self.repo / ".git" / "plan-runs" / run_id

    def message(self, ref):
        return self.git("log", "-1", "--format=%B", ref)

    def ledger(self):
        with open(self.run_dir() / "usage.tsv", encoding="utf-8", newline="") as file:
            return list(csv.DictReader(file, delimiter="\t"))

    def assertExit(self, result, code):
        self.assertEqual(result.returncode, code, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}")


def system_prompt(call):
    argv = call["argv"]
    return argv[argv.index("--append-system-prompt") + 1]


def resumed(call):
    argv = call["argv"]
    return argv[argv.index("--resume") + 1] if "--resume" in argv else None


def flag(call, name):
    argv = call["argv"]
    return argv[argv.index(name) + 1]


def model_and_effort(call):
    return flag(call, "--model"), flag(call, "--effort")


class CommitTests(RunPlanTestCase):
    def test_a_done_step_is_committed_with_its_title_and_body_and_the_run_lists_the_commits(self):
        self.make_repo('finish = "Review the commits on {branch}, then push."\n' + GATE)
        self.replies([done(run="echo one > one.txt")])
        result = self.run_plan(PLAN)
        self.assertExit(result, 0)
        self.assertEqual(self.message("worktree-feat"), f"Step 1: Add the feature\n\nAdds the feature.\n\n{TRAILER}")
        commit = self.git("log", "-1", "--format=%h", "worktree-feat")
        self.assertIn(f"run_plan: commits on worktree-feat:\n  {commit} Step 1: Add the feature\n", result.stdout)
        self.assertTrue(result.stdout.rstrip().endswith("Review the commits on worktree-feat, then push."))


class GateTests(RunPlanTestCase):
    def test_gates_run_in_order_and_a_failure_undoes_the_commit_and_goes_back_to_the_session(self):
        record = self.tmp / "gates.txt"
        self.make_repo(
            f"""
[[gates]]
name = "lint"
run = 'echo "lint $RUN_PLAN_BRANCH" >> {record}'

[[gates]]
name = "unit tests"
run = 'echo "unit tests $RUN_PLAN_BRANCH" >> {record}; echo "boom in the tests"; [ -f fixed.txt ]'

[[gates]]
name = "build"
run = 'echo "build $RUN_PLAN_BRANCH" >> {record}'
"""
        )
        self.replies([done(run="echo one > one.txt"), done(run="touch fixed.txt")])
        result = self.run_plan(PLAN)
        self.assertExit(result, 0)
        self.assertEqual(
            record.read_text(encoding="utf-8").splitlines(),
            [f"{name} worktree-feat" for name in ("lint", "unit tests", "lint", "unit tests", "build")],
        )
        resend = self.calls()[1]
        self.assertIn("--resume", resend["argv"])
        self.assertEqual(resend["argv"][resend["argv"].index("--resume") + 1], "s1")
        self.assertTrue(
            resend["stdin"].startswith(
                "The gate's unit tests failed (exit 1) on the step's changes. The last lines of its output:\nboom in the tests\n"
            ),
            resend["stdin"],
        )
        self.assertTrue((self.run_dir() / "step1.1.gate-unit-tests.log").exists())
        self.assertEqual(self.git("rev-list", "--count", "main..worktree-feat"), "1")

    def test_the_third_failure_in_a_row_is_a_relay_gate(self):
        self.make_repo('[[gates]]\nname = "tests"\nrun = "false"\n')
        self.replies([done(run="echo one > one.txt"), done(), done()])
        result = self.run_plan("--relay", PLAN)
        self.assertExit(result, 3)
        self.assertEqual(len(self.calls()), 3)
        gate = (self.run_dir() / "gate.md").read_text(encoding="utf-8")
        self.assertTrue(gate.startswith("# Step 1: the gate failed 3 times\n\nThe gate's tests failed (exit 1)"), gate)
        self.assertEqual(self.git("rev-list", "--count", "main..worktree-feat"), "0")


class RelayTests(RunPlanTestCase):
    def test_a_needs_input_report_waits_at_a_gate_and_the_answer_resumes_the_session(self):
        self.make_repo(GATE)
        self.replies([needs_input("Which colour?\n- Blue (recommended)\n- Red"), done()])
        result = self.run_plan("--relay", PLAN)
        self.assertExit(result, 3)
        gate = self.run_dir() / "gate.md"
        self.assertEqual(
            gate.read_text(encoding="utf-8"),
            "# Step 1: needs input\n\nWhich colour?\n- Blue (recommended)\n- Red\n\nDefault answer: Take your recommendation.\n",
        )
        self.assertIn(f"run_plan: waiting at a gate ({gate}); resume with --relay --from 1 --answer '<answer>'.", result.stdout)

        result = self.run_plan("--relay", "--from", "1", "--answer", "Red", PLAN)
        self.assertExit(result, 0)
        answer = self.calls()[1]
        self.assertEqual(answer["stdin"], "Red")
        self.assertEqual(answer["argv"][answer["argv"].index("--resume") + 1], "s1")
        self.assertFalse(gate.exists())

    def test_an_existing_worktree_is_a_start_up_question_that_yes_answers(self):
        self.make_repo(GATE)
        self.git("worktree", "add", "--quiet", "-b", "worktree-feat", str(self.worktree()), "main")
        self.replies([done()])
        result = self.run_plan("--relay", PLAN)
        self.assertExit(result, 4)
        self.assertIn(f"Worktree {self.worktree()} exists. Run from step 1 in it? Rerun with --yes to go ahead.", result.stderr)
        self.assertEqual(self.calls(), [])

        result = self.run_plan("--relay", "--yes", PLAN)
        self.assertExit(result, 0)
        self.assertEqual(len(self.calls()), 1)


class PlanFolderTests(RunPlanTestCase):
    GROUPED = 'plan_folder = "plans/{group}/{id}"\nrun_id = "{group}-{id}"\n' + GATE

    def test_group_plans_name_the_worktree_branch_and_run_folder_with_the_run_id(self):
        self.make_repo(self.GROUPED, plan="plans/Bags/sort")
        self.replies([done(run="echo one > one.txt")])
        result = self.run_plan("plans/Bags/sort")
        self.assertExit(result, 0)
        worktree = self.worktree("Bags-sort")
        self.assertEqual(self.calls()[0]["cwd"], str(worktree))
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "HEAD", cwd=worktree), "worktree-Bags-sort")
        self.assertTrue((self.run_dir("Bags-sort") / "step1.1.json").exists())

    def test_a_folder_outside_the_pattern_is_refused(self):
        self.make_repo(self.GROUPED, plan="plans/Bags/sort")
        for folder in ("plans/Bags", "plans/Bags/sort/extra", "feature-plans/Bags/sort"):
            with self.subTest(folder=folder):
                result = self.run_plan(folder)
                self.assertExit(result, 1)
                self.assertIn(f"is not a plan folder like {self.repo}/plans/<group>/<id>.", result.stderr)
        self.assertFalse((self.repo / ".claude" / "worktrees").exists())


class BaseTests(RunPlanTestCase):
    def test_a_remote_base_is_fetched_before_the_worktree_branches_from_it(self):
        self.make_repo('base = "origin/main"\n' + GATE)
        remote, other = self.tmp / "remote.git", self.tmp / "other"
        self.git("init", "--quiet", "--bare", "-b", "main", str(remote))
        self.git("remote", "add", "origin", str(remote))
        self.git("push", "--quiet", "origin", "main")
        self.git("clone", "--quiet", str(remote), str(other))
        self.git("commit", "--quiet", "--allow-empty", "-m", "Remote work", cwd=other)
        self.git("push", "--quiet", "origin", "main", cwd=other)
        self.replies([done()])
        result = self.run_plan(PLAN)
        self.assertExit(result, 0)
        self.assertEqual(self.git("rev-parse", "worktree-feat"), self.git("rev-parse", "HEAD", cwd=other))


class SetupTests(RunPlanTestCase):
    def test_setup_commands_run_in_the_worktree_in_order(self):
        record = self.tmp / "setup.txt"
        self.make_repo(
            f"""
[[setup]]
name = "first"
run = 'echo "first $(pwd -P)" >> {record}'

[[setup]]
name = "second"
run = 'echo "second $(pwd -P)" >> {record}'
"""
            + GATE
        )
        self.replies([done()])
        self.assertExit(self.run_plan(PLAN), 0)
        self.assertEqual(record.read_text(encoding="utf-8").splitlines(), [f"first {self.worktree()}", f"second {self.worktree()}"])

    def test_a_failing_setup_command_stops_the_run_and_names_its_log(self):
        self.make_repo('[[setup]]\nname = "npm ci"\nrun = "echo no network; exit 5"\n' + GATE)
        result = self.run_plan(PLAN)
        self.assertExit(result, 1)
        log = self.run_dir() / "setup-npm-ci.log"
        self.assertIn(f"run_plan: setup 'npm ci' failed (exit 5); see {log}.", result.stderr)
        self.assertEqual(log.read_text(encoding="utf-8"), "no network\n")
        self.assertEqual(self.calls(), [])


class ApprovalTests(RunPlanTestCase):
    def first_message(self, *args):
        self.replies([done()])
        (self.tmp / "state" / "count").unlink(missing_ok=True)
        self.assertExit(self.run_plan("--yes", *args, PLAN), 0)
        return self.calls()[-1]["stdin"]

    def test_an_option_that_approves_sends_the_approved_sentence_only_when_given(self):
        self.make_repo(GATE + LAUNCH)
        self.assertIn("Launches are approved.", self.first_message("--launch"))
        self.assertIn("Each launch is a gate.", self.first_message())

    def test_an_option_that_gates_sends_the_gated_sentence_only_when_given(self):
        self.make_repo(GATE + LAUNCH.replace("--launch", "--no-windows").replace("= false", "= true"))
        self.assertIn("Each launch is a gate.", self.first_message("--no-windows"))
        self.assertIn("Launches are approved.", self.first_message())


class ReviewGatesTests(RunPlanTestCase):
    def test_review_gates_are_on_unless_the_option_turns_them_off(self):
        self.make_repo(GATE + REVIEW_GATES)
        self.replies([done(), done()])
        self.assertExit(self.run_plan(PLAN), 0)
        self.assertExit(self.run_plan("--yes", "--no-review-gates", PLAN), 0)
        on, off = (call["stdin"] for call in self.calls())
        self.assertIn("Reviews are gates.", on)
        self.assertIn("Review gates are off.", off)

    def test_with_review_gates_off_a_done_reports_page_is_copied_kept_out_of_the_commit_and_listed(self):
        self.make_repo(GATE + REVIEW_GATES)
        page_dir = self.tmp / "review-page"
        make_page = f"mkdir -p {page_dir} && echo '<img src=shot.png>' > {page_dir}/page.html && echo png > {page_dir}/shot.png"
        body = f"Adds the page.\nreview: {page_dir}/page.html\n\n{TRAILER}"
        self.replies([done(body, run=f"{make_page} && echo one > one.txt")])
        result = self.run_plan("--no-review-gates", PLAN)
        self.assertExit(result, 0)
        copy = self.run_dir() / "review" / "step1.1"
        self.assertEqual(sorted(path.name for path in copy.iterdir()), ["page.html", "shot.png"])
        self.assertEqual(self.message("worktree-feat"), f"Step 1: Add the feature\n\nAdds the page.\n\n{TRAILER}")
        self.assertIn(f"run_plan: review pages passed without a gate (--no-review-gates):\n  step 1: {copy}/page.html\n", result.stdout)


class UsageTests(RunPlanTestCase):
    def test_options_the_config_does_not_offer_are_usage_errors(self):
        self.make_repo(GATE)
        for option in ("--launch", "--no-review-gates", "--bogus"):
            with self.subTest(option=option):
                result = self.run_plan(option, PLAN)
                self.assertExit(result, 1)
                self.assertTrue(result.stderr.startswith("Usage: run_plan.sh [--from <step>] [--to <step>] [--budget <usd>]"))
                self.assertIn(" feature-plans/<id>\n", result.stderr)

    def test_an_unknown_effort_or_an_empty_model_is_refused_before_the_run(self):
        self.make_repo(GATE)
        for args in (("--effort", "extreme"), ("--model", "")):
            with self.subTest(option=args[0]):
                result = self.run_plan(*args, PLAN)
                self.assertExit(result, 1)
                self.assertTrue(result.stderr.startswith(f"run_plan: {args[0]} "), result.stderr)
        self.assertFalse((self.repo / ".claude" / "worktrees").exists())

    def test_the_usage_line_shows_the_options_the_config_offers(self):
        self.make_repo(GATE + LAUNCH + REVIEW_GATES)
        result = self.run_plan("--bogus", PLAN)
        self.assertExit(result, 1)
        self.assertTrue(result.stderr.startswith("Usage: run_plan.sh [--from <step>] [--to <step>] [--launch] [--no-review-gates]"))


class EndChecksTests(RunPlanTestCase):
    def test_checks_are_kept_out_of_the_commits_and_listed_in_step_order_with_the_step_files_section_as_fallback(self):
        self.make_repo(
            GATE + END_CHECKS,
            steps=(
                "# Step 1: Bags\n",
                "# Step 2: Map\n\n## In-game checks\n\n- Check the map.\n\n## Notes\nNot a check.\n",
                "# Step 3: Docs\n",
            ),
        )
        self.replies(
            [
                done(f"Adds bags.\n\n{TRAILER}\n\nIn-game checks:\n- Open the bag.", run="echo bag > bag.txt", session="s1"),
                done(f"Adds the map.\n\n{TRAILER}", session="s2"),
                done(f"Adds docs.\n\n{TRAILER}", session="s3"),
            ]
        )
        result = self.run_plan(PLAN)
        self.assertExit(result, 0)
        self.assertEqual(self.message("worktree-feat"), f"Step 1: Bags\n\nAdds bags.\n\n{TRAILER}")
        listing = (
            "## Step 1: Bags\n\n- Open the bag.\n\n"
            "## Step 2: Map\n\nThe session's report had no In-game checks section; these are step2.md's.\n\n- Check the map.\n\n"
            "## Step 3: Docs\n\nNone.\n"
        )
        checks = self.run_dir() / "in-game-checks.md"
        self.assertEqual(checks.read_text(encoding="utf-8"), listing)
        self.assertIn(f"run_plan: In-game checks of the steps run (also in {checks}):\n\n{listing}", result.stdout)


class SessionTests(RunPlanTestCase):
    def test_every_session_gets_the_protocol_and_this_projects_lines_in_its_system_prompt(self):
        self.make_repo(
            '[[gates]]\nname = "lint"\nrun = "true"\n' + GATE + END_CHECKS,
            steps=("# Step 1: One\n", "# Step 2: Two\n"),
        )
        self.replies([needs_input("Which?"), done(session="s1"), done(session="s2")])
        self.assertExit(self.run_plan("--relay", PLAN), 3)
        self.assertExit(self.run_plan("--relay", "--from", "1", "--answer", "", PLAN), 0)
        expected = f"{PROTOCOL}\n\nThis project's gate runs: lint, tests.\nThis project's end-of-run checks section: In-game checks."
        calls = self.calls()
        self.assertEqual(len(calls), 3)
        for call in calls:
            self.assertEqual(system_prompt(call), expected)
        self.assertTrue(
            calls[2]["stdin"].startswith(
                f"Implement step 2 of the plan {PLAN} (step2.md) with the autonomous-developer skill, as an unattended run:"
            )
        )


class ConfigErrorTests(RunPlanTestCase):
    def assertStoppedBeforeTheRun(self, result, error):
        self.assertExit(result, 1)
        self.assertTrue(result.stderr.startswith(f"run_plan: {self.repo}/.claude/run-plan.toml: {error}"), result.stderr)
        self.assertFalse((self.repo / ".claude" / "worktrees").exists())
        self.assertFalse((self.repo / ".git" / "plan-runs").exists())
        self.assertEqual(self.calls(), [])

    def test_a_missing_config_stops_the_run_before_any_worktree_or_run_folder(self):
        self.make_repo(None)
        result = self.run_plan(PLAN)
        self.assertStoppedBeforeTheRun(result, "no such file")
        self.assertIn("config.md", result.stderr)

    def test_a_bad_config_stops_the_run_before_any_worktree_or_run_folder(self):
        self.make_repo('plan_folder = "plans"\n' + GATE)
        self.assertStoppedBeforeTheRun(self.run_plan(PLAN), "plan_folder:")


class DescribeTests(RunPlanTestCase):
    def test_describe_prints_the_plan_folder_options_gates_checks_and_example_from_the_config(self):
        self.make_repo(
            'plan_folder = "plans/{group}/{id}"\nrun_id = "{group}-{id}"\nnotification_example = "step 3: check the bags"\n'
            + '[[gates]]\nname = "lint"\nrun = "scripts/lint.sh"\n'
            + GATE
            + LAUNCH
            + REVIEW_GATES
            + END_CHECKS
            + '[sessions]\nmodel = "sonnet"\nfollowup_effort = "medium"\n'
        )
        result = self.run_plan("--describe")
        self.assertExit(result, 0)
        lines = result.stdout.splitlines()
        self.assertEqual(lines[:2], ["plan folder: plans/<group>/<id> (run id: <group>-<id>)", "options:"])
        options = [line for line in lines if line.startswith("  --")]
        self.assertEqual(
            [line.split(":")[0].strip() for line in options],
            [
                "--from <step>", "--to <step>", "--launch", "--no-review-gates", "--budget <usd>", "--effort <level>", "--model <name>",
                "--relay", "--answer <text>", "--yes",
            ],
        )
        self.assertIn(
            "  --effort <level>: the implementation sessions' effort (low, medium, high, xhigh, max), high by default;"
            " follow-up sessions: medium",
            options,
        )
        self.assertIn(
            "  --model <name>: the implementation sessions' model, sonnet by default; follow-up sessions: the implementation sessions'",
            options,
        )
        self.assertIn("  --launch: approves the launches the steps specify", options)
        self.assertIn("  --no-review-gates: passes the reviews on the sessions' own checks", options)
        gates = lines.index("gates:")
        self.assertEqual(lines[gates + 1 : gates + 3], ["  lint: scripts/lint.sh", "  tests: true"])
        self.assertTrue(lines[gates + 3].startswith("end-of-run checks: In-game checks: listed when the run ends."))
        self.assertEqual(lines[gates + 4 :], ["notification example: step 3: check the bags"])
        self.assertFalse((self.repo / ".claude" / "worktrees").exists())

    def test_a_minimal_config_describes_the_built_in_options_and_no_checks(self):
        self.make_repo(GATE)
        lines = self.run_plan("--describe").stdout.splitlines()
        self.assertEqual(lines[0], "plan folder: feature-plans/<id> (run id: <id>)")
        self.assertEqual(len([line for line in lines if line.startswith("  --")]), 8)
        self.assertFalse(any(line.startswith("end-of-run checks:") for line in lines))
        self.assertEqual(lines[-1], "notification example: step 2: review the settings page")


def usage(input_tokens, cache_write, cache_read, output):
    return {
        "input_tokens": input_tokens,
        "cache_creation_input_tokens": cache_write,
        "cache_read_input_tokens": cache_read,
        "output_tokens": output,
    }


def reading(five_hour, weekly=0.77):
    return {"five_hour": five_hour, "weekly": weekly}


class TokenReportTests(RunPlanTestCase):
    def test_a_relay_run_with_a_gate_reports_the_5_hour_limit_used_and_the_steps_tokens_across_both_processes(self):
        self.make_repo(GATE)
        self.replies(
            [
                {**needs_input("Which colour?"), "usage": [usage(800, 48000, 0, 1000)], "limits": [reading(0.61), reading(0.62)]},
                {"session_id": "s1", "result": "Still working.", "usage": [usage(100, 5000, 150000, 2000)], "limits": [reading(0.63)]},
                {
                    **done(run="echo one > one.txt"),
                    "usage": [usage(200, 1800, 220000, 3000)],
                    "limits": [reading(0.63), reading(0.65, weekly=0.78)],
                },
            ]
        )
        self.assertExit(self.run_plan("--relay", PLAN), 3)
        result = self.run_plan("--relay", "--from", "1", "--answer", "Red", PLAN)
        self.assertExit(result, 0)
        ledger = [(row["call"], row["session"], float(row["limit_used"])) for row in self.ledger()]
        self.assertEqual(ledger, [("1", "s1", 1), ("2", "s1", 0), ("3", "s1", 2)])
        self.assertIn(
            "run_plan: step 1, session call 3 ended: DONE, 5-hour limit +2% (now 65%, weekly 78%), 0 permission denials\n",
            result.stdout,
        )
        step = (
            "run_plan: step 1 tokens, implementation: 3 calls, context 48.8K start / 155.1K median / 222.0K peak,"
            " 370.0K cache read, 6.0K output, 5-hour limit +3%"
        )
        self.assertIn(f"run_plan: step 1 committed as {self.git('log', '-1', '--format=%h', 'worktree-feat')}\n{step}\n", result.stdout)
        self.assertIn(
            f"run_plan: tokens by step:\n{step}\nrun_plan: total: 5-hour limit +3%, 3 calls, 370.0K cache read, 6.0K output\n"
            f"run_plan: steps 1 to 1 done in {self.worktree()} (worktree-feat), 5-hour limit +3% (now 65%, weekly 78%).",
            result.stdout,
        )

    def test_a_fresh_start_without_an_answer_restarts_the_ledger(self):
        self.make_repo(GATE)
        self.replies([done(session="s1"), done(session="s2")])
        self.assertExit(self.run_plan(PLAN), 0)
        self.assertExit(self.run_plan("--yes", PLAN), 0)
        self.assertEqual([(row["call"], row["session"]) for row in self.ledger()], [("2", "s2")])


GATE_BODY = "Launch the app for the window check?\n- Approve (recommended)\n- Skip it"
HANDOFF = f"Adds the window.\n\n{TRAILER}\n\nLeft: run /tmp/check.sh, look at the title, then quit the app."


def handoff_gate():
    return needs_input(f"{GATE_BODY}\nhandoff:\n{HANDOFF}")


class HandoffTests(RunPlanTestCase):
    def wait_at_the_handoff_gate(self, *replies, config=GATE):
        self.make_repo(config)
        self.replies([handoff_gate(), *replies])
        self.assertExit(self.run_plan("--relay", PLAN), 3)

    def answer(self, answer):
        return self.run_plan("--relay", "--from", "1", "--answer", answer, PLAN)

    def test_a_gate_with_a_handoff_is_shown_without_it_and_the_handoff_is_kept_for_the_answer(self):
        self.wait_at_the_handoff_gate()
        self.assertEqual(
            (self.run_dir() / "gate.md").read_text(encoding="utf-8"),
            f"# Step 1: needs input\n\n{GATE_BODY}\n\nDefault answer: Take your recommendation.\n",
        )
        self.assertEqual((self.run_dir() / "step1.handoff").read_text(encoding="utf-8"), f"{HANDOFF}\n")

    def test_its_answer_starts_a_follow_up_session_from_the_gate_the_handoff_and_the_answer(self):
        body = f"Adds the window, checked in the app.\n\n{TRAILER}"
        self.wait_at_the_handoff_gate(done(body, run="echo one > one.txt", session="f1"))
        result = self.answer("Approve, and check the title")
        self.assertExit(result, 0)
        follow_up = self.calls()[1]
        self.assertIsNone(resumed(follow_up))
        parts = (GATE_BODY, HANDOFF, "Approve, and check the title")
        self.assertRegex(follow_up["stdin"], re.compile(".*".join(re.escape(part) for part in parts), re.DOTALL))
        self.assertFalse((self.run_dir() / "step1.handoff").exists())
        self.assertEqual(self.message("worktree-feat"), f"Step 1: Add the feature\n\n{body}")
        context = "context 21.0K start / 21.0K median / 21.0K peak, 20.0K cache read, 0.3K output"
        self.assertIn(
            f"run_plan: step 1 tokens, implementation: 1 calls, {context}, 5-hour limit not reported\n"
            f"run_plan: step 1 tokens, follow-up: 1 calls, {context}, 5-hour limit not reported\n",
            result.stdout,
        )

    def test_a_later_gate_without_a_handoff_resumes_the_follow_up_session(self):
        self.wait_at_the_handoff_gate(needs_input("The title is cut off. Fix it?", session="f1"), done(session="f1"))
        self.assertExit(self.answer(""), 3)
        self.assertFalse((self.run_dir() / "step1.handoff").exists())
        self.assertExit(self.answer("Yes"), 0)
        answer = self.calls()[2]
        self.assertEqual((resumed(answer), answer["stdin"]), ("f1", "Yes"))

    def test_a_gate_failure_after_a_follow_up_sessions_done_resumes_that_session(self):
        self.wait_at_the_handoff_gate(
            done(run="echo one > one.txt", session="f1"),
            done(run="touch fixed.txt", session="f1"),
            config='[[gates]]\nname = "tests"\nrun = "[ -f fixed.txt ]"\n',
        )
        self.assertExit(self.answer(""), 0)
        self.assertEqual([resumed(call) for call in self.calls()], [None, None, "f1"])

    def test_an_interrupted_run_resumes_the_follow_up_session_it_recorded(self):
        self.wait_at_the_handoff_gate({"session_id": "f1", "subtype": "error_during_execution"}, done(session="f1"))
        self.assertExit(self.answer(""), 1)
        self.assertExit(self.run_plan("--relay", "--yes", "--from", "1", PLAN), 0)
        self.assertEqual(resumed(self.calls()[2]), "f1")
        self.assertEqual([(row["call"], row["role"]) for row in self.ledger()], [("3", "follow-up")])

    def test_a_session_file_without_a_role_from_an_earlier_run_is_an_implementation_sessions(self):
        self.make_repo(GATE)
        self.replies([needs_input("Which colour?"), done(run="echo one > one.txt")])
        self.assertExit(self.run_plan("--relay", PLAN), 3)
        (self.run_dir() / "step1.session").write_text("s1\n", encoding="utf-8")
        self.assertExit(self.answer("Red"), 0)
        self.assertEqual(resumed(self.calls()[1]), "s1")
        self.assertEqual([row["role"] for row in self.ledger()], ["implementation", "implementation"])


PLUGINS = [
    {"id": "figma@official", "enabled": True},
    {"id": "swift-lsp@official", "enabled": True},
    {"id": "old@official", "enabled": False},
    {"id": "verbs@builtin", "enabled": True},
]


class SessionFlagsTests(RunPlanTestCase):
    def settings(self):
        return json.loads((self.run_dir() / "session-settings.json").read_text(encoding="utf-8"))

    def session_flags(self):
        return [(*model_and_effort(call), flag(call, "--settings")) for call in self.calls()]

    def answer_a_handoff_gate(self, config, replies, *options):
        self.make_repo(config)
        self.replies([handoff_gate(), *replies])
        self.assertExit(self.run_plan("--relay", *options, PLAN), 3)
        self.assertExit(self.run_plan("--relay", *options, "--from", "1", "--answer", "", PLAN), 0)

    def test_with_no_sessions_table_a_call_runs_opus_at_high_with_settings_that_allow_no_server(self):
        self.make_repo(GATE)
        self.replies([done()])
        self.assertExit(self.run_plan(PLAN), 0)
        self.assertEqual(self.session_flags(), [("opus", "high", str(self.run_dir() / "session-settings.json"))])
        self.assertEqual(self.settings(), {"allowedMcpServers": [], "syncClaudeAiSkills": False, "enabledPlugins": {}})

    def test_new_and_resumed_follow_up_sessions_take_the_configs_follow_up_model_and_effort(self):
        self.answer_a_handoff_gate(
            '[[gates]]\nname = "tests"\nrun = "[ -f fixed.txt ]"\n'
            '[sessions]\neffort = "xhigh"\nfollowup_model = "sonnet"\nfollowup_effort = "medium"\n',
            [done(run="echo one > one.txt", session="f1"), done(run="touch fixed.txt", session="f1")],
        )
        self.assertEqual([resumed(call) for call in self.calls()], [None, None, "f1"])
        settings = str(self.run_dir() / "session-settings.json")
        self.assertEqual(
            self.session_flags(), [("opus", "xhigh", settings), ("sonnet", "medium", settings), ("sonnet", "medium", settings)]
        )

    def test_the_command_line_overrides_the_config_and_follow_up_sessions_without_their_own_take_its_values(self):
        config = GATE + '[sessions]\nmodel = "haiku"\neffort = "xhigh"\n'
        self.answer_a_handoff_gate(config, [done(session="f1")], "--effort", "max", "--model", "sonnet")
        self.assertEqual([model_and_effort(call) for call in self.calls()], [("sonnet", "max"), ("sonnet", "max")])

    def test_the_settings_allow_the_configs_servers_and_turn_off_enabled_plugins_it_does_not_keep_but_builtin_ones(self):
        self.make_repo(GATE + '[sessions]\nmcp_servers = ["cmux-cua", "meshy"]\nplugins = ["swift-lsp@official"]\n')
        self.plugins(json.dumps(PLUGINS))
        self.replies([done()])
        self.assertExit(self.run_plan(PLAN), 0)
        self.assertEqual(
            self.settings(),
            {
                "allowedMcpServers": [{"serverName": "cmux-cua"}, {"serverName": "meshy"}],
                "syncClaudeAiSkills": False,
                "enabledPlugins": {"figma@official": False},
            },
        )

    def test_a_plugin_list_that_fails_or_is_not_a_json_list_stops_the_run_before_any_session(self):
        self.make_repo(GATE)
        self.replies([done()])
        for case, text in (("not a list", '{"plugins": []}'), ("not JSON", "Not logged in"), ("failing", None)):
            with self.subTest(case=case):
                if text is None:
                    del self.env["FAKE_CLAUDE_PLUGINS"]
                else:
                    self.plugins(text)
                result = self.run_plan("--yes", PLAN)
                self.assertExit(result, 1)
                self.assertIn("run_plan: couldn't list plugins (claude plugin list --json): ", result.stderr)
        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()
