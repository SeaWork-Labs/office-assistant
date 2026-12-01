#!/bin/sh
set -u

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SKILL_ROOT=$(dirname -- "$SCRIPT_DIR")
. "$SCRIPT_DIR/runtime-root.sh"
RUNTIME_ROOT=$(resolve_office_assistant_runtime_root "$SKILL_ROOT") || {
  printf '%s\n' '{"ok":false,"operation":"install-runtime","code":"runtime.input_invalid","userMessage":"运行组件目录配置无效。","nextAction":"请确保 SKILLHUB_RUNTIME_ROOT 是 Skill 目录之外的绝对路径。","retryable":false}'
  exit 2
}
CONFIRMED=false
VERSION=""
RUNTIME=office

while [ "$#" -gt 0 ]; do
  case "$1" in
    --confirmed-by-user) CONFIRMED=true; shift ;;
    --version) VERSION=${2-}; shift 2 ;;
    --runtime) RUNTIME=${2-}; shift 2 ;;
    *) printf '%s\n' '{"ok":false,"operation":"install-runtime","code":"runtime.input_invalid","userMessage":"安装参数不正确。","nextAction":"请使用 --confirmed-by-user，并可用 --version 与 --runtime 指定已同意的组件。","retryable":false}'; exit 2 ;;
  esac
done

case "$RUNTIME" in
  office) MANIFEST="$SKILL_ROOT/references/runtime-manifest.json" ;;
  pdf) MANIFEST="$SKILL_ROOT/references/pdf-runtime-manifest.json" ;;
  *) printf '%s\n' '{"ok":false,"operation":"install-runtime","code":"runtime.input_invalid","userMessage":"运行组件类型不正确。","nextAction":"--runtime 只能是 office 或 pdf。","retryable":false}'; exit 2 ;;
esac

json_escape() { printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g; s///g; :a;N;$!ba;s/\n/\\n/g'; }
fail() {
  technical=$(json_escape "$1")
  code=runtime.install_failed
  user_message='本地运行组件没有安装成功，现有版本和文件没有被替换。'
  next_action='请检查网络后重试；若服务持续不可用，请继续使用已有且已验证的版本。'
  retryable=true
  case "$1" in
    *'Version must'*|*'Unsupported architecture'*|*'Unsupported operating system'*|*'manifest is missing'*|*'curl is required'*|*'No SHA-256 utility'*)
      code=runtime.input_invalid
      user_message='安装参数或当前平台不符合要求。'
      next_action='请按提示修正 Runtime、Version、系统依赖或操作系统入口后再试；这不是网络故障。'
      retryable=false
      ;;
    *integrity*|*checksum*|*SHA-256*|*'size differs'*|*'unexpected Runtime'*|*'unexpected package identity'*|*'metadata differs'*|*'unapproved download host'*|*'Existing version directory'*)
      code=runtime.integrity_failed
      user_message='运行组件的身份或完整性校验失败，现有版本和文件没有被替换。'
      next_action='请停止重试并保留现有文件，核对版本清单或联系发布方；不得绕过校验。'
      retryable=false
      ;;
  esac
  printf '{"ok":false,"operation":"install-runtime","code":"%s","userMessage":"%s","nextAction":"%s","retryable":%s,"technical":"%s"}\n' "$code" "$user_message" "$next_action" "$retryable" "$technical"
  exit 1
}
confirmation_required() {
  printf '%s\n' '{"ok":false,"operation":"install-runtime","code":"runtime.confirmation_required","userMessage":"尚未收到安装本地运行组件的明确确认。","nextAction":"获得用户同意后，请使用 --confirmed-by-user，并明确指定 --runtime 与 --version。","retryable":false}'
  exit 2
}
json_string() { key=$1; printf '%s' "$2" | sed -n "s/.*\"$key\"[[:space:]]*:[[:space:]]*\"\([^\"]*\)\".*/\1/p" | head -n 1; }
json_number() { key=$1; printf '%s' "$2" | sed -n "s/.*\"$key\"[[:space:]]*:[[:space:]]*\([0-9][0-9]*\).*/\1/p" | head -n 1; }
is_semver() { printf '%s' "$1" | grep -Eq '^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$'; }

detect_platform() {
  os=$(uname -s 2>/dev/null || true)
  arch=$(uname -m 2>/dev/null || true)
  case "$arch" in x86_64|amd64) normalized_arch=x64 ;; arm64|aarch64) normalized_arch=arm64 ;; *) fail "Unsupported architecture: $arch" ;; esac
  case "$os" in
    Darwin) printf 'mac-%s' "$normalized_arch" ;;
    Linux) if [ -f /etc/alpine-release ]; then printf 'linux-alpine-%s' "$normalized_arch"; else printf 'linux-%s' "$normalized_arch"; fi ;;
    *) fail "Unsupported operating system: $os" ;;
  esac
}

[ "$CONFIRMED" = true ] || confirmation_required
[ -f "$MANIFEST" ] || fail "The package-pinned Runtime manifest is missing: $MANIFEST"
template_result=$(sh "$SCRIPT_DIR/materialize-templates.sh") || fail "Packaged template materialization failed: $template_result"
TEMPLATE_DIR="$RUNTIME_ROOT/templates/v1"
manifest_json=$(cat "$MANIFEST")
PLATFORM=$(detect_platform)
PINNED_VERSION=$(json_string version "$manifest_json")
RESOLVER_URL=$(json_string resolverUrl "$manifest_json")
[ -n "$VERSION" ] || VERSION=$PINNED_VERSION
is_semver "$VERSION" || fail 'Version must be an exact SemVer.'
command -v curl >/dev/null 2>&1 || fail 'curl is required to install the local Runtime.'

resolution=$(curl --fail --silent --show-error --location --max-redirs 2 --connect-timeout 10 --max-time 30 -H 'Accept: application/json' "$RESOLVER_URL?platform=$PLATFORM&version=$VERSION") || fail 'Hub Runtime resolution failed.'
ID=$(json_string id "$resolution")
RESOLVED_VERSION=$(json_string version "$resolution")
RESOLVED_PLATFORM=$(json_string platform "$resolution")
FORMAT=$(json_string format "$resolution")
DOWNLOAD_URL=$(json_string downloadUrl "$resolution")
CHECKSUM=$(json_string checksum "$resolution")
SIZE_BYTES=$(json_number sizeBytes "$resolution")
PINNED_ID=$(json_string id "$manifest_json")
[ "$ID" = "$PINNED_ID" ] || fail 'Hub returned an unexpected Runtime id.'
[ "$RESOLVED_VERSION" = "$VERSION" ] || fail 'Hub returned an unexpected Runtime version.'
[ "$RESOLVED_PLATFORM" = "$PLATFORM" ] || fail 'Hub returned an unexpected Runtime platform.'
[ "$FORMAT" = executable ] || fail 'Hub returned an unexpected Runtime format.'
printf '%s' "$CHECKSUM" | grep -Eq '^[0-9a-f]{64}$' || fail 'Hub returned an invalid checksum.'
printf '%s' "$SIZE_BYTES" | grep -Eq '^[1-9][0-9]*$' || fail 'Hub returned an invalid file size.'
case "$DOWNLOAD_URL" in https://qlogicagent.oss-cn-beijing.aliyuncs.com/*) ;; *) fail 'Hub returned an unapproved download host.' ;; esac

if [ "$VERSION" = "$PINNED_VERSION" ]; then
  platform_block=$(printf '%s' "$manifest_json" | sed -n "s/.*\"$PLATFORM\"[[:space:]]*:[[:space:]]*{\([^}]*\)}.*/\1/p")
  PINNED_CHECKSUM=$(json_string checksum "$platform_block")
  PINNED_SIZE=$(json_number sizeBytes "$platform_block")
  [ "$CHECKSUM" = "$PINNED_CHECKSUM" ] && [ "$SIZE_BYTES" = "$PINNED_SIZE" ] || fail 'Hub metadata differs from the package-pinned Runtime manifest.'
fi

platform_block=$(printf '%s' "$manifest_json" | sed -n "s/.*\"$PLATFORM\"[[:space:]]*:[[:space:]]*{\([^}]*\)}.*/\1/p")
FILE_NAME=$(json_string fileName "$platform_block")
if [ -z "$FILE_NAME" ]; then FILE_NAME=$ID; fi
DESTINATION_DIR="$RUNTIME_ROOT/$ID/$VERSION/$PLATFORM"
DESTINATION="$DESTINATION_DIR/$FILE_NAME"
mkdir -p "$DESTINATION_DIR" || fail 'Could not create the versioned Runtime directory.'

hash_file() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | awk '{print $1}'
  elif command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1" | awk '{print $1}'
  else fail 'No SHA-256 utility is available (sha256sum or shasum).' ; fi
}

if [ -f "$DESTINATION" ]; then
  existing_size=$(wc -c < "$DESTINATION" | tr -d ' ')
  existing_hash=$(hash_file "$DESTINATION")
  if [ "$existing_size" = "$SIZE_BYTES" ] && [ "$existing_hash" = "$CHECKSUM" ]; then
    printf '{"ok":true,"operation":"install-runtime","installed":false,"reused":true,"id":"%s","version":"%s","platform":"%s","executablePath":"%s","checksum":"%s","sizeBytes":%s,"templateDirectory":"%s"}\n' "$ID" "$VERSION" "$PLATFORM" "$DESTINATION" "$CHECKSUM" "$SIZE_BYTES" "$TEMPLATE_DIR"
    exit 0
  fi
  fail 'Existing version directory contains a file that failed integrity verification.'
fi

TEMPORARY="$DESTINATION_DIR/.download-$$"
trap 'rm -f -- "$TEMPORARY"' EXIT HUP INT TERM
curl --fail --silent --show-error --location --max-redirs 2 --connect-timeout 10 --max-time 180 -o "$TEMPORARY" "$DOWNLOAD_URL" || fail 'Runtime download failed.'
downloaded_size=$(wc -c < "$TEMPORARY" | tr -d ' ')
[ "$downloaded_size" = "$SIZE_BYTES" ] || fail "Downloaded size differs: expected $SIZE_BYTES, got $downloaded_size."
downloaded_hash=$(hash_file "$TEMPORARY")
[ "$downloaded_hash" = "$CHECKSUM" ] || fail 'Downloaded SHA-256 differs from the Hub Runtime manifest.'
chmod 700 "$TEMPORARY" || fail 'Could not mark the Runtime executable.'
mv "$TEMPORARY" "$DESTINATION" || fail 'Could not finalize the versioned Runtime.'
trap - EXIT HUP INT TERM
printf '{"ok":true,"operation":"install-runtime","installed":true,"reused":false,"id":"%s","version":"%s","platform":"%s","executablePath":"%s","checksum":"%s","sizeBytes":%s,"templateDirectory":"%s"}\n' "$ID" "$VERSION" "$PLATFORM" "$DESTINATION" "$CHECKSUM" "$SIZE_BYTES" "$TEMPLATE_DIR"
