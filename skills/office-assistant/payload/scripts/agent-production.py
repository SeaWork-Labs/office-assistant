#!/usr/bin/env python3
"""Build Office Agent-production artifacts one real stage at a time.

This script deliberately does not create editorial content. The calling Agent
must produce each typed artifact from the visible project inputs, then commit it
here. The script owns stage ordering, review pauses, hash checkpoints, impact
invalidation and the deterministic pre-delivery quality gate.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import sys
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")


STAGES = [
    ("material_parse", "材料解析与事实提取", "material_analysis", "inventory"),
    ("fact_editor", "事实编辑", "fact_ledger", "facts"),
    ("business_editor", "业务编辑", "claim_map", "claims"),
    ("decision_editor", "决策编辑", "decision_brief", "decisions"),
    ("structure_editor", "结构编辑", "narrative_map", "nodes"),
    ("expression_editor", "表达编辑", "copy_deck", "copy"),
    ("execution_editor", "执行编辑", "action_contract", "actions"),
    ("professional_content", "专业内容稿", "professional_content", "sections"),
    ("narrative_script", "整套叙事脚本", "narrative_script", "tasks"),
    ("visual_direction", "视觉创意方向", "art_direction", None),
    ("storyboard", "页面故事板", "storyboard", "pages"),
]
STAGE_INDEX = {item[0]: index for index, item in enumerate(STAGES)}
REVIEW_STAGES = {"professional_content", "visual_direction", "storyboard"}
ID = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
ISO_DATE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
CAPACITY_WORDS = re.compile(
    r"产能|交付|积压|负荷|资源|工时|周期|需求|订单覆盖|确认率|延期|"
    r"capacity|delivery|backlog|workload|cycle|demand|resource|utilization",
    re.IGNORECASE,
)
RESOURCE_CHANGE = re.compile(
    r"(?:增配|增加|补充|招聘|外包|调配)\s*\d+\s*(?:人|名)|"
    r"\d+\s*(?:人|名)\s*(?:增配|补充|招聘|外包|调配)|"
    r"(?:hire|add|allocate|outsource)\s+\d+\s+(?:people|engineers|fte)",
    re.IGNORECASE,
)
PUNCTUATION_ARTIFACT = re.compile(r"(?:[。；，][。；，]|[！？!?]{2,})")


def canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def digest(value: Any) -> str:
    return hashlib.sha256(value if isinstance(value, bytes) else canonical(value)).hexdigest()


def source_material_hash(project: dict[str, Any]) -> str:
    sources = []
    for item in project.get("sources", []):
        if not isinstance(item, dict):
            continue
        source_id = str(item.get("sourceId") or "").strip()
        source_sha256 = str(item.get("sha256") or "").strip().lower()
        if source_id and SHA256.fullmatch(source_sha256):
            sources.append({"sourceId": source_id, "sha256": source_sha256})
    if not sources:
        raise ValueError("runtime Agent production requires source files with verifiable sha256 values")
    sources.sort(key=lambda item: item["sourceId"])
    return digest(sources)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def read_object(path: Path) -> dict[str, Any]:
    body = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(body, dict):
        raise ValueError(f"JSON object required: {path}")
    return body


def write_object(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def emit_event(session: dict[str, Any], event: str, **fields: Any) -> None:
    document = {
        "event": event,
        "taskId": session["taskId"],
        "status": fields.pop("status", "running"),
        "timestamp": now(),
        "elapsedSeconds": round((datetime.now(timezone.utc) - datetime.fromisoformat(session["startedAt"].replace("Z", "+00:00"))).total_seconds(), 3),
        **{key: value for key, value in fields.items() if value is not None and value != ""},
    }
    sys.stderr.write(json.dumps(document, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stderr.flush()


def output(value: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n")


def session_path(work_dir: Path) -> Path:
    return work_dir / "production-session.json"


def load_session(work_dir: Path) -> dict[str, Any]:
    path = session_path(work_dir)
    if not path.is_file():
        raise ValueError(f"production session was not found: {path}")
    session = read_object(path)
    if session.get("schemaVersion") != 1 or session.get("operation") != "office-agent-production":
        raise ValueError("production session identity is invalid")
    return session


def project_for_session(session: dict[str, Any], work_dir: Path) -> dict[str, Any]:
    project = read_object(work_dir / "working-office-project.json")
    if digest(project) != session["workingProjectSha256"]:
        raise ValueError("working OfficeProject hash no longer matches the production session")
    return project


def validate_stage(stage: dict[str, Any], expected_index: int, project: dict[str, Any], session: dict[str, Any]) -> None:
    stage_id, stage_name, artifact_kind, collection = STAGES[expected_index]
    required = {"stageId", "stageName", "status", "artifactId", "artifactKind", "summary", "result", "factRefs", "dependsOn"}
    missing = sorted(required - set(stage))
    if missing:
        raise ValueError(f"stage {stage_id} is missing {', '.join(missing)}")
    if stage.get("stageId") != stage_id or stage.get("stageName") != stage_name:
        raise ValueError(f"next stage must be {stage_id} / {stage_name}")
    if stage.get("status") != "completed" or stage.get("artifactKind") != artifact_kind:
        raise ValueError(f"stage {stage_id} must be completed with artifactKind={artifact_kind}")
    if not ID.fullmatch(str(stage.get("artifactId", ""))) or not str(stage.get("summary", "")).strip():
        raise ValueError(f"stage {stage_id} requires a stable artifactId and user-readable summary")
    result = stage.get("result")
    if not isinstance(result, dict) or result.get("kind") != artifact_kind:
        raise ValueError(f"stage {stage_id} result.kind must be {artifact_kind}")
    if collection is not None and (not isinstance(result.get(collection), list) or not result[collection]):
        raise ValueError(f"stage {stage_id} result requires non-empty {collection}")
    expected_dependency = [] if expected_index == 0 else [STAGES[expected_index - 1][0]]
    if stage.get("dependsOn") != expected_dependency:
        raise ValueError(f"stage {stage_id} dependsOn must equal {expected_dependency}")
    if session.get("artifactSource") == "agent-created":
        if stage.get("sourceMaterialHash") != session["sourceMaterialHash"]:
            raise ValueError(f"stage {stage_id} must bind the active sourceMaterialHash; fixture or cross-case replay is forbidden")
        try:
            created_at = datetime.fromisoformat(str(stage.get("createdAt", "")).replace("Z", "+00:00"))
            started_at = datetime.fromisoformat(session["startedAt"].replace("Z", "+00:00"))
        except ValueError as error:
            raise ValueError(f"stage {stage_id} requires an ISO-8601 createdAt timestamp") from error
        if created_at < started_at:
            raise ValueError(f"stage {stage_id} predates this production session; prewritten artifact replay is forbidden")
    fact_ids = {str(item.get("factId")) for item in project.get("facts", []) if isinstance(item, dict)}
    fact_refs = stage.get("factRefs")
    if not isinstance(fact_refs, list) or len(fact_refs) != len(set(fact_refs)) or not set(fact_refs).issubset(fact_ids):
        raise ValueError(f"stage {stage_id} factRefs must be unique supplied OfficeProject facts")
    if stage_id == "material_parse":
        supplied = {str(item.get("sourceId")) for item in project.get("sources", []) if isinstance(item, dict)}
        inventory = {str(item.get("sourceRef")) for item in result["inventory"] if isinstance(item, dict)}
        if inventory != supplied:
            raise ValueError("material_parse inventory must cover every supplied source exactly once")
    if stage_id == "fact_editor":
        ledger_ids = {str(item.get("factId")) for item in result["facts"] if isinstance(item, dict)}
        if ledger_ids != fact_ids:
            raise ValueError("fact_editor ledger must cover every supplied fact exactly once")


def combined_text(value: Any) -> str:
    values: list[str] = []

    def walk(item: Any) -> None:
        if isinstance(item, str):
            values.append(item)
        elif isinstance(item, list):
            for child in item:
                walk(child)
        elif isinstance(item, dict):
            for child in item.values():
                walk(child)

    walk(value)
    return " ".join(values)


def production_quality_issues(session: dict[str, Any], project: dict[str, Any], as_of: date, minimum_content_chars: int) -> list[dict[str, str]]:
    by_id = {item["stageId"]: item for item in session["stages"]}
    facts = {str(item.get("factId")): item for item in project.get("facts", []) if isinstance(item, dict)}
    fact_text = {fact_id: combined_text(item) for fact_id, item in facts.items()}
    bottleneck_ids = {fact_id for fact_id, text in fact_text.items() if CAPACITY_WORDS.search(text)}
    scenario_resource_phrases = {
        match.group(0).replace(" ", "")
        for fact_id, text in fact_text.items()
        if fact_id in bottleneck_ids
        for match in RESOURCE_CHANGE.finditer(text)
    }
    issues: list[dict[str, str]] = []
    decisions = by_id["decision_editor"]["result"]["decisions"]
    selected_fact_ids: set[str] = set()
    selected_text = ""
    for decision in decisions:
        options = decision.get("options", [])
        if not isinstance(options, list) or len(options) < 3:
            issues.append({"code": "production.option_set_incomplete", "stageId": "decision_editor", "message": "重大决策至少需要三个可比较选项，不能只有单一路径或形式化备选。"})
            options = []
        for option in options:
            if not isinstance(option, dict) or any(not isinstance(option.get(field), list) or not option.get(field) for field in ("benefits", "costs", "risks", "constraints")):
                issues.append({"code": "production.option_tradeoff_incomplete", "stageId": "decision_editor", "message": "每个方案都必须同时说明收益、成本、风险和适用条件。"})
                break
        option_ref = decision.get("recommendedOptionRef")
        option = next((item for item in options if isinstance(item, dict) and item.get("optionId") == option_ref), None)
        if option is None:
            issues.append({"code": "production.recommendation_missing", "stageId": "decision_editor", "message": "每个决策必须明确推荐方案，或列出阻断推荐的缺失信息。"})
            continue
        selected_fact_ids.update(str(item) for item in option.get("factRefs", []))
        selected_text += " " + combined_text(option)
        reason = str(decision.get("recommendationReason") or "")
        if bottleneck_ids and not set(option.get("factRefs", [])).intersection(bottleneck_ids):
            issues.append({"code": "production.recommendation_ignores_bottleneck", "stageId": "decision_editor", "message": "推荐方案未绑定已经证明的交付/产能瓶颈事实。"})
        if bottleneck_ids and not CAPACITY_WORDS.search(reason):
            issues.append({"code": "production.recommendation_reason_misaligned", "stageId": "decision_editor", "message": "推荐理由必须解释方案如何缓解瓶颈，不能只重复收入增长。"})
        for value in ISO_DATE.findall(str(decision.get("deadline") or "")):
            if date.fromisoformat(value) < as_of and not re.search(r"逾期|立即升级|重新排期|escalat|overdue|replan", combined_text(decision), re.IGNORECASE):
                issues.append({"code": "production.decision_deadline_overdue", "stageId": "decision_editor", "message": f"决策期限 {value} 已早于 {as_of.isoformat()}，必须转为逾期升级或重新排期。"})
        if scenario_resource_phrases:
            missing_text = combined_text(decision.get("missingInformation", []))
            if not re.search(r"成本|预算|报价|cost|budget", missing_text, re.IGNORECASE) or not re.search(r"时间|到位|周期|日期|time|lead", missing_text, re.IGNORECASE):
                issues.append({"code": "production.resource_tradeoff_inputs_missing", "stageId": "decision_editor", "message": "资源方案比较必须显式记录成本与到位时间；材料缺失时应转为待决输入，不能静默假设。"})
            if re.search(r"积压.*项目|项目.*积压", selected_text) and re.search(r"顺序|优先", selected_text) and not re.search(r"合同|递延金额|客户承诺|项目清单", missing_text):
                issues.append({"code": "production.backlog_priority_inputs_missing", "stageId": "decision_editor", "message": "积压项目排序必须绑定项目清单及合同窗口、递延金额或客户承诺等可复核输入。"})
    normalized_selected = selected_text.replace(" ", "")
    if scenario_resource_phrases and not any(phrase in normalized_selected for phrase in scenario_resource_phrases):
        issues.append({"code": "production.scenario_resource_not_selected", "stageId": "decision_editor", "message": "材料已经给出资源情景，但推荐方案没有明确选择相应的增配、招聘、外包或调配动作。"})

    completion_displays = {
        str(item.get("display", "")).replace(" ", "")
        for item in facts.values()
        if re.search(r"completion|完成率|收入目标", str(item.get("key", "")), re.IGNORECASE)
    }
    actions = by_id["execution_editor"]["result"]["actions"]
    for action in actions:
        refs = set(str(item) for item in action.get("factRefs", []))
        action_text = combined_text(action)
        if bottleneck_ids and not refs.intersection(bottleneck_ids | selected_fact_ids):
            issues.append({"code": "production.action_not_bound_to_bottleneck", "stageId": "execution_editor", "message": "行动没有绑定推荐方案及交付/产能瓶颈证据。"})
        threshold = str(action.get("quantitativeThreshold", "")).replace(" ", "")
        if threshold in completion_displays and CAPACITY_WORDS.search(action_text) and not re.search(r"收入|revenue", action_text, re.IGNORECASE):
            issues.append({"code": "production.threshold_metric_mismatch", "stageId": "execution_editor", "message": "收入目标完成率不能充当交付能力改善的验收指标；请使用确认率、积压、周期、产能或负荷指标。"})
        for value in ISO_DATE.findall(str(action.get("timeframe") or "")):
            if date.fromisoformat(value) < as_of and not re.search(r"逾期|立即升级|重新排期|escalat|overdue|replan", str(action.get("escalationRule") or ""), re.IGNORECASE):
                issues.append({"code": "production.action_deadline_overdue", "stageId": "execution_editor", "message": f"行动期限 {value} 已早于 {as_of.isoformat()}，升级规则必须明确逾期处置。"})
        if RESOURCE_CHANGE.search(action_text):
            ownership = combined_text({"responsibleOwner": action.get("responsibleOwner"), "contributors": action.get("contributors", [])})
            if not re.search(r"财务|finance", ownership, re.IGNORECASE) or not re.search(r"人力|采购|HR|procurement", ownership, re.IGNORECASE):
                issues.append({"code": "production.resource_raci_incomplete", "stageId": "execution_editor", "message": "涉及招聘、外包或调配的资源行动必须明确执行责任，并纳入财务及人力/采购协同岗位。"})

    content = by_id["professional_content"]["result"]
    content_chars = len(re.sub(r"\s+", "", str(content.get("executiveSummary", "")) + combined_text(content.get("sections", []))))
    if "docx" in project.get("goal", {}).get("targetFormats", []) and content_chars < minimum_content_chars:
        issues.append({"code": "production.professional_content_too_shallow", "stageId": "professional_content", "message": f"专业报告正文仅 {content_chars} 个非空字符，低于完整报告门槛 {minimum_content_chars}。"})
    punctuation_match = PUNCTUATION_ARTIFACT.search(combined_text(session["stages"]))
    if punctuation_match:
        issues.append({"code": "production.punctuation_artifact", "stageId": "expression_editor", "message": f"阶段产物含重复或拼接标点“{punctuation_match.group(0)}”，表达编辑必须清理后才能进入制作。"})

    storyboard_pages = by_id["storyboard"]["result"]["pages"]
    seen_storyboard_claims: dict[str, str] = {}
    for page in storyboard_pages:
        if not isinstance(page, dict) or page.get("pageRole") in ("cover", "appendix"):
            continue
        for field in ("primaryClaim", "readerTakeaway"):
            normalized = re.sub(r"[\W_]+", "", str(page.get(field, "")), flags=re.UNICODE)
            if len(normalized) < 12:
                continue
            prior_page = seen_storyboard_claims.get(normalized)
            if prior_page and prior_page != page.get("pageId"):
                issues.append({"code": "production.storyboard_duplicate_message", "stageId": "storyboard", "message": f"页面 {prior_page} 与 {page.get('pageId')} 重复表达同一主张；应合并或赋予不同页面任务。"})
                break
            seen_storyboard_claims[normalized] = str(page.get("pageId"))
    return issues


def start(args: argparse.Namespace) -> int:
    project_path = Path(args.project).expanduser().resolve()
    work_dir = Path(args.work_dir).expanduser().resolve()
    if not project_path.is_file() or work_dir.exists():
        raise ValueError("project must exist and work-dir must not already exist")
    project = read_object(project_path)
    working = copy.deepcopy(project)
    working.pop("agentProduction", None)
    goal = working.setdefault("goal", {})
    goal["agentProductionVersion"] = 1
    goal["agentReviewMode"] = args.review_mode
    # Validate all immutable inputs before creating the recoverable work area.
    # A rejected start must leave the requested path reusable after the caller
    # fixes its source manifest; otherwise the failure creates its own retry
    # blocker and looks like a partially started production task.
    material_hash = source_material_hash(working)
    work_dir.mkdir(parents=True)
    working_path = work_dir / "working-office-project.json"
    write_object(working_path, working)
    started = now()
    session = {
        "schemaVersion": 1,
        "operation": "office-agent-production",
        "runId": "ap-" + uuid.uuid4().hex,
        "taskId": args.task_id or "office-production-" + uuid.uuid4().hex[:12],
        "reviewMode": args.review_mode,
        "artifactSource": args.artifact_source,
        "startedAt": started,
        "inputProject": str(project_path),
        "inputProjectSha256": digest(project),
        "sourceMaterialHash": material_hash,
        "workingProjectSha256": digest(working),
        "stages": [],
        "risks": [],
        "approvedReviews": [],
        "pendingReview": None,
        "activeStage": STAGES[0][0],
        "activeStageStartedAt": started,
        "checkpointChainSha256": digest({"runId": "start", "project": digest(working)}),
    }
    write_object(session_path(work_dir), session)
    truthful_summary = "已建立签名示例回放会话；本流程只验证编排与交付，不作为陌生材料创作能力证据" if args.artifact_source == "fixture-replay" else "已建立陌生材料逐步创作会话；每个阶段必须在本次会话内创建并绑定材料哈希"
    emit_event(session, "task.started", summary=truthful_summary, nextStage=STAGES[0][0])
    emit_event(session, "checkpoint.saved", stageId="production_start", stageName="生产会话", checkpointId="cp-production-start", summary="输入项目与生产配置哈希已保存")
    stage_summary = "正在回放签名示例阶段产物并重建运行时哈希链" if args.artifact_source == "fixture-replay" else "阶段已激活；上层 Agent 正在根据原始材料创建并提交本阶段成果"
    emit_event(session, "stage.started", stageId=STAGES[0][0], stageName=STAGES[0][1], currentArtifact=STAGES[0][2], completedItems=0, totalItems=1, summary=stage_summary, nextStage=STAGES[1][0])
    output({"ok": True, "operation": "agent-production.start", "session": str(session_path(work_dir)), "runId": session["runId"], "taskId": session["taskId"], "nextStage": STAGES[0][0]})
    return 0


def approve_pending(session: dict[str, Any], checkpoint: str | None) -> None:
    pending = session.get("pendingReview")
    if pending is None:
        return
    if checkpoint != pending:
        raise ValueError(f"review is paused at {pending}; pass --approve-checkpoint {pending} or invalidate that stage")
    session["approvedReviews"] = sorted(set([*session.get("approvedReviews", []), pending]))
    session["pendingReview"] = None
    next_index = len(session["stages"])
    emit_event(session, "task.resumed", checkpointId=pending, summary="人工审阅已确认，继续下一阶段", nextStage=STAGES[next_index][0] if next_index < len(STAGES) else "production_finalize")


def activate_next_stage(session: dict[str, Any]) -> None:
    index = len(session["stages"])
    if index >= len(STAGES):
        session["activeStage"] = None
        session["activeStageStartedAt"] = None
        return
    stage_id, stage_name, artifact_kind, _ = STAGES[index]
    next_stage = STAGES[index + 1][0] if index + 1 < len(STAGES) else "production_finalize"
    session["activeStage"] = stage_id
    session["activeStageStartedAt"] = now()
    stage_summary = "正在回放签名示例阶段产物并重建运行时哈希链" if session.get("artifactSource") == "fixture-replay" else "阶段已激活；上层 Agent 正在根据已确认的上游 checkpoint 创建并提交本阶段成果"
    emit_event(session, "stage.started", stageId=stage_id, stageName=stage_name, currentArtifact=artifact_kind, completedItems=0, totalItems=1, summary=stage_summary, nextStage=next_stage)


def resume(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir).expanduser().resolve()
    session = load_session(work_dir)
    if session.get("pendingReview") is None:
        raise ValueError("production is not paused for review")
    approve_pending(session, args.approve_checkpoint)
    activate_next_stage(session)
    write_object(session_path(work_dir), session)
    output({"ok": True, "operation": "agent-production.resume", "approvedCheckpoint": args.approve_checkpoint, "nextStage": session.get("activeStage") or "production_finalize"})
    return 0


def progress(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir).expanduser().resolve()
    session = load_session(work_dir)
    stage_id = session.get("activeStage")
    if not stage_id or stage_id not in STAGE_INDEX:
        raise ValueError("no active production stage")
    if args.total_items < 1 or args.completed_items < 0 or args.completed_items > args.total_items:
        raise ValueError("progress counts must satisfy 0 <= completed-items <= total-items")
    stage = STAGES[STAGE_INDEX[stage_id]]
    next_stage = STAGES[STAGE_INDEX[stage_id] + 1][0] if STAGE_INDEX[stage_id] + 1 < len(STAGES) else "production_finalize"
    emit_event(session, "stage.progress", stageId=stage_id, stageName=stage[1], currentArtifact=args.current_artifact or stage[2], completedItems=args.completed_items, totalItems=args.total_items, summary=args.summary, nextStage=next_stage)
    output({"ok": True, "operation": "agent-production.progress", "stageId": stage_id})
    return 0


def commit(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir).expanduser().resolve()
    session = load_session(work_dir)
    if session.get("pendingReview") is not None:
        raise ValueError(f"review is paused at {session['pendingReview']}; resume with --approve-checkpoint before creating the next stage")
    project = project_for_session(session, work_dir)
    index = len(session["stages"])
    if index >= len(STAGES):
        raise ValueError("all production stages are already committed")
    if session.get("activeStage") != STAGES[index][0]:
        raise ValueError(f"stage {STAGES[index][0]} was not activated for runtime creation")
    artifact_path = Path(args.artifact).expanduser().resolve()
    stage = read_object(artifact_path)
    validate_stage(stage, index, project, session)
    stage_id, stage_name, artifact_kind, _ = STAGES[index]
    next_stage = STAGES[index + 1][0] if index + 1 < len(STAGES) else "production_finalize"
    artifact_hash = digest(stage)
    input_hash = session["checkpointChainSha256"]
    config_hash = digest({"reviewMode": session["reviewMode"], "stageId": stage_id})
    checkpoint = {
        "schemaVersion": 1,
        "runId": session["runId"],
        "stageId": stage_id,
        "stageIndex": index,
        "createdAt": now(),
        "inputSha256": input_hash,
        "configSha256": config_hash,
        "artifactSha256": artifact_hash,
        "previousCheckpointSha256": session["checkpointChainSha256"],
    }
    checkpoint_hash = digest(checkpoint)
    destination = work_dir / "artifacts" / f"{index + 1:02d}-{stage_id}.json"
    write_object(destination, stage)
    write_object(work_dir / "checkpoints" / f"{index + 1:02d}-{stage_id}.json", {**checkpoint, "checkpointSha256": checkpoint_hash})
    session["stages"].append(stage)
    session["activeStage"] = None
    session["activeStageStartedAt"] = None
    if args.risks:
        incoming = read_object(Path(args.risks).expanduser().resolve()).get("risks")
        if not isinstance(incoming, list):
            raise ValueError("risk file must contain a risks array")
        known = {item.get("riskCode") for item in session.get("risks", []) if isinstance(item, dict)}
        for risk in incoming:
            if not isinstance(risk, dict) or risk.get("stageId") != stage_id or not ID.fullmatch(str(risk.get("riskCode", ""))) or risk.get("riskCode") in known:
                raise ValueError(f"stage {stage_id} has an invalid or duplicate risk")
            if risk.get("severity") not in ("warning", "high") or not str(risk.get("summary", "")).strip() or not isinstance(risk.get("resolved"), bool):
                raise ValueError(f"stage {stage_id} risk severity, summary or resolved state is invalid")
            session.setdefault("risks", []).append(risk)
            known.add(risk["riskCode"])
    session["checkpointChainSha256"] = checkpoint_hash
    emit_event(session, "stage.progress", stageId=stage_id, stageName=stage_name, currentArtifact=artifact_kind, completedItems=1, totalItems=1, summary=stage["summary"], nextStage=next_stage)
    emit_event(session, "stage.completed", status="completed", stageId=stage_id, stageName=stage_name, currentArtifact=artifact_kind, completedItems=1, totalItems=1, summary=stage["summary"], checkpointId="cp-" + stage_id, nextStage=next_stage)
    emit_event(session, "artifact.ready", status="completed", stageId=stage_id, stageName=stage_name, currentArtifact=str(destination), summary=stage["summary"], checkpointId="cp-" + stage_id, nextStage=next_stage)
    emit_event(session, "checkpoint.saved", status="completed", stageId=stage_id, stageName=stage_name, checkpointId="cp-" + stage_id, summary="阶段输入、配置与产物哈希已保存", nextStage=next_stage)
    unresolved_high = [risk for risk in session.get("risks", []) if risk.get("stageId") == stage_id and risk.get("severity") == "high" and risk.get("resolved") is False]
    needs_review = stage_id in REVIEW_STAGES and session["reviewMode"] == "review"
    needs_review = needs_review or (session["reviewMode"] == "high-risk-review" and (stage.get("needsUserReview") is True or unresolved_high))
    if needs_review:
        session["pendingReview"] = "cp-" + stage_id
        emit_event(session, "review.required", status="paused", stageId=stage_id, stageName=stage_name, currentArtifact=str(destination), summary=stage["summary"], checkpointId=session["pendingReview"], needsUserReview=True, nextStage=next_stage)
    elif index + 1 < len(STAGES):
        activate_next_stage(session)
    write_object(session_path(work_dir), session)
    output({"ok": not needs_review, "operation": "agent-production.commit", "stageId": stage_id, "artifact": str(destination), "checkpointId": "cp-" + stage_id, "nextStage": next_stage, "reviewRequired": needs_review})
    return 3 if needs_review else 0


def invalidate(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir).expanduser().resolve()
    session = load_session(work_dir)
    if args.stage not in STAGE_INDEX:
        raise ValueError("unknown production stage")
    index = STAGE_INDEX[args.stage]
    if index >= len(session["stages"]):
        raise ValueError("stage has not been committed")
    invalidated = [item["stageId"] for item in session["stages"][index:]]
    session["stages"] = session["stages"][:index]
    session["pendingReview"] = None
    session["activeStage"] = args.stage
    session["activeStageStartedAt"] = now()
    session["risks"] = [item for item in session.get("risks", []) if STAGE_INDEX.get(str(item.get("stageId")), len(STAGES)) < index]
    session["approvedReviews"] = [item for item in session.get("approvedReviews", []) if STAGE_INDEX.get(item.removeprefix("cp-"), len(STAGES)) < index]
    prior_hash = digest({"runId": session["runId"], "project": session["workingProjectSha256"]})
    if index > 0:
        checkpoint = read_object(work_dir / "checkpoints" / f"{index:02d}-{STAGES[index - 1][0]}.json")
        prior_hash = checkpoint["checkpointSha256"]
    session["checkpointChainSha256"] = prior_hash
    write_object(session_path(work_dir), session)
    emit_event(session, "warning.detected", stageId=args.stage, stageName=STAGES[index][1], summary=f"上游修改使 {', '.join(invalidated)} 失效；保留旧文件供审计，但只从 {args.stage} 重新计算", nextStage=args.stage)
    emit_event(session, "stage.started", stageId=args.stage, stageName=STAGES[index][1], currentArtifact=STAGES[index][2], completedItems=0, totalItems=1, summary="上层 Agent 正在根据修改后的上游输入重新生成受影响阶段", nextStage=STAGES[index + 1][0] if index + 1 < len(STAGES) else "production_finalize")
    output({"ok": True, "operation": "agent-production.invalidate", "invalidatedStages": invalidated, "nextStage": args.stage, "preservedForAudit": True})
    return 0


def finalize(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir).expanduser().resolve()
    session = load_session(work_dir)
    if session.get("pendingReview") is not None:
        raise ValueError(f"review is still pending at {session['pendingReview']}")
    if len(session["stages"]) != len(STAGES):
        raise ValueError(f"production is incomplete; next stage is {STAGES[len(session['stages'])][0]}")
    project = project_for_session(session, work_dir)
    as_of = date.fromisoformat(args.as_of_date) if args.as_of_date else date.today()
    emit_event(session, "task.validating", stageId="production_validation", stageName="内容与决策门禁", summary="正在检查证据—瓶颈—方案—资源—收益—指标闭环及逾期行动", nextStage="smart_delivery_planning")
    issues = production_quality_issues(session, project, as_of, args.minimum_content_characters)
    if issues:
        for issue in issues:
            emit_event(session, "warning.detected", status="failed", stageId=issue["stageId"], stageName=dict((item[0], item[1]) for item in STAGES)[issue["stageId"]], summary=issue["message"], warningCodes=[issue["code"]])
        output({"ok": False, "code": "production.quality_gate_failed", "issues": issues, "nextAction": "invalidate the earliest affected stage, revise it, then regenerate downstream stages"})
        return 2
    completed_at = now()
    project["agentProduction"] = {
        "schemaVersion": 1,
        "reviewMode": session["reviewMode"],
        "provenance": {
            "runId": session["runId"],
            "creationMode": "runtime_generated",
            "artifactSource": session.get("artifactSource", "agent-created"),
            "generator": "office-agent-production",
            "sourceMaterialHash": session["sourceMaterialHash"],
            "generatedAt": completed_at,
            "startedAt": session["startedAt"],
            "completedAt": completed_at,
            "asOfDate": as_of.isoformat(),
            "inputProjectSha256": session["inputProjectSha256"],
            "checkpointChainSha256": session["checkpointChainSha256"],
        },
        "stages": session["stages"],
        "risks": session.get("risks", []),
    }
    destination = Path(args.out_project).expanduser().resolve()
    if destination.exists():
        raise ValueError("out-project already exists")
    write_object(destination, project)
    emit_event(session, "stage.completed", status="completed", stageId="production_validation", stageName="内容与决策门禁", currentArtifact=str(destination), completedItems=1, totalItems=1, summary="逐步创作产物已通过内容因果和时效门禁", checkpointId="cp-production-validation", nextStage="smart_delivery_planning")
    emit_event(session, "task.completed", status="completed", summary="11 个运行时创作阶段已完成并合成同一 OfficeProject", currentArtifact=str(destination), nextStage="smart_delivery_planning")
    output({"ok": True, "operation": "agent-production.finalize", "project": str(destination), "stageCount": len(STAGES), "runId": session["runId"], "checkpointChainSha256": session["checkpointChainSha256"], "asOfDate": as_of.isoformat()})
    return 0


def status(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir).expanduser().resolve()
    session = load_session(work_dir)
    next_stage = STAGES[len(session["stages"])][0] if len(session["stages"]) < len(STAGES) else "production_finalize"
    output({"ok": True, "operation": "agent-production.status", "runId": session["runId"], "completedStages": [item["stageId"] for item in session["stages"]], "nextStage": next_stage, "pendingReview": session.get("pendingReview"), "checkpointChainSha256": session["checkpointChainSha256"]})
    return 0


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="Office Agent 式逐步创作会话")
    commands = root.add_subparsers(dest="command", required=True)
    begin = commands.add_parser("start")
    begin.add_argument("--project", required=True)
    begin.add_argument("--work-dir", required=True)
    begin.add_argument("--review-mode", choices=("auto", "review", "high-risk-review"), default="auto")
    begin.add_argument("--task-id")
    begin.add_argument("--artifact-source", choices=("agent-created", "fixture-replay"), default="agent-created")
    append = commands.add_parser("commit")
    append.add_argument("--work-dir", required=True)
    append.add_argument("--artifact", required=True)
    append.add_argument("--risks")
    continue_command = commands.add_parser("resume")
    continue_command.add_argument("--work-dir", required=True)
    continue_command.add_argument("--approve-checkpoint", required=True)
    heartbeat = commands.add_parser("progress")
    heartbeat.add_argument("--work-dir", required=True)
    heartbeat.add_argument("--summary", required=True)
    heartbeat.add_argument("--current-artifact")
    heartbeat.add_argument("--completed-items", type=int, default=0)
    heartbeat.add_argument("--total-items", type=int, default=1)
    reset = commands.add_parser("invalidate")
    reset.add_argument("--work-dir", required=True)
    reset.add_argument("--stage", required=True)
    finish = commands.add_parser("finalize")
    finish.add_argument("--work-dir", required=True)
    finish.add_argument("--out-project", required=True)
    finish.add_argument("--as-of-date")
    finish.add_argument("--minimum-content-characters", type=int, default=1000)
    state = commands.add_parser("status")
    state.add_argument("--work-dir", required=True)
    return root


def main() -> int:
    args = parser().parse_args()
    try:
        return {"start": start, "commit": commit, "resume": resume, "progress": progress, "invalidate": invalidate, "finalize": finalize, "status": status}[args.command](args)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        output({"ok": False, "code": "production.failed", "message": str(error)})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
