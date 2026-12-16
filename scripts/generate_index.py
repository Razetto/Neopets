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

    # Remove empty directories inside thumbs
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
    filtered.sort(key=lambda e: (not e.is_dir(), e.name.lower()))

    images = []
    tree_nodes = []

    for entry in filtered:
        rel_path = Path(entry.path)
        rel_key = rel_path.as_posix().lstrip("./")
        rel_str = "./" + rel_key
        name = entry.name

        if entry.is_dir():
            children = (
                collect_entries(rel_path, depth + 1, old_manifest, new_manifest)
                if depth < MAX_DEPTH
                else ([], [])
            )
            sub_imgs, sub_tree = children
            images.extend(sub_imgs)
            tree_nodes.append(
                {
                    "type": "dir",
                    "name": name,
                    "path": rel_key,
                    "children": sub_tree,
                }
            )
        else:
            ext = Path(name).suffix.lower()
            stat = entry.stat()
            folder = format_folder(rel_key)
            is_image = ext in IMAGE_EXTS or ext in PASSTHROUGH_EXTS

            if is_image:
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

            tree_nodes.append(
                {
                    "type": "file",
                    "name": name,
                    "path": rel_key,
                    "href": rel_str,
                    "folder": folder,
                    "is_image": is_image,
                }
            )

    return images, tree_nodes


def render_tree_html(nodes: list[dict], is_root: bool = False) -> str:
    parts = ['<ul class="tree-list">']
    if is_root:
        parts.append(
            '<li class="tree-item">'
            '<button type="button" class="tree-btn active" data-folder="ALL">'
            '<span class="tree-icon">🗂️</span>'
            '<span class="tree-label">All Files (.)</span>'
            "</button></li>"
        )

    for node in nodes:
        esc_name = html.escape(node["name"])
        esc_path = html.escape(node["path"], quote=True)
        if node["type"] == "dir":
            child_html = render_tree_html(node["children"], is_root=False)
            parts.append(
                f'<li class="tree-item tree-dir">'
                f'<div class="tree-row">'
                f'<button type="button" class="tree-toggle" aria-label="Toggle folder">▾</button>'
                f'<button type="button" class="tree-btn" data-folder="{esc_path}">'
                f'<span class="tree-icon">📁</span>'
                f'<span class="tree-label">{esc_name}/</span>'
                f"</button></div>{child_html}</li>"
            )
        else:
            esc_href = html.escape(node["href"], quote=True)
            icon = "🖼️" if node["is_image"] else "📄"
            extra_cls = " tree-img-file" if node["is_image"] else ""
            parts.append(
                f'<li class="tree-item tree-file{extra_cls}">'
                f'<a class="tree-link" href="{esc_href}" data-img-href="{esc_href if node["is_image"] else ""}">'
                f'<span class="tree-icon">{icon}</span>'
                f'<span class="tree-label">{esc_name}</span>'
                f"</a></li>"
            )

    parts.append("</ul>")
    return "\n".join(parts)


old_manifest = load_manifest()
new_manifest: dict[str, str] = {}

images, tree_nodes = collect_entries(ROOT, 1, old_manifest, new_manifest)
cleanup_orphaned_thumbs(set(new_manifest.keys()))
save_manifest(new_manifest)

# Most recent first in the gallery
images.sort(key=lambda item: item["mtime"], reverse=True)

tree_html = render_tree_html(tree_nodes, is_root=True)
images_json = json.dumps(images)

page = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Image Gallery</title>
  <style>
    :root {{
      --bg: #141518;
      --sidebar-bg: #181a1f;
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
      z-index: 20;
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
      align-items: center;
      justify-content: space-between;
      padding: 14px 20px;
      background: rgba(20, 21, 24, 0.94);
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

    .current-path {{
      color: var(--muted);
      font-size: 0.85rem;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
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

    .layout {{
      display: grid;
      grid-template-columns: 280px minmax(0, 1fr);
      min-height: calc(100vh - 61px);
    }}

    aside {{
      background: var(--sidebar-bg);
      border-right: 1px solid var(--border);
      padding: 14px 10px;
      overflow-y: auto;
      position: sticky;
      top: 61px;
      max-height: calc(100vh - 61px);
    }}

    .sidebar-title {{
      font-size: 0.75rem;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--muted);
      padding: 0 8px 8px;
      font-weight: 700;
    }}

    .tree-list {{
      list-style: none;
      margin: 0;
      padding-left: 0;
    }}

    .tree-list .tree-list {{
      padding-left: 14px;
      border-left: 1px solid #262932;
      margin-left: 8px;
    }}

    .tree-item {{
      margin: 2px 0;
    }}

    .tree-row {{
      display: flex;
      align-items: center;
      gap: 2px;
    }}

    .tree-toggle {{
      width: 20px;
      height: 26px;
      padding: 0;
      border: none;
      background: transparent;
      color: var(--muted);
      font-size: 0.75rem;
      cursor: pointer;
      flex-shrink: 0;
    }}

    .tree-toggle:hover {{
      color: var(--text);
    }}

    .tree-btn, .tree-link {{
      flex: 1;
      display: flex;
      align-items: center;
      gap: 6px;
      width: 100%;
      padding: 5px 8px;
      border: 1px solid transparent;
      border-radius: 6px;
      background: transparent;
      color: var(--text);
      font-size: 0.84rem;
      text-align: left;
      text-decoration: none;
      cursor: pointer;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }}

    .tree-btn:hover, .tree-link:hover {{
      background: var(--surface-hover);
    }}

    .tree-btn.active {{
      background: rgba(27, 183, 110, 0.16);
      border-color: var(--accent);
      color: #6ee7b7;
      font-weight: 600;
    }}

    .tree-label {{
      overflow: hidden;
      text-overflow: ellipsis;
    }}

    .tree-dir.collapsed > .tree-list {{
      display: none;
    }}

    .tree-dir.collapsed .tree-toggle {{
      transform: rotate(-90deg);
    }}

    main {{
      padding: 20px;
      min-width: 0;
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

    @media (max-width: 820px) {{
      .layout {{
        grid-template-columns: 1fr;
      }}
      aside {{
        position: static;
        max-height: 260px;
        border-right: none;
        border-bottom: 1px solid var(--border);
      }}
    }}
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <span>Image Gallery</span>
      <span class="badge" id="count">{len(images)}</span>
      <span class="current-path" id="current-folder">/ (all folders)</span>
    </div>
    <input class="search" id="filter" type="search" placeholder="Filter by filename or folder...">
  </header>

  <div class="layout">
    <aside>
      <div class="sidebar-title">Directory Tree</div>
      {tree_html}
    </aside>

    <main>
      <div class="grid" id="grid"></div>
      <div class="pager" id="pager">
        <button class="load-more-btn" id="load-more" type="button">Load More</button>
        <div class="pager-status" id="pager-status"></div>
      </div>
    </main>
  </div>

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
    const PAGE_SIZE = {PAGE_SIZE};

    const grid = document.getElementById("grid");
    const filter = document.getElementById("filter");
    const count = document.getElementById("count");
    const currentFolderEl = document.getElementById("current-folder");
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

    function openLightbox(href, name) {{
      currentUrl = new URL(href, window.location.href).href;
      modalImg.src = href;
      modalImg.alt = name;
      modalTitle.textContent = href;
      openRaw.href = href;
      copyBtn.textContent = "Copy Link";
      dialog.showModal();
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
      card.addEventListener("click", () => openLightbox(item.href, item.name));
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

    function matchesFolder(imgFolder, selected) {{
      if (selected === "ALL") return true;
      return imgFolder === selected || imgFolder.startsWith(selected + "/");
    }}

    function applyFilters() {{
      const q = filter.value.trim().toLowerCase();
      currentFolderEl.textContent = activeFolder === "ALL" ? "/ (all folders)" : `/${{activeFolder}}`;
      const matches = IMAGES.filter(img => {{
        const folderOk = matchesFolder(img.folder, activeFolder);
        const textOk = !q || img.name.toLowerCase().includes(q) || img.href.toLowerCase().includes(q);
        return folderOk && textOk;
      }});
      resetAndRender(matches);
    }}

    for (const toggle of document.querySelectorAll(".tree-toggle")) {{
      toggle.addEventListener("click", () => {{
        toggle.closest(".tree-dir").classList.toggle("collapsed");
      }});
    }}

    for (const btn of document.querySelectorAll(".tree-btn")) {{
      btn.addEventListener("click", () => {{
        for (const el of document.querySelectorAll(".tree-btn")) {{
          el.classList.remove("active");
        }}
        btn.classList.add("active");
        activeFolder = btn.dataset.folder || "ALL";
        applyFilters();
      }});
    }}

    for (const link of document.querySelectorAll(".tree-img-file .tree-link")) {{
      link.addEventListener("click", (e) => {{
        e.preventDefault();
        const href = link.getAttribute("href");
        const name = link.textContent.trim();
        openLightbox(href, name);
      }});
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

    applyFilters();
  </script>
</body>
</html>
"""

Path("index.html").write_text(page, encoding="utf-8")
