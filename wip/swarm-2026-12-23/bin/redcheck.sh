#!/bin/bash
# redcheck.sh <branch> <worktree-dir>: for each fix commit, restore non-test files to the parent and run the tests that commit touched.
S=/tmp/claude-0/s/719612208334/scratchpad; B=$1; W=$2
cd /home/user/stapled-news && git worktree add -q --detach $W $B 2>/dev/null; cd $W || exit 1; . $S/bin/env.sh
for c in $(git rev-list --reverse --no-merges 7bd3f6e..$B); do
  git checkout -q --detach $c
  tests=$(git show --name-only --format= $c | grep -E '^tests/.*\.py$'); src=$(git show --name-only --format= $c | grep -E '^(src|scripts)/')
  if [ -z "$tests" ] || [ -z "$src" ]; then echo "$(git log -1 --format='%h %s' $c | cut -c1-80) | no src+py-test pair"; continue; fi
  green=$(pytest -q -p no:cacheprovider $tests 2>&1 | tail -1)
  git checkout -q $c^ -- $src 2>/dev/null || true
  red=$(pytest -q -p no:cacheprovider $tests 2>&1 | tail -1)
  git checkout -q -f $c; git reset -q --hard
  echo "$(git log -1 --format='%h %s' $c | cut -c1-80) | with: $green | without: $red"
done
