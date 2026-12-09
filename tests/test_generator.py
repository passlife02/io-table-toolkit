"""生成物：SCL 源码、接线清单、报告。断言都在"能导入博途"这个前提下做。"""

from __future__ import annotations

import csv
import io
import unittest

from pointtool.generator import report_md, scl_db, scl_map, scl_udt, wiring_csv
from pointtool.model import Signal
from pointtool.rules import validate
from tests.support import mk_point


def sample_points():
    return [
        mk_point("SB1_Start", Signal.DI, "I0.0", "BOOL", name="启动按钮", zone="塔机安全区", row=2),
        mk_point("VFD_Enable", Signal.DO, "Q0.0", "BOOL", name="变频器使能", zone="调试区", row=3),
        mk_point("AI_VFD_Current", Signal.AI, "IW64", "INT", raw=(0.0, 27648.0),
                 eng=(0.0, 10.0), unit="A", name="电流反馈", zone="调试区", row=4),
        mk_point("AO_VFD_Speed", Signal.AO, "QW80", "INT", raw=(0.0, 27648.0),
                 eng=(0.0, 50.0), unit="Hz", name="频率给定", zone="调试区", row=5),
    ]


class UdtTest(unittest.TestCase):
    def test_structure(self):
        text = scl_udt(sample_points())
        self.assertIn('TYPE "UDT_IO"', text)
        self.assertIn("   STRUCT", text)
        self.assertIn("END_STRUCT;", text)
        self.assertTrue(text.rstrip().endswith("END_TYPE"))

    def test_members_and_comments(self):
        text = scl_udt(sample_points())
        self.assertIn("SB1_Start : Bool;", text)
        self.assertIn("AI_VFD_Current : Int;", text)
        self.assertIn("// I0.0 · 启动按钮 · 塔机安全区", text)

    def test_custom_type_name(self):
        self.assertIn('TYPE "UDT_PLANT"', scl_udt(sample_points(), "UDT_PLANT"))


class DbTest(unittest.TestCase):
    def test_structure(self):
        text = scl_db(sample_points())
        self.assertIn('DATA_BLOCK "DB_IO"', text)
        self.assertIn("S7_Optimized_Access := 'TRUE'", text)
        self.assertIn("NON_RETAIN", text)
        self.assertIn("END_DATA_BLOCK", text)

    def test_init_values_by_dtype(self):
        text = scl_db(sample_points())
        self.assertIn("SB1_Start : Bool := false;", text)
        self.assertIn("AI_VFD_Current : Int := 0;", text)

    def test_real_init_is_zero_float(self):
        point = mk_point("AI_T", Signal.AI, "IW64", "REAL", raw=(0.0, 1.0),
                         eng=(0.0, 1.0), unit="-", name="量")
        self.assertIn("AI_T : Real := 0.0;", scl_db([point]))


class MapTest(unittest.TestCase):
    def test_di_reads_and_do_writes(self):
        text = scl_map(sample_points())
        self.assertIn('"DB_IO".SB1_Start := %I0.0;', text)
        self.assertIn('%Q0.0 := "DB_IO".VFD_Enable;', text)

    def test_ai_scaled_with_convert(self):
        text = scl_map(sample_points())
        self.assertIn("INT_TO_REAL(%IW64)", text)
        self.assertIn("0.000362", text)          # 10/27648
        self.assertIn("INT_TO_REAL", text)

    def test_ao_scaled_back(self):
        text = scl_map(sample_points())
        self.assertIn("REAL_TO_INT", text)
        self.assertIn("%QW80", text)
        self.assertIn("27648.0", text)

    def test_missing_range_says_so(self):
        point = mk_point("AI_X", Signal.AI, "IW66", "INT", name="未定量程")
        text = scl_map([point])
        self.assertIn("未给量程", text)

    def test_function_header(self):
        text = scl_map(sample_points())
        self.assertIn('FUNCTION "FC_IO_Map" : Void', text)
        self.assertIn("END_FUNCTION", text)


class WiringTest(unittest.TestCase):
    def test_header_and_rows(self):
        rows = list(csv.reader(io.StringIO(wiring_csv(sample_points()))))
        self.assertEqual(rows[0][0], "序号")
        self.assertEqual(rows[0][4], "信号类型")
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[1][6], "I0.0")

    def test_missing_address_writes_blank(self):
        point = mk_point("P1", addr=None)
        rows = list(csv.reader(io.StringIO(wiring_csv([point]))))
        self.assertEqual(rows[1][6], "")


class ReportTest(unittest.TestCase):
    def test_clean_report(self):
        points = sample_points()
        text = report_md(points, validate(points), "points.csv")
        self.assertIn("# 点表校验报告", text)
        self.assertIn("可以导入", text)
        self.assertIn("无。地址、类型、命名都没问题。", text)
        self.assertIn("## 地址占用", text)

    def test_error_table(self):
        points = [mk_point("1BAD", Signal.DI, "Q0.0", row=2)]
        issues = validate(points)
        text = report_md(points, issues, "bad.csv")
        self.assertIn("必须先改", text)
        self.assertIn("| 2 | 1BAD |", text)
        self.assertIn("004", text)

    def test_generated_list(self):
        points = sample_points()
        text = report_md(points, validate(points), "p.csv", generated=["UDT_IO.scl", "wiring.csv"])
        self.assertIn("`UDT_IO.scl`", text)

    def test_pipe_escaped_in_cell(self):
        points = [mk_point("P|1", Signal.DI, "I0.0", row=2)]
        self.assertIn("P｜1", report_md(points, validate(points), "p.csv"))


if __name__ == "__main__":
    unittest.main()
