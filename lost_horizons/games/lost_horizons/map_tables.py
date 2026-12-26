"""Source map tables for the original and MBC5 Lost Horizons engines."""

import re
from dataclasses import dataclass


@dataclass
class MapTable:
    path: object
    source: bytes
    end: int
    rows: list
    width: int

    def append(self, entry, constant):
        text = self.source.decode()
        text = text[:self.end] + f"\t{entry} ; {constant}\n" + text[self.end:]
        return self.source, text.encode()


def read_table(path, label, opcode, count, width=None, region=False):
    """Count each conditional branch once; never modify diagnostic entries."""
    raw = path.read_bytes()
    text = raw.decode()
    labels = list(re.finditer(r"(?m)^" + re.escape(label) + r"::?[ \t]*\r?\n", text))
    if len(labels) != 1:
        raise ValueError(f"Missing unique table {label}")
    start = labels[0].end()
    pos = start
    end = start
    rows = []
    stack = []
    found_width = None
    boundary = False
    for line in text[start:].splitlines(keepends=True):
        code = line.partition(";")[0].strip()
        if not code:
            pass
        elif re.fullmatch(r"table_width\s+\d+", code):
            if found_width is not None or rows or stack:
                raise ValueError(f"Unexpected table_width in {label}")
            found_width = int(code.split()[1])
            end = pos + len(line)
        elif re.match(r"^IF\s+", code, re.I):
            stack.append((rows, [], False))
            rows = []
        elif re.match(r"^(?:ELIF\s+|ELSE$)", code, re.I):
            if not stack:
                raise ValueError(f"Unmatched conditional in {label}")
            parent, branches, has_else = stack[-1]
            if has_else:
                raise ValueError(f"Conditional branch after ELSE in {label}")
            branches.append(rows)
            stack[-1] = (parent, branches, code.upper() == "ELSE")
            rows = []
        elif code.upper() == "ENDC":
            if not stack:
                raise ValueError(f"Unmatched ENDC in {label}")
            parent, branches, has_else = stack.pop()
            branches.append(rows)
            if not has_else:
                branches.append([])
            if len({len(branch) for branch in branches}) != 1:
                raise ValueError(f"Conditional changes table length in {label}")
            # All branches must occupy the same slots; retain all alternatives.
            rows = parent + [tuple(v for branch in branches for v in branch[i])
                             for i in range(len(rows))]
            end = pos + len(line)
        elif re.match(r"^" + opcode + r"\s+", code, re.I):
            rows.append((code.split(None, 1)[1],))
            end = pos + len(line)
        elif re.fullmatch(r"assert_table_length\s+" + ("NUM_REGION2_MAPS" if region else "NUM_MAPS"), code, re.I):
            end = pos
            boundary = True
            break
        elif region and re.fullmatch(r"ASSERT\s+@\s*-\s*" + label + r"\s*==\s*NUM_REGION2_MAPS\s*(?:\*\s*\d+)?", code, re.I):
            factor = re.search(r"\*\s*(\d+)$", code)
            if (int(factor[1]) if factor else 1) != (found_width or width):
                raise ValueError(f"Incorrect byte-length assertion in {label}")
            end = pos
            boundary = True
            break
        elif re.match(r"^ASSERT\s+", code, re.I):
            # Existing index assertions do not allocate bytes.
            end = pos + len(line)
        elif region and re.fullmatch(r"\w+::?", code):
            boundary = True
            break
        else:
            raise ValueError(f"Unsupported table directive in {label}: {code}")
        pos += len(line)
    if stack or not boundary:
        raise ValueError(f"Missing or unbalanced table boundary in {label}")
    if found_width is not None and width is not None and found_width != width:
        raise ValueError(f"Unexpected row width in {label}: {found_width}")
    if not (found_width or width):
        raise ValueError(f"Missing row width in {label}")
    if len(rows) != count:
        raise ValueError(f"{label}: expected {count} rows, found {len(rows)}")
    # Validate the actual data width, not just table_width's declaration.
    size = found_width or width
    for alternatives in rows:
        for value in alternatives:
            if len(value.split(",")) * (2 if opcode == "dw" else 1) != size:
                raise ValueError(f"Invalid {size}-byte row in {label}: {value}")
    return MapTable(path, raw, end, rows, size)


def bank_table_width(root):
    path = root / "data/maps/map_header_banks.asm"
    text = path.read_text()
    match = re.search(r"(?m)^MapHeaderBanks::?[ \t]*\n[ \t]*table_width[ \t]+([12])\b", text)
    if not match:
        raise ValueError("Unsupported map bank table width")
    return int(match[1])


def map_tables(root, main_count, region_count=None):
    """Return the relevant tables, with symbolic bank rows checked against pointers."""
    width = bank_table_width(root)
    prefix = "Region2" if region_count is not None else ""
    count = region_count if region_count is not None else main_count
    region = region_count is not None
    tables = {}
    for file, label, opcode, row_width in (
        ("data/maps/map_header_banks.asm", prefix + "MapHeaderBanks", "dw" if width == 2 else "db", width),
        ("data/maps/map_header_pointers.asm", prefix + "MapHeaderPointers", "dw", 2),
        ("data/maps/songs.asm", prefix + "MapSongBanks", "db", 2),
        ("data/wild/grass_water.asm", prefix + "WildDataPointers", "dw", 2),
    ):
        tables[file] = read_table(root / file, label, opcode, count, row_width, region)
    banks = tables["data/maps/map_header_banks.asm"].rows
    pointers = tables["data/maps/map_header_pointers.asm"].rows
    for index, (bank_row, pointer_row) in enumerate(zip(banks, pointers)):
        for value in bank_row:
            match = re.fullmatch(r"BANK\((\w+)\)", value, re.I)
            if match:
                if match[1] not in pointer_row:
                    raise ValueError(f"{prefix}MapHeaderBanks: map {index:#04x} bank and pointer disagree")
            elif re.fullmatch(r"\$[\da-fA-F]+|\d+", value):
                bank = int(value[1:], 16) if value.startswith("$") else int(value)
                if bank >= (512 if width == 2 else 256):
                    raise ValueError(f"{prefix}MapHeaderBanks: bank {value} exceeds supported range")
            else:
                raise ValueError(f"Unsupported map bank expression: {value}")
    return tables, "dw" if width == 2 else "db"


def validate_bank_tables(root):
    from ...map_data import map_ids

    ids = map_ids(root)
    for group in ("MAPGROUP_NIHON", "MAPGROUP_REGION_2"):
        count = sum(g == group for g, _ in ids.values())
        if group == "MAPGROUP_NIHON":
            map_tables(root, count)
        elif "Region2MapHeaderBanks" in (root / "data/maps/map_header_banks.asm").read_text():
            map_tables(root, 0, count)
