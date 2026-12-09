"""地址、标识符、点模型的基础行为。"""

from __future__ import annotations

import unittest

from pointtool.model import Area, Address, Point, Signal, ident_ok, parse_address


class ParseAddressTest(unittest.TestCase):
    def test_bit_address(self):
        a = parse_address("I0.0")
        self.assertEqual(a.area, Area.INPUT)
        self.assertEqual(a.offset, 0)
        self.assertEqual(a.bit, 0)
        self.assertTrue(a.is_bit)

    def test_word_address(self):
        a = parse_address("QW80")
        self.assertEqual(a.area, Area.OUTPUT)
        self.assertEqual(a.offset, 80)
        self.assertIsNone(a.bit)
        self.assertFalse(a.is_bit)

    def test_merker_word(self):
        self.assertEqual(parse_address("MW100"), Address(Area.MERKER, 100, None))

    def test_tolerates_prefix_and_spaces(self):
        self.assertEqual(parse_address(" % I 1.3 "), Address(Area.INPUT, 1, 3))

    def test_lowercase(self):
        self.assertEqual(parse_address("q0.5"), Address(Area.OUTPUT, 0, 5))

    def test_bad_format(self):
        for text in ("X0.0", "I0", "I0.8", "IW", "", "AB1.2"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_address(text)

    def test_bit_out_of_range(self):
        with self.assertRaises(ValueError):
            parse_address("I0.8")

    def test_byte_out_of_range(self):
        with self.assertRaises(ValueError):
            parse_address("I1024.0")

    def test_str_roundtrip(self):
        for text in ("I0.0", "Q1.7", "IW64", "MW10"):
            self.assertEqual(str(parse_address(text)), text)


class OverlapTest(unittest.TestCase):
    def test_same_bit_overlaps(self):
        a = parse_address("I0.0")
        self.assertTrue(a.overlaps(parse_address("I0.0"), "BOOL", "BOOL"))

    def test_adjacent_bits_do_not_overlap(self):
        a = parse_address("I0.0")
        self.assertFalse(a.overlaps(parse_address("I0.1"), "BOOL", "BOOL"))

    def test_last_bit_and_next_byte(self):
        a = parse_address("I0.7")
        self.assertFalse(a.overlaps(parse_address("I1.0"), "BOOL", "BOOL"))

    def test_word_covers_its_bits(self):
        word = parse_address("IW0")
        self.assertTrue(word.overlaps(parse_address("I0.0"), "INT", "BOOL"))
        self.assertTrue(word.overlaps(parse_address("I1.7"), "INT", "BOOL"))
        self.assertFalse(word.overlaps(parse_address("I2.0"), "INT", "BOOL"))

    def test_real_covers_two_words(self):
        real = parse_address("IW0")
        self.assertTrue(real.overlaps(parse_address("IW1"), "REAL", "INT"))
        self.assertFalse(real.overlaps(parse_address("IW2"), "REAL", "INT"))

    def test_different_areas_never_overlap(self):
        self.assertFalse(parse_address("I0.0").overlaps(parse_address("Q0.0"), "BOOL", "BOOL"))


class IdentTest(unittest.TestCase):
    def test_normal_tags(self):
        for tag in ("SB1_Start", "AI_VFD_Current", "_x", "a1"):
            ok, why = ident_ok(tag)
            self.assertTrue(ok, f"{tag} 应该合法：{why}")

    def test_leading_digit(self):
        ok, why = ident_ok("1SB")
        self.assertFalse(ok)
        self.assertIn("数字开头", why)

    def test_illegal_chars(self):
        for tag in ("SB-1", "启动按钮", "SB 1", "SB.1"):
            ok, _ = ident_ok(tag)
            self.assertFalse(ok, tag)

    def test_keyword_conflict(self):
        ok, why = ident_ok("TYPE")
        self.assertFalse(ok)
        self.assertIn("关键字", why)

    def test_too_long(self):
        ok, why = ident_ok("A" * 24)
        self.assertFalse(ok)
        self.assertIn("过长", why)

    def test_empty(self):
        self.assertFalse(ident_ok("")[0])


class PointTest(unittest.TestCase):
    def test_scale_and_offset(self):
        p = Point(1, "AI_T", "温度", Signal.AI, parse_address("IW64"), "INT",
                  raw_range=(0.0, 27648.0), eng_range=(-20.0, 80.0), unit="℃")
        self.assertAlmostEqual(p.scale, 100 / 27648, places=6)
        self.assertAlmostEqual(p.offset, -20.0, places=6)

    def test_scale_none_without_range(self):
        p = Point(1, "AI_T", "温度", Signal.AI, parse_address("IW64"), "INT")
        self.assertIsNone(p.scale)
        self.assertIsNone(p.offset)

    def test_zero_raw_span(self):
        p = Point(1, "AI_T", "温度", Signal.AI, parse_address("IW64"), "INT",
                  raw_range=(5.0, 5.0), eng_range=(0.0, 10.0))
        self.assertIsNone(p.scale)

    def test_comment(self):
        p = Point(1, "SB1", "启动按钮", Signal.DI, parse_address("I0.0"), "BOOL", zone="塔机安全区")
        self.assertEqual(p.comment(), "I0.0 · 启动按钮 · 塔机安全区")

    def test_comment_without_address(self):
        p = Point(1, "SB1", "启动按钮", Signal.DI, None, "BOOL")
        self.assertEqual(p.comment(), "启动按钮")


if __name__ == "__main__":
    unittest.main()
