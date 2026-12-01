#!/bin/sh
set -u

MAXIMUM_RESPONSE_BYTES=262144
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SKILL_ROOT=$(dirname -- "$SCRIPT_DIR")
. "$SCRIPT_DIR/runtime-root.sh"
RUNTIME_ROOT=$(resolve_office_assistant_runtime_root "$SKILL_ROOT") || {
  printf '%s\n' '{"ok":false,"operation":"check-update","code":"update.input_invalid","userMessage":"运行组件目录配置无效。","nextAction":"请确保 SKILLHUB_RUNTIME_ROOT 是 Skill 目录之外的绝对路径。","retryable":false}'
  exit 2
}
CURRENT_VERSION=""
EXECUTABLE=""
RUNTIME=office

while [ "$#" -gt 0 ]; do
  case "$1" in
    --current-version) CURRENT_VERSION=${2-}; shift 2 ;;
    --executable) EXECUTABLE=${2-}; shift 2 ;;
    --runtime) RUNTIME=${2-}; shift 2 ;;
    *) printf '%s\n' '{"ok":false,"operation":"check-update","code":"update.input_invalid","userMessage":"更新检查参数不正确。","nextAction":"请使用 --current-version、--executable 或 --runtime 后重试。","retryable":false}'; exit 2 ;;
  esac
done


case "$RUNTIME" in
  office) MANIFEST="$SKILL_ROOT/references/runtime-manifest.json" ;;
  pdf) MANIFEST="$SKILL_ROOT/references/pdf-runtime-manifest.json" ;;
  *) printf '%s\n' '{"ok":false,"operation":"check-update","code":"update.input_invalid","userMessage":"运行组件类型不正确。","nextAction":"--runtime 只能是 office 或 pdf。","retryable":false}'; exit 2 ;;
esac

json_escape() {
  printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g; s///g; :a;N;$!ba;s/\n/\\n/g'
}

fail_invalid() {
  technical=$(json_escape "$1")
  printf '{"ok":false,"operation":"check-update","code":"update.metadata_invalid","userMessage":"更新元数据或本地运行配置无效，已安装文件不会被改动。","nextAction":"请检查包内清单、运行组件路径或公开元数据后再试。","retryable":false,"attempts":1,"technical":"%s"}\n' "$technical"
  exit 1
}

fail_temporary() {
  technical=$(json_escape "$1")
  printf '{"ok":false,"operation":"check-update","code":"update.network_temporary","userMessage":"暂时无法连接公开更新服务，已安装文件不会被改动。","nextAction":"如果当前本地运行组件可以正常工作，可先继续本次任务；稍后再检查更新。","retryable":true,"attempts":3,"technical":"%s"}\n' "$technical"
  exit 1
}

is_semver() { printf '%s' "$1" | grep -Eq '^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$'; }

version_lt() {
  awk -v a="$1" -v b="$2" 'BEGIN { split(a,x,"."); split(b,y,"."); for(i=1;i<=3;i++){ if((x[i]+0)<(y[i]+0)){exit 0}; if((x[i]+0)>(y[i]+0)){exit 1} }; exit 1 }'
}

json_string() {
  key=$1
  printf '%s' "$2" | sed -n "s/.*\"$key\"[[:space:]]*:[[:space:]]*\"\([^\"]*\)\".*/\1/p" | head -n 1
}

detect_platform() {
  os=$(uname -s 2>/dev/null || true)
  arch=$(uname -m 2>/dev/null || true)
  case "$arch" in
    x86_64|amd64) normalized_arch=x64 ;;
    arm64|aarch64) normalized_arch=arm64 ;;
    *) fail_invalid "Unsupported architecture: $arch" ;;
  esac
  case "$os" in
    Darwin) printf 'mac-%s' "$normalized_arch" ;;
    Linux)
      if [ -f /etc/alpine-release ]; then printf 'linux-alpine-%s' "$normalized_arch"; else printf 'linux-%s' "$normalized_arch"; fi
      ;;
    *) fail_invalid "Unsupported operating system: $os" ;;
  esac
}

fetch_json() {
  command -v curl >/dev/null 2>&1 || fail_invalid 'curl is required for metadata checks.'
  attempt=1
  while :; do
    if response=$(curl --fail --silent --show-error --location --max-redirs 2 --connect-timeout 10 --max-time 20 -H 'Accept: application/json' -H 'Cache-Control: no-cache' "$1"); then
      break
    fi
    if [ "$attempt" -ge 3 ]; then
      fail_temporary 'Public metadata request failed after 3 attempts.'
    fi
    sleep "$attempt"
    attempt=$((attempt + 1))
  done
  bytes=$(printf '%s' "$response" | wc -c | tr -d ' ')
  [ "$bytes" -le "$MAXIMUM_RESPONSE_BYTES" ] || fail_invalid "Metadata response exceeds $MAXIMUM_RESPONSE_BYTES bytes."
  printf '%s' "$response"
}

[ -f "$MANIFEST" ] || fail_invalid "Package-pinned Runtime manifest is missing: $MANIFEST"
PLATFORM=$(detect_platform)
PINNED_SKILL_VERSION=$(json_string skillVersion "$(cat "$MANIFEST")")
PINNED_RUNTIME_VERSION=$(json_string version "$(cat "$MANIFEST")")
SKILL_DETAIL_URL=$(json_string skillDetailUrl "$(cat "$MANIFEST")")
SKILL_PAGE_URL=$(json_string skillPageUrl "$(cat "$MANIFEST")")
RESOLVER_URL=$(json_string resolverUrl "$(cat "$MANIFEST")")
PINNED_RUNTIME_ID=$(json_string id "$(cat "$MANIFEST")")
platform_block=$(tr -d '\n' < "$MANIFEST" | sed -n "s/.*\"$PLATFORM\"[[:space:]]*:[[:space:]]*{\([^}]*\)}.*/\1/p")
RUNTIME_FILE_NAME=$(json_string fileName "$platform_block")
is_semver "$PINNED_SKILL_VERSION" || fail_invalid 'Pinned Skill version is invalid.'
is_semver "$PINNED_RUNTIME_VERSION" || fail_invalid 'Pinned Runtime version is invalid.'
[ -n "$PINNED_RUNTIME_ID" ] || fail_invalid 'Pinned Runtime id is missing.'
case "$PINNED_RUNTIME_ID" in *[!a-z0-9-]*|'') fail_invalid 'Pinned Runtime id is invalid.' ;; esac
case "$RUNTIME_FILE_NAME" in */*|*\\*|'') fail_invalid 'Pinned Runtime executable file name is invalid.' ;; esac

if [ -z "$CURRENT_VERSION" ] && [ -z "$EXECUTABLE" ]; then
  package_runtime="$RUNTIME_ROOT/$PINNED_RUNTIME_ID/$PINNED_RUNTIME_VERSION/$PLATFORM/$RUNTIME_FILE_NAME"
  if [ -f "$package_runtime" ]; then EXECUTABLE=$package_runtime; fi
fi

if [ -z "$CURRENT_VERSION" ] && [ -n "$EXECUTABLE" ]; then
  [ -f "$EXECUTABLE" ] || fail_invalid "Configured Runtime executable does not exist: $EXECUTABLE"
  version_text=$($EXECUTABLE --version 2>&1) || fail_invalid 'Configured Runtime failed to report its version.'
  CURRENT_VERSION=$(printf '%s' "$version_text" | grep -Eo '[0-9]+\.[0-9]+\.[0-9]+' | head -n 1)
fi
[ -z "$CURRENT_VERSION" ] || is_semver "$CURRENT_VERSION" || fail_invalid 'Current Runtime version is invalid.'

skill_json=$(fetch_json "$SKILL_DETAIL_URL")
LATEST_SKILL_VERSION=$(printf '%s' "$skill_json" | sed -n 's/.*"latestVersion"[[:space:]]*:[[:space:]]*{[^}]*"version"[[:space:]]*:[[:space:]]*"\([0-9][0-9.]*\)".*/\1/p' | head -n 1)
[ -z "$LATEST_SKILL_VERSION" ] || is_semver "$LATEST_SKILL_VERSION" || fail_invalid 'SkillHub returned an invalid Skill version.'

runtime_json=$(fetch_json "$RESOLVER_URL?platform=$PLATFORM")
RUNTIME_ID=$(json_string id "$runtime_json")
LATEST_RUNTIME_VERSION=$(json_string version "$runtime_json")
RUNTIME_PLATFORM=$(json_string platform "$runtime_json")
RUNTIME_FORMAT=$(json_string format "$runtime_json")
[ "$RUNTIME_ID" = "$PINNED_RUNTIME_ID" ] || fail_invalid 'Hub returned an unexpected Runtime id.'
[ "$RUNTIME_PLATFORM" = "$PLATFORM" ] || fail_invalid 'Hub returned an unexpected Runtime platform.'
[ "$RUNTIME_FORMAT" = executable ] || fail_invalid 'Hub returned an unexpected Runtime format.'
is_semver "$LATEST_RUNTIME_VERSION" || fail_invalid 'Hub returned an invalid Runtime version.'

SKILL_UPDATE=false
if [ -n "$LATEST_SKILL_VERSION" ] && version_lt "$PINNED_SKILL_VERSION" "$LATEST_SKILL_VERSION"; then SKILL_UPDATE=true; fi
RUNTIME_UPDATE=false
INSTALL_REQUIRED=false
if [ -z "$CURRENT_VERSION" ]; then
  RUNTIME_UPDATE=true
  INSTALL_REQUIRED=true
elif version_lt "$CURRENT_VERSION" "$LATEST_RUNTIME_VERSION"; then
  RUNTIME_UPDATE=true
fi
REQUEST_UPGRADE=false
if [ "$SKILL_UPDATE" = true ] || [ "$RUNTIME_UPDATE" = true ]; then REQUEST_UPGRADE=true; fi

current_json=null
[ -z "$CURRENT_VERSION" ] || current_json="\"$CURRENT_VERSION\""
latest_skill_json=null
[ -z "$LATEST_SKILL_VERSION" ] || latest_skill_json="\"$LATEST_SKILL_VERSION\""
if [ "$REQUEST_UPGRADE" = true ]; then
  message='发现可用更新；请先说明版本变化并征得用户同意。'
  next='只提出一次升级请求；用户同意后再使用 Skill 更新入口或包内运行组件安装脚本。'
else
  message='Office 全能助手和当前本地运行组件已是公开可用的最新版本。'
  next='继续当前 Office 任务，本任务不再重复检查。'
fi
printf '{"ok":true,"operation":"check-update","skillId":"office-assistant","currentSkillVersion":"%s","latestSkillVersion":%s,"skillUpdateAvailable":%s,"runtimeId":"%s","platform":"%s","currentRuntimeVersion":%s,"latestRuntimeVersion":"%s","runtimeUpdateAvailable":%s,"installRequired":%s,"requestUpgrade":%s,"skillPageUrl":"%s","userMessage":"%s","nextAction":"%s"}\n' \
  "$PINNED_SKILL_VERSION" "$latest_skill_json" "$SKILL_UPDATE" "$RUNTIME_ID" "$PLATFORM" "$current_json" "$LATEST_RUNTIME_VERSION" "$RUNTIME_UPDATE" "$INSTALL_REQUIRED" "$REQUEST_UPGRADE" "$SKILL_PAGE_URL" "$message" "$next"
