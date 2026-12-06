import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skills" / "run-plan" / "lib"))

from report import (  # noqa: E402
    CallLimits,
    CallUsage,
    Report,
    StepSummary,
    call_limits,
    call_usage,
    count_text,
    parse_report,
    read_result,
    result_from_stream,
    step_summary,
)


class StatusLineTests(unittest.TestCase):
    def test_the_lines_after_the_status_line_and_its_separator_are_the_body(self):
        text = "Done with the step.\n  status:  DONE  \n---\nAdds the parser.\n\nCo-Authored-By: Claude\n"
        self.assertEqual(parse_report(text, None), Report("DONE", "Adds the parser.\n\nCo-Authored-By: Claude", None))

    def test_the_separator_is_optional(self):
        text = "status: NEEDS_INPUT\nWhich colour?\n- Blue (recommended)\n- Red"
        self.assertEqual(parse_report(text, None), Report("NEEDS_INPUT", "Which colour?\n- Blue (recommended)\n- Red", None))

    def test_only_the_first_status_line_counts(self):
        text = "status: NEEDS_INPUT\n---\nA question.\nstatus: DONE"
        self.assertEqual(parse_report(text, None).status, "NEEDS_INPUT")

    def test_without_a_status_line_the_whole_text_is_the_body(self):
        text = "\nI ran out of things to say.\nstatus: maybe\n"
        self.assertEqual(parse_report(text, None), Report("", "I ran out of things to say.\nstatus: maybe", None))


class EndChecksTests(unittest.TestCase):
    def test_each_heading_form_starts_the_checks_and_cuts_them_from_the_body(self):
        for heading in ("In-game checks:", "**In-game checks:**", "## In-game checks", "in-game CHECKS"):
            with self.subTest(heading=heading):
                text = f"status: DONE\n---\nAdds the bag.\n\nCo-Authored-By: Claude\n\n{heading}\n- Open the bag.\n- Sort it.\n"
                self.assertEqual(
                    parse_report(text, "In-game checks"),
                    Report("DONE", "Adds the bag.\n\nCo-Authored-By: Claude", "- Open the bag.\n- Sort it."),
                )

    def test_a_line_that_only_mentions_the_section_is_body(self):
        text = "status: DONE\n---\nIn-game checks: none needed, the bag is unchanged.\n"
        self.assertEqual(parse_report(text, "In-game checks").checks, None)

    def test_the_section_is_matched_literally(self):
        text = "status: DONE\n---\nBody.\nChecks (manual)\n- Look.\n"
        self.assertEqual(parse_report(text, "Checks (manual)").checks, "- Look.")

    def test_needs_input_reports_keep_their_checks_in_the_body(self):
        text = "status: NEEDS_INPUT\n---\nWhich bag?\nIn-game checks:\n- Open it."
        self.assertEqual(parse_report(text, "In-game checks"), Report("NEEDS_INPUT", "Which bag?\nIn-game checks:\n- Open it.", None))

    def test_without_a_section_configured_the_checks_stay_in_the_body(self):
        text = "status: DONE\n---\nBody.\nIn-game checks:\n- Open it."
        self.assertEqual(parse_report(text, None), Report("DONE", "Body.\nIn-game checks:\n- Open it.", None))


class HandoffTests(unittest.TestCase):
    def test_the_lines_after_a_needs_input_reports_handoff_line_are_its_handoff_and_the_review_line_stays_in_the_body(self):
        text = "status: NEEDS_INPUT\n---\nLaunch the app?\nreview: /tmp/page/page.html\nhandoff:  \nDraft body.\n\nLeft: the check.\n"
        self.assertEqual(
            parse_report(text, None),
            Report("NEEDS_INPUT", "Launch the app?\nreview: /tmp/page/page.html", None, "Draft body.\n\nLeft: the check."),
        )

    def test_a_report_without_a_handoff_line_has_no_handoff(self):
        text = "status: NEEDS_INPUT\n---\nWhich colour?\nThe handoff: none needed.\n  handoff:\nBlue."
        self.assertEqual(
            parse_report(text, None), Report("NEEDS_INPUT", "Which colour?\nThe handoff: none needed.\n  handoff:\nBlue.", None, None)
        )

    def test_an_empty_handoff_is_no_handoff(self):
        text = "status: NEEDS_INPUT\n---\nWhich colour?\nhandoff:\n\n  \n"
        self.assertEqual(parse_report(text, None), Report("NEEDS_INPUT", "Which colour?", None, None))

    def test_a_handoff_line_in_a_done_report_is_body(self):
        text = "status: DONE\n---\nAdds the parser.\nhandoff:\nNot a handoff.\n"
        self.assertEqual(parse_report(text, None), Report("DONE", "Adds the parser.\nhandoff:\nNot a handoff.", None, None))


class ReadResultTests(unittest.TestCase):
    def path(self, content=None):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "step1.1.json")
        if content is not None:
            with open(path, "w", encoding="utf-8") as file:
                file.write(content)
        return path

    def test_a_result_file_is_read(self):
        result = {"session_id": "s1", "subtype": "success", "result": "status: DONE"}
        self.assertEqual(read_result(self.path(json.dumps(result))), result)

    def test_a_missing_file_is_an_empty_result(self):
        self.assertEqual(read_result(self.path()), {})

    def test_a_file_that_is_not_json_is_an_empty_result(self):
        self.assertEqual(read_result(self.path("Error: rate limited\n")), {})

    def test_json_that_is_not_an_object_is_an_empty_result(self):
        self.assertEqual(read_result(self.path("[1, 2]")), {})


def assistant(message_id, input_tokens, cache_write, cache_read, output):
    usage = {
        "input_tokens": input_tokens,
        "cache_creation_input_tokens": cache_write,
        "cache_read_input_tokens": cache_read,
        "output_tokens": output,
    }
    return {"type": "assistant", "message": {"id": message_id, "content": [{"type": "text", "text": "..."}], "usage": usage}}


def rate_limits(five_hour, resets, weekly):
    windows = {
        "five_hour": {"utilization": five_hour, "resetsAt": resets, "status": "allowed"},
        "seven_day": {"utilization": weekly, "resetsAt": 1796781600, "status": "allowed"},
    }
    return {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "unifiedWindows": windows}}


class StreamTestCase(unittest.TestCase):
    def path(self, *events):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "step1.1.stream.jsonl")
        with open(path, "w", encoding="utf-8") as file:
            file.writelines(event if isinstance(event, str) else json.dumps(event) + "\n" for event in events)
        return path


class StreamTests(StreamTestCase):
    def test_the_last_result_event_is_the_calls_result(self):
        last = {"type": "result", "subtype": "success", "session_id": "s1", "total_cost_usd": 1.5}
        path = self.path({"type": "system", "subtype": "init"}, {"type": "result", "session_id": "s0"}, "not json\n", last)
        self.assertEqual(result_from_stream(path), last)

    def test_a_stream_without_a_result_event_is_an_empty_result(self):
        path = self.path({"type": "system", "subtype": "init"}, assistant("msg_a", 2, 1000, 20000, 300))
        self.assertEqual(result_from_stream(path), {})

    def test_events_that_share_a_message_id_are_one_api_call_with_its_own_context(self):
        path = self.path(
            {"type": "system", "subtype": "init"},
            assistant("msg_a", 2, 48000, 800, 300),
            assistant("msg_a", 2, 48000, 800, 300),
            {"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}},
            assistant("msg_b", 3, 5000, 48800, 700),
            {"type": "result", "session_id": "s1"},
        )
        self.assertEqual(call_usage(path), CallUsage((48802, 53803), cache_read=49600, cache_write=53000, output=1000))


class CallLimitsTests(StreamTestCase):
    def test_a_call_uses_the_5_hour_points_from_its_first_reading_to_its_last_and_ends_at_its_last_readings(self):
        path = self.path(
            {"type": "system", "subtype": "init"},
            assistant("msg_a", 2, 48000, 800, 300),
            rate_limits(0.61, 1796495400, 0.77),
            assistant("msg_b", 3, 5000, 48800, 700),
            rate_limits(0.62, 1796495400, 0.77),
            rate_limits(0.64, 1796495400, 0.78),
            {"type": "result", "session_id": "s1"},
        )
        self.assertEqual(call_limits(path), CallLimits(used=3, five_hour=64, weekly=78))

    def test_a_new_5_hour_window_counts_its_points_from_zero(self):
        path = self.path(
            rate_limits(0.95, 1796495400, 0.5),
            rate_limits(0.98, 1796495400, 0.5),
            rate_limits(0.02, 1796513400, 0.5),
            rate_limits(0.04, 1796513400, 0.5),
        )
        self.assertEqual(call_limits(path), CallLimits(used=7, five_hour=4, weekly=50))

    def test_a_call_without_window_readings_has_none(self):
        path = self.path(
            assistant("msg_a", 2, 48000, 800, 300),
            {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "utilization": 0.5}},
            {"type": "result", "session_id": "s1"},
        )
        self.assertEqual(call_limits(path), CallLimits(None, None, None))


class StepSummaryTests(unittest.TestCase):
    def test_start_is_the_first_calls_context_peak_the_largest_and_the_tokens_are_summed(self):
        usages = [CallUsage((48800, 222000), 200000, 50000, 4000), CallUsage((155100,), 150000, 5000, 2000)]
        self.assertEqual(step_summary(usages, 5), StepSummary(3, 48800, 155100, 222000, 350000, 6000, 5))

    def test_the_median_of_an_odd_count_is_the_middle_context(self):
        usages = [CallUsage((100, 300), 0, 0, 0), CallUsage((200,), 0, 0, 0)]
        self.assertEqual(step_summary(usages, 0).median, 200)

    def test_the_median_of_an_even_count_is_the_mean_of_the_middle_two(self):
        usages = [CallUsage((100, 400), 0, 0, 0), CallUsage((200, 300), 0, 0, 0)]
        self.assertEqual(step_summary(usages, 0).median, 250)


class CountTextTests(unittest.TestCase):
    def test_counts_under_a_million_are_thousands_with_one_decimal(self):
        self.assertEqual([count_text(count) for count in (0, 460, 48800, 155050.5)], ["0.0K", "0.5K", "48.8K", "155.1K"])

    def test_counts_from_a_million_are_millions_with_one_decimal(self):
        self.assertEqual([count_text(count) for count in (1_000_000, 9_940_000, 23_700_000)], ["1.0M", "9.9M", "23.7M"])


if __name__ == "__main__":
    unittest.main()
