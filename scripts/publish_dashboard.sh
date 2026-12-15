#!/bin/bash
# Publish dashboard.html to GitHub Pages (branch gh-pages, served as index.html).
#
# Builds a single-commit gh-pages branch with git plumbing and force-pushes it,
# so the repo doesn't accumulate a ~1 MB dashboard commit twice a day, and the
# working tree / current branch are never touched.
#
# Called automatically after a full scheduled pipeline run (see
# scripts/run_pipeline.py). Set PUBLISH_DASHBOARD=0 to skip.
set -euo pipefail

cd "$(dirname "$0")/.."

if [ ! -s dashboard.html ]; then
    echo "publish: dashboard.html missing or empty — skipping" >&2
    exit 1
fi

blob=$(git hash-object -w dashboard.html)
empty=$(git hash-object -w /dev/null)
tree=$(printf '100644 blob %s\tindex.html\n100644 blob %s\t.nojekyll\n' "$blob" "$empty" | git mktree)
commit=$(git commit-tree "$tree" -m "Publish dashboard $(date '+%Y-%m-%d %H:%M')")

git push --force --quiet origin "$commit:refs/heads/gh-pages"
echo "publish: dashboard pushed to gh-pages ($commit)"
