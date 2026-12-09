"""点表模型：一个点 = 一行 Excel。

字段刻意跟现场点表一一对应，不做额外抽象——点表的字段就是甲方给的字段，
工具的价值在于"把这些字变成能导入的东西"，而不是发明一套新格式。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum

# ── 信号类型 ───────────────────────────────────────────────

class Signal(str, Enum):
    DI = "DI"
    DO = "DO"
    AI = "AI"
    AO = "AO"

    @property
    def is_bool(self) -> bool:
        return self in (Signal.DI, Signal.DO)

    @property
    def expect_area(self) -> str:
        """DI 来自输入区，DO 来自输出区；模拟量允许 I/Q/M。"""
        return {"DI": "I", "DO": "Q", "AI": "I", "AO": "Q"}[self.value]

    @property
    def expect_dtype(self) -> str:
        return "BOOL" if self.is_bool else "INT"


class Area(str, Enum):
    """PLC 存储区。DB 区留给将来（博途里 DB 不需要地址）。"""

    INPUT = "I"
    OUTPUT = "Q"
    MERKER = "M"


# ── 地址 ───────────────────────────────────────────────────

_BIT_RE = re.compile(r"^([IQM])(\d+)\.([0-7])$")
_WORD_RE = re.compile(r"^([IQM])W(\d+)$")

MAX_BYTE = 1023
MAX_WORD = 1023


@dataclass(frozen=True, order=True)
class Address:
    """一个绝对地址。BOOL 用 bit 定位，INT/REAL 用字定位，重叠判断统一折算成位。"""

    area: Area
    offset: int          # BOOL: 字节号；INT/REAL: 字号
    bit: int | None      # BOOL 才有

    @property
    def is_bit(self) -> bool:
        return self.bit is not None

    @property
    def start_bit(self) -> int:
        """折算到位坐标，只用于判重叠。位地址按字节、字地址按字（16 bit）折算。"""
        if self.is_bit:
            return self.offset * 8 + (self.bit or 0)
        return self.offset * 16

    def width_bits(self, dtype: str) -> int:
        if dtype == "BOOL":
            return 1
        return 32 if dtype == "REAL" else 16

    def overlaps(self, other: "Address", dtype: str, other_dtype: str) -> bool:
        if self.area != other.area:
            return False
        a0, a1 = self.start_bit, self.start_bit + self.width_bits(dtype) - 1
        b0, b1 = other.start_bit, other.start_bit + self.width_bits(other_dtype) - 1
        return a0 <= b1 and b0 <= a1

    def __str__(self) -> str:
        if self.is_bit:
            return f"{self.area.value}{self.offset}.{self.bit}"
        return f"{self.area.value}W{self.offset}"


def parse_address(text: str) -> Address:
    """解析 "I0.0" / "Q2.5" / "IW64" / "QW80" / "MW100"。"""
    s = (text or "").strip().replace(" ", "").replace("%", "").upper()
    if not s:
        raise ValueError("地址为空")
    m = _BIT_RE.match(s)
    if m:
        area, byte, bit = Area(m.group(1)), int(m.group(2)), int(m.group(3))
        if byte > MAX_BYTE:
            raise ValueError(f"字节号越界：{byte} > {MAX_BYTE}")
        return Address(area, byte, bit)
    m = _WORD_RE.match(s)
    if m:
        area, word = Area(m.group(1)), int(m.group(2))
        if word > MAX_WORD:
            raise ValueError(f"字号越界：{word} > {MAX_WORD}")
        return Address(area, word, None)
    raise ValueError(f"地址格式不认识：{text!r}（要 I0.0 / QW80 这种）")


# ── 点 ─────────────────────────────────────────────────────

@dataclass
class Point:
    no: int
    tag: str                      # 位号，生成 SCL 变量名
    name: str                     # 中文名，进注释和接线清单
    signal: Signal
    address: Address | None
    dtype: str                    # BOOL / INT / REAL
    raw_range: tuple[float, float] | None = None   # 原始量程（AI/AO 用）
    eng_range: tuple[float, float] | None = None   # 工程量程
    unit: str = ""
    zone: str = ""                # 分区（环境监测区 / 塔机安全区 …）
    note: str = ""
    row: int = 0                  # 源文件行号，报错时指回去
    # 解析期的问题，留在点上方便一次报完
    issues: list = field(default_factory=list)

    @property
    def scale(self) -> float | None:
        """工程量 = 原始值 * scale + offset；量程对称时 offset 为 0。"""
        if not self.raw_range or not self.eng_range:
            return None
        r0, r1 = self.raw_range
        e0, e1 = self.eng_range
        if r1 == r0:
            return None
        return (e1 - e0) / (r1 - r0)

    @property
    def offset(self) -> float | None:
        if not self.raw_range or not self.eng_range:
            return None
        s = self.scale
        if s is None:
            return None
        return self.eng_range[0] - s * self.raw_range[0]

    def comment(self) -> str:
        """一行注释：地址 + 中文名 + 分区，够用且不啰嗦。"""
        bits = []
        if self.address:
            bits.append(str(self.address))
        bits.append(self.name)
        if self.zone:
            bits.append(self.zone)
        if self.unit:
            bits.append(self.unit)
        return " · ".join(x for x in bits if x)


# ── SCL 标识符 ─────────────────────────────────────────────

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,22}$")
SCL_KEYWORDS = {
    "TYPE", "END_TYPE", "STRUCT", "END_STRUCT", "DATA_BLOCK", "END_DATA_BLOCK",
    "VAR", "END_VAR", "FUNCTION", "END_FUNCTION", "FUNCTION_BLOCK", "END_FUNCTION_BLOCK",
    "BEGIN", "IF", "THEN", "ELSE", "ELSIF", "END_IF", "CASE", "OF", "END_CASE",
    "FOR", "TO", "BY", "DO", "END_FOR", "WHILE", "END_WHILE", "REPEAT", "UNTIL",
    "RETURN", "TRUE", "FALSE", "AND", "OR", "NOT", "XOR", "MOD", "INT", "BOOL",
    "REAL", "TIME", "STRING", "ARRAY", "CONSTANT", "VAR_INPUT", "VAR_OUTPUT",
    "VAR_IN_OUT", "VAR_TEMP", "VAR_STAT", "REGION", "END_REGION", "VERSION",
    "NON_RETAIN", "RETAIN",
}


def ident_ok(tag: str) -> tuple[bool, str]:
    """位号能不能直接当 SCL 变量名。"""
    if not tag:
        return False, "位号为空"
    if not _IDENT_RE.match(tag):
        if len(tag) > 23:
            return False, f"位号过长（{len(tag)} > 23 字符，博途变量表也有长度限制）"
        return False, "位号只能由字母、数字、下划线组成，且不能以数字开头"
    if tag.upper() in SCL_KEYWORDS:
        return False, f"位号与 SCL 关键字冲突：{tag}"
    return True, ""
