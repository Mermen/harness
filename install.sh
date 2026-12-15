#!/usr/bin/env bash
set -euo pipefail

installer=$(readlink -f -- "${BASH_SOURCE[0]}")
root=$(dirname -- "$installer")
version=$(<"$root/VERSION")
data_home=${XDG_DATA_HOME:-"$HOME/.local/share"}
releases="$data_home/harness/releases"
bin_dir=${HARNESS_BIN_DIR:-"$HOME/.local/bin"}
launcher="$bin_dir/harness"

if [[ ! $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  printf 'Некорректная версия в VERSION: %s\n' "$version" >&2
  exit 1
fi

release="$releases/$version"
if [[ -L $launcher ]]; then
  target=$(readlink -- "$launcher")
  if [[ $target != "$releases/"*/bin/harness ]]; then
    printf 'Путь уже занят: %s\n' "$launcher" >&2
    exit 1
  fi
elif [[ -e $launcher ]]; then
  printf 'Путь уже занят: %s\n' "$launcher" >&2
  exit 1
fi

mkdir -p -- "$releases" "$bin_dir"
release_stage=
link_stage=
cleanup() {
  if [[ -n $release_stage ]]; then rm -r -- "$release_stage"; fi
  if [[ -n $link_stage ]]; then rm -r -- "$link_stage"; fi
}
trap cleanup EXIT

if [[ ! -d $release ]]; then
  release_stage=$(mktemp -d "$releases/.install.XXXXXX")
  mkdir -- "$release_stage/release"
  cp -R -- "$root/bin" "$release_stage/release/"
  mkdir -- "$release_stage/release/config"
  cp -R -- "$root/config/agents" "$root/config/skills" "$root/config/opencode.jsonc" \
    "$root/config/.gitignore" "$release_stage/release/config/"
  mv -nT -- "$release_stage/release" "$release"
fi

link_stage=$(mktemp -d "$bin_dir/.harness.XXXXXX")
ln -s -- "$release/bin/harness" "$link_stage/harness"
mv -T -- "$link_stage/harness" "$launcher"
printf 'Harness %s установлен: %s\n' "$version" "$launcher"
