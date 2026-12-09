"""命令行：check / gen / points。

退出码有意义，方便挂 CI：0 没问题，1 有错误（校验没过），2 用法或读文件失败。
"""

from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from pathlib import Path

from . import __version__
from .generator import report_md, scl_db, scl_map, scl_udt, wiring_csv
from .reader import load
from .rules import summarize, validate


def _width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def _pad(text: str, width: int) -> str:
    return text + " " * max(0, width - _width(text))


def _print_table(rows: list[list[str]]) -> None:
    if not rows:
        return
    widths = [max(_width(r[i]) for r in rows) for i in range(len(rows[0]))]
    for idx, row in enumerate(rows):
        line = "  ".join(_pad(cell, widths[i]) for i, cell in enumerate(row)).rstrip()
        print(line)
        if idx == 0:
            print("  ".join("-" * w for w in widths))


def cmd_points(args: argparse.Namespace) -> int:
    points, warnings = load(args.file)
    for w in warnings:
        print(f"提示：{w}", file=sys.stderr)
    rows = [["序号", "位号", "名称", "信号", "类型", "地址", "量程", "分区"]]
    for p in points:
        rng = ""
        if p.eng_range:
            rng = f"{p.eng_range[0]:g}~{p.eng_range[1]:g}{p.unit}"
        elif p.raw_range:
            rng = f"{p.raw_range[0]:g}~{p.raw_range[1]:g}"
        rows.append([
            str(p.no), p.tag, p.name, p.signal.value, p.dtype,
            str(p.address) if p.address else "-", rng, p.zone,
        ])
    _print_table(rows)
    stats = summarize(points)
    print()
    print(f"共 {stats['total']} 点：" + "，".join(f"{k} {v}" for k, v in sorted(stats["by_signal"].items())))
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    points, warnings = load(args.file)
    issues = validate(points)
    errors = [i for i in issues if i.level == "E"]
    warns = [i for i in issues if i.level == "W"]

    if args.json:
        print(json.dumps({
            "source": str(args.file),
            "points": summarize(points),
            "errors": [i.__dict__ for i in errors],
            "warnings": [i.__dict__ for i in warns],
        }, ensure_ascii=False, indent=2))
    else:
        for w in warnings:
            print(f"读取提示：{w}")
        for i in errors:
            print(str(i))
        for i in warns:
            print(str(i))
        stats = summarize(points)
        print()
        print(f"共 {stats['total']} 点 | 错误 {len(errors)} | 警告 {len(warns)}")
        print("结论：" + ("可以生成 SCL 与接线清单" if not errors else "先把错误改掉，否则导入后要返工"))

    if errors and not args.lenient:
        return 1
    return 0


def cmd_gen(args: argparse.Namespace) -> int:
    points, warnings = load(args.file)
    issues = validate(points)
    errors = [i for i in issues if i.level == "E"]
    if errors and not args.force:
        print(f"有 {len(errors)} 处错误，不生成。先跑 check 看明细，或加 --force 强行生成。", file=sys.stderr)
        for i in errors[:10]:
            print(str(i), file=sys.stderr)
        return 1

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    files: dict[str, str] = {
        f"{args.udt}.scl": scl_udt(points, args.udt),
        f"{args.db}.scl": scl_db(points, args.db),
        "wiring.csv": wiring_csv(points),
    }
    if args.with_map:
        files[f"{args.fc}.scl"] = scl_map(points, args.db, args.fc)

    written = []
    for name, content in files.items():
        path = out / name
        path.write_text(content, encoding="utf-8", newline="\n")
        written.append(name)

    report = report_md(points, issues, str(args.file), warnings, written + ["report.md"])
    (out / "report.md").write_text(report, encoding="utf-8", newline="\n")
    written.append("report.md")

    for name in written:
        print(f"生成 {out / name}")
    print(f"\n{len(points)} 点 | 错误 {len(errors)} | 警告 {len([i for i in issues if i.level == 'W'])}"
          f" | 输出目录 {out}")
    return 0 if not errors else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pointtool",
        description="PLC 点表工具：Excel/CSV 点表 → SCL 源文件 + 接线清单 + 校验报告",
    )
    parser.add_argument("--version", action="version", version=f"pointtool {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_points = sub.add_parser("points", help="把点表打印成对齐的表，先看看认对没有")
    p_points.add_argument("file")
    p_points.set_defaults(func=cmd_points)

    p_check = sub.add_parser("check", help="只校验，不生成")
    p_check.add_argument("file")
    p_check.add_argument("--json", action="store_true", help="输出 JSON，方便接别的脚本")
    p_check.add_argument("--lenient", action="store_true", help="有错误也返回 0")
    p_check.set_defaults(func=cmd_check)

    p_gen = sub.add_parser("gen", help="生成 SCL / 接线清单 / 报告")
    p_gen.add_argument("file")
    p_gen.add_argument("--out", default="out", help="输出目录，默认 ./out")
    p_gen.add_argument("--udt", default="UDT_IO", help="UDT 名称")
    p_gen.add_argument("--db", default="DB_IO", help="全局 DB 名称")
    p_gen.add_argument("--fc", default="FC_IO_Map", help="映射 FC 名称")
    p_gen.add_argument("--with-map", action="store_true", help="额外生成地址映射 FC")
    p_gen.add_argument("--force", action="store_true", help="有错误也生成")
    p_gen.set_defaults(func=cmd_gen)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (OSError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":                      # pragma: no cover
    raise SystemExit(main())
