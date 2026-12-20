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
    write_jef,
    write_pes,
    write_sew,
    write_vp3,
)
from pyembroidery.EmbThreadSew import get_thread_set
from test.pattern_for_tests import get_simple_stop


def _make_multicolor_pattern(colors=4):
    pattern = EmbPattern()
    palette = [
        "#000000",
        "#ff0000",
        "#0000f0",
        "#40c030",
        "#ffff17",
        "#ac80be",
        "#f5bccb",
        "#c08000",
        "#65c2c8",
        "#a52a2a",
        "#ffffff",
        "#a0a0a0",
    ]
    for i in range(colors):
        pattern.add_thread({"hex": palette[i % len(palette)]})
        if i > 0:
            pattern.add_stitch_absolute(COLOR_CHANGE, i * 20, i * 10)
        ox, oy = i * 20, i * 10
        pattern.add_stitch_absolute(STITCH, ox, oy)
        pattern.add_stitch_absolute(STITCH, ox + 50, oy)
        pattern.add_stitch_absolute(STITCH, ox + 50, oy + 50)
        pattern.add_stitch_absolute(STITCH, ox, oy + 50)
    pattern.end()
    return pattern


class TestConvertSew(unittest.TestCase):
    def test_write_sew_header_and_word_counts(self):
        file1 = "header_test.sew"
        pattern = _make_multicolor_pattern(4)
        write_sew(pattern, file1)
        self.addCleanup(os.remove, file1)

        with open(file1, "rb") as f:
            data = f.read()

        ncolors = struct.unpack_from("<H", data, 0x00)[0]
        color_indices = struct.unpack_from("<12H", data, 0x02)
        unk1a = struct.unpack_from("<12H", data, 0x1A)
        scounts = struct.unpack_from("<12H", data, 0x32)

        self.assertEqual(ncolors, 4)
        for i in range(4):
            self.assertGreaterEqual(color_indices[i], 1)
            self.assertLess(color_indices[i], len(get_thread_set()))
        self.assertEqual(color_indices[4:], (0,) * 8)
        self.assertEqual(unk1a, (1,) * 12)

        # Verify 0x32 per-block 16-bit word counts match the stitch stream exactly.
        body = data[0x1D78:]
        i = 0
        block_words = [0]
        while i + 1 < len(body):
            b0, b1 = body[i], body[i + 1]
            if b0 != 0x80:
                block_words[-1] += 1
                i += 2
            elif b1 & 1:
                block_words[-1] += 2
                block_words.append(0)
                i += 4
            elif b1 == 0x10:
                block_words[-1] += 1
                break
            else:
                block_words[-1] += 2
                i += 4

        self.assertEqual(list(scounts[:ncolors]), block_words)
        self.assertEqual(scounts[ncolors:], (0,) * (12 - ncolors))

    def test_convert_formats_to_sew(self):
        for ext, writer in (
            ("pes", write_pes),
            ("dst", write_dst),
            ("jef", write_jef),
            ("vp3", write_vp3),
        ):
            src_file = "convert_sew.%s" % ext
            out_file = "converted_%s.sew" % ext
            writer(_make_multicolor_pattern(4), src_file)
            src_pattern = read(src_file)
            write_sew(src_pattern, out_file)
            out_pattern = read(out_file)
            self.addCleanup(os.remove, src_file)
            self.addCleanup(os.remove, out_file)

            self.assertEqual(out_pattern.count_stitch_commands(COLOR_CHANGE), 3, ext)
            self.assertEqual(out_pattern.count_stitch_commands(STITCH), 16, ext)
            self.assertEqual(out_pattern.bounds(), src_pattern.bounds(), ext)

    def test_sew_large_jump_trim_and_color_change_offset(self):
        file1 = "roundtrip.sew"
        pattern = EmbPattern()
        pattern.add_thread({"hex": "ff0000", "catalog": "ABC-1"})
        pattern.add_thread({"hex": "0000f0"})
        pattern.add_stitch_absolute(STITCH, 0, 0)
        pattern.add_stitch_absolute(STITCH, 50, -30)
        pattern.add_stitch_absolute(JUMP, 300, -30)
        pattern.add_stitch_absolute(TRIM, 300, -30)
        pattern.add_stitch_absolute(COLOR_CHANGE, 350, 40)
        pattern.add_stitch_absolute(STITCH, 380, 90)
        pattern.end()

        pyembroidery.write(pattern, file1)
        out = read(file1)
        self.addCleanup(os.remove, file1)

        self.assertEqual(out.count_stitch_commands(COLOR_CHANGE), 1)
        self.assertEqual(out.count_stitch_commands(STITCH), 3)
        self.assertEqual(len(out.threadlist), 2)
        self.assertEqual(out.threadlist[0].color, 0xFF0000)
        self.assertEqual(out.threadlist[1].color, 0x0000F0)
        self.assertEqual(out.bounds(), pattern.bounds())

    def test_sew_black_maps_to_index_1_not_unknown(self):
        file1 = "black.sew"
        pattern = EmbPattern()
        pattern.add_thread({"hex": "000000"})
        pattern.add_stitch_absolute(STITCH, 0, 0)
        pattern.add_stitch_absolute(STITCH, 10, 10)
        pattern.end()

        write_sew(pattern, file1)
        self.addCleanup(os.remove, file1)

        with open(file1, "rb") as f:
            data = f.read()
        color_index = struct.unpack_from("<H", data, 0x02)[0]
        self.assertEqual(color_index, 1)

    def test_sew_stop_interpolation(self):
        file1 = "stop.sew"
        write_sew(get_simple_stop(), file1)
        out = read(file1)
        self.addCleanup(os.remove, file1)
        self.assertEqual(out.count_stitch_commands(COLOR_CHANGE), 1)
        self.assertEqual(out.count_stitch_commands(STOP), 0)

    def test_sew_over_12_colors_raises(self):
        file1 = "too_many.sew"
        self.addCleanup(lambda: os.path.exists(file1) and os.remove(file1))
        pattern = _make_multicolor_pattern(13)
        with self.assertRaises(ValueError):
            write_sew(pattern, file1)

    def test_sew_empty_pattern(self):
        file1 = "empty.sew"
        pattern = EmbPattern()
        write_sew(pattern, file1)
        out = read(file1)
        self.addCleanup(os.remove, file1)
        self.assertIsNotNone(out)
        self.assertEqual(out.count_stitch_commands(STITCH), 0)
