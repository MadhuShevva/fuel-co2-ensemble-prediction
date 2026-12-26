#!/usr/bin/env bash
# Copy this repository's full history to a teammate's GitHub repository.
# Usage:  bash scripts/mirror_push.sh https://github.com/<teammate>/<repo>.git
# Run it on your own computer. Git asks for the teammate's sign-in itself
# (browser or credential manager); never put a token in the command or in chat.
set -euo pipefail
cd "$(dirname "$0")/.."
URL="${1:-}"
[ -n "$URL" ] || { echo "Usage: bash scripts/mirror_push.sh <teammate repo URL>" >&2; exit 1; }
case "$URL" in https://github.com/*) ;; *) echo "Use an https://github.com/... URL (no token in it)." >&2; exit 1;; esac
case "$URL" in *@*) echo "The URL must not contain a user name or token." >&2; exit 1;; esac

[ -z "$(git status --porcelain)" ] || { echo "You have uncommitted changes. Commit or stash them first." >&2; exit 1; }
git fetch origin --quiet
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || { echo "Your main differs from origin/main. Run: git pull" >&2; exit 1; }

git remote remove mirror 2>/dev/null || true
git remote add mirror "$URL"
echo "Pushing main (and tags) to $URL ..."
git push mirror main
git push mirror --tags
git remote remove mirror
echo "Done. Open $URL to check it."
