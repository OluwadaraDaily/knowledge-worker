#!/usr/bin/env sh

set -eu

ROOT_DIR=$(git rev-parse --show-toplevel)
cd "$ROOT_DIR"

# \x27 is a single quote; writing it literally inside this single-quoted string breaks it.
PATTERN='-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(sk|pk|rk)-[A-Za-z0-9_-]{20,}\b|\bgh[pousr]_[A-Za-z0-9_]{20,}\b|\bAIza[A-Za-z0-9_-]{30,}\b|\bxox[baprs]-[A-Za-z0-9-]{20,}\b|\b(password|passwd|secret|token|api[_-]?key)\s*[:=]\s*["\x27][^"\x27]+["\x27]'

# rg exits 1 when nothing matches. Anything higher (2 = error, 127 = not installed)
# means nothing was scanned, so the check must fail instead of passing silently.
STATUS=0
MATCHES=$(rg -l --hidden \
	--glob '!.git/**' \
	--glob '!.env' \
	--glob '!.env.*' \
	--glob '!node_modules/**' \
	--glob '!frontend/dist/**' \
	--glob '!backend/.venv/**' \
	-e "$PATTERN" .) || STATUS=$?
if [ "$STATUS" -gt 1 ]; then
	echo 'Secret scan could not run. Is ripgrep (rg) installed?' >&2
	exit 1
fi

if [ -n "$MATCHES" ]; then
	echo 'Potential secret detected in:'
	echo "$MATCHES"
	exit 1
fi
