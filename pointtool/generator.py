"""生成物：SCL 源文件（UDT + DB + 映射 FC）、接线清单 CSV、校验报告 Markdown。

为什么发 SCL 而不是直接发 .ap17 工程：SCL 是纯文本，能进 Git、能 diff、
博途里「外部源文件 → 从源生成块」一步导入；工程文件是二进制，交付和评审都不方便。
"""

from __future__ import annotations

import csv
import io
from datetime import datetime
from pathlib import Path

from .model import Point
from .rules import Issue, address_map, summarize

HEADER_NOTE = "由 io-table-toolkit 从点表生成，改点表后重跑，不要手改本文件。"

# 博途里习惯写 Bool / Int / Real；点表里大家写 BOOL / INT / REAL，转一下
SCL_TYPE = {"BOOL": "Bool", "INT": "Int", "REAL": "Real", "WORD": "Word", "DINT": "DInt", "DWORD": "DWord"}


def _scl_type(dtype: str) -> str:
    return SCL_TYPE.get(dtype.upper(), dtype)


def _cell(text: str) -> str:
    return (text or "").replace("|", "｜").replace("\n", " ").strip()


def scl_udt(points: list[Point], type_name: str = "UDT_IO") -> str:
    out = [
        f"// {HEADER_NOTE}",
        f"// 点数：{len(points)}",
        "",
        f'TYPE "{type_name}"',
        "VERSION : 0.1",
        "   STRUCT",
    ]
    for p in points:
        out.append(f"      {p.tag} : {_scl_type(p.dtype)};".ljust(46) + f"// {p.comment()}")
    out += ["   END_STRUCT;", "END_TYPE", ""]
    return "\n".join(out)


def _init_value(p: Point) -> str:
    if p.dtype == "BOOL":
        return "false"
    if p.dtype == "REAL":
        return "0.0"
    return "0"


def scl_db(points: list[Point], db_name: str = "DB_IO") -> str:
    out = [
        f"// {HEADER_NOTE}",
        "// 优化访问：按符号寻址，不生成绝对偏移，改点表不影响已有程序",
        "",
        f'DATA_BLOCK "{db_name}"',
        "{ S7_Optimized_Access := 'TRUE' }",
        "VERSION : 0.1",
        "NON_RETAIN",
        "   VAR",
    ]
    for p in points:
        out.append(
            f"      {p.tag} : {_scl_type(p.dtype)} := {_init_value(p)};".ljust(50) + f"// {p.comment()}"
        )
    out += ["   END_VAR", "", "BEGIN", "", "END_DATA_BLOCK", ""]
    return "\n".join(out)


def scl_map(points: list[Point], db_name: str = "DB_IO", fc_name: str = "FC_IO_Map") -> str:
    """生成 I/O 映射：DI/AI 抄进 DB，DO/AO 从 DB 写出。用绝对地址，不依赖变量表。"""
    out = [
        f"// {HEADER_NOTE}",
        "// 用法：在 OB1 里每周期调用一次；AI 已按点表量程换算成工程量",
        "",
        f'FUNCTION "{fc_name}" : Void',
        "{ S7_Optimized_Access := 'TRUE' }",
        "VERSION : 0.1",
        "   VAR_INPUT",
        "   END_VAR",
        "   VAR_TEMP",
        "   END_VAR",
        "   BEGIN",
    ]
    for p in points:
        if p.address is None:
            continue
        addr = str(p.address)
        whole = f'"{db_name}".{p.tag}'
        if p.signal.value == "DI":
            out.append(f"      {whole} := %{addr};".ljust(44) + f"// {p.comment()}")
        elif p.signal.value == "DO":
            out.append(f"      %{addr} := {whole};".ljust(44) + f"// {p.comment()}")
        elif p.signal.value == "AI":
            if p.scale is not None:
                s = _fmt(p.scale)
                o = _fmt(p.offset or 0.0)
                expr = f"INT_TO_REAL(%{addr}) * {s} + ({o})"
                out.append(f"      {whole} := {expr};".ljust(44) + f"// {p.comment()}  [{_range_text(p)}]")
            else:
                out.append(f"      {whole} := INT_TO_REAL(%{addr});".ljust(44)
                           + f"// {p.comment()}  未给量程，原样搬运，换算待补")
        elif p.signal.value == "AO":
            if p.eng_range:
                e0, e1 = p.eng_range
                span = e1 - e0 or 1.0
                expr = f"REAL_TO_INT(({whole} - ({_fmt(e0)})) / {_fmt(span)} * 27648.0)"
                out.append(f"      %{addr} := {expr};".ljust(44) + f"// {p.comment()}  [{_range_text(p)}]")
            else:
                out.append(f"      %{addr} := REAL_TO_INT({whole});".ljust(44)
                           + f"// {p.comment()}  未给量程，原样搬运")
    out += ["   END_FUNCTION", ""]
    return "\n".join(out)


def _fmt(v: float) -> str:
    text = f"{v:.6f}".rstrip("0").rstrip(".")
    return text or "0"


def _range_text(p: Point) -> str:
    raw = p.raw_range or (0.0, 27648.0)
    if p.eng_range:
        return f"{raw[0]:g}~{raw[1]:g} → {p.eng_range[0]:g}~{p.eng_range[1]:g}{p.unit}"
    return f"{raw[0]:g}~{raw[1]:g}"


def wiring_csv(points: list[Point]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["序号", "分区", "位号", "名称", "信号类型", "数据类型", "地址", "单位", "备注"])
    for p in points:
        writer.writerow([
            p.no, p.zone, p.tag, p.name, p.signal.value, p.dtype,
            str(p.address) if p.address else "", p.unit, p.note,
        ])
    return buf.getvalue()


def report_md(
    points: list[Point],
    issues: list[Issue],
    source: str,
    warnings: list[str] | None = None,
    generated: list[str] | None = None,
) -> str:
    errors = [i for i in issues if i.level == "E"]
    warns = [i for i in issues if i.level == "W"]
    stats = summarize(points)
    lines = [
        f"# 点表校验报告 · {Path(source).name}",
        "",
        f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 源文件：`{source}`",
        f"- 结论：**{'可以导入' if not errors else '有 %d 处必须先改' % len(errors)}**"
        f"（错误 {len(errors)} · 警告 {len(warns)}）",
        "",
        "## 概览",
        "",
        "| 项目 | 值 |",
        "| --- | --- |",
        f"| 点数 | {stats['total']} |",
        f"| 按信号 | {'，'.join(f'{k} {v}' for k, v in sorted(stats['by_signal'].items()))} |",
        f"| 按分区 | {'，'.join(f'{k} {v}' for k, v in stats['by_zone'].items())} |",
        f"| 占用位数 | {stats['used_bits']} bit（模拟量按 16/32 bit 折算） |",
    ]

    if warnings:
        lines += ["", "## 读取提示", ""] + [f"- {w}" for w in warnings]

    lines += ["", "## 错误（必须改）", ""]
    if errors:
        lines += ["| 行 | 位号 | 规则 | 问题 |", "| --- | --- | --- | --- |"]
        lines += [f"| {i.row} | {_cell(i.tag)} | {i.code} | {_cell(i.message)} |" for i in errors]
    else:
        lines.append("无。地址、类型、命名都没问题。")

    lines += ["", "## 警告（建议改）", ""]
    if warns:
        lines += ["| 行 | 位号 | 规则 | 提示 |", "| --- | --- | --- | --- |"]
        lines += [f"| {i.row} | {_cell(i.tag)} | {i.code} | {_cell(i.message)} |" for i in warns]
    else:
        lines.append("无。")

    amap = address_map(points)
    lines += ["", "## 地址占用", ""]
    for area in ("I", "Q", "M"):
        slots = amap.get(area) or []
        if not slots:
            continue
        by_byte: dict[int, list[int]] = {}
        for label in slots:
            byte_text, bit_text = label[1:].split(".")
            by_byte.setdefault(int(byte_text), []).append(int(bit_text))
        lines.append(f"`{area}` 区（● 已用，· 空闲）")
        lines.append("")
        lines.append("| 字节 | 7 | 6 | 5 | 4 | 3 | 2 | 1 | 0 |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
        for byte in sorted(by_byte):
            cells = ["●" if b in by_byte[byte] else "·" for b in range(7, -1, -1)]
            lines.append(f"| {byte} | " + " | ".join(cells) + " |")
        lines.append("")

    if generated:
        lines += ["## 生成物", ""] + [f"- `{g}`" for g in generated] + [""]

    lines += [
        "## 校验规则",
        "",
        "| 编号 | 级别 | 规则 |",
        "| --- | --- | --- |",
        "| 001 | E | 地址为空或格式不认识 |",
        "| 002 | E | 位号不能直接当 SCL 变量名（非法字符 / 关键字冲突 / 超过 23 字符） |",
        "| 003 | E | 位号重复 |",
        "| 004 | E | 信号类型与地址区不匹配（DI→I、DO→Q、AI→I/M、AO→Q/M） |",
        "| 005 | E | 地址重叠（BOOL 按位、INT 16 bit、REAL 32 bit） |",
        "| 006 | E | 数据类型与信号类型不匹配 |",
        "| 007 | E/W | 工程量程缺失或写反 |",
        "| 008 | W | 模拟量缺原始量程，按 0~27648 处理 |",
        "| 009 | W | 模拟量缺单位 |",
        "| 010 | W | 缺中文名 |",
        "| 011 | W | 序号重复 |",
        "| 012 | W | 位号前缀与信号类型不一致（AQ_ 应为 AO_；设备缩写不参与） |",
        "",
    ]
    return "\n".join(lines)
