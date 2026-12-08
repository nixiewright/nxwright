"""Screen copies (".i" blocks): the version of a picture compiled into the screen.

Header (24 bytes), all values little-endian:
  +0   u8[4]  R 64 01 F. F is the format: 0, 1, 3, or 4. R is 0a plus the
              rotation divided by 90 (0a to 0d). R is always 0a in format 3,
              and for a raw 1-by-1 picture in a compressed project.
  +4   u32    0
  +8   u32    header size (24)
  +12  u16    width
  +14  u16    height
  +16  u32    size of everything after the header
  +20  u32    offset of the alpha section, counted from the end of the header;
              0 when there is none

Raw format (0, FORMAT_RAW): one RGB565 word per pixel. There is no alpha; the
Editor blends each pixel against white.

JPEG format (1, FORMAT_JPEG): a JPEG picture of the pixels in their stored
order (below), then the optional alpha section. The header gives the
picture's width and height, and at a 90 or 270 degree rotation the JPEG's
width and height are the other way round. The JPEG's colours are not
blended with the alpha. Some releases of the TJC Editor, such as 1.60.2,
write this format for the X3 series. nxwright reads it, but never writes it.

Raw format with a second header (3, FORMAT_RAW_WITH_HEADER): a second header
of 20 bytes, then the pixels. When the second header's first u32 is 0, all
20 bytes are zero and the pixels are as in the raw format. When it is 1, the
pixels are in a compressed variant, which the Nextion Editor uses only when
it is smaller. The variant has four parts, in this order, and offsets in it
are counted from the end of the header.
  second header  five u32: 1, the offset of the row index, then three 0.
  colour blocks  each a u32 control word and 8 RGB565 words. Each 4-bit
                 field of the control word, lowest first, is how many pixels
                 repeat the matching word, from 0 to 15. The exception is a
                 lowest field of 15, which makes each of the 8 words one
                 pixel. In every such block seen, the other fields are all 1.
                 Each row starts a new block, and only a row's last block can
                 leave words unused. The Nextion Editor does not clear those
                 words, so they keep values from an earlier block.
  row index      for each row, the offset of its first block and the offset
                 of its pixel counts.
  pixel counts   for each row, one byte per block, giving how many pixels
                 the block covers.
Decoding needs neither the row index nor the pixel counts. The variant has no
alpha. Pixels are always stored in the 0-degree order, whatever the screen
rotation.

Compressed format (4, FORMAT_COMPRESSED): a second header of 20 bytes holding
1, width, height, 0, 0 as u32 (width and height swapped at a 90 or 270 degree
rotation), then colour blocks until every pixel is covered, then the optional
alpha section. Each colour block starts with a u32 control word; its lowest 4
bits are the block's kind:
  1 to 13  short runs: 8 RGB565 words follow. Each 4-bit field of the control
           word, lowest first, is how many pixels repeat the matching word
           (0: the word is unused). The lowest field is also the kind, so the
           first word always repeats 1 to 13 times. In the pictures seen,
           the Editor leaves words unused only in the last block. An
           NX8048P070 with firmware 293 stops drawing the picture at an
           earlier block that leaves two words unused.
  14       long run: the control word shifted right by 4 is a pixel count.
           8 RGB565 words follow; the run uses the first.
  15       literals: the control word shifted right by 4 is a count of RGB565
           words that follow, one per pixel.
The TJC Editor writes a variant of this format for its series X2 and X7 in
some releases, such as 1.65.5 and 1.66.1. nxwright reads it, but never
writes it. Its second header is five u32: 2, width, height (swapped as
above), 98419516, and the size of its colours in bytes. The first word gives
the variant its name here, variant 2. The colours are a series of segments,
each with its own list of colours:
  segment start  a run of length 0 (two 0 bytes), the number of colours
                 (u16), the number of index bits in each colour byte (u8),
                 then the colours as RGB565 words, in the order they first
                 appear in the picture.
  colour bytes   the low bits are the index of a colour in the segment's
                 list, counted from the bank, a place in the list that is 0
                 at the start of each segment. The bits above them are the
                 byte's kind:
                   0        a run: the next byte is how many pixels have
                            the colour.
                   all 1s   a bank switch: the bank becomes the index
                            times 1 << bits. No pixel is added.
                   other    that many pixels of the colour.
Some of the TJC Editor's files mark this variant 60 01 in place of 64 01.

Alpha is stored in 7 bits (0 to 127). In the alpha section, a byte with its
top bit set is one pixel's alpha in its low 7 bits. A byte with the top bit
clear is an alpha value, and the next byte is how many pixels have it.

Pixel order follows the project's screen rotation, in the raw, JPEG, and
compressed formats:
  0     rows top to bottom, each left to right
  90    columns left to right, each bottom to top
  180   rows bottom to top, each right to left
  270   columns right to left, each top to bottom

docs/format.md gives the formats' background: which screen models use
which, and how they were worked out.
"""
from collections import deque
from dataclasses import dataclass
import io
from itertools import groupby
import struct

from PIL import Image, ImageChops, ImageStat, UnidentifiedImageError

from nxwright import NxwrightError

FORMAT_RAW = 0
FORMAT_JPEG = 1
FORMAT_RAW_WITH_HEADER = 3
FORMAT_COMPRESSED = 4
ROTATIONS = (0, 90, 180, 270)
OPAQUE = 127

# The formats nxwright writes, and those it reads.
_FORMATS = (FORMAT_RAW, FORMAT_RAW_WITH_HEADER, FORMAT_COMPRESSED)
_READ_FORMATS = _FORMATS + (FORMAT_JPEG,)
_MARK = b"\x64\x01"
# Some of the TJC Editor's files mark variant 2 of FORMAT_COMPRESSED with
# these bytes in place of _MARK (the module's docstring).
_OTHER_COMPRESSED_MARK = b"\x60\x01"
# The first word of the second header of FORMAT_COMPRESSED in its variant 2,
# and the word that follows its width and height.
_VARIANT_2, _VARIANT_2_MARK = 2, 98419516
_VARIANT_2_SEGMENT = struct.Struct("<HHB")
ROTATION_MARKER_0 = 0x0a
_HEADER = struct.Struct("<4sIIHHII")
_SECOND_HEADER_SIZE = 20
_COMPRESSED_PREFIX = struct.Struct("<5I")
_CONTROL = struct.Struct("<I")
_BYTE = struct.Struct("<B")
_EIGHT_WORDS = struct.Struct("<8H")
# The compressed variant of format 3: the first word of its second header, its
# colour blocks' size, and the lowest field that makes a block 8 single pixels.
_COMPRESSED_FORMAT_3_FLAG = struct.pack("<I", 1)
_FORMAT_3_BLOCK_SIZE = _CONTROL.size + _EIGHT_WORDS.size
_FORMAT_3_SINGLES = 15
# The control word the Nextion Editor writes for a block of 8 single pixels,
# with 1 in each field after the lowest.
_FORMAT_3_SINGLES_CONTROL = 0x1111111F
# The longest run one field can count. The lowest field counts at most 14,
# because 15 there marks a block of single pixels.
_FORMAT_3_RUN_MAX = 15
_ROW_INDEX_ENTRY = struct.Struct("<II")
_SHORT_RUN_MAX = 13
_LONG_RUN, _LITERALS = 14, 15
# Long runs are whole multiples of 8 pixels, as in every screen copy the
# Editor has written. A run that fits in one short-run block (8 words of 13
# pixels) stays there, as the Editor does.
_LONG_RUN_MIN = 8 * _SHORT_RUN_MAX + 1
# Short-run blocks only pay off over literals when their 8 words cover more
# pixels than this.
_SHORT_BLOCK_MIN_PIXELS = 10
_ALPHA_COUNT_MAX = 255
# How far a JPEG screen copy's colours can be from its picture's, on average
# per channel, while the copy still counts as showing the picture. In the JPEG
# pictures seen from the TJC Editor 1.60.2, the difference was 1 to 2 in the
# right pixel order, and above 100 in a wrong one.
_JPEG_MEAN_DIFFERENCE_MAX = 16


@dataclass
class ScreenPixels:
    """A picture as a screen copy stores it: per pixel an RGB565 colour and a
    7-bit alpha (OPAQUE = fully opaque), row by row from the top-left corner."""
    width: int
    height: int
    colours: list
    alphas: list


def screen_copy_format(block: bytes) -> int:
    """Returns the format of the screen copy `block`.

    Raises NxwrightError when the block is not a screen copy in a known format.
    """
    mark_known = block[1:3] == _MARK or (block[1:3] == _OTHER_COMPRESSED_MARK
                                         and block[3:4] == bytes([FORMAT_COMPRESSED]))
    if (len(block) < _HEADER.size or not mark_known or block[3] not in _READ_FORMATS
            or not ROTATION_MARKER_0 <= block[0] <= ROTATION_MARKER_0 + 3):
        raise NxwrightError("not a screen copy in a known format")
    return block[3]


def is_compressed_format_3(block: bytes) -> bool:
    """Returns whether `block` is a FORMAT_RAW_WITH_HEADER screen copy in its
    compressed variant, whose second header starts with 1."""
    return (screen_copy_format(block) == FORMAT_RAW_WITH_HEADER
            and block[_HEADER.size:_HEADER.size + 4] == _COMPRESSED_FORMAT_3_FLAG)


def decode_screen_copy(block: bytes, rotation: int) -> ScreenPixels:
    """Decodes a screen copy whose pixels are stored in the order of `rotation`
    (FORMAT_RAW_WITH_HEADER always uses the 0-degree order).

    Raises NxwrightError when the block is malformed or does not fit the
    rotation.
    """
    kind = screen_copy_format(block)
    if kind == FORMAT_RAW_WITH_HEADER:
        rotation = 0
    _, _, header_size, width, height, size, alpha_at = _HEADER.unpack_from(block, 0)
    if header_size != _HEADER.size or size != len(block) - _HEADER.size:
        raise NxwrightError("screen copy header does not match its size")
    count = width * height
    if is_compressed_format_3(block):
        stored_colours = _compressed_format_3_colours(block, count)
        stored_alphas = [OPAQUE] * count
    elif kind == FORMAT_COMPRESSED:
        stored_colours, stored_alphas = _CompressedReader(block, width, height, alpha_at,
                                                          rotation).read()
    elif kind == FORMAT_JPEG:
        rgb, stored_alphas = _jpeg_stored(block, rotation)
        stored_colours = [rgb565(*pixel) for pixel in rgb]
    else:
        start = _HEADER.size + (_SECOND_HEADER_SIZE if kind == FORMAT_RAW_WITH_HEADER else 0)
        if alpha_at or len(block) != start + 2 * count or any(block[_HEADER.size:start]):
            raise NxwrightError("raw screen copy has the wrong size or second header")
        stored_colours = struct.unpack_from("<%dH" % count, block, start)
        stored_alphas = [OPAQUE] * count
    colours, alphas = [0] * count, [0] * count
    for stored, pixel in enumerate(stored_order(width, height, rotation)):
        colours[pixel], alphas[pixel] = stored_colours[stored], stored_alphas[stored]
    return ScreenPixels(width, height, colours, alphas)


def decode_jpeg_screen_copy(block: bytes, rotation: int) -> Image.Image:
    """Returns the picture of `block` as an upright RGBA image. `block` is
    a FORMAT_JPEG screen copy whose pixels are stored in the order of
    `rotation`. The colours are the JPEG's own, not rounded to RGB565 the
    way decode_screen_copy rounds them. Raises NxwrightError for a block that cannot be
    decoded (_jpeg_stored)."""
    rgb, alphas = _jpeg_stored(block, rotation)
    _, _, _, width, height, _, _ = _HEADER.unpack_from(block, 0)
    pixels = [b""] * (width * height)
    for stored, pixel in enumerate(stored_order(width, height, rotation)):
        pixels[pixel] = bytes(rgb[stored]) + bytes([alpha_byte(alphas[stored])])
    return Image.frombytes("RGBA", (width, height), b"".join(pixels))


def alpha_byte(alpha: int) -> int:
    """Returns the smallest 8-bit alpha that a screen copy stores as the
    7-bit `alpha` (stored_pixels), so that a picture file with it gives the
    same screen copy again."""
    return (alpha * 255 + OPAQUE - 1) // OPAQUE


def _jpeg_stored(block: bytes, rotation: int) -> tuple:
    """Returns the pixels of `block`, a FORMAT_JPEG screen copy of
    `rotation`, as (the red, green, and blue bytes of each pixel, the
    alphas), both in stored order. Raises NxwrightError for a header that
    does not match its size, a JPEG picture that cannot be read or whose
    size does not match the header, and an alpha section that does not
    cover the picture."""
    if screen_copy_format(block) != FORMAT_JPEG:
        raise NxwrightError("not a JPEG screen copy")
    _, _, header_size, width, height, size, alpha_at = _HEADER.unpack_from(block, 0)
    if header_size != _HEADER.size or size != len(block) - _HEADER.size or alpha_at > size:
        raise NxwrightError("screen copy header does not match its size")
    sides = (height, width) if rotation in (90, 270) else (width, height)
    # The picture's size is checked before its pixels are decoded, because a
    # damaged file may give a size far larger than any screen.
    try:
        image = Image.open(io.BytesIO(block[_HEADER.size:_HEADER.size + (alpha_at or size)]))
        if image.format != "JPEG" or image.size != sides:
            raise NxwrightError("JPEG screen copy does not contain a %d by %d JPEG picture"
                                % sides)
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise NxwrightError("JPEG screen copy cannot be read: %s" % error) from None
    data = image.convert("RGB").tobytes()
    rgb = [data[place:place + 3] for place in range(0, len(data), 3)]
    count = width * height
    alphas = (decode_alphas(block[_HEADER.size + alpha_at:], count) if alpha_at
              else [OPAQUE] * count)
    return rgb, alphas


def is_variant_2_frame(frame: bytes) -> bool:
    """Returns whether `frame`, an animation's frame starting at its
    20-byte header, is in the TJC Editor's variant 2 of FORMAT_COMPRESSED.
    Such a frame is the variant's second header (the module's docstring),
    its colours, then its alpha section, if any. Some releases of the TJC
    Editor store the frames of X2 and X7 animations this way, in place of a
    JPEG picture."""
    return (len(frame) >= _COMPRESSED_PREFIX.size
            and _COMPRESSED_PREFIX.unpack_from(frame)[0::3] == (_VARIANT_2, _VARIANT_2_MARK))


def decode_variant_2_frame(frame: bytes) -> ScreenPixels:
    """Returns the pixels of `frame`, a frame of the TJC Editor's variant 2
    (is_variant_2_frame), in the order it stores them. Raises NxwrightError
    for a frame that is not of variant 2, that gives a side longer than 65535
    pixels, or that decode_screen_copy cannot decode."""
    if not is_variant_2_frame(frame):
        raise NxwrightError("not a frame of the compressed format's variant 2")
    _, width, height, _, size = _COMPRESSED_PREFIX.unpack_from(frame)
    if max(width, height) > 0xFFFF:
        raise NxwrightError("frame gives a side of %d pixels, longer than 65535"
                            % max(width, height))
    alpha_at = _SECOND_HEADER_SIZE + size if len(frame) > _SECOND_HEADER_SIZE + size else 0
    header = _HEADER.pack(bytes([ROTATION_MARKER_0]) + _MARK + bytes([FORMAT_COMPRESSED]), 0,
                          _HEADER.size, width, height, len(frame), alpha_at)
    return decode_screen_copy(header + frame, 0)


def _compressed_format_3_colours(block: bytes, count: int) -> list:
    """Returns the `count` colours of `block`, a FORMAT_RAW_WITH_HEADER screen
    copy in its compressed variant, from its colour blocks (the module's
    docstring). Raises NxwrightError when its second header or its blocks do
    not cover the picture exactly."""
    if len(block) < _HEADER.size + _COMPRESSED_PREFIX.size:
        raise NxwrightError("compressed format 3 screen copy ends inside its second header")
    _, index_at, *rest = _COMPRESSED_PREFIX.unpack_from(block, _HEADER.size)
    end = _HEADER.size + index_at
    start = _HEADER.size + _COMPRESSED_PREFIX.size
    if any(rest) or not start <= end <= len(block) or (end - start) % _FORMAT_3_BLOCK_SIZE:
        raise NxwrightError("compressed format 3 screen copy has a second header that does "
                            "not fit its blocks")
    colours = []
    for at in range(start, end, _FORMAT_3_BLOCK_SIZE):
        control, = _CONTROL.unpack_from(block, at)
        words = _EIGHT_WORDS.unpack_from(block, at + _CONTROL.size)
        if control & 15 == _FORMAT_3_SINGLES:
            colours += words
        else:
            for index, word in enumerate(words):
                colours += [word] * (control >> 4 * index & 15)
        if len(colours) > count:
            break
    if len(colours) != count:
        raise NxwrightError("screen copy colour blocks do not cover the picture exactly")
    return colours


def stored_order(width: int, height: int, rotation: int) -> list:
    """Returns, for each stored pixel in turn, its row-by-row index in the picture."""
    if rotation == 0:
        return list(range(width * height))
    if rotation == 180:
        return list(range(width * height - 1, -1, -1))
    if rotation == 90:
        return [y * width + x for x in range(width) for y in range(height - 1, -1, -1)]
    if rotation == 270:
        return [y * width + x for x in range(width - 1, -1, -1) for y in range(height)]
    raise NxwrightError("rotation %r is not one of %s" % (rotation, ROTATIONS))


def stored_pixels(image: Image.Image, kind: int) -> ScreenPixels:
    """Returns what a screen copy of format `kind` stores for `image`, an
    RGBA image.

    Colours keep the top bits of each channel, after the Editor's handling of
    alpha. It premultiplies each channel by alpha, rounding. The raw formats
    then add white for the transparent share. The compressed format divides
    back by alpha instead, truncating, so a partly transparent colour can lose
    precision; a fully transparent pixel's colour is 0.
    """
    # Each pixel as one number of its four bytes. Pictures hold few distinct
    # colours, so each is worked out once.
    pixels = struct.unpack("<%dI" % (image.width * image.height), image.tobytes())
    colour_of, alpha_of = {}, {}
    for pixel in set(pixels):
        colour_of[pixel], alpha_of[pixel] = _stored_pixel(pixel.to_bytes(4, "little"), kind)
    return ScreenPixels(image.width, image.height, list(map(colour_of.__getitem__, pixels)),
                        list(map(alpha_of.__getitem__, pixels)))


def _stored_pixel(pixel: bytes, kind: int) -> tuple:
    """Returns (RGB565 colour, alpha) that a screen copy of format `kind`
    stores for one pixel, its red, green, blue, and alpha bytes, as
    stored_pixels describes."""
    red, green, blue, alpha = pixel
    premultiplied = [(channel * alpha + 127) // 255 for channel in (red, green, blue)]
    if kind != FORMAT_COMPRESSED:
        channels = [channel + 255 - alpha for channel in premultiplied]
        alpha = 255
    elif alpha == 0:
        channels = [0, 0, 0]
    else:
        channels = [min(255, channel * 255 // alpha) for channel in premultiplied]
    return rgb565(*channels), alpha * OPAQUE // 255


def rgb565(red: int, green: int, blue: int) -> int:
    """Packs 8-bit channels into RGB565 by keeping each channel's top bits."""
    return ((red >> 3) << 11) | ((green >> 2) << 5) | (blue >> 3)


def matches_within_editor_rounding(decoded: ScreenPixels, image: Image.Image, kind: int) -> bool:
    """True when `decoded` matches what a screen copy of format `kind` stores for
    `image` as closely as the Editor's own screen copies do: same size and
    alphas, colours exact where the picture's pixel is opaque or fully transparent,
    and within one step per channel where it is partly transparent.
    (stored_pixels matches most of the Editor's partly transparent colours
    exactly, but not all: the rest differ by one step.)
    """
    expected = stored_pixels(image, kind)
    if (decoded.width, decoded.height, decoded.alphas) != (expected.width, expected.height,
                                                          expected.alphas):
        return False
    for colour, wanted, alpha in zip(decoded.colours, expected.colours,
                                     image.getchannel("A").tobytes()):
        if colour != wanted and (alpha in (0, 255) or not _within_one_step(colour, wanted)):
            return False
    return True


def jpeg_matches_within_its_loss(block: bytes, image: Image.Image, rotation: int) -> bool:
    """Returns whether `block`, a FORMAT_JPEG screen copy, shows the RGBA
    `image` when it is decoded in the pixel order of `rotation`. The block
    must decode in that order to a picture the size of the image. Over the
    image's opaque pixels, the decoded colours must then differ from the
    image's by at most _JPEG_MEAN_DIFFERENCE_MAX on average, so an image
    without opaque pixels matches at every rotation that gives its size."""
    try:
        decoded = decode_jpeg_screen_copy(block, rotation)
    except NxwrightError:
        return False
    if decoded.size != image.size:
        return False
    opaque = image.getchannel("A").point(lambda alpha: 255 if alpha == 255 else 0)
    if opaque.getbbox() is None:
        return True
    difference = ImageChops.difference(decoded.convert("RGB"), image.convert("RGB"))
    return sum(ImageStat.Stat(difference, opaque).mean) <= 3 * _JPEG_MEAN_DIFFERENCE_MAX


def _within_one_step(first: int, second: int) -> bool:
    """Returns whether two RGB565 colours differ by at most one step in each channel."""
    return all(abs((first >> shift & mask) - (second >> shift & mask)) <= 1
               for shift, mask in ((11, 31), (5, 63), (0, 31)))


def encode_screen_copy(pixels: ScreenPixels, kind: int, rotation: int) -> bytes:
    """Encodes `pixels` as a screen copy of format `kind`, in the pixel order of
    `rotation`. FORMAT_RAW_WITH_HEADER always uses the 0-degree order, and uses
    its compressed variant when that is smaller.

    Raises NxwrightError for a 1-by-1 picture in FORMAT_COMPRESSED. The Nextion
    Editor stores such a picture raw, then warns about it each time the project
    opens.
    """
    count = pixels.width * pixels.height
    if max(pixels.width, pixels.height) > 0xFFFF:
        raise NxwrightError("a picture side longer than 65535 pixels cannot be stored")
    if len(pixels.colours) != count or len(pixels.alphas) != count:
        raise NxwrightError("picture data does not match its size")
    if kind not in _FORMATS:
        raise NxwrightError("screen copy format %r is not supported" % kind)
    if kind == FORMAT_RAW_WITH_HEADER:
        rotation = 0     # this format ignores the screen rotation
    order = stored_order(pixels.width, pixels.height, rotation)
    colours = list(map(pixels.colours.__getitem__, order))
    alpha_at = 0
    if kind == FORMAT_COMPRESSED:
        if count < 2:
            raise NxwrightError("a 1-by-1 picture cannot be stored in the compressed format")
        sides = (pixels.height, pixels.width) if rotation in (90, 270) else (pixels.width, pixels.height)
        body = _COMPRESSED_PREFIX.pack(1, *sides, 0, 0) + _encode_colours(colours)
        alphas = list(map(pixels.alphas.__getitem__, order))
        # OPAQUE is the highest alpha: below it, some pixel is not opaque.
        if min(alphas) < OPAQUE:
            alpha_at = len(body)
            body += encode_alphas(alphas)
    else:
        second_header = bytes(_SECOND_HEADER_SIZE) if kind == FORMAT_RAW_WITH_HEADER else b""
        body = second_header + struct.pack("<%dH" % count, *colours)
        if kind == FORMAT_RAW_WITH_HEADER and count:
            compressed = _compressed_format_3_body(colours, pixels.width)
            if len(compressed) < len(body):
                body = compressed
    marker = ROTATION_MARKER_0 + (0 if kind == FORMAT_RAW_WITH_HEADER else rotation // 90)
    header = _HEADER.pack(bytes([marker]) + _MARK + bytes([kind]), 0, _HEADER.size,
                          pixels.width, pixels.height, len(body), alpha_at)
    return header + body


def _compressed_format_3_body(colours: list, width: int) -> bytes:
    """Returns what follows the header of a FORMAT_RAW_WITH_HEADER screen copy
    in its compressed variant, for `colours` in rows of `width` pixels."""
    blocks, row_places, row_counts = bytearray(), [], []
    for start in range(0, len(colours), width):
        row_places.append(_SECOND_HEADER_SIZE + len(blocks))
        counts = bytearray()
        for control, words, covered in _format_3_row_blocks(colours[start:start + width]):
            blocks += _CONTROL.pack(control) + _EIGHT_WORDS.pack(*words)
            counts.append(covered)
        row_counts.append(bytes(counts))
    index_at = _SECOND_HEADER_SIZE + len(blocks)
    counts_at = index_at + _ROW_INDEX_ENTRY.size * len(row_places)
    index = bytearray()
    for place, counts in zip(row_places, row_counts):
        index += _ROW_INDEX_ENTRY.pack(place, counts_at)
        counts_at += len(counts)
    return (_COMPRESSED_PREFIX.pack(1, index_at, 0, 0, 0) + bytes(blocks) + bytes(index)
            + b"".join(row_counts))


def _format_3_row_blocks(row: list):
    """Yields (control word, 8 words, pixels covered) for each colour block of
    `row`, in the compressed variant of FORMAT_RAW_WITH_HEADER. These are the
    blocks the Nextion Editor makes.

    The row is cut into runs, each a stretch of pixels of one colour, no longer
    than the matching field of the control word can count. Each block covers the
    next 8 runs. A row's last block may cover fewer, and its unused words are 0.
    A block whose 8 runs are all single pixels is written as a block of single
    pixels.
    """
    at = 0
    while at < len(row):
        runs, end = [], at
        while end < len(row) and len(runs) < 8:
            longest = _FORMAT_3_RUN_MAX - 1 if not runs else _FORMAT_3_RUN_MAX
            length = 1
            while end + length < len(row) and length < longest and row[end + length] == row[end]:
                length += 1
            runs.append((row[end], length))
            end += length
        if end - at == 8 and len(runs) == 8:
            yield _FORMAT_3_SINGLES_CONTROL, row[at:end], 8
        else:
            control = 0
            for field, (_, length) in enumerate(runs):
                control |= length << 4 * field
            words = [value for value, _ in runs] + [0] * (8 - len(runs))
            yield control, words, end - at
        at = end


class _CompressedReader:
    """Reads the colour blocks and alpha section of one compressed screen copy."""

    def __init__(self, block: bytes, width: int, height: int, alpha_at: int, rotation: int):
        self._block = block
        self._count = width * height
        self._end = _HEADER.size + alpha_at if alpha_at else len(block)
        if self._end > len(block):
            raise NxwrightError("screen copy alpha section starts past its end")
        sides = (height, width) if rotation in (90, 270) else (width, height)
        second = self._unpack(_COMPRESSED_PREFIX, _HEADER.size)
        self._pos = _HEADER.size + _COMPRESSED_PREFIX.size
        self._variant_2 = second[0] == _VARIANT_2
        if self._variant_2:
            fits = second[1:4] == (*sides, _VARIANT_2_MARK) and self._pos + second[4] == self._end
        else:
            fits = second == (1, *sides, 0, 0)
        if not fits:
            raise NxwrightError("compressed screen copy has a second header that does not fit "
                                "a %d degree rotation" % rotation)
        self._has_alpha = bool(alpha_at)

    def read(self) -> tuple:
        """Returns (colours, alphas), both in stored order."""
        colours = self._read_variant_2_colours() if self._variant_2 else self._read_colours()
        alphas = self._read_alphas() if self._has_alpha else [OPAQUE] * self._count
        return colours, alphas

    def _read_colours(self) -> list:
        colours = []
        while len(colours) < self._count:
            control, = self._unpack(_CONTROL, self._pos)
            self._pos += 4
            kind = control & 15
            if kind == 0:
                raise NxwrightError("screen copy has a colour block of unknown kind 0")
            # A corrupt count must fail here, before it builds a huge list.
            if kind in (_LITERALS, _LONG_RUN) and len(colours) + (control >> 4) > self._count:
                raise NxwrightError("screen copy colour block runs past the last pixel")
            if kind == _LITERALS:
                count = control >> 4
                colours += self._unpack(struct.Struct("<%dH" % count), self._pos)
                self._pos += 2 * count
            else:
                words = self._unpack(_EIGHT_WORDS, self._pos)
                self._pos += 16
                if kind == _LONG_RUN:
                    colours += [words[0]] * (control >> 4)
                else:
                    for index, word in enumerate(words):
                        colours += [word] * (control >> 4 * index & 15)
        if len(colours) != self._count or self._pos != self._end:
            raise NxwrightError("screen copy colour blocks do not cover the picture exactly")
        return colours

    def _read_variant_2_colours(self) -> list:
        """Returns the colours of a variant 2 screen copy (the module's
        docstring), in stored order."""
        colours, palette, bits, bank = [], (), 0, 0
        while self._pos < self._end:
            byte, = self._unpack(_BYTE, self._pos)
            kind, low = byte >> bits, byte & ((1 << bits) - 1)
            if kind == 0:
                count, = self._unpack(_BYTE, self._pos + 1)
                if count == 0:
                    _, size, bits = self._unpack(_VARIANT_2_SEGMENT, self._pos)
                    if not 0 < bits < 8:
                        raise NxwrightError("screen copy segment has %d bits of index" % bits)
                    self._pos += _VARIANT_2_SEGMENT.size
                    palette = self._unpack(struct.Struct("<%dH" % size), self._pos)
                    self._pos += 2 * size
                    bank = 0
                    continue
                self._pos += 2
            elif kind == 0xFF >> bits:
                bank, count = low << bits, 0
                self._pos += 1
            else:
                count = kind
                self._pos += 1
            if count:
                if not bank + low < len(palette):
                    raise NxwrightError("screen copy refers to a colour its segment does not "
                                        "have")
                if len(colours) + count > self._count:
                    raise NxwrightError("screen copy colour bytes run past the last pixel")
                colours += [palette[bank + low]] * count
        if len(colours) != self._count:
            raise NxwrightError("screen copy colour bytes do not cover the picture exactly")
        return colours

    def _read_alphas(self) -> list:
        alphas = decode_alphas(self._block[self._pos:], self._count)
        self._pos = len(self._block)
        return alphas

    def _unpack(self, layout: struct.Struct, pos: int) -> tuple:
        if pos + layout.size > self._end:
            raise NxwrightError("screen copy block runs past the end of its section")
        return layout.unpack_from(self._block, pos)


def _runs(values: list) -> deque:
    """Returns [value, count] pairs for each stretch of equal values."""
    return deque([value, len(list(stretch))] for value, stretch in groupby(values))


def _encode_colours(colours: list) -> bytes:
    """Encodes colours, already in stored order, as colour blocks.

    Long stretches of one colour become long runs; stretches where colours
    repeat become short-run blocks; the rest become literal blocks.
    """
    out = bytearray()
    literals = []
    pending = _runs(colours)
    while pending:
        value, count = pending[0]
        if count >= _LONG_RUN_MIN:
            out += _flush_literals(literals)
            long_count = count - count % 8
            out += struct.pack("<I8H", long_count << 4 | _LONG_RUN, *[value] * 8)
            pending[0][1] -= long_count
            if not pending[0][1]:
                pending.popleft()
            continue
        chunks = _short_run_chunks(pending)
        if sum(length for _, length in chunks) > _SHORT_BLOCK_MIN_PIXELS:
            out += _flush_literals(literals)
            out += _short_run_block(chunks)
            _consume(pending, sum(length for _, length in chunks))
        else:
            literals.append(value)
            _consume(pending, 1)
    out += _flush_literals(literals)
    return bytes(out)


def _short_run_chunks(pending: deque) -> list:
    """Returns up to 8 (value, length) chunks from the front of `pending`, each
    at most _SHORT_RUN_MAX long, stopping before a run long enough for a
    long-run block. When the chunks stop before a long run, they are split
    until there are 8 of them (_split_into_eight)."""
    chunks = []
    for value, count in pending:
        if chunks and count >= _LONG_RUN_MIN:
            return _split_into_eight(chunks)
        while count and len(chunks) < 8:
            length = min(count, _SHORT_RUN_MAX)
            chunks.append((value, length))
            count -= length
        if len(chunks) == 8:
            break
    return chunks


def _split_into_eight(chunks: list) -> list:
    """Returns `chunks`, with the longest chunk split in two again and again
    until there are 8 chunks, or until every chunk is 1 pixel long. At least
    one real screen stops drawing a picture at a short-run block that leaves
    words unused, when that block is not the last. The module's docstring
    gives the details."""
    chunks = list(chunks)
    while len(chunks) < 8:
        longest = max(range(len(chunks)), key=lambda index: chunks[index][1])
        value, length = chunks[longest]
        if length < 2:
            break
        chunks[longest:longest + 1] = [(value, length - 1), (value, 1)]
    return chunks


def _short_run_block(chunks: list) -> bytes:
    """Returns one short-run colour block for up to 8 (value, length) chunks."""
    control = 0
    for index, (_, length) in enumerate(chunks):
        control |= length << 4 * index
    words = [value for value, _ in chunks] + [0] * (8 - len(chunks))
    return struct.pack("<I8H", control, *words)


def _consume(pending: deque, count: int):
    """Removes `count` pixels from the front of the run list `pending`."""
    while count:
        taken = min(count, pending[0][1])
        pending[0][1] -= taken
        count -= taken
        if not pending[0][1]:
            pending.popleft()


def _flush_literals(literals: list) -> bytes:
    """Returns a literal block for `literals` (empty if none) and clears it."""
    if not literals:
        return b""
    block = struct.pack("<I%dH" % len(literals), len(literals) << 4 | _LITERALS, *literals)
    literals.clear()
    return block


def decode_alphas(section: bytes, count: int) -> list:
    """Decodes an alpha section (encode_alphas) of `count` pixels into their
    7-bit alphas, in stored order. Raises NxwrightError unless the section
    covers them exactly. PictureBox codes a .xi file's alpha alike
    (media_files.py)."""
    alphas, at = [], 0
    while len(alphas) < count and at < len(section):
        value = section[at]
        if value & 0x80:
            alphas.append(value & OPAQUE)
            at += 1
        elif at + 1 < len(section):
            alphas += [value] * section[at + 1]
            at += 2
        else:
            break
    if len(alphas) != count or at != len(section):
        raise NxwrightError("screen copy alpha section does not cover the picture exactly")
    return alphas


def encode_alphas(alphas: list) -> bytes:
    """Encodes 7-bit alphas, already in stored order, as the alpha section."""
    out = bytearray()
    for value, count in _runs(alphas):
        while count:
            if count == 1:
                out.append(0x80 | value)
                count = 0
            else:
                taken = min(count, _ALPHA_COUNT_MAX)
                out += bytes([value, taken])
                count -= taken
    return bytes(out)
