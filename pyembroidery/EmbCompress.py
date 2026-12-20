from collections import Counter
import heapq


def expand(data, uncompressed_size=None):
    emb_compress = EmbCompress()
    return emb_compress.decompress(data, uncompressed_size)


class _BitWriter:
    def __init__(self):
        self.buf = bytearray()
        self.cur = 0
        self.nbits = 0

    def write_bits(self, value, count):
        for i in range(count - 1, -1, -1):
            self.cur = (self.cur << 1) | ((value >> i) & 1)
            self.nbits += 1
            if self.nbits == 8:
                self.buf.append(self.cur)
                self.cur = 0
                self.nbits = 0

    def flush(self):
        if self.nbits > 0:
            self.buf.append(self.cur << (8 - self.nbits))
            self.cur = 0
            self.nbits = 0
        return self.buf


def _huffman_lengths(freqs, max_len=15):
    """Build Kraft-valid length-limited Huffman code lengths (max_len <= 15)."""
    items = sorted((f, s) for s, f in freqs.items() if f > 0)
    if not items:
        return {}
    if len(items) == 1:
        return {items[0][1]: 0}

    heap = []
    uid = 0
    lengths = {s: 0 for _, s in items}
    for f, s in items:
        heapq.heappush(heap, (f, uid, [s]))
        uid += 1
    while len(heap) > 1:
        f1, _, syms1 = heapq.heappop(heap)
        f2, _, syms2 = heapq.heappop(heap)
        for s in syms1:
            lengths[s] += 1
        for s in syms2:
            lengths[s] += 1
        heapq.heappush(heap, (f1 + f2, uid, syms1 + syms2))
        uid += 1

    if max(lengths.values()) <= max_len:
        return lengths

    # Enforce max_len while preserving Kraft equality (total weight = 1).
    count_by_len = Counter(lengths.values())
    bl = max(count_by_len)
    while bl > max_len:
        while count_by_len[bl] > 0:
            j = bl - 2
            while j >= 1 and count_by_len[j] == 0:
                j -= 1
            count_by_len[bl] -= 2
            count_by_len[bl - 1] += 1
            count_by_len[j + 1] += 2
            count_by_len[j] -= 1
        bl -= 1

    by_freq = [s for _, s in items]
    out = {}
    idx = len(by_freq) - 1
    for length in range(1, max_len + 1):
        for _ in range(count_by_len[length]):
            out[by_freq[idx]] = length
            idx -= 1
    return out


def _canonical_codes(lengths_dict):
    """Assign canonical codes matching Huffman.build_table() (lowest symbol wins ties)."""
    if not lengths_dict:
        return {}
    max_len = max(lengths_dict.values())
    if max_len == 0:
        return {s: (0, 0) for s in lengths_dict}
    codes = {}
    code = 0
    for bl in range(1, max_len + 1):
        for s in sorted(sym for sym, length in lengths_dict.items() if length == bl):
            codes[s] = (code, bl)
            code += 1
        code <<= 1
    return codes


def _write_variable_length(bw, value):
    if value < 7:
        bw.write_bits(value, 3)
    else:
        bw.write_bits(7, 3)
        for _ in range(value - 7):
            bw.write_bits(1, 1)
        bw.write_bits(0, 1)


def _rle_char_lengths(lengths_list):
    out = []
    i = 0
    n = len(lengths_list)
    while i < n:
        if lengths_list[i] == 0:
            j = i
            while j < n and lengths_list[j] == 0:
                j += 1
            run = j - i
            while run > 0:
                if run >= 20:
                    take = min(run, 20 + 511)
                    out.append((2, take - 20, 9))
                    run -= take
                elif run >= 3:
                    take = min(run, 3 + 15)
                    out.append((1, take - 3, 4))
                    run -= take
                else:
                    out.append((0, 0, 0))
                    run -= 1
            i = j
        else:
            out.append((lengths_list[i] + 2, 0, 0))
            i += 1
    return out


def compress(data):
    """Compress raw bytes into valid ArchiveLib/Greenleaf Level 4 Huffman blocks.

    Appends the stream END token (510) so strict commercial decoders (such as
    Wilcom and Greenleaf's C library) accept the compressed stream.
    """
    tokens = list(bytes(data))
    if not tokens:
        return bytearray()
    tokens.append(510)

    bw = _BitWriter()
    block_max = 0xFFFF
    for offset in range(0, len(tokens), block_max):
        chunk = tokens[offset : offset + block_max]
        bw.write_bits(len(chunk), 16)

        freqs = Counter(chunk)
        ch_lens_map = _huffman_lengths(freqs, max_len=15)
        max_sym = max(ch_lens_map.keys())
        ch_count = max_sym + 1

        if len(ch_lens_map) == 1:
            bw.write_bits(0, 5)  # cl count = 0
            bw.write_bits(0, 5)  # cl default = 0
            bw.write_bits(0, 9)  # ch count = 0
            bw.write_bits(max_sym, 9)
            ch_codes = {max_sym: (0, 0)}
        else:
            ch_lens_list = [ch_lens_map.get(i, 0) for i in range(ch_count)]
            rle = _rle_char_lengths(ch_lens_list)
            cl_freqs = Counter(sym for sym, _, _ in rle)
            cl_lens_map = _huffman_lengths(cl_freqs, max_len=15)

            if len(cl_lens_map) == 1:
                only_cl = next(iter(cl_lens_map))
                bw.write_bits(0, 5)
                bw.write_bits(only_cl, 5)
                cl_codes = None
            else:
                cl_count = max(cl_lens_map.keys()) + 1
                cl_lens_list = [cl_lens_map.get(i, 0) for i in range(cl_count)]
                bw.write_bits(cl_count, 5)
                for idx in range(cl_count):
                    if idx == 3:
                        bw.write_bits(0, 2)  # skip 0 entries at special index 3
                    _write_variable_length(bw, cl_lens_list[idx])
                cl_codes = _canonical_codes(cl_lens_map)

            bw.write_bits(ch_count, 9)
            for sym, extra, ebits in rle:
                if cl_codes is not None:
                    code, bit_len = cl_codes[sym]
                    bw.write_bits(code, bit_len)
                if ebits > 0:
                    bw.write_bits(extra, ebits)

            ch_codes = _canonical_codes(ch_lens_map)

        # No LZSS back-references emitted; encode single-symbol distance table.
        bw.write_bits(0, 5)
        bw.write_bits(0, 5)

        for token in chunk:
            code, bit_len = ch_codes[token]
            if bit_len > 0:
                bw.write_bits(code, bit_len)

    return bw.flush()


class Huffman:
    def __init__(self, lengths=None, value=0):
        self.default_value = value
        self.lengths = lengths
        self.table = None
        self.table_width = 0

    def build_table(self):
        """Build an index huffman table based on the lengths. lowest index value wins in a tie."""
        self.table_width = max(self.lengths)
        self.table = []
        size = 1 << self.table_width
        for bit_length in range(1, self.table_width + 1):
            size /= 2.0
            for len_index in range(0, len(self.lengths)):
                length = self.lengths[len_index]
                if length == bit_length:
                    self.table += [len_index] * int(size)

    def lookup(self, byte_lookup):
        """lookup into the index, returns value and length
        must be requested with 2 bytes."""
        if self.table is None:
            return self.default_value, 0
        v = self.table[byte_lookup >> (16 - self.table_width)]
        return v, self.lengths[v]


class EmbCompress:
    def __init__(self):
        self.bit_position = 0
        self.input_data = None
        self.block_elements = None
        self.character_huffman = None
        self.distance_huffman = None

    def get_bits(self, start_pos_in_bits, length):
        end_pos_in_bits = start_pos_in_bits + length - 1
        start_pos_in_bytes = int(start_pos_in_bits / 8)
        end_pos_in_bytes = int(end_pos_in_bits / 8)
        value = 0
        for i in range(start_pos_in_bytes, end_pos_in_bytes + 1):
            value <<= 8
            try:
                value |= self.input_data[i] & 0xFF
            except IndexError:
                pass
        unused_bits_right_of_sample = (8 - (end_pos_in_bits + 1) % 8) % 8
        mask_sample_bits = (1 << length) - 1
        original = (value >> unused_bits_right_of_sample) & mask_sample_bits
        return original

    def pop(self, bit_count):
        value = self.peek(bit_count)
        self.slide(bit_count)
        return value

    def peek(self, bit_count):
        return self.get_bits(self.bit_position, bit_count)

    def slide(self, bit_count):
        self.bit_position += bit_count

    def read_variable_length(self):
        m = self.pop(3)
        if m != 7:
            return m
        for q in range(
            0, 13
        ):  # max read is 16 bit, 3 bits already used. It can't exceed 16-3
            s = self.pop(1)
            if s == 1:
                m += 1
            else:
                break
        return m

    def load_character_length_huffman(self):
        count = self.pop(5)
        if count == 0:
            v = self.pop(5)
            huffman = Huffman(value=v)
        else:
            huffman_code_lengths = [0] * count
            index = 0
            while index < count:
                if index == 3:  # Special index 3, skip up to 3 elements.
                    index += self.pop(2)
                huffman_code_lengths[index] = self.read_variable_length()
                index += 1
            huffman = Huffman(huffman_code_lengths, 8)
            huffman.build_table()
        return huffman

    def load_character_huffman(self, length_huffman):
        count = self.pop(9)
        if count == 0:
            v = self.pop(9)
            huffman = Huffman(value=v)
        else:
            huffman_code_lengths = [0] * count
            index = 0
            while index < count:
                h = length_huffman.lookup(self.peek(16))
                c = h[0]
                self.slide(h[1])
                if c == 0:  # C == 0, skip 1.
                    c = 1
                    index += c
                elif c == 1:  # C == 1, skip 3 + read(4)
                    c = 3 + self.pop(4)
                    index += c
                elif c == 2:  # C == 2, skip 20 + read(9)
                    c = 20 + self.pop(9)
                    index += c
                else:
                    c -= 2
                    huffman_code_lengths[index] = c
                    index += 1
            huffman = Huffman(huffman_code_lengths)
            huffman.build_table()
        return huffman

    def load_distance_huffman(self):
        count = self.pop(5)
        if count == 0:
            v = self.pop(5)
            huffman = Huffman(value=v)
        else:
            index = 0
            lengths = [0] * count
            for i in range(0, count):
                lengths[index] = self.read_variable_length()
                index += 1
            huffman = Huffman(lengths)
            huffman.build_table()
        return huffman

    def load_block(self):
        self.block_elements = self.pop(16)
        character_length_huffman = self.load_character_length_huffman()
        self.character_huffman = self.load_character_huffman(character_length_huffman)
        self.distance_huffman = self.load_distance_huffman()

    def get_token(self):
        if self.block_elements <= 0:
            self.load_block()
        self.block_elements -= 1
        h = self.character_huffman.lookup(self.peek(16))
        self.slide(h[1])
        return h[0]

    def get_position(self):
        h = self.distance_huffman.lookup(self.peek(16))
        self.slide(h[1])
        if h[0] == 0:
            return 0
        v = h[0] - 1
        v = (1 << v) + self.pop(v)
        return v

    def decompress(self, input_data, uncompressed_size=None):
        self.input_data = input_data
        output_data = []
        self.block_elements = -1
        bits_total = len(input_data) * 8
        while bits_total > self.bit_position and (
            uncompressed_size is None or len(output_data) <= uncompressed_size
        ):
            character = self.get_token()
            if character <= 255:  # literal.
                output_data.append(character)
            elif character == 510:
                break  # END
            else:
                length = character - 253  # Min length is 3. 256-253=3.
                back = self.get_position() + 1
                position = len(output_data) - back
                if back > length:
                    # Entire lookback is already within output data.
                    output_data += output_data[position : position + length]
                else:
                    # Will read & write the same data at some point.
                    for i in range(position, position + length):
                        output_data.append(output_data[i])
        return output_data
