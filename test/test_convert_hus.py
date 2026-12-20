from __future__ import print_function

import os
import struct
import unittest

import pyembroidery
from pyembroidery import (
    COLOR_CHANGE,
    JUMP,
    STITCH,
    STOP,
    TRIM,
    EmbPattern,
    read,
    write_dst,
    write_hus,
    write_jef,
    write_pes,
    write_vp3,
)
from test.pattern_for_tests import (
    get_big_pattern,
    get_shift_stop_pattern,
    get_simple_stop,
)


class TestConvertHus(unittest.TestCase):
    def test_write_and_read_hus_header(self):
        file1 = "header_test.hus"
        pattern = get_big_pattern()
        write_hus(pattern, file1)
        self.addCleanup(os.remove, file1)

        with open(file1, "rb") as f:
            header = f.read(42)
        (
            magic,
            stitch_count,
            color_count,
            ext_px,
            ext_py,
            ext_nx,
            ext_ny,
            cmd_off,
            x_off,
            y_off,
        ) = struct.unpack("<IIIhhhhIII", header[:32])
        self.assertEqual(magic, 0x00C8FC5D)
        self.assertEqual(color_count, 16)
        self.assertGreater(stitch_count, 0)
        self.assertEqual(cmd_off, 42 + color_count * 2)
        self.assertGreater(x_off, cmd_off)
        self.assertGreater(y_off, x_off)
        self.assertEqual(ext_px, 100)
        self.assertEqual(ext_nx, 0)
        self.assertEqual(ext_py, 0)
        self.assertEqual(ext_ny, -100)
        self.assertEqual(header[32:42], b"\x00" * 10)

    def test_convert_pes_to_hus(self):
        file1 = "convert_hus.pes"
        file2 = "converted_pes.hus"
        write_pes(get_big_pattern(), file1)
        f_pattern = read(file1)
        write_hus(f_pattern, file2)
        t_pattern = read(file2)
        self.addCleanup(os.remove, file1)
        self.addCleanup(os.remove, file2)

        self.assertIsNotNone(t_pattern)
        self.assertEqual(t_pattern.count_stitch_commands(COLOR_CHANGE), 15)
        self.assertEqual(t_pattern.count_stitch_commands(STITCH), 16 * 5)
        self.assertEqual(t_pattern.bounds(), f_pattern.bounds())

    def test_convert_dst_to_hus(self):
        file1 = "convert_hus.dst"
        file2 = "converted_dst.hus"
        write_dst(get_big_pattern(), file1)
        f_pattern = read(file1)
        write_hus(f_pattern, file2)
        t_pattern = read(file2)
        self.addCleanup(os.remove, file1)
        self.addCleanup(os.remove, file2)

        self.assertIsNotNone(t_pattern)
        self.assertEqual(t_pattern.count_stitch_commands(COLOR_CHANGE), 15)
        self.assertEqual(t_pattern.count_stitch_commands(STITCH), 16 * 5)
        self.assertEqual(t_pattern.bounds(), f_pattern.bounds())

    def test_convert_jef_to_hus(self):
        file1 = "convert_hus.jef"
        file2 = "converted_jef.hus"
        write_jef(get_big_pattern(), file1)
        f_pattern = read(file1)
        write_hus(f_pattern, file2)
        t_pattern = read(file2)
        self.addCleanup(os.remove, file1)
        self.addCleanup(os.remove, file2)

        self.assertIsNotNone(t_pattern)
        self.assertEqual(t_pattern.count_stitch_commands(COLOR_CHANGE), 15)
        self.assertEqual(t_pattern.count_stitch_commands(STITCH), 16 * 5)

    def test_convert_vp3_to_hus(self):
        file1 = "convert_hus.vp3"
        file2 = "converted_vp3.hus"
        write_vp3(get_big_pattern(), file1)
        f_pattern = read(file1)
        write_hus(f_pattern, file2)
        t_pattern = read(file2)
        self.addCleanup(os.remove, file1)
        self.addCleanup(os.remove, file2)

        self.assertIsNotNone(t_pattern)
        self.assertEqual(t_pattern.count_stitch_commands(COLOR_CHANGE), 15)
        self.assertEqual(t_pattern.count_stitch_commands(STITCH), 16 * 5)

    def test_hus_roundtrip_via_generic_write(self):
        file1 = "roundtrip.hus"
        pattern = EmbPattern()
        pattern.add_thread({"hex": "ff0000"})
        pattern.add_thread({"hex": "0000e7"})
        pattern.add_stitch_absolute(STITCH, 0, 0)
        pattern.add_stitch_absolute(STITCH, 50, -30)
        pattern.add_stitch_absolute(JUMP, 250, -30)
        pattern.add_stitch_absolute(TRIM, 250, -30)
        pattern.add_stitch_absolute(COLOR_CHANGE, 250, -30)
        pattern.add_stitch_absolute(STITCH, 300, 40)
        pattern.end()

        pyembroidery.write(pattern, file1)
        out = read(file1)
        self.addCleanup(os.remove, file1)

        self.assertEqual(out.count_stitch_commands(COLOR_CHANGE), 1)
        self.assertEqual(out.count_stitch_commands(STITCH), 3)
        self.assertGreaterEqual(out.count_stitch_commands(JUMP), 1)
        self.assertEqual(len(out.threadlist), 2)
        self.assertEqual(out.threadlist[0].color, 0xFF0000)
        self.assertEqual(out.threadlist[1].color, 0x0000E7)
        self.assertEqual(out.bounds(), pattern.bounds())

    def test_hus_stop_interpolation(self):
        file1 = "stop.hus"
        write_hus(get_simple_stop(), file1)
        out = read(file1)
        self.addCleanup(os.remove, file1)
        self.assertEqual(out.count_stitch_commands(COLOR_CHANGE), 1)
        self.assertEqual(out.count_stitch_commands(STOP), 0)

        file2 = "stop_large.hus"
        write_hus(get_shift_stop_pattern(), file2)
        out2 = read(file2)
        self.addCleanup(os.remove, file2)
        self.assertEqual(out2.count_stitch_commands(COLOR_CHANGE), 20)
        self.assertEqual(out2.count_stitch_commands(STITCH), 16 * 5)

    def test_hus_large_pattern_multiblock(self):
        file1 = "large.hus"
        pattern = EmbPattern()
        pattern.add_thread({"hex": "000000"})
        count = 66000
        for i in range(count):
            pattern.add_stitch_relative(STITCH, 5 if i % 2 == 0 else -5, 0)
        pattern.end()

        write_hus(pattern, file1)
        out = read(file1)
        self.addCleanup(os.remove, file1)

        self.assertEqual(out.count_stitch_commands(STITCH), count)

    def test_hus_empty_pattern(self):
        file1 = "empty.hus"
        pattern = EmbPattern()
        write_hus(pattern, file1)
        out = read(file1)
        self.addCleanup(os.remove, file1)

        self.assertIsNotNone(out)
        self.assertEqual(out.count_stitch_commands(STITCH), 0)

    def test_hus_color_matching_ciede2000(self):
        from pyembroidery.EmbThreadHus import get_thread_set
        from pyembroidery.HusWriter import _delta_e2000

        cases = [
            ("#095ba6", 0x0000E7),  # Brother Electric Blue -> Blue (not Dark Grey)
            ("#0a55a3", 0x0000E7),  # Brother Blue -> Blue
            ("#4b6baf", 0x8484E7),  # Cornflower Blue -> Light Blue
            ("#4682b4", 0x8484E7),  # Steel Blue -> Light Blue
            ("#66ba49", 0x00C600),  # Leaf Green -> Green
            ("#008777", 0x008400),  # Teal Green -> Dark Green
            ("#a8a8a8", 0x848484),  # Silver -> Grey
            ("#293133", 0x525252),  # Dark Gray -> Dark Grey
        ]
        pattern = EmbPattern()
        for idx, (src_hex, _) in enumerate(cases):
            pattern.add_thread({"hex": src_hex})
            if idx > 0:
                pattern.add_stitch_relative(COLOR_CHANGE, 0, 0)
            pattern.add_stitch_relative(STITCH, 10, 0)
        pattern.end()

        file1 = "color_match.hus"
        write_hus(pattern, file1)
        out = read(file1)
        self.addCleanup(os.remove, file1)

        self.assertEqual(len(out.threadlist), len(cases))
        for (src_hex, expected_rgb), actual in zip(cases, out.threadlist):
            self.assertEqual(
                actual.color,
                expected_rgb,
                "%s mapped to %s, expected #%06x"
                % (src_hex, actual.hex_color(), expected_rgb),
            )

        # All 29 native HUS colors must round-trip exactly.
        hus_threads = get_thread_set()
        exact_pattern = EmbPattern()
        for idx, thread in enumerate(hus_threads):
            exact_pattern.add_thread(thread)
            if idx > 0:
                exact_pattern.add_stitch_relative(COLOR_CHANGE, 0, 0)
            exact_pattern.add_stitch_relative(STITCH, 5, 0)
        exact_pattern.end()

        file2 = "exact_palette.hus"
        write_hus(exact_pattern, file2)
        out2 = read(file2)
        self.addCleanup(os.remove, file2)

        self.assertEqual(
            [t.color for t in out2.threadlist],
            [t.color for t in hus_threads],
        )

        # Verify CIEDE2000 implementation against Sharma et al. (2005) vectors.
        sharma_vectors = [
            ((50.0, 2.6772, -79.7751), (50.0, 0.0, -82.7485), 2.0425),
            ((50.0, 0.0, 0.0), (50.0, -1.0, 2.0), 2.3669),
            ((2.0776, 0.0795, -1.1350), (0.9033, -0.0636, -0.5514), 0.9082),
        ]
        for lab1, lab2, expected in sharma_vectors:
            self.assertAlmostEqual(_delta_e2000(lab1, lab2), expected, places=4)
