import math

from .EmbCompress import compress
from .EmbConstant import *
from .EmbThreadHus import get_thread_set
from .WriteHelper import write_int_16le, write_int_32le

SEQUIN_CONTINGENCY = CONTINGENCY_SEQUIN_JUMP
FULL_JUMP = True
ROUND = True
MAX_JUMP_DISTANCE = 127
MAX_STITCH_DISTANCE = 127

HUS_MAGIC_CODE = 0x00C8FC5D
HUS_HEADER_SIZE = 42

CMD_STITCH = 0x80
CMD_JUMP = 0x81
CMD_COLOR_CHANGE = 0x84
CMD_END = 0x90


def _clamp_s16(value):
    return max(-32768, min(32767, int(round(value))))


def _srgb_to_linear(channel):
    c = channel / 255.0
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def _rgb_to_lab(r, g, b):
    rl = _srgb_to_linear(r)
    gl = _srgb_to_linear(g)
    bl = _srgb_to_linear(b)
    # sRGB to CIE XYZ (D65 reference white)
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


def _find_nearest_hus_color_index(thread, hus_palette_lab):
    target_lab = _rgb_to_lab(thread.get_red(), thread.get_green(), thread.get_blue())
    closest_index = 0
    closest_dist = float("inf")
    for index, palette_lab in enumerate(hus_palette_lab):
        dist = _delta_e2000(target_lab, palette_lab)
        if dist < closest_dist:
            closest_dist = dist
            closest_index = index
    return closest_index


def _build_palette(pattern):
    hus_palette_lab = [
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
            palette.append(_find_nearest_hus_color_index(thread, hus_palette_lab))
    if not palette:
        if pattern.threadlist:
            palette.append(
                _find_nearest_hus_color_index(pattern.threadlist[0], hus_palette_lab)
            )
        else:
            palette.append(0)
    return palette


def write(pattern, f, settings=None):
    pattern.fix_color_count()
    pattern.interpolate_stop_as_duplicate_color()

    palette = _build_palette(pattern)
    number_of_colors = len(palette)

    commands = bytearray()
    xs = bytearray()
    ys = bytearray()

    xx = 0
    yy = 0
    for stitch in pattern.stitches:
        x = stitch[0]
        y = stitch[1]
        data = stitch[2] & COMMAND_MASK
        if data == END:
            break
        dx = int(round(x - xx))
        dy = int(round(y - yy))
        if data == STITCH:
            commands.append(CMD_STITCH)
        elif data == JUMP or data == TRIM:
            commands.append(CMD_JUMP)
        elif data == COLOR_CHANGE:
            commands.append(CMD_COLOR_CHANGE)
        else:
            continue
        xx += dx
        yy += dy
        xs.append(dx & 0xFF)
        ys.append((-dy) & 0xFF)

    # Terminate the stitch stream with END.
    commands.append(CMD_END)
    xs.append(0)
    ys.append(0)

    number_of_stitches = len(commands)

    if pattern.stitches:
        min_x, min_y, max_x, max_y = pattern.bounds()
    else:
        min_x = min_y = max_x = max_y = 0

    # HUS uses inverted Y relative to pyembroidery coordinates.
    extend_pos_x = _clamp_s16(max_x)
    extend_pos_y = _clamp_s16(-min_y)
    extend_neg_x = _clamp_s16(min_x)
    extend_neg_y = _clamp_s16(-max_y)

    command_compressed = compress(commands)
    x_compressed = compress(xs)
    y_compressed = compress(ys)

    command_offset = HUS_HEADER_SIZE + (number_of_colors * 2)
    x_offset = command_offset + len(command_compressed)
    y_offset = x_offset + len(x_compressed)

    write_int_32le(f, HUS_MAGIC_CODE)
    write_int_32le(f, number_of_stitches)
    write_int_32le(f, number_of_colors)

    write_int_16le(f, extend_pos_x)
    write_int_16le(f, extend_pos_y)
    write_int_16le(f, extend_neg_x)
    write_int_16le(f, extend_neg_y)

    write_int_32le(f, command_offset)
    write_int_32le(f, x_offset)
    write_int_32le(f, y_offset)

    f.write(b"\x00" * 8)  # 8-byte string_value
    write_int_16le(f, 0)  # unknown_16_bit

    for color_index in palette:
        write_int_16le(f, color_index)

    f.write(command_compressed)
    f.write(x_compressed)
    f.write(y_compressed)
