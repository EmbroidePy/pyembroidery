import math

from .EmbConstant import (
    COLOR_CHANGE,
    COMMAND_MASK,
    CONTINGENCY_SEQUIN_JUMP,
    END,
    JUMP,
    STITCH,
    TRIM,
)
from .EmbThreadSew import get_thread_set
from .WriteHelper import write_int_16le, write_int_array_8

SEQUIN_CONTINGENCY = CONTINGENCY_SEQUIN_JUMP
FULL_JUMP = True
ROUND = True
MAX_JUMP_DISTANCE = 127
MAX_STITCH_DISTANCE = 127

HEADER_SIZE = 0x1D78
COLOR_INDEX_OFFSET = 0x02
UNKNOWN_TABLE_OFFSET = 0x1A
STITCH_COUNT_OFFSET = 0x32
MAX_COLORS = 12


def _srgb_to_linear(channel):
    c = channel / 255.0
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def _rgb_to_lab(r, g, b):
    rl = _srgb_to_linear(r)
    gl = _srgb_to_linear(g)
    bl = _srgb_to_linear(b)
    x = (0.4124564 * rl + 0.3575761 * gl + 0.1804375 * bl) / 0.95047
    y = 0.2126729 * rl + 0.7151522 * gl + 0.0721750 * bl
    z = (0.0193339 * rl + 0.1191920 * gl + 0.9503041 * bl) / 1.08883
    epsilon = 216.0 / 24389.0
    kappa = 24389.0 / 27.0

    def _f(t):
        return t ** (1.0 / 3.0) if t > epsilon else (kappa * t + 16.0) / 116.0

    fx = _f(x)
    fy = _f(y)
    fz = _f(z)
    return (116.0 * fy - 16.0, 500.0 * (fx - fy), 200.0 * (fy - fz))


def _delta_e2000(lab1, lab2):
    """Standard CIEDE2000 (ISO/CIE 11664-6:2014) perceptual color difference."""
    l1, a1, b1 = lab1
    l2, a2, b2 = lab2
    c1 = math.hypot(a1, b1)
    c2 = math.hypot(a2, b2)
    c_bar = 0.5 * (c1 + c2)
    c_bar7 = c_bar ** 7
    g = 0.5 * (1.0 - math.sqrt(c_bar7 / (c_bar7 + 25.0 ** 7)))

    a1p = (1.0 + g) * a1
    a2p = (1.0 + g) * a2
    c1p = math.hypot(a1p, b1)
    c2p = math.hypot(a2p, b2)

    def _hue_deg(a, b):
        if a == 0.0 and b == 0.0:
            return 0.0
        angle = math.degrees(math.atan2(b, a))
        return angle + 360.0 if angle < 0.0 else angle

    h1p = _hue_deg(a1p, b1)
    h2p = _hue_deg(a2p, b2)

    dlp = l2 - l1
    dcp = c2p - c1p
    if c1p * c2p == 0.0:
        dhp = 0.0
    elif abs(h2p - h1p) <= 180.0:
        dhp = h2p - h1p
    elif h2p - h1p > 180.0:
        dhp = h2p - h1p - 360.0
    else:
        dhp = h2p - h1p + 360.0
    dh_cap = 2.0 * math.sqrt(c1p * c2p) * math.sin(math.radians(0.5 * dhp))

    lp_bar = 0.5 * (l1 + l2)
    cp_bar = 0.5 * (c1p + c2p)
    if c1p * c2p == 0.0:
        hp_bar = h1p + h2p
    elif abs(h1p - h2p) <= 180.0:
        hp_bar = 0.5 * (h1p + h2p)
    elif h1p + h2p < 360.0:
        hp_bar = 0.5 * (h1p + h2p + 360.0)
    else:
        hp_bar = 0.5 * (h1p + h2p - 360.0)

    t = (
        1.0
        - 0.17 * math.cos(math.radians(hp_bar - 30.0))
        + 0.24 * math.cos(math.radians(2.0 * hp_bar))
        + 0.32 * math.cos(math.radians(3.0 * hp_bar + 6.0))
        - 0.20 * math.cos(math.radians(4.0 * hp_bar - 63.0))
    )
    d_theta = 30.0 * math.exp(-(((hp_bar - 275.0) / 25.0) ** 2))
    cp_bar7 = cp_bar ** 7
    r_c = 2.0 * math.sqrt(cp_bar7 / (cp_bar7 + 25.0 ** 7))
    lp50 = (lp_bar - 50.0) ** 2
    s_l = 1.0 + (0.015 * lp50) / math.sqrt(20.0 + lp50)
    s_c = 1.0 + 0.045 * cp_bar
    s_h = 1.0 + 0.015 * cp_bar * t
    r_t = -math.sin(math.radians(2.0 * d_theta)) * r_c

    t_l = dlp / s_l
    t_c = dcp / s_c
    t_h = dh_cap / s_h
    return math.sqrt(max(0.0, t_l * t_l + t_c * t_c + t_h * t_h + r_t * t_c * t_h))


def _find_nearest_sew_color_index(thread, sew_palette_lab):
    target_lab = _rgb_to_lab(thread.get_red(), thread.get_green(), thread.get_blue())
    closest_index = 1
    closest_dist = float("inf")
    # Skip index 0 ("Unknown"); real Janome SEW thread colors start at index 1.
    for index in range(1, len(sew_palette_lab)):
        dist = _delta_e2000(target_lab, sew_palette_lab[index])
        if dist < closest_dist:
            closest_dist = dist
            closest_index = index
    return closest_index


def _build_palette(pattern):
    sew_palette_lab = [
        _rgb_to_lab(t.get_red(), t.get_green(), t.get_blue())
        for t in get_thread_set()
    ]
    palette = []
    index_in_threadlist = 0
    for stitch in pattern.stitches:
        flags = stitch[2] & COMMAND_MASK
        if flags == END:
            break
        if flags == COLOR_CHANGE or index_in_threadlist == 0:
            thread = pattern.threadlist[index_in_threadlist]
            index_in_threadlist += 1
            palette.append(_find_nearest_sew_color_index(thread, sew_palette_lab))
    if not palette:
        if pattern.threadlist:
            palette.append(
                _find_nearest_sew_color_index(pattern.threadlist[0], sew_palette_lab)
            )
        else:
            palette.append(1)
    return palette


def write(pattern, f, settings=None):
    """
    Write pattern to SEW-formatted binary buffer.

    https://edutechwiki.unige.ch/en/Embroidery_format
    https://community.kde.org/Projects/Liberty/File_Formats/Janome_Embroidery_Format#SEW_Format
    """
    pattern.fix_color_count()
    pattern.interpolate_stop_as_duplicate_color()

    palette = _build_palette(pattern)
    color_count = len(palette)
    if color_count > MAX_COLORS:
        raise ValueError("Cannot store more than 12 colors in SEW format")

    # Reserve fixed-size header region before writing metadata and stitch data.
    f.write(bytes(HEADER_SIZE))

    # Build stitch stream first so per-color 16-bit word counts match the stream.
    f.seek(HEADER_SIZE, 0)
    block_word_counts = [0]
    xx = 0
    yy = 0
    for stitch in pattern.stitches:
        x, y, command = stitch
        command &= COMMAND_MASK
        if command == END:
            break
        dx = int(round(x - xx))
        dy = int(round(y - yy))
        if command == STITCH:
            write_int_array_8(f, [dx, -dy])
            block_word_counts[-1] += 1
        elif command == JUMP:
            write_int_array_8(f, [0x80, 0x02, dx, -dy])
            block_word_counts[-1] += 2
        elif command == TRIM:
            write_int_array_8(f, [0x80, 0x02, dx, -dy])
            block_word_counts[-1] += 2
        elif command == COLOR_CHANGE:
            if dx != 0 or dy != 0:
                write_int_array_8(f, [0x80, 0x02, dx, -dy])
                block_word_counts[-1] += 2
            write_int_array_8(f, [0x80, 0x01, 0x00, 0x00])
            block_word_counts[-1] += 2
            block_word_counts.append(0)
        else:
            continue
        xx += dx
        yy += dy

    # End pattern marker (counted as +1 word in the final block, matching real SEW files).
    write_int_array_8(f, [0x80, 0x10])
    block_word_counts[-1] += 1

    # Write header fields.
    f.seek(0, 0)
    write_int_16le(f, color_count)

    f.seek(COLOR_INDEX_OFFSET, 0)
    for index in palette:
        write_int_16le(f, index)

    f.seek(UNKNOWN_TABLE_OFFSET, 0)
    for _ in range(MAX_COLORS):
        write_int_16le(f, 1)

    f.seek(STITCH_COUNT_OFFSET, 0)
    for count in block_word_counts[:MAX_COLORS]:
        write_int_16le(f, min(65535, count))
