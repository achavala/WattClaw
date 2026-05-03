#!/usr/bin/env bash
# Publish the WattClaw repo to GitHub. Run from the repo root.
#
# Defaults: public repo named `wattclaw` under your authenticated GitHub user.
# Override:  REPO_NAME=foo VISIBILITY=private OWNER=youruser ./scripts/publish_to_github.sh
set -euo pipefail

REPO_NAME="${REPO_NAME:-wattclaw}"
VISIBILITY="${VISIBILITY:-public}"          # public|private
OWNER="${OWNER:-}"                          # blank = your default user

if ! command -v gh >/dev/null 2>&1; then
  cat <<EOF
gh CLI not found. Install it once with:
  brew install gh
Then re-run this script.
EOF
  exit 1
fi

if ! gh auth status >/dev/null 2>&1; then
  echo "gh is not authenticated. Run:  gh auth login"
  exit 1
fi

# Configure local commit identity if not set.
if ! git config --get user.email >/dev/null; then
  email="$(gh api user -q .email 2>/dev/null || true)"
  user="$(gh api user -q .login 2>/dev/null || true)"
  [ -n "$email" ] && git config user.email "$email"
  [ -n "$user" ]  && git config user.name "$user"
fi

target="${OWNER:+$OWNER/}$REPO_NAME"
echo "Creating GitHub repo: $target ($VISIBILITY) and pushing main + tags…"

gh repo create "$target" \
  --"$VISIBILITY" \
  --source . \
  --remote origin \
  --push

# Push any tags (e.g. v0.4.0 → triggers the release workflow if PyPI is configured).
git push origin --tags

echo
echo "Done."
echo "Repo:   https://github.com/$(gh api user -q .login 2>/dev/null)/${REPO_NAME}"
echo "Tags pushed: $(git tag | tr '\n' ' ')"
echo
echo "If you want PyPI auto-publishing on tags, add 'wattclaw' as a Trusted Publisher"
echo "on https://pypi.org/manage/account/publishing/ pointing at .github/workflows/release.yml"
