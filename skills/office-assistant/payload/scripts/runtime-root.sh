resolve_office_assistant_runtime_root() {
  skill_root=$1
  base_root=${SKILLHUB_RUNTIME_ROOT-}
  if [ -z "$base_root" ]; then
    [ -n "${HOME-}" ] || return 2
    base_root="$HOME/.skillhub/runtimes"
  fi
  case "$base_root" in
    /*) ;;
    *) return 2 ;;
  esac
  case "$base_root" in
    *'/../'*|*'/./'*|*/..|*/.) return 2 ;;
  esac

  runtime_root="${base_root%/}/office-assistant"
  case "$runtime_root/" in
    "$skill_root/"*) return 3 ;;
  esac
  printf '%s\n' "$runtime_root"
}
