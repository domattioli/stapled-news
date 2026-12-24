#!/bin/bash
# For each commit: tests green at commit; red when only non-test files go back to the parent.
S=/tmp/claude-0/s/719612208334/scratchpad; cd $S/d/review-b || exit 1; . $S/bin/env.sh
for c in $(git rev-list --reverse 7bd3f6e..swarm/b); do
  git checkout -q --force $c && git clean -fdq
  T=$(git diff --name-only $c^ $c -- tests); M=$(git diff --name-only --diff-filter=M $c^ $c -- src scripts); A=$(git diff --name-only --diff-filter=A $c^ $c -- src scripts)
  g=$(python -m pytest -q -p no:cacheprovider $T 2>&1 | tail -1)
  [ -n "$M" ] && git checkout -q $c^ -- $M; [ -n "$A" ] && rm -f $A
  o=$(python -m pytest -q -p no:cacheprovider $T 2>&1)
  echo "== $(git log -1 --format='%h %s' $c)"; echo "   green: $g"; echo "   red:   $(echo "$o" | tail -1)"; echo "$o" | grep '^FAILED\|^ERROR' | cut -c1-200 | sed 's/^/     /'
  git checkout -q --force $c; git clean -fdq
done
git checkout -q --force --detach swarm/b
