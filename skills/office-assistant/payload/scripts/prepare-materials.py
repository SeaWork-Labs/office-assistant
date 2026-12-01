#!/usr/bin/env python3
"""Route complex local materials through the installed parser into one OfficeProject."""

from __future__ import annotations

import argparse
import base64
import binascii
import csv
import hashlib
from html.parser import HTMLParser
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urljoin, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


COMPLEX_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp",
    ".eml", ".msg", ".epub", ".zip", ".html", ".htm", ".doc", ".xls", ".ppt",
    ".wav", ".mp3", ".m4a", ".flac", ".ogg", ".mp4", ".mov",
}
DIRECT_SUFFIXES = {".docx", ".xlsx", ".pptx", ".csv", ".json", ".txt", ".md", ".tsv"}
PDF_SUFFIXES = {".pdf"}
OFFICE_SUFFIXES = {".docx", ".xlsx", ".pptx"}
SPREADSHEET_SUFFIXES = {".xlsx", ".xls", ".csv", ".tsv"}
TEXT_SUFFIXES = {".txt", ".md", ".json", ".csv", ".tsv"}
RASTER_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp"}
VECTOR_SUFFIXES = {".svg", ".emf", ".wmf"}
WEB_IMAGE_LIMIT = 48
WEB_IMAGE_BYTES_LIMIT = 64 * 1024 * 1024
WEB_IMAGE_ITEM_BYTES_LIMIT = 12 * 1024 * 1024


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, file_pointer, code, message, headers, new_url):  # type: ignore[no-untyped-def]
        return None


class WebVisualParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.text = ""
        self.images: list[dict[str, object]] = []
        self.figure_stack: list[list[int]] = []
        self.caption_targets: list[int] = []
        self.caption_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lowered = tag.lower()
        if lowered == "figure":
            self.figure_stack.append([])
            return
        if lowered == "figcaption":
            self.caption_targets = list(self.figure_stack[-1]) if self.figure_stack else []
            self.caption_parts = []
            return
        if lowered != "img":
            return
        values = {key.lower(): value or "" for key, value in attrs}
        src = values.get("src", "").strip()
        if not src:
            return
        record: dict[str, object] = {
            "src": src,
            "alt": values.get("alt", "").strip(),
            "title": values.get("title", "").strip(),
            "position": len(self.text),
            "element": "img",
        }
        self.images.append(record)
        if self.figure_stack:
            self.figure_stack[-1].append(len(self.images) - 1)

    def handle_endtag(self, tag: str) -> None:
        lowered = tag.lower()
        if lowered == "figcaption":
            caption = re.sub(r"\s+", " ", " ".join(self.caption_parts)).strip()[:300]
            for index in self.caption_targets:
                self.images[index]["caption"] = caption
            self.caption_targets = []
            self.caption_parts = []
        elif lowered == "figure" and self.figure_stack:
            self.figure_stack.pop()

    def handle_data(self, data: str) -> None:
        normalized = re.sub(r"\s+", " ", data).strip()
        if not normalized:
            return
        self.text += (" " if self.text else "") + normalized
        if self.caption_targets:
            self.caption_parts.append(normalized)

    def records(self) -> list[dict[str, object]]:
        for item in self.images:
            position = int(item.get("position", 0))
            start, end = max(0, position - 400), min(len(self.text), position + 800)
            item["nearbyText"] = self.text[start:end].strip()[:1200]
            if not item.get("caption"):
                item["caption"] = str(item.get("alt") or item.get("title") or "")[:300]
        return self.images


def ensure_public_web_url(value: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("网页图片地址必须是无凭据的公开 HTTP(S) URL")
    addresses = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    if not addresses:
        raise ValueError("网页图片域名无法解析")
    for address in addresses:
        host = address[4][0].split("%", 1)[0]
        if not ipaddress.ip_address(host).is_global:
            raise ValueError("网页图片地址解析到非公开网络")
    return value


def fetch_web_image(value: str, destination: Path) -> tuple[Path, int]:
    opener = build_opener(_NoRedirect())
    current = value
    for _ in range(5):
        ensure_public_web_url(current)
        request = Request(current, headers={"User-Agent": "OfficeAssistantVisualIntake/1.0", "Accept": "image/*"})
        try:
            response = opener.open(request, timeout=20)
        except HTTPError as error:
            if error.code in {301, 302, 303, 307, 308} and error.headers.get("Location"):
                current = urljoin(current, error.headers["Location"])
                continue
            raise ValueError(f"网页图片下载失败：HTTP {error.code}") from error
        except (OSError, URLError) as error:
            raise ValueError(f"网页图片下载失败：{type(error).__name__}") from error
        with response:
            final_url = response.geturl()
            ensure_public_web_url(final_url)
            content_type = str(response.headers.get("Content-Type", "")).split(";", 1)[0].lower()
            if not content_type.startswith("image/"):
                raise ValueError("网页资源不是图片")
            body = response.read(WEB_IMAGE_ITEM_BYTES_LIMIT + 1)
        if not body or len(body) > WEB_IMAGE_ITEM_BYTES_LIMIT:
            raise ValueError("网页图片为空或超过单图大小上限")
        suffix = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp", "image/bmp": ".bmp", "image/tiff": ".tiff"}.get(content_type)
        if suffix is None:
            raise ValueError(f"不支持的网页图片类型：{content_type}")
        target = destination.with_suffix(suffix)
        temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_bytes(body)
        os.replace(temporary, target)
        return target, len(body)
    raise ValueError("网页图片重定向次数过多")


def materialize_web_visuals(snapshot: Path, base_url: str, destination: Path) -> tuple[list[dict[str, object]], list[dict[str, str]]]:
    parser = WebVisualParser()
    parser.feed(snapshot.read_text(encoding="utf-8", errors="replace"))
    records = parser.records()
    outputs: list[dict[str, object]] = []
    diagnostics: list[dict[str, str]] = []
    total_bytes = 0
    for index, record in enumerate(records[:WEB_IMAGE_LIMIT], start=1):
        src = str(record.get("src", "")).strip()
        safe_locator = f"web-image:{index}"
        try:
            if src.lower().startswith("data:image/"):
                header, encoded = src.split(",", 1)
                media_type = header[5:].split(";", 1)[0].lower()
                if ";base64" not in header.lower():
                    raise ValueError("只接受 Base64 内嵌网页图片")
                body = base64.b64decode(encoded, validate=True)
                if not body or len(body) > WEB_IMAGE_ITEM_BYTES_LIMIT:
                    raise ValueError("内嵌网页图片为空或超过大小上限")
                suffix = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp"}.get(media_type)
                if suffix is None:
                    raise ValueError(f"不支持的内嵌网页图片类型：{media_type}")
                target = destination / f"web-image-{index:03d}{suffix}"
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(body)
                size = len(body)
                safe_locator = f"embedded:{media_type}"
            else:
                parsed = urlparse(src)
                local = None
                if not parsed.scheme and not parsed.netloc and not parsed.path.startswith(("/", "\\")):
                    candidate = (snapshot.parent / unquote(parsed.path)).resolve(strict=False)
                    if candidate.is_relative_to(snapshot.parent.resolve()):
                        local = candidate
                if local is not None and local.is_file() and local.suffix.lower() in RASTER_SUFFIXES:
                    target = destination / f"web-image-{index:03d}{local.suffix.lower()}"
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(local, target)
                    size = target.stat().st_size
                    safe_locator = f"local-relative:{index}"
                else:
                    public_url = urljoin(base_url, src)
                    target, size = fetch_web_image(public_url, destination / f"web-image-{index:03d}")
                    parsed_public = urlparse(public_url)
                    safe_locator = f"public:{parsed_public.scheme}://{parsed_public.hostname or ''}{parsed_public.path}"[:500]
            total_bytes += size
            if total_bytes > WEB_IMAGE_BYTES_LIMIT:
                target.unlink(missing_ok=True)
                raise ValueError("网页图片累计大小超过本批上限")
            outputs.append({**record, "path": target, "resolved": safe_locator})
        except (OSError, ValueError, binascii.Error) as error:
            diagnostics.append({"src": src[:300], "reason": str(error)[:500]})
    if len(records) > WEB_IMAGE_LIMIT:
        diagnostics.append({"src": "*", "reason": f"网页图片数量超过本批上限 {WEB_IMAGE_LIMIT}"})
    return outputs, diagnostics


def emit(value: dict[str, object]) -> None:
    print(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def json_command(command: list[str]) -> dict[str, object]:
    completed = subprocess.run(
        command, text=True, encoding="utf-8", errors="replace", capture_output=True, check=False,
    )
    if completed.returncode != 0:
        return {}
    for line in reversed(completed.stdout.splitlines()):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            data = value.get("data")
            return data if isinstance(data, dict) else value
    return {}


def project_relative(path: Path, project_root: Path) -> str:
    return path.resolve().relative_to(project_root.resolve()).as_posix()


def infer_visual_role(value: str, configured: str = "unknown") -> str:
    if configured in {"logo", "product", "team", "screenshot", "case_photo", "icon", "evidence", "decorative"}:
        return configured
    lowered = value.lower()
    if any(token in lowered for token in ("logo", "标志", "徽标")):
        return "logo"
    if any(token in lowered for token in ("product", "产品", "商品", "设备")):
        return "product"
    if any(token in lowered for token in ("team", "团队", "成员", "员工")):
        return "team"
    if any(token in lowered for token in ("screenshot", "screen-shot", "截图", "界面", "截屏")):
        return "screenshot"
    if any(token in lowered for token in ("case", "案例", "现场", "实景")):
        return "case_photo"
    if any(token in lowered for token in ("icon", "图标")):
        return "icon"
    return "unknown"


def visual_asset_class(role: str) -> str:
    return {
        "logo": "brand_asset",
        "icon": "brand_asset",
        "product": "business_media",
        "team": "business_media",
        "case_photo": "business_media",
        "screenshot": "historical_screenshot",
        "evidence": "evidence",
        "decorative": "decorative",
    }.get(role, "unclassified")


def collect_visual_assets(
    project: dict[str, object],
    project_root: Path,
    officepdf: Path,
    officecli: Path | None,
    receipt_path: Path | None = None,
) -> list[dict[str, object]]:
    visual_root = project_root / "视觉资产"
    original_root = visual_root / "原始"
    normalized_root = visual_root / "规范化"
    evidence_root = visual_root / "来源证据"
    original_root.mkdir(parents=True, exist_ok=True)
    normalized_root.mkdir(parents=True, exist_ok=True)
    evidence_root.mkdir(parents=True, exist_ok=True)

    sources = [item for item in project.get("sources", []) if isinstance(item, dict)]
    source_ids = {str(item.get("sourceId", "")) for item in sources}
    source_title_by_id = {
        str(item.get("sourceId", "")): str(item.get("title", ""))
        for item in sources
    }
    source_by_path: dict[str, str] = {}
    for source in sources:
        value = str(source.get("path", "")).strip()
        if value and not re.match(r"^https?://", value, re.IGNORECASE):
            source_by_path[os.path.normcase(str(Path(value).expanduser().resolve(strict=False)))] = str(source["sourceId"])

    catalog: dict[str, dict[str, object]] = {}

    def register(
        source_ref: str,
        local_path: Path,
        locator: str,
        *,
        role: str = "unknown",
        media_kind: str | None = None,
        extra_locators: list[str] | None = None,
        fallback_width: int | None = None,
        fallback_height: int | None = None,
        fallback_orientation: str = "unknown",
        page: int | None = None,
        caption: str = "",
        nearby_text: str = "",
        element: str = "",
    ) -> None:
        if source_ref not in source_ids or not local_path.is_file():
            return
        digest = sha256(local_path)
        occurrences = [
            {
                "sourceRef": source_ref,
                "sourceLocator": value[:500],
                **({"page": page} if page is not None else {}),
                **({"caption": caption[:300]} if caption.strip() else {}),
                **({"nearbyText": nearby_text[:1200]} if nearby_text.strip() else {}),
                **({"element": element[:120]} if element.strip() else {}),
            }
            for value in dict.fromkeys([locator, *(extra_locators or [])])
            if value.strip()
        ]
        existing = catalog.get(digest)
        if existing is not None:
            current = {
                (str(item.get("sourceRef", "")), str(item.get("sourceLocator", "")))
                for item in existing.get("occurrences", [])
                if isinstance(item, dict)
            }
            for occurrence in occurrences:
                key = (str(occurrence["sourceRef"]), str(occurrence["sourceLocator"]))
                if key not in current:
                    existing.setdefault("occurrences", []).append(occurrence)
                    current.add(key)
            inferred = infer_visual_role(
                f"{source_title_by_id.get(source_ref, '')} {local_path.name} {locator}", role,
            )
            if existing.get("role") == "unknown" and inferred != "unknown":
                existing["role"] = inferred
                existing["assetClass"] = visual_asset_class(inferred)
            return

        extension = local_path.suffix.lower() or ".bin"
        target = original_root / f"{digest[:24]}{extension}"
        if not target.is_file() or sha256(target) != digest:
            temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
            try:
                shutil.copyfile(local_path, temporary)
                if sha256(temporary) != digest:
                    raise ValueError("视觉资产复制后的完整性校验失败")
                os.replace(temporary, target)
            finally:
                temporary.unlink(missing_ok=True)

        resolved_role = infer_visual_role(
            f"{source_title_by_id.get(source_ref, '')} {local_path.name} {locator}", role,
        )
        resolved_kind = media_kind or ("vector" if extension in VECTOR_SUFFIXES else "raster")
        asset: dict[str, object] = {
            "assetId": f"asset-{digest[:20]}",
            "sourceRef": source_ref,
            "path": project_relative(target, project_root),
            "sha256": digest,
            "mediaKind": resolved_kind,
            "role": resolved_role,
            "assetClass": visual_asset_class(resolved_role),
            "approvalStatus": "candidate",
            "sourceLocator": locator[:500],
            "occurrences": occurrences,
            "orientation": fallback_orientation if fallback_orientation in {"landscape", "portrait", "square"} else "unknown",
            "background": "unknown",
            "subject": "unknown",
        }
        if fallback_width and fallback_height:
            asset["pixelWidth"] = fallback_width
            asset["pixelHeight"] = fallback_height
        if resolved_kind in {"raster", "rendered_page"} and extension in RASTER_SUFFIXES:
            normalized = normalized_root / f"{digest[:24]}.png"
            variants = visual_root / "变体" / digest[:24]
            analyzed = json_command([
                str(officepdf), "visual-asset-process", str(target), "--out", str(normalized),
                "--variants-dir", str(variants), "--role", resolved_role, "--background", "auto", "--force",
            ])
            analysis = analyzed.get("analysis") if isinstance(analyzed.get("analysis"), dict) else None
            if isinstance(analysis, dict):
                asset.update({
                    key: analysis[key]
                    for key in (
                        "pixelWidth", "pixelHeight", "orientation", "background", "subject",
                        "normalizedPixelWidth", "normalizedPixelHeight", "focalPoint", "textSafeRegions",
                        "operations", "quality", "preferredOnLight", "preferredOnDark",
                    )
                    if key in analysis
                })
                processed_variants: list[dict[str, object]] = []
                for variant in analysis.get("variants", []):
                    if not isinstance(variant, dict):
                        continue
                    variant_path = Path(str(variant.get("path", ""))).expanduser().resolve(strict=False)
                    variant_hash = str(variant.get("sha256", ""))
                    if not variant_path.is_file() or sha256(variant_path) != variant_hash:
                        continue
                    processed_variants.append({
                        **{key: value for key, value in variant.items() if key != "path"},
                        "path": project_relative(variant_path, project_root),
                    })
                if processed_variants:
                    asset["variants"] = processed_variants
                if normalized.is_file():
                    asset["normalizedPath"] = project_relative(normalized, project_root)
                    asset["normalizedSha256"] = sha256(normalized)
        catalog[digest] = asset

    if officecli is not None:
        for source in sources:
            source_path = Path(str(source.get("path", ""))).expanduser().resolve(strict=False)
            if source_path.suffix.lower() not in OFFICE_SUFFIXES or not source_path.is_file():
                continue
            source_ref = str(source["sourceId"])
            evidence = evidence_root / source_ref
            extracted = evidence / "media"
            profile = evidence / "brand-profile.json"
            theme = evidence / "theme.json"
            evidence.mkdir(parents=True, exist_ok=True)
            command = [
                str(officecli), "brand-extract", str(source_path), "--out", str(profile),
                "--theme-out", str(theme), "--assets", str(extracted), "--id", f"source-{source_ref[:48]}",
                "--name", str(source.get("title", source_path.stem))[:120], "--json",
            ]
            completed = subprocess.run(
                command, text=True, encoding="utf-8", errors="replace", capture_output=True, check=False,
            )
            if completed.returncode != 0 or not profile.is_file():
                continue
            try:
                brand = json.loads(profile.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            for item in brand.get("assets", []):
                if not isinstance(item, dict):
                    continue
                candidate = extracted / str(item.get("fileName", ""))
                locators = [str(value) for value in item.get("sourceLocators", []) if str(value).strip()]
                register(
                    source_ref, candidate, str(item.get("packagePath", candidate.name)),
                    role=str(item.get("role", "unknown")), extra_locators=locators,
                    fallback_width=int(item["pixelWidth"]) if item.get("pixelWidth") else None,
                    fallback_height=int(item["pixelHeight"]) if item.get("pixelHeight") else None,
                    fallback_orientation=str(item.get("orientation", "unknown")),
                )

    for source in sources:
        source_path = Path(str(source.get("path", ""))).expanduser().resolve(strict=False)
        if source_path.suffix.lower() in RASTER_SUFFIXES | VECTOR_SUFFIXES and source_path.is_file():
            register(str(source["sourceId"]), source_path, f"file:{source_path.name}")

    web_diagnostics: list[dict[str, str]] = []
    # Local HTML exports are also first-class webpage materials. This path is
    # independent of a parser's receipt shape and keeps relative images local;
    # remote URLs still pass the same public-network and byte limits below.
    for source in sources:
        source_path = Path(str(source.get("path", ""))).expanduser().resolve(strict=False)
        if source_path.suffix.lower() not in {".html", ".htm"} or not source_path.is_file():
            continue
        source_ref = str(source["sourceId"])
        web_root = evidence_root / source_ref / "web-images"
        candidates, diagnostics = materialize_web_visuals(source_path, source_path.as_uri(), web_root)
        web_diagnostics.extend({"sourceRef": source_ref, **entry} for entry in diagnostics)
        for index, candidate in enumerate(candidates, start=1):
            resolved = str(candidate.get("resolved", ""))
            register(
                source_ref, Path(candidate["path"]), f"web:img:{index}:{resolved}"[:500],
                role=infer_visual_role(f"{candidate.get('alt', '')} {candidate.get('title', '')}"),
                caption=str(candidate.get("caption", "")), nearby_text=str(candidate.get("nearbyText", "")),
                element="img",
            )
    if receipt_path is not None and receipt_path.is_file():
        try:
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            receipt = {}
        for item in receipt.get("items", []):
            if not isinstance(item, dict) or item.get("outcome") != "committed":
                continue
            candidates = [str(item.get("snapshotPath", "")), str(item.get("source", ""))]
            source_ref = ""
            for candidate in candidates:
                if not candidate or re.match(r"^https?://", candidate, re.IGNORECASE):
                    continue
                source_ref = source_by_path.get(os.path.normcase(str(Path(candidate).expanduser().resolve(strict=False))), "")
                if source_ref:
                    break
            if not source_ref:
                continue
            for asset in item.get("assets", []):
                if not isinstance(asset, dict):
                    continue
                path = Path(str(asset.get("path", ""))).expanduser().resolve(strict=False)
                register(source_ref, path, f"markitdown:{path.name}")

            snapshot_value = str(item.get("snapshotPath", ""))
            snapshot = Path(snapshot_value).expanduser().resolve(strict=False) if snapshot_value else None
            source_kind = str(item.get("sourceKind", ""))
            source_uri = str(item.get("sourceUri") or item.get("source") or "")
            if snapshot is not None and snapshot.is_file() and snapshot.suffix.lower() in {".html", ".htm"} and (source_kind.startswith("url") or source_uri.lower().startswith(("http://", "https://"))):
                web_root = evidence_root / source_ref / "web-images"
                candidates, diagnostics = materialize_web_visuals(snapshot, source_uri, web_root)
                web_diagnostics.extend({"sourceRef": source_ref, **entry} for entry in diagnostics)
                for index, candidate in enumerate(candidates, start=1):
                    resolved = str(candidate.get("resolved", ""))
                    register(
                        source_ref, Path(candidate["path"]), f"web:img:{index}:{resolved}"[:500],
                        role=infer_visual_role(f"{candidate.get('alt', '')} {candidate.get('title', '')}"),
                        caption=str(candidate.get("caption", "")), nearby_text=str(candidate.get("nearbyText", "")),
                        element="img",
                    )

    # Extract every embedded raster with page-local caption/context, then render
    # every page as independent source evidence. The runtime enforces extraction
    # limits so a malicious PDF cannot create an unbounded local asset set.
    for source in sources:
        source_path = Path(str(source.get("path", ""))).expanduser().resolve(strict=False)
        if source_path.suffix.lower() != ".pdf" or not source_path.is_file():
            continue
        source_ref = str(source["sourceId"])
        extract_dir = evidence_root / source_ref / "pdf-images"
        extracted = json_command([
            str(officepdf), "visual-extract", str(source_path), "--out-dir", str(extract_dir),
            "--max-images", "256", "--max-total-bytes", str(WEB_IMAGE_BYTES_LIMIT),
        ])
        page_context: dict[int, str] = {}
        for index, item in enumerate(extracted.get("outputs", []), start=1):
            if not isinstance(item, dict):
                continue
            page_number = int(item.get("page", 0))
            if page_number > 0:
                page_context[page_number] = str(item.get("nearbyText", ""))
            register(
                source_ref, Path(str(item.get("path", ""))), str(item.get("sourceLocator") or f"pdf:page:{page_number}:image:{index}"),
                role="evidence", media_kind="raster", page=page_number if page_number > 0 else None,
                caption=str(item.get("caption", "")), nearby_text=str(item.get("nearbyText", "")), element="embedded-image",
                fallback_width=int(item.get("pixelWidth", 0)) or None, fallback_height=int(item.get("pixelHeight", 0)) or None,
            )
        page_count = int(extracted.get("pageCount", 0))
        render_dir = evidence_root / source_ref / "pdf-pages"
        rendered = json_command([
            str(officepdf), "render", str(source_path), "--out-dir", str(render_dir),
            "--pages", f"1-{page_count}",
        ]) if page_count > 0 else {}
        for page_number, value in zip(rendered.get("renderedPages", []), rendered.get("outputs", []), strict=False):
            page = Path(str(value)).expanduser().resolve(strict=False)
            register(
                source_ref, page, f"pdf:page:{page_number}", role="evidence", media_kind="rendered_page",
                page=int(page_number), nearby_text=page_context.get(int(page_number), ""), element="rendered-page",
            )

    if web_diagnostics:
        manifest = evidence_root / "web-visual-intake-diagnostics.json"
        manifest.write_text(json.dumps({"schemaVersion": 1, "issues": web_diagnostics}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if not catalog:
        shutil.rmtree(visual_root, ignore_errors=True)
        return []
    return sorted(catalog.values(), key=lambda item: str(item["assetId"]))


def safe_id(prefix: str, index: int, path: Path) -> str:
    stem = re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-")[:40]
    return f"{prefix}-{index}-{stem or 'material'}"


def find_parser_skill(skill_root: Path, configured: str | None) -> Path | None:
    candidates: list[Path] = []
    if configured:
        candidates.append(Path(configured).expanduser())
    if os.environ.get("MARKITDOWN_SKILL_ROOT"):
        candidates.append(Path(os.environ["MARKITDOWN_SKILL_ROOT"]).expanduser())
    candidates.extend((skill_root.parent / "markitdown", skill_root.parent.parent / "markitdown"))
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved.joinpath("scripts", "convert_batch.py").is_file():
            return resolved
    return None


def expand_inputs(raw_inputs: list[str], max_files: int, max_total_bytes: int) -> tuple[list[str], list[Path]]:
    urls: list[str] = []
    files: list[Path] = []
    total_bytes = 0
    for raw in raw_inputs:
        if re.match(r"^https?://", raw, re.IGNORECASE):
            urls.append(raw)
            continue
        item = Path(raw).expanduser().resolve()
        if item.is_symlink():
            raise ValueError(f"不读取符号链接：{item.name}")
        candidates: list[Path]
        if item.is_file():
            candidates = [item]
        elif item.is_dir():
            candidates = sorted(
                (path.resolve() for path in item.rglob("*") if path.is_file() and not path.is_symlink()),
                key=lambda path: str(path).lower(),
            )
        else:
            raise ValueError(f"找不到材料：{item.name}")
        for candidate in candidates:
            files.append(candidate)
            total_bytes += candidate.stat().st_size
            if len(files) + len(urls) > max_files:
                raise ValueError(f"材料数量超过本批上限 {max_files}，请分批处理。")
            if total_bytes > max_total_bytes:
                raise ValueError(f"材料总大小超过本批上限 {max_total_bytes} 字节，请分批处理。")
    return urls, files


def material_kind(value: str | Path) -> str:
    text = str(value)
    if re.match(r"^https?://", text, re.IGNORECASE):
        return "web"
    path = Path(value)
    suffix = path.suffix.lower()
    name = path.name.lower()
    if suffix in OFFICE_SUFFIXES:
        return "spreadsheet" if suffix == ".xlsx" else "office"
    if suffix in {".csv", ".tsv", ".xls"}:
        if "erp" in name:
            return "erp_export"
        if "crm" in name:
            return "crm_export"
        if any(token in name for token in ("database", "db-export", "sql-export")):
            return "database_export"
        return "spreadsheet"
    if suffix == ".pdf":
        return "pdf"
    if suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}:
        return "image"
    if suffix in {".eml", ".msg"}:
        return "email"
    if suffix in {".zip", ".7z", ".rar"}:
        return "archive"
    if suffix in {".json", ".xml", ".yaml", ".yml"}:
        return "structured_data"
    if suffix in {".txt", ".md"}:
        return "text"
    return "other"


def material_role(path: Path) -> str:
    lowered = str(path).lower()
    if any(token in lowered for token in ("模板", "template", "母版")):
        return "template"
    if any(token in lowered for token in ("品牌", "brand", "logo")):
        return "brand_reference"
    if any(token in lowered for token in ("上月", "历史", "previous", "history", "archive")):
        return "historical"
    if path.suffix.lower() in SPREADSHEET_SUFFIXES:
        return "data"
    return "material"


def source_role(path: Path) -> str:
    lowered = str(path).lower()
    if any(token in lowered for token in ("模板", "template", "母版")):
        return "template"
    if any(token in lowered for token in ("品牌", "brand", "logo")):
        return "brand_reference"
    if path.suffix.lower() in OFFICE_SUFFIXES and any(
        token in lowered for token in ("上月", "历史", "prior", "previous", "history", "archive", "baseline")
    ):
        return "baseline"
    if path.suffix.lower() in SPREADSHEET_SUFFIXES:
        return "data"
    return "material"


def compact_text(values: list[object], limit: int = 1500) -> str:
    text = "；".join(
        re.sub(r"\s+", " ", str(value)).strip()
        for value in values
        if str(value).strip()
    )
    return text[:limit].rstrip()


def run_office_view(officecli: Path, item: Path, mode: str) -> dict[str, object]:
    viewed = subprocess.run(
        [str(officecli), "view", str(item), mode, "--json"],
        text=True, encoding="utf-8", errors="replace", capture_output=True, check=False,
    )
    if viewed.returncode != 0:
        return {}
    try:
        payload = json.loads(viewed.stdout)
    except json.JSONDecodeError:
        return {}
    data = payload.get("data") if isinstance(payload, dict) else None
    return data if isinstance(data, dict) else {}


def office_source_summaries(
    item: Path,
    outline: dict[str, object],
    visible: dict[str, object],
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, int], list[str]]:
    suffix = item.suffix.lower()
    sections: list[dict[str, object]] = []
    tables: list[dict[str, object]] = []
    counts: dict[str, int] = {}
    extracted: list[str] = ["metadata"]
    if outline:
        extracted.append("office_structure")

    if suffix == ".xlsx":
        outline_sheets = {
            str(sheet.get("name")): sheet
            for sheet in outline.get("sheets", [])
            if isinstance(sheet, dict) and str(sheet.get("name", "")).strip()
        }
        visible_sheets = visible.get("sheets", []) if isinstance(visible.get("sheets"), list) else []
        counts["sheetCount"] = len(outline_sheets) or len(visible_sheets)
        for sheet in visible_sheets[:100]:
            if not isinstance(sheet, dict):
                continue
            name = str(sheet.get("name", "工作表")).strip()[:120] or "工作表"
            rows = sheet.get("rows", []) if isinstance(sheet.get("rows"), list) else []
            row_values: list[str] = []
            column_candidates: list[str] = []
            for row in rows[:80]:
                cells = row.get("cells", {}) if isinstance(row, dict) else {}
                if not isinstance(cells, dict):
                    continue
                values = [str(value).strip() for value in cells.values() if str(value).strip()]
                if len(values) > len(column_candidates):
                    column_candidates = values
                row_values.extend(values)
            summary = compact_text(row_values)
            if summary:
                sections.append({
                    "heading": name,
                    "summary": summary,
                    "location": f"sheet:{name}",
                    "confidence": 1.0,
                })
            sheet_outline = outline_sheets.get(name, {})
            row_count = int(sheet_outline.get("rows", len(rows)) or len(rows))
            columns = [value[:120] for value in column_candidates[:64] if value][:64]
            if columns:
                tables.append({
                    "name": name,
                    "location": f"sheet:{name}",
                    "columns": columns,
                    "rowCount": max(0, row_count),
                    "summary": summary or f"{name} 共 {row_count} 行。",
                    "confidence": 0.95,
                })
        if sections:
            extracted.append("text")
        if tables:
            extracted.append("table")
        if any(int(sheet.get("formulas", 0) or 0) > 0 for sheet in outline_sheets.values()):
            extracted.append("formula")
        if any(int(sheet.get("charts", 0) or 0) > 0 for sheet in outline_sheets.values()):
            extracted.append("chart")
        return sections, tables, counts, list(dict.fromkeys(extracted))

    if suffix == ".pptx":
        slides = visible.get("slides", []) if isinstance(visible.get("slides"), list) else []
        counts["slideCount"] = int(outline.get("totalSlides", len(slides)) or len(slides))
        for slide in slides[:100]:
            if not isinstance(slide, dict):
                continue
            index = int(slide.get("index", len(sections) + 1) or len(sections) + 1)
            texts = slide.get("texts", []) if isinstance(slide.get("texts"), list) else []
            summary = compact_text(texts)
            if summary:
                sections.append({
                    "heading": f"第 {index} 页",
                    "summary": summary,
                    "location": f"slide:{index}",
                    "confidence": 1.0,
                })
        if sections:
            extracted.extend(("text", "notes"))
        return sections, tables, counts, list(dict.fromkeys(extracted))

    elements = visible.get("elements", []) if isinstance(visible.get("elements"), list) else []
    visible_text = [
        str(element.get("text", "")).strip()
        for element in elements
        if isinstance(element, dict) and str(element.get("text", "")).strip()
    ]
    summary = compact_text(visible_text)
    if summary:
        sections.append({
            "heading": item.stem[:200] or "正文",
            "summary": summary,
            "location": "document:visible-text",
            "confidence": 1.0,
        })
        extracted.append("text")
    return sections, tables, counts, list(dict.fromkeys(extracted))


def direct_source_summary(item: Path, officepdf: Path, officecli: Path | None, summaries: Path) -> tuple[dict[str, object], list[str]]:
    extracted_kinds = ["metadata"]
    chunks = [f"# {item.stem}", "", f"- 格式：{item.suffix.lower().lstrip('.') or 'bin'}", f"- SHA-256：{sha256(item)}"]
    suffix = item.suffix.lower()
    sections: list[dict[str, object]] = []
    tables: list[dict[str, object]] = []
    counts: dict[str, int] = {}
    if suffix in OFFICE_SUFFIXES and officecli is not None:
        outline = run_office_view(officecli, item, "outline")
        text_content = run_office_view(officecli, item, "text")
        subprocess.run(
            [str(officecli), "close", str(item), "--json"],
            text=True, encoding="utf-8", errors="replace", capture_output=True, check=False,
        )
        sections, tables, counts, extracted_kinds = office_source_summaries(item, outline, text_content)
        if outline:
            chunks.extend(("", "## 结构", "", "```json", json.dumps(outline, ensure_ascii=False)[:120000], "```"))
        if sections:
            chunks.extend(("", "## 来源化摘要", ""))
            chunks.extend(f"- {section['location']}：{section['summary']}" for section in sections)
    elif suffix == ".pdf":
        extracted = subprocess.run(
            [str(officepdf), "semantic-extract", str(item)],
            text=True, encoding="utf-8", errors="replace", capture_output=True, check=False,
        )
        if extracted.returncode == 0:
            try:
                text_content = str(json.loads(extracted.stdout).get("text", "")).strip()
            except json.JSONDecodeError:
                text_content = ""
            if text_content:
                extracted_kinds.append("text")
                sections.append({
                    "heading": item.stem[:200] or "PDF 正文",
                    "summary": compact_text([text_content]),
                    "location": "pdf:text-layer",
                    "confidence": 1.0,
                })
                chunks.extend(("", "## 可见文字", "", text_content[:200000]))
    elif suffix in TEXT_SUFFIXES:
        text_content = item.read_text(encoding="utf-8", errors="replace")[:200000]
        extracted_kinds.append("text")
        summary = compact_text([text_content])
        if summary:
            sections.append({
                "heading": item.stem[:200] or "正文", "summary": summary,
                "location": "file:body", "confidence": 1.0,
            })
        if suffix in {".csv", ".tsv"}:
            delimiter = "\t" if suffix == ".tsv" else ","
            with item.open("r", encoding="utf-8-sig", errors="replace", newline="") as stream:
                reader = csv.reader(stream, delimiter=delimiter)
                rows: list[list[str]] = []
                row_count = 0
                for row_count, row in enumerate(reader, start=1):
                    if row_count <= 101:
                        rows.append(row)
                    if row_count > 1_000_001:
                        raise ValueError(f"表格行数超过本地摘要上限：{item.name}")
            extracted_kinds.append("table")
            columns = [str(value).strip()[:120] or f"column-{index + 1}" for index, value in enumerate(rows[0] if rows else ["value"])][:64]
            preview = compact_text([" | ".join(row) for row in rows[1:11]]) or "表格没有数据行。"
            tables.append({
                "name": item.stem[:120] or "数据表", "location": "file:table",
                "columns": columns, "rowCount": max(0, row_count - 1),
                "summary": preview, "confidence": 1.0,
            })
            chunks.extend(("", "## 表格预览", "", "```text", "\n".join(" | ".join(row) for row in rows), "```"))
        else:
            chunks.extend(("", "## 内容", "", text_content))
    summary_path = summaries / f"{sha256(item)[:16]}-{item.stem[:48]}.md"
    summary_path.write_text("\n".join(chunks).rstrip() + "\n", encoding="utf-8")
    role = source_role(item)
    source = {
        "path": str(item),
        "sha256": sha256(item),
        "format": suffix.lstrip(".") or "bin",
        "title": item.stem,
        "markdownPath": str(summary_path),
        "sections": sections,
        "tables": tables,
        "role": role,
        "useAsBaseline": role == "baseline",
    }
    source.update(counts)
    return source, list(dict.fromkeys(extracted_kinds))


def intake_project(sources: list[dict[str, object]], bundle: dict[str, object]) -> dict[str, object]:
    source_refs = [str(item["sourceId"]) for item in sources]
    return {
        "schemaVersion": 1,
        "projectId": "material-intake-project",
        "title": "待规划的 Office 智能交付项目",
        "locale": "zh-CN",
        "revision": "1",
        "goal": {
            "instruction": "基于本机已整理材料规划可编辑 Office 交付物。",
            "targetFormats": ["docx"],
            "projectPhase": "intake",
            "needsCrossFileConsistency": False,
            "consolidateSources": True,
            "preserveBrand": True,
            "forceSmartDelivery": False,
            "materialBundleVersion": 1,
        },
        "sources": sources,
        "facts": [],
        "materialBundle": bundle,
        "brand": {"themeId": "business-blue", "version": "1.0.0", "definition": "assets/themes/v1/business-blue.json"},
        "templates": [],
        "records": [],
        "deliverables": [{
            "deliverableId": "report", "format": "docx", "path": "report.docx",
            "purpose": "整合已摄取材料的可编辑报告", "sourceRefs": source_refs,
            "requiredChecks": ["editable_source_open"],
        }],
        "consistencyRules": [],
        "executionOrder": ["report"],
        "acceptancePolicy": {
            "editableSourceOpen": True, "pdfRenderReadback": False, "noBlankPages": False,
            "noTextClipping": False, "noMissingFonts": False, "crossFileConsistency": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="把复杂材料整理为 Office 全能助手唯一的 OfficeProject。")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--officepdf", required=True)
    parser.add_argument("--officecli")
    parser.add_argument("--markitdown-skill")
    parser.add_argument("--allow-current-parser-version", action="store_true")
    parser.add_argument("--max-files", type=int, default=500)
    parser.add_argument("--max-total-bytes", type=int, default=2 * 1024 * 1024 * 1024)
    parser.add_argument("inputs", nargs="+")
    args = parser.parse_args()

    skill_root = Path(__file__).resolve().parent.parent
    output_dir = Path(args.output_dir).expanduser().resolve()
    officepdf = Path(args.officepdf).expanduser().resolve()
    officecli = Path(args.officecli).expanduser().resolve() if args.officecli else None
    if output_dir.exists():
        emit({"ok": False, "code": "output.exists", "userMessage": "材料整理输出目录已经存在。"})
        return 2
    if not officepdf.is_file():
        emit({"ok": False, "code": "runtime.install_required", "userMessage": "当前材料需要本地整理能力，尚未下载任何内容。"})
        return 2
    if officecli is not None and not officecli.is_file():
        emit({"ok": False, "code": "runtime.officecli_unavailable", "userMessage": "指定的 Office 运行组件不可用。"})
        return 2

    try:
        urls, files = expand_inputs(args.inputs, args.max_files, args.max_total_bytes)
    except (OSError, ValueError) as error:
        emit({"ok": False, "code": "source.batch_rejected", "userMessage": str(error)})
        return 2
    if len(urls) + len(files) > args.max_files:
        emit({"ok": False, "code": "source.batch_rejected", "userMessage": f"材料数量超过本批上限 {args.max_files}，请分批处理。"})
        return 2

    complex_inputs: list[str] = list(urls)
    direct_inputs: list[Path] = []
    pdf_inputs: list[Path] = []
    for item in files:
        suffix = item.suffix.lower()
        if suffix in PDF_SUFFIXES:
            pdf_inputs.append(item)
        elif suffix in COMPLEX_SUFFIXES:
            complex_inputs.append(str(item))
        elif suffix in DIRECT_SUFFIXES:
            direct_inputs.append(item)
        else:
            complex_inputs.append(str(item))

    # Text PDFs are handled by the bundled OfficePDF runtime. Only image-only
    # or otherwise unreadable PDFs need the optional OCR/material parser.
    for item in pdf_inputs:
        extracted = subprocess.run(
            [str(officepdf), "semantic-extract", str(item)],
            text=True, encoding="utf-8", capture_output=True, check=False,
        )
        text_content = ""
        if extracted.returncode == 0:
            try:
                text_content = str(json.loads(extracted.stdout).get("text", "")).strip()
            except json.JSONDecodeError:
                text_content = ""
        if len(text_content) >= 20:
            direct_inputs.append(item)
        else:
            complex_inputs.append(str(item))

    if not complex_inputs:
        output_dir.mkdir(parents=True)
        summaries = output_dir / "材料索引"
        summaries.mkdir()
        sources: list[dict[str, object]] = []
        items: list[dict[str, object]] = []
        source_ids: set[str] = set()
        for index, item in enumerate(direct_inputs, start=1):
            source_id = safe_id("source", index, item)
            while source_id in source_ids:
                source_id += "-copy"
            source_ids.add(source_id)
            source, extracted_kinds = direct_source_summary(item, officepdf, officecli, summaries)
            source["sourceId"] = source_id
            sources.append(source)
            items.append({
                "materialId": f"material-{index}", "sourceRef": source_id,
                "kind": material_kind(item), "role": material_role(item),
                "extractedKinds": extracted_kinds, "confidence": 1.0,
            })
        bundle = {"schemaVersion": 1, "bundleId": "local-materials", "items": items, "relations": []}
        project_path = output_dir / "office-project.json"
        project = intake_project(sources, bundle)
        visual_assets = collect_visual_assets(project, output_dir, officepdf, officecli)
        if visual_assets:
            project["visualAssets"] = visual_assets
            project["goal"]["visualAssetEngineVersion"] = 1
        project_path.write_text(json.dumps(project, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        emit({
            "ok": True,
            "operation": "prepare-materials",
            "route": "direct-office",
            "projectRequired": True,
            "project": str(project_path),
            "materialBundle": str(project_path),
            "inputs": [str(item) for item in direct_inputs],
            "visualAssetCount": len(visual_assets),
            "userMessage": "材料已在本机整理成统一交付项目，不需要额外解析组件。",
            "nextAction": "确认关键事实的来源和权威位置，再开始内容与视觉规划。",
        })
        return 0

    parser_skill = find_parser_skill(skill_root, args.markitdown_skill)
    if parser_skill is None:
        emit({
            "ok": False,
            "code": "material.parser_required",
            "userMessage": "这些材料需要额外的本地结构化能力，尚未安装任何内容。",
            "nextAction": "征得用户同意后，按当前 Agent 的标准 Skill 安装流程准备本地材料解析能力。",
        })
        return 2

    structured = output_dir / "结构化材料"
    receipt = structured / "markitdown-batch-receipt.json"
    project_path = output_dir / "office-project.json"
    structured.mkdir(parents=True)
    command = [
        sys.executable,
        str(parser_skill / "scripts" / "convert_batch.py"),
        "--output-dir", str(structured),
        "--receipt-file", str(receipt),
    ]
    if args.allow_current_parser_version:
        command.append("--allow-current-version")
    command.extend(["--", *complex_inputs])
    converted = subprocess.run(command, text=True, encoding="utf-8", capture_output=True, check=False)
    if converted.returncode != 0 or not receipt.is_file():
        emit({
            "ok": False,
            "code": "material.parse_failed",
            "userMessage": "复杂材料没有完成结构化，未生成伪成功的 Office 项目。",
            "nextAction": (converted.stderr or converted.stdout).strip()[-2000:],
        })
        return 1

    imported = subprocess.run(
        [str(officepdf), "project-import-markitdown", str(receipt), "--out", str(project_path)],
        text=True, encoding="utf-8", capture_output=True, check=False,
    )
    if imported.returncode != 0 or not project_path.is_file():
        emit({
            "ok": False,
            "code": "material.project_import_failed",
            "userMessage": "结构化材料没有进入统一交付项目。",
            "nextAction": (imported.stderr or imported.stdout).strip()[-2000:],
        })
        return 1

    project = json.loads(project_path.read_text(encoding="utf-8"))
    source_ids = {item["sourceId"] for item in project.get("sources", [])}
    added_ids: list[str] = []
    summaries = output_dir / "材料索引"
    summaries.mkdir()
    direct_kinds: dict[str, list[str]] = {}
    for index, item in enumerate(direct_inputs, start=1):
        source_id = safe_id("direct", index, item)
        while source_id in source_ids:
            source_id += "-copy"
        source_ids.add(source_id)
        added_ids.append(source_id)
        source, extracted_kinds = direct_source_summary(item, officepdf, officecli, summaries)
        source["sourceId"] = source_id
        project.setdefault("sources", []).append(source)
        direct_kinds[source_id] = extracted_kinds
    if added_ids:
        for deliverable in project.get("deliverables", []):
            deliverable["sourceRefs"] = list(dict.fromkeys([*deliverable.get("sourceRefs", []), *added_ids]))
    material_items: list[dict[str, object]] = []
    direct_paths = {str(item.resolve()): item for item in direct_inputs}
    for index, source in enumerate(project.get("sources", []), start=1):
        source_id = str(source["sourceId"])
        source_path = str(source.get("path", ""))
        local_item = direct_paths.get(str(Path(source_path).resolve())) if source_path and not re.match(r"^https?://", source_path, re.IGNORECASE) else None
        kind = material_kind(local_item if local_item is not None else source_path)
        role = material_role(local_item) if local_item is not None else "material"
        extracted_kinds = direct_kinds.get(source_id)
        if extracted_kinds is None:
            extracted_kinds = ["metadata"]
            if source.get("markdownPath"):
                extracted_kinds.append("text")
            if source.get("tables"):
                extracted_kinds.append("table")
        material_items.append({
            "materialId": f"material-{index}", "sourceRef": source_id, "kind": kind, "role": role,
            "extractedKinds": list(dict.fromkeys(extracted_kinds)), "confidence": 1.0,
        })
    project.setdefault("goal", {})["materialBundleVersion"] = 1
    project["goal"]["projectPhase"] = "intake"
    project["materialBundle"] = {"schemaVersion": 1, "bundleId": "local-materials", "items": material_items, "relations": []}
    visual_assets = collect_visual_assets(project, output_dir, officepdf, officecli, receipt)
    if visual_assets:
        project["visualAssets"] = visual_assets
        project["goal"]["visualAssetEngineVersion"] = 1
    project_path.write_text(json.dumps(project, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    emit({
        "ok": True,
        "operation": "prepare-materials",
        "route": "structured-local",
        "project": str(project_path),
        "receipt": str(receipt),
        "complexInputCount": len(complex_inputs),
        "directInputCount": len(direct_inputs),
        "visualAssetCount": len(visual_assets),
        "userMessage": "材料已在本机整理并进入同一个 Office 交付项目。",
        "nextAction": "确认关键事实的来源和权威位置，再开始内容与视觉规划。",
    })
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
