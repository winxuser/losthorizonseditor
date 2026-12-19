"""Preview and apply unused block and tile cleanup."""

import tkinter as tk
from tkinter import messagebox, ttk

from .source_io import write_resize
from .theme import modal_grab
from .unused_assets import plan_cleanup, scan_project_references


def parse_keep_ids(text):
    ids = {int(value.removeprefix("$"), 16)
           for value in text.replace(",", " ").split()}
    if any(not 0 <= value <= 255 for value in ids):
        raise ValueError("IDs to keep must be hexadecimal values from 00 to FF.")
    return ids


def format_ids(ids):
    return ", ".join(f"{item:02X}" for item in ids) or "none"


def open_cleanup(app):
    if app.doc and app.doc.state() != app.doc.saved:
        messagebox.showinfo("Unused assets", "Save or undo your pending tileset edits before scanning.", parent=app.w)
        return
    root, features = app.root, app.game.FEATURES
    names = sorted(path.stem for path in (root / "gfx/blocksets").glob("*.bst")
                   if not features.tile_attributes or path.with_suffix(".attr").is_file())
    if not names:
        messagebox.showinfo("Unused assets", "No supported tilesets found.", parent=app.w)
        return

    win = tk.Toplevel(app.w)
    win.title("Unused blocks and tiles")
    win.transient(app.w)
    win.geometry("730x550")
    options = ttk.Frame(win, padding=8)
    options.pack(fill="x")
    active = getattr(app, "loaded", None)
    selected = tk.StringVar(win, value=active if active in names else names[0])
    blocks = tk.BooleanVar(win, value=True)
    tiles = tk.BooleanVar(win, value=True)
    keep_blocks = tk.StringVar(win)
    keep_tiles = tk.StringVar(win)
    ttk.Label(options, text="Tileset").grid(row=0, column=0, sticky="w")
    ttk.Combobox(options, textvariable=selected, values=names, state="readonly").grid(row=0, column=1, sticky="ew")
    ttk.Checkbutton(options, text="Clear unused blocks and trim the end if supported",
                    variable=blocks).grid(row=1, column=1, sticky="w")
    ttk.Checkbutton(options, text="Mark unused tile slots with a black X",
                    variable=tiles).grid(row=2, column=1, sticky="w")
    for row, (label, variable) in enumerate(
        (("Keep block IDs (hex)", keep_blocks), ("Keep tile IDs (hex)", keep_tiles)), 3
    ):
        ttk.Label(options, text=label).grid(row=row, column=0, sticky="w")
        ttk.Entry(options, textvariable=variable).grid(row=row, column=1, sticky="ew")
    options.columnconfigure(1, weight=1)
    ttk.Label(win, text="IDs and PNG dimensions stay in place. Enter any extra IDs used "
                        "by custom scripts or engine code. Dynamic references require manual review.",
              wraplength=680, padding=8).pack(fill="x")

    footer = ttk.Frame(win, padding=8)
    footer.pack(side="bottom", fill="x")
    content = ttk.Frame(win, padding=8)
    content.pack(fill="both", expand=True)
    report = tk.Text(content, wrap="word", height=14, state="disabled")
    scroll = ttk.Scrollbar(content, orient="vertical", command=report.yview)
    report.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    report.pack(side="left", fill="both", expand=True)
    preview = None

    def show(lines):
        report.configure(state="normal")
        report.delete("1.0", "end")
        report.insert("1.0", "\n".join(lines))
        report.configure(state="disabled")

    def invalidate(*args):
        nonlocal preview
        preview = None
        apply_button.configure(state="disabled")

    def parameters():
        return dict(remove_blocks=blocks.get(), remove_tiles=tiles.get(),
                    keep_blocks=parse_keep_ids(keep_blocks.get()),
                    keep_tiles=parse_keep_ids(keep_tiles.get()))

    def preview_selected():
        nonlocal preview
        invalidate()
        try:
            preview = plan_cleanup(root, selected.get(), features, **parameters())
        except (OSError, ValueError) as exc:
            show([str(exc)])
            return
        result = preview
        lines = [
            f"{selected.get()} — {result.map_count} map header(s) use this blockset",
            f"Unused block IDs: {format_ids(result.unused_blocks)}",
            f"Block slots to clear: {format_ids(result.cleared_blocks)}",
            f"Trailing blocks to remove: {format_ids(result.trimmed_blocks)}",
        ]
        for path, ids in result.marked_tiles.items():
            lines.append(f"{path.name} tile slots to mark: {format_ids(ids)}")
        if tiles.get() and not result.marked_tiles:
            lines.append("No compiled tile slots need a black X.")
        for path, ids in result.padding_tiles.items():
            lines.append(f"{path.name} build padding to keep blank: {format_ids(ids)}")
        if result.warnings:
            lines.extend(("", "Review before cleanup:", *result.warnings))
        if not result.changes:
            if result.warnings:
                lines.extend(("", "The scan found no changes it could apply."))
            else:
                lines.extend(("", "No changes for this tileset with the selected options.",
                              "Scan all tilesets to find other cleanup candidates."))
        show(lines)
        if result.changes:
            apply_button.configure(state="normal")

    def scan_all():
        invalidate()
        try:
            settings = parameters()
            references = scan_project_references(root)
        except (OSError, ValueError) as exc:
            show([str(exc)])
            return
        lines = ["All tilesets. Select one and preview cleanup to apply changes.", ""]
        for name in names:
            try:
                result = plan_cleanup(root, name, features, references=references, **settings)
            except (OSError, ValueError) as exc:
                lines.append(f"{name}: {exc}")
                continue
            count = sum(map(len, result.marked_tiles.values()))
            lines.append(f"{name}: {len(result.unused_blocks)} unused blocks, "
                         f"{len(result.cleared_blocks)} to clear, {len(result.trimmed_blocks)} to trim"
                         + (f", {count} tile slots to mark" if tiles.get() else "")
                         + (" | review required" if result.warnings else ""))
        show(lines)

    def apply():
        if preview is None or not preview.changes:
            return
        if not messagebox.askyesno("Apply cleanup", "Write the previewed changes and create backups? "
                                   "Only proceed after reviewing IDs used by custom scripts and engine code.",
                                   parent=win):
            return
        try:
            current = plan_cleanup(root, selected.get(), features, **parameters())
            if current != preview:
                invalidate()
                show(["Sources changed since the preview. Run Preview cleanup again."])
                return
            write_resize(current.changes)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Cleanup failed", str(exc), parent=win)
            return
        app.clip = None
        if app.doc and getattr(app, "loaded", None) == selected.get():
            app.switch()
            if current.cleared_blocks:
                app.block = current.cleared_blocks[0]
                app.zoom_browser()
                app.draw_edit()
        elif app.doc:
            app.reload()
        invalidate()
        lines = ["Cleanup saved. Backup files were created for every changed file.",
                 f"Cleared block slots: {format_ids(current.cleared_blocks)}",
                 f"Removed trailing blocks: {format_ids(current.trimmed_blocks)}"]
        for path, ids in current.marked_tiles.items():
            lines.append(f"{path.name} tile slots marked with an X: {format_ids(ids)}")
        if tiles.get() and not current.marked_tiles:
            lines.append("No compiled tile slots needed a black X.")
        for path, ids in current.padding_tiles.items():
            lines.append(f"{path.name} build padding kept blank: {format_ids(ids)}")
        show(lines + ["", *(str(path.relative_to(root)) for path in current.changes)])

    ttk.Button(footer, text="Scan all tilesets", command=scan_all).pack(side="left")
    ttk.Button(footer, text="Preview cleanup", command=preview_selected).pack(side="left", padx=6)
    apply_button = ttk.Button(footer, text="Apply cleanup", command=apply, state="disabled")
    apply_button.pack(side="left")
    ttk.Button(footer, text="Close", command=win.destroy).pack(side="right")
    for variable in (selected, blocks, tiles, keep_blocks, keep_tiles):
        variable.trace_add("write", invalidate)
    show(["Choose a tileset and preview cleanup, or scan all tilesets."])
    modal_grab(win)
