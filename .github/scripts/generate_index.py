#!/bin/python3

import html
import os
from pathlib import Path

ROOT = Path(".")
MAX_DEPTH = 2
IGNORE = {".git", ".github", "index.html"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".avif"}

def walk_entries(current: Path, depth: int):
    if depth > MAX_DEPTH:
        return []
    try:
        entries = list(os.scandir(current))
    except PermissionError:
        return []

    filtered = [e for e in entries if e.name not in IGNORE]
    filtered.sort(key=lambda e: (not e.is_dir(), e.name.lower()))

    items = []
    for entry in filtered:
        rel_path = Path(entry.path)
        # Normalize './foo/bar'
        rel_str = "./" + str(rel_path).lstrip("./")
        if entry.is_dir():
            children = walk_entries(rel_path, depth + 1) if depth < MAX_DEPTH else []
            items.append(("dir", entry.name, rel_str, children))
        else:
            items.append(("file", entry.name, rel_str, []))
    return items

def render_tree(nodes):
    if not nodes:
        return ""
    parts = ["<ul>"]
    for kind, name, href, children in nodes:
        esc_name = html.escape(name)
        esc_href = html.escape(href, quote=True)
        ext = Path(name).suffix.lower()
        if kind == "dir":
            parts.append(f'<li><strong>{esc_name}/</strong>{render_tree(children)}</li>')
        elif ext in IMAGE_EXTS:
            parts.append(
                f'<li><a href="{esc_href}">{esc_name}</a> '
                f'<img src="{esc_href}" alt="{esc_name}" loading="lazy" '
                f'style="height:48px;width:auto;vertical-align:middle;margin-left:8px;border-radius:4px;"></li>'
            )
        else:
            parts.append(f'<li><a href="{esc_href}">{esc_name}</a></li>')
    parts.append("</ul>")
    return "\n".join(parts)

tree_html = render_tree(walk_entries(ROOT, 1))
page = f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<title>Files</title>
<body style="font-family:system-ui,sans-serif;line-height:1.5;padding:1.5rem;">
<h1>Files</h1>
{tree_html}
</body>
</html>
"""
Path("index.html").write_text(page, encoding="utf-8")
