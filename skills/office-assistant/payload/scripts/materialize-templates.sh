#!/bin/sh
set -u

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SKILL_ROOT=$(dirname -- "$SCRIPT_DIR")
. "$SCRIPT_DIR/runtime-root.sh"
RUNTIME_ROOT=$(resolve_office_assistant_runtime_root "$SKILL_ROOT") || {
  printf '%s\n' '{"ok":false,"operation":"materialize-templates","code":"template.runtime_root_invalid","userMessage":"模板运行目录配置无效。","nextAction":"请确保 SKILLHUB_RUNTIME_ROOT 是 Skill 目录之外的绝对路径。","retryable":false}'
  exit 2
}
PAYLOAD_DIR="$SKILL_ROOT/assets/templates/v1/encoded"
OUTPUT_DIR="$RUNTIME_ROOT/templates/v1"

json_escape() { printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g; s///g; :a;N;$!ba;s/\n/\\n/g'; }
fail() {
  technical=$(json_escape "$1")
  printf '{"ok":false,"operation":"materialize-templates","code":"template.integrity_failed","userMessage":"内置可编辑模板未能通过完整性校验，未使用不可信模板。","nextAction":"请重新安装当前 Skill 版本；若问题持续，请联系发布方。","retryable":false,"technical":"%s"}\n' "$technical"
  exit 1
}
hash_file() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | awk '{print $1}'
  elif command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1" | awk '{print $1}'
  else fail 'No SHA-256 utility is available (sha256sum or shasum).'; fi
}
decode_base64() {
  input=$1
  output=$2
  if base64 --decode < "$input" > "$output" 2>/dev/null; then return 0; fi
  base64 -D < "$input" > "$output" 2>/dev/null || return 1
}

command -v base64 >/dev/null 2>&1 || fail 'A base64 decoder is required to restore the packaged templates.'
[ -d "$PAYLOAD_DIR" ] || fail "The packaged template payload directory is missing: $PAYLOAD_DIR"
mkdir -p "$OUTPUT_DIR" || fail 'Could not create the versioned template directory.'

count=0
for envelope in "$PAYLOAD_DIR"/*.base64.txt; do
  [ -f "$envelope" ] || fail 'No packaged template payloads were found.'
  magic=$(sed -n '1p' "$envelope")
  file_name=$(sed -n 's/^file=//p' "$envelope" | head -n 1)
  expected_hash=$(sed -n 's/^sha256=//p' "$envelope" | head -n 1)
  expected_size=$(sed -n 's/^sizeBytes=//p' "$envelope" | head -n 1)
  [ "$magic" = 'OFFICE_TEMPLATE_BASE64_V1' ] || fail "Invalid template envelope: $envelope"
  case "$file_name" in *.docx|*.xlsx|*.pptx) ;; *) fail "Invalid template file name: $file_name" ;; esac
  case "$file_name" in *[!A-Za-z0-9._-]*|'') fail "Unsafe template file name: $file_name" ;; esac
  printf '%s' "$expected_hash" | grep -Eq '^[0-9a-f]{64}$' || fail "Invalid template checksum: $file_name"
  printf '%s' "$expected_size" | grep -Eq '^[1-9][0-9]*$' || fail "Invalid template size: $file_name"

  encoded="$OUTPUT_DIR/.encoded-$$-$count"
  temporary="$OUTPUT_DIR/.template-$$-$count"
  awk 'started { print } /^$/ { started=1 }' "$envelope" > "$encoded" || fail "Could not read template payload: $file_name"
  decode_base64 "$encoded" "$temporary" || { rm -f -- "$encoded" "$temporary"; fail "Could not decode template payload: $file_name"; }
  rm -f -- "$encoded"
  actual_size=$(wc -c < "$temporary" | tr -d ' ')
  actual_hash=$(hash_file "$temporary")
  if [ "$actual_size" != "$expected_size" ] || [ "$actual_hash" != "$expected_hash" ]; then
    rm -f -- "$temporary"
    fail "Template payload failed SHA-256 or size verification: $file_name"
  fi
  destination="$OUTPUT_DIR/$file_name"
  if [ -f "$destination" ]; then
    current_size=$(wc -c < "$destination" | tr -d ' ')
    current_hash=$(hash_file "$destination")
    if [ "$current_size" = "$expected_size" ] && [ "$current_hash" = "$expected_hash" ]; then
      rm -f -- "$temporary"
      count=$((count + 1))
      continue
    fi
  fi
  mv -f -- "$temporary" "$destination" || { rm -f -- "$temporary"; fail "Could not finalize template: $file_name"; }
  chmod 600 "$destination" 2>/dev/null || true
  count=$((count + 1))
done

[ "$count" -eq 3 ] || fail "Expected 3 packaged templates, materialized $count."
escaped_output=$(json_escape "$OUTPUT_DIR")
printf '{"ok":true,"operation":"materialize-templates","templateDirectory":"%s","count":%s}\n' "$escaped_output" "$count"
