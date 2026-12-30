"""Preview and apply unused block and tile cleanup."""

import tkinter as tk
from tkinter import messagebox, ttk

from .source_io import write_resize
from .theme import modal_grab
from .tile_usage import inspect_tiles
from .unused_assets import plan_cleanup, plan_project_cleanup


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
    ttk.Label(win, text="Scan all tilesets to plan a project-wide cleanup, including shared graphics. "
                        "IDs and PNG dimensions stay in place. Keep extra IDs used by custom scripts "
                        "or engine code; dynamic references require manual review.",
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
    preview_all = False

    def show(lines):
        report.configure(state="normal")
        report.delete("1.0", "end")
        report.insert("1.0", "\n".join(lines))
        report.configure(state="disabled")

    def invalidate(*args):
        nonlocal preview, preview_all
        preview = None
        preview_all = False
        apply_button.configure(state="disabled")

    def parameters():
        return dict(remove_blocks=blocks.get(), remove_tiles=tiles.get(),
                    keep_blocks=parse_keep_ids(keep_blocks.get()),
                    keep_tiles=parse_keep_ids(keep_tiles.get()))

    def inspect_usage():
        invalidate()
        try:
            settings = parameters()
            settings.pop("remove_tiles")
            sheets = inspect_tiles(root, selected.get(), features, **settings)
        except (OSError, ValueError) as exc:
            show([str(exc)])
            return
        lines = [f"Tile usage: {selected.get()}",
                 "Counts are metatile cells, not map placements. Possible counts refer to remaining cells with unresolved bank or sheet ownership. Remaining assumes the "
                 "project-wide block cleanup option above. Nothing is written.",
                 "Candidate / Marked X = no saved references found; After cleanup = "
                 "only unused blocks still refer to this slot. Review protected IDs "
                 "and custom scripts before drawing. Identical pixels are not necessarily "
                 "interchangeable (collision, attributes and runtime tile IDs can differ)."]
        for sheet in sheets:
            lines.extend(("", f"{sheet.path.name} — VRAM bank "
                          + "/".join(map(str, sheet.banks)),
                          "Shared by: " + (", ".join(sheet.owners) or "unresolved")))
            for status in ("Candidate", "Marked X", "After cleanup", "Protected",
                           "Referenced", "Padding", "Padding / review", "Review"):
                ids = [slot.id for slot in sheet.slots if slot.status == status]
                if ids:
                    lines.append(f"{status} ({len(ids)}): {format_ids(ids)}")
            lines.extend(("", "ID    Saved    Remaining    Possible    Status / Identical pixels"))
            for slot in sheet.slots:
                duplicates = (" / same as " + format_ids(slot.duplicates)) if slot.duplicates else ""
                lines.append(f"{slot.id:02X}    {slot.cells:5}    {slot.remaining:9}    "
                             f"{slot.possible:8}    {slot.status}{duplicates}")
            if sheet.warnings:
                lines.extend(("", "Review:", *sheet.warnings))
        show(lines)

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
        nonlocal preview, preview_all
        invalidate()
        try:
            preview = plan_project_cleanup(root, names, features, **parameters())
        except (OSError, ValueError) as exc:
            show([str(exc)])
            return
        preview_all = True
        result = preview
        lines = [f"Project-wide preview: {result.layout_count} map layout files read, "
                 f"{len(result.blocksets)} blocksets checked.", ""]
        for name, plan in result.blocksets.items():
            lines.append(f"{name}: {plan.map_count} maps / {len(plan.unused_blocks)} unused blocks, "
                         f"{len(plan.cleared_blocks)} to clear, {len(plan.trimmed_blocks)} to trim")
            if plan.cleared_blocks:
                lines.append("  Clear: " + format_ids(plan.cleared_blocks))
            if plan.trimmed_blocks:
                lines.append("  Trim: " + format_ids(plan.trimmed_blocks))
        if tiles.get():
            lines.extend(("", f"{sum(map(len, result.marked_tiles.values()))} unused tile slots "
                              "to mark across shared and individual graphics sheets:"))
            for path, ids in result.marked_tiles.items():
                lines.append(f"{path.name}: {format_ids(ids)}")
            for path, ids in result.padding_tiles.items():
                lines.append(f"{path.name} build padding to keep blank: {format_ids(ids)}")
        if result.warnings:
            lines.extend(("", "Review before cleanup:", *result.warnings))
        lines.extend(("", f"{len(result.changes)} source files to update. "
                          "Apply cleanup writes this entire preview with backups."))
        show(lines)
        if result.changes:
            apply_button.configure(state="normal")

    def apply():
        if preview is None or not preview.changes:
            return
        scope = "the entire project" if preview_all else selected.get()
        if not messagebox.askyesno("Apply cleanup", f"Write changes for {scope} and create backups? "
                                   "Only proceed after reviewing IDs used by custom scripts and engine code.",
                                   parent=win):
            return
        try:
            current = (plan_project_cleanup(root, names, features, **parameters()) if preview_all
                       else plan_cleanup(root, selected.get(), features, **parameters()))
            if current != preview:
                invalidate()
                show(["Sources changed since the preview. Run Preview cleanup again."])
                return
            write_resize(current.changes)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Cleanup failed", str(exc), parent=win)
            return
        app.clip = None
        active_plan = (current.blocksets.get(getattr(app, "loaded", None)) if preview_all
                       else current if getattr(app, "loaded", None) == selected.get() else None)
        if app.doc and active_plan is not None:
            app.switch()
            if active_plan.cleared_blocks:
                app.block = active_plan.cleared_blocks[0]
                app.zoom_browser()
                app.draw_edit()
        elif app.doc:
            app.reload()
        if preview_all:
            lines = ["Project-wide cleanup saved. Backup files were created for every changed file.",
                     f"Cleared block slots: {sum(len(p.cleared_blocks) for p in current.blocksets.values())}",
                     f"Removed trailing blocks: {sum(len(p.trimmed_blocks) for p in current.blocksets.values())}"]
        else:
            lines = ["Cleanup saved. Backup files were created for every changed file.",
                     f"Cleared block slots: {format_ids(current.cleared_blocks)}",
                     f"Removed trailing blocks: {format_ids(current.trimmed_blocks)}"]
        invalidate()
        for path, ids in current.marked_tiles.items():
            lines.append(f"{path.name} tile slots marked with an X: {format_ids(ids)}")
        if tiles.get() and not current.marked_tiles:
            lines.append("No compiled tile slots needed a black X.")
        for path, ids in current.padding_tiles.items():
            lines.append(f"{path.name} build padding kept blank: {format_ids(ids)}")
        show(lines + ["", *(str(path.relative_to(root)) for path in current.changes)])

    ttk.Button(options, text="Inspect tile usage", command=inspect_usage).grid(
        row=0, column=2, padx=(8, 0))
    ttk.Button(footer, text="Scan all / preview cleanup", command=scan_all).pack(side="left")
    ttk.Button(footer, text="Preview cleanup", command=preview_selected).pack(side="left", padx=6)
    apply_button = ttk.Button(footer, text="Apply cleanup", command=apply, state="disabled")
    apply_button.pack(side="left")
    ttk.Button(footer, text="Close", command=win.destroy).pack(side="right")
    for variable in (selected, blocks, tiles, keep_blocks, keep_tiles):
        variable.trace_add("write", invalidate)
    show(["Choose a tileset and preview cleanup, or scan all tilesets."])
    modal_grab(win)
