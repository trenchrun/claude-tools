#!/bin/bash

# Links each skills/<name> folder that holds a SKILL.md into ~/.claude/skills; a config that CLAUDE_CONFIG_DIR names gets none.
# Reruns replace the links; an entry that isn't a link is left alone and makes the script exit 1 after linking the rest.

repo=$(cd "$(dirname "$0")/.." && /bin/pwd -P) || exit 1

config="$HOME/.claude"
if [ ! -d "$config" ]; then
	echo "install: $config does not exist; run claude once first." >&2
	exit 1
fi
mkdir -p "$config/skills" || exit 1

status=0
for skill in "$repo"/skills/*/; do
	skill=${skill%/}
	[ -f "$skill/SKILL.md" ] || continue
	link="$config/skills/$(basename "$skill")"
	if [ -e "$link" ] && [ ! -L "$link" ]; then
		echo "install: $link exists and isn't a link; left alone." >&2
		status=1
		continue
	fi
	ln -sfn "$skill" "$link" || exit 1
	echo "linked $link -> $skill"
done
exit "$status"
