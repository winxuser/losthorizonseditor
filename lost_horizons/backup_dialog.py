"""Project backup cleanup dialog."""

import os
from pathlib import Path
from tkinter import messagebox


def clean_backups(root, parent, status):
    root = root.resolve()
    files = []
    errors = []
    total = 0

    def scan_error(exc):
        errors.append(str(exc))
    for folder, dirs, names in os.walk(root, followlinks=False, onerror=scan_error):
        dirs[:] = [d for d in dirs if d != ".git" and not (Path(folder) / d).is_symlink()]
        for name in names:
            if not name.endswith(".bak"):
                continue
            p = Path(folder) / name
            try:
                if p.is_symlink() or not p.is_file():
                    continue
                total += p.stat().st_size
                files.append(p)
            except OSError as exc:
                errors.append(str(exc))
    if errors:
        messagebox.showwarning(
            "Clean backups",
            "Scan incomplete; no files deleted.\n" + "\n".join(errors[:5]),
            parent=parent
        )
        return
    if not files:
        messagebox.showinfo("Clean backups", "No .bak files found in this project.", parent=parent)
        return
    if not messagebox.askyesno(
        "Clean backups",
        f"Project: {root}\n\nPermanently delete {len(files):,} .bak files ({total/1048576:.2f} MiB)?\n\nOriginal files will not be changed. Deleted backups cannot be recovered through the app.",
        parent=parent
    ):
        return
    deleted = 0
    for p in files:
        try:
            if p.is_symlink() or not p.is_file() or not p.resolve().is_relative_to(root):
                errors.append(f"Skipped changed path: {p}")
                continue
            p.unlink()
            deleted += 1
        except OSError as exc:
            errors.append(str(exc))
    result = f"Deleted {deleted:,} of {len(files):,} backup files."
    status.set(result)
    if errors:
        messagebox.showwarning("Clean backups", result + "\n\n" + "\n".join(errors[:5]), parent=parent)
    else:
        messagebox.showinfo("Clean backups", result, parent=parent)
