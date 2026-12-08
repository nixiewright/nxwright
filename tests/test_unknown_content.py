"""The finder of the things in a project that nxwright does not know, and how it
sorts each: kept exactly, written otherwise, may be lost, or cannot be kept
(source/unknown_content.py)."""
from pathlib import Path
from types import SimpleNamespace
import unittest

from nxwright.project.device_settings import DeviceSettings, manifest_header
from nxwright.project.device_settings import TextCodec
from nxwright.project.page_block import Attribute, Event, Marker, PageObject
from nxwright.project.resources import ImageSource, encode_image_source, parse_manifest
from nxwright.project.screen_models import TJC, model_named
from nxwright.source.unknown_content import (CANNOT_BE_KEPT, KEPT, MAY_BE_LOST,
                                             WRITTEN_OTHERWISE, UnknownContent, checked,
                                             unknown_in_blocks, unknown_in_manifest_entries,
                                             unknown_in_manifest_header,
                                             unknown_in_pages, unknown_in_picture_headers)
from tests.test_container import manifest

# A manifest header as the build writes it, for a model nxwright knows.
HEADER = manifest_header(DeviceSettings(model_named("NX4832T035"), 0, "iso-8859-1"))
# What each release of the Nextion Editor from 1.60.1 to 1.68.2 writes: the
# second and third numbers of its version, in bytes 9 and 36 of the manifest
# header and in bytes 41 and 42 of a page's header, then byte 65 of the
# manifest header.
RELEASE_FORMS = ((60, 1, 0), (60, 2, 0), (61, 1, 0), (61, 2, 0), (63, 1, 0), (63, 2, 0),
                 (63, 3, 0), (65, 0, 0), (65, 1, 0), (67, 1, 2), (68, 1, 2), (68, 2, 3))
# The same for each release of the TJC Editor from 1.60.2 to 1.68.2, as
# seen in a project for TJC4832T035 that each release saved, with a page it
# wrote. The TJC Editor writes the encoding's number in byte 43 of a page's
# header from 1.68.1 on, one release earlier than the Nextion Editor.
TJC_RELEASE_FORMS = ((60, 2, 0), (61, 7, 0), (63, 1, 0), (64, 1, 0), (65, 5, 2), (66, 1, 2),
                     (66, 2, 2), (66, 3, 2), (67, 1, 2), (67, 2, 2), (67, 6, 2), (68, 1, 3),
                     (68, 2, 3))
TJC_HEADER = manifest_header(DeviceSettings(model_named("TJC4832T035"), 0, "iso-8859-1"))


def with_bytes(header: bytes, **places) -> bytes:
    """Returns `header` with each byte given as b<place>=value changed."""
    changed = bytearray(header)
    for name, value in places.items():
        changed[int(name[1:])] = value
    return bytes(changed)


def sorts(found: list) -> list:
    """Returns (where, sort) of each UnknownContent of `found`."""
    return [(each.where, each.sort) for each in found]


class BlocksTest(unittest.TestCase):

    def test_a_block_of_another_kind_may_be_lost(self):
        blocks = {"main.HMI": b"", "Program.s": b"", "0.pa": b"", "comcode.sn": b"",
                  "0.is": b"", "0.gmovs": b"", "2.xb": b"?"}
        self.assertEqual(sorts(unknown_in_blocks(blocks)), [("block 2.xb", MAY_BE_LOST)])


class CheckedTest(unittest.TestCase):

    def test_content_written_otherwise_is_a_warning_and_no_question(self):
        found = [UnknownContent("a page header form nxwright has not seen",
                                "block 0.pa, page header bytes 40 to 43", b"", WRITTEN_OTHERWISE)]
        notes = checked(Path("demo.HMI"), found, continue_with_unknown=False)
        self.assertIn("a page header form nxwright has not seen (block 0.pa, page header bytes 40 "
                      "to 43), which the next build writes as nxwright knows it", notes)


class ManifestTest(unittest.TestCase):

    def test_an_entry_of_another_kind_may_be_lost(self):
        listed = parse_manifest(manifest("0.pa", "0.xx", "0.i"))
        self.assertEqual(sorts(unknown_in_manifest_entries(listed)),
                         [("manifest entry 1", MAY_BE_LOST)])

    def test_the_form_of_each_release_from_1_60_1_is_known(self):
        self.assertEqual(unknown_in_manifest_header(HEADER), [])
        for second, third, byte_65 in RELEASE_FORMS:
            with self.subTest(release="1.%d.%d" % (second, third)):
                header = with_bytes(HEADER, b9=second, b36=third, b65=byte_65)
                self.assertEqual(unknown_in_manifest_header(header), [])

    def test_the_form_of_each_tjc_release_from_1_60_2_is_known(self):
        self.assertEqual(unknown_in_manifest_header(TJC_HEADER), [])
        for second, third, byte_65 in TJC_RELEASE_FORMS:
            with self.subTest(release="1.%d.%d" % (second, third)):
                header = with_bytes(TJC_HEADER, b9=second, b36=third, b65=byte_65)
                self.assertEqual(unknown_in_manifest_header(header), [])

    def test_a_tjc_version_before_1_60_2_may_be_lost(self):
        self.assertEqual(sorts(unknown_in_manifest_header(with_bytes(TJC_HEADER, b9=60, b36=1))),
                         [("manifest header, byte 9", MAY_BE_LOST),
                          ("manifest header, byte 36", MAY_BE_LOST)])

    def test_a_version_between_two_releases_is_known_too(self):
        # No release has this version. A release that can no longer be
        # downloaded may have a version like it, between two others.
        header = with_bytes(HEADER, b9=62, b36=4, b65=0)
        self.assertEqual(unknown_in_manifest_header(header), [])

    def test_a_version_outside_those_releases_may_be_lost(self):
        # A newer version: only the bytes that differ from the build's.
        self.assertEqual(sorts(unknown_in_manifest_header(with_bytes(HEADER, b36=3))),
                         [("manifest header, byte 36", MAY_BE_LOST)])
        self.assertEqual(sorts(unknown_in_manifest_header(with_bytes(HEADER, b9=69, b36=1))),
                         [("manifest header, byte 9", MAY_BE_LOST),
                          ("manifest header, byte 36", MAY_BE_LOST)])
        # 1.60.0, before the oldest release checked.
        self.assertEqual(sorts(unknown_in_manifest_header(with_bytes(HEADER, b9=60, b36=0))),
                         [("manifest header, byte 9", MAY_BE_LOST),
                          ("manifest header, byte 36", MAY_BE_LOST)])

    def test_a_constant_byte_of_another_value_may_be_lost(self):
        self.assertEqual(sorts(unknown_in_manifest_header(with_bytes(HEADER, b14=0x50))),
                         [("manifest header, byte 14", MAY_BE_LOST)])
        # Byte 65 was seen as 0, 2, and 3.
        self.assertEqual(sorts(unknown_in_manifest_header(with_bytes(HEADER, b65=1))),
                         [("manifest header, byte 65", MAY_BE_LOST)])
        self.assertEqual(sorts(unknown_in_manifest_header(with_bytes(HEADER, b70=1))),
                         [("manifest header, byte 70", MAY_BE_LOST)])
        # An older release's version does not excuse another byte.
        older = with_bytes(HEADER, b9=61, b36=2, b65=0, b14=0x50)
        self.assertEqual(sorts(unknown_in_manifest_header(older)),
                         [("manifest header, byte 14", MAY_BE_LOST)])

    def test_an_unknown_model_may_be_lost(self):
        header = with_bytes(HEADER, b16=0xEE, b17=0xEE)
        self.assertEqual(sorts(unknown_in_manifest_header(header)),
                         [("manifest header, bytes 16 to 19", MAY_BE_LOST)])

    def test_an_unknown_encoding_is_kept_exactly(self):
        # It was sorted cannot be kept before. Now it is kept as its number,
        # and its texts read byte by byte.
        self.assertEqual(sorts(unknown_in_manifest_header(with_bytes(HEADER, b13=0xEE))),
                         [("manifest header, byte 13", KEPT)])

    def test_an_unknown_encoding_of_an_unknown_model_may_be_lost(self):
        # app.toml then gets no device settings to keep its number in.
        found = unknown_in_manifest_header(with_bytes(HEADER, b13=0xEE, b16=0xEE, b17=0xEE))
        self.assertEqual(sorts(found), [("manifest header, byte 13", MAY_BE_LOST),
                                        ("manifest header, bytes 16 to 19", MAY_BE_LOST)])
        self.assertIn("encoding = 238", found[0].what)

    def test_a_header_of_another_size_may_be_lost(self):
        # Cannot be kept before: as for an unknown model, app.toml gets no
        # screen settings.
        self.assertEqual(sorts(unknown_in_manifest_header(HEADER + bytes(4))),
                         [("manifest header", MAY_BE_LOST)])


class PictureHeadersTest(unittest.TestCase):

    def test_a_header_other_than_the_build_s_may_be_lost(self):
        block = encode_image_source(ImageSource(8, 4, b"\x89PNG data", ".png"))
        self.assertEqual(unknown_in_picture_headers({"0.is": block}), [])
        changed = block[:1] + b"\x0b" + block[2:]
        self.assertEqual(sorts(unknown_in_picture_headers({"0.is": changed})),
                         [("block 0.is", MAY_BE_LOST)])

    def test_a_picture_nxwright_does_not_decode_is_kept_exactly(self):
        # With the project's screen copy of it, which the build uses as it is.
        block = encode_image_source(ImageSource(8, 4, b"II*\0 data", ".tif"))
        self.assertEqual(sorts(unknown_in_picture_headers({"0.is": block})),
                         [("block 0.is", KEPT)])
        # Its record gets the checks of any picture's.
        block = encode_image_source(ImageSource(8, 4, b"II*\0 data", ".TIF"))
        self.assertEqual(sorts(unknown_in_picture_headers({"0.is": block})),
                         [("block 0.is", KEPT), ("block 0.is", WRITTEN_OTHERWISE)])

    def test_a_suffix_in_capitals_is_written_otherwise(self):
        block = encode_image_source(ImageSource(8, 4, b"\x89PNG data", ".PNG"))
        self.assertEqual(sorts(unknown_in_picture_headers({"0.is": block})),
                         [("block 0.is", WRITTEN_OTHERWISE)])


# A page header's bytes 16 to 23 and 40 to 55, as the Nextion Editor 1.68.2
# writes them for an ordinary page of a project in iso-8859-1.
HEADER_16 = bytes.fromhex("00000000004f2100")
HEADER_40 = bytes.fromhex("01440203") + bytes(12)


def page(*objects, header_16: bytes = HEADER_16, header_40: bytes = HEADER_40) -> SimpleNamespace:
    """Returns a stand-in page holding `objects`, each a list of
    (name, bytes) attributes, its header's bytes 16 to 23 `header_16` and 40
    to 55 `header_40`. Each object gets the id and objname that every real
    object has, after its type, when it does not give them, and the page
    takes its object 0's name."""
    filled = []
    for index, attributes in enumerate(objects):
        given = dict(attributes)
        first = [("id", given.get("id", bytes([index]))),
                 ("objname", given.get("objname", b"o%d" % index))]
        filled.append(attributes[:1] + first
                      + [item for item in attributes[1:] if item[0] not in ("id", "objname")])
    first = dict(filled[0])["objname"] if filled else b"page0"
    return SimpleNamespace(name=first.decode("latin-1"), unknown_16=header_16,
                           unknown_40=header_40, objects=[
        PageObject([Marker(b"att-%d" % len(attributes))]
                   + [Attribute(name, value) for name, value in attributes])
        for attributes in filled])


class PagesTest(unittest.TestCase):

    def test_known_types_and_attributes_are_not_found(self):
        text = [("type", bytes([116])), ("id", b"\1"), ("objname", b"t0"), ("aph", b"\x7f")]
        self.assertEqual(unknown_in_pages({"block 0.pa": page(text)}), [])

    def test_the_header_form_of_each_release_from_1_60_1_is_known(self):
        # A page keeps the form of the release that last wrote it. Only the
        # current release, the last of the list, writes the encoding's
        # number in byte 43. The form of 1.68.1 was seen in 32 pages of a
        # project for an NSPanel screen.
        for second, third, _ in RELEASE_FORMS[:-1]:
            with self.subTest(release="1.%d.%d" % (second, third)):
                header_40 = bytes([1, second, third, 0]) + bytes(12)
                self.assertEqual(unknown_in_pages({"block 0.pa": page(header_40=header_40)}), [])
        for encoding in (3, 24):
            with self.subTest(encoding=encoding):
                header_40 = bytes([1, 68, 2, encoding]) + bytes(12)
                self.assertEqual(unknown_in_pages({"block 0.pa": page(header_40=header_40)}), [])

    def test_the_header_form_of_each_tjc_release_is_known(self):
        tjc_page = dict(header_16=bytes.fromhex("0000000000552100"))
        for second, third, _ in TJC_RELEASE_FORMS:
            ending = 2 if (second, third) >= (68, 1) else 0
            with self.subTest(release="1.%d.%d" % (second, third)):
                header_40 = bytes([1, second, third, ending]) + bytes(12)
                self.assertEqual(unknown_in_pages({"block 0.pa": page(header_40=header_40,
                                                                      **tjc_page)},
                                                  brand=TJC), [])
        # The Nextion Editor 1.68.1 still ends its form with 0.
        header_40 = bytes.fromhex("01440102") + bytes(12)
        self.assertEqual(sorts(unknown_in_pages({"block 0.pa": page(header_40=header_40)})),
                         [("block 0.pa, page header bytes 40 to 43", WRITTEN_OTHERWISE)])

    def test_a_header_form_not_seen_is_written_otherwise(self):
        # The build writes the current form, as the Nextion Editor does. The
        # four forms tested are one of a newer version, one of a version
        # before 1.60.1, one of an older version with a number in byte 43,
        # and one whose byte 40 is not 1.
        for start in ("01450100", "013c0000", "013d0203", "02440203"):
            with self.subTest(form=start):
                header_40 = bytes.fromhex(start) + bytes(12)
                self.assertEqual(
                    sorts(unknown_in_pages({"block 0.pa": page(header_40=header_40)})),
                    [("block 0.pa, page header bytes 40 to 43", WRITTEN_OTHERWISE)])

    def test_header_bytes_past_43_other_than_zero_may_be_lost(self):
        header_40 = bytes.fromhex("01440203") + bytes(11) + b"\1"
        self.assertEqual(sorts(unknown_in_pages({"block 0.pa": page(header_40=header_40)})),
                         [("block 0.pa, page header bytes 44 to 55", MAY_BE_LOST)])

    def test_a_header_value_not_seen_is_kept_in_its_own_field(self):
        for header_16, place in (("00000000024f2100", "byte 20"),
                                 ("00000000004f2200", "bytes 21 and 22"),
                                 ("00000000004f2105", "byte 23")):
            with self.subTest(header_16=header_16):
                found = unknown_in_pages({"block 0.pa": page(header_16=bytes.fromhex(header_16))})
                self.assertEqual(sorts(found), [("block 0.pa, page header " + place, KEPT)])

    def test_what_the_page_files_do_not_keep_as_it_is(self):
        # Each case the page files do not keep as it is, and its sort.
        text, codec = ("type", bytes([116])), TextCodec("utf-8")
        cases = {
            "an object's records out of their usual order":
                (lambda items: items.insert(1, Event("down", [])), WRITTEN_OTHERWISE),
            "a record of a kind the page files do not keep":
                (lambda items: items.append(Marker(b"other")), MAY_BE_LOST),
            "an attribute given twice, of which the source folder keeps the last":
                (lambda items: items.append(Attribute("x", b"\0\0")), MAY_BE_LOST),
            "an attribute named like a key of the page file":
                (lambda items: items.append(Attribute("events", b"\5")), KEPT),
            "a text not valid in the project's encoding":
                (lambda items: items.append(Attribute("txt", b"\xff")), KEPT),
            "an event whose code a .nx file cannot contain, kept as its lines":
                (lambda items: items.append(Event("down", [b"a\x01"])), KEPT),
        }
        for what, (change, sort) in cases.items():
            with self.subTest(what):
                found = page([text, ("x", b"\0\0")])
                change(found.objects[0].items)
                found.objects[0].items[0] = Marker(b"att-%d" % sum(
                    isinstance(item, Attribute) for item in found.objects[0].items))
                listed = unknown_in_pages({"block 0.pa": found}, encoding_code=24)
                self.assertIn((what, sort), [(each.what, each.sort) for each in listed])
        unread = page([text])
        del unread.objects[0].items[2]
        self.assertEqual([each.sort for each in unknown_in_pages({"block 0.pa": unread})],
                         [CANNOT_BE_KEPT])
        named = page([text])
        named.name = "other"
        self.assertEqual(sorts(unknown_in_pages({"block 0.pa": named})),
                         [("block 0.pa, object 0, objname", WRITTEN_OTHERWISE)])

    def test_an_unknown_type_is_kept_exactly(self):
        found = unknown_in_pages({"block 0.pa": page([("type", bytes([200])), ("id", b"\1")])})
        self.assertEqual(sorts(found), [("block 0.pa, object 0", KEPT)])

    def test_an_unknown_attribute_is_kept_exactly(self):
        # As its stored bytes, in the page file's raw form.
        found = unknown_in_pages({"block 0.pa": page([("type", bytes([116])), ("newattr", b"\1")])})
        self.assertEqual(sorts(found), [("block 0.pa, object 0, attribute newattr", KEPT)])
        self.assertIn("does not know", found[0].what)

    def test_a_picture_attribute_s_bytes_keep_its_id(self):
        # A text's pic in 1 byte, where nxwright knows 2: its bytes give the
        # picture's ID, not its name.
        found = unknown_in_pages({"block 0.pa": page([("type", bytes([116])), ("pic", b"\1")])})
        self.assertEqual(sorts(found), [("block 0.pa, object 0, attribute pic", KEPT)])
        self.assertIn("give a resource's ID", found[0].what)

    def test_a_known_attribute_at_another_width_is_kept_exactly(self):
        found = unknown_in_pages({"block 0.pa": page([("type", bytes([116])), ("aph", b"\x7f\0")])})
        self.assertEqual(sorts(found), [("block 0.pa, object 0, attribute aph", KEPT)])
        self.assertIn("2 bytes, where nxwright knows 1", found[0].what)


if __name__ == "__main__":
    unittest.main()
