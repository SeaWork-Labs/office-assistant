#!/bin/sh
set -eu

if [ "$#" -ne 1 ]; then
  printf '%s\n' 'usage: materialize-showcases.sh <new-destination-directory>' >&2
  exit 2
fi
command -v python3 >/dev/null 2>&1 || {
  printf '%s\n' 'python3 is required to safely restore the built-in showcase pack on this platform.' >&2
  exit 2
}

skill_root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
python3 - "$skill_root" "$1" <<'PY'
import base64, hashlib, json, os, pathlib, shutil, sys, tempfile, zipfile

skill_root = pathlib.Path(sys.argv[1]).resolve()
destination = pathlib.Path(sys.argv[2]).resolve()
pack_root = skill_root / "assets" / "showcases" / "v1"
manifest = json.loads((pack_root / "resource-pack.json").read_text(encoding="utf-8"))
if manifest.get("schemaVersion") != 1 or manifest.get("format") != "office-showcases-zip-base64-v1":
    raise SystemExit("unsupported showcase resource manifest")
header, encoded = (pack_root / manifest["payload"]).read_text(encoding="utf-8").split("\n\n", 1)
if header.strip() != "OFFICE_SHOWCASE_PACK_BASE64_V1":
    raise SystemExit("invalid showcase resource envelope")
archive = base64.b64decode("".join(encoded.split()), validate=True)
limits = manifest["limits"]
if len(archive) != manifest["archiveSizeBytes"] or len(archive) > limits["maxArchiveBytes"]:
    raise SystemExit("showcase archive size mismatch")
if hashlib.sha256(archive).hexdigest() != manifest["archiveSha256"]:
    raise SystemExit("showcase archive hash mismatch")
if destination.exists():
    raise SystemExit(f"showcase destination already exists: {destination}")
destination.parent.mkdir(parents=True, exist_ok=True)
staging = pathlib.Path(tempfile.mkdtemp(prefix=".office-showcases-staging-", dir=destination.parent))
try:
    archive_path = staging.parent / (staging.name + ".zip")
    archive_path.write_bytes(archive)
    with zipfile.ZipFile(archive_path, "r") as bundle:
        infos = bundle.infolist()
        if len(infos) != manifest["entryCount"] or len(infos) > limits["maxEntries"]:
            raise SystemExit("showcase archive entry count mismatch")
        seen, total = set(), 0
        for info in infos:
            name = info.filename
            pure = pathlib.PurePosixPath(name)
            if not name or "\\" in name or pure.is_absolute() or any(p in ("", ".", "..") for p in pure.parts) or ":" in name or name.endswith("/"):
                raise SystemExit(f"unsafe showcase archive entry: {name}")
            folded = name.casefold()
            if folded in seen:
                raise SystemExit(f"duplicate showcase archive entry: {name}")
            seen.add(folded)
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise SystemExit(f"symbolic links are not allowed: {name}")
            if info.file_size > limits["maxEntryBytes"]:
                raise SystemExit(f"showcase entry too large: {name}")
            total += info.file_size
        if total != manifest["uncompressedSizeBytes"] or total > limits["maxUncompressedBytes"]:
            raise SystemExit("showcase expanded size mismatch")
        for info in infos:
            target = staging.joinpath(*pathlib.PurePosixPath(info.filename).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(info, "r") as source, target.open("xb") as output:
                shutil.copyfileobj(source, output, 1024 * 1024)
    archive_path.unlink()
    content = json.loads((staging / "manifest.json").read_text(encoding="utf-8"))
    for item in content["files"]:
        relative = pathlib.PurePosixPath(item["path"])
        target = staging.joinpath(*relative.parts)
        body = target.read_bytes()
        if len(body) != item["sizeBytes"] or hashlib.sha256(body).hexdigest() != item["sha256"]:
            raise SystemExit(f"showcase resource integrity mismatch: {item['path']}")
    staging.replace(destination)
    staging = None
    print(json.dumps({"ok": True, "operation": "materialize-showcases", "destination": str(destination), "entries": manifest["entryCount"], "sha256": manifest["archiveSha256"]}, ensure_ascii=False))
finally:
    if staging is not None:
        shutil.rmtree(staging, ignore_errors=True)
PY
