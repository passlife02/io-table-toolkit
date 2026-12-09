"""命令行：退出码、输出、生成目录里的东西。"""

from __future__ import annotations

import contextlib
import io
import json
import unittest

from pointtool.cli import main
from tests.support import HEADER, tmpdir, write_csv


def run(args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(args)
    return code, out.getvalue(), err.getvalue()


def good_file(name="good.csv"):
    rows = [
        HEADER,
        ["1", "SB1_Start", "启动按钮", "DI", "I0.0", "BOOL", "", "", "", "塔机", "常开"],
        ["2", "LT_Green", "运行灯", "DO", "Q0.3", "BOOL", "", "", "", "塔机", ""],
        ["3", "AI_VFD_Current", "电流反馈", "AI", "IW64", "INT", "0~27648", "0~10", "A", "调试", ""],
    ]
    return write_csv(tmpdir("cli") / name, rows)


def bad_file(name="bad.csv"):
    rows = [
        HEADER,
        ["1", "1SB", "按钮", "DI", "Q0.0", "INT", "", "", "", "", ""],
    ]
    return write_csv(tmpdir("cli") / name, rows)


class CheckCommandTest(unittest.TestCase):
    def test_clean_returns_zero(self):
        code, out, _ = run(["check", str(good_file())])
        self.assertEqual(code, 0)
        self.assertIn("可以生成", out)

    def test_errors_return_one(self):
        code, out, _ = run(["check", str(bad_file())])
        self.assertEqual(code, 1)
        self.assertIn("[E", out)

    def test_lenient_returns_zero(self):
        code, _, _ = run(["check", str(bad_file()), "--lenient"])
        self.assertEqual(code, 0)

    def test_json_output(self):
        code, out, _ = run(["check", str(bad_file()), "--json"])
        self.assertEqual(code, 1)
        payload = json.loads(out)
        self.assertEqual(payload["points"]["total"], 1)
        self.assertTrue(payload["errors"])
        self.assertEqual(payload["errors"][0]["level"], "E")

    def test_missing_file_exits_two(self):
        code, _, err = run(["check", str(tmpdir("cli") / "nope.csv")])
        self.assertEqual(code, 2)
        self.assertIn("错误", err)


class GenCommandTest(unittest.TestCase):
    def test_generates_all_files(self):
        out_dir = tmpdir("cli") / "out1"
        code, out, _ = run(["gen", str(good_file()), "--out", str(out_dir)])
        self.assertEqual(code, 0)
        self.assertIn("生成", out)
        for name in ("UDT_IO.scl", "DB_IO.scl", "wiring.csv", "report.md"):
            self.assertTrue((out_dir / name).exists(), name)
        self.assertIn("SB1_Start", (out_dir / "UDT_IO.scl").read_text(encoding="utf-8"))

    def test_with_map_adds_fc(self):
        out_dir = tmpdir("cli") / "out2"
        run(["gen", str(good_file()), "--out", str(out_dir), "--with-map"])
        self.assertTrue((out_dir / "FC_IO_Map.scl").exists())

    def test_custom_names(self):
        out_dir = tmpdir("cli") / "out3"
        run(["gen", str(good_file()), "--out", str(out_dir), "--udt", "UDT_A", "--db", "DB_A"])
        self.assertTrue((out_dir / "UDT_A.scl").exists())
        self.assertTrue((out_dir / "DB_A.scl").exists())

    def test_refuses_on_errors(self):
        out_dir = tmpdir("cli") / "out4"
        code, _, err = run(["gen", str(bad_file()), "--out", str(out_dir)])
        self.assertEqual(code, 1)
        self.assertIn("不生成", err)
        self.assertFalse((out_dir / "UDT_IO.scl").exists())

    def test_force_generates_anyway(self):
        out_dir = tmpdir("cli") / "out5"
        code, _, _ = run(["gen", str(bad_file()), "--out", str(out_dir), "--force"])
        self.assertEqual(code, 1)                     # 有错误仍然返回 1
        self.assertTrue((out_dir / "UDT_IO.scl").exists())


class PointsCommandTest(unittest.TestCase):
    def test_prints_table(self):
        code, out, _ = run(["points", str(good_file())])
        self.assertEqual(code, 0)
        self.assertIn("位号", out)
        self.assertIn("SB1_Start", out)
        self.assertIn("共 3 点", out)

    def test_missing_file(self):
        code, _, err = run(["points", str(tmpdir("cli") / "nope.csv")])
        self.assertEqual(code, 2)
        self.assertIn("错误", err)


if __name__ == "__main__":
    unittest.main()
