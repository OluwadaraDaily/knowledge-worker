#!/usr/bin/env sh

set -eu

ROOT_DIR=$(git rev-parse --show-toplevel)
cd "$ROOT_DIR"

# rg exits 1 when nothing matches. Anything higher (2 = error, 127 = not installed)
# means nothing was scanned, so the check must fail instead of passing silently.
scan() {
	rg -l "$@" || [ "$?" -eq 1 ] || {
		echo 'Debug-statement scan could not run. Is ripgrep (rg) installed?' >&2
		return 1
	}
}

PYTHON_MATCHES=$(scan -g '*.py' -e '\bprint\s*\(' backend)
FRONTEND_MATCHES=$(scan -g '*.{js,jsx,ts,tsx}' -e 'console\.(log|debug|info|warn|error)\s*\(|\bdebugger\b' frontend)
MATCHES=$(printf '%s\n%s\n' "$PYTHON_MATCHES" "$FRONTEND_MATCHES" | sed '/^$/d')

if [ -n "$MATCHES" ]; then
	echo 'Potential debug statement detected in:'
	echo "$MATCHES"
	exit 1
fi
