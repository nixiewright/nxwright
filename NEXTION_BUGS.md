# Nextion bugs that nxwright matches

nxwright aims to do exactly what the Nextion Editor and a real Nextion screen do, so that a project behaves the same with nxwright as it does with them. Where they have a bug, nxwright has it too. This page lists the bugs we know of.

There are two kinds:

- **Compiler bugs** are in the Nextion Editor. In strict Nextion syntax, nxwright compiles your code the way the Nextion Editor does, and rejects the code that the Nextion Editor rejects. nxlang avoids some of these bugs, and each bug below is followed by what nxlang does with the same code.
- **Screen bugs** are in the screen's firmware, so they happen whichever tool compiled your project. nxwright's simulator and tests reproduce them, so that your code runs in a test the way it will run on the screen.

Each bug was seen with the release of the Nextion Editor that nxwright is tested with, or with that release's firmware. We check each new release for fixes, so that nxwright can stop matching a bug once it is fixed. See [tools/tft/README.md](tools/tft/README.md#the-nextion-editors-bugs-that-nxwright-matches) and [tools/screen/README.md](tools/screen/README.md#the-firmwares-bugs) for how.

If you find a bug that is not listed, please report it ([CONTRIBUTING.md](CONTRIBUTING.md)).

## Compiler bugs

<!-- editor-bugs: start (written by `python -m tools.nextion_bugs`; edit tools/tft/probing/matched_editor_bugs.py instead) -->

### A `for` loses the method call in its first part

The Nextion Editor compiles the first part of a `for` only up to the parentheses of its first method call. It writes `for(sys0=fs0.close();sys0<1;sys0++)` with `sys0=fs0.close` as its first part, so the screen reads the method as an attribute and does not call it. Whatever follows the call is lost too: `sys0=fs0.open(t0.txt)+1` becomes `sys0=fs0.open`.

**In nxlang:** The call runs. When the first part of an nxlang `for` has a method call, nxwright compiles the `for` into that first part, followed by a `while` loop.

### The memory kept for a text is not cleared

The Nextion Editor does not clear the bytes kept for a text in a page's memory. The bytes that it does not write keep the values that an earlier page, or the int variables, put in the same place. For example, on the Intelligent series, if page0 has the text "ABCDEFGHIJ" and page1 has the text "Hi" in the same place, the Nextion Editor writes page1's text as "Hi", a zero byte, then "DEFGHIJ".

**In nxlang:** The language makes no difference, because the bug is in a page's memory.

### An attribute reached through `b[]` is not checked

The Nextion Editor does not check the name or the kind of an attribute reached through `b[]`, whether code can change it, or whether the component exists. `b[1].foo=5` compiles although no component has a `foo` attribute, `b[2].val="a"` compiles although it puts text in a number, `b[1].id=5` compiles although code cannot change an `id`, and `b[1000].txt="a"` compiles on a page of four objects.

**In nxlang:** When the index is a number, as in `b[1].hig=5`, the build fails if the component of that ID has no `hig` attribute. If the index is anything else, as in `b[sys0].foo=5`, the build cannot tell which component the line will reach, so it fails only if no component type has the attribute. The build also fails if the line puts text in a number, as in `b[2].val="a"`, sets an attribute that code cannot change, as in `b[1].id=5`, or gives an ID that does not exist on the page, as in `b[1000].txt="a"`.

### A number past 32 bits is cut without an error

The Nextion Editor writes only the low 32 bits of a number that does not fit in 32 bits, and does not report an error. `sys0=4294967296` sets `sys0` to 0, and `page 2147483648` is written as page -2147483648.

**In nxlang:** The number is cut to its low 32 bits too, as in C, and `nxwright check` warns about it.

### A command can write to an attribute that an assignment cannot set

The Nextion Editor lets a command write to an attribute that an assignment cannot set. It rejects `s0.id=5` ("Assignment operation failed"), but compiles `strlen t0.txt,s0.id`, which writes to `s0.id`. It also compiles `ucopy tc0.val,0,2,0`, which writes to a touch capture's `val`.

**In nxlang:** The build fails on `strlen t0.txt,s0.id` and on `ucopy tc0.val,0,2,0`.

### A command can store its result in a plain number

The Nextion Editor accepts a plain number, such as `5`, as the argument in which a command stores its result, although the command then has nowhere to store that result. `strlen t1.txt,5` compiles, and so does `findfile "sd0/a.txt",5` on the Intelligent series.

**In nxlang:** The build fails on `strlen t1.txt,5`, and on any other command whose result would go in a number or a quoted text.

### Code can read attributes that the screen's series does not have

The Nextion Editor compiles code that reads a component's `aph`, `drag`, `effect`, `first`, `time`, or `key`, or a page's own `aph` or `drag`, for the Basic, Enhanced, and Discovery series, although those series have none of these attributes. On a Discovery screen, each of these reads gave 0 when the line used the name of the component or the page, as in `sys0=t0.aph`, whatever value the project had set. Only the read of a page's own `drag` was not tried.

**In nxlang:** A line that reads one of these attributes with the name of its component or page, as in `sys0=t0.aph`, builds too, and `nxwright check` warns that the read gives 0. A read of a page's own `drag` gets no warning. The build fails when the read goes through `b[]`, as in `sys0=b[1].aph`, because the screen sends an error code for that read and does not store a value.

### The screen redraws components that do not overlap

The Nextion Editor can make the screen redraw a component together with components that it does not overlap, and redraw the same component twice. If texts 1 to 4 form a chain in which each text overlaps only its neighbours, the screen redraws texts 3, 2, 1, 2, and 3 whenever it redraws text 4.

**In nxlang:** The language makes no difference, because the bug depends on where a page's components are.

### In shift-jis, a half-width katakana before a closing quote is rejected

In shift-jis, the Nextion Editor reads a quoted text two bytes at a time, although a half-width katakana, such as ｱ, is a single byte. It rejects `t0.txt="aｱ"` ("Invalid Variables"), because it reads ｱ and the closing quote as one pair.

**In nxlang:** The line is rejected too. In either language, the text compiles with another character after the katakana, as in `t0.txt="ｱa"`.

### In a condition, a text whose last byte is 0x5C is rejected

In a condition, the Nextion Editor reads a text once more, one byte at a time, and takes each 0x5C byte for a backslash, even when that byte is the second byte of a character. It rejects `if(t0.txt=="表")` in shift-jis ("Invalid number of arguments"), because 表 ends in 0x5C, which then escapes the closing quote. The same happens to a text before a comma in the arguments of `prints`, `spstr`, `strlen`, `btlen`, and `crcputs`.

**In nxlang:** In an event, the line compiles, because nxwright puts such a text into a temporary variable first. In `program.nx`, the line is rejected too.

### In a condition, a text that ends in an escaped backslash is rejected

In a condition, the Nextion Editor rejects a text that ends in an escaped backslash, as in `if(t0.txt=="a\\")` ("SYNTAX ERROR"). It compiles such a text outside a condition, as in `t0.txt="\\"`.

**In nxlang:** In an event, the line compiles, because nxwright puts such a text into a temporary variable first. In `program.nx`, the line is rejected too.

<!-- editor-bugs: end -->

## Screen bugs

Each of these bugs was seen on an NX8048P070, a screen of the Intelligent series.

<!-- firmware-bugs: start (written by `python -m tools.nextion_bugs`; edit tools/screen/matched_firmware_bugs.py instead) -->

### A file stream's `find` always gives 0

A file stream's `find` gives 0 whether or not the file it is given exists, so `sys0=fs0.find("ram/a.bin")` always sets `sys0` to 0.

### In `ram/`, a `newfile` that does not fit deletes the old file

In `ram/`, a `newfile` whose size does not fit still deletes the existing file of that name, and does not create a new one. If `ram/a.bin` exists and `newfile "ram/a.bin",3813` does not fit, `ram/a.bin` no longer exists afterwards.

### A condition that reads a missing attribute counts as true

If a condition reads an attribute that its component does not have, the comparison counts as true, whatever it compares the attribute with. When `b[2]` has no `bco`, both `if(b[2].bco==1)` and `if(b[2].bco!=1)` run their blocks. The screen also answers 0x1A for each read.

### A file stream's `read` past the end of its file cuts the text it reads into

A file stream's `read` that would go past the end of its file reads nothing, but the text it reads into is still cut after its first `start` + `count` bytes. With the stream at the end of its file, `fs0.read(t0.txt,2,1)` cuts "ABCDEF" to "ABC".

### In shift-jis, `strlen`, `substr`, and `-=` miscount some characters

In shift-jis, `strlen`, `substr`, and `-=` do not count characters the way the encoding defines them. A half-width katakana, such as ｱ, is a single byte, but counts as one character together with the byte after it: "ｱa" has a `strlen` of 1. If that byte is the first half of the next character, `substr` splits that character. A character whose first byte is 0x81, such as 、, counts as 2. nxwright's simulator counts the same way in gb2312, big5, and ks_c_5601-1987. For those encodings, this counting was seen in the Nextion Editor's simulator, and has not been checked on a real screen.

### `spstr` finds its separator inside a character

`spstr` looks for its separator one byte at a time, so it also finds the separator in the second byte of a character. In shift-jis, ァ is the bytes 0x83 and 0x40, and 0x40 is "@". With the separator "@", the first part of "ァ@a" is the byte 0x83 alone. nxwright's simulator does the same in gb2312, big5, and ks_c_5601-1987. For those encodings, a separator found inside a character was seen in the Nextion Editor's simulator, and has not been checked on a real screen.

<!-- firmware-bugs: end -->
