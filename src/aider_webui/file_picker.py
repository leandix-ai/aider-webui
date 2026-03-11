"""
File Picker Dialog — Tree-based file browser for Aider commands.

Displays a modal dialog with a tree view of the filesystem rooted at
the Aider working directory.  Supports multi-select (/add, /read-only)
and single-select (/run) modes.

Includes a file preview panel on the right side that shows metadata
and content summary of the currently focused file.
"""

import os
import logging
import mimetypes
from pathlib import Path
from typing import Callable

from nicegui import ui

logger = logging.getLogger(__name__)

# Commands that should trigger the file picker dialog.
PICKER_COMMANDS = {
    "/add":       {"source": "filesystem", "multi": True},
    "/read-only": {"source": "filesystem", "multi": True},
    "/run":       {"source": "filesystem", "multi": False, "filter": "executable"},
}

# Directories / patterns to always skip when building the tree.
_SKIP_DIRS = {
    ".git", "__pycache__", "node_modules", ".venv", "venv",
    ".aider.tags.cache.v4", ".aider.tags.cache.v3",
    ".mypy_cache", ".pytest_cache", ".ruff_cache",
    "dist", "build", ".egg-info",
}

_SKIP_PREFIXES = (".aider.",)

# File preview constants
_PREVIEW_MAX_LINES = 100
_PREVIEW_MAX_BYTES = 16384  # 16 KB
_BINARY_EXTENSIONS = {
    ".exe", ".dll", ".so", ".dylib", ".bin", ".dat",
    ".zip", ".gz", ".tar", ".rar", ".7z",
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".webp", ".svg",
    ".mp3", ".wav", ".ogg", ".mp4", ".avi", ".mkv", ".mov",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".pyc", ".pyo", ".class", ".o", ".obj",
    ".woff", ".woff2", ".ttf", ".eot",
    ".db", ".sqlite", ".sqlite3",
}

# Extension → language name for display
_LANG_MAP = {
    ".py": "Python", ".js": "JavaScript", ".ts": "TypeScript",
    ".jsx": "JSX", ".tsx": "TSX",
    ".html": "HTML", ".htm": "HTML", ".css": "CSS", ".scss": "SCSS",
    ".json": "JSON", ".yaml": "YAML", ".yml": "YAML", ".toml": "TOML",
    ".md": "Markdown", ".rst": "reStructuredText",
    ".sh": "Shell", ".bash": "Bash", ".ps1": "PowerShell",
    ".bat": "Batch", ".cmd": "Batch",
    ".java": "Java", ".kt": "Kotlin", ".scala": "Scala",
    ".c": "C", ".h": "C Header", ".cpp": "C++", ".hpp": "C++ Header",
    ".cs": "C#", ".go": "Go", ".rs": "Rust", ".rb": "Ruby",
    ".php": "PHP", ".swift": "Swift", ".r": "R",
    ".sql": "SQL", ".xml": "XML", ".svg": "SVG",
    ".txt": "Text", ".log": "Log", ".ini": "INI", ".cfg": "Config",
    ".dockerfile": "Dockerfile", ".gitignore": "Git Ignore",
}


def _should_skip(name: str, is_dir: bool) -> bool:
    """Return True if the entry should be hidden from the tree."""
    if is_dir and name in _SKIP_DIRS:
        return True
    for pfx in _SKIP_PREFIXES:
        if name.startswith(pfx):
            return True
    if name.startswith(".") and name not in {".", ".."}:
        return True
    return False


def _is_executable(path: Path) -> bool:
    """Check if a file is executable (best-effort on Windows)."""
    if os.name == "nt":
        return path.suffix.lower() in {
            ".exe", ".bat", ".cmd", ".ps1", ".py", ".sh", ".com",
        }
    try:
        return os.access(path, os.X_OK)
    except Exception:
        return False


def _format_size(size_bytes: int) -> str:
    """Format file size in human-readable form."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    else:
        return f"{size_bytes / (1024 * 1024):.1f} MB"


def _read_file_preview(file_path: Path) -> dict:
    """
    Read file and return preview information.

    Returns dict with keys:
        name, size, size_fmt, extension, language, is_binary,
        line_count, content, truncated
    """
    result = {
        "name": file_path.name,
        "size": 0,
        "size_fmt": "0 B",
        "extension": file_path.suffix.lower(),
        "language": "",
        "is_binary": False,
        "line_count": 0,
        "content": "",
        "truncated": False,
    }

    try:
        stat = file_path.stat()
        result["size"] = stat.st_size
        result["size_fmt"] = _format_size(stat.st_size)
    except OSError:
        result["content"] = "Cannot read file"
        return result

    # Determine language
    ext = result["extension"]
    result["language"] = _LANG_MAP.get(ext, ext.lstrip(".").upper() if ext else "Unknown")

    # Check for binary
    if ext in _BINARY_EXTENSIONS:
        result["is_binary"] = True
        result["content"] = ""
        return result

    # Read text content
    try:
        raw = file_path.read_bytes(
        )[:_PREVIEW_MAX_BYTES]
        # Try UTF-8 first, then latin-1 as fallback
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            try:
                text = raw.decode("latin-1")
            except UnicodeDecodeError:
                result["is_binary"] = True
                return result

        # Check for null bytes (binary indicator)
        if "\x00" in text:
            result["is_binary"] = True
            return result

        lines = text.splitlines()
        result["line_count"] = len(lines)

        # If file is larger than what we read, estimate total lines
        if stat.st_size > _PREVIEW_MAX_BYTES:
            ratio = stat.st_size / _PREVIEW_MAX_BYTES
            result["line_count"] = int(len(lines) * ratio)

        # Limit displayed lines
        if len(lines) > _PREVIEW_MAX_LINES:
            lines = lines[:_PREVIEW_MAX_LINES]
            result["truncated"] = True

        result["content"] = "\n".join(lines)

    except OSError as e:
        result["content"] = f"Error reading file: {e}"

    return result


def _build_tree_nodes(
    root: Path,
    rel_base: Path,
    max_depth: int = 3,
    current_depth: int = 0,
    filter_type: str | None = None,
) -> list[dict]:
    """
    Recursively build a list of tree-node dicts for ui.tree.

    Each node: {"id": "<relative-path>", "label": "<name>", "icon": "...", "children": [...]}
    """
    if current_depth >= max_depth:
        return []

    nodes: list[dict] = []
    try:
        entries = sorted(root.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower()))
    except PermissionError:
        return []

    for entry in entries:
        if _should_skip(entry.name, entry.is_dir()):
            continue

        rel = entry.relative_to(rel_base).as_posix()

        if entry.is_dir():
            children = _build_tree_nodes(
                entry, rel_base, max_depth, current_depth + 1, filter_type,
            )
            nodes.append({
                "id": rel,
                "label": entry.name,
                "icon": "folder",
                "children": children,
            })
        else:
            # Apply filter
            if filter_type == "executable" and not _is_executable(entry):
                continue
            nodes.append({
                "id": rel,
                "label": entry.name,
                "icon": "description",
            })

    return nodes


def _flatten_tree_nodes(nodes: list[dict]) -> list[dict]:
    """Flatten a nested tree-node list into a depth-first ordered list of leaf + folder nodes."""
    result: list[dict] = []
    for node in nodes:
        result.append(node)
        if "children" in node and node["children"]:
            result.extend(_flatten_tree_nodes(node["children"]))
    return result


def _escape_html(text: str) -> str:
    """Escape HTML special characters."""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def create_file_picker_dialog(
    root_dir: str,
    on_confirm: Callable[[list[str]], None],
    multi: bool = True,
    filter_type: str | None = None,
) -> ui.dialog:
    """
    Build the file-picker dialog **synchronously** inside the current
    NiceGUI page context. Returns the dialog element.
    
    Call ``dialog.open()`` later to show it.
    When the user clicks Confirm, *on_confirm* is called with the
    list of selected relative paths.

    Features:
    - Click outside the dialog to close (no ``persistent`` prop).
    - Arrow Up/Down to navigate items, Space to toggle selection.
    - Escape to cancel, Enter to confirm.
    - Right panel shows file preview with metadata and content.
    """
    root = Path(root_dir).resolve()
    tree_nodes = _build_tree_nodes(root, root, max_depth=6, filter_type=filter_type)
    logger.info(f"[FILE_PICKER] root={root}, nodes count={len(tree_nodes)}")
    if not tree_nodes:
        logger.warning("[FILE_PICKER] No tree nodes generated!")

    # Flatten nodes for keyboard navigation (depth-first order)
    flat_nodes = _flatten_tree_nodes(tree_nodes)
    all_ids = [n["id"] for n in flat_nodes]

    tree_ref: dict = {}
    preview_ref: dict = {}
    picker_state = {"focus_idx": 0}  # index into all_ids

    # ── No "persistent" → clicking outside closes the dialog ──
    with ui.dialog().props("maximized=false") as dialog, \
         ui.card().classes("file-picker-card"):

        # ── Header ──
        with ui.row().classes("file-picker-header"):
            ui.icon("folder_open").classes("file-picker-title-icon")
            ui.label("Select Files").classes("file-picker-title")
            ui.space()
            ui.button(icon="close", on_click=dialog.close) \
                .props("flat round dense color=grey-6")

        ui.separator().classes("file-picker-separator")

        # ── Info bar ──
        with ui.row().classes("file-picker-info"):
            root_label = str(root)
            if len(root_label) > 50:
                root_label = "..." + root_label[-47:]
            ui.label(f"📁 {root_label}").classes("file-picker-root-label")
            ui.space()
            mode_text = "Multi-select" if multi else "Single-select"
            ui.badge(mode_text, color="blue-grey-8").props("outline")

        # ── Body: Two-column layout (Tree + Preview) ──
        with ui.row().classes("file-picker-body"):

            # ── Left Column: Tree ──
            tree_container = ui.column().classes("file-picker-tree-area")
            with tree_container:
                if multi:
                    tree = ui.tree(
                        tree_nodes,
                        label_key="label",
                        node_key="id",
                        tick_strategy="leaf",
                    ).props("dense selected-color=cyan")
                else:
                    tree = ui.tree(
                        tree_nodes,
                        label_key="label",
                        node_key="id",
                    ).props("dense selected-color=cyan").on_select(lambda e: None)

                # Expand first level by default using the proper API
                first_level_ids = [n["id"] for n in tree_nodes if "children" in n]
                if first_level_ids:
                    tree.expand(first_level_ids)

                tree_ref["tree"] = tree

                # Handle mouse click on tree nodes
                def _on_tree_select(e):
                    """Called when user clicks a tree node."""
                    node_id = e.args if isinstance(e.args, str) else None
                    if node_id is None and isinstance(e.args, (list, tuple)) and e.args:
                        node_id = e.args[0]
                    if node_id:
                        _update_preview(node_id)

                tree.on("update:selected", _on_tree_select)

            # ── Right Column: Preview ──
            with ui.column().classes("file-preview-panel"):
                # Preview header with file name and metadata
                preview_header = ui.column().classes("file-preview-header")
                with preview_header:
                    preview_filename = ui.label("Select a file to preview") \
                        .classes("file-preview-filename")
                    preview_meta = ui.html("") \
                        .classes("file-preview-meta")

                preview_ref["filename"] = preview_filename
                preview_ref["meta"] = preview_meta
                preview_ref["header"] = preview_header

                preview_separator = ui.separator().classes("file-picker-separator")
                preview_ref["separator"] = preview_separator

                # Preview content area — use a plain div for reliable flex/overflow
                preview_content_div = ui.element("div").classes("file-preview-content")
                with preview_content_div:
                    preview_code = ui.html(
                        '<div class="file-preview-empty">'
                        '<div class="file-preview-empty-icon">📄</div>'
                        '<div>Navigate to a file to see its preview</div>'
                        '</div>'
                    ).classes("file-preview-code")

                preview_ref["code"] = preview_code
                preview_ref["content_div"] = preview_content_div

        ui.separator().classes("file-picker-separator")

        # ── Confirm logic ──
        def do_confirm():
            t = tree_ref["tree"]
            if multi:
                ticked = t._props.get("ticked", [])
                if ticked:
                    on_confirm(list(ticked))
                else:
                    # Nothing selected — just close
                    pass
            else:
                selected = t._props.get("selected")
                if selected:
                    on_confirm([selected])
            dialog.close()

        # ── Footer ──
        with ui.row().classes("file-picker-footer"):
            ui.button("Cancel", on_click=dialog.close) \
                .props("flat color=grey-5")
            ui.space()
            ui.button("Confirm", icon="check", on_click=do_confirm) \
                .props("unelevated color=primary")

    # ── File preview updater ─────────────────────────────────
    def _update_preview(node_id: str):
        """Update the preview panel for the given node_id."""
        if not node_id:
            return

        file_path = root / node_id

        # Check if it's a directory
        if file_path.is_dir():
            # Show header + separator for directories
            preview_ref["header"].set_visibility(True)
            preview_ref["separator"].set_visibility(True)
            preview_ref["filename"].text = f"📁 {file_path.name}"
            preview_ref["meta"].content = (
                '<span class="file-preview-meta-item">'
                f'<span class="file-preview-meta-label">Type:</span> Directory'
                '</span>'
            )
            try:
                child_count = sum(1 for _ in file_path.iterdir() if not _should_skip(_.name, _.is_dir()))
            except OSError:
                child_count = 0
            preview_ref["code"].content = (
                '<div class="file-preview-empty">'
                '<div class="file-preview-empty-icon">📁</div>'
                f'<div>Directory with {child_count} items</div>'
                '</div>'
            )
            preview_ref["header"].update()
            preview_ref["meta"].update()
            preview_ref["code"].update()
            preview_ref["filename"].update()
            return

        # It's a file — read preview
        info = _read_file_preview(file_path)

        # Update filename
        lang_icon = "📄"
        ext = info["extension"]
        if ext in {".py"}:
            lang_icon = "🐍"
        elif ext in {".js", ".ts", ".jsx", ".tsx"}:
            lang_icon = "📜"
        elif ext in {".html", ".htm"}:
            lang_icon = "🌐"
        elif ext in {".css", ".scss"}:
            lang_icon = "🎨"
        elif ext in {".json", ".yaml", ".yml", ".toml"}:
            lang_icon = "⚙️"
        elif ext in {".md", ".rst", ".txt"}:
            lang_icon = "📝"
        elif ext in {".sh", ".bash", ".ps1", ".bat", ".cmd"}:
            lang_icon = "⚡"

        preview_ref["filename"].text = f"{lang_icon} {info['name']}"

        # Update metadata
        meta_parts = []
        meta_parts.append(
            f'<span class="file-preview-meta-item">'
            f'<span class="file-preview-meta-label">Size:</span> {info["size_fmt"]}'
            f'</span>'
        )
        if info["language"]:
            meta_parts.append(
                f'<span class="file-preview-meta-item">'
                f'<span class="file-preview-meta-label">Type:</span> {info["language"]}'
                f'</span>'
            )
        if info["line_count"] > 0:
            line_label = f"~{info['line_count']}" if info["truncated"] else str(info["line_count"])
            meta_parts.append(
                f'<span class="file-preview-meta-item">'
                f'<span class="file-preview-meta-label">Lines:</span> {line_label}'
                f'</span>'
            )
        preview_ref["meta"].content = (
            '<div class="file-preview-meta-row">' +
            ''.join(meta_parts) +
            '</div>'
        )

        # Update content
        if info["is_binary"]:
            preview_ref["code"].content = (
                '<div class="file-preview-empty">'
                '<div class="file-preview-empty-icon">🔒</div>'
                '<div>Binary file — preview not available</div>'
                f'<div class="file-preview-binary-info">{info["size_fmt"]}</div>'
                '</div>'
            )
        elif info["content"]:
            escaped = _escape_html(info["content"])
            truncated_notice = ""
            if info["truncated"]:
                truncated_notice = (
                    '<div class="file-preview-truncated">'
                    f'⋯ Showing first {_PREVIEW_MAX_LINES} lines'
                    '</div>'
                )
            preview_ref["code"].content = (
                f'<pre class="file-preview-pre"><code>{escaped}</code></pre>'
                f'{truncated_notice}'
            )
        else:
            preview_ref["code"].content = (
                '<div class="file-preview-empty">'
                '<div class="file-preview-empty-icon">📄</div>'
                '<div>Empty file</div>'
                '</div>'
            )

        # Hide header + separator for file preview — show content only
        preview_ref["header"].set_visibility(False)
        preview_ref["separator"].set_visibility(False)
        preview_ref["header"].update()
        preview_ref["separator"].update()

        # Push updates to browser
        preview_ref["code"].update()

        # Scroll preview to top
        content_div = preview_ref.get("content_div")
        if content_div:
            content_div.run_method("scrollTo", 0, 0)

    # ── Keyboard navigation ──────────────────────────────────

    def _get_visible_ids():
        """Return list of node IDs in visual order, respecting expanded state."""
        t = tree_ref.get("tree")
        if not t:
            return all_ids[:]
        expanded = set(t._props.get("expanded") or [])

        def _walk(nodes):
            result = []
            for node in nodes:
                result.append(node["id"])
                if "children" in node and node["children"] and node["id"] in expanded:
                    result.extend(_walk(node["children"]))
            return result

        return _walk(tree_nodes)

    def _highlight_node(node_id: str):
        """Set tree selected property to highlight the given node."""
        t = tree_ref.get("tree")
        if t:
            t._props["selected"] = node_id
            t.update()
        # Update preview panel
        _update_preview(node_id)


    def on_key(e):
        """Handle keyboard events — only active while dialog is open."""
        if not picker_state.get("open"):
            return
        # Only process keydown events — ignore keyup to prevent double-firing
        if hasattr(e, "action") and not e.action.keydown:
            return
        key = e.key if hasattr(e, "key") else ""

        if key.escape:
            dialog.close()
            return

        if key.enter:
            do_confirm()
            return

        # Get the currently visible nodes and find current position
        visible = _get_visible_ids()
        if not visible:
            return

        t = tree_ref.get("tree")
        current_selected = t._props.get("selected", "") if t else ""

        # Find index of currently selected node in visible list
        try:
            cur_idx = visible.index(current_selected)
        except ValueError:
            cur_idx = 0

        if key.arrow_down:
            new_idx = min(cur_idx + 1, len(visible) - 1)
            _highlight_node(visible[new_idx])
            return

        if key.arrow_up:
            new_idx = max(cur_idx - 1, 0)
            _highlight_node(visible[new_idx])
            return

        # Right arrow: expand folder node
        if key.arrow_right and t and current_selected:
            expanded = set(t._props.get("expanded") or [])
            # Check if current node is a folder (has children in tree_nodes)
            if current_selected not in expanded:
                expanded.add(current_selected)
                t._props["expanded"] = list(expanded)
                t.update()
            return

        # Left arrow: collapse folder node
        if key.arrow_left and t and current_selected:
            expanded = set(t._props.get("expanded") or [])
            if current_selected in expanded:
                expanded.discard(current_selected)
                t._props["expanded"] = list(expanded)
                t.update()
            return

    # Global keyboard handler — filtered by dialog open state
    ui.keyboard(on_key=on_key, active=True)

    # Track dialog open/close state
    def on_dialog_show():
        picker_state["open"] = True
        visible = _get_visible_ids()
        if visible:
            _highlight_node(visible[0])

    def on_dialog_hide():
        picker_state["open"] = False

    dialog.on("show", on_dialog_show)
    dialog.on("hide", on_dialog_hide)

    return dialog
