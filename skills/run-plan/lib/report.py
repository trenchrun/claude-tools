"""Reads a step session's output for run_plan.sh: its report, and its token use and usage-limit readings, kept in the run folder's
ledger."""
import csv
import json
import os
import re
import statistics
import sys
from dataclasses import dataclass

STATUS_LINE = re.compile(r"\s*status:\s*(DONE|NEEDS_INPUT)\s*")
HANDOFF_LINE = re.compile(r"handoff:\s*")
LEDGER = "usage.tsv"
LEDGER_COLUMNS = (
    "step", "call", "session", "role", "limit_used", "five_hour", "weekly", "calls", "ctx_start", "ctx_median", "ctx_peak",
    "cache_read", "cache_write", "output", "stream",
)


@dataclass(frozen=True)
class Report:
    """A session's last message split by its status line; status is "DONE", "NEEDS_INPUT", or "" when there is none."""

    status: str
    body: str
    checks: str | None
    handoff: str | None = None


def parse_report(text: str, end_checks_section: str | None) -> Report:
    """Splits text into its status and body, and cuts the end-of-run checks out of a DONE body when a section is given and the
    handoff out of a NEEDS_INPUT body."""
    lines = text.splitlines()
    status, body = "", lines
    for number, line in enumerate(lines):
        match = STATUS_LINE.fullmatch(line)
        if match:
            body = lines[number + 1 :]
            if body and body[0].strip() == "---":
                body = body[1:]
            status = match.group(1)
            break
    checks = None
    if status == "DONE" and end_checks_section:
        heading = re.compile(r"[#*\s]*" + re.escape(end_checks_section) + r"[:*\s]*", re.IGNORECASE)
        for number, line in enumerate(body):
            if heading.fullmatch(line):
                checks = "\n".join(body[number + 1 :]).strip()
                body = body[:number]
                break
    handoff = None
    if status == "NEEDS_INPUT":
        for number, line in enumerate(body):
            if HANDOFF_LINE.fullmatch(line):
                handoff = "\n".join(body[number + 1 :]).strip() or None
                body = body[:number]
                break
    return Report(status, "\n".join(body).strip(), checks, handoff)


def read_result(path: str) -> dict:
    """Returns the result object a session call wrote to path, or {} when the file is missing or isn't a JSON object."""
    try:
        with open(path, encoding="utf-8") as file:
            result = json.load(file)
    except (OSError, ValueError):
        return {}
    return result if isinstance(result, dict) else {}


@dataclass(frozen=True)
class CallUsage:
    """A session call's API calls: the context of each (input, cache write and cache read tokens), and token sums over them."""

    contexts: tuple[int, ...]
    cache_read: int
    cache_write: int
    output: int


@dataclass(frozen=True)
class StepSummary:
    """A step's token use for one session role: its API calls, their context at start, median and peak, the sums, and the points
    of the 5-hour limit its calls used (None when none had a reading)."""

    calls: int
    start: int
    median: float
    peak: int
    cache_read: int
    output: int
    limit_used: float | None


def _events(stream_path):
    try:
        with open(stream_path, encoding="utf-8") as file:
            lines = file.readlines()
    except OSError:
        return []
    events = []
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def result_from_stream(stream_path: str) -> dict:
    """Returns the last result event of a session call's stream-json output, or {} when there is none."""
    results = [event for event in _events(stream_path) if event.get("type") == "result"]
    return results[-1] if results else {}


def call_usage(stream_path: str) -> CallUsage:
    """Reads the API calls of a session call's stream: its assistant events, those sharing a message id counted once."""
    usages = {}
    for event in _events(stream_path):
        message = event.get("message")
        if event.get("type") == "assistant" and isinstance(message, dict) and isinstance(message.get("usage"), dict):
            usages[message.get("id")] = message["usage"]

    def total(key):
        return [int(usage.get(key) or 0) for usage in usages.values()]

    inputs, cache_writes, cache_reads = total("input_tokens"), total("cache_creation_input_tokens"), total("cache_read_input_tokens")
    contexts = tuple(sum(tokens) for tokens in zip(inputs, cache_writes, cache_reads))
    return CallUsage(contexts, sum(cache_reads), sum(cache_writes), sum(total("output_tokens")))


@dataclass(frozen=True)
class CallLimits:
    """A session call's readings of the account's usage limits, in percent: the points of the 5-hour limit it used, from its first
    reading to its last, and its last 5-hour and weekly readings; all None without a 5-hour reading."""

    used: float | None
    five_hour: float | None
    weekly: float | None


def _utilization(window):
    if isinstance(window, dict) and isinstance(window.get("utilization"), (int, float)):
        return round(window["utilization"] * 100, 2)
    return None


def call_limits(stream_path: str) -> CallLimits:
    """Reads the 5-hour and weekly windows of a session call's rate_limit_event events. A 5-hour window that resets during the
    call counts its points from 0."""
    used, five_hour, resets, weekly = 0.0, None, None, None
    for event in _events(stream_path):
        info = event.get("rate_limit_info") if event.get("type") == "rate_limit_event" else None
        windows = info.get("unifiedWindows") if isinstance(info, dict) else None
        if not isinstance(windows, dict):
            continue
        percent = _utilization(windows.get("five_hour"))
        if percent is not None:
            if five_hour is not None:
                same_window = windows["five_hour"].get("resetsAt") == resets
                used += max(0.0, percent - five_hour) if same_window else percent
            five_hour, resets = percent, windows["five_hour"].get("resetsAt")
        week = _utilization(windows.get("seven_day"))
        weekly = weekly if week is None else week
    if five_hour is None:
        return CallLimits(None, None, None)
    return CallLimits(round(used, 2), five_hour, weekly)


def step_summary(usages: list[CallUsage], limit_used: float | None) -> StepSummary:
    """Summarizes calls in order: the first, median and largest context of their API calls, the token sums, and the 5-hour points
    as given."""
    contexts = [context for usage in usages for context in usage.contexts]
    return StepSummary(
        calls=len(contexts),
        start=contexts[0] if contexts else 0,
        median=statistics.median(contexts) if contexts else 0,
        peak=max(contexts, default=0),
        cache_read=sum(usage.cache_read for usage in usages),
        output=sum(usage.output for usage in usages),
        limit_used=limit_used,
    )


def count_text(count: float) -> str:
    """Formats a token count with one decimal, in thousands (K) under a million and in millions (M) from there."""
    if count < 1_000_000:
        return f"{count / 1_000:.1f}K"
    return f"{count / 1_000_000:.1f}M"


def percent_text(value: float) -> str:
    """Formats a percentage without trailing zeros."""
    return f"{value:g}%"


def limit_text(used: float | None, five_hour: float | None = None, weekly: float | None = None) -> str:
    """Formats the points of the 5-hour limit used, with the latest 5-hour and weekly readings when given."""
    if used is None:
        return "5-hour limit not reported"
    readings = [f"now {percent_text(five_hour)}"] if five_hour is not None else []
    if readings and weekly is not None:
        readings.append(f"weekly {percent_text(weekly)}")
    return f"5-hour limit +{percent_text(used)}" + (f" ({', '.join(readings)})" if readings else "")


def _parse(result_path, body_path, handoff_path, section=None, checks_path=None):
    result = read_result(result_path)
    report = parse_report(result.get("result") or "", section)
    with open(body_path, "w", encoding="utf-8") as file:
        file.write(report.body + "\n")
    if checks_path and report.checks:
        with open(checks_path, "w", encoding="utf-8") as file:
            file.write(report.checks + "\n")
    if report.handoff:
        with open(handoff_path, "w", encoding="utf-8") as file:
            file.write(report.handoff + "\n")
    print(result.get("session_id") or "")
    print(result.get("subtype") or "")
    print(report.status)
    print(len(result.get("permission_denials") or []))
    print(1 if report.handoff else 0)


def _record_call(run_dir, step, call, role):
    stream = f"step{step}.{call}.stream.jsonl"
    result = result_from_stream(os.path.join(run_dir, stream))
    with open(os.path.join(run_dir, f"step{step}.{call}.json"), "w", encoding="utf-8") as file:
        json.dump(result, file)
    usage = call_usage(os.path.join(run_dir, stream))
    limits = call_limits(os.path.join(run_dir, stream))
    summary = step_summary([usage], limits.used)
    if not os.path.exists(os.path.join(run_dir, LEDGER)):
        print("\t".join(LEDGER_COLUMNS))
    readings = ("" if value is None else f"{value:g}" for value in (limits.used, limits.five_hour, limits.weekly))
    row = (
        step, call, result.get("session_id") or "", role, *readings,
        summary.calls, summary.start, summary.median, summary.peak, usage.cache_read, usage.cache_write, usage.output, stream,
    )
    print("\t".join(str(value) for value in row))


def _ledger(run_dir):
    try:
        with open(os.path.join(run_dir, LEDGER), encoding="utf-8", newline="") as file:
            return list(csv.DictReader(file, delimiter="\t"))
    except OSError:
        return []


def _number(text):
    return float(text) if text else None


def _limit_used(rows):
    used = [float(row["limit_used"]) for row in rows if row["limit_used"]]
    return sum(used) if used else None


def _limit_line(rows):
    """Formats the rows' 5-hour points with the latest row's readings."""
    read = [row for row in rows if row["five_hour"]]
    latest = read[-1] if read else {}
    return limit_text(_limit_used(rows), _number(latest.get("five_hour")), _number(latest.get("weekly")))


def _step_lines(run_dir, step, rows):
    roles = {}
    for row in rows:
        if row["step"] == step:
            roles.setdefault(row["role"], []).append(row)
    lines = []
    for role, role_rows in roles.items():
        usages = [call_usage(os.path.join(run_dir, row["stream"])) for row in role_rows]
        summary = step_summary(usages, _limit_used(role_rows))
        lines.append(
            f"run_plan: step {step} tokens, {role}: {summary.calls} calls, context {count_text(summary.start)} start"
            f" / {count_text(summary.median)} median / {count_text(summary.peak)} peak, {count_text(summary.cache_read)} cache read,"
            f" {count_text(summary.output)} output, {limit_text(summary.limit_used)}"
        )
    return lines


def _total(run_dir):
    rows = _ledger(run_dir)
    print("run_plan: tokens by step:")
    for step in dict.fromkeys(row["step"] for row in rows):
        print("\n".join(_step_lines(run_dir, step, rows)))
    calls = sum(int(row["calls"]) for row in rows)
    cache_read = sum(int(row["cache_read"]) for row in rows)
    output = sum(int(row["output"]) for row in rows)
    print(
        f"run_plan: total: {limit_text(_limit_used(rows))}, {calls} calls, {count_text(cache_read)} cache read,"
        f" {count_text(output)} output"
    )


def main(argv):
    """Runs the subcommand in argv: parse reads a call's report; call writes its result file and prints its ledger row, after the
    header for a new ledger; step and total print the token lines; limit prints the 5-hour points and the latest readings of a
    call, or of the run without one."""
    if len(argv) in (5, 7) and argv[1] == "parse":
        _parse(*argv[2:])
    elif len(argv) == 6 and argv[1] == "call":
        _record_call(*argv[2:])
    elif len(argv) == 4 and argv[1] == "step":
        print("\n".join(_step_lines(argv[2], argv[3], _ledger(argv[2]))))
    elif len(argv) == 3 and argv[1] == "total":
        _total(argv[2])
    elif len(argv) in (3, 5) and argv[1] == "limit":
        rows = _ledger(argv[2])
        if len(argv) == 5:
            rows = [row for row in rows if (row["step"], row["call"]) == (argv[3], argv[4])]
        print(_limit_line(rows))
    else:
        sys.exit(
            "usage: report.py parse <result.json> <body file> <handoff file> [<section> <checks file>]\n"
            "       report.py call <run folder> <step> <call> <role>\n"
            "       report.py step <run folder> <step>\n"
            "       report.py total <run folder>\n"
            "       report.py limit <run folder> [<step> <call>]"
        )


if __name__ == "__main__":
    main(sys.argv)
