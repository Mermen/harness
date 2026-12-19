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
  printf 'Invalid version in VERSION: %s\n' "$version" >&2
  exit 1
fi

release="$releases/$version"
if [[ -L $launcher ]]; then
  target=$(readlink -- "$launcher")
  if [[ $target != "$releases/"*/bin/harness ]]; then
    printf 'Path is already in use: %s\n' "$launcher" >&2
    exit 1
  fi
elif [[ -e $launcher ]]; then
  printf 'Path is already in use: %s\n' "$launcher" >&2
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
  upstream="$root/vendor/mcp-servers/src/git"
  if [[ ! -f "$upstream/uv.lock" ]]; then
    git -C "$root" submodule update --init -- vendor/mcp-servers
  fi
  release_stage=$(mktemp -d "$releases/.install.XXXXXX")
  mkdir -- "$release_stage/release"
  cp -R -- "$root/bin" "$release_stage/release/"
  mkdir -- "$release_stage/release/config"
  cp -R -- "$root/config/agents" "$root/config/plugins" "$root/config/skills" "$root/config/tools" "$root/config/.gitignore" \
    "$release_stage/release/config/"
  bundled_git="$release_stage/release/vendor/mcp-servers/src/git"
  mkdir -p -- "$bundled_git"
  cp -R -- "$upstream/src" "$upstream/pyproject.toml" "$upstream/uv.lock" "$upstream/README.md" "$upstream/LICENSE" "$bundled_git/"
  (
    cd -- "$release_stage/release"
    find bin config vendor -type f -print0 | sort -z | xargs -0 sha256sum -- > SHA256SUMS
  )
  mv -nT -- "$release_stage/release" "$release"
fi

if [[ ! -x "$release/bin/harness" || ! -s "$release/bin/task_runner.py" ||
      ! -s "$release/bin/format_source.py" ||
      ! -s "$release/bin/git_mcp.py" || ! -s "$release/vendor/mcp-servers/src/git/uv.lock" ||
      ! -s "$release/bin/runtime_config.py" || ! -s "$release/config/tools/save_task.js" ||
      ! -s "$release/config/plugins/autonomous-permissions.js" ||
      ! -s "$release/SHA256SUMS" ]] ||
   ! (cd -- "$release" && sha256sum --quiet --strict --check SHA256SUMS); then
  printf 'Release %s is incomplete or damaged: %s\n' "$version" "$release" >&2
  exit 1
fi

link_stage=$(mktemp -d "$bin_dir/.harness.XXXXXX")
ln -s -- "$release/bin/harness" "$link_stage/harness"
mv -T -- "$link_stage/harness" "$launcher"
printf 'Harness %s installed at %s\n' "$version" "$launcher"
