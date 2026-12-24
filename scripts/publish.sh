#!/usr/bin/env bash
# Run on the Mac. Nothing on the brain gets this account's GitHub credentials.
set -euo pipefail
fail() { echo "$*" >&2; exit 1; }
[[ $# == 2 ]] || fail "usage: scripts/publish.sh OWNER/REPO agent/task"
repo=$1
branch=$2
[[ $repo =~ ^[a-zA-Z0-9][a-zA-Z0-9-]*/[a-zA-Z0-9_][a-zA-Z0-9_.-]*$ ]] || fail "invalid GitHub repo"
[[ $branch =~ ^agent/[a-zA-Z0-9][a-zA-Z0-9_-]*$ ]] || fail "use an agent/task branch"
export GH_HOST=github.com
base=$(gh repo view "$repo" --json defaultBranchRef --jq .defaultBranchRef.name)
[[ -n $base && $base != "$branch" ]] || fail "invalid target branch"
origin="https://github.com/$repo.git"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
git init --quiet --bare "$tmp"
cd "$tmp"
git fetch -q --no-tags "$origin" "refs/heads/$base"
target=$(git rev-parse FETCH_HEAD)
git -c fetch.fsckObjects=true fetch -q --no-tags "herdr@ai-brain:repos/$repo.git" "refs/heads/$branch"
head=$(git rev-parse --verify 'FETCH_HEAD^{commit}')

# If publication succeeded but the Mac disconnected, return the existing PR.
existing=$(gh pr list --repo "$repo" --base "$base" --head "$branch" --state all \
  --json url,headRefOid --jq '.[0] | select(. != null) | [.headRefOid,.url] | @tsv')
if [[ -n $existing ]]; then
  [[ $existing == "$head"$'\t'* ]] || fail "branch already has a different PR, review it first"
  echo "${existing#*$'\t'}"
  exit 0
fi

git merge-base "$target" "$head" >/dev/null || fail "unrelated histories"
# A final diff alone can hide content that an earlier commit would publish.
git --no-pager log --reverse --format=fuller -m --patch --no-ext-diff --no-textconv "$target..$head" | cat -v
git --no-pager diff --stat --no-ext-diff --no-textconv "$target...$head" | cat -v
printf '\n%s  %s -> %s  commit %s\n' "$repo" "$branch" "$base" "$head"
read -r -p "Type PUBLISH to push this commit and open a PR: " answer
[[ $answer == PUBLISH ]] || fail "Nothing published."
git push "$origin" "$head:refs/heads/$branch"
gh pr create --repo "$repo" --head "$branch" --base "$base" \
  --title "${branch#agent/}" --body "Reviewed commit $head from the private brain."
