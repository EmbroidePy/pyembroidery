from __future__ import print_function

import random
import unittest

from pyembroidery.EmbCompress import compress, expand


class TestReadHus(unittest.TestCase):
    def test_fake_compression(self):
        rng = random.Random(42)
        sizes = [0, 1, 10, 255, 1000, 65535, 65536, 70000, 131072]
        sizes.extend(rng.randint(10, 100000) for _ in range(5))
        for size in sizes:
            test_bytes = bytearray(rng.getrandbits(8) for _ in range(size))
            compressed_bytes = compress(test_bytes)
            uncompressed = bytearray(expand(compressed_bytes, len(test_bytes)))
            self.assertEqual(test_bytes, uncompressed)
