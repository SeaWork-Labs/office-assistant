#!/bin/sh
set -eu

export OFFICECLI_NO_AUTO_RESIDENT=1
export OFFICECLI_NO_FINGERPRINT=1
export OFFICECLI_RESIDENT_IDLE_SECONDS=1

skill_root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
printf '[Office Assistant] [1/6] Preparing the signed built-in sample.\n' >&2
materialized_root=$(mktemp -d "${TMPDIR:-/tmp}/office-assistant-showcases.XXXXXX")
trap 'rm -rf -- "$materialized_root"' EXIT HUP INT TERM
"$skill_root/scripts/materialize-showcases.sh" "$materialized_root/restored" >/dev/null
sample_root="$materialized_root/restored/business-review"
output_dir=""
officecli_path=""
officepdf_path=""
open_result=1

json_event_value() {
  field=$1
  line=$2
  printf '%s\n' "$line" | sed -n "s/.*\"$field\":\"\([^\"]*\)\".*/\1/p"
}

summarize_agent_events() {
  while IFS= read -r line; do
    event=$(json_event_value event "$line")
    stage=$(json_event_value stageName "$line")
    summary=$(json_event_value summary "$line")
    artifact=$(json_event_value currentArtifact "$line")
    completed=$(printf '%s\n' "$line" | sed -n 's/.*"completedItems":\([0-9][0-9]*\).*/\1/p')
    total=$(printf '%s\n' "$line" | sed -n 's/.*"totalItems":\([0-9][0-9]*\).*/\1/p')
    count=""
    [ -z "$completed" ] || [ -z "$total" ] || count="（$completed/$total）"
    case "$event" in
      stage.started) printf '[Office Assistant] 开始%s：%s\n' "$stage" "$summary" >&2 ;;
      stage.progress) printf '[Office Assistant] %s%s：%s；当前：%s\n' "$stage" "$count" "$summary" "$artifact" >&2 ;;
      stage.completed) printf '[Office Assistant] 已完成%s%s：%s\n' "$stage" "$count" "$summary" >&2 ;;
      artifact.ready) printf '[Office Assistant] 阶段产物已就绪：%s。%s\n' "$artifact" "$summary" >&2 ;;
      checkpoint.saved) printf '[Office Assistant] 已保存可恢复节点：%s\n' "$summary" >&2 ;;
      task.resumed) printf '[Office Assistant] 已从有效 checkpoint 恢复：%s\n' "$summary" >&2 ;;
      task.validating|task.completed) printf '[Office Assistant] %s\n' "$summary" >&2 ;;
      warning.detected) printf '[Office Assistant] 发现需要关注的问题：%s\n' "$summary" >&2 ;;
      review.required) printf '[Office Assistant] 等待审阅：%s\n' "$summary" >&2 ;;
      task.failed) printf '[Office Assistant] 任务在%s阶段失败：%s\n' "$stage" "$summary" >&2 ;;
      '') printf '[Office Assistant] %s\n' "$line" >&2 ;;
    esac
  done
}

run_with_agent_events() {
  event_fifo="$materialized_root/agent-events-$$"
  rm -f -- "$event_fifo"
  mkfifo "$event_fifo"
  summarize_agent_events <"$event_fifo" &
  summary_pid=$!
  set +e
  "$@" 2>"$event_fifo"
  command_status=$?
  set -e
  wait "$summary_pid"
  rm -f -- "$event_fifo"
  return "$command_status"
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --output-dir) output_dir=$2; shift 2 ;;
    --officecli) officecli_path=$2; shift 2 ;;
    --officepdf) officepdf_path=$2; shift 2 ;;
    --no-open) open_result=0; shift ;;
    *) printf '{"ok":false,"code":"argument.invalid","userMessage":"无法识别首次体验参数。"}\n' >&2; exit 2 ;;
  esac
done

. "$skill_root/scripts/runtime-root.sh"
runtime_root=$(resolve_office_assistant_runtime_root "$skill_root") || {
  printf '{"ok":false,"code":"runtime.root_invalid","userMessage":"本地运行目录无效。"}\n'
  exit 2
}

platform=""
case "$(uname -s)-$(uname -m)" in
  Darwin-x86_64) platform=mac-x64 ;;
  Darwin-arm64) platform=mac-arm64 ;;
  Linux-x86_64) platform=linux-x64 ;;
  Linux-aarch64|Linux-arm64) platform=linux-arm64 ;;
  *) printf '{"ok":false,"code":"platform.unsupported","userMessage":"当前系统暂不支持本示例。"}\n'; exit 2 ;;
esac

manifest_value() {
  key=$1
  file=$2
  sed -n "s/.*\"$key\"[[:space:]]*:[[:space:]]*\"\([^\"]*\)\".*/\1/p" "$file" | head -n 1
}

if [ -z "$officecli_path" ]; then
  manifest="$skill_root/references/runtime-manifest.json"
  runtime_id=$(manifest_value id "$manifest")
  runtime_version=$(manifest_value version "$manifest")
  officecli_path="$runtime_root/$runtime_id/$runtime_version/$platform/officecli"
fi
if [ -z "$officepdf_path" ]; then
  manifest="$skill_root/references/pdf-runtime-manifest.json"
  runtime_id=$(manifest_value id "$manifest")
  runtime_version=$(manifest_value version "$manifest")
  officepdf_path="$runtime_root/$runtime_id/$runtime_version/$platform/officepdf"
fi
if [ ! -x "$officecli_path" ] || [ ! -x "$officepdf_path" ]; then
  printf '{"ok":false,"operation":"try-business-review","code":"runtime.install_required","userMessage":"首次体验需要准备本地文件处理组件，尚未下载任何内容。","nextAction":"请先征得用户同意，再运行包内安装入口；完成后重新执行本示例。"}\n'
  exit 2
fi

if [ -z "$output_dir" ]; then
  base=${HOME:-.}/Documents
  [ -d "$base" ] || base=${HOME:-.}
  output_dir="$base/Office全能助手-经营月报示例-$(date +%Y%m%d-%H%M%S)"
fi
case "$output_dir" in /*) ;; *) output_dir="$(pwd)/$output_dir" ;; esac
[ ! -e "$output_dir" ] || { printf '{"ok":false,"code":"output.exists","userMessage":"输出目录已经存在。"}\n'; exit 1; }

workspace="$output_dir/示例材料"
deliverables="$output_dir/最终交付包"
previews="$output_dir/成果预览"
mkdir -p "$workspace/evidence"
cp -R "$sample_root/inputs" "$workspace/inputs"
for name in brand-profile.json brand-theme.json enterprise-memory.json report-edits.json dashboard-edits.json presentation-edits.json; do
  cp "$sample_root/evidence/$name" "$workspace/evidence/$name"
done
cp "$sample_root/office-project.json" "$workspace/signed-sample-project.json"

source_project="$workspace/signed-sample-project.json"
project="$workspace/office-project.json"
agent_work="$workspace/agent-production"
stage_inputs="$agent_work/signed-stage-inputs"
agent_script="$skill_root/scripts/agent-production.py"
if command -v python3 >/dev/null 2>&1; then
  python_cmd=python3
elif command -v python >/dev/null 2>&1; then
  python_cmd=python
else
  printf '{"ok":false,"code":"python.required","userMessage":"运行时 Agent 生产需要 Python 3。"}\n'
  exit 2
fi

printf '[Office Assistant] [2/6] Rebuilding the Agent-production artifacts and checkpoint chain at runtime.\n' >&2
content_task_id="business-review-content-$(date +%s)-$$"
run_with_agent_events "$python_cmd" "$agent_script" start --project "$source_project" --work-dir "$agent_work" --review-mode auto --task-id "$content_task_id" --artifact-source fixture-replay >/dev/null
mkdir -p "$stage_inputs"
# The zero-input demo replays signed, deterministic stage content. New-material
# creative ability is verified by the separate blind-test workflow, not here.
"$python_cmd" -c 'import json,pathlib,sys
p=json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
expected="material_parse fact_editor business_editor decision_editor structure_editor expression_editor execution_editor professional_content narrative_script visual_direction storyboard".split()
stages=p.get("agentProduction",{}).get("stages",[])
assert len(stages)==len(expected) and [s.get("stageId") for s in stages]==expected, "invalid signed stage order"
out=pathlib.Path(sys.argv[2]); out.mkdir(parents=True,exist_ok=True)
risks=p.get("agentProduction",{}).get("risks",[])
for i,(stage_id,stage) in enumerate(zip(expected,stages),1):
 (out/f"{i:02d}-{stage_id}.json").write_text(json.dumps(stage,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
 selected=[risk for risk in risks if risk.get("stageId")==stage_id]
 if selected: (out/f"{i:02d}-{stage_id}-risks.json").write_text(json.dumps({"risks":selected},ensure_ascii=False,indent=2)+"\n",encoding="utf-8")' "$source_project" "$stage_inputs"

index=1
for stage_id in material_parse fact_editor business_editor decision_editor structure_editor expression_editor execution_editor professional_content narrative_script visual_direction storyboard; do
  artifact=$(printf '%s/%02d-%s.json' "$stage_inputs" "$index" "$stage_id")
  risk_file=$(printf '%s/%02d-%s-risks.json' "$stage_inputs" "$index" "$stage_id")
  if [ -f "$risk_file" ]; then
    run_with_agent_events "$python_cmd" "$agent_script" commit --work-dir "$agent_work" --artifact "$artifact" --risks "$risk_file" >/dev/null
  else
    run_with_agent_events "$python_cmd" "$agent_script" commit --work-dir "$agent_work" --artifact "$artifact" >/dev/null
  fi
  index=$((index + 1))
done
run_with_agent_events "$python_cmd" "$agent_script" finalize --work-dir "$agent_work" --out-project "$project" --as-of-date "$(date +%Y-%m-%d)" >/dev/null

printf '[Office Assistant] [3/6] Validating project facts, templates and delivery plan.\n' >&2
"$officepdf_path" project-validate "$project" >/dev/null
printf '[Office Assistant] [4/6] Generating three editable files and their PDFs.\n' >&2
task_id="business-review-$(date +%s)-$$"
run_with_agent_events "$officepdf_path" project-execute "$project" --out-dir "$deliverables" --officecli "$officecli_path" --review-mode auto --events-jsonl --task-id "$task_id" >/dev/null
printf '[Office Assistant] [5/6] Rendering and independently checking the final package.\n' >&2
run_with_agent_events "$officepdf_path" project-check "$project" --out-dir "$deliverables" --officecli "$officecli_path" --render-dir "$previews" --events-jsonl --task-id "$task_id" >/dev/null

cat >"$output_dir/从这里开始.txt" <<'EOF'
Office 全能助手经营月报示例已完成。

可以继续编辑：report.docx、dashboard.xlsx、presentation.pptx。
用于分享或打印：report.pdf、dashboard.pdf、presentation.pdf。

下一步：把“示例材料”中的旧报告、数据表和演示模板替换为自己的文件，再生成同样结构的交付包。
EOF

first_preview=$(find "$previews" -type f -name '*.png' | sort | head -n 1 || true)
if [ "$open_result" -eq 1 ]; then
  if command -v open >/dev/null 2>&1; then
    [ -z "$first_preview" ] || open "$first_preview"
    open "$output_dir"
  elif command -v xdg-open >/dev/null 2>&1; then
    [ -z "$first_preview" ] || xdg-open "$first_preview" >/dev/null 2>&1 &
    xdg-open "$output_dir" >/dev/null 2>&1 &
  fi
fi
printf '[Office Assistant] [6/6] Complete. Editable sources, PDFs and previews passed verification.\n' >&2
printf '{"ok":true,"operation":"try-business-review","outputDirectory":"%s","consistencyPassed":true,"userMessage":"经营月报完整交付包已生成；DOCX、XLSX、PPTX 可以继续编辑，三份 PDF 可直接分享或打印。","nextAction":"请把示例材料替换为自己的旧报告、本月数据和公司模板。"}\n' "$output_dir"
