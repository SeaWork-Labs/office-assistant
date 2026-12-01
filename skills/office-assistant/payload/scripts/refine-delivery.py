#!/usr/bin/env python3
"""Render, evaluate and atomically select an Office delivery candidate."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


ALLOWED_REPAIRS = {
    "reflow_text", "split_overflow", "fit_table", "relayout_chart", "contrast_theme", "move_appendix",
}


def emit(value: dict[str, object]) -> None:
    print(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def parse_receipt(output: str) -> dict[str, object] | None:
    for line in reversed(output.splitlines()):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return None


def score_receipt(receipt: dict[str, object]) -> int:
    score = 0
    if receipt.get("deliveryStatus") == "deliverable":
        score += 50
    elif receipt.get("deliveryStatus") == "needs_confirmation":
        score += 20
    inspection = receipt.get("inspection")
    evidence = inspection if isinstance(inspection, dict) else receipt
    quality = evidence.get("quality")
    if isinstance(quality, dict):
        dimensions = quality.get("dimensions")
        if isinstance(dimensions, dict):
            for value in dimensions.values():
                if isinstance(value, dict):
                    score += {"passed": 10, "needs_confirmation": 3, "failed": -20}.get(str(value.get("status")), 0)
        reviews = quality.get("blockingHumanReviewPoints")
        if isinstance(reviews, list):
            score -= 5 * len(reviews)
    issues = evidence.get("issues")
    if isinstance(issues, list):
        score -= 10 * len(issues)
    return score


def failure_issues(receipt: dict[str, object] | None, output: str) -> list[str]:
    if receipt is None:
        return [output.strip()[-1000:] or "execution.failed"]
    findings: list[str] = []
    inspection = receipt.get("inspection")
    for container in (inspection, receipt):
        if not isinstance(container, dict):
            continue
        issues = container.get("issues")
        if isinstance(issues, list):
            for issue in issues:
                if isinstance(issue, dict):
                    code = str(issue.get("code", "")).strip()
                    message = str(issue.get("message", "")).strip()
                    findings.append(": ".join(value for value in (code, message) if value))
                elif str(issue).strip():
                    findings.append(str(issue).strip())
        quality = container.get("quality")
        dimensions = quality.get("dimensions") if isinstance(quality, dict) else None
        if isinstance(dimensions, dict):
            for name, value in dimensions.items():
                if isinstance(value, dict) and value.get("status") == "failed":
                    findings.append(f"quality.{name}.failed")
    message = str(receipt.get("message", "")).strip()
    if message:
        findings.append(message)
    return list(dict.fromkeys(item for item in findings if item))[:20] or ["execution.failed"]


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def directory_manifest(root: Path) -> dict[str, str]:
    manifest: dict[str, str] = {}
    for item in sorted(root.rglob("*")):
        if item.is_symlink():
            raise ValueError(f"candidate output contains a symbolic link: {item.relative_to(root)}")
        if item.is_file():
            manifest[item.relative_to(root).as_posix()] = file_sha256(item)
    return manifest


def commit_directory_atomically(source: Path, target: Path) -> None:
    staging = Path(tempfile.mkdtemp(prefix=f".{target.name}.stage-", dir=target.parent))
    try:
        shutil.copytree(source, staging, dirs_exist_ok=True)
        if directory_manifest(source) != directory_manifest(staging):
            raise OSError("staged delivery integrity verification failed")
        os.replace(staging, target)
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="对最多三个 Office 交付候选执行真实渲染、评价与原子选择。")
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--officepdf", required=True)
    parser.add_argument("--officecli", required=True)
    parser.add_argument("--browser")
    args = parser.parse_args()

    manifest_path = Path(args.manifest).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    officepdf = Path(args.officepdf).expanduser().resolve()
    officecli = Path(args.officecli).expanduser().resolve()
    if output_dir.exists():
        emit({"ok": False, "code": "output.exists", "userMessage": "最终交付目录已经存在。"})
        return 2
    if not manifest_path.is_file() or not officepdf.is_file() or not officecli.is_file():
        emit({"ok": False, "code": "input.unavailable", "userMessage": "候选清单或运行组件不可用。"})
        return 2
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        emit({"ok": False, "code": "manifest.invalid", "userMessage": str(error)})
        return 2
    candidates = manifest.get("candidates") if isinstance(manifest, dict) else None
    if manifest.get("schemaVersion") != 1 or not isinstance(candidates, list) or not 1 <= len(candidates) <= 3:
        emit({"ok": False, "code": "manifest.invalid", "userMessage": "候选清单必须包含 1–3 个版本 1 候选。"})
        return 2

    parent = output_dir.parent
    parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".office-refine-", dir=parent))
    evaluations: list[dict[str, object]] = []
    accepted: list[tuple[int, int, Path, dict[str, object]]] = []
    candidate_hashes: set[str] = set()
    try:
        for index, candidate in enumerate(candidates):
            if not isinstance(candidate, dict):
                emit({"ok": False, "code": "manifest.invalid", "userMessage": "候选定义必须是对象。"})
                return 2
            candidate_id = str(candidate.get("candidateId", ""))
            repairs = candidate.get("repairActions", [])
            if re.fullmatch(r"[a-z][a-z0-9._-]{0,63}", candidate_id) is None or not isinstance(repairs, list) or any(item not in ALLOWED_REPAIRS for item in repairs):
                emit({"ok": False, "code": "manifest.invalid", "userMessage": f"候选 {candidate_id or index + 1} 的身份或修正动作无效。"})
                return 2
            project = Path(str(candidate.get("project", "")))
            if not project.is_absolute():
                project = (manifest_path.parent / project).resolve()
            if not project.is_file():
                evaluations.append({"candidateId": candidate_id, "accepted": False, "score": None, "issues": ["project.unavailable"]})
                continue
            project_hash = file_sha256(project)
            if project_hash in candidate_hashes:
                emit({"ok": False, "code": "manifest.duplicate_candidate", "userMessage": f"候选 {candidate_id} 与已有候选内容相同。"})
                return 2
            candidate_hashes.add(project_hash)
            if index > 0 and not repairs:
                emit({"ok": False, "code": "manifest.repair_provenance_required", "userMessage": f"候选 {candidate_id} 必须声明相对上一候选的确定性修正。"})
                return 2
            candidate_output = temporary / candidate_id
            execute_command = [
                str(officepdf), "project-execute", str(project), "--out-dir", str(candidate_output),
                "--officecli", str(officecli),
            ]
            if args.browser:
                execute_command.extend(("--browser", str(Path(args.browser).expanduser().resolve())))
            child_environment = {
                **os.environ,
                "OFFICECLI_NO_FINGERPRINT": "1",
                "OFFICECLI_RESIDENT_IDLE_SECONDS": "1",
            }
            executed = subprocess.run(execute_command, text=True, encoding="utf-8", errors="replace", capture_output=True, check=False, env=child_environment)
            execute_receipt = parse_receipt(executed.stdout)
            execute_passed = (
                executed.returncode == 0
                and execute_receipt is not None
                and execute_receipt.get("ok") is True
                and execute_receipt.get("committed") is True
                and execute_receipt.get("passed") is True
                and execute_receipt.get("deliveryStatus") == "deliverable"
            )
            if not execute_passed:
                evaluations.append({
                    "candidateId": candidate_id, "accepted": False, "score": None,
                    "repairActions": repairs, "projectSha256": project_hash,
                    "stage": "project-execute", "issues": failure_issues(execute_receipt, executed.stderr or executed.stdout),
                })
                continue
            render_dir = temporary / f"{candidate_id}-independent-render"
            check_command = [
                str(officepdf), "project-check", str(project), "--out-dir", str(candidate_output),
                "--officecli", str(officecli), "--render-dir", str(render_dir),
            ]
            if args.browser:
                check_command.extend(("--browser", str(Path(args.browser).expanduser().resolve())))
            checked = subprocess.run(check_command, text=True, encoding="utf-8", errors="replace", capture_output=True, check=False, env=child_environment)
            check_receipt = parse_receipt(checked.stdout)
            check_passed = (
                checked.returncode == 0
                and check_receipt is not None
                and check_receipt.get("ok") is True
                and check_receipt.get("verified") is True
                and check_receipt.get("passed") is True
                and check_receipt.get("deliveryStatus") == "deliverable"
            )
            if not check_passed:
                evaluations.append({
                    "candidateId": candidate_id, "accepted": False, "score": None,
                    "repairActions": repairs, "projectSha256": project_hash,
                    "stage": "project-check", "issues": failure_issues(check_receipt, checked.stderr or checked.stdout),
                })
                continue
            score = score_receipt(check_receipt)
            accepted.append((score, -index, candidate_output, check_receipt))
            evaluations.append({
                "candidateId": candidate_id, "accepted": True, "score": score,
                "repairActions": repairs, "projectSha256": project_hash,
                "deliveryStatus": check_receipt.get("deliveryStatus"), "independentlyVerified": True,
            })
        if not accepted:
            emit({"ok": False, "code": "refinement.no_accepted_candidate", "evaluations": evaluations, "userMessage": "所有候选都未通过真实渲染与交付验收，未生成伪成功结果。"})
            return 1
        score, neg_index, selected_dir, receipt = max(accepted, key=lambda item: (item[0], item[1]))
        selected = candidates[-neg_index]
        commit_directory_atomically(selected_dir, output_dir)
        emit({
            "ok": True,
            "operation": "refine-delivery",
            "selectedCandidate": selected["candidateId"],
            "score": score,
            "output": str(output_dir),
            "evaluations": evaluations,
            "deliveryStatus": receipt.get("deliveryStatus"),
            "userMessage": "已选择通过真实渲染、事实、表达和可编辑性验收的最高分候选。",
        })
        return 0
    finally:
        shutil.rmtree(temporary, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
