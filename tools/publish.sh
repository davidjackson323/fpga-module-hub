#!/usr/bin/env bash
# Publish this project to its GitHub repository.
#
#   tools/publish.sh "what changed"
#
# The working copy lives in the workspace; this syncs it into a checkout of the
# public repository and pushes. The public repository is the canonical one -
# anyone can clone it and send changes back.
set -euo pipefail

REPO="${REPO:-fpga-module-hub}"
REMOTE="${REMOTE:-https://github.com/davidjackson323/$REPO.git}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="${WORK:-/tmp/$REPO-publish}"

if [ $# -lt 1 ]; then
  echo "usage: tools/publish.sh \"what changed\"" >&2
  exit 2
fi

echo "==> preparing $WORK"
rm -rf "$WORK"
mkdir -p "$WORK"

if git clone -q "$REMOTE" "$WORK" 2>/dev/null; then
  echo "    cloned"
else
  git init -q -b main "$WORK"
  git -C "$WORK" remote add origin "$REMOTE"
  echo "    new repository"
fi

echo "==> syncing the working copy"
rsync -a --delete \
  --exclude '.git' \
  --exclude '.venv' \
  --exclude 'artifacts' \
  --exclude '__pycache__' \
  --exclude '.pytest_cache' \
  "$ROOT/" "$WORK/"

cd "$WORK"
git add -A
if git diff --cached --quiet; then
  echo "    nothing to publish"
  exit 0
fi
git -c user.name="David Jackson" -c user.email="david.jackson323@gmail.com" \
  commit -q -m "$1"
git push -q origin HEAD
echo "==> published: $1"
