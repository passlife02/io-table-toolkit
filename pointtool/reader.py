"""读点表：CSV / Excel (.xlsx)，表头可以不在第一行。

现场点表很少是"干净"的：上面常有一行合并的大标题、有的是从第 3 行才开始、
列名各家叫法不同（位号 / 符号名 / TAG）。所以这里的做法是——
先在前 15 行里找"像表头的那一行"，再按别名把列认下来，
认不全就把缺的列留空，而不是直接报错退出。
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from .model import Address, Point, Signal, parse_address

NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}

# 列名别名：不同人写点表，列名叫法能差出三种
ALIASES: dict[str, tuple[str, ...]] = {
    "no": ("序号", "编号", "no", "№", "#"),
    "tag": ("位号", "符号名", "变量名", "tag", "symbol", "符号", "变量"),
    "name": ("名称", "点位名称", "中文名", "描述", "设备 / 用途", "设备/用途",
             "设备名称", "点表描述", "用途", "说明文字"),
    "signal": ("信号类型", "类型", "io类型", "信号", "io 类型", "i/o"),
    "address": ("地址", "绝对地址", "寄存器地址", "地址(绝对)", "plc地址", "plc 地址"),
    "dtype": ("数据类型", "plc类型", "plc 类型", "数据格式"),
    "raw_range": ("原始量程", "量程(原始)", "原始范围", "ad值范围"),
    "eng_range": ("工程量程", "量程(工程)", "工程范围", "物理量程", "测量范围"),
    "unit": ("单位", "工程单位", "unit"),
    "zone": ("分区", "区域", "工段", "子系统", "area"),
    "note": ("说明", "备注", "说明（逻辑 / 量程）", "说明(逻辑/量程)", "描述说明", "note"),
}

REQUIRED = ("tag", "address", "signal")

_RANGE_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*(?:~|～|-|\.\.|至)\s*(-?\d+(?:\.\d+)?)\s*$")
_SIGNAL_RE = re.compile(r"^(DI|DO|AI|AO)$", re.I)


# ── 单元格文本 → 数据结构 ───────────────────────────────────

def _norm(s: str) -> str:
    return re.sub(r"\s+", "", (s or "")).lower().replace("（", "(").replace("）", ")")


def parse_range(text: str) -> tuple[float, float] | None:
    """'0~27648' / '4~20mA' / '0.5-30' → (0, 27648)。认不出返回 None。"""
    if not text:
        return None
    m = _RANGE_RE.match(str(text).strip().rstrip("mA").strip())
    if not m:
        # 允许 "4~20mA" 这种带单位的
        m2 = re.search(r"(-?\d+(?:\.\d+)?)\s*(?:~|～|-)\s*(-?\d+(?:\.\d+)?)", str(text))
        if not m2:
            return None
        a, b = float(m2.group(1)), float(m2.group(2))
        return (a, b) if a <= b else (b, a)
    a, b = float(m.group(1)), float(m.group(2))
    return (a, b) if a <= b else (b, a)


def parse_signal(text: str) -> Signal | None:
    m = _SIGNAL_RE.match(str(text or "").strip())
    return Signal(m.group(1).upper()) if m else None


def _cell_int(text: str, fallback: int) -> int:
    m = re.search(r"\d+", str(text or ""))
    return int(m.group()) if m else fallback


# ── XLSX ───────────────────────────────────────────────────

def _shared_strings(zf: zipfile.ZipFile) -> list[str]:
    try:
        raw = zf.read("xl/sharedStrings.xml")
    except KeyError:
        return []
    root = ET.fromstring(raw)
    out = []
    for si in root.findall("m:si", NS):
        # 富文本会拆成多个 <r><t>，拼起来才是完整文本
        parts = [t.text or "" for t in si.iter(f"{{{NS['m']}}}t")]
        out.append("".join(parts))
    return out


def _sheet_targets(zf: zipfile.ZipFile) -> list[tuple[str, str]]:
    """按 workbook.xml 的顺序列出（表名, 段落路径），不猜 sheet1.xml。"""
    try:
        wb = ET.fromstring(zf.read("xl/workbook.xml"))
        rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    except KeyError:
        return [("Sheet1", "xl/worksheets/sheet1.xml")]
    rel_map = {rel.get("Id"): (rel.get("Target") or "").lstrip("/") for rel in rels}
    out: list[tuple[str, str]] = []
    for sh in wb.iter(f"{{{NS['m']}}}sheet"):
        rid = sh.get(f"{{{NS['r']}}}id")
        target = rel_map.get(rid, "")
        if not target:
            continue
        if not target.startswith("xl/"):
            target = "xl/" + target
        out.append((sh.get("name", ""), target))
    return out


def _col_index(ref: str) -> int:
    letters = re.match(r"([A-Z]+)", ref or "")
    if not letters:
        return 0
    n = 0
    for ch in letters.group(1):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _rows_from_sheet(xml: bytes, shared: list[str]) -> list[list[str]]:
    sheet = ET.fromstring(xml)
    rows: list[list[str]] = []
    for row in sheet.iter(f"{{{NS['m']}}}row"):
        values: dict[int, str] = {}
        for c in row.findall("m:c", NS):
            col = _col_index(c.get("r", ""))
            t = c.get("t")
            if t == "inlineStr":
                node = c.find("m:is", NS)
                text = "".join(x.text or "" for x in node.iter(f"{{{NS['m']}}}t")) if node is not None else ""
            else:
                v = c.find("m:v", NS)
                text = (v.text if v is not None else "") or ""
                if t == "s" and text:
                    idx = int(text)
                    text = shared[idx] if idx < len(shared) else ""
            values[col] = text.strip()
        if values:
            rows.append([values.get(i, "") for i in range(max(values) + 1)])
    return rows


def read_xlsx_sheets(path: str | Path) -> list[tuple[str, list[list[str]]]]:
    """所有工作表都读出来。现场点表常把「说明」放在第一张，点表在第二张。"""
    with zipfile.ZipFile(path) as zf:
        shared = _shared_strings(zf)
        out = []
        for name, target in _sheet_targets(zf):
            try:
                xml = zf.read(target)
            except KeyError:
                continue
            out.append((name, _rows_from_sheet(xml, shared)))
    return out


def read_xlsx(path: str | Path) -> list[list[str]]:
    """只要第一张表（保持单表语义的兼容入口）。"""
    sheets = read_xlsx_sheets(path)
    return sheets[0][1] if sheets else []


def read_csv(path: str | Path) -> list[list[str]]:
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "gbk", "utf-8"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:                                    # pragma: no cover - 三种都失败极少见
        text = raw.decode("utf-8", "replace")
    sample = text[:4096]
    delim = "\t" if sample.count("\t") > sample.count(",") else ","
    return [[c.strip() for c in row] for row in csv.reader(io.StringIO(text), delimiter=delim)]


def read_rows(path: str | Path) -> list[list[str]]:
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        return read_xlsx(p)
    if suffix in (".csv", ".txt", ".tsv"):
        return read_csv(p)
    raise ValueError(f"不认识的格式：{p.suffix}（支持 .xlsx / .csv / .tsv）")


# ── 表头定位与列映射 ───────────────────────────────────────

def find_header(rows: list[list[str]], scan: int = 15) -> tuple[int, dict[str, int]]:
    """在前 scan 行里找表头，返回（行号, 列名→下标）。"""
    best: tuple[int, dict[str, int]] = (-1, {})
    for i, row in enumerate(rows[:scan]):
        mapping: dict[str, int] = {}
        for j, cell in enumerate(row):
            key = _norm(cell)
            if not key:
                continue
            for field, names in ALIASES.items():
                if field in mapping:
                    continue
                if key in {_norm(n) for n in names}:
                    mapping[field] = j
                    break
        if len(mapping) > len(best[1]):
            best = (i, mapping)
    return best


def to_points(rows: list[list[str]], header_row: int, mapping: dict[str, int]) -> tuple[list[Point], list[str]]:
    """表头之后逐行转点。空行跳过，缺列留空，解析错误记在点上。"""
    missing = [f for f in REQUIRED if f not in mapping]
    warnings: list[str] = []
    if missing:
        warnings.append(f"表头缺少必需列：{'、'.join(missing)}")

    points: list[Point] = []
    for offset, row in enumerate(rows[header_row + 1:], start=header_row + 2):
        if not any(c.strip() for c in row):
            continue

        def get(field: str) -> str:
            j = mapping.get(field)
            return row[j].strip() if j is not None and j < len(row) else ""

        tag = get("tag")
        if not tag and not get("address") and not get("signal"):
            continue                      # 表尾的说明行

        issues: list[str] = []
        addr: Address | None = None
        addr_text = get("address")
        if addr_text:
            try:
                addr = parse_address(addr_text)
            except ValueError as exc:
                issues.append(f"地址解析失败：{exc}")
        else:
            issues.append("地址为空")

        signal = parse_signal(get("signal"))
        if signal is None:
            issues.append(f"信号类型不认识：{get('signal')!r}（要 DI/DO/AI/AO）")

        dtype = get("dtype").upper().replace(" ", "")
        if not dtype and signal is not None:
            dtype = "BOOL" if signal.is_bool else "INT"
        elif dtype in ("BOOL", "BOOL[BOOL]"):
            dtype = "BOOL"

        # 量程：优先读两列工程量程/原始量程；认不出就从"说明"里捞
        raw_range = parse_range(get("raw_range"))
        eng_range = parse_range(get("eng_range"))
        note = get("note")
        if signal is not None and not signal.is_bool and raw_range is None:
            for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(?:~|～|-)\s*(\d+(?:\.\d+)?)", note):
                cand = (float(m.group(1)), float(m.group(2)))
                if cand[1] > 1000:                 # 0~27648 这种一眼是原始量程
                    raw_range = cand
                    break
        unit = get("unit")
        if not unit and signal is not None and not signal.is_bool:
            for token in ("℃", "°C", "m/s", "mm", "MPa", "kPa", "%", "A", "V", "kW", "t", "dB"):
                if token in note:
                    unit = token
                    break

        no_text = get("no")
        points.append(Point(
            no=_cell_int(no_text, len(points) + 1),
            tag=tag,
            name=get("name") or tag,
            signal=signal or Signal.DI,
            address=addr,
            dtype=dtype or "BOOL",
            raw_range=raw_range,
            eng_range=eng_range,
            unit=unit,
            zone=get("zone"),
            note=note,
            row=offset,
            issues=issues,
        ))
    return points, warnings


def load(path: str | Path) -> tuple[list[Point], list[str]]:
    """读文件 → 点列表。xlsx 会挨个表试，直到找到像点表的那一张。"""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        sheets = read_xlsx_sheets(p)
        if not sheets:
            raise ValueError(f"{p.name} 里没有可读的工作表")
        for name, rows in sheets:
            idx, mapping = find_header(rows)
            if idx < 0 or not all(f in mapping for f in REQUIRED):
                continue
            points, warnings = to_points(rows, idx, mapping)
            if not points:
                continue
            return points, [f"从工作表「{name}」读取"] + warnings
        raise ValueError(
            "所有工作表都没找到点表表头：需要在某一行出现「位号 / 地址 / 信号类型」这类列名"
        )

    rows = read_rows(p)
    idx, mapping = find_header(rows)
    if idx < 0 or not mapping:
        raise ValueError("找不到表头：前 15 行里没有出现「位号 / 地址 / 信号类型」这类列名")
    return to_points(rows, idx, mapping)
