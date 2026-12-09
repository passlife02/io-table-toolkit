"""读点表：CSV / XLSX / 表头定位 / 量程与单位的兜底解析。"""

from __future__ import annotations

import unittest

from pointtool.model import Signal
from pointtool.reader import find_header, load, parse_range, parse_signal, read_rows, to_points
from tests.support import HEADER, MAPPING, make_xlsx, sample_rows, tmpdir, write_csv


class RangeTest(unittest.TestCase):
    def test_numeric_range(self):
        self.assertEqual(parse_range("0~27648"), (0.0, 27648.0))

    def test_with_unit(self):
        self.assertEqual(parse_range("4~20mA"), (4.0, 20.0))

    def test_hyphen_and_spaces(self):
        self.assertEqual(parse_range(" 0.5 - 30 "), (0.5, 30.0))

    def test_reversed_gets_normalised(self):
        self.assertEqual(parse_range("20~4"), (4.0, 20.0))

    def test_negative_low(self):
        self.assertEqual(parse_range("-20~80"), (-20.0, 80.0))

    def test_unparseable(self):
        for text in ("", "见附件", "0", "abc"):
            self.assertIsNone(parse_range(text), text)


class SignalTest(unittest.TestCase):
    def test_known(self):
        self.assertIs(parse_signal("di"), Signal.DI)
        self.assertIs(parse_signal("AI"), Signal.AI)
        self.assertIs(parse_signal(" Do "), Signal.DO)

    def test_unknown(self):
        for text in ("", "开关", "BOOL", "DI1"):
            self.assertIsNone(parse_signal(text), text)


class HeaderTest(unittest.TestCase):
    def test_header_on_third_row(self):
        rows = [
            ["智慧工地 点表（V2）"],
            ["编制：叶放", "审核：", "", "日期：2026-06"],
            HEADER,
            ["1", "SB1", "启动", "DI", "I0.0", "BOOL", "", "", "", "", ""],
        ]
        idx, mapping = find_header(rows)
        self.assertEqual(idx, 2)
        self.assertEqual(mapping["tag"], 1)
        self.assertEqual(mapping["address"], 4)
        self.assertEqual(mapping["signal"], 3)

    def test_alias_names(self):
        rows = [["符号名", "类型", "绝对地址", "描述"]]
        _, mapping = find_header(rows)
        self.assertEqual(mapping["tag"], 0)
        self.assertEqual(mapping["signal"], 1)
        self.assertEqual(mapping["address"], 2)

    def test_no_header_found(self):
        idx, mapping = find_header([["随便", "写点", "东西"]])
        self.assertEqual(mapping, {})


class ToPointsTest(unittest.TestCase):
    def rows(self):
        return [
            HEADER,
            ["1", "SB1_Start", "启动按钮", "DI", "I0.0", "BOOL", "", "", "", "塔机", "常开"],
            ["", "", "", "", "", "", "", "", "", "", ""],
            ["2", "AI_VFD_Current", "电流反馈", "AI", "IW64", "INT", "0~27648", "0~10", "A", "调试", "4~20mA"],
        ]

    def test_parse_points(self):
        points, warnings = to_points(self.rows(), 0, MAPPING)
        self.assertEqual(len(points), 2)          # 空行被跳过
        self.assertEqual(warnings, [])
        di, ai = points
        self.assertEqual(di.tag, "SB1_Start")
        self.assertEqual(di.no, 1)
        self.assertEqual(str(di.address), "I0.0")
        self.assertEqual(ai.eng_range, (0.0, 10.0))
        self.assertEqual(ai.unit, "A")
        self.assertEqual(ai.row, 4)

    def test_default_dtype_from_signal(self):
        rows = [HEADER, ["1", "P1", "点1", "AI", "IW64", "", "", "", "", "", ""]]
        points, _ = to_points(rows, 0, MAPPING)
        self.assertEqual(points[0].dtype, "INT")

    def test_range_and_unit_fallback_from_note(self):
        rows = [HEADER, ["1", "AI_T", "温度", "AI", "IW64", "INT", "", "", "",
                         "", "4~20mA 对应 0~27648，量程 -20~80℃"]]
        points, _ = to_points(rows, 0, MAPPING)
        point = points[0]
        self.assertEqual(point.raw_range, (0.0, 27648.0))
        self.assertIn(point.unit, ("℃",))

    def test_missing_required_columns_warns(self):
        rows = [["位号", "名称"], ["P1", "点1"]]
        _, warnings = to_points(rows, 0, {"tag": 0, "name": 1})
        self.assertTrue(any("缺少必需列" in w for w in warnings))

    def test_bad_address_recorded_on_point(self):
        rows = [HEADER, ["1", "P1", "点1", "DI", "I0.9", "BOOL", "", "", "", "", ""]]
        points, _ = to_points(rows, 0, MAPPING)
        self.assertIsNone(points[0].address)
        self.assertTrue(points[0].issues)


class LoadFileTest(unittest.TestCase):
    def test_load_csv(self):
        path = write_csv(tmpdir("reader") / "points.csv", sample_rows())
        points, warnings = load(path)
        self.assertEqual(len(points), 5)
        self.assertEqual(points[0].tag, "SB1_Start")
        self.assertEqual(warnings, [])

    def test_load_csv_gbk(self):
        path = write_csv(tmpdir("reader") / "gbk.csv", sample_rows(), encoding="gbk")
        points, _ = load(path)
        self.assertEqual(points[2].name, "运行灯")

    def test_load_tsv(self):
        rows = sample_rows()
        path = write_csv(tmpdir("reader") / "points.tsv", rows, delimiter="\t")
        points, _ = load(path)
        self.assertEqual(len(points), 5)

    def test_load_xlsx_with_title_rows(self):
        rows = [
            ["智慧工地 点表"],
            ["编制：叶放"],
            HEADER,
        ] + sample_rows(with_header=False)
        path = make_xlsx(tmpdir("reader") / "points.xlsx", rows)
        points, warnings = load(path)
        self.assertEqual(len(points), 5)
        self.assertEqual(points[3].signal, Signal.AI)
        self.assertEqual(points[3].eng_range, (0.0, 10.0))

    def test_unknown_suffix(self):
        with self.assertRaises(ValueError):
            read_rows(tmpdir("reader") / "x.pdf")

    def test_no_header_raises(self):
        path = write_csv(tmpdir("reader") / "bad.csv", [["随便"], ["写点"]])
        with self.assertRaises(ValueError):
            load(path)


if __name__ == "__main__":
    unittest.main()
