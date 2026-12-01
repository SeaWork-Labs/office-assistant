#!/usr/bin/env python3
"""Run a real DOCX/XLSX/PPTX/PDF visual-composition delivery black box."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import shutil
import struct
import subprocess
import sys
import time
from datetime import date
from pathlib import Path


DRIVERS = ["subject_focus", "text_safe_area", "reading_order", "density_budget", "brand_profile"]

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")


def emit_progress(stage_id: str, summary: str, completed_items: int, total_items: int) -> None:
    print(json.dumps({
        "event": "visual-blackbox.stage.progress",
        "stageId": stage_id,
        "summary": summary,
        "completedItems": completed_items,
        "totalItems": total_items,
    }, ensure_ascii=False), flush=True)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def png_dimensions(path: Path) -> tuple[int, int]:
    body = path.read_bytes()[:24]
    if len(body) != 24 or body[:8] != b"\x89PNG\r\n\x1a\n" or body[12:16] != b"IHDR":
        raise ValueError(f"black-box visual is not a valid PNG: {path}")
    return struct.unpack(">II", body[16:24])


def command_operation(command: list[str]) -> str:
    executable = Path(command[0]).name
    for token in command[1:]:
        if token.startswith("-"):
            continue
        if token.lower().endswith((".py", ".ps1", ".sh")):
            continue
        return f"{executable} {token}"
    return executable


def run_captured(command: list[str], cwd: Path) -> tuple[int, str, str]:
    started = time.monotonic()
    process = subprocess.Popen(
        command, cwd=cwd, text=True, encoding="utf-8",
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    while True:
        try:
            stdout, stderr = process.communicate(timeout=20)
            return process.returncode, stdout, stderr
        except subprocess.TimeoutExpired:
            elapsed = int(time.monotonic() - started)
            print(json.dumps({
                "event": "visual-blackbox.command.progress",
                "currentCommand": command_operation(command),
                "elapsedSeconds": elapsed,
                "summary": "子任务仍在执行；等待真实命令结果",
            }, ensure_ascii=False), flush=True)


def run_json(command: list[str], cwd: Path) -> dict[str, object]:
    return_code, stdout, stderr = run_captured(command, cwd)
    output = stdout.strip() or stderr.strip()
    if return_code != 0:
        raise RuntimeError(f"command failed ({return_code}): {' '.join(command)}\n{output}")
    try:
        result = json.loads(output)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"command did not return JSON: {' '.join(command)}\n{output}") from error
    if not isinstance(result, dict):
        raise RuntimeError(f"command returned a non-object receipt: {' '.join(command)}")
    return result


def run_json_with_status(command: list[str], cwd: Path) -> tuple[int, dict[str, object]]:
    return_code, stdout, stderr = run_captured(command, cwd)
    output = stdout.strip() or stderr.strip()
    try:
        result = json.loads(output)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"command did not return JSON: {' '.join(command)}\n{output}") from error
    if not isinstance(result, dict):
        raise RuntimeError(f"command returned a non-object receipt: {' '.join(command)}")
    return return_code, result


def materialize_showcases(skill_root: Path, destination: Path) -> dict[str, object]:
    if sys.platform == "win32":
        shell = shutil.which("pwsh") or shutil.which("powershell")
        if not shell:
            raise RuntimeError("PowerShell is required to restore the signed showcase resource pack")
        command = [shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                   str(skill_root / "scripts" / "materialize-showcases.ps1"),
                   "-DestinationDirectory", str(destination)]
    else:
        shell = shutil.which("bash")
        if not shell:
            raise RuntimeError("bash is required to restore the signed showcase resource pack")
        command = [shell, str(skill_root / "scripts" / "materialize-showcases.sh"), str(destination)]
    return run_json(command, destination.parent)


def append_safe_visual_appendices(project: dict[str, object], work_dir: Path, asset_id: str) -> int:
    """Give the accepted black box explicit, editable evidence pages.

    The quality-block case deliberately binds the same image to already full
    business pages.  The accepted case must not rely on a quality exemption or
    on overlapping an existing cover: it authors dedicated Word/PPT evidence
    pages and then lets the normal adaptive compositor place the image.
    """
    report_anchor = "office-visual-anchor:business-review-dashboard"
    layouts = project["contentVisualPlan"]["layouts"]
    presentation_layout = next(
        (layout for layout in layouts if layout.get("deliverableId") == "presentation"),
        None,
    )
    if not isinstance(presentation_layout, dict) or not isinstance(presentation_layout.get("slides"), list):
        raise RuntimeError("contentVisualPlan presentation layout is missing a slides array")
    slide_numbers = [slide.get("slideNumber") for slide in presentation_layout["slides"]]
    if any(
        isinstance(slide_number, bool)
        or not isinstance(slide_number, int)
        or slide_number < 1
        for slide_number in slide_numbers
    ):
        raise RuntimeError("contentVisualPlan presentation has a non-positive or non-integer slideNumber")
    if len(slide_numbers) != len(set(slide_numbers)):
        raise RuntimeError("contentVisualPlan presentation has duplicate slideNumber values")
    appendix_slide_number = max(slide_numbers, default=0) + 1
    appendix_slide_parent = f"/slide[{appendix_slide_number}]"

    report_script = work_dir / "evidence" / "report-edits.json"
    report_edits = json.loads(report_script.read_text(encoding="utf-8"))
    report_edits.extend([
        {
            "command": "add", "parent": "/body", "type": "paragraph",
            "props": {
                "text": report_anchor, "vanish": "true", "size": "1",
            },
        },
        {
            "command": "add", "parent": "/body", "type": "paragraph",
            "props": {"text": "本页保留经营看板的原始视觉证据，用于收入、预算和目标完成率的交叉核验。"},
        },
        {
            "command": "add", "parent": "/body", "type": "paragraph",
            "props": {"text": "来源：本月经营数据看板；口径与可编辑 Excel、管理层汇报及三份 PDF 保持一致。"},
        },
    ])
    report_script.write_text(json.dumps(report_edits, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    presentation_script = work_dir / "evidence" / "presentation-edits.json"
    presentation_edits = json.loads(presentation_script.read_text(encoding="utf-8"))
    presentation_edits.extend([
        {
            "command": "add", "parent": "/", "type": "slide",
            "props": {"layout": "blank", "background": "F7F9FC"},
        },
        {
            "command": "add", "parent": appendix_slide_parent, "type": "textbox",
            "props": {
                "text": "经营数据视觉证据", "x": "42pt", "y": "28pt",
                "width": "840pt", "height": "56pt", "size": "34", "bold": "true", "color": "0B1F3A",
            },
        },
        {
            "command": "add", "parent": appendix_slide_parent, "type": "textbox",
            "props": {
                "text": "来源：经营看板；用于收入、预算与目标完成率交叉核验。",
                "x": "42pt", "y": "492pt", "width": "840pt", "height": "24pt",
                "size": "10", "color": "64748B",
            },
        },
    ])
    presentation_script.write_text(json.dumps(presentation_edits, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    for deliverable in project["deliverables"]:
        if deliverable.get("deliverableId") == "report":
            deliverable["editScriptSha256"] = sha256(report_script)
        elif deliverable.get("deliverableId") == "presentation":
            deliverable["editScriptSha256"] = sha256(presentation_script)

    for layout in layouts:
        if layout["deliverableId"] == "report":
            layout["blocks"].append({
                "blockId": "report-visual-appendix",
                "sectionRef": "key-decision",
                "kind": "appendix",
                "layoutRole": "visual-appendix",
                "importance": "context",
                "factRefs": ["headline-metric", "completion-rate"],
                "visualForm": "image",
                "selectionReason": "保留来源视觉证据供管理层交叉核验，不挤压正文结论与行动。",
                "colorRole": "neutral",
                "assetRefs": [asset_id],
                "assetPurpose": report_anchor,
                "allowSparse": True,
            })
        elif layout["deliverableId"] == "presentation":
            layout["slides"].append({
                "slideNumber": appendix_slide_number,
                "role": "appendix",
                "conclusion": "经营数据视觉证据",
                "factRefs": ["headline-metric", "completion-rate"],
                "visualForm": "image",
                "hierarchy": ["conclusion", "evidence", "source"],
                "colorRole": "neutral",
                "allowSparse": True,
                "assetRefs": [asset_id],
            })
    return appendix_slide_number


def rebuild_fixture_checkpoint_chain(skill_root: Path, source_project: Path, work_dir: Path) -> Path:
    """Recreate provenance after the black box deliberately changes its fixture.

    The visual black box starts from the signed sample, but adds a real input
    image and may add a dedicated evidence page.  Reusing the packaged sample's
    provenance after those changes would be false and is correctly rejected by
    officepdf.  Commit the amended typed artifacts through the public Agent
    production entrypoint so the test exercises the same runtime contract as a
    normal fixture replay.
    """
    project = json.loads(source_project.read_text(encoding="utf-8"))
    agent_production = project.get("agentProduction")
    stages = agent_production.get("stages") if isinstance(agent_production, dict) else None
    risks = agent_production.get("risks", []) if isinstance(agent_production, dict) else []
    if not isinstance(stages, list) or not stages:
        raise RuntimeError("visual black box requires typed fixture stages to rebuild runtime provenance")

    agent_work = work_dir / "agent-production"
    stage_inputs = agent_work / "fixture-stage-inputs"
    agent_script = skill_root / "scripts" / "agent-production.py"
    common = [sys.executable, str(agent_script)]
    run_json(common + [
        "start", "--project", str(source_project), "--work-dir", str(agent_work),
        "--review-mode", "auto", "--task-id", "office-visual-blackbox",
        "--artifact-source", "fixture-replay",
    ], work_dir)
    stage_inputs.mkdir()
    for index, stage in enumerate(stages, start=1):
        if not isinstance(stage, dict) or not isinstance(stage.get("stageId"), str):
            raise RuntimeError(f"visual black box fixture stage {index} is invalid")
        stage_path = stage_inputs / f"{index:02d}-{stage['stageId']}.json"
        stage_path.write_text(json.dumps(stage, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        command = common + ["commit", "--work-dir", str(agent_work), "--artifact", str(stage_path)]
        stage_risks = [item for item in risks if isinstance(item, dict) and item.get("stageId") == stage["stageId"]]
        if stage_risks:
            risk_path = stage_inputs / f"{index:02d}-{stage['stageId']}-risks.json"
            risk_path.write_text(json.dumps({"risks": stage_risks}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            command.extend(["--risks", str(risk_path)])
        run_json(command, work_dir)

    runtime_project = work_dir / "office-project.json"
    run_json(common + [
        "finalize", "--work-dir", str(agent_work), "--out-project", str(runtime_project),
        "--as-of-date", date.today().isoformat(),
    ], work_dir)
    return runtime_project


def stage_project(
    skill_root: Path, work_dir: Path, officepdf: Path, expected_outcome: str,
) -> tuple[Path, str, Path]:
    if work_dir.exists():
        raise FileExistsError(f"work directory already exists: {work_dir}")
    work_dir.mkdir(parents=True)
    materialized = work_dir / "showcases"
    materialize_showcases(skill_root, materialized)
    scenario = materialized / "business-review"
    shutil.copytree(scenario / "inputs", work_dir / "inputs")
    shutil.copytree(scenario / "evidence", work_dir / "evidence")

    source_visual = scenario / "previews" / "dashboard.png"
    input_visual = work_dir / "inputs" / "business-visual.png"
    asset_visual = work_dir / "visual-assets" / "original" / "business-visual.png"
    asset_visual.parent.mkdir(parents=True)
    shutil.copy2(source_visual, input_visual)
    shutil.copy2(source_visual, asset_visual)
    visual_hash = sha256(asset_visual)
    width, height = png_dimensions(asset_visual)
    asset_id = "asset-" + visual_hash[:16]
    normalized = work_dir / "visual-assets" / "normalized" / "business-visual.png"
    variants_dir = work_dir / "visual-assets" / "variants" / "business-visual"
    processed = run_json([
        str(officepdf), "visual-asset-process", str(asset_visual), "--out", str(normalized),
        "--variants-dir", str(variants_dir), "--role", "screenshot", "--background", "both",
    ], work_dir)
    analysis = processed.get("analysis")
    if not isinstance(analysis, dict) or not analysis.get("variants"):
        raise RuntimeError("black-box visual preprocessing did not produce variants")

    project = json.loads((scenario / "office-project.json").read_text(encoding="utf-8"))
    project["projectId"] = "business-review-visual-blackbox"
    project["revision"] = "visual-blackbox-1"
    project["goal"]["adaptiveCompositionVersion"] = 1
    project["goal"]["visualAssetEngineVersion"] = 1
    project["sources"].append({
        "sourceId": "business-visual",
        "path": "inputs/business-visual.png",
        "sha256": sha256(input_visual),
        "format": "png",
        "title": "经营数据看板视觉证据",
        "sections": [],
        "tables": [],
        "role": "screenshot",
        "useAsBaseline": False,
    })
    project["materialBundle"]["items"].append({
        "materialId": "business-visual-material",
        "sourceRef": "business-visual",
        "kind": "image",
        "role": "evidence",
        "extractedKinds": ["image", "metadata"],
        "confidence": 1,
    })
    visual_asset = {
        "assetId": asset_id,
        "sourceRef": "business-visual",
        "path": "visual-assets/original/business-visual.png",
        "sha256": visual_hash,
        "mediaKind": "raster",
        "role": "screenshot",
        "assetClass": "evidence",
        "approvalStatus": "approved",
        "sourceLocator": "business-review:dashboard-preview",
    }
    for key in (
        "pixelWidth", "pixelHeight", "normalizedPixelWidth", "normalizedPixelHeight", "orientation",
        "background", "subject", "focalPoint", "textSafeRegions", "operations", "quality",
        "preferredOnLight", "preferredOnDark",
    ):
        if key in analysis:
            visual_asset[key] = analysis[key]
    visual_asset["normalizedPath"] = normalized.relative_to(work_dir).as_posix()
    visual_asset["normalizedSha256"] = sha256(normalized)
    visual_asset["variants"] = [
        {**{key: value for key, value in variant.items() if key != "path"}, "path": Path(str(variant["path"])).relative_to(work_dir).as_posix()}
        for variant in analysis["variants"]
    ]
    project["visualAssets"] = [visual_asset]

    for layout in project["contentVisualPlan"]["layouts"]:
        layout["layoutIntent"]["compositionDrivers"] = DRIVERS
    appendix_slide_number = None
    appendix_slide_number = append_safe_visual_appendices(project, work_dir, asset_id)
    if expected_outcome == "quality-block":
        # Keep a valid, editable slide but deliberately leave only a narrow
        # lower-right region for the evidence image. The compositor can place
        # it, after which the rendered-readability gate must reject it and
        # exercise every configured relayout candidate.
        presentation_script = work_dir / "evidence" / "presentation-edits.json"
        presentation_edits = json.loads(presentation_script.read_text(encoding="utf-8"))
        appendix_parent = f"/slide[{appendix_slide_number}]"
        presentation_edits.extend([
            {
                "command": "add", "parent": appendix_parent, "type": "textbox",
                "props": {
                    "text": "故意占用的正文区域，用于验证小图、重叠和错误视觉比例会被真实渲染门禁拒绝。",
                    "x": "42pt", "y": "100pt", "width": "450pt", "height": "350pt",
                    "size": "18", "color": "0B1F3A", "fill": "E8EEF6",
                },
            },
            {
                "command": "add", "parent": appendix_parent, "type": "textbox",
                "props": {
                    "text": "该区域继续占用右上主视觉位，迫使初始图片只能成为不可读缩略图。",
                    "x": "520pt", "y": "100pt", "width": "362pt", "height": "120pt",
                    "size": "18", "color": "0B1F3A", "fill": "D7E1EE",
                },
            },
        ])
        presentation_script.write_text(
            json.dumps(presentation_edits, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        for deliverable in project["deliverables"]:
            if deliverable.get("deliverableId") == "presentation":
                deliverable["editScriptSha256"] = sha256(presentation_script)

    stages = project.get("agentProduction", {}).get("stages", [])
    material_stage = next((item for item in stages if item.get("stageId") == "material_parse"), None)
    if not isinstance(material_stage, dict):
        raise RuntimeError("visual black box fixture is missing the material_parse stage")
    inventory = material_stage.get("result", {}).get("inventory")
    if not isinstance(inventory, list):
        raise RuntimeError("visual black box material_parse stage has no inventory")
    inventory.append({
        "sourceRef": "business-visual", "title": "经营数据看板视觉证据", "format": "png",
        "sections": 0, "tables": 0, "images": 1,
    })
    material_stage["summary"] = f"已解析{len(inventory)}份来源材料，并纳入可追溯的经营看板视觉证据。"
    if appendix_slide_number is not None:
        storyboard_stage = next((item for item in stages if item.get("stageId") == "storyboard"), None)
        pages = storyboard_stage.get("result", {}).get("pages") if isinstance(storyboard_stage, dict) else None
        if not isinstance(pages, list):
            raise RuntimeError("visual black box fixture is missing storyboard pages")
        pages.append({
            "pageId": "visual-evidence-appendix",
            "order": appendix_slide_number,
            "pageRole": "appendix",
            "primaryClaim": "经营数据视觉证据",
            "readerTakeaway": "收入、预算与目标完成率可回到原始经营看板交叉核验。",
            "readerAction": "按需复核来源视觉证据",
            "evidenceRefs": ["headline-metric", "completion-rate"],
            "dominantVisual": "原始经营看板",
            "supportingElements": ["来源与口径说明"],
            "compositionIntent": "独立附录页承载来源视觉，不挤压正文结论与行动。",
            "hierarchy": ["conclusion", "evidence", "source"],
            "density": "balanced",
            "mandatoryContent": ["经营数据视觉证据"],
            "optionalContent": [],
            "excludedContent": ["装饰性图片"],
        })

    fixture_project = work_dir / "visual-fixture-project.json"
    fixture_project.write_text(json.dumps(project, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    project_path = rebuild_fixture_checkpoint_chain(skill_root, fixture_project, work_dir)
    return project_path, asset_id, scenario


def exercise_visual_library(officepdf: Path, project_path: Path, asset_id: str, work_dir: Path) -> dict[str, object]:
    library_dir = work_dir / "enterprise-visual-library"
    promote = run_json([
        str(officepdf), "visual-library-promote", str(project_path), "--asset", asset_id,
        "--scope", "business-review", "--confirmed-by-user", "--library-dir", str(library_dir),
    ], work_dir)
    listing = run_json([str(officepdf), "visual-library-list", "--library-dir", str(library_dir)], work_dir)
    if listing.get("count") != 1:
        raise RuntimeError("promoted enterprise visual was not listed from the persistent library")

    intake = json.loads(project_path.read_text(encoding="utf-8"))
    source_asset = next((item for item in intake.get("visualAssets", []) if item.get("assetId") == asset_id), None)
    if not isinstance(source_asset, dict):
        raise RuntimeError("visual library probe could not resolve its source asset")
    intake["projectId"] = "business-review-next-intake"
    intake["revision"] = "intake-1"
    intake["goal"]["projectPhase"] = "intake"
    for key in ("contentVisualEngineVersion", "adaptiveCompositionVersion", "visualAssetEngineVersion"):
        intake["goal"].pop(key, None)
    intake.pop("contentVisualPlan", None)
    intake["visualAssets"] = []
    intake["sources"] = [item for item in intake["sources"] if item.get("sourceId") != "business-visual"]
    intake["materialBundle"]["items"] = [item for item in intake["materialBundle"]["items"] if item.get("sourceRef") != "business-visual"]
    intake_path = work_dir / "next-intake.json"
    intake_path.write_text(json.dumps(intake, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    attached_path = work_dir / "next-intake-attached.json"
    attach = run_json([
        str(officepdf), "visual-library-attach", str(intake_path), "--asset", asset_id,
        "--out", str(attached_path), "--library-dir", str(library_dir),
    ], work_dir)
    attached = json.loads(attached_path.read_text(encoding="utf-8"))
    attached_assets = attached.get("visualAssets", [])
    if len(attached_assets) != 1 or attached_assets[0].get("assetId") != asset_id:
        raise RuntimeError("persistent enterprise visual was not attached to the next intake project")
    attached_blob = work_dir / attached_assets[0]["path"]
    if not attached_blob.is_file() or sha256(attached_blob) != attached_assets[0]["sha256"]:
        raise RuntimeError("attached enterprise visual failed local hash verification")
    if len(attached_assets[0].get("variants", [])) != len(source_asset.get("variants", [])):
        raise RuntimeError("persistent enterprise visual library lost processed variants")
    for variant in attached_assets[0].get("variants", []):
        variant_path = work_dir / variant["path"]
        if not variant_path.is_file() or sha256(variant_path) != variant["sha256"]:
            raise RuntimeError(f"attached enterprise visual variant failed hash verification: {variant}")
    return {"promote": promote, "list": listing, "attach": attach, "attachedProject": str(attached_path)}


def exercise_visual_intake(
    skill_root: Path,
    scenario: Path,
    officepdf: Path,
    officecli: Path,
    markitdown_skill: Path,
    work_dir: Path,
) -> dict[str, object]:
    materials = work_dir / "visual-intake-materials"
    materials.mkdir()
    source = scenario / "previews" / "dashboard.png"
    local_image = materials / "经营看板.png"
    second_image = materials / "管理层汇报.png"
    shutil.copy2(source, local_image)
    shutil.copy2(source, second_image)
    encoded = base64.b64encode(source.read_bytes()).decode("ascii")
    webpage = materials / "案例网页.html"
    webpage.write_text(
        "<!doctype html><html><body><h1>经营复盘案例</h1>"
        "<p>这是管理层需要确认的经营数据证据。</p>"
        "<figure><img src='经营看板.png' alt='本月经营看板'><figcaption>图 1 本月经营看板</figcaption></figure>"
        f"<figure><img src='data:image/png;base64,{encoded}' alt='管理层汇报'><figcaption>图 2 管理层汇报</figcaption></figure>"
        "<p>两张图片分别支持经营结果和管理层行动结论。</p></body></html>",
        encoding="utf-8",
    )
    raw_pdf = materials / "图像材料.pdf"
    captioned_pdf = materials / "带图注材料.pdf"
    run_json([str(officepdf), "images-to-pdf", str(local_image), str(second_image), "--out", str(raw_pdf)], work_dir)
    run_json([
        str(officepdf), "header-footer", str(raw_pdf), "--out", str(captioned_pdf),
        "--footer", "图 1 经营看板；图 2 管理层汇报",
    ], work_dir)

    intake_dir = work_dir / "visual-intake"
    receipt = run_json([
        sys.executable,
        str(skill_root / "scripts" / "prepare-materials.py"),
        "--output-dir", str(intake_dir),
        "--officepdf", str(officepdf),
        "--officecli", str(officecli),
        "--markitdown-skill", str(markitdown_skill),
        "--allow-current-parser-version",
        str(webpage), str(captioned_pdf),
    ], work_dir)
    project_path = Path(str(receipt.get("project", "")))
    if not project_path.is_file():
        raise RuntimeError(f"visual intake did not create an OfficeProject: {receipt}")
    project = json.loads(project_path.read_text(encoding="utf-8"))
    planning_request = intake_dir / "safe-planning-request.json"
    run_json([
        sys.executable, str(skill_root / "scripts" / "build-smart-delivery-request.py"),
        "--project", str(project_path), "--out", str(planning_request), "--model", "auto",
    ], work_dir)
    planning_body = planning_request.read_text(encoding="utf-8")
    if "base64," in planning_body or "file:///" in planning_body or str(work_dir).replace("\\", "\\\\") in planning_body:
        raise RuntimeError("safe visual planning request leaked image bytes or a local path")
    assets = [item for item in project.get("visualAssets", []) if isinstance(item, dict)]
    if not assets:
        raise RuntimeError("visual intake did not create local visual assets")
    occurrences = [
        occurrence
        for asset in assets
        for occurrence in asset.get("occurrences", [])
        if isinstance(occurrence, dict)
    ]
    webpage_occurrences = [item for item in occurrences if item.get("element") == "img"]
    embedded_occurrences = [item for item in occurrences if item.get("element") == "embedded-image"]
    rendered_occurrences = [item for item in occurrences if item.get("element") == "rendered-page"]
    if len(webpage_occurrences) < 2 or any(not item.get("caption") or not item.get("nearbyText") for item in webpage_occurrences):
        raise RuntimeError(f"webpage images lack caption and nearby-text evidence: {webpage_occurrences}")
    if len(embedded_occurrences) < 2 or {int(item.get("page", 0)) for item in embedded_occurrences} != {1, 2}:
        raise RuntimeError(f"PDF embedded images lack exact page evidence: {embedded_occurrences}")
    if any(not item.get("caption") or not item.get("nearbyText") for item in embedded_occurrences):
        raise RuntimeError(f"PDF embedded images lack page-local caption/context: {embedded_occurrences}")
    if {int(item.get("page", 0)) for item in rendered_occurrences} != {1, 2}:
        raise RuntimeError(f"PDF did not retain every rendered page as visual evidence: {rendered_occurrences}")
    processed = [asset for asset in assets if asset.get("mediaKind") in {"raster", "rendered_page"}]
    if not processed or any(not asset.get("quality") or len(asset.get("variants", [])) < 3 for asset in processed):
        raise RuntimeError("visual intake did not produce quality diagnostics and layout variants for every raster")
    library_probe = exercise_visual_library(officepdf, project_path, str(processed[0]["assetId"]), intake_dir)
    return {
        "receipt": receipt,
        "project": str(project_path),
        "safePlanningRequest": str(planning_request),
        "assetCount": len(assets),
        "webImageCount": len(webpage_occurrences),
        "pdfEmbeddedImageCount": len(embedded_occurrences),
        "pdfRenderedPageCount": len(rendered_occurrences),
        "variantCount": sum(len(asset.get("variants", [])) for asset in processed),
        "libraryProbe": library_probe,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--officepdf", required=True, type=Path)
    parser.add_argument("--officecli", required=True, type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--browser", type=Path)
    parser.add_argument("--markitdown-skill", type=Path)
    parser.add_argument(
        "--expected-outcome", choices=("deliverable", "quality-block"), default="deliverable",
        help="Assert either a fully accepted delivery or an intentional quality-gate block.",
    )
    args = parser.parse_args()

    skill_root = Path(__file__).resolve().parents[1]
    markitdown_skill = (args.markitdown_skill or (skill_root.parent / "markitdown")).resolve()
    work_dir = args.work_dir.resolve()
    emit_progress("fixture-staging", "正在恢复签名样例并动态构造视觉附录", 0, 5)
    project_path, asset_id, scenario = stage_project(
        skill_root, work_dir, args.officepdf.resolve(), args.expected_outcome,
    )
    emit_progress("fixture-staging", "视觉测试项目及 checkpoint 哈希链已就绪", 1, 5)
    output_dir = work_dir / "delivery"
    render_dir = work_dir / "independent-render"
    base = [str(args.officepdf.resolve())]
    common = ["--officecli", str(args.officecli.resolve())]
    if args.browser:
        common.extend(["--browser", str(args.browser.resolve())])

    visual_intake = exercise_visual_intake(
        skill_root,
        scenario,
        args.officepdf.resolve(),
        args.officecli.resolve(),
        markitdown_skill,
        work_dir,
    )
    emit_progress("visual-intake", "网页、PDF 与嵌入图片摄取及变体处理已完成", 2, 5)
    visual_library = exercise_visual_library(args.officepdf.resolve(), project_path, asset_id, work_dir)
    emit_progress("visual-library", "视觉资产 promote、list 与跨项目 attach 已完成", 3, 5)
    validate = run_json(base + ["project-validate", str(project_path)], work_dir)
    emit_progress("office-production", "项目契约已通过，正在生成并渲染六份 Office/PDF 文件", 3, 5)
    execute_code, execute = run_json_with_status(
        base + ["project-execute", str(project_path), "--out-dir", str(output_dir)] + common,
        work_dir,
    )
    if args.expected_outcome == "quality-block":
        inspection = execute.get("inspection")
        issues = inspection.get("issues") if isinstance(inspection, dict) else None
        if execute_code == 0 or not isinstance(issues, list) or not issues:
            raise RuntimeError(f"black box expected a structured quality block but received: {execute}")
        refinement = inspection.get("refinement") if isinstance(inspection, dict) else None
        attempts = refinement.get("attempts") if isinstance(refinement, dict) else None
        candidates = {
            action.get("candidate")
            for attempt in attempts or []
            for action in (attempt.get("actions") or [])
            if isinstance(action, dict) and action.get("repair") == "relayout_visual"
        }
        expected_candidates = {"focused_crop", "full_width_evidence", "dedicated_appendix_area"}
        if candidates != expected_candidates:
            raise RuntimeError(f"quality block did not render and compare all deterministic visual candidates: {sorted(candidates)}")
        summary = {
            "ok": True,
            "expectedOutcome": "quality-block",
            "observedOutcome": "quality-block",
            "project": str(project_path),
            "validate": validate,
            "execute": execute,
            "visualIntake": visual_intake,
            "visualLibrary": visual_library,
            "artifacts": [],
        }
        summary_path = work_dir / "blackbox-summary.json"
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        emit_progress("quality-gate", "预期的视觉质量阻断及三种修复候选已验证", 5, 5)
        print(json.dumps({"ok": True, "summary": str(summary_path), "outcome": "quality-block"}, ensure_ascii=False))
        return 0
    if execute_code != 0:
        raise RuntimeError(f"visual composition black box execution failed: {execute}")
    check = run_json(base + ["project-check", str(project_path), "--out-dir", str(output_dir), "--render-dir", str(render_dir)] + common, work_dir)
    emit_progress("independent-validation", "六份文件已生成，独立读回与真实渲染已完成", 4, 5)
    if execute.get("deliveryStatus") != "deliverable" or check.get("deliveryStatus") != "deliverable" or check.get("passed") is not True:
        raise RuntimeError("visual composition black box did not reach deliverable status")
    inspection = check.get("inspection")
    visual_reuse = inspection.get("visualAssetReuse") if isinstance(inspection, dict) else None
    layout_readback = visual_reuse.get("layoutReadback") if isinstance(visual_reuse, dict) else None
    placements = layout_readback.get("placements") if isinstance(layout_readback, dict) else None
    if not isinstance(placements, list) or len(placements) != 2:
        raise RuntimeError("black box did not read back the expected Word and PowerPoint image placements")
    for placement in placements:
        render = placement.get("render") if isinstance(placement, dict) else None
        if (placement.get("hashVerified") is not True or placement.get("withinCanvas") is not True or
                placement.get("textOverlapRatio") != 0 or placement.get("focalOverlapRatio") != 0 or
                float(placement.get("aspectDeviationRatio", 1)) > 0.03 or not isinstance(render, dict) or
                render.get("matched") is not True or render.get("pageVerified") is not True or
                placement.get("variantId") != "on-light"):
            raise RuntimeError(f"black-box placement failed layout/hash/render acceptance: {placement}")

    expected = ["report.docx", "dashboard.xlsx", "presentation.pptx", "report.pdf", "dashboard.pdf", "presentation.pdf"]
    artifacts = []
    for name in expected:
        path = output_dir / name
        if not path.is_file() or path.stat().st_size == 0:
            raise RuntimeError(f"black-box output is missing: {path}")
        artifacts.append({"path": name, "sizeBytes": path.stat().st_size, "sha256": sha256(path)})

    summary = {
        "ok": True,
        "project": str(project_path),
        "validate": validate,
        "executeDeliveryStatus": execute.get("deliveryStatus"),
        "checkDeliveryStatus": check.get("deliveryStatus"),
        "layoutReadback": layout_readback,
        "visualIntake": visual_intake,
        "visualLibrary": visual_library,
        "artifacts": artifacts,
    }
    summary_path = work_dir / "blackbox-summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    emit_progress("blackbox-completed", "视觉资产复用、布局读回及原子交付已通过", 5, 5)
    print(json.dumps({"ok": True, "summary": str(summary_path), "outputDirectory": str(output_dir), "artifacts": len(artifacts)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
