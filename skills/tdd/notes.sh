#!/bin/bash

# Prints a project's notes for a shared skill: notes.sh <project dir> <skill> prints <project dir>/.claude/skill-notes/<skill>.md.
# Without readable notes it prints one line saying why, and it always exits 0, because a failing insertion command stops the skill from loading.

export LC_ALL=C

malformed() {
	echo "notes.sh: the insertion call is malformed; fix it in the skill's SKILL.md. The general rules apply alone."
	exit 0
}

[ $# -eq 2 ] && [ -n "$1" ] || malformed
case $2 in
'' | *[!A-Za-z0-9-]*) malformed ;;
esac

notes="$1/.claude/skill-notes/$2.md"
if [ ! -e "$notes" ] && [ ! -L "$notes" ]; then
	echo "This project has no notes for the $2 skill, so the general rules apply alone."
elif [ ! -f "$notes" ] || [ ! -r "$notes" ] || ! cat "$notes" 2>/dev/null; then
	echo "notes.sh: $notes can't be read, so the general rules apply alone."
fi
exit 0
