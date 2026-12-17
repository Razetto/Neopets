#!/usr/bin/env python3

import hashlib
import json
import os
import re
from pathlib import Path

ROOT = Path(".")
THUMBS_DIR = Path("thumbs")
MANIFEST_PATH = THUMBS_DIR / "manifest.json"
HTML_TEMPLATE_PATH = Path("scripts/gallery.template.html")
OUTPUT_HTML_PATH = Path("index.html")

MAX_DEPTH = 2
THUMB_MAX_WIDTH = 300
PAGE_SIZE = 48
IGNORE = {
    ".git",
    ".github",
    "thumbs",
    "scripts",
    "index.html",
    "gallery.css",
    "gallery.js",
    "gallery.template.html",
}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif"}
PASSTHROUGH_EXTS = {".svg"}

try:
    from PIL import Image, ImageOps

    HAS_PIL = True
except ImportError:
    HAS_PIL = False


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest() -> dict[str, str]:
    if not MANIFEST_PATH.exists():
        return {}
    try:
        data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_manifest(manifest: dict[str, str]) -> None:
    THUMBS_DIR.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(
        json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8"
    )


def format_folder(rel_key: str) -> str:
    parent = Path(rel_key).parent.as_posix()
    return "." if parent in {"", "."} else parent


def make_thumbnail(
    src_path: Path,
    thumb_path: Path,
    old_manifest: dict[str, str],
    new_manifest: dict[str, str],
) -> str:
    ext = src_path.suffix.lower()
    rel_key = src_path.as_posix().lstrip("./")
    rel_src = "./" + rel_key

    if ext in PASSTHROUGH_EXTS or not HAS_PIL:
        return rel_src

    digest = file_sha256(src_path)
    new_manifest[rel_key] = digest

    # Skip resizing if the source content hash matches the cached manifest
    if (
        old_manifest.get(rel_key) == digest
        and thumb_path.exists()
        and thumb_path.stat().st_size > 0
    ):
        return "./" + thumb_path.as_posix().lstrip("./")

    thumb_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with Image.open(src_path) as im:
            im = ImageOps.exif_transpose(im)
            if im.width > THUMB_MAX_WIDTH:
                ratio = THUMB_MAX_WIDTH / float(im.width)
                new_height = max(1, int(round(im.height * ratio)))
                im = im.resize((THUMB_MAX_WIDTH, new_height), Image.Resampling.LANCZOS)

            if ext in {".jpg", ".jpeg"} and im.mode in {"RGBA", "LA", "P"}:
                im = im.convert("RGB")

            im.save(thumb_path, optimize=True)
        return "./" + thumb_path.as_posix().lstrip("./")
    except Exception:
        new_manifest.pop(rel_key, None)
        return rel_src


def cleanup_orphaned_thumbs(valid_keys: set[str]) -> None:
    if not THUMBS_DIR.exists():
        return

    expected_thumbs = {THUMBS_DIR / key for key in valid_keys}

    # Remove thumbnail files whose source images no longer exist
    for existing in THUMBS_DIR.rglob("*"):
        if existing.is_file() and existing != MANIFEST_PATH:
            if existing not in expected_thumbs:
                existing.unlink(missing_ok=True)

    # Remove empty directories inside thumbs
    for folder in sorted(THUMBS_DIR.rglob("*"), reverse=True):
        if folder.is_dir():
            try:
                folder.rmdir()
            except OSError:
                pass


def collect_folders(current: Path, depth: int) -> set[str]:
    if depth > MAX_DEPTH:
        return set()
    try:
        entries = list(os.scandir(current))
    except PermissionError:
        return set()

    found: set[str] = set()
    for entry in entries:
        if entry.name in IGNORE or not entry.is_dir():
            continue
        rel_path = Path(entry.path)
        rel_key = rel_path.as_posix().lstrip("./")
        if rel_key and rel_key != ".":
            found.add(rel_key)
        if depth < MAX_DEPTH:
            found.update(collect_folders(rel_path, depth + 1))
    return found


def collect_images(
    current: Path,
    depth: int,
    old_manifest: dict[str, str],
    new_manifest: dict[str, str],
) -> list[dict]:
    if depth > MAX_DEPTH:
        return []
    try:
        entries = list(os.scandir(current))
    except PermissionError:
        return []

    filtered = [e for e in entries if e.name not in IGNORE]
    images = []

    for entry in filtered:
        rel_path = Path(entry.path)
        rel_key = rel_path.as_posix().lstrip("./")
        rel_str = "./" + rel_key
        name = entry.name

        if entry.is_dir():
            if depth < MAX_DEPTH:
                images.extend(
                    collect_images(rel_path, depth + 1, old_manifest, new_manifest)
                )
        else:
            ext = Path(name).suffix.lower()
            if ext in IMAGE_EXTS or ext in PASSTHROUGH_EXTS:
                stat = entry.stat()
                folder = format_folder(rel_key)
                thumb_target = THUMBS_DIR / rel_path
                thumb_href = make_thumbnail(
                    rel_path, thumb_target, old_manifest, new_manifest
                )
                images.append(
                    {
                        "name": name,
                        "href": rel_str,
                        "thumb": thumb_href,
                        "folder": folder,
                        "mtime": stat.st_mtime,
                    }
                )

    return images


def safe_json_for_script(obj: object) -> str:
    # Prevent closing </script> tags inside embedded JSON
    return json.dumps(obj).replace("</", "<\/")


def render_html(images: list[dict], folders: list[str]) -> str:
    if not HTML_TEMPLATE_PATH.exists():
        raise FileNotFoundError(f"Missing HTML template: {HTML_TEMPLATE_PATH}")

    template = HTML_TEMPLATE_PATH.read_text(encoding="utf-8")
    payload = {
        "images": images,
        "folders": folders,
        "pageSize": PAGE_SIZE,
    }
    data_script = (
        '<script id="gallery-data">\n'
        f"  window.GALLERY_DATA = {safe_json_for_script(payload)};\n"
        "</script>"
    )

    rendered = template.replace("{{INITIAL_COUNT}}", str(len(images)))
    rendered, count = re.subn(
        r'<script id="gallery-data">.*?</script>',
        lambda _: data_script,
        rendered,
        count=1,
        flags=re.DOTALL,
    )
    if count == 0:
        rendered = rendered.replace("<!-- GALLERY_DATA_SCRIPT -->", data_script, 1)
    return rendered


def main() -> None:
    old_manifest = load_manifest()
    new_manifest: dict[str, str] = {}

    images = collect_images(ROOT, 1, old_manifest, new_manifest)
    cleanup_orphaned_thumbs(set(new_manifest.keys()))
    save_manifest(new_manifest)

    # Most recent first
    images.sort(key=lambda item: item["mtime"], reverse=True)

    folder_set = {"."} | collect_folders(ROOT, 1) | {img["folder"] for img in images}
    folders = sorted(folder_set)

    html_out = render_html(images, folders)
    OUTPUT_HTML_PATH.write_text(html_out, encoding="utf-8")


if __name__ == "__main__":
    main()
