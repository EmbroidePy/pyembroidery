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
        self.assertEqual(magic, 0x00C8AF5B)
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
        self.assertGreaterEqual(out.count_stitch_commands(TRIM), 1)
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
