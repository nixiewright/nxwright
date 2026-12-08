# The Nextion Editor's project file

What is known about the project file (`.HMI`) of the Nextion Editor, the vendor's Windows program for designing Nextion screens. The vendor does not document it. The facts here were checked against Nextion Editor 1.68.2.

The TJC Editor, TJC's editor for its own screens, writes project files of the same form, apart from its own brand letter and its version. The facts about the TJC Editor were checked against its release 1.68.3, and the bytes that give its version were also checked against its releases from 1.60.2 to 1.68.2.

The full byte-by-byte layouts are in the modules that read and write each part, so that the code and its description cannot drift apart. This page explains how the parts fit together.

The [community format notes by vladtsvetkov880-hub](https://github.com/vladtsvetkov880-hub/nextion-hmi-format) (MIT license) were the starting point for the container and the checksum. nxwright does not copy or call that project's code.

## The container

A project file is a container of named **blocks**. A **directory** at the start of the file lists each block's name, its position in the file, its size, and flags. `nxwright/project/container.py` describes the layout.

- **Saving appends.** When the Nextion Editor saves, it does not overwrite a changed block. It writes the new copy at the end of the file, adds an entry for it at the end of the directory, and marks the old entry **stale** by setting bit 0 of its flags and setting the first byte of its name to zero. Only the **live** blocks, the ones not stale, make up the project. A file that has been saved often is therefore much bigger than its content.
- **Order matters.** The directory is kept in the order of the blocks in the file, and the last block ends at the end of the file. The Nextion Editor relies on that order to find free space. If a file's directory is out of order, the Nextion Editor still opens the file, but its next save may write over one of the blocks.
- **A checksum follows the directory.** The Nextion Editor also writes an exact copy of the directory and its checksum further into the file.
- **The reserved area.** The space between the directory and the first block is reserved, mostly zeros. Besides the directory's copy, at 0x80000, a new project contains four `ff` bytes at 0x380000, and the text `ver21234` at 0x6ffff8. Its blocks start at 0x700000. That layout is the same for every screen model. `nxwright/project/new_project.py` writes it.

## Blocks

| Block | What it is | Module |
| --- | --- | --- |
| `main.HMI` | The **manifest**: the list of the project's pages, pictures, fonts, animations, videos, and sounds. | `resources.py` |
| `Program.s` | The program code that runs once at power-on: global `int` declarations, settings such as the baud rate, and the first page. Plain text with Windows line endings, no header, no checksum. | |
| `comcode.sn` | The project's **macros**, if it has any, run with `call <name>` (see Macros, below). Plain text in UTF-8, whatever the project's encoding. The manifest does not list it. | `macros_source.py` |
| `N.pa` | A page and its components. | `page_block.py`, `page_text.py` |
| `N.is` | A picture's file, as the Nextion Editor shows it. | `resources.py` |
| `N.i` | The same picture as compiled into the screen: its **screen copy**. | `screen_copy.py` |
| `N.ib` | A resized picture's **source**: the file it had before (see Pictures, below). The manifest does not list it. | `resources.py` |
| `N.zi` | A font, as the Nextion Editor's font generator made it. | `zi_font.py` |
| `N.gmovs` | An animation, as GmovMaker, the Nextion Editor's animation tool, wrote it. | `resources.py` |
| `N.gmov` | The same animation, converted by the Nextion Editor into the form the screen shows. | `resources.py` |
| `N.v` | A video, as VideoBox, the Nextion Editor's video tool, wrote it. | `resources.py` |
| `N.wav` | A sound, as the Nextion Editor's Audio panel wrote it. | `resources.py` |

### IDs

Code and attributes refer to pages, pictures, fonts, animations, videos, and sounds by number: `page 2`, `pic=5`, `font=3`, `vid=1`. That number, the **ID**, is the resource's position among the manifest's entries of its kind. The manifest lists its entries in this order: the pictures, the fonts, the animations, the videos, the sounds, then the pages.

- A component's `vid` is the ID of an animation in an animation component (gmov), of a video in a video component, and of a sound in an audio component.
- The blocks of these resources are named with a number: `0.pa`, `1.pa`, and so on for pages. In a new project, that number is the resource's ID. In projects edited over time, the numbers seen no longer matched the IDs: in one, page 0 was stored in block `23.pa`. The ID always comes from the manifest, which lists the blocks of each kind in ID order.

### Pages

A page block is a header, a table of objects, then the objects. Object 0 is the page itself. The others are its **components**: text fields, buttons, variables, timers, and so on. Each object's name is its `objname` attribute.

- The Nextion Editor 1.68.2 refuses a component's name if it is longer than 14 bytes, starts with a digit or a space, is already used on the page, or contains any of `" % & ' * + , - . / = [ \ ]`.
- The Nextion Editor accepts other punctuation, such as `(`, `)`, or `:`, and a space inside the name, as in `b 0`. Code cannot refer to a component named this way, but the component's events still run.
- A page's name may have a space or punctuation too, as in `p 0` or `p(0)`, but not `"`, `/`, or `\`.

An object is a run of **records**:

- a record of 16 bytes or more is an **attribute**: a name, then a value, such as `w` (the width) or `txt`;
- a shorter record is a **marker**, such as `att-39`, which gives the component's class, or `codesdown-3`, which means the next three records are the lines of the component's Touch Press event.

The **events** contain the screen's own script, line by line: `load` (Preinitialize), `loadend` (Postinitialize), `down` (Touch Press), `up` (Touch Release), `unload` (Page Exit), `timer` (a timer's tick), and `slide` (a slider moving). An event can exist with no code.

Some attributes have a different width on different component types: `val` takes 4 bytes on some, and 1 or 2 on others. `page_text.py` lists the widths found.

The page header:

- **Byte 23 marks the Nextion Editor's system pages**, the stock keyboards it adds for a component's `key`. Its value is the same number as the `key`: 1 for the full qwerty keyboard (keybdA), 2 for the numeric keyboard (keybdB), 3 for the speed dial (keybdC), 4 for Chinese input (keybdAP), and 0 for any other page. The Nextion Editor shows system pages with their own icon, and can reset one to its stock version. A project may change them.
- **Byte 20 is 1 while the page is locked.** The Nextion Editor will not let a locked page be changed until it is unlocked, and it adds its keyboards locked.
  - A lock may have a password. Bytes 16 to 19 contain the password's hash, calculated like the project password's (`password_hash` in `project/device_settings.py`), and are zero when the lock has no password.
- **Bytes 21 and 22** are `4f 21` on every page seen, and `55 21` on every page the TJC Editor wrote.
- **Bytes 40 to 43 give the version of the Nextion Editor that last wrote the page, and the project's character encoding.** Byte 40 is 1, bytes 41 and 42 are the second and third numbers of the version, and byte 43 is the encoding's number. The Nextion Editor 1.68.2 writes `01 44 02 03` in a project in iso-8859-1: 0x44 is 68, and iso-8859-1 is encoding 3. The TJC Editor 1.68.3 writes `01 44 03 03`.
  - The Nextion Editor's releases from 1.60.1 to 1.68.1 write 0 in byte 43, and do not record the encoding: `01 3d 02 00` for 1.61.2, `01 43 01 00` for 1.67.1, `01 44 01 00` for 1.68.1. The form of 1.68.2, with the encoding, is called the newer form below.
  - The TJC Editor writes the newer form from 1.68.1 on, one release earlier than the Nextion Editor. In a project in gb2312, which is encoding 2, the TJC Editor 1.68.1 writes `01 44 01 02`.
  - The Nextion Editor writes these bytes only when it writes the page, so a project can have pages in several forms. One project had the form of 1.68.1 on 32 of its 38 pages, and the form of 1.68.2 on the rest.
  - Changing the encoding rewrites every page.
  - The build writes the newer form into every page. `project/page_header.py` gives the forms.

### Page files

The Nextion Editor can export one page to a `.page` file, and import one into any project. A page file is a page block with three differences:

- **It carries the fonts the page uses**, as extra entries in its object table, in the order the page first uses them. Each `font` attribute is renumbered to its font's place in that list. Importing adds any font the target project lacks.
- **It carries no pictures.** Picture attributes keep their IDs, so the target project needs the same pictures with the same IDs.
- **Bytes 40 to 55 of its header are written anew**, in the newer form (Pages, above) and with the project's encoding, whatever form the page itself had.

### Pictures

Each picture is two blocks with the same number: its file (`N.is`), and its screen copy (`N.i`). A picture resized in the Nextion Editor has a third, its source (below).

- **The file is kept as it is given**: a PNG, a JPEG, a BMP, or a GIF, whatever its suffix says. The Picture panel offers `.png`, `.jpg`, and `.bmp` files, and takes a `.jpeg` or `.gif` file typed in.
- **The `N.is` block's header ends with the suffix the file had**, in lower case: `png`, `jpg`, `jpeg`. A longer suffix makes the header bigger.
- **The two blocks must agree.** The Nextion Editor checks them, and reports a damaged resource when they do not.
- **The screen copy is made from the file's pixels**, ignoring any orientation in a JPEG's EXIF data.
- **A picture resized in the Nextion Editor's picture viewer has a third block, its source (`N.ib`).** You can open the viewer by double-clicking a picture in the Picture panel. After a resize, the Nextion Editor writes a PNG of the new size as the picture's file, and keeps the previous file as the source. The source has the layout of an `N.is` block, and its header gives that file's own width and height. The viewer's "Restore to source size" goes back to the source. A project compiles to the same TFT file with or without it.
- **A PNG of 16 bits a channel, keyed on one colour by its `tRNS` chunk**, has that colour transparent in the Nextion Editor's copy, matched on all 16 bits. A colour sharing only the key's high bytes stays opaque.
  - nxwright treats a grey PNG of this kind the same way, but refuses a colour one. Pillow, the library nxwright reads pictures with, gives each channel at only 8 bits, too few to tell the key apart from a colour that shares only its high bytes.
  - To use a colour PNG of this kind, save it with 8 bits a channel, or with an alpha channel.

The screen copy's format depends on the **screen model's series**, and its pixel order on the **rotation**, both chosen in the Nextion Editor's device settings. The Nextion Editor offers 27 screen models, each at 0, 90, 180, or 270 degrees. Each series uses one of three formats:

| Format | Series | Pixels |
| --- | --- | --- |
| 0, raw | T (Basic) and K (Enhanced) | one 16-bit colour per pixel, transparency blended against white |
| 3, raw with a second header | F (Discovery) | as raw, after a 20-byte second header; or, in a compressed variant, rows of runs of colours |
| 4, compressed | P (Intelligent) and E (Edge) | runs of colours, then the transparency |

In format 3, the Nextion Editor uses the compressed variant only when it is smaller than the raw one. In formats 0 and 4, the rotation decides the order the pixels are stored in, and a marker in the screen copy's first byte records it. See `screen_copy.py` for the details of all three formats and the four pixel orders.

Some older releases of the TJC Editor write two other formats for TJC's X series. Format 1, which release 1.60.2 writes for X3, is a JPEG picture of the pixels followed by the transparency. A variant of format 4 splits the picture into segments, each with its own list of colours, and gives each pixel's colour by its number in that list. Release 1.65.5 writes it for X2, and 1.66.1 for X7. See `screen_copy.py` for the details of both.

Colours are stored as **RGB565**: 5 bits of red, 6 of green, 5 of blue.

- Opaque pixels are the picture's colours, with their lowest bits dropped.
- Partly transparent pixels are often one step off in a channel. No exact rule is known, and the Nextion Editor accepts a pixel with either value.
- Saving the same project twice can give different screen copies for unchanged pictures. So the Nextion Editor does not need a screen copy to match its own encoding byte for byte.

### The device settings

The header of the manifest contains the project's device settings: the screen model (by a device ID), its series, the rotation, the character encoding, and the other options of the Nextion Editor's device settings page. `nxwright/project/device_settings.py` lists each one's bytes, and `nxwright/project/screen_models.py` lists the 27 Nextion models and the 80 TJC models.

A model's device ID is the CRC of its full name, such as `NX3224T024_011` or `TJC3224T024_011`, stored little-endian. The CRC is the one the two stamps use (see Checksums), fed the name one byte at a time.

The header also gives the manifest's stamp (bytes 0 to 3), its own size (bytes 4 to 7), and where the list of entries starts and how many entries it has (bytes 24 to 31). In every project seen, its remaining bytes have these values:

- Bytes 8, 10, and 14 are `0x01`, `0x21`, and `0x4f`. The TJC Editor writes `0x55` in byte 14.
- Bytes 9 and 36 are the second and third numbers of the version of the Nextion Editor that last saved the project: `0x44` and 2 for 1.68.2, `0x3d` and 2 for 1.61.2, and `0x44` and 3 for the TJC Editor 1.68.3.
- Byte 65 is 0 in a project saved by 1.60.1 to 1.65.1, 2 in one saved by 1.67.1 or 1.68.1, and 3 in one saved by 1.68.2. The TJC Editor writes 0 up to 1.64.1, 2 from 1.65.5, and 3 from 1.68.1.
- Byte 37, bytes 40 to 64, and bytes 66 to 95 are 0.

### Fonts

A font block is the `.zi` file the Nextion Editor's font generator writes, stored for a rotation (Rotation, below). It contains the font's height, its characters' widths, and their pixels. The generator also stores the name it was given, such as `NotoSans16`.

The [community notes by hagronnestad](https://github.com/hagronnestad/nextion-font-editor/tree/master/Docs) describe versions 3, 5, and 6 of the format. These published notes were the starting point for the glyph codes, and this page says wherever a fact comes from them alone. nxwright does not copy that project's code.

Every font the Nextion Editor made in the files sampled is **version 6**. A version 6 font is four parts, back to back:

1. a 44-byte header;
2. the **description**: the font's name, then its encoding's name, with nothing between them, such as `Sans16iso-8859-1`. The name is in utf-8, whatever the font's encoding;
3. the **character table**: 10 bytes per character, in increasing order of character code;
4. each character's **glyph**: its pixels, compressed.

Zero bytes follow the table, up to the next multiple of 8 bytes from its start: two after a table of 95 characters, none after one of 224. A program reading the font can skip them, since the table gives each glyph's place.

The generator's **Range** choice sets which characters a font contains:

- "ASCII Character": U+0020 to U+007E;
- "All characters": every character of the encoding;
- "Specified character": the characters typed in its box, plus the space, sorted by code.

Byte 5 of the header seems to record the choice: 0, 1, and 2, in that order. The published notes also give "2 for a subset". Byte 5 decides how the screen finds a character's entry:

- **With byte 5 at 1**, as in a font of every character of its encoding, the font must not skip any character. If one is missing, the characters after it show as the wrong ones. For example, in a font without the capitals A to Z, "Hello abc XYZ" shows as "b", three missing-character boxes, " {|} rst".
- **With byte 5 at 2**, the table contains the chosen characters alone, each entry giving its code, and the screen searches it by code. Bytes 10 and 11 still give the encoding's first and last character, such as `20` and `ff`.

**Missing characters.** When a text contains a character its font does not have, the screen draws the font's first character in its place.

- Most fonts start with the space, so a missing character usually shows as a blank as wide as a space.
- A font can start before the space. In a utf-8 font of U+0001, the space, and `A`, a missing character shows as U+0001's glyph, which is a missing-character box.
- A character whose code comes before the font's first character is drawn the same way. For example, a font of every iso-8859-1 character starts at the space, so byte `01` shows as a space.

`zi_font.py`'s docstring gives the byte layout of the header, the character table, and the glyph codes, and marks the facts that come only from the published notes. In short:

- The header gives the **orientation** (byte 3), the **encoding**, with the same numbers as a project's encoding (`ENCODINGS` in `device_settings.py`), the **height** in pixels, the version, the number of characters, and whether the font is **smoothed** (byte 30): 1 when the generator's "Anti-aliasing of fonts" was ticked, 0 when not.
- The character table gives, for each character:
  - its code. In a one-byte encoding, that is its byte: `°` is `b0` in iso-8859-1;
  - its **advance**: how far the pen moves right after it;
  - its **left overhang**: how many columns of its glyph lie left of the pen;
  - its **right overhang**: how many lie past the advance;
  - its glyph's place.

Most characters have no overhang. In the demo's `Sans100`, the hook of `J` reaches 6 pixels under the character before it, and the top of `f` 3 pixels over the character after it.

#### Glyphs

A glyph is a rectangle of pixels. It is as wide as the advance plus both overhangs, and as tall as the font. Its left edge is the left overhang's width to the left of the pen, and its top is the top of the line of text.

- Each pixel has a **coverage**, from 0 (empty) to 7 (full): how much of the text colour it takes.
- The pixels are listed row by row from the top, each row from left to right, as one stream: a run of pixels may go on into the next row.
- The glyph's first byte says how the rest is coded: 1 for two levels, where every pixel is empty or full, and 3 for eight levels. In the fonts seen, a glyph starts with 1 exactly when it has no partly covered pixel, such as the space.
- Each later byte is one code: a run of empty pixels, then full ones or one of a given coverage, or two pixels of given coverages.

On a white background, a pixel of coverage c taking c/7 of the text colour matches the Nextion Editor's simulator to within one level. How the screen mixes the colours over other backgrounds is not known.

#### Rotation

A project may store a font for any rotation. Byte 3 gives which: `0a` at rotation 0, `0b` at 90, `0c` at 180, and `0d` at 270. The Nextion Editor stores a font for the project's rotation, or upright (at 0) on the F series. A compiled file keeps its fonts the same way. The generator's file is upright, and is turned when the font enters the project.

Each glyph's pixel stream is coded anew, in a turned order:

- at 90, column by column from the left, each column from the bottom up;
- at 180, the upright stream reversed: row by row from the bottom, each row from right to left;
- at 270, column by column from the right, each column from the top down.

The character table keeps its advances and overhangs, which still describe the upright character.

The Nextion Editor also takes a font stored for another rotation, and turns it when it compiles. The font's text looks no different, as seen for fonts at 0 and at 270 in a project at 270. When it turns a project to a new rotation, it turns each font to the new rotation, or keeps it upright on the F series.

#### Writing a font

A glyph's pixels can often be coded more than one way: a run of pixels fits several codes. The Nextion Editor's choices are listed in full in `zi_font.py`'s docstring. In short:

- two levels exactly when no pixel is partly covered;
- runs of 31 first, for empty and for full pixels;
- the rest of an empty run coded together with what follows it: 1 or 2 full pixels, or one partly covered pixel after at most 7 empty;
- a lone full pixel before a partly covered one paired with it;
- any other partly covered pixel paired with the next.

One of these choices is easy to miss. After at most 7 empty pixels, a partly covered pixel is coded with them, as "n empty, then 1 of coverage c", unless the next pixel has the same coverage. Then the empty pixels are coded alone, and the two equal pixels as a pair.

#### Drawing a font

The Nextion Editor's generator draws a font from a typeface installed in Windows, at a height in pixels, in an encoding.

- The vendor's description of the generator gives heights of 16 to 254 pixels, and the generator's list offers those. You can also type a height, and the generator accepts 12 to 254. A lower typed height makes a font of 12 pixels, and 255 makes one of 254.
- The vendor's description also says that a font made without "Anti-aliasing of fonts" has one bit per pixel. Such a font's glyphs do use two levels.

Fonts the generator made from Noto Sans, at 12, 16, 20, and 100 pixels, show how it draws:

- **The scale.** The outlines are scaled so that the typeface's ascender and descender, from its `hhea` table, span the height: in Noto Sans, 1069 and 293 units of 1000. Each advance is then within a pixel of the typeface's, scaled the same way.
- **Hints.** The generator draws with the hints a TrueType file contains for small sizes. At 16 and 20 pixels, the baseline falls on a whole pixel, and the letters' stems on whole columns. At 100 pixels, the glyphs nearly follow the unhinted outlines.
- **The characters.** Every byte from `20` is a character: to `7e` in ascii, and to `ff` in iso-8859-1.
  - The control characters `80` to `9f` show the typeface's missing-character glyph, a box, at its own advance, except two: `84` shows the box at the space's advance, and `85`, the next-line control, is empty, a pixel wide.
  - DEL (`7f`) is empty, about as wide as a letter.
  - The soft hyphen (`ad`) is empty, a pixel wide.
- **A character the typeface lacks**, such as a Hebrew letter in Noto Sans, is drawn from another typeface that Windows picks.

#### Placing text

The Nextion Editor's simulator lays out a text in its component by these rules:

- **Lines.** The glyphs sit on a line by their advances and overhangs, with `spax` pixels between two characters. A line break, a carriage return and a line feed (`\r\n`), starts a new line, `spay` pixels below the last.
- **A lone carriage return or line feed** does not break the line, and shows as a space. This is true in a text, a sliding text, a select's lines, and a combo box's items alike.
- **Wrapping.** With `isbr` 1, a line wider than the component wraps before the first character that does not fit, inside a word or not: "one two three fo" then "ur".
- **Alignment.** The lines are aligned as one block, as wide as the widest line. `xcen` puts the block at the left (0), the centre (1), or the right (2), and `ycen` at the top, the centre, or the bottom. Each line starts at the block's left: right-aligned, a short line does not end where a long one does. Centring rounds down.
- **Passwords.** With `pw` 1, each character shows as `*`.
- **Clipping.** What falls outside the component is cut off.
- **Borders.** A text of `style` 1 on a colour background (`sta` 1) has a border `borderw` pixels wide, inside its rectangle, in the colour `borderc`.
  - The block of lines is placed and cut off as if the component were `borderw` pixels smaller on each side.
  - A 3D style's edge, a pixel wide, is a border too.
  - Borders were seen on texts, buttons, numbers, xfloats, dual-state buttons, and combo boxes.
  - On a crop, a picture, or no background, a text of `style` 1 has no border, and its block is placed the same way as in a text without a border.

Not known: what happens to a space where a line wraps.

#### A font in another encoding than the project's

The Nextion Editor accepts a font in another encoding than the project's: a project in utf-8 or in gb2312 with an iso-8859-1 font compiles, with no error or warning, and its text shows. The font draws each byte of the text as its own character.

- ascii text shows correctly, because both encodings store it as the same bytes.
- Other text does not: "Hello é°" shows as "Hello Ã©Â°" in utf-8, and as "Hello ¨¦¡ã" in gb2312.

#### utf-8 fonts

A utf-8 font's table is of one of two kinds:

- **A table of chosen characters**, which the generator writes for its Range choices "ASCII Character" and "Specified character" (Fonts, above). It has the same layout as a one-byte font, with an entry for each character chosen. Each entry's code is the character's code point, and glyph places are counted in bytes (byte 33 is 0). The glyphs follow back to back, after the zero bytes that end the table. Bytes 12 to 15 and 36 to 39 both count the entries, and bytes 8 to 11 are `ff ff 00 ff`.
- **A full table**, which the rest of this section describes, has an entry for every code point to U+FFFF.

Noto Sans at 20 pixels, of U+0000 to U+00FF, is 664,052 bytes long in a full table, and about 10 KB in a table of chosen characters.

The generator's Language Choice window, shown only for utf-8, offers 142 Unicode blocks, such as "C0 Control and Basic Latin" and "C1 Control and Latin 1 Supplement". The vendor's description says that a utf-8 font needs the project's encoding, and its event code, in utf-8, and that one of 56 pixels with every block can reach 23 MB.

A full table:

- **The header** is as a one-byte font's, except:
  - the encoding (byte 4) is 24, utf-8's number;
  - bytes 8 to 11 are `ff ff 00 ff`;
  - bytes 12 to 15 count 65,536 characters, every code point to U+FFFF;
  - byte 33 is 1, and the glyphs' places count in units of 8 bytes, which the published notes give for fonts over 16 MB;
  - bytes 36 to 39 count the characters chosen: 256, or 384 with Cyrillic.
- **The character table** has a 10-byte entry for every code point to U+FFFF, in order, whatever was chosen: 655,360 bytes.
  - A chosen character's entry has the same layout as in a one-byte font, with its code point as its code.
  - Every other entry has code 0, an advance of half the height, rounded down (8, 8, 10, and 16 at 16, 17, 20, and 32 pixels), and a glyph 0 bytes long.
  - Every chosen character has a glyph, even an empty one.
- **The glyphs** follow the table, in the order of their code points, each starting on a multiple of 8 bytes from the table's start, the last one ending the file. They are coded the same way as in a one-byte font: those of U+0020 to U+00FF are byte for byte the same as the glyphs of the demo's iso-8859-1 Sans20, drawn from the same typeface at the same height.
- **The control characters** U+0000 to U+001F, which Basic Latin includes, are the same at each height.
  - U+0000, U+0009, U+000B, U+000D, and U+001C to U+001F are empty, a pixel wide.
  - U+0002 is empty, as wide as DEL (U+007F).
  - U+000A is empty, and U+000C shows the typeface's missing-character box, each at a width of its own.
  - The others show the box at its own advance.
- **Turned** to another rotation, a utf-8 font is stored the same way as a one-byte font (Rotation, above): byte 3 gives the rotation, the table is unchanged, and each glyph is turned.
  - The Nextion Editor turns a utf-8 font when it saves a project after a change, not as it opens one.
  - A turned font has no glyph of its own for U+0000. The entry for U+0000 keeps its old glyph length, but gives the place of U+0001's glyph. Read as U+0000's glyph, the first bytes of U+0001's glyph decode to a run of 20 to 62 pixels. The Nextion Editor seems to take U+0000 for a code point not chosen when it writes the glyphs, because such a code point's entry has code 0. No text can show U+0000, because a 0 byte ends a text.
  - A table of chosen characters is turned the same way as a one-byte font, as seen at 90 degrees: its header changes only at byte 3 and in the length after it, and its table keeps its layout. None of the fonts seen with such a table contained U+0000.
- **Text** in a utf-8 font is drawn a character per code point, each of one to four bytes.
  - In a full table, the Nextion Editor's simulator draws nothing for a code point not chosen, and moves on by the advance its table entry gives. For U+1F600, which is past U+FFFF, it also draws nothing, and moves on by half the height.
  - In a table of chosen characters, the simulator draws a code point the table lacks, and U+1F600, as the table's first character (Fonts, above).

#### Two-byte fonts

A font in gb2312, big5, shift-jis, or ks_c_5601-1987 has a glyph for every pair of bytes of its encoding's grid, then for the ascii characters. The Nextion Editor's font generator makes them in all four, and its Chinese input keyboard carries one in gb2312, 16 pixels tall.

- **Grids:** a character's first byte gives its row, and its second its column. A range may skip a gap.

  | Encoding | First byte | Second byte | Rows × columns |
  | --- | --- | --- | --- |
  | gb2312 | `a1` to `f7` | `a1` to `fe` | 87 × 94 |
  | big5 | `a0` to `f9` | `40` to `7e`, `a1` to `fe` | 90 × 157 |
  | shift-jis | `81` to `9f`, `e0` to `ef` | `40` to `7e`, `80` to `fc` | 47 × 188 |
  | ks_c_5601-1987 | `a1` to `c8` | `a1` to `fe` | 40 × 94 |

- **Header:** as a one-byte font's, except:
  - byte 4, the encoding: 2, 16, 23, or 15;
  - byte 5 is 1;
  - bytes 8 and 9 are the first byte's first and last value, and bytes 10 and 11 the second byte's;
  - bytes 1 and 2 give the second byte's gap: the last value before the gap, and how many values it skips, such as `7e 22` in big5. Bytes 28 and 29 give the first byte's gap the same way, such as `9f 40` in shift-jis. `ff 00` means no gap;
  - bytes 12 to 15, and 36 to 39, both count the entries.
- **Character table:**
  - an entry for every position, row by row, each row's columns in order, then one for each of the 95 ascii characters, from the space to `~`;
  - an entry's code is its character's two bytes, in the order a text stores them, such as `d6 d0` for 中 in gb2312;
  - the glyphs follow, back to back, the same as in a one-byte font.
- **Empty positions:** a position with no character in its encoding may still have a glyph, or be empty, as wide as the font is tall.
- **The Nextion Editor's own gb2312 font** shows each position as the character GBK gives it. Other GB2312 tables differ from GBK at a few positions: GBK reads `a1 a4` as the middle dot, U+00B7, where some read U+30FB, the katakana middle dot.
- **Turned** to another rotation, a two-byte font is stored the same way as a one-byte font (Rotation, above), and its table keeps its order.
- **Text:**
  - a byte below `80` is a character of its own, and a byte from `80` starts a pair;
  - each byte's index is its distance from its range's first value, minus the size of the gap if the byte comes after the gap;
  - the screen draws the entry at the first byte's index times the row's length, plus the second byte's index, even for a byte outside its range or in its gap;
  - a place outside the table, before it or past its end, draws the table's first entry;
  - a lone first byte at the text's end draws nothing.
- **Characters a grid has no place for:**
  - ks_c_5601-1987's grid ends at row `c8`, so it has no Hanja;
  - shift-jis's has no half-width katakana, one byte each, which the screen takes as a pair with the byte after it.

#### Other versions and encodings

These versions are known from the published notes alone. None of the files sampled that the Nextion Editor made use them.

- **Version 3**, written by Nextion Editor 0.53: a 28-byte header, the name, then every character at one fixed width, 1 bit per pixel, uncompressed, with no character table. [The vendor's guide](https://nextion.tech/editor_guide/) says fonts from the newer generator do not work in Nextion Editor 0.53.
- **Version 5**, written by TJC's editor 0.55: as version 6, but bytes 36 to 39 are 0. In the notes' sample files, no bytes follow a table of 95 characters.

#### What is not known about fonts

- What byte 5 of the header means beyond the fonts seen (Fonts, above), and how the screen finds an entry in a table of byte 5 at 0.
- How the Nextion Editor's generator turns coverage into its eight levels, which pixels it makes full without anti-aliasing, and what its Bold option does to a typeface.
- How the screen mixes colours for partly covered pixels over a background other than white.
- What the generator writes for a two-byte font with its other Range choices.
- What a utf-8 font with characters past U+FFFF contains.

### Animations, videos, and sounds

An animation's `N.gmov` and a video's `N.v` list their frames, which are JPEG pictures, in a table after the header. In `N.gmov`, the table also gives each frame's duration.

**An animation** is two blocks with the same number.

- `N.gmovs` is the file GmovMaker wrote, byte for byte. It starts with `GMOV`, the rotation's marker, and `V`, and stores each frame as the picture it was made from. GmovMaker has no rotation of its own: every one of its files seen has the marker of 0, `0a`.
- The Nextion Editor makes `N.gmov` from that file when the animation is added, for the project's rotation. It starts with `GMOV`, that rotation's marker, and `R`. It stores each frame as a JPEG picture, coded at quality 82 on the scale of the Independent JPEG Group (IJG), after a header giving the JPEG picture's size.
  - The frame is padded with black, at its right and bottom, to whole blocks of 16 pixels: a frame of 33 by 17 becomes a JPEG picture of 48 by 32, of which the screen shows the first 33 by 17.
  - For a turned screen, the frame is then turned the same way as a screen copy's pixels: a frame of 72 by 40, at 90 degrees, is a JPEG picture of 48 by 80.
  - The JPEG picture has no transparency. A partly transparent pixel keeps its own colour, and a wholly transparent one becomes black.
- Both forms end with a chunk of 4,096 bytes: `hmic`, its size, and zeros. The header of `N.gmov` gives that size too. What the chunk is for is not known.
- The manifest lists only `N.gmov`, the same way it lists only a picture's `N.i`.

**A video**'s `N.v` is the file VideoBox wrote, byte for byte.

- `N.v` starts with `VIDE`, the rotation's marker, `P`, the frame rate in a byte, and a zero byte.
- The header is laid out as an animation's, except the word at +48, which is 0, and the word at +36: the number of frames × 1,000 / the rate, rounded down.
- Each entry gives the frame's place, its width and height, and its size, and no duration.
- Each frame is a baseline JPEG picture alone, coded at the IJG's quality 80, and padded with white to whole blocks of 16 pixels: a frame of 160 by 120 is a JPEG picture of 160 by 128.
- For a turned screen, chosen with VideoBox's display direction, the frame is then turned the same way as an animation's frame.
- The file ends with the same 4,096 bytes as an animation's.

**The rotation's marker** in animation and video files is the same as in a screen copy: `0a` plus the rotation divided by 90, so `0b` at 90 degrees.

- The marker is byte 4 of the file, and the low byte of the **kind** in each frame's entry. The kind's high byte gives the file's form: 2 in GmovMaker's file, 4 in the Nextion Editor's form, and 1 in a video.
- The width and height in the header and the entries stay the frame's own, before any turning.
- The Nextion Editor refuses to compile a video made for another rotation than the project's ("The direction of the file is inconsistent with the current engineering display direction").
- The Nextion Editor accepts an `N.gmov` made for another rotation, and makes it again for the project's rotation when it compiles.

**A sound**'s `N.wav` is a rewritten copy of the WAV file given to the Nextion Editor's Audio panel.

- The panel converts nothing. It keeps every rate from 8,000 to 48,000 samples a second, 8 and 16 bits, mono and stereo, and even 24-bit and float samples, as they were.
- The panel rewrites the file: the RIFF header; the format chunk, cut to its first 16 bytes; a chunk of its own, `hmic`, of 504 bytes; then the samples, padded with zeros to a whole number of 4 bytes. Other chunks are left out.
- `hmic` contains `crc`, the length 4, and a check value. Then come `name`, the name's length, and the name of the file given to the panel, without its extension. Zeros fill the rest.
- The check value uses the same CRC as the stamps (Checksums, below), fed 32-bit little-endian words, the way the screen's chip computes it. It starts at the `data` chunk's header and covers as many bytes as the samples take, so the samples' last 8 bytes are left out.
- The Nextion Editor takes a sound without `hmic`, and one whose check value is zeroed. Its simulator plays a sound without `hmic` in just the sound's length, but takes about 400 ms to play a sound of 50 ms with `hmic`.
- A screen plays only 16-bit sounds of 22050 samples a second, mono or stereo. The Nextion Editor's compile converts a sound of any other rate to that form, whatever its bits and channels.
- The compile does not convert a sound that is already at 22050 samples a second. It refuses such a sound if it is not 16-bit ("Data bits exceed the valid range (only 16 bits are supported)"), or if it has more than two channels ("Vocal Track Number Out of Effective Range (1/2)").

`nxwright/project/media_files.py` gives the byte layout of all these files.

### Macros

The Nextion Editor 1.68.2 added macros, in a "macro" tab beside Program.s.

- A project with macros has the block `comcode.sn`. Deleting every macro in the tab removes it.
- The block contains each macro in the tab's order: its name, then its number of lines, then its lines, each line ending in CR LF, in UTF-8. For example, here are three macros, of two lines, no lines, and one line: `newcall\r\n2\r\nprinth 4D\r\nprints "café",0\r\nnewcall1\r\n0\r\nmy name\r\n1\r\nsys0=7\r\n`.
- The tab drops a blank line typed in a macro, and saves a macro with no code with a count of 0.

In the tab, a macro's name can contain letters, digits, underscores, and spaces. Names are case-sensitive.

- The tab refuses a hyphen ("Illegal character in Name-"), a digit first ("First character of a Name can not be number"), and a name another macro has ("duplicate name").
- The compiler accepts a name with a digit first, if it was written into the block by hand. It refuses two macros with the same name ("macro crc invalid").

Compiling:

- A `call` of a macro the project lacks fails to compile: "the macro is invalid".
- A macro's code can reach only components of global scope, and must use their page's name, as in `page0.t1.txt`. Both `t1.txt` and a component of local scope, even with its page's name, fail to compile ("Invalid Variables").
- In a macro, a command that refers to a component, such as `vis`, `tsw`, `ref`, or `click`, needs the component's number, written out or stored in a variable or a value. `vis 1,0`, `vis sys0,0`, and `vis page0.n0.val,0` compile. `vis t0,0` fails ("Invalid Component ID"), and so does `click page0.b0,1`, even with b0 of global scope.

## Pictures for the SD card

An external picture shows a picture file that is on the screen's SD card, and not in the project. The Nextion Editor's simulator shows a PNG, a JPEG, and a `.xi` file alike, each in its own colours, with its transparency. A real screen shows a `.xi` file, and a JPEG too if the screen is of the Intelligent series, but does not show a PNG ([simulator.md, External pictures](simulator.md#external-pictures)).

PictureBox, the Nextion Editor's tool for SD card pictures, writes `.xi` files. Version 1.1 writes them in this form:

- It starts with `hmipicxi`, then a header of 24 bytes laid out as a screen copy's (Pictures, above):
  - the rotation's marker, 0x0A plus the rotation / 90, then 0, 0, and 1;
  - two words whose meaning is not known, always 0xFFFF and 24;
  - the picture's own width and height;
  - the size of what follows;
  - where its alpha section starts, from the header's end, or 0 for none.
- Then comes a baseline JPEG picture, with its colour at half the width and height. PictureBox's quality settings correspond to these values on the IJG's scale: Highest 100, Very High 96, High 80, Middle 70, Low 50, Very Low 30.
  - The picture is padded with black, at its right and bottom, to whole blocks of 16 pixels, then turned for the screen's rotation, the same way as a screen copy's pixels: a picture 80 by 60, for a screen turned 90 degrees, is a JPEG of 64 by 80.
  - A partly transparent pixel keeps its own colour, and a wholly transparent one is black.
- If any pixel is not opaque, an alpha section follows. It covers the turned picture, with the padding wholly transparent, and is coded the same way as in a screen copy.

The screen ignores the rotation the header gives. It draws the file's pixels as they are stored, turned back by its own rotation, from the component's top left corner. So a file for another rotation shows turned, including its padding, and so does a PNG or a JPEG stored upright on a turned screen.

`nxwright/project/media_files.py` gives the layout.

## Checksums

The Nextion Editor checks three checksums when it opens a project or imports a page. A file with a wrong one is refused, with the message "Version mismatch".

All three are CRCs with the polynomial `0x04C11DB7`, starting at `0xFFFFFFFF`.

| Checksum | Where it is stored | What it covers |
| --- | --- | --- |
| Page stamp | The first 4 bytes of each page block and page file | The rest of the page, then bytes 4 to 7, 12 to 15, 20, and 21 of its header |
| Manifest stamp | The first 4 bytes of the manifest | The rest of the manifest, then bytes 4 to 7 of its header, then six values that are not in the file |
| Directory checksum | The 4 bytes after the directory | The directory |

- The two stamps feed the CRC one byte at a time, each as a 32-bit word. The directory checksum feeds it the directory four bytes at a time, as little-endian words.
- The manifest stamp's six extra values are not known. The Nextion Editor keeps them for each screen model. Their effect on the stamp is one number per model, the same at every rotation. `screen_models.py` lists that number for all 27 models.
- `stamp.py` gives the details of the two stamps, and `container.py` those of the directory checksum.

## Writing a project file the Nextion Editor accepts

nxwright writes project files in two ways. Files written either way open in the Nextion Editor, survive its later saves, and compile.

- The build writes the whole file anew, with the layout of a new project for any screen model: the directory, its copy, two fixed markers, then the blocks back to back, with the manifest last. It generates screen copies in the format of the model's series and the pixel order of the rotation. `new_project.py` gives the offsets.
- `nxwright write`, which applies an edited dump to the project it came from, saves the way the Nextion Editor does (The container, above).

## The Nextion Editor's memory

The Nextion Editor's compile counts the memory each page takes on the screen, and refuses a page that needs more than the screen has. The Output panel shows the counts:

```
Available Memory:3584
Global Memory:16
Page:page0 Memory Occupied:16+20=36
Error:Page:p26 Error! Memory overflow:16+4072=4088
```

- `Available Memory` is the screen's memory, by its model: 3,584 bytes on a basic screen, 524,288 on an Intelligent one.
- `Global Memory` is the project's global memory. Each page's total is this plus the page's own memory, as in `16+20=36`.
- The compile checks the components' types and attributes first, then counts the pages in order. It stops at the first component, value, or page it refuses.

The compile counts these, with numbers that differ between series of screens:

- **A page's own memory** is the sum of a fixed number of bytes, a part for how many objects it has, counting the page itself, and each component's cost. On a basic screen, the first two come to 16 bytes, plus 1 for each object, rounded up to a multiple of 4.
- **A component's cost** is a fixed amount for its type, plus a part for each attribute whose value changes it.
  - Most such attributes are buffers: `txt_maxl` (the most bytes a text's `txt` can store), the `_m` attributes, and `molloc`. On a basic screen, a text costs 8 bytes, plus its `txt_maxl` plus 2, rounded up to a multiple of 4.
  - Other attributes may count too: a waveform keeps, for each channel, 1.3 bytes for each pixel of its width.
  - A sliding text's `path_m` keeps room for its lines. When `path_m` is 0, that room is `txt_maxl` bytes instead. So on the Intelligent and Edge series, each byte of `txt_maxl` counts twice while `path_m` is 0.
- **A component of global scope** (`vscope` 1) keeps a few bytes on its page, 4 on an Intelligent screen and none on a basic one, and the rest of its cost in global memory.
- **Global memory** is the sum of a fixed number of bytes, 4 for each `int` in `Program.s`, and the parts that global components keep there. On the Intelligent and Edge screens, a data record must be of global scope, and keeps most of its 11,776 bytes in global memory, while a file stream must be of local scope.
- **Event code** does not use any of this memory, because it is stored with the program.
- **A QR code also needs temporary memory**, which must fit in the screen memory that the page's total leaves free.
  - The amount rises in steps with the QR code's `txt_maxl`. On a basic or Enhanced screen, it is 0 bytes when `txt_maxl` is 0, 586 up to 17, 851 up to 32, and so on to 3,382 up to 192, the largest `txt_maxl` these screens accept. On a Discovery screen, it is less: 295 bytes up to 17, and so on to 1,745 up to 230.
  - Two QR codes on a page need only the larger of their two amounts.
  - If the page leaves too little memory for it, the compile refuses the page. The error gives how many bytes are missing, such as 443 here: `Error:Page:p013 The remaining memory is not enough to run the temporary use of QR code(-443)`.
  - The Intelligent and Edge screens have far more memory, and accept a QR code on a page filled to the last byte.

`nxwright/project/memory_costs.toml` contains the measured numbers for each Nextion screen model and series, including the types and values that the compile refuses on each series. The memory measured for each model equals the RAM that the Nextion Editor's device settings list for it. `nxwright/project/memory_table.py`'s docstring explains the table.

## The Nextion Editor's quirks

- **"Save As" also changes the original file.** "Save As" writes the new file, and also writes the project's settings into the file it was opened from. After changing the screen's rotation and using "Save As", the original file has the new rotation with its old pictures. Make copies outside the Nextion Editor instead. For this reason, `nxwright write` takes the format and pixel order of new pictures from the project's own pictures, never from the rotation setting.
- **One-pixel pictures in format 4 projects.** The Nextion Editor stores a 1-by-1 picture uncompressed in a project whose pictures are in format 4, then warns "Index was outside the bounds of the array" whenever the project is opened, until the picture is removed. nxwright refuses to add such a picture.

## What is not known

- The purpose of some header bytes of pages and of the manifest. They are kept as they are, and a dump shows them as numbers.
- Whether the screen checks a sound's check value.
- The exact rule for the colour of partly transparent pixels.
- How the Nextion Editor takes a GIF of several frames.
