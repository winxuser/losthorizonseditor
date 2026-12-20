"""Assembly text reading and transactional source file updates."""

import os
import re
import shutil
import time


def asm_lines(path):
    return [line.split(";", 1)[0].strip() for line in path.read_text().splitlines() if line.split(";", 1)[0].strip()]


def source_path(root, relative):
    path = root / relative
    if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Unsafe source path: {relative}")
    return path


def incbin_labels(root, start):
    """Match labels on INCBIN lines and consecutive aliases above them."""
    result, aliases, visited = {}, {}, set()

    def read(path):
        if path in visited or not path.is_file():
            return
        visited.add(path)
        labels = []
        for line in asm_lines(path):
            include = re.fullmatch(r'INCLUDE\s+"([^"]+\.asm)"', line, re.I)
            if include:
                read(source_path(root, include[1]))
                labels.clear()
                continue
            constant = re.fullmatch(r"(?:DEF\s+)?(\w+)\s+(?:EQU|EQUS)\s+(\w+)", line, re.I)
            if constant:
                aliases[constant[1]] = constant[2]
            label = re.match(r"^(\w+)::?\s*(.*)$", line)
            if label:
                labels.append(label[1])
                line = label[2]
            if not line:
                continue
            binary = re.match(r'INCBIN\s+"([^"]+)"', line, re.I)
            if binary:
                relative = source_path(root, binary[1])
                for name in labels:
                    if name in result and result[name] != relative:
                        raise ValueError(f"Conflicting INCBIN definitions for {name}.")
                    result[name] = relative
            labels.clear()

    read(source_path(root, start))
    for label, target in aliases.items():
        visited_aliases = {label}
        while target in aliases and target not in visited_aliases:
            visited_aliases.add(target)
            target = aliases[target]
        if target in result:
            result.setdefault(label, result[target])
    return result


def write_resize(changes):
    stamp = str(time.time_ns())
    temps = {}
    backups = {}
    done = []
    for p, (old, new) in changes.items():
        if (p.read_bytes() if p.exists() else None) != old:
            raise ValueError("Source changed externally: " + str(p))
    try:
        for p, (old, new) in changes.items():
            if old is not None:
                backup = p.with_name(p.name + "." + stamp + ".bak")
                shutil.copy2(p, backup)
                backups[p] = backup
            if new is None:
                continue
            tmp = p.with_name(p.name + "." + stamp + ".tmp")
            temps[p] = tmp
            tmp.write_bytes(new)
            if old is not None:
                shutil.copymode(p, tmp)
        for p, (old, new) in changes.items():
            if new is None:
                p.unlink()
            elif old is None:
                os.link(temps[p], p)
            else:
                os.replace(temps[p], p)
            done.append(p)
    except OSError:
        for p in reversed(done):
            if p in backups:
                shutil.copy2(backups[p], p)
            else:
                p.unlink(missing_ok=True)
        raise
    finally:
        for tmp in temps.values():
            tmp.unlink(missing_ok=True)
