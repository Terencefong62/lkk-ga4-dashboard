#!/bin/sh
# Push the current commit to GitHub. Cloudflare follows GitHub main.
# The team password stays a Worker secret and is never committed.
set -eu
branch=$(git rev-parse --abbrev-ref HEAD)
if [ "$branch" = "HEAD" ]; then
  echo "Detached HEAD. Nothing was published."
  exit 1
fi
git push origin "HEAD:refs/heads/$branch"
if [ "$branch" = "main" ]; then
  echo "GitHub main was updated. Cloudflare will deploy the Worker from main."
else
  echo "GitHub branch $branch was updated. Production Cloudflare follows main."
fi
