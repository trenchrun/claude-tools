#!/bin/bash
# shellcheck disable=SC2154 # the cfg_ variables come from lib/config.py's assignments

# Implements a feature plan's steps unattended, each in a headless Claude Code session in the plan's worktree that follows
# protocol.md, and commits each step once the repo's gates pass on it. The repo's .claude/run-plan.toml configures it (config.md).
# Usage: run_plan.sh [options] <plan folder>, or run_plan.sh --describe for this repo's plan folders, options and gates.
# --from <step>, --to <step>: the steps to run, all by default. --from resumes a step's interrupted session when it has one.
# The option of the config's [approval] flips approval of the actions the steps specify.
# --no-review-gates, offered with [review_gates], passes the reviews the steps specify on the sessions' own checks; the run
# lists their pages at its end.
# --budget <usd> caps each session call at that API-equivalent cost (not what a subscription bills); uncapped by default.
# --effort <level> and --model <name> override the config's [sessions] effort and model (by default high and opus) for
# implementation sessions; follow-up sessions take its followup_effort and followup_model, else the implementation sessions'.
# --relay is for a session relaying gates (the run-plan skill). It never reads the terminal: at a gate it writes
# plan-runs/<run id>/gate.md, with the review page's folder copied under review/, and exits 3; at a start-up question it
# prints it and exits 4. --from <step> --answer <text> resumes the gate (empty: its default); --yes answers yes.
# The config's setup commands run in the worktree at every start, and its gates on each step's commit, stopping at the first
# failure; a failing gate goes back to the session twice before it waits for the user. With [end_checks] the run ends by
# listing each step's checks. Logs stay in <git common dir>/plan-runs/<run id>/; commits stay local.
# A gate whose report ends with a handoff (protocol.md) is answered in a new follow-up session, started from the step file,
# the gate, the handoff and the answer. Every other gate, a failed gate and an interrupted run resume the step's current session.
# Each session call's token use and the points of the account's 5-hour usage limit it used (from its first reading to its
# last; the readings are account-wide, so other use at the same time counts too) go to the run folder's usage.tsv, kept across
# the reruns that answer gates. Each call ends with its points and the latest 5-hour and weekly readings; each step with its
# API calls, context at start, median and peak, cache reads, output and points per session role; the run with every step's,
# its total and the latest readings.
# Every call gets the run folder's session-settings.json: only the config's MCP servers and the enabled plugins it keeps, and no
# claude.ai-synced skills. Servers are allowlisted, not cut with --strict-mcp-config, which makes cmux's claude wrapper drop cmux-cua.

fail() {
	echo "run_plan: $1" >&2
	exit 1
}

script_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && /bin/pwd -P) || exit 1
for tool in python3 git; do
	command -v "$tool" > /dev/null || fail "$tool not found."
done
common_dir=$(git rev-parse --path-format=absolute --git-common-dir) || exit 1
main=$(cd "$(dirname "$common_dir")" && /bin/pwd -P) || exit 1
config=$(python3 "$script_dir/lib/config.py" "$main/.claude/run-plan.toml") || exit 1
eval "$config"

ph_id='{id}'
ph_group='{group}'
ph_branch='{branch}'

# prints the plan_folder or run_id pattern $1 with its placeholders shown as <id> and <group>
shown() {
	local value=${1//"$ph_group"/<group>}
	echo "${value//"$ph_id"/<id>}"
}

# prints $1 in lowercase with each run of characters other than letters and digits as one -, or $2 when nothing is left
slug() {
	local value
	value=$(printf '%s' "$1" | LC_ALL=C tr '[:upper:]' '[:lower:]' | LC_ALL=C sed -E 's/[^a-z0-9]+/-/g; s/^-//; s/-$//')
	echo "${value:-$2}"
}

# prints the arguments joined with ", ", or none without any
listed() {
	local joined
	if [ $# = 0 ]; then
		echo none
		return
	fi
	joined=$(printf ', %s' "$@")
	echo "${joined#, }"
}

usage() {
	local options="[--from <step>] [--to <step>]"
	[ -z "$cfg_approval_option" ] || options+=" [$cfg_approval_option]"
	[ "$cfg_review_gates" = 0 ] || options+=" [--no-review-gates]"
	options+=" [--budget <usd>] [--effort <level>] [--model <name>] [--relay] [--answer <text>] [--yes]"
	echo "Usage: run_plan.sh $options $(shown "$cfg_plan_folder")" >&2
	echo "       run_plan.sh --describe" >&2
	exit 1
}

describe() {
	local k same="the implementation sessions'"
	echo "plan folder: $(shown "$cfg_plan_folder") (run id: $(shown "$cfg_run_id"))"
	echo "options:"
	echo "  --from <step>: the first step to run, 1 by default; resumes the step's interrupted session when it has one"
	echo "  --to <step>: the last step to run, the plan's last by default"
	[ -z "$cfg_approval_option" ] || echo "  $cfg_approval_option: $cfg_approval_help"
	[ "$cfg_review_gates" = 0 ] || echo "  --no-review-gates: $cfg_review_help"
	echo "  --budget <usd>: caps each session call at that API-equivalent cost; uncapped by default"
	echo "  --effort <level>: the implementation sessions' effort (low, medium, high, xhigh, max), $cfg_effort by default;" \
		"follow-up sessions: ${cfg_followup_effort:-$same}"
	echo "  --model <name>: the implementation sessions' model, $cfg_model by default; follow-up sessions: ${cfg_followup_model:-$same}"
	echo "  --relay: for a session relaying gates: exits 3 at a gate, which it writes to gate.md, and 4 at a start-up question"
	echo "  --answer <text>: with --relay --from <step>, resumes the gate waiting at that step with the answer (empty: its default)"
	echo "  --yes: answers yes to a start-up question"
	echo "gates:"
	for k in "${!cfg_gate_names[@]}"; do
		echo "  ${cfg_gate_names[k]}: ${cfg_gate_runs[k]}"
	done
	if [ -n "$cfg_end_checks_section" ]; then
		echo "end-of-run checks: $cfg_end_checks_section: listed when the run ends. To check a step before later steps build on it," \
			"stop after it with --to and continue later with --from."
	fi
	echo "notification example: $cfg_notification_example"
}

from=1
to=""
approval_flipped=0
review_gates=1
budget=""
effort=$cfg_effort
model=$cfg_model
relay=0
answer_given=0
answer_arg=""
yes=0
plan=""
while [ $# -gt 0 ]; do
	case "$1" in
		--from) [ $# -ge 2 ] || usage; from=$2; shift 2 ;;
		--to) [ $# -ge 2 ] || usage; to=$2; shift 2 ;;
		--no-review-gates) [ "$cfg_review_gates" = 1 ] || usage; review_gates=0; shift ;;
		--budget) [ $# -ge 2 ] || usage; budget=$2; shift 2 ;;
		--effort) [ $# -ge 2 ] || usage; effort=$2; shift 2 ;;
		--model) [ $# -ge 2 ] || usage; model=$2; shift 2 ;;
		--relay) relay=1; shift ;;
		--answer) [ $# -ge 2 ] || usage; answer_arg=$2; answer_given=1; shift 2 ;;
		--yes) yes=1; shift ;;
		--describe) describe; exit 0 ;;
		-*) [ "$1" = "$cfg_approval_option" ] || usage; approval_flipped=1; shift ;;
		*) [ -z "$plan" ] || usage; plan=$1; shift ;;
	esac
done
[ -n "$plan" ] || usage
[[ $from =~ ^[1-9][0-9]*$ ]] || fail "--from must be a step number, got '$from'."
[ -z "$to" ] || [[ $to =~ ^[1-9][0-9]*$ ]] || fail "--to must be a step number, got '$to'."
[ -z "$budget" ] || [[ $budget =~ ^[0-9]+(\.[0-9]+)?$ ]] || fail "--budget must be an amount in USD, got '$budget'."
[[ $effort =~ ^(low|medium|high|xhigh|max)$ ]] || fail "--effort must be low, medium, high, xhigh or max, got '$effort'."
[ -n "$model" ] || fail "--model must not be empty."
followup_effort=${cfg_followup_effort:-$effort}
followup_model=${cfg_followup_model:-$model}
for tool in claude "${cfg_tools[@]}"; do
	command -v "$tool" > /dev/null || fail "$tool not found."
done

plan=${plan%/}
if [ -d "$plan" ]; then
	plan_abs=$(cd "$plan" && /bin/pwd -P)
else
	plan_abs="$main/$plan"
fi
plan_rel=${plan_abs#"$main"/}
plan_dir=${cfg_plan_folder%/"$ph_id"}
id_pattern='^[^/]+$'
if [ "${plan_dir%/"$ph_group"}" != "$plan_dir" ]; then
	plan_dir=${plan_dir%/"$ph_group"}
	id_pattern='^[^/]+/[^/]+$'
fi
case "$plan_rel" in
	"$plan_dir"/*) plan_ids=${plan_rel#"$plan_dir"/} ;;
	*) plan_ids="" ;;
esac
[[ $plan_ids =~ $id_pattern ]] || fail "$plan is not a plan folder like $main/$(shown "$cfg_plan_folder")."
[ -f "$plan_abs/summary.md" ] || fail "$plan_rel has no summary.md."
id=${plan_ids##*/}
group=""
[[ $plan_ids != */* ]] || group=${plan_ids%/*}
run_id=${cfg_run_id//"$ph_group"/$group}
run_id=${run_id//"$ph_id"/$id}

steps=()
while IFS= read -r step; do
	steps+=("$step")
done < <(printf '%s\n' "$plan_abs"/step*.md | sed -n 's|.*/step\([0-9][0-9]*\)\.md$|\1|p' | sort -n)
[ ${#steps[@]} -gt 0 ] || fail "$plan_rel has no step files."
last=${steps[${#steps[@]} - 1]}
to=${to:-$last}
[ -f "$plan_abs/step$from.md" ] || fail "$plan_rel has no step$from.md."
[ -f "$plan_abs/step$to.md" ] || fail "$plan_rel has no step$to.md."
[ "$from" -le "$to" ] || fail "--from $from is after --to $to."

wt="$main/.claude/worktrees/$run_id"
branch="worktree-$run_id"
run_dir="$common_dir/plan-runs/$run_id"
body_file="$run_dir/body.txt"
# the review pages --no-review-gates passed, kept across the reruns that answer gates
reviews="$run_dir/reviews.txt"
[ "$answer_given" = 1 ] || rm -f "$reviews"
# each session call's token use and 5-hour limit readings, kept across the reruns that answer gates
ledger="$run_dir/usage.tsv"
[ "$answer_given" = 1 ] || rm -f "$ledger"
# the end-of-run checks of the step's last report that had them
checks_file="$run_dir/checks.txt"
# the end-of-run checks of each step committed since the last run that reached its end
checks_dir="$run_dir/checks"
msg_file="$run_dir/commit_message.txt"
settings_file="$run_dir/session-settings.json"
mkdir -p "$run_dir" || exit 1

# asks $1 on the terminal; succeeds on y. With --yes it succeeds; with --relay it prints $1 and exits 4.
confirm() {
	local reply
	[ "$yes" = 0 ] || return 0
	if [ "$relay" = 1 ]; then
		echo "run_plan: $1 Rerun with --yes to go ahead." >&2
		exit 4
	fi
	read -r -p "$1 [y/N] " reply < /dev/tty || return 1
	[[ $reply == [yY]* ]]
}

# fetches the base first when it is a remote-tracking branch, so a new worktree starts from the remote's latest commit
fetch_base() {
	local ref remote
	ref=$(git rev-parse --symbolic-full-name "$cfg_base" 2> /dev/null) || return 0
	while IFS= read -r remote; do
		case "$ref" in
			"refs/remotes/$remote/"*)
				git fetch --quiet "$remote" "${ref#"refs/remotes/$remote/"}" || exit 1
				return 0
				;;
		esac
	done < <(git remote)
}

# writes $settings_file from the config's servers and plugins and the plugins enabled in the worktree; Claude Code's own
# (@builtin) plugins stay as they are
write_settings() {
	local plugin_list code err="$run_dir/plugin-list.err" failure="couldn't list plugins (claude plugin list --json):"
	plugin_list=$(cd "$wt" && claude plugin list --json 2> "$err")
	code=$?
	[ "$code" = 0 ] || fail "$failure exit $code$(tail -n 1 "$err" | sed 's/^./: &/')"
	python3 -c '
import json, sys
count = int(sys.argv[1])
servers, kept = sys.argv[2 : 2 + count], sys.argv[2 + count :]
try:
    plugins = json.load(sys.stdin)
except ValueError:
    plugins = None
if not isinstance(plugins, list) or not all(isinstance(plugin, dict) and isinstance(plugin.get("id"), str) for plugin in plugins):
    sys.exit("its output is not a JSON list of plugins")
off = {
    plugin["id"]: False
    for plugin in plugins
    if plugin.get("enabled") is True and plugin["id"] not in kept and not plugin["id"].endswith("@builtin")
}
settings = {"allowedMcpServers": [{"serverName": name} for name in servers], "syncClaudeAiSkills": False, "enabledPlugins": off}
print(json.dumps(settings, indent=2))
' "${#cfg_mcp_servers[@]}" "${cfg_mcp_servers[@]}" "${cfg_plugins[@]}" <<< "$plugin_list" > "$settings_file" 2> "$err" \
		|| fail "$failure $(tail -n 1 "$err")"
}

if command -v caffeinate > /dev/null; then
	caffeinate -i -w $$ > /dev/null 2>&1 &
fi

if [ -d "$wt" ]; then
	[ "$from" != 1 ] || [ "$answer_given" = 1 ] || confirm "Worktree $wt exists. Run from step 1 in it?" || exit 1
	current=$(git -C "$wt" rev-parse --abbrev-ref HEAD) || exit 1
	[ "$current" = "$branch" ] || fail "$wt is on $current, not $branch."
elif [ "$from" != 1 ]; then
	fail "no worktree $wt for step $from; later steps continue in step 1's worktree."
elif git show-ref --verify --quiet "refs/heads/$branch"; then
	confirm "Branch $branch exists without a worktree. Check it out in $wt?" || exit 1
	git worktree add "$wt" "$branch" || exit 1
else
	fetch_base
	git worktree add --no-track -b "$branch" "$wt" "$cfg_base" || exit 1
fi

write_settings
for k in "${!cfg_setup_names[@]}"; do
	log="$run_dir/setup-$(slug "${cfg_setup_names[k]}" "$((k + 1))").log"
	echo "run_plan: setup: ${cfg_setup_names[k]}"
	(cd "$wt" && bash -c "${cfg_setup_runs[k]}") < /dev/null > "$log" 2>&1
	code=$?
	[ "$code" = 0 ] || fail "setup '${cfg_setup_names[k]}' failed (exit $code); see $log."
done
[ "$from" != 1 ] || [ "$answer_given" = 1 ] || rm -rf "$checks_dir"

approval_text=""
if [ -n "$cfg_approval_option" ]; then
	if { [ "$cfg_approval_default" = approved ] && [ "$approval_flipped" = 0 ]; } \
		|| { [ "$cfg_approval_default" = gated ] && [ "$approval_flipped" = 1 ]; }; then
		approval_text=$cfg_approval_approved
	else
		approval_text=$cfg_approval_gated
	fi
fi
review_text=""
if [ "$cfg_review_gates" = 1 ] && [ "$review_gates" = 1 ]; then
	review_text=$cfg_review_on
elif [ "$cfg_review_gates" = 1 ]; then
	review_text=$cfg_review_off
fi
# the first message's sentences that implementation and follow-up sessions share
unattended="the run-plan protocol in your system prompt applies, and this project's approvals are under Unattended runs in the skill or"
unattended+=" in its project notes. The session is already in the plan's worktree; read the plan from $plan_abs"
unattended+=" when the worktree lacks it."
run_notes=""
[ -z "$approval_text" ] || run_notes+=" $approval_text"
[ -z "$review_text" ] || run_notes+=" $review_text"
[ "$relay" = 0 ] || run_notes+=" Gates are answered from a phone."
gate_list=$(printf ', %s' "${cfg_gate_names[@]}")
system_prompt="$(cat "$script_dir/protocol.md")"$'\n\n'"This project's gate runs: ${gate_list#, }."
[ -z "$cfg_end_checks_section" ] || system_prompt+=$'\n'"This project's end-of-run checks section: $cfg_end_checks_section."
n=""

stop() {
	[ -z "$n" ] || echo "run_plan: stopped at step $n; resume with --from $n."
	exit 1
}
trap 'echo; stop' INT

notify() {
	printf '\a'
	command -v osascript > /dev/null || return 0
	osascript -e 'on run argv' -e 'display notification (item 1 of argv) with title (item 2 of argv)' -e 'end run' \
		"$1" "run_plan: $run_id" > /dev/null 2>&1
}

# shows $body_file under the heading $1, reads the user's answer ($2 when empty; :stop ends the run) and sets the session's
# next message to $3 followed by it. With --relay it writes the gate to gate.md, keeps $2 and $3 for --answer, and exits 3.
ask() {
	if [ "$relay" = 1 ]; then
		{ printf '%s\n' "$2"; printf '%s' "$3"; } > "$run_dir/step$n.pending"
		{ echo "# Step $n: $1"; echo; cat "$body_file"; echo; echo "Default answer: $2"; } > "$run_dir/gate.md"
		echo
		cat "$run_dir/gate.md"
		echo "run_plan: waiting at a gate ($run_dir/gate.md); resume with --relay --from $n --answer '<answer>'."
		exit 3
	fi
	local answer
	notify "Step $n: $1"
	echo
	echo "==== Step $n: $1 ===="
	cat "$body_file"
	echo "===="
	read -r -p "Answer (empty: '$2'; :stop ends the run): " answer < /dev/tty || stop
	[ "$answer" != ":stop" ] || stop
	message="$3${answer:-$2}"
	take_handoff
}

# after the answer to a gate whose report had a handoff, makes the next call start a follow-up session instead of resuming
take_handoff() {
	[ -f "$handoff_file" ] || return 0
	rm -f "$handoff_file"
	session=""
	role=follow-up
}

# reads the step's session and its role from its session file; a file without a role, from an earlier run, is implementation
read_session() {
	{ read -r session; read -r role; } < "$run_dir/step$n.session"
	role=${role:-implementation}
}

# prints a follow-up session's first message up to the answer: what the session is, then the gate in $body_file and its handoff
followup_message() {
	local intro="Continue step $n of the plan $plan_rel (step$n.md) with the autonomous-developer skill, as an unattended run:"
	intro+=" $unattended"
	intro+=" This session continues from a handoff that an earlier session of this step wrote at a gate; the worktree's"
	intro+=" uncommitted changes are that session's work.$run_notes"
	printf "%s\n\nThe gate:\n%s\n\nHandoff:\n%s\n\nThe user's answer: " "$intro" "$(cat "$body_file")" "$(cat "$handoff_file")"
}

# sends $1 to the step's session (a new one when $session is empty) and records the session with its role; sets session,
# subtype, status and has_handoff, writes the report body to $body_file, from a DONE report that has them the end-of-run
# checks to $checks_file, and a NEEDS_INPUT report's handoff to $handoff_file; adds the call to the ledger
call() {
	local session_model=$model session_effort=$effort
	[ "$role" != follow-up ] || { session_model=$followup_model; session_effort=$followup_effort; }
	local args=(-p --output-format stream-json --verbose --model "$session_model" --effort "$session_effort" --permission-mode auto
		--permission-prompts none --settings "$settings_file" --add-dir "$plan_abs" --disallowedTools AskUserQuestion
		--append-system-prompt "$system_prompt")
	[ -z "$budget" ] || args+=(--max-budget-usd "$budget")
	[ -z "$session" ] || args+=(--resume "$session")
	calls=$((calls + 1))
	local out="$run_dir/step$n.$calls.json" row parsed denials
	local parse_args=("$out" "$body_file" "$handoff_file")
	[ -z "$cfg_end_checks_section" ] || parse_args+=("$cfg_end_checks_section" "$checks_file")
	echo "run_plan: step $n, session call $calls started at $(date +%H:%M)"
	# the call's result file exists from its start, so an interrupted call's number isn't reused
	: > "$out"
	# the message goes on stdin, so an answer starting with - isn't read as an option
	printf '%s' "$1" | (cd "$wt" && HERES_TASK="$run_id step $n/$last: $title" claude "${args[@]}") \
		> "$run_dir/step$n.$calls.stream.jsonl" 2> "$run_dir/step$n.$calls.err"
	row=$(python3 "$script_dir/lib/report.py" call "$run_dir" "$n" "$calls" "$role") || exit 1
	rm -f "$handoff_file"
	parsed=$(python3 "$script_dir/lib/report.py" parse "${parse_args[@]}") || exit 1
	{ read -r session; read -r subtype; read -r status; read -r denials; read -r has_handoff; } <<< "$parsed"
	[ -n "$session" ] || fail "step $n's session call $calls returned no result; see $run_dir/step$n.$calls.err."
	printf '%s\n%s\n' "$session" "$role" > "$run_dir/step$n.session"
	printf '%s\n' "$row" >> "$ledger"
	echo "run_plan: step $n, session call $calls ended: ${status:-$subtype}," \
		"$(python3 "$script_dir/lib/report.py" limit "$run_dir" "$n" "$calls"), $denials permission denials"
}

# copies the folder of the review page on the `review: <path>` line of $body_file under the run folder, and points the line
# at the copy, so the relaying session can publish it
stage_review() {
	local page dest size
	page=$(sed -n 's/^review:[[:space:]]*//p' "$body_file" | head -n 1)
	[ -n "$page" ] || return 0
	if [ ! -f "$page" ]; then
		printf '\nThe review page %s does not exist.\n' "$page" >> "$body_file"
		return 0
	fi
	size=$(du -sk "$(dirname "$page")" | cut -f1)
	if [ "$size" -gt 262144 ]; then
		printf '\nThe review page folder %s is over 256 MB, too large to publish; not copied.\n' "$(dirname "$page")" >> "$body_file"
		return 0
	fi
	dest="$run_dir/review/step$n.$calls"
	rm -rf "$dest" && mkdir -p "$dest" && cp -R "$(dirname "$page")"/. "$dest"/ || exit 1
	awk -v line="review: $dest/$(basename "$page")" '/^review:/ && !done { print line; done = 1; next } { print }' \
		"$body_file" > "$body_file.tmp" && mv "$body_file.tmp" "$body_file" || exit 1
}

# with --no-review-gates: copies the review page of a DONE report like a gate's, records it for the list at the run's end
# and drops its line from the report, which becomes the commit message
keep_review() {
	grep -q '^review:' "$body_file" || return 0
	stage_review
	local page
	page=$(sed -n 's/^review:[[:space:]]*//p' "$body_file" | head -n 1)
	# a step reports DONE again after a failed gate, so its earlier entry goes
	if [ -f "$reviews" ]; then
		grep -v "^step $n: " "$reviews" > "$reviews.tmp"
		mv "$reviews.tmp" "$reviews" || exit 1
	fi
	echo "step $n: $page" >> "$reviews"
	grep -v '^review:' "$body_file" > "$body_file.tmp"
	mv "$body_file.tmp" "$body_file" || exit 1
}

# runs the config's gate number $1 in the worktree; on a failure writes its output tail to $body_file
gate_check() {
	local name=${cfg_gate_names[$1]} log code
	log="$run_dir/step$n.$calls.gate-$(slug "$name" "$(($1 + 1))").log"
	(cd "$wt" && RUN_PLAN_BRANCH=$branch bash -c "${cfg_gate_runs[$1]}") < /dev/null > "$log" 2>&1
	code=$?
	if [ "$code" = 0 ]; then
		echo "run_plan: gate: $name passed"
		return 0
	fi
	echo "run_plan: gate: $name failed (exit $code); see $log"
	{ echo "The gate's $name failed (exit $code) on the step's changes. The last lines of its output:"; tail -n 60 "$log"; } \
		> "$body_file"
	return 1
}

# commits the step and runs the gates in order on that commit, stopping at the first failure, which undoes the commit
commit_and_gate() {
	local k
	git -C "$wt" add -A || exit 1
	if git -C "$wt" diff --cached --quiet; then
		echo "run_plan: step $n reported done with no changes; nothing committed."
		return 0
	fi
	git -C "$wt" commit --quiet -F "$msg_file" || exit 1
	echo "run_plan: running the gate on step $n's commit"
	for k in "${!cfg_gate_names[@]}"; do
		gate_check "$k" && continue
		git -C "$wt" reset --quiet --soft HEAD~1 || exit 1
		return 1
	done
}

# keeps step $n's end-of-run checks for the list at the run's end: the session's, else the step file's section, else None.
keep_checks() {
	local from_step
	mkdir -p "$checks_dir" || exit 1
	from_step=$(SECTION=$cfg_end_checks_section awk '
		BEGIN { section = tolower(ENVIRON["SECTION"]) }
		on && /^#/ { exit }
		on { print; next }
		/^#/ { heading = tolower($0); sub(/^#+[[:space:]]*/, "", heading); if (index(heading, section) == 1) on = 1 }
	' "$plan_abs/step$n.md" | sed -e '/./,$!d')
	{
		echo "## Step $n: $title"
		echo
		if [ -s "$checks_file" ]; then
			cat "$checks_file"
		elif [ -n "$from_step" ]; then
			echo "The session's report had no $cfg_end_checks_section section; these are step$n.md's."
			echo
			echo "$from_step"
		else
			echo "None."
		fi
	} > "$checks_dir/step$n.md"
}

echo "run_plan: $plan_rel, steps $from to $to of $last, in $wt ($branch); logs in $run_dir"
echo "run_plan: sessions: $model at $effort, follow-ups $followup_model at $followup_effort;" \
	"MCP servers: $(listed "${cfg_mcp_servers[@]}"); plugins kept: $(listed "${cfg_plugins[@]}")"
for n in "${steps[@]}"; do
	if [ "$n" -lt "$from" ] || [ "$n" -gt "$to" ]; then
		continue
	fi
	title=$(sed -n '/^#/{s/^#*[[:space:]]*//;p;q;}' "$plan_abs/step$n.md" \
		| sed -E 's/^Step[[:space:]]*[0-9]+[[:space:]]*(—|:|-)[[:space:]]*//')
	[ -n "$title" ] || title="step$n.md"
	echo
	echo "== $run_id step $n of $last: $title"
	step_base=$(git -C "$wt" rev-parse HEAD) || exit 1
	session=""
	role=implementation
	# numbering goes on from earlier runs of the step, so their logs stay
	calls=$(printf '%s\n' "$run_dir/step$n".*.json | grep -c "/step$n\.[0-9][0-9]*\.json$")
	gate_fails=0
	format_fails=0
	pending="$run_dir/step$n.pending"
	# a gate's handoff, kept until the gate is answered
	handoff_file="$run_dir/step$n.handoff"
	if [ "$answer_given" = 1 ] && [ "$n" = "$from" ]; then
		[ -f "$pending" ] && [ -f "$run_dir/step$n.session" ] || fail "step $n has no gate waiting for an answer."
		read_session
		message="$(tail -n +2 "$pending")${answer_arg:-$(head -n 1 "$pending")}"
		take_handoff
		rm -f "$pending" "$run_dir/gate.md"
	elif [ -f "$run_dir/step$n.session" ]; then
		read_session
		message="The run was interrupted. Continue step $n; the worktree may have changed since, so check git status first."
		[ "$relay" = 0 ] || message+=" Gates are answered from a phone."
		rm -f "$pending" "$handoff_file" "$run_dir/gate.md"
	else
		rm -f "$checks_file"
		message="Implement step $n of the plan $plan_rel (step$n.md) with the autonomous-developer skill, as an unattended run:"
		message+=" $unattended$run_notes"
		if [ -n "$(git -C "$wt" status --porcelain)" ]; then
			message+=" The worktree holds uncommitted changes from an earlier run of this step; continue from them."
		fi
	fi
	while true; do
		call "$message"
		case "$subtype" in
			success) ;;
			error_max_budget_usd)
				echo "The session reached the --budget cap of $budget USD API-equivalent for this call." > "$body_file"
				ask "budget cap reached" "Continue the step."
				continue
				;;
			*) fail "step $n's session ended with '$subtype'; see $run_dir/step$n.$calls.json. Resume with --from $n." ;;
		esac
		case "$status" in
			NEEDS_INPUT)
				[ "$relay" = 0 ] || stage_review
				prefix=""
				[ "$has_handoff" = 0 ] || prefix=$(followup_message)
				ask "needs input" "Take your recommendation." "$prefix"
				;;
			DONE)
				[ "$review_gates" = 1 ] || keep_review
				{ printf 'Step %s: %s\n\n' "$n" "$title"; cat "$body_file"; } > "$msg_file"
				commit_and_gate && break
				gate_fails=$((gate_fails + 1))
				fix="Fix the cause, rerun what covers it, then report again."
				if [ "$gate_fails" -le 2 ]; then
					message="$(cat "$body_file")"$'\n\n'"$fix"
				else
					ask "the gate failed $gate_fails times" "$fix" "$(cat "$body_file")"$'\n\n'"The user's answer: "
				fi
				;;
			*)
				format_fails=$((format_fails + 1))
				message="End with the report the run-plan protocol describes."
				if [ "$format_fails" -gt 1 ]; then
					{ echo "The session ended without a status line. Its last message:"; cat "$body_file"; } > "$body_file.tmp"
					mv "$body_file.tmp" "$body_file"
					ask "no status line" "$message"
				fi
				;;
		esac
	done
	[ -z "$cfg_end_checks_section" ] || keep_checks
	rm -f "$run_dir/step$n.session" "$checks_file" "$handoff_file"
	if [ "$(git -C "$wt" rev-parse HEAD)" != "$step_base" ]; then
		echo "run_plan: step $n committed as $(git -C "$wt" log -1 --format=%h)"
	fi
	python3 "$script_dir/lib/report.py" step "$run_dir" "$n" || exit 1
done
n=""
echo
if [ -s "$reviews" ]; then
	echo "run_plan: review pages passed without a gate (--no-review-gates):"
	sed 's/^/  /' "$reviews"
fi
if [ -n "$cfg_end_checks_section" ]; then
	checks_out="$run_dir/$(slug "$cfg_end_checks_section" end-of-run-checks).md"
	: > "$checks_out"
	for k in "${steps[@]}"; do
		if [ "$k" -le "$to" ] && [ -f "$checks_dir/step$k.md" ]; then
			[ ! -s "$checks_out" ] || echo >> "$checks_out"
			cat "$checks_dir/step$k.md" >> "$checks_out"
		fi
	done
	rm -rf "$checks_dir"
	echo "run_plan: $cfg_end_checks_section of the steps run (also in $checks_out):"
	echo
	cat "$checks_out"
	echo
fi
echo "run_plan: commits on $branch:"
git -C "$wt" log --format='  %h %s' "$cfg_base..$branch"
python3 "$script_dir/lib/report.py" total "$run_dir" || exit 1
limits=$(python3 "$script_dir/lib/report.py" limit "$run_dir") || exit 1
echo "run_plan: steps $from to $to done in $wt ($branch), $limits. ${cfg_finish//"$ph_branch"/$branch}"
