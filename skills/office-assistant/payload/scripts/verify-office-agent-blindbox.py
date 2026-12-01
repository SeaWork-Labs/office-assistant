#!/usr/bin/env python3
"""Verify unfamiliar-material Agent-production evidence across three industries."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


STAGES = [
    "material_parse", "fact_editor", "business_editor", "decision_editor", "structure_editor",
    "expression_editor", "execution_editor", "professional_content", "narrative_script",
    "visual_direction", "storyboard",
]

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON object required: {path}")
    return value


def canonical_hash(value: Any) -> str:
    body = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(body).hexdigest()


def resolve(base: Path, value: str) -> Path:
    path = Path(value).expanduser()
    return (base / path).resolve() if not path.is_absolute() else path.resolve()


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_source_kit(manifest: dict[str, Any], base: Path) -> dict[str, Any]:
    cases = manifest.get("cases")
    if manifest.get("schemaVersion") != 1 or not isinstance(cases, list) or len(cases) < 3:
        raise ValueError("blind-test source manifest requires schemaVersion=1 and at least three cases")
    if manifest.get("fixtureReplay") is not False or manifest.get("prewrittenStageArtifacts") is not False:
        raise ValueError("blind-test source kit must explicitly forbid fixture replay and prewritten stages")
    modes = set(manifest.get("requiredModes") or [])
    if modes != {"auto", "review", "high-risk-review"}:
        raise ValueError("blind-test source kit must require auto, review, and high-risk-review")
    industries: set[str] = set()
    receipts = []
    for case in cases:
        case_id = str(case.get("caseId") or "").strip()
        industry = str(case.get("industry") or "").strip()
        materials = case.get("materials")
        if not case_id or not industry or not isinstance(materials, list) or len(materials) != 1:
            raise ValueError("each source-kit case requires caseId, industry, and exactly one public material")
        material = resolve(base, str(materials[0]))
        if not material.is_file():
            raise ValueError(f"{case_id}: public material is missing: {material}")
        actual_hash = file_hash(material)
        if actual_hash != str(case.get("materialSha256") or ""):
            raise ValueError(f"{case_id}: public material hash mismatch")
        normalized_industry = industry.casefold()
        if normalized_industry in industries:
            raise ValueError(f"{case_id}: duplicate blind-test industry")
        industries.add(normalized_industry)
        receipts.append({
            "caseId": case_id,
            "industry": industry,
            "material": str(material),
            "materialSha256": actual_hash,
            "readyForAgentCreatedRun": True,
        })
    return {
        "ok": True,
        "operation": "verify-office-agent-blindbox-source-kit",
        "caseCount": len(receipts),
        "industries": sorted(industries),
        "artifactSource": "agent-created",
        "cases": receipts,
    }


def verify_case(case: dict[str, Any], base: Path, officepdf: Path | None, officecli: Path | None) -> dict[str, Any]:
    case_id = str(case.get("caseId") or "").strip()
    industry = str(case.get("industry") or "").strip()
    if not case_id or not industry:
        raise ValueError("every blind-test case requires caseId and industry")
    project_path = resolve(base, str(case.get("project") or ""))
    work_dir = resolve(base, str(case.get("workDir") or ""))
    output_project_path = resolve(base, str(case.get("outputProject") or ""))
    project = read_json(project_path)
    if "agentProduction" in project:
        raise ValueError(f"{case_id}: unfamiliar input project must not contain prewritten agentProduction")
    session = read_json(work_dir / "production-session.json")
    output_project = read_json(output_project_path)
    if session.get("artifactSource") != "agent-created":
        raise ValueError(f"{case_id}: blind test must use artifactSource=agent-created")
    stages = session.get("stages")
    if not isinstance(stages, list) or [stage.get("stageId") for stage in stages] != STAGES:
        raise ValueError(f"{case_id}: runtime session does not contain the ordered 11-stage chain")
    started_at = datetime.fromisoformat(str(session["startedAt"]).replace("Z", "+00:00"))
    material_hash = str(session.get("sourceMaterialHash") or "")
    for stage in stages:
        if stage.get("sourceMaterialHash") != material_hash:
            raise ValueError(f"{case_id}/{stage.get('stageId')}: sourceMaterialHash mismatch")
        created_at = datetime.fromisoformat(str(stage.get("createdAt") or "").replace("Z", "+00:00"))
        if created_at < started_at:
            raise ValueError(f"{case_id}/{stage.get('stageId')}: stage predates its runtime session")
    provenance = output_project.get("agentProduction", {}).get("provenance", {})
    if provenance.get("artifactSource") != "agent-created" or provenance.get("sourceMaterialHash") != material_hash:
        raise ValueError(f"{case_id}: finalized provenance does not prove agent-created unfamiliar-material stages")
    check_receipt: dict[str, Any] | None = None
    delivery_dir = case.get("deliveryDirectory")
    if delivery_dir:
        if officepdf is None or officecli is None:
            raise ValueError("--officepdf and --officecli are required when blind cases include deliveryDirectory")
        render_dir = resolve(base, str(case.get("renderDirectory") or (work_dir / "blindbox-renders")))
        command = [str(officepdf), "project-check", str(output_project_path), "--out-dir", str(resolve(base, str(delivery_dir))), "--officecli", str(officecli), "--render-dir", str(render_dir)]
        completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        if completed.returncode != 0:
            raise ValueError(f"{case_id}: project-check failed: {(completed.stderr or completed.stdout).strip()}")
        check_receipt = json.loads(completed.stdout)
        if check_receipt.get("passed") is not True:
            raise ValueError(f"{case_id}: delivery did not pass independent black-box acceptance")
    return {
        "caseId": case_id,
        "industry": industry,
        "sourceMaterialHash": material_hash,
        "stageFingerprint": canonical_hash([stage.get("result") for stage in stages]),
        "checkpointChainSha256": session.get("checkpointChainSha256"),
        "deliveryChecked": check_receipt is not None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify three-industry Office Agent unfamiliar-material blind tests")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--manifest", help="Completed three-industry Agent run manifest")
    source.add_argument("--source-manifest", help="Public synthetic source-kit manifest to preflight before a new run")
    parser.add_argument("--officepdf")
    parser.add_argument("--officecli")
    args = parser.parse_args()
    manifest_path = Path(args.manifest or args.source_manifest).expanduser().resolve()
    manifest = read_json(manifest_path)
    if args.source_manifest:
        json.dump(verify_source_kit(manifest, manifest_path.parent), sys.stdout, ensure_ascii=False, separators=(",", ":"))
        sys.stdout.write("\n")
        return 0
    cases = manifest.get("cases")
    if manifest.get("schemaVersion") != 1 or not isinstance(cases, list) or len(cases) < 3:
        raise ValueError("blind-test manifest requires schemaVersion=1 and at least three cases")
    industries = {str(case.get("industry") or "").strip().casefold() for case in cases}
    if "" in industries or len(industries) < 3:
        raise ValueError("blind test requires at least three distinct industries")
    officepdf = Path(args.officepdf).expanduser().resolve() if args.officepdf else None
    officecli = Path(args.officecli).expanduser().resolve() if args.officecli else None
    receipts = [verify_case(case, manifest_path.parent, officepdf, officecli) for case in cases]
    source_hashes = {item["sourceMaterialHash"] for item in receipts}
    stage_fingerprints = {item["stageFingerprint"] for item in receipts}
    if len(source_hashes) != len(receipts):
        raise ValueError("blind-test cases reuse the same source-material hash")
    if len(stage_fingerprints) != len(receipts):
        raise ValueError("blind-test cases replay identical stage content across industries")
    json.dump({"ok": True, "operation": "verify-office-agent-blindbox", "caseCount": len(receipts), "industries": sorted(industries), "cases": receipts}, sys.stdout, ensure_ascii=False, separators=(",", ":"))
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, json.JSONDecodeError) as error:
        json.dump({"ok": False, "code": "blindbox.failed", "message": str(error)}, sys.stdout, ensure_ascii=False, separators=(",", ":"))
        sys.stdout.write("\n")
        raise SystemExit(1)
