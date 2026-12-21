#!/bin/sh
# Push the current commit to GitHub, then deploy that same code to Cloudflare.
# The team password stays a Worker secret and is never committed.
set -eu
branch=$(git rev-parse --abbrev-ref HEAD)
if [ "$branch" = "HEAD" ]; then
  echo "Detached HEAD. Nothing was published."
  exit 1
fi
git push origin "HEAD:refs/heads/$branch"
npx wrangler deploy
