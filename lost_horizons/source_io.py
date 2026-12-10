"""Assembly text reading and transactional source file updates."""

import os
import shutil
import time


def asm_lines(path):
    return [line.split(";", 1)[0].strip() for line in path.read_text().splitlines() if line.split(";", 1)[0].strip()]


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
