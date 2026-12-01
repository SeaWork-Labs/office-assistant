#!/usr/bin/env python3
"""Build the privacy-minimized LLMRouter request from one local OfficeProject."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


SHA256 = re.compile(r"^[0-9a-f]{64}$")
TEXT_KINDS = {"text", "ocr", "web_content", "email_headers", "notes"}


def emit(value: dict[str, object]) -> None:
    print(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def selected(value: dict[str, object], names: tuple[str, ...]) -> dict[str, object]:
    return {name: value[name] for name in names if name in value}


def build_source(source: dict[str, object]) -> dict[str, object]:
    result = selected(source, (
        "sourceId", "sha256", "format", "title", "pageCount", "sheetCount", "slideCount",
        "sections", "tables", "role", "useAsBaseline",
    ))
    result.setdefault("sections", [])
    result.setdefault("tables", [])
    result.setdefault("useAsBaseline", False)
    return result


def build_brand(brand: dict[str, object], project_root: Path) -> dict[str, object]:
    result = selected(brand, ("themeId", "version", "profileSha256", "sourceRef", "evidence"))
    result.setdefault("evidence", [])
    profile_path = brand.get("profile")
    profile_sha256 = brand.get("profileSha256")
    if isinstance(profile_path, str) and profile_path.strip():
        candidate = Path(profile_path)
        if not candidate.is_absolute():
            candidate = (project_root / candidate).resolve()
        project_root_resolved = project_root.resolve()
        if not candidate.is_relative_to(project_root_resolved) or not candidate.is_file():
            raise ValueError("brand profile must be a file inside the OfficeProject directory")
        body = candidate.read_bytes()
        actual_hash = hashlib.sha256(body).hexdigest()
        if not isinstance(profile_sha256, str) or SHA256.fullmatch(profile_sha256) is None or actual_hash != profile_sha256:
            raise ValueError("brand profile integrity check failed")
        profile = json.loads(body.decode("utf-8"))
        if not isinstance(profile, dict):
            raise ValueError("brand profile must be an object")
        colors = profile.get("colors")
        fonts = profile.get("fonts")
        if not isinstance(colors, dict) or not isinstance(fonts, dict):
            raise ValueError("brand profile does not contain deterministic color and font tokens")
        required_colors = ("dk1", "lt1", "accent1", "accent2", "accent3")
        required_fonts = ("majorLatin", "majorEastAsia", "minorLatin", "minorEastAsia")
        if any(
            not isinstance(colors.get(name), str)
            or re.fullmatch(r"[0-9A-Fa-f]{6}", str(colors.get(name))) is None
            for name in required_colors
        ) or any(
            not isinstance(fonts.get(name), str) or not str(fonts.get(name)).strip()
            for name in required_fonts
        ):
            raise ValueError("brand profile color or font token is incomplete")
        chart_palette = []
        for name in ("accent1", "accent2", "accent3", "accent4", "accent5", "accent6"):
            value = colors.get(name)
            if isinstance(value, str) and re.fullmatch(r"[0-9A-Fa-f]{6}", value) and value not in chart_palette:
                chart_palette.append(value.upper())
        raw_type_scale = profile.get("typeScale", [])
        type_scale: list[str] = []
        if isinstance(raw_type_scale, list):
            for value in raw_type_scale:
                normalized = str(value).strip()
                if normalized and len(normalized) <= 32 and normalized not in type_scale:
                    type_scale.append(normalized)
                if len(type_scale) == 16:
                    break
        result["seed"] = {
            "schemaVersion": 1,
            "seedId": str(brand.get("themeId", "brand")),
            "sourceSha256": actual_hash,
            "dark": str(colors["dk1"]).upper(),
            "light": str(colors["lt1"]).upper(),
            "primary": str(colors["accent1"]).upper(),
            "secondary": str(colors["accent2"]).upper(),
            "accent": str(colors["accent3"]).upper(),
            "headingLatin": str(fonts["majorLatin"]),
            "headingEastAsia": str(fonts["majorEastAsia"]),
            "bodyLatin": str(fonts["minorLatin"]),
            "bodyEastAsia": str(fonts["minorEastAsia"]),
            "typeScale": type_scale,
            "chartPalette": chart_palette,
            "logoPresent": any(
                isinstance(asset, dict) and asset.get("role") == "logo"
                for asset in profile.get("assets", [])
            ),
        }
    return result


def build_template(template: dict[str, object]) -> dict[str, object]:
    return selected(template, ("templateId", "format", "sha256"))


def build_visual_asset(asset: dict[str, object]) -> dict[str, object]:
    result = selected(asset, (
        "assetId", "sourceRef", "sha256", "normalizedSha256", "mediaKind", "role", "assetClass",
        "approvalStatus", "sourceLocator", "occurrences", "pixelWidth", "pixelHeight", "orientation",
        "normalizedPixelWidth", "normalizedPixelHeight", "background", "subject", "focalPoint",
        "textSafeRegions", "operations", "quality", "preferredOnLight", "preferredOnDark",
    ))
    variants = asset.get("variants", [])
    if isinstance(variants, list):
        result["variants"] = [
            selected(variant, (
                "variantId", "sha256", "purpose", "aspectRatio", "background",
                "pixelWidth", "pixelHeight", "operations",
            ))
            for variant in variants
            if isinstance(variant, dict)
        ]
    return result


def build_enterprise_memory(project: dict[str, object], project_root: Path) -> dict[str, object] | None:
    binding = project.get("enterpriseMemory")
    if not isinstance(binding, dict):
        return None
    definition = binding
    definition_path = binding.get("definition")
    if isinstance(definition_path, str) and definition_path.strip():
        candidate = Path(definition_path)
        if not candidate.is_absolute():
            candidate = (project_root / candidate).resolve()
        if not candidate.is_file():
            raise ValueError("enterprise memory definition is unavailable")
        body = candidate.read_bytes()
        expected_hash = str(binding.get("sha256", ""))
        actual_hash = hashlib.sha256(body).hexdigest()
        if SHA256.fullmatch(expected_hash) is None or actual_hash != expected_hash:
            raise ValueError("enterprise memory definition integrity check failed")
        loaded = json.loads(body.decode("utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError("enterprise memory definition must be an object")
        definition = loaded
    source_refs = binding.get("sourceRefs", definition.get("sourceRefs", []))
    if not isinstance(source_refs, list) or not all(isinstance(item, str) and item.strip() for item in source_refs):
        raise ValueError("enterprise memory sourceRefs must be a non-empty string array")
    selected_sources = set(source_refs)

    def task_items(name: str) -> list[dict[str, object]]:
        values = definition.get(name, [])
        if not isinstance(values, list):
            raise ValueError(f"enterprise memory {name} must be an array")
        return [
            item for item in values
            if isinstance(item, dict) and item.get("sourceRef") in selected_sources
        ]

    result: dict[str, object] = {
        "schemaVersion": definition.get("schemaVersion", binding.get("schemaVersion", 1)),
        "memoryId": definition.get("memoryId", binding.get("memoryId")),
        "version": definition.get("version", binding.get("version")),
        "sha256": binding.get("sha256"),
        "sourceRefs": source_refs,
        "terminology": [selected(item, ("term", "preferred", "aliases", "sourceRef")) for item in task_items("terminology")],
        "organizationFacts": [selected(item, ("memoryFactId", "key", "value", "unit", "sourceRef", "authority", "confidence")) for item in task_items("organizationFacts")],
        "requiredStatements": [selected(item, ("statementId", "text", "scope", "sourceRef")) for item in task_items("requiredStatements")],
        "approvedPreferences": [selected(item, ("preferenceId", "key", "value", "scope", "sourceRef", "authority")) for item in task_items("approvedPreferences")],
        "approvedVisualAssets": [selected(item, ("assetId", "role", "scope", "sourceRef", "authority")) for item in task_items("approvedVisualAssets")],
        "visualPreferences": [selected(item, ("preferenceId", "kind", "value", "scope", "sourceRef", "authority")) for item in task_items("visualPreferences")],
        "approvedCompositions": [selected(item, ("compositionId", "contentRole", "description", "assetRefs", "scope", "sourceRef", "authority")) for item in task_items("approvedCompositions")],
    }
    return result


def validate_material_summaries(project: dict[str, object]) -> None:
    sources = {
        str(source.get("sourceId")): source
        for source in project.get("sources", [])
        if isinstance(source, dict)
    }
    bundle = project.get("materialBundle")
    if not isinstance(bundle, dict):
        return
    for item in bundle.get("items", []):
        if not isinstance(item, dict):
            raise ValueError("materialBundle item must be an object")
        source_ref = str(item.get("sourceRef", ""))
        source = sources.get(source_ref)
        if source is None:
            raise ValueError(f"materialBundle source is missing: {source_ref}")
        kinds = set(item.get("extractedKinds", [])) if isinstance(item.get("extractedKinds"), list) else set()
        sections = source.get("sections", []) if isinstance(source.get("sections"), list) else []
        tables = source.get("tables", []) if isinstance(source.get("tables"), list) else []
        if kinds.intersection(TEXT_KINDS) and not sections:
            raise ValueError(f"material {source_ref} claims readable text without a source summary")
        if "table" in kinds and not tables:
            raise ValueError(f"material {source_ref} claims a table without a table summary")


def validate_visual_assets(project: dict[str, object], project_root: Path) -> None:
    assets = project.get("visualAssets", [])
    if not isinstance(assets, list):
        raise ValueError("visualAssets must be an array")
    if not assets:
        return
    goal = project.get("goal", {})
    if not isinstance(goal, dict) or goal.get("visualAssetEngineVersion") != 1:
        raise ValueError("visualAssets require visualAssetEngineVersion 1")
    if goal.get("projectPhase", "delivery") == "delivery" and goal.get("contentVisualEngineVersion") != 1:
        raise ValueError("delivery visualAssets require contentVisualEngineVersion 1")
    source_ids = {
        str(source.get("sourceId"))
        for source in project.get("sources", [])
        if isinstance(source, dict)
    }
    seen_ids: set[str] = set()
    seen_hashes: set[str] = set()
    project_root_resolved = project_root.resolve()
    for asset in assets:
        if not isinstance(asset, dict):
            raise ValueError("visualAssets entries must be objects")
        asset_id = str(asset.get("assetId", ""))
        digest = str(asset.get("sha256", ""))
        if not asset_id or asset_id in seen_ids or SHA256.fullmatch(digest) is None or digest in seen_hashes:
            raise ValueError("visualAssets must have unique stable ids and content hashes")
        if str(asset.get("sourceRef", "")) not in source_ids:
            raise ValueError(f"visual asset {asset_id} references an unknown source")
        occurrences = asset.get("occurrences", [])
        if not isinstance(occurrences, list):
            raise ValueError(f"visual asset {asset_id} occurrences must be an array")
        occurrence_keys: set[tuple[str, str]] = set()
        for occurrence in occurrences:
            if not isinstance(occurrence, dict):
                raise ValueError(f"visual asset {asset_id} has an invalid occurrence")
            key = (str(occurrence.get("sourceRef", "")), str(occurrence.get("sourceLocator", "")))
            if key[0] not in source_ids or not key[1] or key in occurrence_keys:
                raise ValueError(f"visual asset {asset_id} has an invalid or duplicate occurrence")
            occurrence_keys.add(key)
        canonical = (str(asset.get("sourceRef", "")), str(asset.get("sourceLocator", "")))
        if occurrences and canonical not in occurrence_keys:
            raise ValueError(f"visual asset {asset_id} occurrences omit the canonical location")
        path = asset.get("path")
        if not isinstance(path, str) or not path.strip():
            raise ValueError(f"visual asset {asset_id} has no local source path")
        candidate = Path(path)
        if not candidate.is_absolute():
            candidate = (project_root / candidate).resolve()
        if not candidate.is_relative_to(project_root_resolved) or not candidate.is_file():
            raise ValueError(f"visual asset {asset_id} must be a file inside the OfficeProject directory")
        if hashlib.sha256(candidate.read_bytes()).hexdigest() != digest:
            raise ValueError(f"visual asset {asset_id} failed integrity verification")
        normalized_path = asset.get("normalizedPath")
        normalized_hash = asset.get("normalizedSha256")
        if (normalized_path is None) != (normalized_hash is None):
            raise ValueError(f"visual asset {asset_id} normalized path and hash must be supplied together")
        if isinstance(normalized_path, str):
            normalized = Path(normalized_path)
            if not normalized.is_absolute():
                normalized = (project_root / normalized).resolve()
            if (
                not normalized.is_relative_to(project_root_resolved)
                or not normalized.is_file()
                or SHA256.fullmatch(str(normalized_hash)) is None
                or hashlib.sha256(normalized.read_bytes()).hexdigest() != normalized_hash
            ):
                raise ValueError(f"visual asset {asset_id} normalized copy failed integrity verification")
        variants = asset.get("variants", [])
        if not isinstance(variants, list):
            raise ValueError(f"visual asset {asset_id} variants must be an array")
        variant_ids: set[str] = set()
        for variant in variants:
            if not isinstance(variant, dict):
                raise ValueError(f"visual asset {asset_id} has an invalid variant")
            variant_id = str(variant.get("variantId", ""))
            variant_path = variant.get("path")
            variant_hash = str(variant.get("sha256", ""))
            if not variant_id or variant_id in variant_ids or not isinstance(variant_path, str) or SHA256.fullmatch(variant_hash) is None:
                raise ValueError(f"visual asset {asset_id} has an invalid or duplicate variant")
            candidate_variant = Path(variant_path)
            if not candidate_variant.is_absolute():
                candidate_variant = (project_root / candidate_variant).resolve()
            if (
                not candidate_variant.is_relative_to(project_root_resolved)
                or not candidate_variant.is_file()
                or hashlib.sha256(candidate_variant.read_bytes()).hexdigest() != variant_hash
            ):
                raise ValueError(f"visual asset {asset_id} variant {variant_id} failed integrity verification")
            variant_ids.add(variant_id)
        for preferred_key in ("preferredOnLight", "preferredOnDark"):
            preferred = asset.get(preferred_key)
            if preferred is not None and preferred not in variant_ids:
                raise ValueError(f"visual asset {asset_id} {preferred_key} references an unavailable variant")
        seen_ids.add(asset_id)
        seen_hashes.add(digest)


def build_request(project: dict[str, object], project_root: Path, model: str, max_output_tokens: int) -> dict[str, object]:
    validate_material_summaries(project)
    validate_visual_assets(project, project_root)
    goal = project.get("goal")
    brand = project.get("brand")
    if not isinstance(goal, dict) or not isinstance(brand, dict):
        raise ValueError("OfficeProject goal and brand are required")
    if goal.get("agentProductionVersion") == 1:
        production = project.get("agentProduction")
        provenance = production.get("provenance") if isinstance(production, dict) else None
        if not isinstance(provenance, dict) or provenance.get("creationMode") != "runtime_generated":
            raise ValueError("Agent production v1 must be created stage-by-stage with scripts/agent-production.py before smart-delivery planning")
    summary: dict[str, object] = {
        "projectId": project.get("projectId"),
        "title": project.get("title"),
        "locale": project.get("locale"),
        "revision": project.get("revision"),
        "goal": selected(goal, (
            "instruction", "targetFormats", "projectPhase", "needsCrossFileConsistency",
            "consolidateSources", "preserveBrand", "forceSmartDelivery", "deliveryScenario",
            "modifyExisting", "diagramSpecVersion", "diagramPolicy", "nativeSmartArt",
            "qualityEngineVersion", "livingDocumentVersion", "enterpriseMemoryVersion",
            "materialBundleVersion", "contentVisualEngineVersion", "adaptiveCompositionVersion", "visualAssetEngineVersion",
            "agentProductionVersion", "agentReviewMode",
        )),
        "sources": [build_source(source) for source in project.get("sources", []) if isinstance(source, dict)],
        "facts": project.get("facts", []),
        "visualAssets": [build_visual_asset(asset) for asset in project.get("visualAssets", []) if isinstance(asset, dict)],
        "brand": build_brand(brand, project_root),
        "templates": [build_template(template) for template in project.get("templates", []) if isinstance(template, dict)],
        "recordCount": len(project.get("records", [])) if isinstance(project.get("records"), list) else int(project.get("recordCount", 0) or 0),
    }
    for name in ("materialBundle", "communicationIntent", "agentProduction", "previousRevision"):
        if name in project:
            summary[name] = project[name]
    enterprise_memory = build_enterprise_memory(project, project_root)
    if enterprise_memory is not None:
        summary["enterpriseMemory"] = enterprise_memory
    request = {
        "schemaVersion": 1,
        "model": model,
        "project": summary,
        "privacy": {"summarySchemaVersion": 1, "rawFilesUploaded": False},
        "maxOutputTokens": max_output_tokens,
    }
    encoded = json.dumps(request, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) > 256 * 1024:
        raise ValueError("structured Office summary exceeds 256 KiB")
    serialized = json.dumps(request, ensure_ascii=False)
    for forbidden in ('"path"', '"markdownPath"', '"definition"'):
        if forbidden in serialized:
            raise ValueError(f"privacy-minimized request still contains {forbidden}")
    for source in summary["sources"]:
        if not isinstance(source.get("sha256"), str) or SHA256.fullmatch(source["sha256"]) is None:
            raise ValueError(f"source has invalid sha256: {source.get('sourceId', '')}")
    return request


def main() -> int:
    parser = argparse.ArgumentParser(description="从本地 OfficeProject 生成不含文件路径和原文的智能交付请求。")
    parser.add_argument("--project", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--model", default="auto")
    parser.add_argument("--max-output-tokens", type=int, default=16_384)
    args = parser.parse_args()
    project_path = Path(args.project).expanduser().resolve()
    output_path = Path(args.out).expanduser().resolve()
    if not project_path.is_file() or output_path.exists():
        emit({"ok": False, "code": "request.input_invalid", "userMessage": "项目不存在或输出文件已经存在。"})
        return 2
    if not 512 <= args.max_output_tokens <= 16_384:
        emit({"ok": False, "code": "request.token_limit_invalid", "userMessage": "max-output-tokens 必须在 512–16384 之间。"})
        return 2
    try:
        project = json.loads(project_path.read_text(encoding="utf-8"))
        if not isinstance(project, dict):
            raise ValueError("OfficeProject must be an object")
        request = build_request(project, project_path.parent, args.model, args.max_output_tokens)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(request, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, json.JSONDecodeError) as error:
        emit({"ok": False, "code": "request.build_failed", "userMessage": str(error)})
        return 1
    emit({
        "ok": True,
        "operation": "build-smart-delivery-request",
        "request": str(output_path),
        "sourceCount": len(request["project"]["sources"]),
        "factCount": len(request["project"]["facts"]),
        "rawFilesUploaded": False,
    })
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
