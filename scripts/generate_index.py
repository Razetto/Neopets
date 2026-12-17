#!/usr/bin/env python3

import hashlib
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


old_manifest = load_manifest()
new_manifest: dict[str, str] = {}

images = collect_images(ROOT, 1, old_manifest, new_manifest)
cleanup_orphaned_thumbs(set(new_manifest.keys()))
save_manifest(new_manifest)

# Most recent first
images.sort(key=lambda item: item["mtime"], reverse=True)

folder_set = {"."} | collect_folders(ROOT, 1) | {img["folder"] for img in images}
folders = sorted(folder_set)
images_json = json.dumps(images)
folders_json = json.dumps(folders)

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
      --danger: #ef4444;
      --warn: #f59e0b;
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
      flex-wrap: wrap;
      align-items: center;
      gap: 10px;
      font-weight: 700;
      font-size: 1.05rem;
    }}

    .header-controls {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
    }}

    .header-actions {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
    }}

    .access-pill {{
      font-size: 0.75rem;
      padding: 4px 10px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--muted);
      font-weight: 500;
    }}

    .access-pill.granted {{
      border-color: var(--accent);
      color: #6ee7b7;
      background: rgba(27, 183, 110, 0.14);
    }}

    .workflow-box {{
      display: none;
      align-items: center;
      gap: 8px;
      padding: 4px 10px;
      border-radius: 8px;
      border: 1px solid var(--border);
      background: var(--surface);
      font-size: 0.76rem;
    }}

    .workflow-box.visible {{
      display: inline-flex;
    }}

    .workflow-tag {{
      font-size: 0.72rem;
      font-weight: 700;
      padding: 2px 8px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: var(--bg);
      color: var(--muted);
      white-space: nowrap;
    }}

    .workflow-tag.running {{
      border-color: rgba(245, 158, 11, 0.55);
      color: #fcd34d;
      background: rgba(245, 158, 11, 0.14);
    }}

    .workflow-tag.success {{
      border-color: rgba(27, 183, 110, 0.55);
      color: #6ee7b7;
      background: rgba(27, 183, 110, 0.14);
    }}

    .workflow-tag.failed {{
      border-color: rgba(239, 68, 68, 0.65);
      color: #fca5a5;
      background: rgba(239, 68, 68, 0.18);
    }}

    .progress-track {{
      position: relative;
      width: 92px;
      height: 7px;
      border-radius: 999px;
      background: #0e0f12;
      border: 1px solid var(--border);
      overflow: hidden;
      display: none;
    }}

    .progress-track.active {{
      display: block;
    }}

    .progress-bar {{
      position: absolute;
      top: 0;
      left: -40%;
      width: 40%;
      height: 100%;
      border-radius: 999px;
      background: var(--warn);
      animation: progress-indeterminate 1.25s infinite ease-in-out;
    }}

    @keyframes progress-indeterminate {{
      0% {{
        left: -40%;
      }}
      100% {{
        left: 100%;
      }}
    }}

    .mini-btn {{
      padding: 3px 8px;
      font-size: 0.72rem;
      border-radius: 6px;
    }}

    .sidebar-toggle,
    .action-btn {{
      padding: 6px 12px;
      border-radius: 6px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      font-size: 0.82rem;
      font-weight: 600;
      cursor: pointer;
      transition: border-color 0.14s ease, background 0.14s ease;
    }}

    .sidebar-toggle:hover,
    .action-btn:hover {{
      border-color: var(--accent);
      background: var(--surface-hover);
    }}

    .action-btn.primary {{
      background: var(--accent);
      color: #0b1410;
      border-color: var(--accent);
    }}

    .danger-btn {{
      border-color: rgba(239, 68, 68, 0.5);
      color: #fca5a5;
    }}

    .danger-btn:hover {{
      border-color: var(--danger);
      background: rgba(239, 68, 68, 0.16);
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
      font-weight: 400;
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
      grid-template-columns: 240px minmax(0, 1fr);
      min-height: calc(100vh - 61px);
      transition: grid-template-columns 0.18s ease;
    }}

    .layout.sidebar-collapsed {{
      grid-template-columns: 0px minmax(0, 1fr);
    }}

    aside {{
      background: var(--sidebar-bg);
      border-right: 1px solid var(--border);
      padding: 16px 12px;
      position: sticky;
      top: 61px;
      max-height: calc(100vh - 61px);
      overflow-y: auto;
      overflow-x: hidden;
    }}

    .layout.sidebar-collapsed aside {{
      padding: 0;
      border-right-width: 0;
      pointer-events: none;
    }}

    .sidebar-header {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      padding: 0 4px 10px;
    }}

    .sidebar-title {{
      font-size: 0.75rem;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--muted);
      font-weight: 700;
      white-space: nowrap;
    }}

    .folder-controls {{
      display: flex;
      align-items: center;
      gap: 4px;
    }}

    .folder-action-btn {{
      padding: 3px 7px;
      font-size: 0.72rem;
      border-radius: 6px;
    }}

    .folder-list {{
      display: flex;
      flex-direction: column;
      gap: 8px;
    }}

    .folder-btn {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      width: 100%;
      padding: 8px 12px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      font-size: 0.82rem;
      text-align: left;
      cursor: pointer;
      transition: border-color 0.14s ease, background 0.14s ease;
    }}

    .folder-btn:hover {{
      border-color: var(--accent);
      background: var(--surface-hover);
    }}

    .folder-btn.active {{
      background: var(--accent);
      color: #0b1410;
      border-color: var(--accent);
      font-weight: 700;
    }}

    .folder-name {{
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }}

    .folder-count {{
      font-size: 0.74rem;
      opacity: 0.85;
      flex-shrink: 0;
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

    dialog#settings-dialog {{
      width: min(92vw, 500px);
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
      flex-wrap: wrap;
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

    .settings-body {{
      background: var(--surface);
      flex-direction: column;
      gap: 12px;
      align-items: stretch;
    }}

    @media (max-width: 820px) {{
      .layout,
      .layout.sidebar-collapsed {{
        grid-template-columns: 1fr;
      }}
      aside {{
        position: static;
        max-height: 320px;
        border-right: none;
        border-bottom: 1px solid var(--border);
      }}
      .layout.sidebar-collapsed aside {{
        display: none;
      }}
      .folder-list {{
        flex-direction: row;
        flex-wrap: wrap;
      }}
      .folder-btn {{
        width: auto;
      }}
    }}
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <button type="button" class="sidebar-toggle" id="toggle-sidebar" aria-expanded="true">☰ Folders</button>
      <span>Image Gallery</span>
      <span class="badge" id="count">{len(images)}</span>
      <span class="current-path" id="current-folder">All Folders</span>
    </div>

    <div class="header-controls">
      <div class="header-actions">
        <div class="workflow-box" id="workflow-box" title="Latest GitHub Actions workflow status">
          <span class="workflow-tag" id="workflow-tag">Actions: Idle</span>
          <div class="progress-track" id="workflow-progress-track">
            <div class="progress-bar"></div>
          </div>
          <button type="button" class="mini-btn" id="refresh-workflow-btn" title="Refresh workflow status">↻</button>
          <button type="button" class="danger-btn mini-btn" id="rerun-workflow-btn" style="display:none;">Re-run</button>
        </div>
        <span class="access-pill" id="access-status">Read-only</span>
        <button type="button" class="action-btn" id="open-settings">⚙️ Settings</button>
        <button type="button" class="action-btn" id="open-new-folder" style="display:none;">+ Folder</button>
        <button type="button" class="action-btn primary" id="open-upload" style="display:none;">⬆ Upload</button>
        <input type="file" id="file-input" accept="image/*" multiple hidden>
      </div>
      <input class="search" id="filter" type="search" placeholder="Filter by filename or folder...">
    </div>
  </header>

  <div class="layout" id="layout">
    <aside>
      <div class="sidebar-header">
        <div class="sidebar-title">Folders</div>
        <div class="folder-controls">
          <button type="button" class="folder-action-btn" id="rename-folder-btn" style="display:none;">✏️ Rename</button>
          <button type="button" class="danger-btn folder-action-btn" id="delete-folder-btn" style="display:none;">🗑 Delete</button>
        </div>
      </div>
      <div class="folder-list" id="folder-list"></div>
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
        <button id="rename-image-btn" type="button" style="display:none;">Rename</button>
        <button class="danger-btn" id="delete-image-btn" type="button" style="display:none;">Delete</button>
        <button id="close-modal" type="button">Close</button>
      </div>
    </div>
    <div class="modal-body">
      <img id="modal-img" alt="">
    </div>
  </dialog>

  <dialog id="settings-dialog">
    <div class="modal-head">
      <span>Gallery Settings &amp; Repository Access</span>
      <button type="button" id="close-settings">Close</button>
    </div>
    <div class="modal-body settings-body">
      <p style="margin:0;font-size:0.84rem;color:var(--muted);">
        Enter a GitHub Personal Access Token with <strong>Contents (read &amp; write)</strong> and <strong>Actions (read &amp; write)</strong> access to commit changes and monitor/re-run workflows on <code>main</code>.
      </p>

      <label style="font-size:0.8rem;color:var(--muted);">
        GitHub Token
        <input id="pat-input" type="password" class="search" style="width:100%;margin-top:4px;" placeholder="github_pat_... or ghp_...">
      </label>

      <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
        <label style="font-size:0.8rem;color:var(--muted);">
          Repo Owner
          <input id="repo-owner-input" type="text" class="search" style="width:100%;margin-top:4px;" placeholder="owner">
        </label>
        <label style="font-size:0.8rem;color:var(--muted);">
          Repo Name
          <input id="repo-name-input" type="text" class="search" style="width:100%;margin-top:4px;" placeholder="repo">
        </label>
      </div>

      <label style="display:flex;align-items:center;gap:8px;font-size:0.84rem;color:var(--text);cursor:pointer;">
        <input id="public-computer-checkbox" type="checkbox" checked>
        <span>Public computer (store in <code>sessionStorage</code> instead of <code>localStorage</code>)</span>
      </label>

      <div id="check-result" style="font-size:0.82rem;color:var(--muted);min-height:18px;"></div>

      <div style="display:flex;gap:8px;justify-content:space-between;flex-wrap:wrap;">
        <button type="button" id="clear-settings">Clear Saved</button>
        <div style="display:flex;gap:8px;">
          <button type="button" id="check-access-btn">Check Access</button>
          <button type="button" id="save-settings-btn">Save</button>
        </div>
      </div>
    </div>
  </dialog>

  <script>
    const IMAGES = {images_json};
    const FOLDERS = {folders_json};
    const PAGE_SIZE = {PAGE_SIZE};
    const SIDEBAR_STORAGE_KEY = "repo_gallery_sidebar_collapsed";
    const BRANCH = "main";
    const AUTH_STORAGE_KEY = "repo_gallery_auth_state_v1";

    const layout = document.getElementById("layout");
    const toggleSidebarBtn = document.getElementById("toggle-sidebar");
    const folderList = document.getElementById("folder-list");
    const renameFolderBtn = document.getElementById("rename-folder-btn");
    const deleteFolderBtn = document.getElementById("delete-folder-btn");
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
    const renameImageBtn = document.getElementById("rename-image-btn");
    const deleteImageBtn = document.getElementById("delete-image-btn");
    const copyBtn = document.getElementById("copy-link");
    const closeBtn = document.getElementById("close-modal");

    const workflowBox = document.getElementById("workflow-box");
    const workflowTag = document.getElementById("workflow-tag");
    const workflowProgressTrack = document.getElementById("workflow-progress-track");
    const refreshWorkflowBtn = document.getElementById("refresh-workflow-btn");
    const rerunWorkflowBtn = document.getElementById("rerun-workflow-btn");

    const settingsDialog = document.getElementById("settings-dialog");
    const openSettingsBtn = document.getElementById("open-settings");
    const closeSettingsBtn = document.getElementById("close-settings");
    const patInput = document.getElementById("pat-input");
    const repoOwnerInput = document.getElementById("repo-owner-input");
    const repoNameInput = document.getElementById("repo-name-input");
    const publicComputerCheckbox = document.getElementById("public-computer-checkbox");
    const checkAccessBtn = document.getElementById("check-access-btn");
    const saveSettingsBtn = document.getElementById("save-settings-btn");
    const clearSettingsBtn = document.getElementById("clear-settings");
    const checkResultEl = document.getElementById("check-result");
    const accessStatusEl = document.getElementById("access-status");
    const newFolderBtn = document.getElementById("open-new-folder");
    const uploadBtn = document.getElementById("open-upload");
    const fileInput = document.getElementById("file-input");

    let activeFolder = "ALL";
    let filteredItems = IMAGES.slice();
    let renderedCount = 0;
    let currentUrl = "";
    let currentImageItem = null;
    let latestRun = null;
    let workflowPollTimer = null;

    function inferRepoFromUrl() {{
      const hostParts = window.location.hostname.split(".");
      const owner = hostParts.length >= 3 ? hostParts[0] : "";
      const pathParts = window.location.pathname.split("/").filter(Boolean);
      const repo = pathParts.length >= 1 ? pathParts[0] : "";
      return {{ owner, repo }};
    }}

    const inferredRepo = inferRepoFromUrl();

    function defaultAuthState() {{
      return {{
        token: "",
        owner: inferredRepo.owner,
        repo: inferredRepo.repo,
        hasAccess: false,
        user: "",
        role: "",
        checkedAt: null,
        publicComputer: true
      }};
    }}

    function loadAuthState() {{
      let sessionRaw = null;
      let localRaw = null;

      try {{
        sessionRaw = sessionStorage.getItem(AUTH_STORAGE_KEY);
      }} catch {{}}

      try {{
        localRaw = localStorage.getItem(AUTH_STORAGE_KEY);
      }} catch {{}}

      if (sessionRaw) {{
        try {{
          const parsed = JSON.parse(sessionRaw);
          return {{
            ...defaultAuthState(),
            ...parsed,
            owner: parsed.owner || inferredRepo.owner,
            repo: parsed.repo || inferredRepo.repo,
            hasAccess: Boolean(parsed.hasAccess),
            publicComputer: parsed.publicComputer !== undefined ? Boolean(parsed.publicComputer) : true
          }};
        }} catch {{
          return defaultAuthState();
        }}
      }}

      if (localRaw) {{
        try {{
          const parsed = JSON.parse(localRaw);
          return {{
            ...defaultAuthState(),
            ...parsed,
            owner: parsed.owner || inferredRepo.owner,
            repo: parsed.repo || inferredRepo.repo,
            hasAccess: Boolean(parsed.hasAccess),
            publicComputer: false
          }};
        }} catch {{
          return {{ ...defaultAuthState(), publicComputer: false }};
        }}
      }}

      return defaultAuthState();
    }}

    function saveAuthState(nextState) {{
      const serialized = JSON.stringify(nextState);
      try {{
        if (nextState.publicComputer) {{
          sessionStorage.setItem(AUTH_STORAGE_KEY, serialized);
          localStorage.removeItem(AUTH_STORAGE_KEY);
        }} else {{
          localStorage.setItem(AUTH_STORAGE_KEY, serialized);
          sessionStorage.removeItem(AUTH_STORAGE_KEY);
        }}
      }} catch {{}}
    }}

    function clearStoredAuthState() {{
      try {{
        localStorage.removeItem(AUTH_STORAGE_KEY);
        sessionStorage.removeItem(AUTH_STORAGE_KEY);
      }} catch {{}}
    }}

    let authState = loadAuthState();

    function setSidebarCollapsed(collapsed) {{
      layout.classList.toggle("sidebar-collapsed", collapsed);
      toggleSidebarBtn.setAttribute("aria-expanded", String(!collapsed));
      try {{
        localStorage.setItem(SIDEBAR_STORAGE_KEY, collapsed ? "1" : "0");
      }} catch {{}}
    }}

    try {{
      if (localStorage.getItem(SIDEBAR_STORAGE_KEY) === "1") {{
        setSidebarCollapsed(true);
      }}
    }} catch {{}}

    toggleSidebarBtn.addEventListener("click", () => {{
      const isCollapsed = layout.classList.contains("sidebar-collapsed");
      setSidebarCollapsed(!isCollapsed);
    }});

    function stopWorkflowPolling() {{
      if (workflowPollTimer) {{
        clearInterval(workflowPollTimer);
        workflowPollTimer = null;
      }}
    }}

    function ensureWorkflowPolling(isRunning) {{
      stopWorkflowPolling();
      if (isRunning && authState.token && authState.owner && authState.repo) {{
        workflowPollTimer = setInterval(() => {{
          fetchLatestWorkflowRun(false);
        }}, 5000);
      }}
    }}

    function renderWorkflowUI(run) {{
      const canUseActions = Boolean(authState.token && authState.owner && authState.repo);
      workflowBox.classList.toggle("visible", canUseActions);
      if (!canUseActions) {{
        stopWorkflowPolling();
        return;
      }}

      workflowTag.classList.remove("running", "success", "failed");
      workflowProgressTrack.classList.remove("active");
      rerunWorkflowBtn.style.display = "none";

      if (!run) {{
        workflowTag.textContent = "Actions: No runs";
        workflowBox.title = `No workflow runs found on branch "${{BRANCH}}"`;
        ensureWorkflowPolling(false);
        return;
      }}

      const runLabel = run.name || "Workflow";
      const runNum = run.run_number ? `#${{run.run_number}}` : "";
      workflowBox.title = `${{runLabel}} ${{runNum}} (${{run.status}}${{run.conclusion ? ": " + run.conclusion : ""}})`;

      if (run.status === "queued" || run.status === "in_progress") {{
        const stateText = run.status === "queued" ? "Queued" : "Building";
        workflowTag.textContent = `${{stateText}} ${{runNum}}`;
        workflowTag.classList.add("running");
        workflowProgressTrack.classList.add("active");
        ensureWorkflowPolling(true);
        return;
      }}

      ensureWorkflowPolling(false);

      if (run.conclusion === "failure" || run.conclusion === "timed_out" || run.conclusion === "startup_failure") {{
        workflowTag.textContent = `Failed ${{runNum}}`;
        workflowTag.classList.add("failed");
        rerunWorkflowBtn.style.display = "inline-block";
        rerunWorkflowBtn.disabled = false;
        rerunWorkflowBtn.textContent = "Re-run";
      }} else if (run.conclusion === "success") {{
        workflowTag.textContent = `Success ${{runNum}}`;
        workflowTag.classList.add("success");
      }} else {{
        const label = run.conclusion || run.status || "Done";
        workflowTag.textContent = `${{label}} ${{runNum}}`;
        if (authState.hasAccess) {{
          rerunWorkflowBtn.style.display = "inline-block";
          rerunWorkflowBtn.disabled = false;
          rerunWorkflowBtn.textContent = "Re-run";
        }}
      }}
    }}

    async function fetchLatestWorkflowRun(showErrorInTag = false) {{
      if (!authState.token || !authState.owner || !authState.repo) {{
        renderWorkflowUI(null);
        return;
      }}

      const url = `${{repoBaseUrl()}}/actions/runs?branch=${{encodeURIComponent(BRANCH)}}&per_page=1`;
      try {{
        const res = await fetch(url, {{ headers: ghHeaders(false) }});
        if (!res.ok) {{
          if (showErrorInTag) {{
            workflowTag.classList.remove("running", "success");
            workflowTag.classList.add("failed");
            workflowTag.textContent = `Actions (${{res.status}})`;
          }}
          return;
        }}
        const data = await res.json();
        const runs = Array.isArray(data.workflow_runs) ? data.workflow_runs : [];
        latestRun = runs[0] || null;
        renderWorkflowUI(latestRun);
      }} catch {{
        if (showErrorInTag) {{
          workflowTag.classList.remove("running", "success");
          workflowTag.classList.add("failed");
          workflowTag.textContent = "Actions error";
        }}
      }}
    }}

    async function rerunLatestWorkflow() {{
      if (!latestRun || !latestRun.id) {{
        await fetchLatestWorkflowRun(true);
        if (!latestRun || !latestRun.id) {{
          alert("No workflow run available to re-run.");
          return;
        }}
      }}

      rerunWorkflowBtn.disabled = true;
      rerunWorkflowBtn.textContent = "Starting...";

      try {{
        const res = await fetch(
          `${{repoBaseUrl()}}/actions/runs/${{encodeURIComponent(latestRun.id)}}/rerun`,
          {{
            method: "POST",
            headers: ghHeaders(true)
          }}
        );
        if (!res.ok) {{
          const err = await res.json().catch(() => ({{}}));
          throw new Error(err.message || `Re-run failed (${{res.status}})`);
        }}

        workflowTag.classList.remove("failed", "success");
        workflowTag.classList.add("running");
        workflowTag.textContent = "Queued...";
        workflowProgressTrack.classList.add("active");
        rerunWorkflowBtn.style.display = "none";

        setTimeout(() => fetchLatestWorkflowRun(false), 1200);
        ensureWorkflowPolling(true);
      }} catch (err) {{
        alert(`Re-run failed: ${{err.message}}`);
        rerunWorkflowBtn.disabled = false;
        rerunWorkflowBtn.textContent = "Re-run";
      }}
    }}

    refreshWorkflowBtn.addEventListener("click", () => fetchLatestWorkflowRun(true));
    rerunWorkflowBtn.addEventListener("click", rerunLatestWorkflow);

    function syncFolderActionButtons() {{
      const allowed = Boolean(authState.hasAccess && authState.token);
      const canModifySelectedFolder = allowed && activeFolder !== "ALL" && activeFolder !== ".";
      renameFolderBtn.style.display = canModifySelectedFolder ? "inline-block" : "none";
      deleteFolderBtn.style.display = canModifySelectedFolder ? "inline-block" : "none";
      if (canModifySelectedFolder) {{
        renameFolderBtn.title = `Rename folder "${{activeFolder}}"`;
        deleteFolderBtn.title = `Delete folder "${{activeFolder}}"`;
      }}
    }}

    function syncAccessUI() {{
      const allowed = Boolean(authState.hasAccess && authState.token);
      newFolderBtn.style.display = allowed ? "inline-block" : "none";
      uploadBtn.style.display = allowed ? "inline-block" : "none";
      renameImageBtn.style.display = allowed ? "inline-block" : "none";
      deleteImageBtn.style.display = allowed ? "inline-block" : "none";
      syncFolderActionButtons();
      renderWorkflowUI(latestRun);

      if (allowed) {{
        accessStatusEl.textContent = authState.user
          ? `Write access (${{authState.user}})`
          : "Write access";
        accessStatusEl.classList.add("granted");
      }} else {{
        accessStatusEl.textContent = "Read-only";
        accessStatusEl.classList.remove("granted");
      }}
    }}

    function populateSettingsForm() {{
      patInput.value = authState.token || "";
      repoOwnerInput.value = authState.owner || "";
      repoNameInput.value = authState.repo || "";
      publicComputerCheckbox.checked = Boolean(authState.publicComputer);

      if (authState.hasAccess) {{
        const when = authState.checkedAt ? new Date(authState.checkedAt).toLocaleString() : "";
        const storageLabel = authState.publicComputer ? "sessionStorage" : "localStorage";
        checkResultEl.style.color = "#6ee7b7";
        checkResultEl.textContent = `Access verified (${{authState.role || "write"}}) • saved in ${{storageLabel}}${{when ? " • " + when : ""}}.`;
      }} else {{
        checkResultEl.style.color = "var(--muted)";
        checkResultEl.textContent = "Not verified yet.";
      }}
    }}

    function ghHeaders(jsonContent = false) {{
      const headers = {{
        Authorization: `Bearer ${{authState.token}}`,
        Accept: "application/vnd.github+json"
      }};
      if (jsonContent) {{
        headers["Content-Type"] = "application/json";
      }}
      return headers;
    }}

    function repoBaseUrl() {{
      return `https://api.github.com/repos/${{encodeURIComponent(authState.owner)}}/${{encodeURIComponent(authState.repo)}}`;
    }}

    async function verifyRepoAccess(token, owner, repo) {{
      if (!token) {{
        return {{ ok: false, message: "Enter a GitHub token first." }};
      }}
      if (!owner || !repo) {{
        return {{ ok: false, message: "Repository owner and name are required." }};
      }}

      const headers = {{
        Authorization: `Bearer ${{token}}`,
        Accept: "application/vnd.github+json"
      }};

      const repoRes = await fetch(
        `https://api.github.com/repos/${{encodeURIComponent(owner)}}/${{encodeURIComponent(repo)}}`,
        {{ headers }}
      );

      if (!repoRes.ok) {{
        const err = await repoRes.json().catch(() => ({{}}));
        return {{
          ok: false,
          message: err.message || `Repository check failed (${{repoRes.status}}).`
        }};
      }}

      const repoData = await repoRes.json();
      const perms = repoData.permissions || {{}};
      const canWrite = Boolean(perms.push || perms.maintain || perms.admin);
      const role = perms.admin ? "admin" : perms.maintain ? "maintain" : perms.push ? "push" : "read";

      let username = "";
      try {{
        const userRes = await fetch("https://api.github.com/user", {{ headers }});
        if (userRes.ok) {{
          const userData = await userRes.json();
          username = userData.login || "";
        }}
      }} catch {{}}

      if (!canWrite) {{
        return {{
          ok: false,
          message: `Authenticated${{username ? " as " + username : ""}}, but permission level is "${{role}}" (write access required).`
        }};
      }}

      return {{
        ok: true,
        user: username,
        role,
        message: `Write access confirmed${{username ? " for " + username : ""}} (${{role}}).`
      }};
    }}

    openSettingsBtn.addEventListener("click", () => {{
      populateSettingsForm();
      settingsDialog.showModal();
    }});

    closeSettingsBtn.addEventListener("click", () => settingsDialog.close());

    for (const input of [patInput, repoOwnerInput, repoNameInput]) {{
      input.addEventListener("input", () => {{
        authState.hasAccess = false;
        checkResultEl.style.color = "var(--muted)";
        checkResultEl.textContent = "Settings modified—click Check Access to verify.";
      }});
    }}

    publicComputerCheckbox.addEventListener("change", () => {{
      authState = {{
        ...authState,
        publicComputer: publicComputerCheckbox.checked
      }};
      saveAuthState(authState);
    }});

    checkAccessBtn.addEventListener("click", async () => {{
      const token = patInput.value.trim();
      const owner = repoOwnerInput.value.trim();
      const repo = repoNameInput.value.trim();
      const publicComputer = publicComputerCheckbox.checked;

      checkAccessBtn.disabled = true;
      checkResultEl.style.color = "var(--muted)";
      checkResultEl.textContent = "Checking repository access...";

      try {{
        const result = await verifyRepoAccess(token, owner, repo);
        authState = {{
          token,
          owner,
          repo,
          hasAccess: result.ok,
          user: result.ok ? result.user : "",
          role: result.ok ? result.role : "",
          checkedAt: new Date().toISOString(),
          publicComputer
        }};
        saveAuthState(authState);
        syncAccessUI();
        await fetchLatestWorkflowRun(false);

        checkResultEl.style.color = result.ok ? "#6ee7b7" : "#fca5a5";
        checkResultEl.textContent = result.message;
      }} catch (err) {{
        authState = {{
          ...authState,
          token,
          owner,
          repo,
          hasAccess: false,
          publicComputer
        }};
        saveAuthState(authState);
        syncAccessUI();
        checkResultEl.style.color = "#fca5a5";
        checkResultEl.textContent = `Check failed: ${{err.message}}`;
      }} finally {{
        checkAccessBtn.disabled = false;
      }}
    }});

    saveSettingsBtn.addEventListener("click", () => {{
      const token = patInput.value.trim();
      const owner = repoOwnerInput.value.trim();
      const repo = repoNameInput.value.trim();
      const publicComputer = publicComputerCheckbox.checked;

      const sameCredentials =
        token === authState.token &&
        owner === authState.owner &&
        repo === authState.repo;

      authState = {{
        ...authState,
        token,
        owner,
        repo,
        hasAccess: sameCredentials ? authState.hasAccess : false,
        publicComputer
      }};
      saveAuthState(authState);
      syncAccessUI();
      fetchLatestWorkflowRun(false);
      settingsDialog.close();
    }});

    clearSettingsBtn.addEventListener("click", () => {{
      clearStoredAuthState();
      authState = defaultAuthState();
      latestRun = null;
      populateSettingsForm();
      syncAccessUI();
    }});

    function bytesToBase64(bytes) {{
      let binary = "";
      const chunkSize = 0x8000;
      for (let i = 0; i < bytes.length; i += chunkSize) {{
        binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunkSize));
      }}
      return btoa(binary);
    }}

    function ensureWriteAccess() {{
      if (!authState.hasAccess || !authState.token) {{
        populateSettingsForm();
        settingsDialog.showModal();
        throw new Error("Verify repository write access in Settings first.");
      }}
    }}

    function notifyWorkflowStarted() {{
      workflowTag.classList.remove("failed", "success");
      workflowTag.classList.add("running");
      workflowTag.textContent = "Queued...";
      workflowProgressTrack.classList.add("active");
      rerunWorkflowBtn.style.display = "none";
      setTimeout(() => fetchLatestWorkflowRun(false), 1500);
      ensureWorkflowPolling(true);
    }}

    async function getExistingFile(repoPath) {{
      const encodedPath = repoPath.split("/").map(encodeURIComponent).join("/");
      const url = `${{repoBaseUrl()}}/contents/${{encodedPath}}?ref=${{encodeURIComponent(BRANCH)}}`;
      const res = await fetch(url, {{ headers: ghHeaders(false) }});
      if (res.status === 404) return null;
      if (!res.ok) {{
        const err = await res.json().catch(() => ({{}}));
        throw new Error(err.message || `File lookup failed (${{res.status}})`);
      }}
      return res.json();
    }}

    async function getExistingFileSha(repoPath) {{
      const data = await getExistingFile(repoPath);
      return data ? (data.sha || null) : null;
    }}

    async function commitFile(repoPath, base64Content, message) {{
      ensureWriteAccess();

      const cleanPath = repoPath.replace(/^\\/+/, "");
      const sha = await getExistingFileSha(cleanPath);
      const encodedPath = cleanPath.split("/").map(encodeURIComponent).join("/");
      const url = `${{repoBaseUrl()}}/contents/${{encodedPath}}`;

      const payload = {{
        message,
        content: base64Content,
        branch: BRANCH
      }};
      if (sha) payload.sha = sha;

      const res = await fetch(url, {{
        method: "PUT",
        headers: ghHeaders(true),
        body: JSON.stringify(payload)
      }});

      if (!res.ok) {{
        const err = await res.json().catch(() => ({{}}));
        throw new Error(err.message || `Commit failed (${{res.status}})`);
      }}
      return res.json();
    }}

    async function deleteSingleFile(repoPath, message) {{
      ensureWriteAccess();

      const cleanPath = repoPath.replace(/^\\/+/, "");
      const sha = await getExistingFileSha(cleanPath);
      if (!sha) {{
        throw new Error(`File "${{cleanPath}}" was not found on branch "${{BRANCH}}".`);
      }}

      const encodedPath = cleanPath.split("/").map(encodeURIComponent).join("/");
      const url = `${{repoBaseUrl()}}/contents/${{encodedPath}}`;

      const res = await fetch(url, {{
        method: "DELETE",
        headers: ghHeaders(true),
        body: JSON.stringify({{
          message,
          sha,
          branch: BRANCH
        }})
      }});

      if (!res.ok) {{
        const err = await res.json().catch(() => ({{}}));
        throw new Error(err.message || `Delete failed (${{res.status}})`);
      }}
      return res.json();
    }}

    async function renameSingleFile(oldPath, newPath, message) {{
      ensureWriteAccess();

      const cleanOld = oldPath.replace(/^\\/+/, "");
      const cleanNew = newPath.replace(/^\\/+/, "");
      if (cleanOld === cleanNew) {{
        throw new Error("New file name is the same as the current name.");
      }}

      const existingTarget = await getExistingFileSha(cleanNew);
      if (existingTarget) {{
        throw new Error(`Target file "${{cleanNew}}" already exists.`);
      }}

      const oldFile = await getExistingFile(cleanOld);
      if (!oldFile || !oldFile.sha) {{
        throw new Error(`File "${{cleanOld}}" was not found on branch "${{BRANCH}}".`);
      }}

      let base64Content = "";
      if (typeof oldFile.content === "string" && oldFile.content.length > 0) {{
        base64Content = oldFile.content.replace(/\\n/g, "");
      }} else {{
        const blobRes = await fetch(
          `${{repoBaseUrl()}}/git/blobs/${{encodeURIComponent(oldFile.sha)}}`,
          {{ headers: ghHeaders(false) }}
        );
        if (!blobRes.ok) {{
          const err = await blobRes.json().catch(() => ({{}}));
          throw new Error(err.message || `Failed to read blob (${{blobRes.status}})`);
        }}
        const blobData = await blobRes.json();
        base64Content = (blobData.content || "").replace(/\\n/g, "");
      }}

      await commitFile(cleanNew, base64Content, message);
      await deleteSingleFile(cleanOld, message);
    }}

    async function getBranchTreeSnapshot() {{
      const refRes = await fetch(
        `${{repoBaseUrl()}}/git/ref/heads/${{encodeURIComponent(BRANCH)}}`,
        {{ headers: ghHeaders(false) }}
      );
      if (!refRes.ok) {{
        const err = await refRes.json().catch(() => ({{}}));
        throw new Error(err.message || `Failed to read branch ref (${{refRes.status}})`);
      }}
      const refData = await refRes.json();
      const latestCommitSha = refData.object && refData.object.sha;
      if (!latestCommitSha) {{
        throw new Error("Could not determine latest commit SHA.");
      }}

      const commitRes = await fetch(
        `${{repoBaseUrl()}}/git/commits/${{encodeURIComponent(latestCommitSha)}}`,
        {{ headers: ghHeaders(false) }}
      );
      if (!commitRes.ok) {{
        const err = await commitRes.json().catch(() => ({{}}));
        throw new Error(err.message || `Failed to read commit (${{commitRes.status}})`);
      }}
      const commitData = await commitRes.json();
      const baseTreeSha = commitData.tree && commitData.tree.sha;
      if (!baseTreeSha) {{
        throw new Error("Could not determine base tree SHA.");
      }}

      const treeRes = await fetch(
        `${{repoBaseUrl()}}/git/trees/${{encodeURIComponent(baseTreeSha)}}?recursive=1`,
        {{ headers: ghHeaders(false) }}
      );
      if (!treeRes.ok) {{
        const err = await treeRes.json().catch(() => ({{}}));
        throw new Error(err.message || `Failed to list repository tree (${{treeRes.status}})`);
      }}
      const treeData = await treeRes.json();

      return {{
        latestCommitSha,
        baseTreeSha,
        entries: treeData.tree || []
      }};
    }}

    async function commitTreeChanges(baseTreeSha, latestCommitSha, treeEntries, message) {{
      const newTreeRes = await fetch(`${{repoBaseUrl()}}/git/trees`, {{
        method: "POST",
        headers: ghHeaders(true),
        body: JSON.stringify({{
          base_tree: baseTreeSha,
          tree: treeEntries
        }})
      }});
      if (!newTreeRes.ok) {{
        const err = await newTreeRes.json().catch(() => ({{}}));
        throw new Error(err.message || `Failed to create updated tree (${{newTreeRes.status}})`);
      }}
      const newTreeData = await newTreeRes.json();

      const createCommitRes = await fetch(`${{repoBaseUrl()}}/git/commits`, {{
        method: "POST",
        headers: ghHeaders(true),
        body: JSON.stringify({{
          message,
          tree: newTreeData.sha,
          parents: [latestCommitSha]
        }})
      }});
      if (!createCommitRes.ok) {{
        const err = await createCommitRes.json().catch(() => ({{}}));
        throw new Error(err.message || `Failed to create commit (${{createCommitRes.status}})`);
      }}
      const createdCommit = await createCommitRes.json();

      const updateRefRes = await fetch(
        `${{repoBaseUrl()}}/git/refs/heads/${{encodeURIComponent(BRANCH)}}`,
        {{
          method: "PATCH",
          headers: ghHeaders(true),
          body: JSON.stringify({{
            sha: createdCommit.sha,
            force: false
          }})
        }}
      );
      if (!updateRefRes.ok) {{
        const err = await updateRefRes.json().catch(() => ({{}}));
        throw new Error(err.message || `Failed to update branch ref (${{updateRefRes.status}})`);
      }}
    }}

    async function deleteFolderRecursive(folderPath, message) {{
      ensureWriteAccess();

      const cleanFolder = folderPath.trim().replace(/^\\/+|\\/+$/g, "");
      if (!cleanFolder || cleanFolder === ".") {{
        throw new Error("Cannot delete the root folder.");
      }}

      const snapshot = await getBranchTreeSnapshot();
      const prefix = `${{cleanFolder}}/`;
      const targets = snapshot.entries.filter(
        entry => entry.type === "blob" && typeof entry.path === "string" && entry.path.startsWith(prefix)
      );

      if (!targets.length) {{
        throw new Error(`No files found inside folder "${{cleanFolder}}".`);
      }}

      const treeChanges = targets.map(entry => ({{
        path: entry.path,
        mode: entry.mode || "100644",
        type: "blob",
        sha: null
      }}));

      await commitTreeChanges(snapshot.baseTreeSha, snapshot.latestCommitSha, treeChanges, message);
      return targets.length;
    }}

    async function renameFolderRecursive(oldFolderPath, newFolderPath, message) {{
      ensureWriteAccess();

      const cleanOld = oldFolderPath.trim().replace(/^\\/+|\\/+$/g, "");
      const cleanNew = newFolderPath.trim().replace(/^\\/+|\\/+$/g, "");
      if (!cleanOld || cleanOld === ".") {{
        throw new Error("Cannot rename the root folder.");
      }}
      if (!cleanNew || cleanNew === ".") {{
        throw new Error("Enter a valid target folder name.");
      }}
      if (cleanOld === cleanNew) {{
        throw new Error("New folder name is the same as the current name.");
      }}

      const snapshot = await getBranchTreeSnapshot();
      const oldPrefix = `${{cleanOld}}/`;
      const newPrefix = `${{cleanNew}}/`;
      const targets = snapshot.entries.filter(
        entry => entry.type === "blob" && typeof entry.path === "string" && entry.path.startsWith(oldPrefix)
      );

      if (!targets.length) {{
        throw new Error(`No files found inside folder "${{cleanOld}}".`);
      }}

      const existingNewPaths = new Set(
        snapshot.entries
          .filter(entry => entry.type === "blob" && typeof entry.path === "string")
          .map(entry => entry.path)
      );

      const treeChanges = [];
      for (const entry of targets) {{
        const suffix = entry.path.slice(oldPrefix.length);
        const destPath = `${{newPrefix}}${{suffix}}`;
        if (existingNewPaths.has(destPath)) {{
          throw new Error(`Target file "${{destPath}}" already exists.`);
        }}
        treeChanges.push({{
          path: destPath,
          mode: entry.mode || "100644",
          type: "blob",
          sha: entry.sha
        }});
        treeChanges.push({{
          path: entry.path,
          mode: entry.mode || "100644",
          type: "blob",
          sha: null
        }});
      }}

      await commitTreeChanges(snapshot.baseTreeSha, snapshot.latestCommitSha, treeChanges, message);
      return targets.length;
    }}

    newFolderBtn.addEventListener("click", async () => {{
      const rawName = prompt("New folder name (e.g. events/2026):");
      if (!rawName) return;
      const folderName = rawName.trim().replace(/^\\/+|\\/+$/g, "");
      if (!folderName) return;

      try {{
        await commitFile(`${{folderName}}/.gitkeep`, "", `Create folder ${{folderName}}`);
        notifyWorkflowStarted();
        alert(`Created folder "${{folderName}}". GitHub Actions will rebuild the gallery shortly.`);
      }} catch (err) {{
        alert(`Error: ${{err.message}}`);
      }}
    }});

    renameFolderBtn.addEventListener("click", async () => {{
      if (!activeFolder || activeFolder === "ALL" || activeFolder === ".") return;
      const folderToRename = activeFolder;
      const rawNewName = prompt(`Rename folder "${{folderToRename}}" to:`, folderToRename);
      if (!rawNewName) return;
      const newFolderName = rawNewName.trim().replace(/^\\/+|\\/+$/g, "");
      if (!newFolderName || newFolderName === folderToRename) return;

      renameFolderBtn.disabled = true;
      try {{
        const movedCount = await renameFolderRecursive(
          folderToRename,
          newFolderName,
          `Rename folder ${{folderToRename}} to ${{newFolderName}}`
        );
        activeFolder = newFolderName;
        syncFolderActionButtons();
        notifyWorkflowStarted();
        alert(`Renamed "${{folderToRename}}" to "${{newFolderName}}" (${{movedCount}} file(s)). GitHub Actions will update the gallery shortly.`);
      }} catch (err) {{
        alert(`Folder rename failed: ${{err.message}}`);
      }} finally {{
        renameFolderBtn.disabled = false;
      }}
    }});

    deleteFolderBtn.addEventListener("click", async () => {{
      if (!activeFolder || activeFolder === "ALL" || activeFolder === ".") return;
      const folderToDelete = activeFolder;
      const matchingCount = IMAGES.filter(img => img.folder === folderToDelete).length;
      const confirmed = confirm(
        `Delete folder "${{folderToDelete}}" and all files inside it${{matchingCount ? ` (${{matchingCount}} image(s) shown in gallery)` : ""}}?`
      );
      if (!confirmed) return;

      deleteFolderBtn.disabled = true;
      try {{
        const deletedCount = await deleteFolderRecursive(
          folderToDelete,
          `Delete folder ${{folderToDelete}}`
        );
        activeFolder = "ALL";
        syncFolderActionButtons();
        notifyWorkflowStarted();
        alert(`Deleted ${{deletedCount}} file(s) in "${{folderToDelete}}". GitHub Actions will update the gallery shortly.`);
      }} catch (err) {{
        alert(`Folder delete failed: ${{err.message}}`);
      }} finally {{
        deleteFolderBtn.disabled = false;
      }}
    }});

    uploadBtn.addEventListener("click", () => {{
      if (!authState.hasAccess || !authState.token) {{
        populateSettingsForm();
        settingsDialog.showModal();
        return;
      }}
      fileInput.click();
    }});

    fileInput.addEventListener("change", async () => {{
      const files = Array.from(fileInput.files || []);
      fileInput.value = "";
      if (!files.length) return;

      const targetFolder = (activeFolder && activeFolder !== "ALL" && activeFolder !== ".")
        ? activeFolder
        : prompt("Upload to folder (leave blank for root):", "");
      if (targetFolder === null) return;

      const cleanFolder = targetFolder.trim().replace(/^\\/+|\\/+$/g, "");

      try {{
        for (const file of files) {{
          const buf = new Uint8Array(await file.arrayBuffer());
          const b64 = bytesToBase64(buf);
          const destPath = cleanFolder ? `${{cleanFolder}}/${{file.name}}` : file.name;
          await commitFile(destPath, b64, `Upload ${{destPath}}`);
        }}
        notifyWorkflowStarted();
        alert(`Uploaded ${{files.length}} file(s). GitHub Actions will update the gallery shortly.`);
      }} catch (err) {{
        alert(`Upload failed: ${{err.message}}`);
      }}
    }});

    function countForFolder(folder) {{
      if (folder === "ALL") return IMAGES.length;
      return IMAGES.filter(img => img.folder === folder).length;
    }}

    function buildFolderButtons() {{
      folderList.innerHTML = "";
      syncFolderActionButtons();

      const entries = ["ALL", ...FOLDERS];
      for (const folder of entries) {{
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "folder-btn" + (activeFolder === folder ? " active" : "");
        const label = folder === "ALL" ? "All Folders" : (folder === "." ? "Root (/)" : folder);
        const total = countForFolder(folder);
        btn.innerHTML = `<span class="folder-name">${{label}}</span><span class="folder-count">${{total}}</span>`;
        btn.addEventListener("click", () => {{
          activeFolder = folder;
          buildFolderButtons();
          applyFilters();
        }});
        folderList.appendChild(btn);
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
        currentImageItem = item;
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

    renameImageBtn.addEventListener("click", async () => {{
      if (!currentImageItem) return;
      const oldRepoPath = currentImageItem.href.replace(/^\\.\\//, "");
      const currentName = currentImageItem.name;
      const dotIdx = currentName.lastIndexOf(".");
      const oldExt = dotIdx > 0 ? currentName.slice(dotIdx) : "";

      const rawNewName = prompt(`Rename "${{currentName}}" to:`, currentName);
      if (!rawNewName) return;
      let cleanNewName = rawNewName.trim().replace(/^\\/+|\\/+$/g, "");
      if (!cleanNewName) return;

      if (cleanNewName.includes("/")) {{
        alert("Enter a file name without slashes to rename within the current folder.");
        return;
      }}

      if (oldExt && !cleanNewName.includes(".")) {{
        cleanNewName += oldExt;
      }}

      const folderPrefix = currentImageItem.folder && currentImageItem.folder !== "."
        ? `${{currentImageItem.folder}}/`
        : "";
      const newRepoPath = `${{folderPrefix}}${{cleanNewName}}`;
      if (newRepoPath === oldRepoPath) return;

      renameImageBtn.disabled = true;
      try {{
        await renameSingleFile(oldRepoPath, newRepoPath, `Rename ${{oldRepoPath}} to ${{newRepoPath}}`);
        dialog.close();
        currentImageItem = null;
        notifyWorkflowStarted();
        alert(`Renamed "${{oldRepoPath}}" to "${{newRepoPath}}". GitHub Actions will update the gallery shortly.`);
      }} catch (err) {{
        alert(`Rename failed: ${{err.message}}`);
      }} finally {{
        renameImageBtn.disabled = false;
      }}
    }});

    deleteImageBtn.addEventListener("click", async () => {{
      if (!currentImageItem) return;
      const repoPath = currentImageItem.href.replace(/^\\.\\//, "");
      const confirmed = confirm(`Delete "${{repoPath}}" from ${{BRANCH}}?`);
      if (!confirmed) return;

      deleteImageBtn.disabled = true;
      try {{
        await deleteSingleFile(repoPath, `Delete ${{repoPath}}`);
        dialog.close();
        currentImageItem = null;
        notifyWorkflowStarted();
        alert(`Deleted "${{repoPath}}". GitHub Actions will update the gallery shortly.`);
      }} catch (err) {{
        alert(`Delete failed: ${{err.message}}`);
      }} finally {{
        deleteImageBtn.disabled = false;
      }}
    }});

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
      currentFolderEl.textContent = activeFolder === "ALL"
        ? "All Folders"
        : (activeFolder === "." ? "Root (/)" : activeFolder);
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

    syncAccessUI();
    buildFolderButtons();
    applyFilters();
    fetchLatestWorkflowRun(false);
  </script>
</body>
</html>
"""

Path("index.html").write_text(page, encoding="utf-8")
