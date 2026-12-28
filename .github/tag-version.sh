#!/usr/bin/env bash
# Tag this commit with the version in VERSION, unless that version has its tag already.
set -euo pipefail
version=$(cat VERSION)
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "VERSION must hold a version like 1.2.3" >&2; exit 1; }
tag=v$version

there=$(git ls-remote --tags origin "refs/tags/$tag")
if [ -n "$there" ]; then
    echo "$tag is there already. For a new one, change VERSION."
    exit
fi
git -c user.name='github-actions[bot]' -c user.email='41898282+github-actions[bot]@users.noreply.github.com' tag -a "$tag" -m "bi-os $version"
git push origin "refs/tags/$tag"
