import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skills" / "run-plan" / "lib"))

from config import Approval, Config, ConfigError, ReviewGates, Sessions, Step, load, shell_assignments  # noqa: E402

MINIMAL = """
[[gates]]
name = "tests"
run = "scripts/test.sh"
"""

MINIMAL_CONFIG = Config(
    plan_folder="feature-plans/{id}",
    run_id="{id}",
    base="main",
    tools=(),
    finish="Review the commits on {branch}.",
    notification_example="step 2: review the settings page",
    setup=(),
    gates=(Step("tests", "scripts/test.sh"),),
    approval=None,
    review_gates=None,
    end_checks_section=None,
    sessions=Sessions(model="opus", effort="high", followup_model=None, followup_effort=None, mcp_servers=(), plugins=()),
)

FULL = """
plan_folder = "plans/{group}/{id}"
run_id = "{group}-{id}"
base = "origin/main"
tools = ["node", "npm"]
finish = "Review the commits on {branch}, then push."
notification_example = "step 3: review the household layer"

[[setup]]
name = "npm ci"
run = "[ -d node_modules ] || npm ci --no-audit --no-fund"

[[gates]]
name = "tests"
run = "npm run --if-present test"

[[gates]]
name = "build"
run = "npm run --if-present build"

[approval]
option = "--launch"
approved_by_default = false
help = "approves opening the app where the steps specify it"
approved = "Opening the app is approved where the step specifies it."
gated = "Opening the app is not approved, so each open is a gate."

[review_gates]
help = "passes the UI reviews on the sessions' own checks"
on = "UI reviews are gates."
off = "Review gates are off: UI reviews pass on your own checks."

[end_checks]
section = "In-game checks"

[sessions]
model = "claude-opus-5-5"
effort = "xhigh"
followup_model = "sonnet"
followup_effort = "medium"
mcp_servers = ["cmux-cua", "meshy"]
plugins = ["swift-lsp@claude-plugins-official"]
"""


class ConfigTestCase(unittest.TestCase):
    def write(self, text):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "run-plan.toml")
        with open(path, "w", encoding="utf-8") as file:
            file.write(text)
        return path

    def load_text(self, text):
        return load(self.write(text))

    def assertRejected(self, text, key_path):
        with self.assertRaises(ConfigError) as caught:
            self.load_text(text)
        self.assertTrue(str(caught.exception).startswith(key_path + ": "), str(caught.exception))


class LoadTests(ConfigTestCase):
    def test_a_minimal_file_takes_every_default(self):
        self.assertEqual(self.load_text(MINIMAL), MINIMAL_CONFIG)

    def test_a_full_file_sets_every_key(self):
        self.assertEqual(
            self.load_text(FULL),
            Config(
                plan_folder="plans/{group}/{id}",
                run_id="{group}-{id}",
                base="origin/main",
                tools=("node", "npm"),
                finish="Review the commits on {branch}, then push.",
                notification_example="step 3: review the household layer",
                setup=(Step("npm ci", "[ -d node_modules ] || npm ci --no-audit --no-fund"),),
                gates=(Step("tests", "npm run --if-present test"), Step("build", "npm run --if-present build")),
                approval=Approval(
                    option="--launch",
                    approved_by_default=False,
                    help="approves opening the app where the steps specify it",
                    approved="Opening the app is approved where the step specifies it.",
                    gated="Opening the app is not approved, so each open is a gate.",
                ),
                review_gates=ReviewGates(
                    help="passes the UI reviews on the sessions' own checks",
                    on="UI reviews are gates.",
                    off="Review gates are off: UI reviews pass on your own checks.",
                ),
                end_checks_section="In-game checks",
                sessions=Sessions(
                    model="claude-opus-5-5",
                    effort="xhigh",
                    followup_model="sonnet",
                    followup_effort="medium",
                    mcp_servers=("cmux-cua", "meshy"),
                    plugins=("swift-lsp@claude-plugins-official",),
                ),
            ),
        )

    def test_group_plan_folders_take_id_or_group_and_id_run_ids(self):
        for run_id in ("{id}", "{group}-{id}"):
            with self.subTest(run_id=run_id):
                config = self.load_text(f'plan_folder = "feature-plans/{{group}}/{{id}}"\nrun_id = "{run_id}"\n{MINIMAL}')
                self.assertEqual((config.plan_folder, config.run_id), ("feature-plans/{group}/{id}", run_id))

    def test_a_missing_file_points_to_the_config_reference(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        with self.assertRaisesRegex(ConfigError, r"config\.md"):
            load(os.path.join(folder.name, "run-plan.toml"))

    def test_a_syntax_error_names_its_line(self):
        with self.assertRaisesRegex(ConfigError, r"\bline 3\b"):
            self.load_text('[[gates]]\nname = "tests"\nrun = scripts/test.sh\n')


class KeyTests(ConfigTestCase):
    def test_an_unknown_top_level_key_is_named(self):
        for line, key in (('gate = "x"', "gate"), ('[session]\nmodel = "opus"', "session")):
            with self.subTest(key=key):
                self.assertRejected(line + "\n" + MINIMAL, key)

    def test_an_unknown_key_in_a_table_is_named(self):
        self.assertRejected(MINIMAL + '[end_checks]\nsection = "Checks"\nheading = "x"', "end_checks.heading")

    def test_an_unknown_key_in_an_entry_is_named_with_its_number(self):
        self.assertRejected(MINIMAL + '[[gates]]\nname = "build"\nrun = "make"\nwhen = "always"', "gates[2].when")


class StringTests(ConfigTestCase):
    def test_a_value_of_another_type_is_rejected(self):
        self.assertRejected("base = 1\n" + MINIMAL, "base")

    def test_an_empty_string_is_rejected(self):
        for text, key in (('finish = ""\n' + MINIMAL, "finish"), ('[[gates]]\nname = "tests"\nrun = ""', "gates[1].run")):
            with self.subTest(key=key):
                self.assertRejected(text, key)

    def test_a_string_on_several_lines_is_rejected(self):
        for value in ('"a\\nb"', '"""\na\nb"""', '"a\\rb"'):
            with self.subTest(value=value):
                self.assertRejected(f"notification_example = {value}\n" + MINIMAL, "notification_example")


class PlanFolderTests(ConfigTestCase):
    def test_a_relative_folder_then_id_or_group_and_id_is_accepted(self):
        for value in ("feature-plans/{id}", "docs/plans/{id}", "feature-plans/{group}/{id}"):
            with self.subTest(value=value):
                self.assertEqual(self.load_text(f'plan_folder = "{value}"\n' + MINIMAL).plan_folder, value)

    def test_anything_else_is_rejected(self):
        values = (
            "feature-plans",
            "{id}",
            "feature-plans/{id}/steps",
            "/plans/{id}",
            "../plans/{id}",
            "plans/../{id}",
            "plans//{id}",
            "{group}/plans/{id}",
            "plans/{name}/{id}",
            "plans/{id}-{group}",
        )
        for value in values:
            with self.subTest(value=value):
                self.assertRejected(f'plan_folder = "{value}"\n' + MINIMAL, "plan_folder")


class RunIdTests(ConfigTestCase):
    def test_an_id_with_letters_digits_dots_underscores_and_dashes_is_accepted(self):
        self.assertEqual(self.load_text('run_id = "plan_{id}.v2-x"\n' + MINIMAL).run_id, "plan_{id}.v2-x")

    def test_an_id_without_id_is_rejected(self):
        self.assertRejected('run_id = "plan"\n' + MINIMAL, "run_id")

    def test_group_without_a_group_plan_folder_is_rejected(self):
        self.assertRejected('run_id = "{group}-{id}"\n' + MINIMAL, "run_id")

    def test_other_characters_and_placeholders_are_rejected(self):
        for value in ("{id} x", "{id}/x", "{id}}", "{id}-{name}"):
            with self.subTest(value=value):
                self.assertRejected(f'run_id = "{value}"\n' + MINIMAL, "run_id")


class BaseToolsAndFinishTests(ConfigTestCase):
    def test_a_base_with_whitespace_or_a_leading_dash_is_rejected(self):
        for value in ("origin main", "-main", "main\\t"):
            with self.subTest(value=value):
                self.assertRejected(f'base = "{value}"\n' + MINIMAL, "base")

    def test_tools_must_be_an_array(self):
        self.assertRejected('tools = "node"\n' + MINIMAL, "tools")

    def test_a_tool_that_is_not_a_command_name_is_rejected(self):
        for value in ("1", '""', '"/usr/bin/swift"', '"git lfs"'):
            with self.subTest(value=value):
                self.assertRejected(f'tools = ["node", {value}]\n' + MINIMAL, "tools[2]")

    def test_finish_takes_only_the_branch_placeholder(self):
        self.assertRejected('finish = "Review {branch} against {base}."\n' + MINIMAL, "finish")


class StepListTests(ConfigTestCase):
    def test_gates_are_required(self):
        for text in ("", "gates = []\n"):
            with self.subTest(text=text):
                self.assertRejected(text + '[[setup]]\nname = "npm ci"\nrun = "npm ci"', "gates")

    def test_a_list_given_as_a_single_table_is_rejected(self):
        self.assertRejected('[gates]\nname = "tests"\nrun = "make test"', "gates")

    def test_an_entry_needs_a_name_and_a_run(self):
        for entry, key in (('name = "tests"', "gates[1].run"), ('run = "make test"', "gates[1].name")):
            with self.subTest(key=key):
                self.assertRejected("[[gates]]\n" + entry, key)

    def test_names_are_unique_within_a_list(self):
        for kind in ("setup", "gates"):
            with self.subTest(kind=kind):
                entry = f'[[{kind}]]\nname = "build"\nrun = "make"\n'
                self.assertRejected(entry + entry + MINIMAL, f"{kind}[2].name")


class ApprovalTests(ConfigTestCase):
    APPROVAL = '[approval]\noption = "--launch"\napproved_by_default = false\nhelp = "h"\napproved = "a"\ngated = "g"\n'

    def test_each_key_is_required(self):
        for key in ("option", "approved_by_default", "help", "approved", "gated"):
            with self.subTest(key=key):
                text = "\n".join(line for line in self.APPROVAL.splitlines() if not line.startswith(key + " "))
                self.assertRejected(MINIMAL + text, f"approval.{key}")

    def test_approved_by_default_is_a_boolean(self):
        self.assertRejected(MINIMAL + self.APPROVAL.replace("false", '"no"'), "approval.approved_by_default")

    def test_an_option_not_shaped_like_a_long_option_is_rejected(self):
        for option in ("launch", "-l", "--Launch", "--", "--1", "--launch now", "--no_windows"):
            with self.subTest(option=option):
                self.assertRejected(MINIMAL + self.APPROVAL.replace("--launch", option), "approval.option")

    def test_a_built_in_option_is_rejected(self):
        options = (
            "--from", "--to", "--budget", "--relay", "--answer", "--yes", "--describe", "--no-review-gates", "--effort", "--model"
        )
        for option in options:
            with self.subTest(option=option):
                self.assertRejected(MINIMAL + self.APPROVAL.replace("--launch", option), "approval.option")

    def test_a_table_given_as_a_value_is_rejected(self):
        self.assertRejected('approval = "--launch"\n' + MINIMAL, "approval")


class ReviewGatesAndEndChecksTests(ConfigTestCase):
    def test_review_gates_need_help_on_and_off(self):
        for key in ("help", "on", "off"):
            with self.subTest(key=key):
                lines = [f'{other} = "x"' for other in ("help", "on", "off") if other != key]
                self.assertRejected(MINIMAL + "[review_gates]\n" + "\n".join(lines), f"review_gates.{key}")

    def test_end_checks_need_a_section(self):
        self.assertRejected(MINIMAL + "[end_checks]\n", "end_checks.section")


class SessionsTests(ConfigTestCase):
    def test_a_table_with_some_keys_takes_the_defaults_for_the_rest(self):
        self.assertEqual(
            self.load_text(MINIMAL + '[sessions]\nfollowup_effort = "low"').sessions,
            Sessions(model="opus", effort="high", followup_model=None, followup_effort="low", mcp_servers=(), plugins=()),
        )

    def test_an_unknown_key_or_a_value_as_the_table_is_rejected(self):
        for text, key in (("[sessions]\nmcp = []", "sessions.mcp"), ('sessions = "opus"', "sessions")):
            with self.subTest(key=key):
                self.assertRejected(text + "\n" + MINIMAL, key)

    def test_a_model_that_is_not_one_word_without_a_leading_dash_is_rejected(self):
        for key in ("model", "followup_model"):
            for value in ('"claude opus"', '"-p"', '""', "1"):
                with self.subTest(key=key, value=value):
                    self.assertRejected(MINIMAL + f"[sessions]\n{key} = {value}", f"sessions.{key}")

    def test_each_effort_level_is_accepted(self):
        for level in ("low", "medium", "high", "xhigh", "max"):
            with self.subTest(level=level):
                self.assertEqual(self.load_text(MINIMAL + f'[sessions]\neffort = "{level}"').sessions.effort, level)

    def test_an_unknown_effort_is_rejected(self):
        for key in ("effort", "followup_effort"):
            for value in ('"extreme"', '"High"', "3"):
                with self.subTest(key=key, value=value):
                    self.assertRejected(MINIMAL + f"[sessions]\n{key} = {value}", f"sessions.{key}")

    def test_server_and_plugin_lists_must_be_arrays_of_strings(self):
        for key in ("mcp_servers", "plugins"):
            with self.subTest(key=key):
                self.assertRejected(MINIMAL + f'[sessions]\n{key} = "x@y"', f"sessions.{key}")
                self.assertRejected(MINIMAL + f'[sessions]\n{key} = ["x@y", 1]', f"sessions.{key}[2]")

    def test_a_server_or_plugin_named_twice_is_rejected(self):
        for key in ("mcp_servers", "plugins"):
            with self.subTest(key=key):
                self.assertRejected(MINIMAL + f'[sessions]\n{key} = ["a@m", "b@m", "a@m"]', f"sessions.{key}[3]")

    def test_a_plugin_that_is_not_a_plugin_at_marketplace_id_is_rejected(self):
        for value in ("figma", "@official", "figma@", "a@b@c", "fig ma@official"):
            with self.subTest(value=value):
                self.assertRejected(MINIMAL + f'[sessions]\nplugins = ["{value}"]', "sessions.plugins[1]")


SCALARS = (
    "cfg_plan_folder", "cfg_run_id", "cfg_base", "cfg_finish", "cfg_notification_example",
    "cfg_approval_option", "cfg_approval_default", "cfg_approval_help", "cfg_approval_approved", "cfg_approval_gated",
    "cfg_review_gates", "cfg_review_help", "cfg_review_on", "cfg_review_off", "cfg_end_checks_section",
    "cfg_model", "cfg_effort", "cfg_followup_model", "cfg_followup_effort",
)
ARRAYS = ("cfg_tools", "cfg_setup_names", "cfg_setup_runs", "cfg_gate_names", "cfg_gate_runs", "cfg_mcp_servers", "cfg_plugins")
OPTIONAL_PREFIXES = ("cfg_approval", "cfg_review", "cfg_end", "cfg_tools", "cfg_setup")


def read_back(assignments):
    script = 'eval "$1"\n' + "".join(f'printf "%s\\0" "${name}"\n' for name in SCALARS)
    script += "".join(f'printf "%s\\0" "${{#{name}[@]}}" "${{{name}[@]}}"\n' for name in ARRAYS)
    result = subprocess.run(
        ["/bin/bash", "-c", script, "bash", assignments], capture_output=True, check=True, env={"PATH": "/usr/bin:/bin"}
    )
    fields = result.stdout.decode().split("\0")
    values = {name: fields.pop(0) for name in SCALARS}
    for name in ARRAYS:
        count = int(fields.pop(0))
        values[name] = [fields.pop(0) for _ in range(count)]
    return values


class ShellAssignmentsTests(unittest.TestCase):
    def test_bash_reads_every_value_back_unchanged(self):
        config = Config(
            plan_folder="feature plans/{group}/{id}",
            run_id="{group}-{id}",
            base="origin/main",
            tools=("node", "npm"),
            finish="Review {branch}; don't push $HOME",
            notification_example='step 2: say "hi" `date`',
            setup=(Step("npm ci", "[ -d node_modules ] || npm ci"),),
            gates=(Step("tests", "npm test -- --grep 'a b'"), Step("web tests", 'node --test "web/**/*.js" && echo \\$x')),
            approval=Approval("--launch", False, "approves 'launches'", "Launches are approved.", "Launches aren't; it's a gate."),
            review_gates=ReviewGates("passes $reviews", "Reviews are gates.", "Review gates are off!"),
            end_checks_section="In-game checks",
            sessions=Sessions("claude-sonnet-5-5", "max", "haiku", "low", ("cmux-cua", "claude.ai Gmail"), ("swift-lsp@official",)),
        )
        self.assertEqual(
            read_back(shell_assignments(config)),
            {
                "cfg_plan_folder": "feature plans/{group}/{id}",
                "cfg_run_id": "{group}-{id}",
                "cfg_base": "origin/main",
                "cfg_finish": "Review {branch}; don't push $HOME",
                "cfg_notification_example": 'step 2: say "hi" `date`',
                "cfg_approval_option": "--launch",
                "cfg_approval_default": "gated",
                "cfg_approval_help": "approves 'launches'",
                "cfg_approval_approved": "Launches are approved.",
                "cfg_approval_gated": "Launches aren't; it's a gate.",
                "cfg_review_gates": "1",
                "cfg_review_help": "passes $reviews",
                "cfg_review_on": "Reviews are gates.",
                "cfg_review_off": "Review gates are off!",
                "cfg_end_checks_section": "In-game checks",
                "cfg_model": "claude-sonnet-5-5",
                "cfg_effort": "max",
                "cfg_followup_model": "haiku",
                "cfg_followup_effort": "low",
                "cfg_tools": ["node", "npm"],
                "cfg_setup_names": ["npm ci"],
                "cfg_setup_runs": ["[ -d node_modules ] || npm ci"],
                "cfg_gate_names": ["tests", "web tests"],
                "cfg_gate_runs": ["npm test -- --grep 'a b'", 'node --test "web/**/*.js" && echo \\$x'],
                "cfg_mcp_servers": ["cmux-cua", "claude.ai Gmail"],
                "cfg_plugins": ["swift-lsp@official"],
            },
        )

    def test_absent_tables_read_back_empty_and_review_gates_off(self):
        values = read_back(shell_assignments(MINIMAL_CONFIG))
        self.assertEqual(
            {name: value for name, value in values.items() if name.startswith(OPTIONAL_PREFIXES)},
            {
                "cfg_approval_option": "",
                "cfg_approval_default": "",
                "cfg_approval_help": "",
                "cfg_approval_approved": "",
                "cfg_approval_gated": "",
                "cfg_review_gates": "0",
                "cfg_review_help": "",
                "cfg_review_on": "",
                "cfg_review_off": "",
                "cfg_end_checks_section": "",
                "cfg_tools": [],
                "cfg_setup_names": [],
                "cfg_setup_runs": [],
            },
        )

    def test_absent_sessions_read_back_the_default_model_and_effort_and_nothing_else(self):
        values = read_back(shell_assignments(MINIMAL_CONFIG))
        self.assertEqual(
            {name: values[name] for name in ("cfg_model", "cfg_effort", "cfg_followup_model", "cfg_followup_effort")},
            {"cfg_model": "opus", "cfg_effort": "high", "cfg_followup_model": "", "cfg_followup_effort": ""},
        )
        self.assertEqual((values["cfg_mcp_servers"], values["cfg_plugins"]), ([], []))

    def test_an_approval_on_by_default_reads_back_approved(self):
        config = replace(MINIMAL_CONFIG, approval=Approval("--no-windows", True, "h", "a", "g"))
        self.assertEqual(read_back(shell_assignments(config))["cfg_approval_default"], "approved")


if __name__ == "__main__":
    unittest.main()
