"""Read linker-reported capacity without treating a cartridge size as free space."""

import re
from pathlib import Path

from .capacity import Capacity

REGIONS = "ROM0|ROMX|WRAM0|WRAMX|HRAM|SRAM|VRAM|OAM"
BANK_HEADER = re.compile(rf"^({REGIONS}) bank #(\d+):\s*$", re.I | re.M)
SUMMARY = re.compile(rf"^\s*({REGIONS}):\s*(\d+)\s+bytes?\s+used\s*/\s*(\d+)\s+(?:bytes?\s+)?free(?:\s+in\s+(\d+)\s+banks?)?\b", re.I | re.M)
SPAN = re.compile(r"^\s*(SECTION|EMPTY):\s*\$([\da-f]+)(?:-\$([\da-f]+))?\s+\(\$([\da-f]+) bytes?\)", re.I | re.M)
TOTAL = re.compile(r"^\s*TOTAL EMPTY:\s*\$([\da-f]+) bytes?\s*$", re.I | re.M)


def union_size(spans):
    end = size = 0
    for first, last in sorted(spans):
        if last > end:
            size += last - max(first, end)
            end = last
    return size


def bank_values(body):
    occupied, gaps = [], []
    matches = list(SPAN.finditer(body))
    if len(matches) != len(re.findall(r"(?mi)^\s*(?:SECTION|EMPTY):",body)):
        raise ValueError("Unrecognised linker address range")
    for m in matches:
        typ, first, last, length = m[1], int(m[2], 16), m[3], int(m[4], 16)
        if length == 0 and typ.upper() == "SECTION":
            continue
        if not last or int(last, 16) + 1 - first != length:
            raise ValueError("Inconsistent linker address range")
        span = (first, first + length)
        (gaps if typ.upper() == "EMPTY" else occupied).append(span)
    totals = TOTAL.findall(body)
    if len(totals) != 1:
        raise ValueError("No unique TOTAL EMPTY entry")
    free = int(totals[0], 16)
    if sum(last-first for first,last in gaps) != free or union_size(gaps) != free:
        raise ValueError("Reported free spans do not match TOTAL EMPTY")
    used = union_size(occupied)
    if union_size(occupied+gaps) != used+free:
        raise ValueError("Overlapping used and empty address ranges")
    spans = occupied+gaps
    if spans and max(b for _,b in spans)-min(a for a,_ in spans)!=used+free:
        raise ValueError("Unaccounted address gap in linker report")
    if not used and not free:
        raise ValueError("No bank capacity reported")
    return used, free, max((last-first for first,last in gaps), default=0)


def read_memory(path):
    path = Path(path)
    text = path.read_text(errors="replace")
    headers = list(BANK_HEADER.finditer(text))
    summaries = {}
    for m in SUMMARY.finditer(text[:headers[0].start()] if headers else text):
        region = m[1].upper()
        if region in summaries:
            raise ValueError("Ambiguous memory summary: " + region)
        summaries[region] = (int(m[2]), int(m[3]), int(m[4]) if m[4] else None)

    details = []
    seen = set()
    sizes = {}
    for i, m in enumerate(headers):
        region, bank = m[1].upper(), int(m[2])
        label = f"{region} bank ${bank:02X}"
        body = text[m.end():headers[i+1].start() if i+1<len(headers) else len(text)]
        if (region, bank) in seen:
            raise ValueError("Duplicate linker bank: " + label)
        seen.add((region,bank))
        if body.strip() == "EMPTY":
            details.append((region,label,None,"Completely empty bank"))
            continue
        try:
            values = bank_values(body)
            sizes.setdefault(region,set()).add(values[0]+values[1])
            details.append((region,label,values,""))
        except ValueError as exc:
            details.append((region,label,None,str(exc)))

    rows = []
    for region,(used,free,banks) in summaries.items():
        rows.append(Capacity("Build memory",region,used,used,used+free,
                    basis="RGBDS build summary",source=path.name,unit="bytes",
                    note=(f"Reported across {banks} bank(s). " if banks is not None else "") +
                    "Last link report only. Free space may be fragmented; unreported / unallocated banks are not counted."))
    for region,label,values,error in details:
        if error == "Completely empty bank":
            # Infer only from the same report, never from hard-coded mapper geometry.
            bank_sizes = sizes.get(region,set())
            summary = summaries.get(region)
            if summary and summary[2] and (summary[0]+summary[1]) % summary[2] == 0:
                bank_sizes = bank_sizes | {(summary[0]+summary[1])//summary[2]}
            if len(bank_sizes) == 1:
                size = next(iter(bank_sizes))
                values = (0,size,size)
                error = ""
        if values:
            used,free,largest = values
            rows.append(Capacity("Build banks", label, used, used, used+free,
                        basis="RGBDS bank ranges", source=path.name, unit="bytes",
                        largest_free=largest,
                        note="Last link report; section placement/alignment may further constrain the largest reported gap."))
        else:
            rows.append(Capacity("Build banks",label,None,basis="Unverified bank report",
                        source=path.name,unit="bytes",note=error))
    if not rows:
        raise ValueError("No recognised RGBDS memory summary or bank report")
    return rows
