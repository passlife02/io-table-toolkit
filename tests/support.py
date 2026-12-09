"""测试用的临时目录与小工具。

注意：不往系统临时目录写东西——这台机器的 C:\\tmp 没权限，
所以统一落在仓库内的 .tmp/（已进 .gitignore）。
"""

from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path

from pointtool.model import Point, Signal, parse_address

REPO = Path(__file__).resolve().parents[1]
TMP = REPO / ".tmp"

HEADER = ["序号", "位号", "名称", "信号类型", "地址", "数据类型", "原始量程", "工程量程", "单位", "分区", "说明"]
HEADER_FIELDS = ["no", "tag", "name", "signal", "address", "dtype",
                 "raw_range", "eng_range", "unit", "zone", "note"]
MAPPING = {field: idx for idx, field in enumerate(HEADER_FIELDS)}


def tmpdir(name: str) -> Path:
    path = TMP / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_csv(path: Path, rows: list[list[str]], encoding: str = "utf-8", delimiter: str = ",") -> Path:
    buf = io.StringIO()
    csv.writer(buf, delimiter=delimiter, lineterminator="\n").writerows(rows)
    path.write_text(buf.getvalue(), encoding=encoding)
    return path


def sample_rows(with_header: bool = True) -> list[list[str]]:
    rows = []
    if with_header:
        rows.append(HEADER)
    rows += [
        ["1", "SB1_Start", "启动按钮", "DI", "I0.0", "BOOL", "", "", "", "塔机安全区", "常开"],
        ["2", "PE1_Feed", "入料光电", "DI", "I0.4", "BOOL", "", "", "", "环境监测区", "有料为 1"],
        ["3", "LT_Green", "运行灯", "DO", "Q0.3", "BOOL", "", "", "", "塔机安全区", ""],
        ["4", "AI_VFD_Current", "电流反馈", "AI", "IW64", "INT", "0~27648", "0~10", "A", "产线调试区", "4~20mA"],
        ["5", "AO_VFD_Speed", "频率给定", "AO", "QW80", "INT", "0~27648", "0~50", "Hz", "产线调试区", ""],
    ]
    return rows


def mk_point(tag: str = "P1", signal: Signal = Signal.DI, addr: str | None = "I0.0",
             dtype: str = "BOOL", raw=None, eng=None, unit: str = "", name: str | None = None,
             zone: str = "", note: str = "", no: int = 1, row: int = 2) -> Point:
    return Point(
        no=no, tag=tag, name=name or tag, signal=signal,
        address=parse_address(addr) if addr else None, dtype=dtype,
        raw_range=raw, eng_range=eng, unit=unit, zone=zone, note=note, row=row,
    )


# ── 生成一个最小 xlsx（inlineStr，不写 sharedStrings）────────

def make_xlsx(path: Path, rows: list[list[str]]) -> Path:
    def esc(text: str) -> str:
        return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))

    sheet_rows = []
    for i, row in enumerate(rows, start=1):
        cells = []
        for j, value in enumerate(row):
            ref = f"{chr(65 + j)}{i}"
            cells.append(
                f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{esc(value)}</t></is></c>'
            )
        sheet_rows.append(f'<row r="{i}">{"".join(cells)}</row>')

    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows)}</sheetData></worksheet>'
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="IO 点表" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/></Relationships>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '</Types>'
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/></Relationships>'
    )

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet)
    return path
