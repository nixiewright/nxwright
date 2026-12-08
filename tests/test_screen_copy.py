"""Screen copies: decoding against known pictures, and encoding round trips."""
from pathlib import Path
import struct
import unittest

from nxwright import NxwrightError
from nxwright.project.pictures import read_picture
from nxwright.project.screen_copy import (FORMAT_COMPRESSED, FORMAT_JPEG, FORMAT_RAW,
                                          FORMAT_RAW_WITH_HEADER, OPAQUE, ROTATIONS, ScreenPixels,
                                          decode_jpeg_screen_copy, decode_screen_copy,
                                          decode_variant_2_frame, encode_screen_copy,
                                          is_compressed_format_3, is_variant_2_frame,
                                          matches_within_editor_rounding, rgb565,
                                          screen_copy_format, stored_pixels)
from tests.pictures import rgba_image

# The samples in compressed/ and raw/ come from a project turned by 180 degrees,
# so the tests read them at that rotation.
PICTURES = Path(__file__).resolve().parent / "fixtures" / "pictures"


def fixture_pairs(folder: str) -> list:
    """Returns (name, PNG bytes, screen copy bytes) for each sample picture."""
    return [(png.stem, png.read_bytes(), png.with_suffix(".i").read_bytes())
            for png in sorted((PICTURES / folder).glob("*.png"))]


class DecodeTest(unittest.TestCase):

    def test_compressed_samples_decode_to_their_png(self):
        pairs = fixture_pairs("compressed")
        self.assertEqual(len(pairs), 22)
        for name, png, block in pairs:
            with self.subTest(name=name):
                self.assertEqual(screen_copy_format(block), FORMAT_COMPRESSED)
                image = read_picture(png)
                expected = stored_pixels(image, FORMAT_COMPRESSED)
                decoded = decode_screen_copy(block, 180)
                # The Editor's colours for partly transparent pixels can be one step off.
                if all(alpha in (0, 255) for *_, alpha in image.get_flattened_data()):
                    self.assertEqual(decoded, expected)
                else:
                    self.assertTrue(matches_within_editor_rounding(decoded, image, FORMAT_COMPRESSED))

    def test_raw_samples_decode_to_their_png(self):
        pairs = fixture_pairs("raw")
        self.assertEqual(len(pairs), 23)
        for name, png, block in pairs:
            with self.subTest(name=name):
                self.assertEqual(screen_copy_format(block), FORMAT_RAW)
                self.assertEqual(decode_screen_copy(block, 180),
                                 stored_pixels(read_picture(png), FORMAT_RAW))

    def test_dot_positions_show_the_pixel_order(self):
        # The sample's single white pixel must land where its name says.
        for name, position in (("11-dot-top-left-8x8", (0, 0)), ("12-dot-top-right-8x8", (7, 0)),
                               ("13-dot-bottom-left-8x8", (0, 7)), ("14-dot-3-5-8x8", (3, 5))):
            with self.subTest(name=name):
                pixels = decode_screen_copy((PICTURES / "compressed" / (name + ".i")).read_bytes(), 180)
                whites = [index for index, colour in enumerate(pixels.colours) if colour == 0xFFFF]
                self.assertEqual(whites, [position[1] * 8 + position[0]])

    def test_malformed_screen_copies_are_refused(self):
        block = (PICTURES / "compressed" / "15-vertical-stripes-8x8.i").read_bytes()
        too_long_literal = bytearray(block)
        struct.pack_into("<I", too_long_literal, 44, (1 << 20) << 4 | 15)
        cases = {
            "not a screen copy": b"\x0a\x64\x01\x01" + bytes(40),
            "unknown format": block[:3] + b"\x07" + block[4:],
            "size field wrong": block[:-2],
            "block past the last pixel": bytes(too_long_literal),
            "second header wrong": block[:24] + b"\x02" + block[25:],
            "block of kind 0": block[:44] + bytes(4) + block[48:],
        }
        for case, data in cases.items():
            with self.subTest(case=case):
                with self.assertRaises(NxwrightError):
                    decode_screen_copy(data, 180)


def _compressed_format_3(width: int, height: int, rows: list) -> bytes:
    """Returns a `width` by `height` format 3 screen copy in the compressed
    variant, with each row's colour blocks given in `rows` as [(control word,
    [8 colours])]. The copy is complete, with its row index and pixel counts.
    screen_copy.py's docstring describes each part."""
    places, blocks, counts = [], b"", []
    for row in rows:
        places.append(20 + len(blocks))
        blocks += b"".join(struct.pack("<I8H", control, *words) for control, words in row)
        counts.append(bytes(8 if control & 15 == 15 else
                            sum(control >> 4 * field & 15 for field in range(8))
                            for control, _ in row))
    index_at = 20 + len(blocks)
    counts_at = index_at + 8 * len(rows)
    index = b""
    for place, row_counts in zip(places, counts):
        index += struct.pack("<II", place, counts_at)
        counts_at += len(row_counts)
    body = struct.pack("<5I", 1, index_at, 0, 0, 0) + blocks + index + b"".join(counts)
    return b"\x0a\x64\x01\x03" + struct.pack("<IIHHII", 0, 24, width, height, len(body), 0) + body


class CompressedFormat3Test(unittest.TestCase):

    def test_each_row_s_runs_and_single_pixels(self):
        # Two rows of 9 pixels. The first row is a block whose lowest field
        # is 15, which makes its 8 colours one pixel each, then a block that
        # gives one colour once. The second row is one block that gives the
        # same colour 4 times, then 5 times.
        singles = list(range(1, 9))
        block = _compressed_format_3(9, 2, [
            [(0x1111111F, singles), (0x1, [9] + [0] * 7)],
            [(0x54, [7, 7, 0, 0, 0, 0, 0, 0])]])
        self.assertTrue(is_compressed_format_3(block))
        for rotation in ROTATIONS:
            with self.subTest(rotation=rotation):
                self.assertEqual(decode_screen_copy(block, rotation),
                                 ScreenPixels(9, 2, singles + [9] + [7] * 9, [OPAQUE] * 18))

    def test_encoding_gives_the_editors_blocks_and_counts(self):
        # The first row is 40 pixels of one colour, in one block with runs of 14,
        # 15, and 11. The first run stops at 14, because a lowest field of 15 marks
        # a block of single pixels. The second row starts with 8 different colours,
        # which fill a block of single pixels, and ends with 32 pixels of one colour.
        # The pixel counts after the row index give one byte per block: 40 for the
        # first row, then 8 and 32 for the second.
        pixels = ScreenPixels(40, 2, [5] * 40 + list(range(1, 9)) + [9] * 32, [OPAQUE] * 80)
        self.assertEqual(encode_screen_copy(pixels, FORMAT_RAW_WITH_HEADER, 0),
                         _compressed_format_3(40, 2, [
                             [(0xBFE, [5, 5, 5, 0, 0, 0, 0, 0])],
                             [(0x1111111F, list(range(1, 9))), (0x3FE, [9, 9, 9, 0, 0, 0, 0, 0])]]))

    def test_the_variant_is_used_only_when_smaller(self):
        # 40 by 30 pixels of one colour take 30 blocks, or 890 bytes compressed
        # against 2420 uncompressed. 8 by 8 different colours take 8 blocks, or 252
        # bytes against 148, and a 1-by-1 picture takes 49 bytes against 22.
        cases = ((40, 30, [0xF800] * 1200, True), (8, 8, list(range(64)), False),
                 (1, 1, [0], False))
        for width, height, colours, compressed in cases:
            with self.subTest(width=width, height=height):
                pixels = ScreenPixels(width, height, colours, [OPAQUE] * len(colours))
                block = encode_screen_copy(pixels, FORMAT_RAW_WITH_HEADER, 0)
                self.assertEqual(is_compressed_format_3(block), compressed)
                self.assertEqual(decode_screen_copy(block, 0), pixels)

    def test_a_raw_format_3_or_a_format_4_is_not_the_variant(self):
        block = encode_screen_copy(ScreenPixels(2, 1, [1, 2], [OPAQUE, OPAQUE]),
                                   FORMAT_RAW_WITH_HEADER, 0)
        self.assertFalse(is_compressed_format_3(block))
        self.assertFalse(is_compressed_format_3(encode_screen_copy(
            ScreenPixels(2, 1, [1, 2], [OPAQUE, OPAQUE]), FORMAT_COMPRESSED, 0)))

    def test_malformed_variants_are_refused(self):
        # Blocks that give one pixel too few or too many, a second header
        # whose row index is not where the blocks end, and a copy cut short.
        # The cut copy's header gives its new size, so that the size check
        # does not catch it first.
        too_few = _compressed_format_3(3, 1, [[(0x2, [5] + [0] * 7)]])
        too_many = _compressed_format_3(3, 1, [[(0x4, [5] + [0] * 7)]])
        misplaced = bytearray(_compressed_format_3(3, 1, [[(0x3, [5] + [0] * 7)]]))
        struct.pack_into("<I", misplaced, 28, 30)
        cut = bytearray(too_few[:30])
        struct.pack_into("<I", cut, 16, len(cut) - 24)
        for case, data in (("too few", too_few), ("too many", too_many),
                           ("misplaced index", bytes(misplaced)), ("cut short", bytes(cut))):
            with self.subTest(case=case):
                with self.assertRaises(NxwrightError):
                    decode_screen_copy(data, 0)


def _colour_block_controls(block: bytes) -> list:
    """Returns the control word of each colour block of the format 4 screen
    copy `block`, in stored order."""
    after, alpha_at = struct.unpack_from("<II", block, 16)
    end, at, controls = 24 + (alpha_at or after), 44, []
    while at < end:
        control, = struct.unpack_from("<I", block, at)
        controls.append(control)
        at += 4 + 2 * (control >> 4) if control & 15 == 15 else 20
    return controls


def _without_unused_words(block: bytes) -> bytes:
    """Returns `block` with 0 in every unused word of its colour blocks, if
    `block` is a format 3 screen copy in the compressed variant. The Nextion
    Editor leaves values from earlier blocks in those words, and nxwright
    writes 0."""
    if not is_compressed_format_3(block):
        return block
    cleared = bytearray(block)
    index_at, = struct.unpack_from("<I", block, 28)
    for at in range(44, 24 + index_at, 20):
        control, = struct.unpack_from("<I", block, at)
        if control & 15 != 15:
            for field in range(8):
                if not control >> 4 * field & 15:
                    struct.pack_into("<H", cleared, at + 4 + 2 * field, 0)
    return bytes(cleared)


class EncodeTest(unittest.TestCase):

    def assert_round_trip(self, pixels: ScreenPixels):
        block = encode_screen_copy(pixels, FORMAT_COMPRESSED, 180)
        self.assertEqual(decode_screen_copy(block, 180), pixels)
        return block

    def test_samples_round_trip(self):
        for name, png, _ in fixture_pairs("compressed"):
            with self.subTest(name=name):
                self.assert_round_trip(stored_pixels(read_picture(png), FORMAT_COMPRESSED))

    def test_solid_picture_matches_the_editors_bytes(self):
        _, png, block = fixture_pairs("compressed")[0]
        self.assertEqual(encode_screen_copy(stored_pixels(read_picture(png), FORMAT_COMPRESSED),
                                            FORMAT_COMPRESSED, 180), block)

    def test_long_runs_literals_and_long_alpha_runs(self):
        width, height = 50, 40
        colours = [0x1234] * 700 + [index * 7 & 0xFFFF for index in range(300)] + [0xF800] * 1000
        alphas = [0] * 600 + [index % 128 for index in range(200)] + [OPAQUE] * 1200
        block = self.assert_round_trip(ScreenPixels(width, height, colours, alphas))
        # Uncompressed, the colours alone take 4000 bytes. The 700 and 1000
        # pixel stretches must shrink to a few blocks.
        self.assertLess(len(block), 1000)

    def test_short_run_blocks_use_all_their_fields_until_the_last_block(self):
        # At 180 degrees the row is stored right to left. Its runs of 9 and 3
        # pixels, then one long enough for a long-run block, end a short-run
        # block after two runs. Firmware 293 of a real screen can stop
        # drawing at a short-run block with unused fields, unless it is the
        # last block, so its runs must be split to fill the 8 fields.
        colours = [1] * 5 + [2] * 6 + [3] * 200 + [4] * 3 + [5] * 9
        block = self.assert_round_trip(ScreenPixels(len(colours), 1, colours,
                                                    [OPAQUE] * len(colours)))
        controls = _colour_block_controls(block)
        self.assertGreater(len(controls), 2)
        for control in controls[:-1]:
            if control & 15 not in (14, 15):
                self.assertTrue(all(control >> 4 * field & 15 for field in range(8)),
                                "short-run block %08x has unused fields" % control)

    def test_opaque_picture_has_no_alpha_section(self):
        block = encode_screen_copy(ScreenPixels(2, 1, [1, 2], [OPAQUE, OPAQUE]), FORMAT_COMPRESSED, 180)
        self.assertEqual(struct.unpack_from("<I", block, 20)[0], 0)

    def test_one_pixel_picture_is_refused(self):
        with self.assertRaises(NxwrightError):
            encode_screen_copy(ScreenPixels(1, 1, [0], [OPAQUE]), FORMAT_COMPRESSED, 180)


class ModelFixtureTest(unittest.TestCase):
    """The Editor's screen copies for one screen model of each format, at each rotation."""

    FORMATS = {"raw": FORMAT_RAW, "raw-with-header": FORMAT_RAW_WITH_HEADER,
               "compressed": FORMAT_COMPRESSED}

    def folders(self):
        for folder in sorted((PICTURES / "models").iterdir()):
            label, rotation = folder.name.rsplit("-", 1)
            yield folder, self.FORMATS[label], int(rotation)

    def test_every_picture_decodes_in_its_format_and_rotation(self):
        for folder, kind, rotation in self.folders():
            for png in sorted(folder.glob("*.png")):
                with self.subTest(folder=folder.name, picture=png.stem):
                    block = png.with_suffix(".i").read_bytes()
                    image = read_picture(png.read_bytes())
                    # A compressed project stores a 1-by-1 picture raw.
                    one_pixel = image.width * image.height == 1
                    expected_kind = FORMAT_RAW if one_pixel and kind == FORMAT_COMPRESSED else kind
                    self.assertEqual(screen_copy_format(block), expected_kind)
                    self.assertTrue(matches_within_editor_rounding(
                        decode_screen_copy(block, rotation), image, expected_kind))

    def test_only_its_own_rotation_fits_a_picture_with_distinct_pixels(self):
        for folder, kind, rotation in self.folders():
            with self.subTest(folder=folder.name):
                block = (folder / "18-unique-9x7.i").read_bytes()
                image = read_picture((folder / "18-unique-9x7.png").read_bytes())
                fitting = []
                for candidate in ROTATIONS:
                    try:
                        if matches_within_editor_rounding(decode_screen_copy(block, candidate),
                                                          image, kind):
                            fitting.append(candidate)
                    except NxwrightError:
                        pass
                # Format 3 stores every rotation in the 0-degree order.
                expected = list(ROTATIONS) if kind == FORMAT_RAW_WITH_HEADER else [rotation]
                self.assertEqual(fitting, expected)

    def test_encoding_gives_back_the_editors_layout(self):
        for folder, kind, rotation in self.folders():
            for block_path in sorted(folder.glob("*.i")):
                block = block_path.read_bytes()
                if screen_copy_format(block) != kind:
                    continue
                with self.subTest(folder=folder.name, picture=block_path.stem):
                    pixels = decode_screen_copy(block, rotation)
                    encoded = encode_screen_copy(pixels, kind, rotation)
                    self.assertEqual(decode_screen_copy(encoded, rotation), pixels)
                    if kind == FORMAT_COMPRESSED:
                        # The header and second header, sides swapped at 90 and 270 degrees.
                        self.assertEqual(encoded[:16] + encoded[24:44], block[:16] + block[24:44])
                    else:
                        self.assertEqual(encoded, _without_unused_words(block))


def _variant_2_frame(width: int, height: int, data: bytes) -> bytes:
    """Returns a frame of the TJC Editor's variant 2 of the compressed
    format: its second header, then `data`, its colours' segments."""
    return struct.pack("<5I", 2, width, height, 98419516, len(data)) + data


def _segment(bits: int, colours: list) -> bytes:
    """Returns the start of a variant 2 segment: a run of length 0, the
    number of its colours, its bits of index, then the colours."""
    return struct.pack("<HHB%dH" % len(colours), 0, len(colours), bits, *colours)


class TjcVariant2Test(unittest.TestCase):
    """The TJC Editor's variant 2 of the compressed format. The samples in
    tjc-variant-2/ are the screen copies that the TJC Editor 1.65.5 wrote for
    an X2 project, at 0 and 270 degrees. Each sample's name ends with its
    rotation."""
    FOLDER = "tjc-variant-2"

    def test_samples_decode_to_their_png(self):
        pairs = fixture_pairs(self.FOLDER)
        self.assertEqual(len(pairs), 6)
        for name, png, block in pairs:
            with self.subTest(name=name):
                self.assertEqual(screen_copy_format(block), FORMAT_COMPRESSED)
                self.assertTrue(is_variant_2_frame(block[24:]))
                image = read_picture(png)
                decoded = decode_screen_copy(block, int(name.rsplit("-", 1)[1]))
                # The TJC Editor's colours for partly transparent pixels can be one step
                # off.
                if name.startswith("alpha"):
                    self.assertTrue(matches_within_editor_rounding(decoded, image,
                                                                   FORMAT_COMPRESSED))
                else:
                    self.assertEqual(decoded, stored_pixels(image, FORMAT_COMPRESSED))

    def test_a_frame_decodes_as_its_screen_copy(self):
        # An animation's frame is a screen copy from its second header on.
        for name, _, block in fixture_pairs(self.FOLDER):
            if name.endswith("-0"):
                with self.subTest(name=name):
                    self.assertEqual(decode_variant_2_frame(block[24:]),
                                     decode_screen_copy(block, 0))

    def test_runs_pixels_bank_switches_and_segments(self):
        # With 1 bit of index, a byte's kind is its top 7 bits. 0x04 is two
        # pixels of colour 0, 0x03 one of colour 1, and 00 05 a run of five of
        # colour 0. 0xFF, the highest kind, switches to the bank of colours
        # from 2, so 0x02 is one pixel of colour 2. The second segment's own
        # colours start again at its bank 0: with 2 bits of index, 0x04 is one
        # pixel of its colour 0.
        red, green, blue, white = 0xF800, 0x07E0, 0x001F, 0xFFFF
        data = (_segment(1, [red, green, blue]) + bytes([0x04, 0x03, 0x00, 0x05, 0xFF, 0x02])
                + _segment(2, [white]) + bytes([0x04]))
        self.assertEqual(decode_variant_2_frame(_variant_2_frame(10, 1, data)).colours,
                         [red, red, green] + [red] * 5 + [blue, white])

    def test_the_other_mark(self):
        # Some of the TJC Editor's files mark the format 60 01, where others
        # mark it 64 01. Only the compressed format has that mark.
        _, _, block = fixture_pairs(self.FOLDER)[0]
        other = block[:1] + b"\x60\x01" + block[3:]
        self.assertEqual(decode_screen_copy(other, 0), decode_screen_copy(block, 0))
        with self.assertRaisesRegex(NxwrightError, "not a screen copy in a known format"):
            screen_copy_format(other[:3] + bytes([FORMAT_RAW]) + other[4:])

    def test_other_frames_are_not_variant_2(self):
        _, _, compressed = fixture_pairs("compressed")[0]
        self.assertFalse(is_variant_2_frame(compressed[24:]))
        self.assertFalse(is_variant_2_frame(b"\x02\x00\x00"))

    def test_malformed_frames_are_refused(self):
        cases = (
            ("segment has 0 bits of index", _segment(0, [0]) + b"\x01"),
            ("refers to a colour its segment does not have", _segment(4, [0]) + b"\x11"),
            ("run past the last pixel", _segment(4, [0]) + b"\x30"),
            ("do not cover the picture exactly", _segment(4, [0]) + b"\x10"),
        )
        for message, data in cases:
            with self.subTest(message=message):
                with self.assertRaisesRegex(NxwrightError, message):
                    decode_variant_2_frame(_variant_2_frame(2, 1, data))
        with self.assertRaisesRegex(NxwrightError, "longer than 65535"):
            decode_variant_2_frame(_variant_2_frame(70000, 1, _segment(4, [0]) + b"\x10"))
        with self.assertRaisesRegex(NxwrightError, "not a frame of the compressed format"):
            decode_variant_2_frame(b"\x01" * 30)


class TjcJpegTest(unittest.TestCase):
    """The JPEG format. The samples in tjc-jpeg/ are the screen copies that
    the TJC Editor 1.60.2 wrote for an X3 project, at 0 and 270 degrees.
    Each sample's name ends with its rotation."""
    FOLDER = "tjc-jpeg"

    def test_samples_decode_to_their_png(self):
        # The JPEG's colours are near the picture's, and the alphas are the
        # build's own.
        pairs = fixture_pairs(self.FOLDER)
        self.assertEqual(len(pairs), 4)
        for name, png, block in pairs:
            with self.subTest(name=name):
                self.assertEqual(screen_copy_format(block), FORMAT_JPEG)
                rotation = int(name.rsplit("-", 1)[1])
                source = read_picture(png)
                decoded = decode_jpeg_screen_copy(block, rotation)
                self.assertEqual(decoded.size, source.size)
                ours, theirs = decoded.tobytes(), source.tobytes()
                self.assertEqual(ours[3::4], bytes((alpha * OPAQUE // 255 * 255 + OPAQUE - 1)
                                                   // OPAQUE for alpha in theirs[3::4]))
                differences = [abs(our - their) for place, (our, their)
                               in enumerate(zip(ours, theirs)) if place % 4 != 3]
                self.assertLess(sum(differences) / len(differences), 4)

    def test_decode_screen_copy_rounds_the_colours(self):
        _, _, block = fixture_pairs(self.FOLDER)[0]
        image = decode_jpeg_screen_copy(block, 0)
        pixels = decode_screen_copy(block, 0)
        self.assertEqual(pixels.colours, [rgb565(*pixel[:3])
                                          for pixel in image.get_flattened_data()])
        self.assertEqual(pixels.alphas, [pixel[3] * OPAQUE // 255
                                         for pixel in image.get_flattened_data()])

    def test_malformed_screen_copies_are_refused(self):
        name, _, block = next(pair for pair in fixture_pairs(self.FOLDER)
                              if pair[0] == "many-0")
        size = len(block) - 24
        cut = block[:16] + struct.pack("<I", size - 100) + block[20:-100]
        swapped = block[:12] + block[14:16] + block[12:14] + block[16:]
        for message, broken in (("cannot be read", cut), ("does not contain a 64 by 96", swapped),
                                ("does not match its size", block[:-1])):
            with self.subTest(message=message):
                with self.assertRaisesRegex(NxwrightError, message):
                    decode_screen_copy(broken, 0)
        with self.assertRaisesRegex(NxwrightError, "format 1 is not supported"):
            encode_screen_copy(decode_screen_copy(block, 0), FORMAT_JPEG, 0)


class EditorRoundingTest(unittest.TestCase):

    def test_tolerance(self):
        # One opaque pixel and one partly transparent pixel, in each format.
        # Only the partly transparent one may be off, and by one step at most.
        # 0x0020 is one step of green in an RGB565 colour.
        image = rgba_image(2, 1, [(8, 8, 8, 255), (200, 100, 50, 120)])
        for kind in (FORMAT_COMPRESSED, FORMAT_RAW):
            with self.subTest(kind=kind):
                base = stored_pixels(image, kind)
                one_step = ScreenPixels(2, 1, [base.colours[0], base.colours[1] + 0x0020], base.alphas)
                two_steps = ScreenPixels(2, 1, [base.colours[0], base.colours[1] + 0x0040], base.alphas)
                opaque_off = ScreenPixels(2, 1, [base.colours[0] + 0x0020, base.colours[1]], base.alphas)
                self.assertTrue(matches_within_editor_rounding(base, image, kind))
                self.assertTrue(matches_within_editor_rounding(one_step, image, kind))
                self.assertFalse(matches_within_editor_rounding(two_steps, image, kind))
                self.assertFalse(matches_within_editor_rounding(opaque_off, image, kind))


if __name__ == "__main__":
    unittest.main()
