"""校验规则：每条规则至少一个"该报"和一个"不该报"的用例。"""

from __future__ import annotations

import unittest

from pointtool.model import Signal
from pointtool.rules import address_map, summarize, validate
from tests.support import mk_point


def codes(issues, level=None):
    return [i.code for i in issues if level is None or i.level == level]


class BasicRulesTest(unittest.TestCase):
    def test_clean_table_has_no_issues(self):
        points = [
            mk_point("SB1", Signal.DI, "I0.0", "BOOL", name="启动按钮", no=1, row=2),
            mk_point("LT1", Signal.DO, "Q0.0", "BOOL", name="运行灯", no=2, row=3),
            mk_point("AI_T", Signal.AI, "IW64", "INT", raw=(0.0, 27648.0),
                     eng=(-20.0, 80.0), unit="℃", name="温度", no=3, row=4),
        ]
        self.assertEqual(validate(points), [])

    def test_address_missing(self):
        ded = validate([mk_point("P1", addr=None)])
        self.assertIn("001", codes(ded, "E"))

    def test_bad_tag(self):
        issues = validate([mk_point("1SB", name="按钮")])
        self.assertIn("002", codes(issues, "E"))

    def test_duplicate_tag(self):
        issues = validate([
            mk_point("SB1", addr="I0.0", row=2),
            mk_point("SB1", addr="I0.1", row=5),
        ])
        self.assertIn("003", codes(issues, "E"))
        dup = [i for i in issues if i.code == "003"][0]
        self.assertIn("第 2 行", dup.message)

    def test_area_mismatch(self):
        issues = validate([mk_point("SB1", Signal.DI, "Q0.0")])
        self.assertIn("004", codes(issues, "E"))

    def test_do_on_input_area(self):
        issues = validate([mk_point("LT1", Signal.DO, "I0.0")])
        self.assertIn("004", codes(issues, "E"))

    def test_ai_allowed_on_merker(self):
        issues = validate([mk_point("AI_T", Signal.AI, "MW100", "INT",
                                    raw=(0.0, 27648.0), eng=(0.0, 50.0), unit="Hz", name="频率")])
        self.assertNotIn("004", codes(issues))

    def test_dtype_mismatch(self):
        issues = validate([mk_point("SB1", Signal.DI, "I0.0", "INT")])
        self.assertIn("006", codes(issues, "E"))

    def test_bool_on_analog(self):
        issues = validate([mk_point("AI_T", Signal.AI, "IW64", "BOOL",
                                    raw=(0.0, 1.0), eng=(0.0, 1.0), unit="-", name="量")])
        self.assertIn("006", codes(issues, "E"))


class OverlapRuleTest(unittest.TestCase):
    def test_same_bit(self):
        issues = validate([
            mk_point("P1", addr="I0.0", row=2),
            mk_point("P2", addr="I0.0", row=3),
        ])
        self.assertIn("005", codes(issues, "E"))

    def test_word_over_bits(self):
        issues = validate([
            mk_point("AI1", Signal.AI, "IW0", "INT", raw=(0.0, 1.0), eng=(0.0, 1.0),
                     unit="-", name="量", row=2),
            mk_point("P1", addr="I0.3", row=3),
        ])
        self.assertIn("005", codes(issues, "E"))

    def test_adjacent_ok(self):
        issues = validate([
            mk_point("P1", addr="I0.0", row=2),
            mk_point("P2", addr="I0.1", row=3),
            mk_point("P3", Signal.AI, "IW1", "INT", raw=(0.0, 27648.0),
                     eng=(0.0, 1.0), unit="-", name="字", row=4),
        ])
        self.assertNotIn("005", codes(issues))


class AnalogRulesTest(unittest.TestCase):
    def test_reversed_eng_range_is_error(self):
        issues = validate([mk_point("AI_T", Signal.AI, "IW64", "INT",
                                    raw=(0.0, 27648.0), eng=(80.0, -20.0), unit="℃", name="温度")])
        self.assertIn("007", codes(issues, "E"))

    def test_missing_eng_range_is_warning(self):
        issues = validate([mk_point("AI_T", Signal.AI, "IW64", "INT", name="温度", unit="℃")])
        self.assertIn("007", codes(issues, "W"))

    def test_missing_raw_range_warns(self):
        issues = validate([mk_point("AI_T", Signal.AI, "IW64", "INT",
                                    eng=(0.0, 50.0), unit="Hz", name="频率")])
        self.assertIn("008", codes(issues, "W"))

    def test_missing_unit_warns(self):
        issues = validate([mk_point("AI_T", Signal.AI, "IW64", "INT",
                                    raw=(0.0, 27648.0), eng=(0.0, 50.0), name="频率")])
        self.assertIn("009", codes(issues, "W"))

    def test_bool_does_not_need_range(self):
        issues = validate([mk_point("SB1", addr="I0.0")])
        self.assertNotIn("007", codes(issues))


class MinorRulesTest(unittest.TestCase):
    def test_missing_chinese_name(self):
        issues = validate([mk_point("SB1", name="SB1")])
        self.assertIn("010", codes(issues, "W"))

    def test_duplicate_number(self):
        issues = validate([
            mk_point("P1", no=1, addr="I0.0", row=2),
            mk_point("P2", no=1, addr="I0.1", row=3),
        ])
        self.assertIn("011", codes(issues, "W"))

    def test_sorted_errors_first(self):
        issues = validate([
            mk_point("SB1", name="SB1", addr="I0.0", row=2),          # W010
            mk_point("1BAD", name="坏", addr="I0.1", row=3),          # E002
        ])
        self.assertEqual(issues[0].level, "E")
        self.assertEqual(issues[-1].level, "W")


class PrefixRuleTest(unittest.TestCase):
    def test_device_prefix_is_not_flagged(self):
        """SB / PE / LT 这类设备缩写不参与判断，否则真实点表会被刷屏。"""
        points = [mk_point("SB1_Start", Signal.DI, "I0.0", name="启动"),
                  mk_point("PE1_Feed", Signal.DI, "I0.1", name="光电", no=2),
                  mk_point("LT_Green", Signal.DO, "Q0.3", name="绿灯", no=3)]
        self.assertNotIn("012", codes(validate(points)))

    def test_matching_type_prefix_ok(self):
        points = [mk_point("AI_Temp", Signal.AI, "IW64", "INT", raw=(0.0, 27648.0),
                           eng=(0.0, 50.0), unit="℃", name="温度")]
        self.assertNotIn("012", codes(validate(points)))

    def test_prefix_contradicts_signal(self):
        issues = validate([mk_point("AO_Speed", Signal.AI, "IW64", "INT",
                                    raw=(0.0, 27648.0), eng=(0.0, 50.0), unit="Hz", name="频率")])
        self.assertIn("012", codes(issues, "W"))

    def test_common_typo_aq(self):
        issues = validate([mk_point("AQ_VFD_Speed", Signal.AO, "QW80", "INT",
                                    raw=(0.0, 27648.0), eng=(0.0, 50.0), unit="Hz", name="频率")])
        hit = [i for i in issues if i.code == "012"]
        self.assertTrue(hit)
        self.assertIn("AQ_", hit[0].message)
        self.assertIn("AO_", hit[0].message)


class SummaryTest(unittest.TestCase):
    def test_counts(self):
        points = [
            mk_point("P1", Signal.DI, "I0.0", zone="A"),
            mk_point("P2", Signal.DI, "I0.1", zone="A"),
            mk_point("P3", Signal.DO, "Q0.0", zone="B"),
        ]
        stats = summarize(points)
        self.assertEqual(stats["total"], 3)
        self.assertEqual(stats["by_signal"]["DI"], 2)
        self.assertEqual(stats["by_zone"]["A"], 2)
        self.assertEqual(stats["used_bits"], 3)

    def test_address_map_expands_real(self):
        point = mk_point("AI1", Signal.AI, "IW0", "REAL", raw=(0.0, 1.0),
                         eng=(0.0, 1.0), unit="-", name="量")
        amap = address_map([point])
        self.assertEqual(len(amap["I"]), 32)     # REAL 占 2 字 = 32 位


if __name__ == "__main__":
    unittest.main()
