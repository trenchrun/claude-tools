"""Reads and validates a repo's run-plan config (.claude/run-plan.toml) and hands it to run_plan.sh as shell assignments."""
import sys

if sys.version_info < (3, 11):
    version = "%d.%d.%d" % sys.version_info[:3]
    print(f"run_plan needs Python 3.11 or later as python3 (for tomllib); python3 is {version}.", file=sys.stderr)
    sys.exit(2)

import os
import re
import shlex
import tomllib
from dataclasses import dataclass

CONFIG_REFERENCE = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "config.md")
DEFAULTS = {
    "plan_folder": "feature-plans/{id}",
    "run_id": "{id}",
    "base": "main",
    "finish": "Review the commits on {branch}.",
    "notification_example": "step 2: review the settings page",
}
TOP_LEVEL_KEYS = (*DEFAULTS, "tools", "setup", "gates", "approval", "review_gates", "end_checks", "sessions")
STEP_KEYS = ("name", "run")
APPROVAL_KEYS = ("option", "approved_by_default", "help", "approved", "gated")
REVIEW_GATES_KEYS = ("help", "on", "off")
END_CHECKS_KEYS = ("section",)
SESSIONS_KEYS = ("model", "effort", "followup_model", "followup_effort", "mcp_servers", "plugins")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
RESERVED_OPTIONS = (
    "--from", "--to", "--budget", "--relay", "--answer", "--yes", "--describe", "--no-review-gates", "--effort", "--model"
)
PLACEHOLDER = re.compile(r"\{([^{}]*)\}")


class ConfigError(Exception):
    """A config file that can't be read or breaks the format; the message starts with the key path when there is one."""


@dataclass(frozen=True)
class Step:
    """A named shell command run in the worktree: a [[setup]] or [[gates]] entry."""

    name: str
    run: str


@dataclass(frozen=True)
class Approval:
    """The option that flips approval of the actions the steps specify, and the sentence the session is told in each state."""

    option: str
    approved_by_default: bool
    help: str
    approved: str
    gated: str


@dataclass(frozen=True)
class ReviewGates:
    """The --no-review-gates option's help, and the sentence the session is told with review gates on and off."""

    help: str
    on: str
    off: str


@dataclass(frozen=True)
class Sessions:
    """The step sessions' model and effort, the follow-up sessions' when set, and the MCP servers and plugins sessions keep."""

    model: str
    effort: str
    followup_model: str | None
    followup_effort: str | None
    mcp_servers: tuple[str, ...]
    plugins: tuple[str, ...]


@dataclass(frozen=True)
class Config:
    """A repo's validated run-plan config, with the defaults filled in."""

    plan_folder: str
    run_id: str
    base: str
    tools: tuple[str, ...]
    finish: str
    notification_example: str
    setup: tuple[Step, ...]
    gates: tuple[Step, ...]
    approval: Approval | None
    review_gates: ReviewGates | None
    end_checks_section: str | None
    sessions: Sessions


def load(path: str) -> Config:
    """Reads and validates the config file at path, raising ConfigError on its first problem."""
    try:
        with open(path, "rb") as file:
            data = tomllib.load(file)
    except FileNotFoundError:
        raise ConfigError(f"no such file; {CONFIG_REFERENCE} describes the format") from None
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(str(error)) from None
    _check_keys(data, TOP_LEVEL_KEYS, "")
    strings = {key: _string(data.get(key, default), key) for key, default in DEFAULTS.items()}
    grouped = _check_plan_folder(strings["plan_folder"])
    _check_run_id(strings["run_id"], grouped)
    _check_word(strings["base"], "base")
    _check_placeholders(strings["finish"], "finish", ("branch",))
    return Config(
        **strings,
        tools=_tools(data),
        setup=_steps(data, "setup", required=False),
        gates=_steps(data, "gates", required=True),
        approval=_approval(data),
        review_gates=_review_gates(data),
        end_checks_section=_end_checks_section(data),
        sessions=_sessions(data),
    )


def shell_assignments(config: Config) -> str:
    """Returns the config as bash 3.2 assignments, one per line, for run_plan.sh to eval."""
    approval = config.approval
    review = config.review_gates
    sessions = config.sessions
    scalars = {
        "cfg_plan_folder": config.plan_folder,
        "cfg_run_id": config.run_id,
        "cfg_base": config.base,
        "cfg_finish": config.finish,
        "cfg_notification_example": config.notification_example,
        "cfg_approval_option": approval.option if approval else "",
        "cfg_approval_default": ("approved" if approval.approved_by_default else "gated") if approval else "",
        "cfg_approval_help": approval.help if approval else "",
        "cfg_approval_approved": approval.approved if approval else "",
        "cfg_approval_gated": approval.gated if approval else "",
        "cfg_review_gates": "1" if review else "0",
        "cfg_review_help": review.help if review else "",
        "cfg_review_on": review.on if review else "",
        "cfg_review_off": review.off if review else "",
        "cfg_end_checks_section": config.end_checks_section or "",
        "cfg_model": sessions.model,
        "cfg_effort": sessions.effort,
        "cfg_followup_model": sessions.followup_model or "",
        "cfg_followup_effort": sessions.followup_effort or "",
    }
    arrays = {
        "cfg_tools": config.tools,
        "cfg_setup_names": [step.name for step in config.setup],
        "cfg_setup_runs": [step.run for step in config.setup],
        "cfg_gate_names": [step.name for step in config.gates],
        "cfg_gate_runs": [step.run for step in config.gates],
        "cfg_mcp_servers": sessions.mcp_servers,
        "cfg_plugins": sessions.plugins,
    }
    lines = [f"{name}={shlex.quote(value)}" for name, value in scalars.items()]
    lines += [f"{name}=(" + " ".join(shlex.quote(value) for value in values) + ")" for name, values in arrays.items()]
    return "\n".join(lines) + "\n"


def _check_keys(table, allowed, prefix):
    for key in table:
        if key not in allowed:
            raise ConfigError(f"{prefix}{key}: unknown key")


def _string(value, path):
    if not isinstance(value, str):
        raise ConfigError(f"{path}: must be a string")
    if not value:
        raise ConfigError(f"{path}: must not be empty")
    if "\n" in value or "\r" in value:
        raise ConfigError(f"{path}: must be on one line")
    return value


def _check_placeholders(value, path, allowed):
    names = set(PLACEHOLDER.findall(value))
    unknown = sorted(names - set(allowed))
    if unknown:
        known = ", ".join("{" + name + "}" for name in allowed)
        raise ConfigError(f"{path}: unknown placeholder {{{unknown[0]}}}; it may use {known}")
    return names


def _check_plan_folder(value):
    _check_placeholders(value, "plan_folder", ("id", "group"))
    for suffix in ("/{group}/{id}", "/{id}"):
        if value.endswith(suffix):
            folder = value[: -len(suffix)]
            break
    else:
        raise ConfigError("plan_folder: must be <dir>/{id} or <dir>/{group}/{id}")
    segments = folder.split("/")
    if folder.startswith("/") or any(segment in ("", ".", "..") or "{" in segment or "}" in segment for segment in segments):
        raise ConfigError(
            "plan_folder: the folder before {id} must be a relative path of plain names, without placeholders, '.' or '..'"
        )
    return suffix == "/{group}/{id}"


def _check_run_id(value, grouped):
    names = _check_placeholders(value, "run_id", ("id", "group"))
    if "id" not in names:
        raise ConfigError("run_id: must contain {id}")
    if "group" in names and not grouped:
        raise ConfigError("run_id: uses {group}, but plan_folder has no {group}")
    if not re.fullmatch(r"[A-Za-z0-9._-]*", PLACEHOLDER.sub("", value)):
        raise ConfigError("run_id: may hold only letters, digits, '.', '_' and '-' besides its placeholders")


def _check_word(value, path):
    if re.search(r"\s", value):
        raise ConfigError(f"{path}: must not contain whitespace")
    if value.startswith("-"):
        raise ConfigError(f"{path}: must not start with '-'")
    return value


def _tools(data):
    tools = data.get("tools", [])
    if not isinstance(tools, list):
        raise ConfigError("tools: must be an array of strings")
    for number, tool in enumerate(tools, 1):
        if re.search(r"[/\s]", _string(tool, f"tools[{number}]")):
            raise ConfigError(f"tools[{number}]: must be a command name, without '/' or whitespace")
    return tuple(tools)


def _table(data, key, keys):
    if key not in data:
        return None
    table = data[key]
    if not isinstance(table, dict):
        raise ConfigError(f"{key}: must be a table ([{key}])")
    _check_keys(table, keys, f"{key}.")
    for name in keys:
        if name not in table:
            raise ConfigError(f"{key}.{name}: missing")
    return table


def _steps(data, key, required):
    if key not in data:
        if required:
            raise ConfigError(f"{key}: missing; add at least one [[{key}]] entry")
        return ()
    entries = data[key]
    if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
        raise ConfigError(f"{key}: must be an array of tables ([[{key}]])")
    if required and not entries:
        raise ConfigError(f"{key}: needs at least one entry")
    steps = []
    for number, entry in enumerate(entries, 1):
        path = f"{key}[{number}]"
        _check_keys(entry, STEP_KEYS, f"{path}.")
        for name in STEP_KEYS:
            if name not in entry:
                raise ConfigError(f"{path}.{name}: missing")
        step = Step(_string(entry["name"], f"{path}.name"), _string(entry["run"], f"{path}.run"))
        for earlier, other in enumerate(steps, 1):
            if other.name == step.name:
                raise ConfigError(f"{path}.name: '{step.name}' is already the name of {key}[{earlier}]")
        steps.append(step)
    return tuple(steps)


def _approval(data):
    table = _table(data, "approval", APPROVAL_KEYS)
    if table is None:
        return None
    option = _string(table["option"], "approval.option")
    if not re.fullmatch(r"--[a-z][a-z-]*", option):
        raise ConfigError("approval.option: must be '--' then a lowercase letter, then lowercase letters and '-'")
    if option in RESERVED_OPTIONS:
        raise ConfigError(f"approval.option: {option} is one of run_plan.sh's own options")
    if not isinstance(table["approved_by_default"], bool):
        raise ConfigError("approval.approved_by_default: must be true or false")
    return Approval(
        option=option,
        approved_by_default=table["approved_by_default"],
        **{key: _string(table[key], f"approval.{key}") for key in ("help", "approved", "gated")},
    )


def _review_gates(data):
    table = _table(data, "review_gates", REVIEW_GATES_KEYS)
    if table is None:
        return None
    return ReviewGates(**{key: _string(table[key], f"review_gates.{key}") for key in REVIEW_GATES_KEYS})


def _end_checks_section(data):
    table = _table(data, "end_checks", END_CHECKS_KEYS)
    return None if table is None else _string(table["section"], "end_checks.section")


def _sessions(data):
    table = data.get("sessions", {})
    if not isinstance(table, dict):
        raise ConfigError("sessions: must be a table ([sessions])")
    _check_keys(table, SESSIONS_KEYS, "sessions.")
    model, effort, followup_model, followup_effort = (
        _session_setting(table, key) for key in ("model", "effort", "followup_model", "followup_effort")
    )
    servers = _unique_strings(table, "mcp_servers")
    plugins = _unique_strings(table, "plugins")
    for number, plugin in enumerate(plugins, 1):
        if not re.fullmatch(r"[^@\s]+@[^@\s]+", plugin):
            raise ConfigError(f"sessions.plugins[{number}]: must be a <plugin>@<marketplace> id")
    return Sessions(
        model=model or "opus",
        effort=effort or "high",
        followup_model=followup_model,
        followup_effort=followup_effort,
        mcp_servers=servers,
        plugins=plugins,
    )


def _session_setting(table, key):
    if key not in table:
        return None
    path = f"sessions.{key}"
    if key.endswith("effort"):
        if table[key] not in EFFORTS:
            raise ConfigError(f"{path}: must be one of {', '.join(EFFORTS)}")
        return table[key]
    return _check_word(_string(table[key], path), path)


def _unique_strings(table, key):
    path = f"sessions.{key}"
    values = table.get(key, [])
    if not isinstance(values, list):
        raise ConfigError(f"{path}: must be an array of strings")
    for number, value in enumerate(values, 1):
        _string(value, f"{path}[{number}]")
        if value in values[: number - 1]:
            raise ConfigError(f"{path}[{number}]: '{value}' is already {path}[{values.index(value) + 1}]")
    return tuple(values)


def main(argv):
    """Prints the assignments of the config file named in argv, or its error with exit status 2."""
    if len(argv) != 2:
        sys.exit("usage: config.py <path to .claude/run-plan.toml>")
    try:
        sys.stdout.write(shell_assignments(load(argv[1])))
    except ConfigError as error:
        print(f"run_plan: {argv[1]}: {error}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main(sys.argv)
