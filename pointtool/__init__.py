"""io-table-toolkit：把 PLC 点表（Excel/CSV）变成能直接导入博途的 SCL 源文件、
给安装班组的接线清单、以及一份逐行指出问题的校验报告。

设计口径：
- 只用标准库（现场电脑装不了依赖，也经常没有外网）；
- 生成纯文本 SCL 而不是二进制工程，能进 Git、能 diff、能评审；
- 校验规则编号写进报告，改哪条、为什么改，有据可查。
"""

__version__ = "1.0.0"

from .generator import report_md, scl_db, scl_map, scl_udt, wiring_csv
from .model import Address, Point, Signal, ident_ok, parse_address
from .reader import load, read_rows
from .rules import Issue, summarize, validate

__all__ = [
    "__version__",
    "Address", "Point", "Signal", "ident_ok", "parse_address",
    "load", "read_rows",
    "Issue", "validate", "summarize",
    "scl_udt", "scl_db", "scl_map", "wiring_csv", "report_md",
]
