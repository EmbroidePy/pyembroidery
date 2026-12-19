from .EmbCompress import compress
from .EmbConstant import *
from .EmbThreadHus import get_thread_set
from .WriteHelper import write_int_16le, write_int_32le

SEQUIN_CONTINGENCY = CONTINGENCY_SEQUIN_JUMP
FULL_JUMP = True
ROUND = True
MAX_JUMP_DISTANCE = 127
MAX_STITCH_DISTANCE = 127

HUS_MAGIC_CODE = 0x00C8AF5B
HUS_HEADER_SIZE = 42

CMD_STITCH = 0x80
CMD_JUMP = 0x81
CMD_COLOR_CHANGE = 0x84
CMD_TRIM = 0x88
CMD_END = 0x90


def _clamp_s16(value):
    return max(-32768, min(32767, int(round(value))))


def _build_palette(pattern):
    hus_threads = get_thread_set()
    palette = []
    index_in_threadlist = 0
    for stitch in pattern.stitches:
        flags = stitch[2] & COMMAND_MASK
        if flags == END:
            break
        if flags == COLOR_CHANGE or index_in_threadlist == 0:
            thread = pattern.threadlist[index_in_threadlist]
            index_in_threadlist += 1
            palette.append(thread.find_nearest_color_index(hus_threads))
    if not palette:
        if pattern.threadlist:
            palette.append(pattern.threadlist[0].find_nearest_color_index(hus_threads))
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
        elif data == JUMP:
            commands.append(CMD_JUMP)
        elif data == COLOR_CHANGE:
            commands.append(CMD_COLOR_CHANGE)
        elif data == TRIM:
            commands.append(CMD_TRIM)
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
