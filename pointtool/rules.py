"""校验规则：把点表里"装看不见"的问题一次报出来。

分两级：E（必须改，导不进博途或会导致地址冲突）和 W（建议改，现场会难受）。
规则本身可枚举、可测试——这也是这个工具跟"手点 Excel"最大的区别。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

from .model import Point, Signal, ident_ok


@dataclass(frozen=True)
class Issue:
    level: str          # "E" / "W"
    code: str           # 规则编号，报告里可引用
    row: int            # 源文件行号
    tag: str
    message: str

    def __str__(self) -> str:
        return f"[{self.level}{self.code}] 第 {self.row} 行 {self.tag or '(无位号)'}：{self.message}"


# 位号前缀的约定：DI_ / DO_ / AI_ / AO_ 表示这一点的方向。
# 但现场大量用设备缩写（SB 按钮、PE 光电、SQ 行程开关、LT 灯），那些不参与判断——
# 只看"像是类型前缀但写错了"的情况，否则真实点表会被警告刷屏。
TYPE_PREFIX = {"DI": Signal.DI, "DO": Signal.DO, "AI": Signal.AI, "AO": Signal.AO}
PREFIX_TYPO = {"AQ": "AO", "OA": "AO", "IA": "AI", "DA": "DI", "OD": "DO"}

AREA_FOR_SIGNAL = {
    Signal.DI: {"I"},
    Signal.DO: {"Q"},
    Signal.AI: {"I", "M"},          # M 区留给"换算后的工程量"，也允许直接接 I
    Signal.AO: {"Q", "M"},
}


def _dup_groups(values: Iterable[tuple[str, Point]]) -> dict[str, list[Point]]:
    groups: dict[str, list[Point]] = {}
    for value, point in values:
        if value:
            groups.setdefault(value, []).append(point)
    return {k: v for k, v in groups.items() if len(v) > 1}


def validate(points: list[Point]) -> list[Issue]:
    issues: list[Issue] = []

    def add(level: str, code: str, point: Point, message: str) -> None:
        issues.append(Issue(level, code, point.row, point.tag, message))

    # ── 逐点 ──────────────────────────────────────────────
    for p in points:
        for raw in p.issues:                      # 解析期的问题（地址看不懂等）
            add("E", "001", p, raw)
        if p.address is None and not any("地址" in msg for msg in p.issues):
            add("E", "001", p, "地址为空")

        ok, why = ident_ok(p.tag)
        if not ok:
            add("E", "002", p, f"位号不能直接当变量名：{why}")

        if p.address is not None:
            allowed = AREA_FOR_SIGNAL[p.signal]
            if p.address.area.value not in allowed:
                add("E", "004", p,
                    f"{p.signal.value} 不能挂在 {p.address.area.value} 区（只允许 {'/'.join(sorted(allowed))} 区）")

        if p.signal.is_bool and p.dtype != "BOOL":
            add("E", "006", p, f"{p.signal.value} 必须是 BOOL，现在是 {p.dtype}")
        if not p.signal.is_bool and p.dtype not in ("INT", "REAL"):
            add("E", "006", p, f"{p.signal.value} 必须是 INT/REAL，现在是 {p.dtype}")

        if not p.signal.is_bool:
            if p.eng_range is None:
                add("W", "007", p, "模拟量没有工程量程，接线清单能生成，但换算要你手填")
            elif p.eng_range[0] >= p.eng_range[1]:
                add("E", "007", p, f"工程量程写反了：{p.eng_range[0]} ~ {p.eng_range[1]}")
            if p.raw_range is None:
                add("W", "008", p, "没有原始量程，默认按 0~27648 处理")
            if not p.unit:
                add("W", "009", p, "没有单位，HMI 上只能显示裸数字")

        m = re.match(r"^([A-Z]{2})_", p.tag.upper())
        if m:
            prefix = m.group(1)
            if prefix in PREFIX_TYPO:
                add("W", "012", p,
                    f"位号前缀 {prefix}_ 应为 {PREFIX_TYPO[prefix]}_（信号类型是 {p.signal.value}）")
            elif prefix in TYPE_PREFIX and TYPE_PREFIX[prefix] != p.signal:
                add("W", "012", p,
                    f"位号前缀 {prefix}_ 与信号类型 {p.signal.value} 不一致")

        if p.name.strip() == p.tag.strip():
            add("W", "010", p, "没有中文名，注释里只有位号，现场看不懂")

    # ── 组内重复 ─────────────────────────────────────────
    for tag, group in _dup_groups((p.tag, p) for p in points).items():
        for p in group[1:]:
            add("E", "003", p, f"位号重复：{tag}（首次出现在第 {group[0].row} 行）")

    # ── 地址重叠 ─────────────────────────────────────────
    placed = [p for p in points if p.address is not None]
    for i, a in enumerate(placed):
        for b in placed[i + 1:]:
            if a.address.overlaps(b.address, a.dtype, b.dtype):
                add("E", "005", b,
                    f"地址与第 {a.row} 行 {a.tag} 重叠（{a.address} / {b.address}）")

    # ── 序号 ────────────────────────────────────────────
    seen_no: dict[int, Point] = {}
    for p in points:
        if p.no in seen_no:
            add("W", "011", p, f"序号重复：{p.no}（第 {seen_no[p.no].row} 行也用了）")
        else:
            seen_no[p.no] = p

    order = {"E": 0, "W": 1}
    return sorted(issues, key=lambda i: (order[i.level], i.row, i.code))


def summarize(points: list[Point]) -> dict:
    by_signal: dict[str, int] = {}
    by_zone: dict[str, int] = {}
    used_bits = 0
    for p in points:
        by_signal[p.signal.value] = by_signal.get(p.signal.value, 0) + 1
        zone = p.zone or "(未分区)"
        by_zone[zone] = by_zone.get(zone, 0) + 1
        if p.address:
            used_bits += p.address.width_bits(p.dtype)
    return {
        "total": len(points),
        "by_signal": by_signal,
        "by_zone": by_zone,
        "used_bits": used_bits,
    }


def address_map(points: list[Point]) -> dict[str, list[str]]:
    """按区给出每位/每字的占用，报告里画成矩阵，一眼看出哪里还没用。"""
    areas: dict[str, list[str]] = {"I": [], "Q": [], "M": []}
    for p in points:
        if p.address is None:
            continue
        area = p.address.area.value
        span = p.address.width_bits(p.dtype)
        for k in range(span):
            bit = p.address.start_bit + k
            byte, inner = divmod(bit, 8)
            label = f"{area}{byte}.{inner}"
            if label not in areas[area]:
                areas[area].append(label)
    for area in areas:
        areas[area].sort(key=lambda s: (int(s[1:].split(".")[0]), int(s.split(".")[1])))
    return areas
