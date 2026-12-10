#!/usr/bin/env bash
# Add files to a version's draft release on GitHub: the build workflows' last step (.github/workflows/*.yml).
#
#     scripts/release-upload.sh <tag> <owner/repo> [file...]
#
# Needs gh, with GH_TOKEN allowed to write the repository's contents. release.yml makes the draft as soon as the tag is
# pushed; the builds take many minutes, so it is normally there when they finish. This makes it only when GitHub's answer
# really is "no release with this tag" (a 500 or a timeout is asked again, never taken for "none"), checks afterwards
# that exactly one release has the tag (several drafts for one tag would split the files between them, and the website's
# releases/latest/download/<name> links would break), then uploads, trying again when GitHub answers 500 for a moment.
# With no files it only makes sure the draft is there (release.yml). Never publishes: the owner reads the draft and does.
set -euo pipefail

if [ "$#" -lt 2 ]; then
  echo "usage: $0 <tag> <owner/repo> [file...]" >&2
  exit 2
fi
tag=$1
repo=$2
shift 2
if ! [[ $tag =~ ^[A-Za-z0-9._/-]+$ && $repo =~ ^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$ ]]; then
  echo "release-upload: '$tag' or '$repo' doesn't look like a tag and an owner/repo" >&2
  exit 2
fi
for f in "$@"; do
  if [ ! -f "$f" ]; then
    echo "release-upload: $f doesn't exist: nothing uploaded" >&2
    exit 1
  fi
done

TRIES=${RELEASE_UPLOAD_TRIES:-5}
WAIT=${RELEASE_UPLOAD_WAIT:-15}   # seconds, times the try's number

# How many releases (drafts and published) have this tag. Fails when GitHub couldn't be asked: that is never "none".
count() {
  local ids
  ids=$(gh api --paginate "repos/$repo/releases?per_page=100" --jq ".[] | select(.tag_name == \"$tag\") | .id") || return 1
  if [ -z "$ids" ]; then echo 0; else wc -l <<<"$ids" | tr -d ' '; fi
}

# The number of releases with the tag, asking again while GitHub doesn't answer; stops the job if it never does.
count_retrying() {
  local i n
  for ((i = 1; i <= TRIES; i++)); do
    if n=$(count); then
      echo "$n"
      return 0
    fi
    echo "release-upload: GitHub didn't answer which releases there are (try $i of $TRIES)" >&2
    [ "$i" -lt "$TRIES" ] && sleep $((i * WAIT))
  done
  echo "release-upload: couldn't ask GitHub for $repo's releases: nothing made, nothing uploaded" >&2
  return 1
}

made=0
for ((i = 1; i <= TRIES; i++)); do
  n=$(count_retrying)
  if [ "$n" -ge 1 ]; then
    break
  fi
  # GitHub really said there is none: make the draft. --verify-tag: never a new tag, only the one that was pushed.
  echo "release-upload: no release for $tag yet: making the draft" >&2
  if gh release create "$tag" -R "$repo" --draft --verify-tag --title "Farm Stories $tag" \
    --notes "What changed: CHANGELOG.md. How to install: docs/INSTALL.md." >/dev/null; then
    made=1
    break
  fi
  # it may have been made all the same (a 500 after the work was done): the next look says
  [ "$i" -lt "$TRIES" ] && sleep $((i * WAIT))
done

# Exactly one release with the tag, or stop: two workflows finishing together could each have made one. GitHub's list
# can lag a moment behind a release just made, so a missing one is asked again.
for ((i = 1; i <= TRIES; i++)); do
  n=$(count_retrying)
  [ "$n" -ge 1 ] && break
  [ "$i" -lt "$TRIES" ] && sleep $((i * WAIT))
done
if [ "$n" -eq 0 ]; then
  echo "release-upload: couldn't make a release for $tag: nothing uploaded" >&2
  exit 1
elif [ "$n" -gt 1 ]; then
  echo "release-upload: $n releases have the tag $tag, not one: keep the one with the files, delete the other drafts" \
    "(github.com/$repo/releases), then run the failed jobs again" >&2
  exit 1
fi
[ "$made" = 1 ] && echo "release-upload: made the draft release $tag" >&2

if [ "$#" -eq 0 ]; then
  echo "release-upload: the release for $tag is there"
  exit 0
fi
for ((i = 1; i <= TRIES; i++)); do
  if gh release upload "$tag" "$@" -R "$repo" --clobber; then
    echo "release-upload: $# file(s) added to $tag: $*"
    exit 0
  fi
  echo "release-upload: the upload failed (try $i of $TRIES)" >&2
  [ "$i" -lt "$TRIES" ] && sleep $((i * WAIT))
done
echo "release-upload: couldn't upload to $tag" >&2
exit 1
