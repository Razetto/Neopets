#!/usr/bin/env python3

import html
import json
import os
from pathlib import Path

ROOT = Path(".")
MAX_DEPTH = 2
IGNORE = {".git", ".github", "index.html"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".avif"}


def collect_entries(current: Path, depth: int):
    if depth > MAX_DEPTH:
        return [], []
    try:
        entries = list(os.scandir(current))
    except PermissionError:
        return [], []

    filtered = [e for e in entries if e.name not in IGNORE]
    filtered.sort(key=lambda e: (not e.is_dir(), e.name.lower()))

    images = []
    other_files = []

    for entry in filtered:
        rel_path = Path(entry.path)
        rel_str = "./" + str(rel_path).lstrip("./")
        if entry.is_dir():
            sub_imgs, sub_others = collect_entries(rel_path, depth + 1)
            images.extend(sub_imgs)
            other_files.extend(sub_others)
        else:
            ext = Path(name := entry.name).suffix.lower()
            item = {
                "name": name,
                "href": rel_str,
                "folder": str(Path(rel_str).parent),
            }
            if ext in IMAGE_EXTS:
                images.append(item)
            else:
                other_files.append(item)

    return images, other_files


images, other_files = collect_entries(ROOT, 1)
images_json = json.dumps(images)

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
      padding: 10px 12px;
      font-size: 0.85rem;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }}

    .meta {{
      color: var(--muted);
      font-size: 0.78rem;
      margin-left: 6px;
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
      <span>Repo Gallery</span>
      <span class="badge" id="count">{len(images)}</span>
    </div>
    <input class="search" id="filter" type="search" placeholder="Filter by filename or folder...">
  </header>

  <main>
    <div class="grid" id="grid"></div>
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
    const grid = document.getElementById("grid");
    const filter = document.getElementById("filter");
    const count = document.getElementById("count");
    const dialog = document.getElementById("lightbox");
    const modalImg = document.getElementById("modal-img");
    const modalTitle = document.getElementById("modal-title");
    const openRaw = document.getElementById("open-raw");
    const copyBtn = document.getElementById("copy-link");
    const closeBtn = document.getElementById("close-modal");

    let currentUrl = "";

    function render(items) {{
      grid.innerHTML = "";
      count.textContent = items.length;
      for (const item of items) {{
        const card = document.createElement("article");
        card.className = "card";
        card.innerHTML = `
          <div class="thumb-wrap">
            <img src="${{item.href}}" alt="${{item.name}}" loading="lazy">
          </div>
          <div class="caption" title="${{item.href}}">${{item.name}}</div>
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
        grid.appendChild(card);
      }}
    }}

    filter.addEventListener("input", () => {{
      const q = filter.value.trim().toLowerCase();
      if (!q) return render(IMAGES);
      render(IMAGES.filter(img =>
        img.name.toLowerCase().includes(q) || img.href.toLowerCase().includes(q)
      ));
    }});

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

    render(IMAGES);
  </script>
</body>
</html>
"""

Path("index.html").write_text(page, encoding="utf-8")
