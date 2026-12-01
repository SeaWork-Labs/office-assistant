#!/usr/bin/env sh
set -eu

runtime=office
if [ "${1:-}" = "--runtime" ]; then
  runtime=${2:-}
  shift 2
fi
case "$runtime" in
  office) manifest_name=runtime-manifest.json ;;
  pdf) manifest_name=pdf-runtime-manifest.json ;;
  *) printf '%s\n' "--runtime must be office or pdf" >&2; exit 2 ;;
esac

script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
skill_root=$(CDPATH= cd -- "$script_dir/.." && pwd)
. "$script_dir/runtime-root.sh"
runtime_root=$(resolve_office_assistant_runtime_root "$skill_root")
os=$(uname -s | tr '[:upper:]' '[:lower:]')
arch=$(uname -m | tr '[:upper:]' '[:lower:]')
case "$os:$arch" in
  linux:x86_64|linux:amd64) platform=linux-x64 ;;
  linux:aarch64|linux:arm64) platform=linux-arm64 ;;
  darwin:x86_64|darwin:amd64) platform=osx-x64 ;;
  darwin:arm64|darwin:aarch64) platform=osx-arm64 ;;
  *) printf '%s\n' "Unsupported platform: $os/$arch" >&2; exit 2 ;;
esac
python_cmd=${PYTHON:-python3}
manifest="$skill_root/references/$manifest_name"
set -- "$manifest" "$runtime_root" "$platform" "$@"
exec "$python_cmd" -c 'import json,os,sys; m=json.load(open(sys.argv[1],encoding="utf-8")); p=sys.argv[3]; e=m["platforms"][p]["fileName"]; x=os.path.join(sys.argv[2],m["id"],m["version"],p,e); os.execv(x,[x,*sys.argv[4:]])' "$@"
