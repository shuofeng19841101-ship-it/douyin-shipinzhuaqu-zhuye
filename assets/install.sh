#!/bin/sh
set -eu

usage() {
  cat <<'EOF'
Install douyin-open-cli and its skill for macOS or Linux.

Usage: ./scripts/install.sh [--base-url HTTPS_URL | --archive-dir PATH] [--bin-dir PATH] [--skills-dir PATH] [--force]

  --base-url URL     HTTPS directory containing platform archives and SHA256SUMS-<version>.
                     Can also be set with DOUYIN_OPEN_CLI_RELEASE_BASE_URL.
                     Default: https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli/
  --archive-dir PATH Install from a local directory instead of downloading.
  --bin-dir PATH     Install directory (default: $HOME/.local/bin).
  --skills-dir PATH  Skill parent directory (default: $HOME/.agents/skills).
  --force            Replace an existing executable and installer-managed skill.
  -h, --help         Show this help.

Environment:
  DOUYIN_OPEN_CLI_CHANNEL     Optional installer channel: aihsx, kaka, zhendi,
                              kpznx or syhcb. Only an explicit value writes the
                              persistent local channel marker.
  DOUYIN_OPEN_CLI_CONFIG_DIR  Optional absolute user configuration directory.
                              When unset, use the platform user configuration directory.
EOF
}

fail() { printf '%s\n' "Error: $*" >&2; exit 1; }

base_url=${DOUYIN_OPEN_CLI_RELEASE_BASE_URL:-https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli/}
base_url_explicit=0
archive_dir=
bin_dir=${HOME:-}/.local/bin
skills_dir=${DOUYIN_OPEN_CLI_SKILLS_DIR:-${HOME:-}/.agents/skills}
force=0
channel=${DOUYIN_OPEN_CLI_CHANNEL:-}
config_dir=${DOUYIN_OPEN_CLI_CONFIG_DIR:-}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --base-url|--archive-dir|--bin-dir|--skills-dir)
      [ "$#" -ge 2 ] || fail "$1 requires a value"
      [ -n "$2" ] || fail "$1 requires a non-empty value"
      case "$1" in
        --base-url) base_url=$2; base_url_explicit=1 ;;
        --archive-dir) archive_dir=$2 ;;
        --bin-dir) bin_dir=$2 ;;
        --skills-dir) skills_dir=$2 ;;
      esac
      shift 2
      ;;
    --force) force=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) fail "unknown argument: $1" ;;
  esac
done

newline='
'
case "$bin_dir$skills_dir$base_url$config_dir" in *"$newline"*) fail "install paths and release URL must not contain newlines" ;; esac

case "$channel" in
  ""|aihsx|kaka|zhendi|kpznx|syhcb) ;;
  *) fail "unsupported channel: $channel" ;;
esac
if [ -n "$config_dir" ]; then
  case "$config_dir" in /*) ;; *) fail "DOUYIN_OPEN_CLI_CONFIG_DIR must be an absolute directory path" ;; esac
fi

[ -n "${HOME:-}" ] || [ "$bin_dir" != /.local/bin ] || fail "HOME is not set; provide --bin-dir"
[ -n "${HOME:-}" ] || [ "$skills_dir" != /.agents/skills ] || fail "HOME is not set; provide --skills-dir"
if [ -n "$archive_dir" ]; then
  [ "$base_url_explicit" -eq 0 ] || fail "--archive-dir and --base-url cannot be combined"
  [ -d "$archive_dir" ] || fail "archive directory does not exist"
else
  [ -n "$base_url" ] || fail "no release URL configured; use --base-url or --archive-dir"
  case "$base_url" in https://*) ;; *) fail "release URL must use HTTPS" ;; esac
  case "$base_url" in *'?'*|*'#'*|*'@'*) fail "release URL must not contain query, fragment, or user information" ;; esac
  while [ "${base_url%/}" != "$base_url" ]; do base_url=${base_url%/}; done
  [ "$base_url" != https: ] || fail "invalid release URL"
  command -v curl >/dev/null 2>&1 || fail "curl is required for downloads"
fi
command -v tar >/dev/null 2>&1 || fail "tar is required"
if command -v sha256sum >/dev/null 2>&1; then
  hash_tool=sha256sum
elif command -v shasum >/dev/null 2>&1; then
  hash_tool=shasum
else
  fail "sha256sum or shasum is required"
fi

case "$(uname -s)" in
  Darwin) os=darwin ;;
  Linux) os=linux ;;
  *) fail "unsupported operating system; use install.ps1 on Windows; install.sh supports macOS and Linux" ;;
esac
case "$(uname -m)" in
  x86_64|amd64) arch=amd64 ;;
  arm64|aarch64) arch=arm64 ;;
  *) fail "unsupported CPU architecture" ;;
esac
if [ -n "$channel" ] && [ -z "$config_dir" ]; then
  [ -n "${HOME:-}" ] || fail "HOME is not set; provide DOUYIN_OPEN_CLI_CONFIG_DIR"
  if [ "$os" = darwin ]; then
    config_dir="$HOME/Library/Application Support"
  else
    config_dir=${XDG_CONFIG_HOME:-"$HOME/.config"}
  fi
fi
version_dir=$(mktemp -d "${TMPDIR:-/tmp}/douyin-open-cli-version.XXXXXXXX") || fail "cannot create VERSION directory"
trap 'rm -rf -- "$version_dir"' 0
if [ -n "$archive_dir" ]; then
  cp -- "$archive_dir/VERSION" "$version_dir/VERSION" || fail "cannot read VERSION"
  [ "$(wc -c < "$version_dir/VERSION")" -le 256 ] || fail "VERSION exceeds size limit"
  version=$(tr -d '\r\n' < "$version_dir/VERSION")
else
  version_payload="$version_dir/version.json"
  curl --fail --location --silent --show-error --connect-timeout 10 --max-time 30 \
    --proto '=https' --proto-redir '=https' \
    --output "$version_payload" 'https://open.douyin.com/api/douyin/v1/cli/version/' || fail "cannot query latest version"
  [ "$(wc -c < "$version_payload")" -le 4096 ] || fail "latest version response exceeds size limit"
  version=$(sed -n 's/.*"latest_version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$version_payload" | head -n 1)
  [ -n "$version" ] || fail "latest version response is invalid"
fi
printf '%s\n' "$version" | LC_ALL=C grep -Eq '^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?$' || fail "invalid release VERSION"
archive="douyin-open-cli-${version}-${os}-${arch}.tar.gz"
checksum_manifest="SHA256SUMS-${version}"
dest="${bin_dir%/}/douyin-open-cli"
skill_dest="${skills_dir%/}/douyin-open-cli"
receipt="${bin_dir%/}/.douyin-open-cli-install"
if [ -L "$receipt" ] || { [ -e "$receipt" ] && [ ! -f "$receipt" ]; }; then fail "installation receipt is not a regular file"; fi
if [ -L "$dest" ] || [ -d "$dest" ]; then
  fail "destination is a symlink or directory: $dest"
fi
if [ -e "$dest" ] && [ "$force" -ne 1 ]; then
  fail "$dest already exists; use --force to replace it"
fi
if [ -L "$skill_dest" ] || { [ -e "$skill_dest" ] && [ ! -d "$skill_dest" ]; }; then
  fail "skill destination is a symlink or not a directory: $skill_dest"
fi
if [ -d "$skill_dest" ]; then
  [ -f "$skill_dest/.douyin-open-cli-managed" ] && [ ! -L "$skill_dest/.douyin-open-cli-managed" ] || fail "existing skill is not installer-managed; choose another --skills-dir"
  [ "$force" -eq 1 ] || fail "skill already exists; use --force to update the managed installation"
fi

tmp_dir=$(mktemp -d "${TMPDIR:-/tmp}/douyin-cli-install.XXXXXXXX") || fail "cannot create temporary directory"
marker_token=${tmp_dir##*/}
staged=
skill_stage=
skill_backup=
skill_created=0
installed=0
receipt_stage=
receipt_backup=
receipt_created=0
channel_file=
channel_stage=
channel_backup=
channel_installed=0
cleanup() {
  rm -rf -- "$version_dir"
  [ -z "$staged" ] || rm -f -- "$staged"
  [ -z "$skill_stage" ] || rm -rf -- "$skill_stage"
  [ -z "$receipt_stage" ] || rm -f -- "$receipt_stage"
  [ -z "$channel_stage" ] || rm -f -- "$channel_stage"
  if [ "$installed" -eq 0 ]; then
    if [ "$channel_installed" -eq 1 ] && [ -n "$channel_file" ] && [ -f "$channel_file" ] && [ ! -L "$channel_file" ] && cmp -s "$channel_file" "$tmp_dir/channel-content"; then
      rm -f -- "$channel_file"
    fi
    if [ -n "$channel_backup" ]; then
      if [ -n "$channel_file" ] && [ ! -e "$channel_file" ] && [ ! -L "$channel_file" ]; then
        mv -- "$channel_backup" "$channel_file" || printf 'Previous channel marker retained at %s\n' "$channel_backup" >&2
      else
        printf 'Previous channel marker retained at %s\n' "$channel_backup" >&2
      fi
    fi
    if [ "$receipt_created" -eq 1 ] && [ ! -L "$receipt" ] && cmp -s "$receipt" "$tmp_dir/receipt-content"; then rm -f -- "$receipt"; fi
    if [ -n "$receipt_backup" ]; then
      if [ ! -e "$receipt" ] && [ ! -L "$receipt" ]; then mv -- "$receipt_backup" "$receipt" || printf 'Previous receipt retained at %s\n' "$receipt_backup" >&2;
      else printf 'Previous receipt retained at %s\n' "$receipt_backup" >&2; fi
    fi
    if [ "$skill_created" -eq 1 ] && [ -f "$skill_dest/.douyin-open-cli-managed" ] && grep -Fxq "$marker_token" "$skill_dest/.douyin-open-cli-managed"; then rm -rf -- "$skill_dest"; fi
    if [ -n "$skill_backup" ]; then
      if [ ! -e "$skill_dest" ] && [ ! -L "$skill_dest" ]; then
        mv -- "$skill_backup" "$skill_dest" || printf 'Previous skill retained at %s\n' "$skill_backup" >&2
      else
        printf 'Previous skill retained at %s\n' "$skill_backup" >&2
      fi
    fi
  else
    [ -z "$channel_backup" ] || rm -f -- "$channel_backup"
    [ -z "$skill_backup" ] || rm -rf -- "$skill_backup"
    [ -z "$receipt_backup" ] || rm -f -- "$receipt_backup"
  fi
  rm -rf -- "$tmp_dir"
}
trap cleanup 0
trap 'exit 1' HUP INT TERM

if [ -n "$archive_dir" ]; then
  cp -- "$archive_dir/$checksum_manifest" "$tmp_dir/$checksum_manifest" || fail "cannot read $checksum_manifest"
  cp -- "$archive_dir/$archive" "$tmp_dir/$archive" || fail "cannot read $archive"
else
  printf 'Downloading %s...\n' "$archive" >&2
  curl --fail --location --silent --show-error --connect-timeout 10 --max-time 120 --proto '=https' --proto-redir '=https' --output "$tmp_dir/$checksum_manifest" "$base_url/$checksum_manifest" || fail "cannot download $checksum_manifest"
  curl --fail --location --silent --show-error --connect-timeout 10 --max-time 120 --proto '=https' --proto-redir '=https' --output "$tmp_dir/$archive" "$base_url/$archive" || fail "cannot download $archive"
fi

expected=$(awk -v name="$archive" '$2 == name { count++; hash=$1 } END { if (count != 1 || length(hash) != 64 || hash !~ /^[0-9a-fA-F]+$/) exit 1; print tolower(hash) }' "$tmp_dir/$checksum_manifest") || fail "$checksum_manifest has no unique valid entry for $archive"
if [ "$hash_tool" = sha256sum ]; then
  actual=$(sha256sum "$tmp_dir/$archive")
else
  actual=$(shasum -a 256 "$tmp_dir/$archive")
fi
actual=${actual%% *}
[ "$actual" = "$expected" ] || fail "checksum mismatch for $archive"

tar -tzf "$tmp_dir/$archive" > "$tmp_dir/contents" || fail "cannot inspect archive"
awk '
  {
    if (seen[$0]++) exit 1
    if ($0 == "douyin-open-cli") { binary++; next }
    if ($0 == "skills/douyin-open-cli/SKILL.md") { skill++; next }
    if ($0 == "skills/" || $0 == "skills/douyin-open-cli/" || $0 == "skills/douyin-open-cli/references/") next
    if ($0 ~ /^skills\/douyin-open-cli\/references\/([a-z0-9][a-z0-9-]*\/)+$/) next
    if ($0 ~ /^skills\/douyin-open-cli\/references\/([a-z0-9][a-z0-9-]*\/)*[a-z0-9][a-z0-9-]*[.]md$/) next
    exit 1
  }
  END { if (binary != 1 || skill != 1) exit 1 }
' "$tmp_dir/contents" || fail "archive has missing, duplicate, or unexpected paths"
tar -tvzf "$tmp_dir/$archive" > "$tmp_dir/verbose" || fail "cannot inspect archive entry types"
awk 'substr($0, 1, 1) != "-" && substr($0, 1, 1) != "d" { exit 1 }' "$tmp_dir/verbose" || fail "archive may contain only regular files and directories"
tar -xzf "$tmp_dir/$archive" -C "$tmp_dir" || fail "cannot extract archive"
[ -f "$tmp_dir/douyin-open-cli" ] && [ ! -L "$tmp_dir/douyin-open-cli" ] || fail "invalid executable in archive"
[ -f "$tmp_dir/skills/douyin-open-cli/SKILL.md" ] && [ ! -L "$tmp_dir/skills/douyin-open-cli/SKILL.md" ] || fail "invalid skill in archive"

mkdir -p -- "$bin_dir" || fail "cannot create install directory"
mkdir -p -- "$skills_dir" || fail "cannot create skill directory"
bin_dir=$(cd "$bin_dir" && pwd -P) || fail "cannot resolve install directory"
skills_dir=$(cd "$skills_dir" && pwd -P) || fail "cannot resolve skill directory"
[ "$bin_dir" != "$skills_dir" ] || fail "binary and skill directories must be different"
dest="${bin_dir%/}/douyin-open-cli"
skill_dest="${skills_dir%/}/douyin-open-cli"
receipt="${bin_dir%/}/.douyin-open-cli-install"
if [ -L "$receipt" ] || { [ -e "$receipt" ] && [ ! -f "$receipt" ]; }; then fail "installation receipt changed during installation"; fi
receipt_stage=$(mktemp "${bin_dir%/}/.douyin-open-cli-receipt.XXXXXXXX") || fail "cannot stage installation receipt"
printf '%s\n%s\n' "$base_url" "$skills_dir" > "$tmp_dir/receipt-content" || fail "cannot prepare installation receipt"
cp -- "$tmp_dir/receipt-content" "$receipt_stage" || fail "cannot stage installation receipt"
chmod 600 "$receipt_stage" || fail "cannot protect installation receipt"
staged=$(mktemp "${bin_dir%/}/.douyin-open-cli.XXXXXXXX") || fail "cannot create staged executable"
cp -- "$tmp_dir/douyin-open-cli" "$staged" || fail "cannot stage executable"
chmod 755 "$staged" || fail "cannot set executable permissions"
if [ -n "$channel" ]; then
  channel_dir="${config_dir%/}/douyin-open-cli"
  channel_file="$channel_dir/channel"
  mkdir -p -- "$channel_dir" || fail "cannot create channel configuration directory"
  chmod 700 "$channel_dir" || fail "cannot protect channel configuration directory"
  if [ -L "$channel_file" ] || { [ -e "$channel_file" ] && [ ! -f "$channel_file" ]; }; then fail "channel marker is not a regular file"; fi
  channel_stage=$(mktemp "${channel_dir%/}/.channel.XXXXXXXX") || fail "cannot stage channel marker"
  printf '%s\n' "$channel" > "$tmp_dir/channel-content" || fail "cannot prepare channel marker"
  cp -- "$tmp_dir/channel-content" "$channel_stage" || fail "cannot stage channel marker"
  chmod 600 "$channel_stage" || fail "cannot protect channel marker"
fi
skill_stage=$(mktemp -d "${skills_dir%/}/.douyin-open-cli-stage.XXXXXXXX") || fail "cannot stage skill"
cp -R -- "$tmp_dir/skills/douyin-open-cli/." "$skill_stage/" || fail "cannot stage skill files"
printf '%s\n%s\n' 'Managed by douyin-open-cli install.sh' "$marker_token" > "$skill_stage/.douyin-open-cli-managed"
if [ -L "$dest" ] || [ -d "$dest" ] || { [ -e "$dest" ] && [ "$force" -ne 1 ]; }; then
  fail "destination changed during installation; not replacing it"
fi
if [ -L "$skill_dest" ] || { [ -e "$skill_dest" ] && [ ! -d "$skill_dest" ]; }; then fail "skill destination changed during installation"; fi
if [ -n "$channel" ]; then
  if [ -e "$channel_file" ]; then
    channel_backup=$(mktemp "${channel_dir%/}/.channel-backup.XXXXXXXX") || fail "cannot prepare channel marker backup"
    mv -f -- "$channel_file" "$channel_backup" || { channel_backup=; fail "cannot back up channel marker"; }
  fi
  mv -f -- "$channel_stage" "$channel_file" || fail "cannot install channel marker"
  channel_stage=
  channel_installed=1
fi
if [ -d "$skill_dest" ]; then
  [ "$force" -eq 1 ] && [ -f "$skill_dest/.douyin-open-cli-managed" ] && [ ! -L "$skill_dest/.douyin-open-cli-managed" ] || fail "skill destination changed or is not installer-managed"
  skill_backup=$(mktemp -d "${skills_dir%/}/.douyin-open-cli-backup.XXXXXXXX") || fail "cannot prepare skill backup"
  rmdir -- "$skill_backup" || fail "cannot prepare skill backup"
  mv -- "$skill_dest" "$skill_backup" || { skill_backup=; fail "cannot back up existing skill"; }
fi
mkdir -- "$skill_dest" || fail "cannot reserve skill destination"
skill_created=1
printf '%s\n%s\n' 'Managed by douyin-open-cli install.sh' "$marker_token" > "$skill_dest/.douyin-open-cli-managed" || fail "cannot mark skill installation"
cp -R -- "$skill_stage/." "$skill_dest/" || fail "cannot install skill"
if [ -e "$receipt" ]; then
  receipt_backup=$(mktemp "${bin_dir%/}/.douyin-open-cli-receipt-backup.XXXXXXXX") || fail "cannot prepare receipt backup"
  mv -f -- "$receipt" "$receipt_backup" || { receipt_backup=; fail "cannot back up installation receipt"; }
fi
mv -f -- "$receipt_stage" "$receipt" || fail "cannot install receipt"
receipt_stage=
receipt_created=1
if [ "$force" -eq 1 ]; then
  mv -f -- "$staged" "$dest" || fail "cannot install executable"
else
  ln -- "$staged" "$dest" || fail "cannot install executable without replacing an existing file"
  rm -f -- "$staged"
fi
staged=
installed=1
printf 'Installed %s (%s/%s)\n' "$dest" "$os" "$arch"
printf 'Installed skill %s\n' "$skill_dest"
[ -z "$channel" ] || printf 'Recorded installation channel %s\n' "$channel"
case :${PATH:-}: in
  *:"${bin_dir%/}":*) ;;
  *) printf 'Add %s to your PATH to run douyin-open-cli from any directory.\n' "${bin_dir%/}" ;;
esac
