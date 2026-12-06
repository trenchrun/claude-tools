#!/bin/bash

# Runs shellcheck on the repo's shell scripts, tracked or new, then the Python tests; stops at the first failure.
set -euo pipefail

cd "$(dirname "$0")/.."

scripts=()
while IFS= read -r -d '' file; do
	if [ -f "$file" ]; then
		scripts+=("$file")
	fi
done < <(git ls-files -z --cached --others --exclude-standard -- '*.sh')
if [ ${#scripts[@]} -gt 0 ]; then
	shellcheck "${scripts[@]}"
fi

python3 -m unittest discover --start-directory tests
