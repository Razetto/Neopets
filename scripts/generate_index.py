#!/usr/bin/env python3

import hashlib
import html
import json
import os
from pathlib import Path

ROOT = Path(".")
THUMBS_DIR = Path("thumbs")
MANIFEST_PATH = THUMBS_DIR / "manifest.json"
MAX_DEPTH = 2
THUMB_MAX_WIDTH = 300
PAGE_SIZE = 48
IGNORE = {".git", ".github", "thumbs", "scripts", "index.html"}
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

    # Remove empty directories inside .thumbs
    for folder in sorted(THUMBS_DIR.rglob("*"), reverse=True):
        if folder.is_dir():
            try:
                folder.rmdir()
            except OSError:
                pass


def collect_entries(
    current: Path,
    depth: int,
    old_manifest: dict[str, str],
    new_manifest: dict[str, str],
):
    if depth > MAX_DEPTH:
        return [], []
    try:
        entries = list(os.scandir(current))
    except PermissionError:
        return [], []

    filtered = [e for e in entries if e.name not in IGNORE]
    images = []
    other_files = []

    for entry in filtered:
        rel_path = Path(entry.path)
        rel_key = rel_path.as_posix().lstrip("./")
        rel_str = "./" + rel_key
        if entry.is_dir():
            if depth < MAX_DEPTH:
                sub_imgs, sub_others = collect_entries(
                    rel_path, depth + 1, old_manifest, new_manifest
                )
                images.extend(sub_imgs)
                other_files.extend(sub_others)
        else:
            name = entry.name
            ext = Path(name).suffix.lower()
            stat = entry.stat()
            folder = format_folder(rel_key)

            if ext in IMAGE_EXTS or ext in PASSTHROUGH_EXTS:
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
            else:
                other_files.append(
                    {
                        "name": name,
                        "href": rel_str,
                        "folder": folder,
                        "mtime": stat.st_mtime,
                    }
                )

    return images, other_files


old_manifest = load_manifest()
new_manifest: dict[str, str] = {}

images, other_files = collect_entries(ROOT, 1, old_manifest, new_manifest)
cleanup_orphaned_thumbs(set(new_manifest.keys()))
save_manifest(new_manifest)

# Most recent first
images.sort(key=lambda item: item["mtime"], reverse=True)
other_files.sort(key=lambda item: item["mtime"], reverse=True)

folders = sorted({img["folder"] for img in images})
images_json = json.dumps(images)
folders_json = json.dumps(folders)

other_html = ""
if other_files:
    rows = "\n".join(
        f'<li><a href="{html.escape(f["href"], quote=True)}">{html.escape(f["name"])}</a> '
        f'<span class="meta">{html.escape(f["folder"])}</span></li>'
        for f in other_files
    )
    other_html = f"""
    <section class="other-files">
      <h2>Other Files</h2>
      <ul>{rows}</ul>
    </section>
    """

page = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Image Gallery</title>
  <style>
    :root {{
      --bg: #141518;
      --surface: #1e2025;
      --surface-hover: #272a30;
      --border: #2e323b;
      --text: #f3f4f6;
      --muted: #9ca3af;
      --accent: #1bb76e;
    }}

    * {{
      box-sizing: border-box;
    }}

    body {{
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    }}

    header {{
      position: sticky;
      top: 0;
      z-index: 10;
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
      align-items: center;
      justify-content: space-between;
      padding: 14px 20px;
      background: rgba(20, 21, 24, 0.92);
      backdrop-filter: blur(8px);
      border-bottom: 1px solid var(--border);
    }}

    .brand {{
      display: flex;
      align-items: center;
      gap: 10px;
      font-weight: 700;
      font-size: 1.05rem;
    }}

    .badge {{
      background: var(--accent);
      color: #0b1410;
      font-size: 0.75rem;
      font-weight: 700;
      padding: 2px 8px;
      border-radius: 999px;
    }}

    .search {{
      min-width: 220px;
      padding: 8px 12px;
      border-radius: 6px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      font-size: 0.9rem;
    }}

    main {{
      max-width: 1400px;
      margin: 0 auto;
      padding: 20px;
    }}

    .folder-bar {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-bottom: 18px;
    }}

    .folder-btn {{
      padding: 6px 12px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      font-size: 0.82rem;
      cursor: pointer;
    }}

    .folder-btn:hover {{
      border-color: var(--accent);
    }}

    .folder-btn.active {{
      background: var(--accent);
      color: #0b1410;
      border-color: var(--accent);
      font-weight: 700;
    }}

    .grid {{
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
      gap: 16px;
    }}

    .card {{
      display: flex;
      flex-direction: column;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 8px;
      overflow: hidden;
      cursor: pointer;
      transition: transform 0.14s ease, border-color 0.14s ease, background 0.14s ease;
    }}

    .card:hover {{
      transform: translateY(-2px);
      border-color: var(--accent);
      background: var(--surface-hover);
    }}

    .thumb-wrap {{
      width: 100%;
      aspect-ratio: 4 / 3;
      background: #0e0f12;
      overflow: hidden;
    }}

    .thumb-wrap img {{
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
    }}

    .caption {{
      padding: 10px 12px 4px;
      font-size: 0.85rem;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }}

    .subcaption {{
      padding: 0 12px 10px;
      font-size: 0.75rem;
      color: var(--muted);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }}

    .meta {{
      color: var(--muted);
      font-size: 0.78rem;
      margin-left: 6px;
    }}

    .pager {{
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 10px;
      margin-top: 28px;
    }}

    .load-more-btn {{
      padding: 10px 20px;
      border-radius: 8px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      font-size: 0.9rem;
      font-weight: 600;
      cursor: pointer;
    }}

    .load-more-btn:hover {{
      border-color: var(--accent);
      background: var(--surface-hover);
    }}

    .pager-status {{
      color: var(--muted);
      font-size: 0.85rem;
    }}

    .other-files {{
      margin-top: 36px;
      padding-top: 20px;
      border-top: 1px solid var(--border);
    }}

    .other-files h2 {{
      font-size: 1rem;
      margin: 0 0 10px;
      color: var(--muted);
    }}

    .other-files ul {{
      margin: 0;
      padding-left: 18px;
      line-height: 1.7;
    }}

    .other-files a {{
      color: var(--text);
      text-decoration: none;
    }}

    .other-files a:hover {{
      text-decoration: underline;
    }}

    dialog {{
      width: min(92vw, 980px);
      max-height: 90vh;
      padding: 0;
      border: 1px solid var(--border);
      border-radius: 10px;
      background: var(--surface);
      color: var(--text);
    }}

    dialog::backdrop {{
      background: rgba(0, 0, 0, 0.78);
    }}

    .modal-head {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 12px 16px;
      border-bottom: 1px solid var(--border);
      font-size: 0.9rem;
    }}

    .modal-actions {{
      display: flex;
      gap: 8px;
      align-items: center;
    }}

    button, .link-btn {{
      padding: 6px 10px;
      border-radius: 6px;
      border: 1px solid var(--border);
      background: var(--bg);
      color: var(--text);
      font-size: 0.8rem;
      text-decoration: none;
      cursor: pointer;
    }}

    button:hover, .link-btn:hover {{
      border-color: var(--accent);
    }}

    .modal-body {{
      padding: 16px;
      display: flex;
      justify-content: center;
      align-items: center;
      background: #0e0f12;
    }}

    .modal-body img {{
      max-width: 100%;
      max-height: 72vh;
      object-fit: contain;
      border-radius: 4px;
    }}
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <span>Image Gallery</span>
      <span class="badge" id="count">{len(images)}</span>
    </div>
    <input class="search" id="filter" type="search" placeholder="Filter by filename or folder...">
  </header>

  <main>
    <div class="folder-bar" id="folder-bar"></div>
    <div class="grid" id="grid"></div>
    <div class="pager" id="pager">
      <button class="load-more-btn" id="load-more" type="button">Load More</button>
      <div class="pager-status" id="pager-status"></div>
    </div>
    {other_html}
  </main>

  <dialog id="lightbox">
    <div class="modal-head">
      <span id="modal-title"></span>
      <div class="modal-actions">
        <button id="copy-link" type="button">Copy Link</button>
        <a class="link-btn" id="open-raw" target="_blank" rel="noopener">Open Original</a>
        <button id="close-modal" type="button">Close</button>
      </div>
    </div>
    <div class="modal-body">
      <img id="modal-img" alt="">
    </div>
  </dialog>

  <script>
    const IMAGES = {images_json};
    const FOLDERS = {folders_json};
    const PAGE_SIZE = {PAGE_SIZE};

    const folderBar = document.getElementById("folder-bar");
    const grid = document.getElementById("grid");
    const filter = document.getElementById("filter");
    const count = document.getElementById("count");
    const loadMoreBtn = document.getElementById("load-more");
    const pagerStatus = document.getElementById("pager-status");
    const dialog = document.getElementById("lightbox");
    const modalImg = document.getElementById("modal-img");
    const modalTitle = document.getElementById("modal-title");
    const openRaw = document.getElementById("open-raw");
    const copyBtn = document.getElementById("copy-link");
    const closeBtn = document.getElementById("close-modal");

    let activeFolder = "ALL";
    let filteredItems = IMAGES.slice();
    let renderedCount = 0;
    let currentUrl = "";

    function buildFolderButtons() {{
      folderBar.innerHTML = "";
      const allBtn = document.createElement("button");
      allBtn.type = "button";
      allBtn.className = "folder-btn" + (activeFolder === "ALL" ? " active" : "");
      allBtn.textContent = "All Folders";
      allBtn.addEventListener("click", () => {{
        activeFolder = "ALL";
        buildFolderButtons();
        applyFilters();
      }});
      folderBar.appendChild(allBtn);

      for (const folder of FOLDERS) {{
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "folder-btn" + (activeFolder === folder ? " active" : "");
        btn.textContent = folder === "." ? "Root (/)" : folder;
        btn.addEventListener("click", () => {{
          activeFolder = folder;
          buildFolderButtons();
          applyFilters();
        }});
        folderBar.appendChild(btn);
      }}
    }}

    function createCard(item) {{
      const card = document.createElement("article");
      card.className = "card";
      card.innerHTML = `
        <div class="thumb-wrap">
          <img src="${{item.thumb}}" alt="${{item.name}}" loading="lazy">
        </div>
        <div class="caption" title="${{item.href}}">${{item.name}}</div>
        <div class="subcaption">${{item.folder === "." ? "/" : item.folder}}</div>
      `;
      card.addEventListener("click", () => {{
        currentUrl = new URL(item.href, window.location.href).href;
        modalImg.src = item.href;
        modalImg.alt = item.name;
        modalTitle.textContent = item.href;
        openRaw.href = item.href;
        copyBtn.textContent = "Copy Link";
        dialog.showModal();
      }});
      return card;
    }}

    function updatePager() {{
      const total = filteredItems.length;
      count.textContent = total;
      pagerStatus.textContent = total === 0
        ? "No matching images."
        : `Showing ${{renderedCount}} of ${{total}} images`;
      loadMoreBtn.style.display = renderedCount < total ? "inline-block" : "none";
    }}

    function appendNextBatch() {{
      const nextSlice = filteredItems.slice(renderedCount, renderedCount + PAGE_SIZE);
      const fragment = document.createDocumentFragment();
      for (const item of nextSlice) {{
        fragment.appendChild(createCard(item));
      }}
      grid.appendChild(fragment);
      renderedCount += nextSlice.length;
      updatePager();
    }}

    function resetAndRender(items) {{
      filteredItems = items;
      renderedCount = 0;
      grid.innerHTML = "";
      appendNextBatch();
    }}

    function applyFilters() {{
      const q = filter.value.trim().toLowerCase();
      const matches = IMAGES.filter(img => {{
        const folderOk = activeFolder === "ALL" || img.folder === activeFolder;
        const textOk = !q || img.name.toLowerCase().includes(q) || img.href.toLowerCase().includes(q);
        return folderOk && textOk;
      }});
      resetAndRender(matches);
    }}

    loadMoreBtn.addEventListener("click", appendNextBatch);
    filter.addEventListener("input", applyFilters);

    copyBtn.addEventListener("click", async () => {{
      if (!currentUrl) return;
      try {{
        await navigator.clipboard.writeText(currentUrl);
        copyBtn.textContent = "Copied";
      }} catch {{
        copyBtn.textContent = "Failed";
      }}
    }});

    closeBtn.addEventListener("click", () => dialog.close());
    dialog.addEventListener("click", (e) => {{
      if (e.target === dialog) dialog.close();
    }});

    buildFolderButtons();
    applyFilters();
  </script>
</body>
</html>
"""

Path("index.html").write_text(page, encoding="utf-8")
