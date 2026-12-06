"""nxlang, the nxwright language, compiled into code the Nextion Editor accepts.

A source folder in nxlang may use, in event code:
  - expressions with the usual precedence and parentheses;
  - `const NAME = <number or text>`, at the top of a page's .nx file (that
    page) or anywhere in program.nx (every page);
  - `var name = <expression>`, a local variable of one event;
  - `!`, and conditions mixing `&&` and `||`;
  - joining a number to text, and a minus before a name;
  - functions of a page, `function name(param: number) -> text:`, with
    their body indented like an event's and, with a result, ending with `return`;
  - `break`, `continue`, and `switch` with `case` and `default`, as in C.
The compiler runs before code_preprocessor.py and hands it lines it accepts.

What the Editor allows, and so what the compiler works around:
  - Arithmetic runs strictly left to right, with no parentheses: `a+b*c` is
    `(a+b)*c`. An expression is turned into such a chain of operators, and a
    part that cannot join the chain is computed first into a hidden variable
    (a temporary).
  - `x-=a+b` computes `(x-a)+b`. nxlang means `x-(a+b)`, so the right side
    is computed first unless both agree.
  - A condition compares plain values. It holds no arithmetic, and it never
    mixes `&&` and `||`. Operands are computed into temporaries first. In a
    condition that mixes the two, each inner `&&` or `||` part is computed
    into a temporary holding 0 or 1.
  - A number cannot be joined to text. It is converted first with covx.
  - `-x` is refused; `0-x` is not.
  - A line holds at most 767 bytes on some series (LONGEST_LINE). A
    longer text assignment is written in parts, the first assigning and
    the others appending with `+=`.
  - Names are at most 14 bytes (NAME_LIMIT, editor_limits.py), so generated
    names are short and numbered.
  - A hotspot is at least 2 by 2, and `click` runs its Touch Press event
    at once, even with its touch turned off by `tsw`.
  - The Nextion Editor rejects a method call, such as `fs0.open(t0.txt)`,
    among another call's arguments and in the step of a `for`. In the start
    of a `for`, it compiles the call without its parentheses, so the screen
    does not run the call. A `for` with a call in its start or step
    therefore becomes a `while` loop. In arithmetic, a call is an operand
    like any other, and is written unchanged, as in
    `x.val=2+fs0.open(t0.txt)`. In a condition, in an index, among another
    call's arguments, and where a command takes one value, the call is
    computed into a temporary first.

A page has at most 250 components (editor_limits.MOST_COMPONENTS), so the
compiler adds as few as it can. Every number it needs is an `int` global of
program.s, `__g<page>_<n>`, declared by the build; pages never share one,
since changing page runs the new page's Preinitialize event in the middle of
the old page's event. Only text needs a variable component on the page:
`__s0` for temporaries, and `__v0` for the text that lasts longer: locals,
parameters, results, and a switch's value. Their names start with "__",
which the project's own names may not; one "_" is the project's to use. The
code calls the `__v` text "shared", since events and functions that never
run at once share it (see below).

No event runs in the middle of another except through `click`: a hand-made
one, or a call, which clicks a hotspot. So the compiler knows what may run
during each event or function: the functions it calls and the events its
clicks run, and what those run in turn. A click must name its component and
0 or 1, so the build can tell which event it runs, and calls and clicks
cannot come back to an event or function already running. The code calls an
event or a function an "owner", since it owns a set of variables.

A macro of macros.nx, which `call <name>` runs, is followed the same way:
what may run during it is the macros it calls and the events its clicks
run. A macro is strict Nextion syntax, whose click gives a component's ID,
counted on the page whose code called it. A macro owns no variables, but
counts in a chain as an event does.

An event or function's `__v` variables start just after those of everything
that may run during it, so none of those can change them. Two that never
run at once may share variables, and a page needs as many as its heaviest
chain of calls and clicks.

An event's depth is 0 when nothing runs it, and an event or function's
depth is 1 more than its deepest caller or clicker. Temporaries live only
within one statement, a click being a statement of its own, so the events
and functions of one depth share a pool of temporaries. One that runs
during another always has a greater depth, so the two never share one.

A function's body goes in the Touch Press event of a 2 by 2 hotspot in the
page's top left corner. The page's functions of one depth share a hotspot
(`__f0` for the smallest depth, `__f1` for the next, ...), and its event picks
the body to run by a "which function" global. A call sets the parameters,
then that global, clicks the hotspot, and reads the result. The page's
Preinitialize event turns the hotspots' touch off first.
`click` nests 9 events deep at most, so a chain of calls and clicks holds
at most MOST_CALL_DEPTH of them.

`&&` and `||` evaluate their right side only when needed, as in C. A right
side the Editor can test as it is stays in the condition; one that must be
computed first is reached through nested `if` blocks.

The Editor has no `break`, `continue`, or `switch`. A loop holding a `break`
or `continue` of its own gets a control variable: 0 while a pass runs,
1 after `continue`, 2 after `break`. Its condition tests it first, and code
that could run after a jump in the same pass goes inside `if` blocks
testing it. A `switch` puts its value in a variable of its own, and its cases'
code runs inside `if` blocks testing whether a case matched and whether a
`break` ran, so falling through works as in C. Generated variables keep
their values between runs, so each of these is set when its loop or switch
starts.

Editor code coming into a folder that uses nxlang goes through
editor_code.py, which adds the parentheses that keep its left-to-right
meaning. Compiling the result gives back the Editor's code, except for a
compound assignment such as `x-=a+b` (see editor_code.py).
"""
from contextlib import contextmanager
import copy
from dataclasses import dataclass, field
import re

from nxwright import NxwrightError, listed_in_words
from nxwright.language.code_checks import (COMPONENT_PLACES, CONDITIONAL_READ_PLACES,
                                           DATA_RECORD_ARGUMENTS,
                                           DATA_RECORD_CALL, METHOD_ARGUMENT_COUNTS,
                                           NUMBER_PLACES, ONE_OPERAND_FIRST,
                                           READ_ONE_OPERAND_PLACES, SCREEN_ARRAY,
                                           TEXTS_READ_BYTE_BY_BYTE, ends_in_escaped_backslash,
                                           is_method, is_one_operand, method_count_refusal,
                                           misread_byte_by_byte, page_name_refusal,
                                           refused_page_name)
from nxwright.language.code_lines import (LABEL, OWN_ATTRIBUTE, chain_parts, command_arguments,
                                          command_word, declared_int_names, declared_ints,
                                          goto_label, minus_is_sign,
                                          outside_strings, split_line)
from nxwright.language.code_preprocessor import message_with_both_lines, with_own_attributes
from nxwright.language.resource_names import REFERENCE_TEXT
from nxwright.project.attribute_descriptions import some_type_has
from nxwright.project.device_settings import TextCodec
from nxwright.project.editor_language import (EDITOR_COLOURS, EDITOR_PROGRAM_VARIABLES,
                                              EDITOR_SYSTEM_VARIABLES,
                                              UNDECLARED_PROGRAM_VARIABLE)
from nxwright.project.editor_limits import LONGEST_LINES, NAME_LIMIT
from nxwright.project.object_types import TYPE_NAMES, TYPES_BY_NAME
from nxwright.project.page_file_names import page_file_stem
from nxwright.project.page_text import STRING_ATTRIBUTES, is_string_attribute
from nxwright.project.screen_arithmetic import int32

NUMBER, TEXT = "number", "text"
# The names nxlang takes as texts after a component whose type it cannot
# tell, one reached through b[] or p[], or of a page whose types it is not
# given: the names that are texts on every type, and `dir` and `vvs2`, which
# it took as texts before it knew types, so that such code compiles as it
# did. A component whose type it knows has its own (attribute_kind).
_TEXTS_BY_NAME = STRING_ATTRIBUTES | {"dir", "vvs2"}
# The start of every name nxlang generates, which the project's own names
# may not have. The Editor took it for globals, number and text variables,
# and hotspots (probed with the Editor 1.68.2). Every generated name's shape
# below is built from it, and the rest of nxwright reads them through these.
GENERATED_PREFIX = "__"
# A program.s global, `__g<page>_<n>`: GLOBAL_NAME % (page, n).
GLOBAL_NAME = GENERATED_PREFIX + "g%d_%d"
# The generated components: shared text `__v0`, a text temporary `__s0`,
# and a function hotspot `__f0`.
SHARED_PREFIX = GENERATED_PREFIX + "v"
TEMPORARY_PREFIX = GENERATED_PREFIX + "s"
HOTSPOT_PREFIX = GENERATED_PREFIX + "f"
# A function's label, `__l0`, as nxlang renames it in its hotspot's event.
# It names no component or variable, so the patterns below leave it out.
LABEL_PREFIX = GENERATED_PREFIX + "l"
GENERATED_NAME = re.compile(r"%s[vsf][0-9]+" % GENERATED_PREFIX)
# A generated global, its page's number and its own as the groups.
GENERATED_GLOBAL = re.compile(r"%sg([0-9]+)_([0-9]+)" % GENERATED_PREFIX)
# Any generated name: a global or a component.
GENERATED_ANY = re.compile(r"%s|%s" % (GENERATED_GLOBAL.pattern, GENERATED_NAME.pattern))
HOTSPOT = "hotspot"     # the kind of a function's generated component
HOTSPOT_SIZE = 2        # the smallest hotspot the Editor accepts
# `click` nests 9 events deep at most. The first is the event a press or a
# timer runs, and each call or click in a chain nests one more. One level
# stays free, since a `page` command runs the new page's load event inside
# the current event. So a chain holds at most 9 - 1 - 1 calls and clicks.
MOST_CALL_DEPTH = 7
# The most program.s globals checked to work in the Editor; the build stops past it.
MOST_GLOBALS = 8000
# The most characters a generated text variable holds, shared text included.
TEXT_TEMPORARY_SIZE = 255

_KEYWORDS = frozenset({"if", "else", "while", "for", "int", "const", "var", "function",
                       "return", "break", "continue", "switch", "case", "default"})
_CASE_LABEL = re.compile(r"case\b(.*):")
_DEFAULT_LABEL = re.compile(r"default\s*:")

# Precedence levels, lowest first, as in C. So `a & 1 == 1` means
# `a & (1 == 1)`, which is refused: a comparison is not a number.
LEVELS = [("||",), ("&&",), ("|",), ("^",), ("&",), ("==", "!="), ("<", ">", "<=", ">="),
           ("<<", ">>"), ("+", "-"), ("*", "/", "%")]
PRECEDENCE = {operator: level for level, operators in enumerate(LEVELS) for operator in operators}
_LOGIC = ("&&", "||")
_COMPARISONS = ("==", "!=", "<", ">", "<=", ">=")
_ARITHMETIC = frozenset(operator for operator in PRECEDENCE
                        if operator not in _LOGIC and operator not in _COMPARISONS)
_NUMBER_COMMUTATIVE = frozenset({"+", "*", "&", "|", "^"})
# For each comparison, the one true exactly when it is false: `!(a==b)` is `a!=b`.
_REVERSED = {"==": "!=", "!=": "==", "<": ">=", ">=": "<", ">": "<=", "<=": ">"}
COMPOUND_ASSIGNMENTS = frozenset(operator + "=" for operator in _ARITHMETIC)

# The form '&name&' is one token, "own", so that no reader of tokens takes
# the name inside it for a name of its own (code_lines.OWN_ATTRIBUTE, without
# its group).
_TOKEN = re.compile(r'''[ \t]*(?:
      (?P<string>"(?:\\.|[^"\\])*")
    | (?P<reference>''' + REFERENCE_TEXT + r''')
    | (?P<own>'&[A-Za-z_][A-Za-z0-9_]*&')
    | (?P<number>0x[0-9A-Fa-f]+|[0-9]+)
    | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
    | (?P<operator><<=|>>=|<<|>>|<=|>=|==|!=|&&|\|\||\+\+|--|[-+*/%&|^]=|[-+*/%&|^<>!=()\[\].,;{}?:])
    )''', re.X)
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# The most bytes nxlang writes in a line it splits: the least any series
# takes (_text_assignment_lines).
LONGEST_LINE = min(LONGEST_LINES.values())
# What a long quoted text is never cut inside (_cut_text): an escape, such
# as \", or a character.
_TEXT_PIECE = re.compile(r"\\.|.", re.DOTALL)
# What a long quoted text is not cut right after, until a plain ASCII
# character (_lined_up_cut).
_HALF_WIDTH_KATAKANA = re.compile("[\uff61-\uff9f]")
STRING_LITERAL = re.compile(r'"(?:\\.|[^"\\])*"')
# The opening `b[` of a component reached through the screen's arrays, as
# in `b[1]` (_check_array_attributes).
_SCREEN_ARRAY = re.compile(r"\bb\s*\[")
# The attribute after the closing bracket, as in the `.foo` of `b[1].foo`.
# A name followed by a parenthesis is a method call, and does not match.
_ATTRIBUTE_AFTER_ARRAY = re.compile(r"\s*\.\s*([A-Za-z_][A-Za-z0-9_]*)(?![A-Za-z0-9_])(?!\s*\()")
_CONST_LINE = re.compile(r"const\b")
_INCLUDE_LINE = re.compile(r"include\b")
FUNCTION_SIGNATURE = re.compile(r"function\s+([A-Za-z_][A-Za-z0-9_]*)\s*\((.*)\)\s*"
                                r"(?:->\s*(number|text)\s*)?:\s*")
PARAMETER = re.compile(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(number|text)\s*")
# In a command's arguments: a resource's reference, matched so that it
# stays whole, or a bare name, which a local or constant may replace. A name
# before or after a dot, or before "[" or "(", is not bare.
_COMMAND_NAME = re.compile(r"(%s)|(?<![.\w@])([A-Za-z_][A-Za-z0-9_]*)(?![\w.\[(])"
                           % REFERENCE_TEXT)
# A name and "(" start a call, which no Editor command does. So a statement
# that starts so but does not read as a call, such as a half-typed one, is a
# mistake, not a command to pass on to the Editor.
_CALL_START = re.compile(r"[A-Za-z_][A-Za-z0-9_]*[ \t]*\(")
# A click the build can follow: a component's name, then 1 (Touch Press) or
# 0 (Touch Release).
_CLICK = re.compile(r"click\s+([A-Za-z_][A-Za-z0-9_]*)\s*,\s*([01])")
# A number in a command's arguments, hex or decimal, with any minus right
# before it.
_COMMAND_NUMBER = re.compile(r"(?<![\w.])(-?)(0x[0-9A-Fa-f]+|[0-9]+)(?![\w.])")
# The commands whose arguments are bytes in hex digits, as `printh 0d 0a`,
# not numbers. Their digits are never read as a decimal number.
BYTE_COMMANDS = frozenset({"printh", "crcputh", "lcd_dev"})
# A starting value in an `int` line that is a number, together with the "="
# before it. The groups are the "=" with the spaces after it, the sign if
# there is one, the spaces after the sign, and the number, in hex or decimal.
_INT_VALUE = re.compile(r"(=\s*)([+-]?)(\s*)(0x[0-9A-Fa-f]+|[0-9]+)\b")
# A starting value in an `int` line that is a name, together with the "="
# before it. The groups are the "=" with the spaces after it, the sign if
# there is one, and the name.
_INT_NAMED_VALUE = re.compile(r"(=\s*)([+-]?)\s*([A-Za-z_][A-Za-z0-9_]*)\b")
# A whole starting value that nxlang accepts in an `int` line, without its
# "=": an optional sign, then a number, in hex or decimal, or a name. The
# group captures the name.
_INT_START_VALUE = re.compile(r"[+-]?\s*(?:0x[0-9A-Fa-f]+|[0-9]+|([A-Za-z_][A-Za-z0-9_]*))")
# `int` and the whitespace after it, at an `int` line's start, when it holds
# a tab, which the Editor would read as part of the name. Spaces alone are
# kept, as the Editor takes them.
_INT_START = re.compile(r"^int(?=[ \t]*\t)[ \t]+")
# The code of an `int` line: `int`, then a space, a tab, or nothing.
_INT_LINE = re.compile(r"int(?=[ \t]|$)")


@dataclass(frozen=True)
class Literal:
    """An operand used as written: a number, a text, a picture or font
    reference, or a constant's value. `kind` is NUMBER or TEXT."""
    text: str       # as written: 12, -5, 0x1f, "a", @pic(name)
    kind: str


@dataclass(frozen=True)
class Reference:
    """A named value, such as t0.txt, sys0, or p[0].b[1].txt: an attribute,
    an `int` variable of program.nx, or a system variable. `kind` is NUMBER
    or TEXT (attribute_kind)."""
    parts: tuple    # ((name, index expression or None), ...), as in p[0].b[1].txt
    kind: str


@dataclass(frozen=True)
class OwnAttribute:
    """The form '&name&' as written: an attribute of the object whose event
    holds the line. Only Editor code coming into nxlang is parsed with it
    (editor_code.py): nxlang replaces it before it compiles an event's
    lines, and refuses it elsewhere. Its kind, a number or a text, is not
    known (kind_of)."""
    text: str


@dataclass(frozen=True)
class Local:
    """A local or a function's parameter, held in a generated variable."""
    variable: str   # the generated variable, as referenced: __g0_3 or __v0.txt
    kind: str


@dataclass(frozen=True)
class Unary:
    """`-x` or `!x`."""
    operator: str   # "-" or "!"
    operand: object


@dataclass(frozen=True)
class Binary:
    """Two operands and the operator between them, such as `a + b`."""
    operator: str
    left: object
    right: object


@dataclass(frozen=True)
class Conditional:
    """`condition ? then : otherwise`, as in C: `then` when the condition
    holds, `otherwise` when it does not."""
    condition: object
    then: object
    otherwise: object


@dataclass(eq=False)
class Function:
    """A function of a page, with the generated variables and hotspot that
    the compiler gives it."""
    name: str
    parameters: list        # [(name, NUMBER or TEXT)]
    result: str             # NUMBER, TEXT, or None
    signature: str          # as written, for the comment heading its body
    number: int             # the line of its heading
    file: str = ""          # the .nx file defining it
    hotspot: str = ""       # shared by the functions of its call depth
    which: str = ""         # the global telling that hotspot which function runs
    index: int = 0          # this function's value of `which`
    depth: int = 1          # its call depth (see the module docstring)
    parameter_variables: list = field(default_factory=list)   # references, such as __g0_3
    result_variable: str = ""


@dataclass(frozen=True)
class Call:
    """A call of a page's function, with its argument expressions."""
    function: Function
    arguments: tuple


@dataclass(frozen=True)
class MethodCall:
    """A call of a component's method, such as `fs0.open(t0.txt)`, with its
    argument expressions. Its value is a number: 1 if the method succeeds,
    and 0 if it fails."""
    name: str           # as written: fs0.open, or page1.fs0.open
    # The type of the component, under the name that page files use for the
    # type, such as "file-stream". None for code in strict Nextion syntax,
    # which is read without the pages' types (editor_code.py).
    type_name: str
    arguments: tuple


@dataclass
class Generated:
    """A component the compiler adds to a page: a text variable (`kind` TEXT)
    or a function hotspot (`kind` HOTSPOT). A text variable keeps `room`
    bytes, its txt_maxl. That is 255, or more for a text temporary given
    quoted texts of more than 255 bytes (_PageState.make_room)."""
    name: str
    kind: str
    room: int = TEXT_TEMPORARY_SIZE


@dataclass(frozen=True)
class Macro:
    """A macro of macros.nx, as the compiler follows it when nxlang code
    calls it: the file holding it, the line of its heading, and its code
    lines as (line number, text), in strict Nextion syntax."""
    file: str
    number: int
    lines: tuple


@dataclass
class ProgramNames:
    """What every page's code may use beyond its own: program.nx's
    constants and `int` variables, and macros.nx's macros, {name: Macro}."""
    constants: dict = field(default_factory=dict)
    variables: frozenset = frozenset()
    macros: dict = field(default_factory=dict)


@dataclass(frozen=True)
class _MacroRun:
    """A macro in the graph of what may run during what (compile_page), with
    the place of its heading, for errors."""
    name: str
    file: str
    number: int


@dataclass
class CompiledPage:
    """A page's compiled code, and what the build must add to the page for it."""
    events: dict                                    # {(object, event): [(line number, text)]}
    generated: list = field(default_factory=list)   # [Generated], in the order to add them
    functions: dict = field(default_factory=dict)   # {name: Function}, those called
    globals: list = field(default_factory=list)     # the program.s globals it uses
    sources: dict = field(default_factory=dict)     # {event key: the .nx file defining it}
    bodies: dict = field(default_factory=dict)      # {function name: its compiled body}
    # The longest chain of calls and clicks, as "home.load", "showClock", ...:
    # an event, then what runs during it, each nesting one more.
    deepest_chain: list = field(default_factory=list)
    # {owner, as "home.load" or "show": {generated variable, as "__g0_3" or
    # "__v1.txt": the local, parameter, or result it holds, by its nxlang name}}
    local_names: dict = field(default_factory=dict)
    # [(file, line, message)]: the texts that a generated variable may cut,
    # because its room is less than the texts put into it may need (_cut_texts)
    cut_texts: list = field(default_factory=list)


@dataclass
class _CutCandidate:
    """A text written into a generated variable, where a part of the text is
    a component's text or another generated variable. It is recorded as the
    code is compiled, and checked once the page's rooms are final
    (_cut_texts). It keeps the file and line, the event or function being
    compiled (_owner_label), the target variable, the bytes of its quoted
    texts, the components' texts with their most bytes, and the generated
    variables among its parts."""
    file: str
    line: int
    owner: str
    target: str
    quoted: int
    components: list    # [(text as code names it, such as big.txt, its most bytes)]
    generated: list     # [(generated variable, such as __s1.txt, its use)]


class NotParsed(NxwrightError):
    """A line is not what the parser tried to read it as."""


def tokenize(code: str, number: int) -> list:
    """Returns the tokens of a line of code as (kind, text). `kind` is
    "string", "reference", "own" (the form '&name&'), "number", "name", or
    "operator". Raises NxwrightError for text that is none of these."""
    return [(kind, text) for kind, text, _, _ in token_spans(code, number)]


def token_spans(code: str, number: int = None) -> list:
    """Returns the tokens of a line of code as (kind, text, start, end), where
    `start` and `end` are the columns of the token's first character and of
    the character after it. `kind` is as for tokenize.

    With a line `number`, text that is no token raises NxwrightError naming
    that line. Without one, such a character is skipped, as a code editor
    reading half-typed code needs."""
    tokens, position = [], 0
    code = code.rstrip(" \t")
    while position < len(code):
        match = _TOKEN.match(code, position)
        if not match or match.end() == position:
            if number is not None:
                raise NxwrightError("`%s` is not valid code" % code[position:].strip(), line=number)
            position += 1
            continue
        kind = match.lastgroup
        tokens.append((kind, match[kind], match.start(kind), match.end(kind)))
        position = match.end()
    return tokens


def _whole_expression(parser: "Parser"):
    """Returns the expression that takes every token `parser` has left.
    Raises NxwrightError, with the parser's reason and line, otherwise."""
    try:
        return parser.whole_expression()
    except NotParsed as error:
        raise NxwrightError(error.reason, line=error.line) from None


class Parser:
    """Reads expressions from tokens. `left_to_right` reads them as the Editor
    does: one chain of operators, each applied in turn. With a `scope`, a
    constant or local is read as its value, and a name before "(" as a call.
    Names joined by dots before "(" are a call of a component's method."""

    def __init__(self, tokens: list, number: int, scope=None, left_to_right: bool = False):
        self.tokens, self.position, self.number = tokens, 0, number
        self.scope, self.left_to_right = scope, left_to_right

    def peek(self):
        """Returns the next token's text, or None at the end."""
        return self.tokens[self.position][1] if self.position < len(self.tokens) else None

    def take(self) -> tuple:
        """Returns the next token as (kind, text), and moves past it."""
        if self.position >= len(self.tokens):
            raise NotParsed("the line ends too early", line=self.number)
        self.position += 1
        return self.tokens[self.position - 1]

    def expect(self, text: str):
        """Takes the next token, which must be `text`; raises NotParsed otherwise."""
        if self.peek() != text:
            raise NotParsed("expected `%s`" % text, line=self.number)
        self.position += 1

    def at_end(self) -> bool:
        """True when every token has been taken."""
        return self.position == len(self.tokens)

    def expect_end(self):
        """Raises NotParsed, naming the next token, unless every token has
        been taken."""
        if not self.at_end():
            raise NotParsed("unexpected `%s`" % self.peek(), line=self.number)

    def whole_expression(self):
        """Reads an expression that takes every token left. Raises NotParsed
        otherwise."""
        expression = self.expression()
        self.expect_end()
        return expression

    def expression(self):
        """Reads an expression. Read left to right, it stops at any operator
        but arithmetic. Otherwise it may be a conditional, `a ? b : c`,
        looser than every operator of LEVELS. A conditional groups from the
        right: `a ? b : c ? d : e` is `a ? b : (c ? d : e)`."""
        if self.left_to_right:
            left = self.unary()
            while self.peek() in _ARITHMETIC:
                operator = self.take()[1]
                left = Binary(operator, left, self.unary())
            return left
        condition = self.binary(0)
        if self.peek() != "?":
            return condition
        self.take()
        then = self.expression()
        self.expect(":")
        return Conditional(condition, then, self.expression())

    def binary(self, level: int):
        """Reads an expression with no conditional outside parentheses. It
        stops at an operator looser than LEVELS[level]."""
        if level == len(LEVELS):
            return self.unary()
        left = self.binary(level + 1)
        while self.peek() in LEVELS[level]:
            operator = self.take()[1]
            left = Binary(operator, left, self.binary(level + 1))
        return left

    def unary(self):
        """Reads an operand and any `-` or `!` before it (`!` only when not
        reading left to right). A minus right before a number is part of it."""
        if self.peek() == "-":
            self.take()
            if self.position < len(self.tokens) and self.tokens[self.position][0] == "number":
                return Literal(editor_number("-" + self.take()[1]), NUMBER)
            return Unary("-", self.unary())
        if self.peek() == "!" and not self.left_to_right:
            self.take()
            return Unary("!", self.unary())
        return self.primary()

    def primary(self):
        """Reads an expression in parentheses, a literal, a call, or a name."""
        kind, text = self.take()
        if text == "(" and kind == "operator":
            inner = self.expression()
            self.expect(")")
            return inner
        if kind == "string":
            return Literal(text, TEXT)
        if kind == "number":
            return Literal(editor_number(text), NUMBER)
        if kind == "reference":
            return Literal(text, NUMBER)
        if kind == "own":
            return OwnAttribute(text)
        if kind == "name":
            if self.peek() == "(" and self.scope is not None:
                return self.call(text)
            return self.reference(text)
        raise NotParsed("unexpected `%s`" % text, line=self.number)

    def call(self, name: str) -> Call:
        """Reads the arguments of a call of the function `name`, from its "("."""
        function = self.scope.function(name, self.number)
        arguments = self.call_arguments()
        if len(arguments) != len(function.parameters):
            wanted = len(function.parameters)
            raise NxwrightError("`%s` takes %d %s, not %d"
                                % (name, wanted, "argument" if wanted == 1 else "arguments",
                                   len(arguments)), line=self.number)
        return Call(function, tuple(arguments))

    def call_arguments(self) -> list:
        """Reads a call's arguments, from its "(" to its ")", and returns
        their expressions."""
        self.expect("(")
        arguments = []
        if self.peek() != ")":
            arguments.append(self.expression())
            while self.peek() == ",":
                self.take()
                arguments.append(self.expression())
        self.expect(")")
        return arguments

    def method_call(self, parts: list) -> MethodCall:
        """Reads a call of a component's method from its "(", and returns
        it. `parts` is the list that `reference` builds from the names
        before the "(", each with its index: for `fs0.open`, the names
        `fs0` and `open`. Raises NotParsed if the type of the component is
        not known, or if a name has an index. _Emitter.method_call checks
        that the name is a method, and that the arguments suit it, when the
        call is used as a value. A call on its own line is written as it
        is, and the build checks it."""
        names = [name for name, _ in parts]
        if any(index is not None for _, index in parts):
            raise NotParsed("unexpected `(`", line=self.number)
        type_name = None
        if self.scope is not None:
            type_name = _object_type(names[:-1], self.scope.page)
            if type_name is None:
                raise NotParsed("`%s` cannot be called, because the type of `%s` is not known"
                                % (".".join(names), ".".join(names[:-1])), line=self.number)
        return MethodCall(".".join(names), type_name, tuple(self.call_arguments()))

    def reference(self, first: str):
        """Reads a name and its fields after `first`, such as p[0].b[1].txt.
        A bare name that is a constant or local gives its value instead.
        Names joined by dots and followed by "(" are a call of a component's
        method."""
        parts = [(first, self.index())]
        while self.peek() == ".":
            self.take()
            kind, text = self.take()
            if kind != "name":
                raise NotParsed("expected a name after `.`", line=self.number)
            parts.append((text, self.index()))
        if self.peek() == "(" and len(parts) > 1:
            return self.method_call(parts)
        if len(parts) == 1 and parts[0][1] is None and self.scope is not None:
            found = self.scope.lookup(first)
            if found is not None:
                return found
        page = self.scope.page if self.scope is not None else None
        return Reference(tuple(parts), attribute_kind(parts, page))

    def index(self):
        """Reads `[expression]` after a name, or returns None when none follows."""
        if self.peek() != "[":
            return None
        self.take()
        inner = self.expression()
        self.expect("]")
        return inner


def attribute_kind(parts: tuple, page) -> str:
    """Returns NUMBER or TEXT, the kind of the value a reference's `parts`
    name, as Reference holds them: by the type of the component they name,
    `t0.txt` or `page1.t0.txt`, where `page`, the _PageState compiling,
    knows it; else by the last name alone (_TEXTS_BY_NAME)."""
    names = [name for name, index in parts]
    indexed = any(index is not None for name, index in parts)
    type_number = None
    if page is not None and not indexed and len(names) in (2, 3):
        owner = page.page_name if len(names) == 2 else names[0]
        type_number = _type_number((page.object_types.get(owner) or {}).get(names[-2]))
    if type_number is not None:
        return TEXT if is_string_attribute(type_number, names[-1]) else NUMBER
    return TEXT if names[-1] in _TEXTS_BY_NAME else NUMBER


def _type_number(type_value):
    """The number of a type as a page file gives it, by its name
    ("data-record") or its number; None for no type, or one unknown."""
    if isinstance(type_value, str):
        return TYPES_BY_NAME.get(type_value)
    return type_value if isinstance(type_value, int) and not isinstance(type_value, bool) else None


def _object_type(names: list, page):
    """Returns the type of the object that code writes as `names`, under
    the name that page files use for the type, such as "file-stream".
    `names` can be a component of the page being compiled (`fs0`), a
    component with its page (`page1.fs0`), or a page. `page` is the
    _PageState of the page being compiled. Returns None if `page` has no
    type for the object. The build's check finds an object the same way
    (code_checks._object_type)."""
    types = page.object_types
    if len(names) == 1:
        own = types.get(page.page_name) or {}
        found = own.get(names[0]) or (types.get(names[0]) or {}).get(names[0])
    elif len(names) == 2:
        found = (types.get(names[0]) or {}).get(names[1])
    else:
        found = None
    return TYPE_NAMES.get(_type_number(found))


def kind_of(expression, number: int) -> str:
    """Returns NUMBER or TEXT, the kind of the expression's value. Raises
    NxwrightError for text in arithmetic, and for what has a value only in a
    condition (a comparison, `!`) or none at all (a call without a result)."""
    if isinstance(expression, (Literal, Local, Reference)):
        return expression.kind
    if isinstance(expression, OwnAttribute):
        raise NxwrightError("nxlang cannot tell whether `%s` is a number or text. Use the "
                            "object's name, as in `n0.val`." % expression.text, line=number)
    if isinstance(expression, Call):
        if expression.function.result is None:
            raise NxwrightError("function `%s` has no result"
                                % expression.function.name, line=number)
        return expression.function.result
    if isinstance(expression, MethodCall):
        return NUMBER
    if isinstance(expression, Unary):
        if expression.operator == "!":
            raise NxwrightError("`!` can only be used in a condition", line=number)
        if kind_of(expression.operand, number) != NUMBER:
            raise NxwrightError("the operator `%s` cannot be used on text" % expression.operator,
                                line=number)
        return NUMBER
    if isinstance(expression, Conditional):
        kind = kind_of(expression.then, number)
        if kind != kind_of(expression.otherwise, number):
            raise NxwrightError("both sides of `? :` must be numbers, or both texts", line=number)
        return kind
    if expression.operator in _LOGIC or expression.operator in _COMPARISONS:
        raise NxwrightError("a comparison can only be used as a condition", line=number)
    kinds = (kind_of(expression.left, number), kind_of(expression.right, number))
    if expression.operator == "+" and TEXT in kinds:
        return TEXT
    if TEXT in kinds:
        raise NxwrightError("the operator `%s` cannot be used on text" % expression.operator,
                            line=number)
    return NUMBER


def _is_negative_number(expression) -> bool:
    """True for a minus before a number, such as `-TWO` when TWO is a
    constant. A command's arguments are written with each constant as its
    number (substitute_command), so `-TWO` reaches the Editor as `-2`. The
    Editor takes that wherever a command takes a number or a single value,
    so it needs no temporary. A minus before a negative constant is not
    one: it would be written as two minuses, which the Editor refuses."""
    return (isinstance(expression, Unary) and expression.operator == "-"
            and isinstance(expression.operand, Literal) and expression.operand.kind == NUMBER
            and not expression.operand.text.startswith("-"))


def _is_atomic(expression) -> bool:
    """True for a literal, local, or reference: an operand with no operator
    of its own, though a reference's index may hold one."""
    return isinstance(expression, (Literal, Local, Reference))


def _count_calls(expression, methods: bool = False) -> int:
    """Returns how many calls of a page's functions `expression` contains.
    With `methods`, the calls of components' methods count too."""
    if isinstance(expression, Call):
        return 1 + sum(_count_calls(argument, methods) for argument in expression.arguments)
    if isinstance(expression, MethodCall):
        return methods + sum(_count_calls(argument, methods)
                             for argument in expression.arguments)
    if isinstance(expression, Binary):
        return _count_calls(expression.left, methods) + _count_calls(expression.right, methods)
    if isinstance(expression, Unary):
        return _count_calls(expression.operand, methods)
    if isinstance(expression, Conditional):
        # Both sides count, though only one runs: a result copied when it
        # need not be costs a line, never a wrong value.
        return sum(_count_calls(part, methods) for part in
                   (expression.condition, expression.then, expression.otherwise))
    if isinstance(expression, Reference):
        return sum(_count_calls(index, methods)
                   for _, index in expression.parts if index is not None)
    return 0


def _plain(expression, codec: TextCodec) -> bool:
    """True for an operand a condition can hold as it is: nothing to compute
    first, in the project's encoding, `codec`."""
    if isinstance(expression, Literal):
        return not _refused_in_condition(expression, codec)
    if isinstance(expression, Local):
        return True
    if isinstance(expression, Reference):
        return all(index is None or (_is_atomic(index) and _plain(index, codec))
                   for _, index in expression.parts)
    return False


def _refused_in_condition(literal: Literal, codec: TextCodec) -> bool:
    """True for a text the Editor refuses in a condition, though it takes it
    in an assignment. One kind ends in an escaped backslash, as `"a\\\\"`
    (code_checks.ends_in_escaped_backslash). The other kind ends in a
    character whose last byte is 0x5C in the project's encoding, `codec`,
    as 表 in shift-jis (code_checks.misread_byte_by_byte). Such a text goes
    into a text temporary first."""
    return literal.text.startswith('"') and (ends_in_escaped_backslash(literal.text)
                                             or misread_byte_by_byte(literal.text, codec))


def _stored_size(text: str, codec: TextCodec) -> int:
    r"""Returns how many bytes the screen stores for the quoted text `text`,
    its quotes left out: each character in `codec`'s encoding, or in utf-8
    without one, which takes no fewer bytes; the escapes \\ and \" one
    byte each, and \r two, a carriage return and a line feed."""
    size = 0
    for piece in _TEXT_PIECE.findall(text[1:-1]):
        if piece.startswith("\\"):
            size += 2 if piece == "\\r" else 1
            continue
        try:
            size += len(codec.encode(piece, "")) if codec is not None else len(piece.encode())
        except NxwrightError:
            size += len(piece.encode())     # the build refuses a text it cannot store
    return size


def _room_for(chain: list, codec: TextCodec, rooms: dict):
    """Returns the bytes a text temporary needs to keep the text `chain`
    whole, when a part of it is known to take more than TEXT_TEMPORARY_SIZE:
    a quoted text, or a text temporary that `rooms`, {temporary: its room},
    gives more. The room is the quoted texts' bytes, each such temporary's
    room, and TEXT_TEMPORARY_SIZE for each other part, whose length is known
    only as the code runs. Returns None when no part is known to take more,
    which a temporary keeps as before."""
    quoted = sum(_stored_size(operand, codec) for _, operand in chain if operand.startswith('"'))
    held = [rooms.get(operand, 0) for _, operand in chain if not operand.startswith('"')]
    if quoted <= TEXT_TEMPORARY_SIZE and all(room <= TEXT_TEMPORARY_SIZE for room in held):
        return None
    return quoted + sum(max(room, TEXT_TEMPORARY_SIZE) for room in held)


def _last_argument_start(code: str):
    """Returns where the last argument of the command `code` starts: right
    after its last comma outside its texts, parentheses, and brackets, as a
    call's arguments hold commas of their own. None when it has none."""
    depth, start, quoted, escaped = 0, None, False, False
    for place, character in enumerate(code):
        if quoted:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                quoted = False
        elif character == '"':
            quoted = True
        elif character in "([":
            depth += 1
        elif character in ")]":
            depth -= 1
        elif character == "," and depth == 0:
            start = place + 1
    return start


def _holds_semicolon_text(lines: list) -> bool:
    """True when a line of `lines` holds a quoted text with a semicolon. The
    Editor refused such a text in any part of a for's head, and compiled it
    in a while's condition and in a statement of its own."""
    return any(";" in text for line in lines for text in STRING_LITERAL.findall(line))


def _needs_computing(condition, codec: TextCodec) -> bool:
    """True when a part of `a && b && ...` (or ||) needs lines of code run
    before it can be tested: it is an inner `&&` or `||`, or it compares
    something not plain in the project's encoding, `codec`."""
    if condition.operator in _LOGIC:
        return True
    return not (_plain(condition.left, codec) and _plain(condition.right, codec))


def _render_chain(chain: list) -> str:
    """Returns a chain as Editor code. A chain is a list of (operator,
    operand) applied in turn from left to right, the first operator None:
    [(None, "a"), ("-", "b")] gives "a-b"."""
    text = ""
    for operator, operand in chain:
        if operator == "-" and operand.startswith("-"):
            # "a--1" would read as a decrement.
            operator, operand = "+", operand[1:]
        text += (operator or "") + operand
    return text


def _utf8_size(code: str) -> int:
    return len(code.encode("utf-8"))


def _text_assignment_lines(target: str, operator: str, chain: list) -> list:
    """Returns the lines of `target operator chain`, a text assignment with
    `=` or `+=`. When the line would be longer than LONGEST_LINE bytes in
    utf-8, it is written as several lines: the first assigns as written,
    and each one after it appends with `+=`. A long quoted text is cut
    between its characters (_cut_text). The lines are counted in utf-8
    because no encoding of the Editor takes more bytes for a character, so
    they fit in the project's encoding, whichever it is."""
    line = target + operator + _render_chain(chain)
    if _utf8_size(line) <= LONGEST_LINE:
        return [line]
    room = LONGEST_LINE - _utf8_size(target + "+=")
    lines, joined = [], []
    for operand in [piece for _, operand in chain for piece in _cut_text(operand, room)]:
        head = target + (operator if not lines else "+=")
        if joined and _utf8_size(head + "+".join(joined + [operand])) > LONGEST_LINE:
            lines.append(head + "+".join(joined))
            joined = []
        joined.append(operand)
    lines.append(target + (operator if not lines else "+=") + "+".join(joined))
    return lines


def _cut_text(operand: str, room: int) -> list:
    """Returns `operand` as operands of at most `room` bytes in utf-8 each:
    a quoted text cut into quoted texts, never inside an escape
    (_TEXT_PIECE), and where the reading in pairs of bytes lines up
    (_lined_up_cut). Any other operand is returned as it is."""
    if not operand.startswith('"') or _utf8_size(operand) <= room:
        return [operand]
    texts, pieces = [], []
    for piece in _TEXT_PIECE.findall(operand[1:-1]):
        while pieces and _utf8_size('"%s%s"' % ("".join(pieces), piece)) > room:
            kept = _lined_up_cut(pieces)
            texts.append('"%s"' % "".join(pieces[:kept]))
            pieces = pieces[kept:]
        pieces.append(piece)
    return texts + ['"%s"' % "".join(pieces)]


def _lined_up_cut(pieces: list) -> int:
    """Returns how many of `pieces`, the characters and escapes of a text,
    to keep in a part before cutting it, at least one. In shift-jis, the
    Nextion Editor reads a text in pairs of bytes, and a half-width katakana,
    one byte, takes the byte after it, so the build refuses a text that ends
    as "aｱ" or "ｱ日" (code_checks._check_texts_in_pairs). A plain ASCII
    character, not part of an escape, lines the reading up again. So the
    part ends at the latest place where no katakana comes after its start or
    its last plain ASCII character. When there is none after its first
    piece, the part keeps every piece, as it did before. No codec is needed:
    in another encoding, a part may only come out shorter."""
    latest, after_katakana = 0, False
    for count, piece in enumerate(pieces, start=1):
        if len(piece) == 1 and piece < "\x80":
            after_katakana = False
        elif _HALF_WIDTH_KATAKANA.fullmatch(piece):
            after_katakana = True
        if not after_katakana:
            latest = count
    return latest or len(pieces)


class _Temporaries:
    """The temporaries shared by the events and functions of one call depth.
    A temporary lives only within one statement, so each statement takes
    them again from the first, and a new one is made only when a statement
    needs more than any before it."""

    def __init__(self, page: "_PageState"):
        self.page = page
        self.pool = {NUMBER: [], TEXT: []}
        self.used = {NUMBER: 0, TEXT: 0}

    def start_statement(self):
        self.used = {NUMBER: 0, TEXT: 0}
        self.page.statements += 1

    def take(self, kind: str, number: int) -> str:
        """Returns the next temporary of `kind` that this statement has not
        used, and records the statement as the temporary's use
        (_PageState.uses)."""
        pool = self.pool[kind]
        if self.used[kind] == len(pool):
            pool.append(self.page.variable(TEMPORARY_PREFIX, kind, number))
        self.used[kind] += 1
        temporary = pool[self.used[kind] - 1]
        self.page.uses[temporary] = self.page.statements
        return temporary


def _kinds_of_value(in_program: bool) -> str:
    """Returns the list, for a message about an unknown name, of what a name
    that gives a value can be. program.nx cannot have locals, so its list
    leaves them out."""
    return ("a constant, an int variable, or a system variable" if in_program
            else "a constant, a local, an int variable, or a system variable")


class _Emitter:
    """Compiles one statement: collects the lines that compute its parts."""

    def __init__(self, temporaries, indent: str, number: int, variables=frozenset()):
        self.temporaries, self.indent, self.number = temporaries, indent, number
        self.variables = variables     # program.nx's int variables
        # With two calls or more in a statement, a result is copied at once:
        # a later call could overwrite it.
        self.copy_results = False
        # Whether a method call is written unchanged as an operand of a
        # number's chain (see `chain`). When this is False, the call is
        # computed into a temporary first. That is needed among another
        # call's arguments, where the Nextion Editor rejects a call, and in
        # an index, where a call has not been tried in the Nextion Editor.
        self.calls_stay_as_written = True
        # Whether a line of this emitter contains a method call as written.
        # A for line cannot contain one (_EventCompiler.for_head).
        self.wrote_a_call = False
        self.lines = []     # Editor code, indentation included

    def part(self, indent: str) -> "_Emitter":
        """Returns an emitter for a part of this statement, at another indentation."""
        part = _Emitter(self.temporaries, indent, self.number, self.variables)
        part.copy_results = self.copy_results
        part.calls_stay_as_written = self.calls_stay_as_written
        return part

    def add_part(self, part: "_Emitter"):
        """Adds the lines of `part`, an emitter returned by the method
        `part`, after this emitter's own."""
        self.lines += part.lines
        self.wrote_a_call = self.wrote_a_call or part.wrote_a_call

    def emit(self, code: str, extra_indent: str = ""):
        self.lines.append(self.indent + extra_indent + code)

    def temporary(self, kind: str) -> str:
        if self.temporaries is None:
            raise NxwrightError("this line requires a temporary variable, which program.nx "
                                "cannot have. Split it into simpler steps.", line=self.number)
        return self.temporaries.take(kind, self.number)

    @property
    def codec(self):
        """The project's encoding, or None in program.nx, which has no
        temporaries to put a text in (compile_page)."""
        return None if self.temporaries is None else self.temporaries.page.codec

    def atom(self, expression, in_condition: bool = False,
             read_byte_by_byte: bool = False) -> str:
        """Returns the Editor text of a literal, local, or reference. In a
        condition, which holds no arithmetic, an index with arithmetic is
        computed into a temporary first, and so is a text the Editor
        refuses there (_refused_in_condition). With `read_byte_by_byte`, the
        literal is a command's argument that the Nextion Editor reads byte
        by byte. A text it would read to another end then goes into a text
        temporary too (code_checks.misread_byte_by_byte), with room for it
        (emit_assignment)."""
        if isinstance(expression, Literal):
            if ((in_condition and _refused_in_condition(expression, self.codec))
                    or (read_byte_by_byte and misread_byte_by_byte(expression.text, self.codec))):
                target = self.temporary(TEXT)
                self.emit_assignment(target, TEXT, "=", [(None, expression.text)])
                return target
            return expression.text
        if isinstance(expression, Local):
            return expression.variable
        name, index = expression.parts[0]
        if (len(expression.parts) == 1 and index is None and name not in EDITOR_SYSTEM_VARIABLES
                and name not in self.variables):
            # A value is a constant, a local, a system variable, or an attribute.
            if name in EDITOR_PROGRAM_VARIABLES:
                raise NxwrightError(UNDECLARED_PROGRAM_VARIABLE % name, line=self.number,
                                    fix={"kind": "declare", "variable": name})
            raise NxwrightError("unknown name `%s`: not %s"
                                % (name, _kinds_of_value(self.temporaries is None)),
                                line=self.number)
        parts = []
        for name, index in expression.parts:
            if index is None:
                parts.append(name)
            else:
                if kind_of(index, self.number) != NUMBER:
                    raise NxwrightError("an index must be a number", line=self.number)
                with self.calls_computed_first():
                    inner = (self.value(index) if in_condition
                             else _render_chain(self.chain(index)))
                parts.append("%s[%s]" % (name, inner))
        return ".".join(parts)

    def value(self, expression, in_condition: bool = False,
              read_byte_by_byte: bool = False) -> str:
        """Returns an operand holding the value: the expression itself when it
        is atomic, else a temporary computed first. `read_byte_by_byte` is
        as atom takes it."""
        if _is_atomic(expression):
            return self.atom(expression, in_condition, read_byte_by_byte)
        if isinstance(expression, Call):
            kind = kind_of(expression, self.number)
            result = self.call(expression)
            if not self.copy_results:
                return result
            target = self.temporary(kind)
            self.emit(target + "=" + result)
            return target
        if isinstance(expression, MethodCall):
            call = self.method_call(expression)
            target = self.temporary(NUMBER)
            self.emit(target + "=" + call)
            return target
        if isinstance(expression, Conditional):
            return self.conditional(expression)
        kind = kind_of(expression, self.number)
        chain = self.chain(expression)
        target = self.temporary(kind)
        self.emit_assignment(target, kind, "=", chain)
        return target

    def joins_a_chain(self, expression) -> bool:
        """Whether `expression` is written unchanged as an operand of a
        number's chain: a literal, a local, a reference, or a method call
        where calls stay as written (calls_stay_as_written)."""
        return _is_atomic(expression) or (isinstance(expression, MethodCall)
                                          and self.calls_stay_as_written)

    def operand(self, expression) -> str:
        """Returns `expression` in strict Nextion syntax. `expression` must
        be an operand that joins a chain (joins_a_chain)."""
        if isinstance(expression, MethodCall):
            self.wrote_a_call = True
            return self.method_call(expression)
        return self.atom(expression)

    def chain(self, expression) -> list:
        """Returns a chain (see _render_chain) that computes the expression.
        A method call is an operand of a number's chain, as in
        `x.val=2+fs0.open(t0.txt)`."""
        kind = kind_of(expression, self.number)
        if kind == TEXT:
            return self.text_chain(expression)
        if self.joins_a_chain(expression):
            return [(None, self.operand(expression))]
        if isinstance(expression, (Call, Conditional, MethodCall)):
            return [(None, self.value(expression))]
        if isinstance(expression, Unary):
            # The Editor refuses "-x"; "0-x" starts a chain the same way.
            return [(None, "0"), ("-", self.value(expression.operand))]
        left, right = expression.left, expression.right
        if self.joins_a_chain(right):
            return self.chain(left) + [(expression.operator, self.operand(right))]
        contains_a_method_call = _count_calls(left, methods=True) > _count_calls(left)
        if contains_a_method_call and _count_calls(right, methods=True):
            # The right side is computed on lines of its own, before the
            # statement's last line. A method call left as written on the
            # left would run on that last line, after the right side's
            # calls. So the left side's calls are computed into temporaries
            # before the right side, which keeps the calls in the order
            # written.
            with self.calls_computed_first():
                left_chain = self.chain(left)
            return left_chain + [(expression.operator, self.value(right))]
        if expression.operator in _NUMBER_COMMUTATIVE and self.joins_a_chain(left):
            # `a+b*c` becomes `b*c+a`, with no temporary.
            return self.chain(right) + [(expression.operator, self.operand(left))]
        return self.chain(left) + [(expression.operator, self.value(right))]

    def method_call(self, call: MethodCall) -> str:
        """Returns a method call used as a value, in strict Nextion syntax,
        such as `fs0.read(t0.txt,n0.val+1,2)`, after emitting the lines
        that compute its arguments. Raises NxwrightError if the name is not
        a method of the component's type, or if the arguments are not the
        ones the method takes.

        The Nextion Editor 1.68.2 rejects joined texts and another call
        among a call's arguments, so those are computed into a temporary
        first. It compiles arithmetic in a number argument of a file
        stream's call, so that arithmetic is written unchanged. A data
        record's arguments are compiled by data_record_operands, the same
        way as when the call is on its own line."""
        method = call.name.rpartition(".")[2]
        if not is_method(call.type_name, method):
            raise NxwrightError("`%s` is not a method, it cannot be called" % call.name,
                                line=self.number)
        with self.calls_computed_first():
            if call.type_name == "data-record":
                operands = self.data_record_operands(call.name, method, call.arguments)
            else:
                count = METHOD_ARGUMENT_COUNTS.get(call.type_name, {}).get(method)
                if count is not None and len(call.arguments) != count:
                    raise NxwrightError(method_count_refusal(call.name, count), line=self.number)
                operands = [self.value(argument)
                            if kind_of(argument, self.number) == TEXT or _is_atomic(argument)
                            else _render_chain(self.chain(argument))
                            for argument in call.arguments]
        return "%s(%s)" % (call.name, ",".join(operands))

    @contextmanager
    def calls_computed_first(self):
        """For the length of a `with` block, makes the emitter compute every
        method call into a temporary first (calls_stay_as_written)."""
        stay, self.calls_stay_as_written = self.calls_stay_as_written, False
        try:
            yield
        finally:
            self.calls_stay_as_written = stay

    def data_record_operands(self, name: str, method: str, arguments: list) -> list:
        """Returns each argument of a call of a data record's method, in
        strict Nextion syntax, after emitting the lines that compute them.
        `name` is the call's name as written, such as d0.insert. The
        Nextion Editor takes each argument as one text or number
        (DATA_RECORD_ARGUMENTS), so an argument of more than one operand is
        computed into a temporary first. A number given for text becomes
        its digits, as in an assignment. Raises NxwrightError for the wrong
        number of arguments, and for text given for a number."""
        kinds = [TEXT if kind is str else NUMBER for kind in DATA_RECORD_ARGUMENTS[method]]
        if len(arguments) != len(kinds):
            raise NxwrightError(method_count_refusal(name, len(kinds)), line=self.number)
        operands = []
        for place, (argument, kind) in enumerate(zip(arguments, kinds), 1):
            given = kind_of(argument, self.number)
            if kind == NUMBER and given == TEXT:
                raise NxwrightError("argument %d of `%s` must be a number, not text"
                                    % (place, name), line=self.number)
            if kind == TEXT and given == NUMBER:
                text = self.temporary(TEXT)
                self.emit("covx %s,%s,0,0" % (self.value(argument), text))
                operands.append(text)
            else:
                operands.append(self.value(argument))
        return operands

    def text_chain(self, expression) -> list:
        """Returns the chain of a text expression. Joining is associative, so
        nested joins make one chain. A number in it is converted with covx first."""
        if isinstance(expression, (Call, Conditional)) and kind_of(expression, self.number) == TEXT:
            return [(None, self.value(expression))]
        if isinstance(expression, Binary) and kind_of(expression, self.number) == TEXT:
            left, right = self.text_chain(expression.left), self.text_chain(expression.right)
            return left + [("+", right[0][1])] + right[1:]
        if kind_of(expression, self.number) == NUMBER:
            source = self.value(expression)
            target = self.temporary(TEXT)
            self.emit("covx %s,%s,0,0" % (source, target))
            return [(None, target)]
        return [(None, self.atom(expression))]

    def assign(self, target: str, target_kind: str, operator: str, expression):
        """Emits `target operator expression`, after the lines that compute its
        parts. `target` is Editor text, such as t0.txt, and `target_kind` its kind."""
        kind = kind_of(expression, self.number)
        if target_kind == NUMBER and kind == TEXT:
            raise NxwrightError("text cannot be put in a number", line=self.number)
        if target_kind == TEXT and operator == "-=":
            # The Editor's "t0.txt-=n" removes the last n characters.
            if kind != NUMBER:
                raise NxwrightError("`-=` on text requires a number: it removes that many characters from the end", line=self.number)
            self.emit(target + "-=" + self.value(expression))
            return
        if target_kind == TEXT and operator not in ("=", "+="):
            raise NxwrightError("the operator `%s` cannot be used on text" % operator,
                                line=self.number)
        if target_kind == TEXT and kind == NUMBER:
            # A number becomes text through covx; adding it needs a temporary.
            source = self.value(expression)
            if operator == "=":
                self.emit("covx %s,%s,0,0" % (source, target))
                return
            text = self.temporary(TEXT)
            self.emit("covx %s,%s,0,0" % (source, text))
            self.emit(target + "+=" + text)
            return
        chain = self.chain(expression)
        if target_kind == TEXT and _names_target_unsafely(target, operator, chain):
            temporary = self.temporary(TEXT)
            self.emit_assignment(temporary, TEXT, "=", chain)
            chain = [(None, temporary)]
        if operator == "=":
            self.emit_assignment(target, target_kind, "=", chain)
            return
        if len(chain) > 1 and not same_as_editor(operator[:-1], chain, target_kind):
            # The Editor reads `x-=a+b` as `(x-a)+b`: compute `a+b` first.
            temporary = self.temporary(kind)
            self.emit_assignment(temporary, kind, "=", chain)
            chain = [(None, temporary)]
        self.emit_assignment(target, target_kind, operator, chain)

    def emit_assignment(self, target: str, kind: str, operator: str, chain: list):
        """Emits `target operator chain`, where `target` is of `kind`. A text
        assignment with `=` or `+=`, and a number assignment, take as many
        lines as the Editor needs (_text_assignment_lines,
        number_assignment_in_steps). When a text temporary, or a shared text
        variable that keeps a local, a parameter, or a result, is given quoted
        texts of more than 255 bytes, it gets room for them (_room_for)."""
        if (kind == TEXT and self.temporaries is not None
                and target.startswith((TEMPORARY_PREFIX, SHARED_PREFIX))):
            # With +=, the text already in the variable stays, and counts as
            # filling the variable's room.
            parts = ([(None, target)] if operator == "+=" else []) + chain
            page = self.temporaries.page
            # Each part counts at the room of its current use, not at the
            # most room the page gives it.
            room = _room_for(parts, self.codec, page.use_rooms_now())
            if room is not None:
                page.make_room(target, room)
            # The warning looks only at what the statement adds. Any += may
            # cut the text already in the variable, whatever it adds, so that
            # alone gives no warning.
            components = [(operand, page.text_limits[operand]) for _, operand in chain
                          if operand in page.text_limits]
            generated = [(operand, page.uses.get(operand)) for _, operand in chain
                         if operand.startswith((TEMPORARY_PREFIX, SHARED_PREFIX))]
            if components or generated:
                page.cut_candidates.append(_CutCandidate(
                    page.current_file, self.number, page.current_owner, target,
                    sum(_stored_size(operand, self.codec) for _, operand in chain
                        if operand.startswith('"')),
                    components, generated))
        if kind == TEXT and operator in ("=", "+="):
            for line in _text_assignment_lines(target, operator, chain):
                self.emit(line)
        elif kind == NUMBER and _utf8_size(target + operator + _render_chain(chain)) > LONGEST_LINE:
            self.number_assignment_in_steps(target, operator, chain)
        else:
            self.emit(target + operator + _render_chain(chain))

    def number_assignment_in_steps(self, target: str, operator: str, chain: list):
        """Emits the number assignment `target operator chain`, which is
        longer than LONGEST_LINE, in lines that each fit. A number temporary
        takes as much of the chain's start as fits, then the next part after
        itself, until the rest fits after `target=`. The Editor computes a
        chain from left to right, so its start is a value of its own. A
        compound assignment is split as the Editor reads it, the target first:
        `x-=a+b` is `x=x-a+b`. In program.nx, which has no temporaries, this
        raises NxwrightError (temporary)."""
        if operator != "=":
            chain = [(None, target), (operator[:-1], chain[0][1])] + chain[1:]
        temporary = self.temporary(NUMBER)
        head = temporary + "="
        while _utf8_size(target + "=" + _render_chain(chain)) > LONGEST_LINE:
            # Operands are names, numbers, temporaries, and method calls, so
            # two fit on a line. The exception is a call whose argument is a
            # very long quoted text. The build then rejects the line as too
            # long.
            count = 2
            while (count < len(chain)
                   and _utf8_size(head + _render_chain(chain[:count + 1])) <= LONGEST_LINE):
                count += 1
            self.emit(head + _render_chain(chain[:count]))
            chain = [(None, temporary)] + chain[count:]
        self.emit(target + "=" + _render_chain(chain))

    def call(self, call: Call) -> str:
        """Emits a call; returns its result variable ("" without a result).
        All arguments are computed before any parameter is set, so a call
        among them cannot overwrite one."""
        function = call.function
        operands = [Literal(self.value(argument), kind_of(argument, self.number))
                    if _count_calls(argument) else argument for argument in call.arguments]
        uses = self.temporaries.page.uses if self.temporaries is not None else {}
        for (_, kind), variable, operand in zip(function.parameters, function.parameter_variables,
                                                operands):
            if kind == NUMBER and kind_of(operand, self.number) == TEXT:
                raise NxwrightError("`%s` must be called with a number, not text"
                                    % function.name, line=self.number)
            # The argument is recorded under the function's use of the
            # parameter's variable. So its room counts where the function
            # reads the parameter (_PageState.uses).
            uses[variable] = function.name
            self.assign(variable, kind, "=", operand)
        # Last: an argument may have called another function of this hotspot.
        self.emit("%s=%d" % (function.which, function.index))
        self.emit("click %s,1" % function.hotspot)
        if function.result:
            uses[function.result_variable] = function.name
        return function.result_variable if function.result else ""

    def conditional(self, expression: Conditional) -> str:
        """Computes `condition ? then : otherwise` into a temporary of its
        kind, and returns the temporary. Each side's own lines are written
        inside its block, so only the chosen side is computed."""
        kind = kind_of(expression, self.number)
        condition = self.condition(expression.condition)
        target = self.temporary(kind)
        self.emit("if(%s)" % condition)
        self.emit("{")
        self.side(target, kind, expression.then)
        self.emit("}else")
        self.emit("{")
        self.side(target, kind, expression.otherwise)
        self.emit("}")
        return target

    def side(self, target: str, kind: str, expression):
        """Emits the lines setting `target` to one side of a conditional, one
        step further in."""
        part = self.part(self.indent + "  ")
        part.assign(target, kind, "=", expression)
        self.add_part(part)

    def condition(self, expression) -> str:
        """Returns the Editor text of a condition, after emitting the lines
        that compute its parts."""
        return self._condition(_normalize(expression, False, self.number))

    def _condition(self, expression) -> str:
        """Does what condition does, for a condition _normalize has rewritten."""
        if isinstance(expression, Binary) and expression.operator in _LOGIC:
            children = _flatten(expression, expression.operator)
            if any(_needs_computing(child, self.codec) for child in children[1:]):
                return self.short_circuit(expression.operator, children) + "==1"
            parts = []
            for child in children:
                if isinstance(child, Binary) and child.operator in _LOGIC:
                    parts.append(self.flag(child) + "==1")
                else:
                    parts.append(self.comparison(child))
            return expression.operator.join(parts)
        return self.comparison(expression)

    def comparison(self, expression) -> str:
        """Returns `left operator right`, with each side computed first unless plain."""
        left_kind = kind_of(expression.left, self.number)
        if left_kind != kind_of(expression.right, self.number):
            raise NxwrightError("a comparison requires two numbers or two texts", line=self.number)
        if left_kind == TEXT and expression.operator not in ("==", "!="):
            raise NxwrightError("texts can only be compared with `==` and `!=`", line=self.number)
        sides = [self.value(expression.left, True), self.value(expression.right, True)]
        if left_kind == TEXT and self.temporaries is not None:
            self.fit_comparison(sides)
        return sides[0] + expression.operator + sides[1]

    def fit_comparison(self, sides: list):
        """Puts the quoted texts of a text comparison's `sides`, longest
        first, into text temporaries with room for them, until the line the
        Nextion Editor makes of the comparison fits LONGEST_LINE. It turns a
        comparison into `i <left>,<right>,<number>,0`, the two sides plus 7
        bytes (code_checks._check_comparison_lengths)."""
        for index in sorted((0, 1), key=lambda index: -_utf8_size(sides[index])):
            if _utf8_size(sides[0]) + _utf8_size(sides[1]) + 7 <= LONGEST_LINE:
                return
            if sides[index].startswith('"'):
                target = self.temporary(TEXT)
                self.emit_assignment(target, TEXT, "=", [(None, sides[index])])
                sides[index] = target

    def short_circuit(self, operator: str, children: list) -> str:
        """Computes `child && child ...` (or ||) into a number temporary
        holding 0 or 1, reaching each child only when the ones before it
        leave the result open."""
        target = self.temporary(NUMBER)
        self.emit(target + "=0")
        self._short_circuit_level(operator, children, target, self.indent)
        return target

    def _short_circuit_level(self, operator: str, children: list, target: str, indent: str):
        """Emits the `if` that tests the first of `children`. With `&&`, it
        holds the tests of the rest, and the last test sets `target` to 1.
        With `||`, it sets `target` to 1, and its `else` tests the rest."""
        part = self.part(indent)
        condition = part._condition(children[0])
        self.add_part(part)
        rest = children[1:]
        self.lines += [indent + "if(%s)" % condition, indent + "{"]
        if operator == "&&" and rest:
            self._short_circuit_level(operator, rest, target, indent + "  ")
        else:
            self.lines.append(indent + "  " + target + "=1")
        if operator == "||" and rest:
            self.lines += [indent + "}else", indent + "{"]
            self._short_circuit_level(operator, rest, target, indent + "  ")
        self.lines.append(indent + "}")

    def flag(self, expression) -> str:
        """Computes a condition into a number temporary holding 0 or 1."""
        condition = self._condition(expression)
        target = self.temporary(NUMBER)
        self.emit(target + "=0")
        self.emit("if(%s)" % condition)
        self.emit("{")
        self.emit(target + "=1", "  ")
        self.emit("}")
        return target


def _names_target_unsafely(target: str, operator: str, chain: list) -> bool:
    """True when a text assignment names its own target where the screen gets
    it wrong. The screen keeps the target's text and appends the other pieces,
    so only `t0.txt=t0.txt+...`, with the target once and first, comes out as
    written. With `+=`, any mention of the target goes wrong (checked in the Editor)."""
    places = [position for position, (_, operand) in enumerate(chain) if operand == target]
    if operator == "+=":
        return bool(places)
    return bool(places) and places != [0]


def same_as_editor(operator: str, chain: list, kind: str) -> bool:
    """True when the Editor computes a compound assignment as nxlang does.
    The Editor reads `x-=a+b` as `(x-a)+b`, nxlang as `x-(a+b)`. `operator`
    is the compound's operator without "=", `chain` its right side (see
    _render_chain), and `kind` the target's kind."""
    others = {item[0] for item in chain[1:]}
    if kind == TEXT or operator == "+":
        return others <= {"+", "-"} if kind == NUMBER else True
    return operator in ("*", "&", "|", "^") and others == {operator}


def _flatten(expression, operator: str) -> list:
    """Returns the operands that `operator` joins: `a && b && c` gives [a, b, c]."""
    if isinstance(expression, Binary) and expression.operator == operator:
        return _flatten(expression.left, operator) + _flatten(expression.right, operator)
    return [expression]


def _normalize(expression, negate: bool, number: int):
    """Returns a condition without "!", and with a plain number `n` written
    `n!=0`. `negate` is True inside an odd number of "!". A negated
    comparison is reversed: `!(a==b)` gives `a!=b`, and `!n` gives `n==0`.
    A negated `&&` becomes `||` of the negated sides, and the other way round."""
    if isinstance(expression, Unary) and expression.operator == "!":
        return _normalize(expression.operand, not negate, number)
    if isinstance(expression, Binary) and expression.operator in _LOGIC:
        operator = expression.operator
        if negate:
            operator = "||" if operator == "&&" else "&&"
        return Binary(operator, _normalize(expression.left, negate, number),
                      _normalize(expression.right, negate, number))
    if isinstance(expression, Binary) and expression.operator in _COMPARISONS:
        operator = _REVERSED[expression.operator] if negate else expression.operator
        return Binary(operator, expression.left, expression.right)
    if kind_of(expression, number) != NUMBER:
        raise NxwrightError("text cannot be used as a condition. Compare it, as in "
                            "`t0.txt != \"\"`", line=number)
    return Binary("==" if negate else "!=", expression, Literal("0", NUMBER))


class _PageState:
    """What every event of a page shares: its names and generated variables."""

    def __init__(self, page_name: str, component_names, program: ProgramNames, page_id: int = 0,
                 object_types: dict = None, codec: TextCodec = None, pages=None):
        self.page_name, self.page_id = page_name, page_id
        self.codec = codec      # the project's encoding, or None (compile_page)
        # {text as the code writes it, such as big.txt or page1.big.txt: its
        # most bytes}, and the texts that may be cut (compile_page, _cut_texts)
        self.text_limits, self.cut_candidates = {}, []
        # Events, functions, and statements that never run at once share text
        # variables. A variable's use is what is using it where the code is
        # being compiled: an event or a function, by its label (_owner_label),
        # or, for a temporary, its statement. uses is {variable, such as
        # __v0.txt: its current use}. use_rooms is {(variable, use): the room
        # that use needs, when over 255}.
        self.uses, self.use_rooms = {}, {}
        # How many statements have begun. It numbers each temporary's use.
        self.statements = 0
        # The file and the label (_owner_label) of the event or function
        # being compiled.
        self.current_file, self.current_owner = "", ""
        self.component_names = set(component_names)
        # {page: {name: type}}, a page's None while unknown (compile_page)
        self.object_types = object_types or {}
        # The names of the folder's pages, which a `page` command may open:
        # `pages`, or those `object_types` has. None where neither is given.
        self.pages = pages if pages is not None else (frozenset(self.object_types) or None)
        self.data_records = frozenset(      # which components are data records
            name for name, kind in (self.object_types.get(page_name) or {}).items()
            if _type_number(kind) == TYPES_BY_NAME["data-record"])
        self.constants = dict(program.constants)
        self.variables = program.variables
        self.functions = None   # {name: Function}; None where calls are not possible
        self.generated = []
        self.globals = []
        self.counters = {}      # {name prefix: how many components it has named}
        self.labels = 0         # how many functions' labels it has named
        self.pools = {}         # {call depth: _Temporaries}
        # The number of the next shared text variable of the event or
        # function being compiled; None outside one, where each gets a new one.
        self.next_shared = None

    def variable(self, prefix: str, kind: str, number: int) -> str:
        """Returns a generated variable, as code refers to it, such as __g0_3 or
        __s0.txt. A number is always a new program.s global, whatever `prefix`.
        A text temporary (`prefix` TEMPORARY_PREFIX) is a new variable
        component. Any other text is the next shared text variable, from
        shared_text."""
        if kind == NUMBER:
            name = GLOBAL_NAME % (self.page_id, len(self.globals))
            if len(name) > NAME_LIMIT:
                raise NxwrightError("page `%s` requires too many generated variables"
                                    % self.page_name, line=number)
            self.globals.append(name)
            return name
        if prefix == TEMPORARY_PREFIX:
            return self.generate(prefix, kind, number) + ".txt"
        return self.shared_text(number)

    def shared_text(self, number: int) -> str:
        """Returns the next shared text variable of the event or function being
        compiled, such as __v2.txt. Its component is made only when nothing
        compiled before needed that many."""
        made = self.counters.get(SHARED_PREFIX, 0)
        if self.next_shared is None:
            slot = made
        else:
            slot, self.next_shared = self.next_shared, self.next_shared + 1
        if slot == made:
            self.generate(SHARED_PREFIX, TEXT, number)
        name = "%s%d.txt" % (SHARED_PREFIX, slot)
        self.uses[name] = self.current_owner
        return name

    def start_owner(self, first: int):
        """Starts compiling an event or function whose shared text variables
        are numbered from `first`."""
        self.next_shared = first

    def end_owner(self) -> int:
        """Ends what start_owner started; returns the number after its last
        shared text variable."""
        after, self.next_shared = self.next_shared, None
        return after

    def label(self) -> str:
        """Returns a new name for a function's label, such as __l0. The
        functions of one depth compile into one event, their hotspot's, so
        one function's label may not share another's name. The names are
        numbered across the page, so none is shared in any hotspot."""
        name = "%s%d" % (LABEL_PREFIX, self.labels)
        self.labels += 1
        return name

    def temporaries(self, depth: int) -> "_Temporaries":
        """Returns the temporaries of the events and functions of call depth `depth`."""
        return self.pools.setdefault(depth, _Temporaries(self))

    def scratch(self) -> "_PageState":
        """Returns a copy for compiling code only to check it: what it generates
        is dropped."""
        other = copy.copy(self)
        other.generated, other.globals, other.counters, other.pools = [], [], {}, {}
        other.next_shared = None
        other.cut_candidates = []
        other.uses, other.use_rooms = dict(self.uses), dict(self.use_rooms)
        return other

    def generate(self, prefix: str, kind: str, number: int) -> str:
        """Returns the name of a new component to add to the page, `prefix`
        then a number, such as __f0."""
        count = self.counters.get(prefix, 0)
        self.counters[prefix] = count + 1
        name = "%s%d" % (prefix, count)
        if len(name) > NAME_LIMIT:
            raise NxwrightError("page `%s` requires too many generated variables"
                                % self.page_name, line=number)
        self.generated.append(Generated(name, kind))
        return name

    def text_rooms(self) -> dict:
        """Returns {temporary, as code names it, such as __s0.txt: its room}
        of the page's text variables."""
        return {variable.name + ".txt": variable.room for variable in self.generated
                if variable.kind == TEXT}

    def use_room(self, temporary: str, use=None) -> int:
        """Returns the room that the text variable `temporary`, such as
        __s0.txt, has for `use`: what the texts written into it for that use
        need, or TEXT_TEMPORARY_SIZE. `use` is its current use by default."""
        use = self.uses.get(temporary) if use is None else use
        return self.use_rooms.get((temporary, use), TEXT_TEMPORARY_SIZE)

    def use_rooms_now(self) -> dict:
        """Returns {text variable, such as __s0.txt: its room for its current
        use} (use_room). text_rooms gives the rooms for the whole page instead."""
        return {name: self.use_room(name) for name in self.text_rooms()}

    def make_room(self, temporary: str, room: int):
        """Gives the text temporary `temporary`, such as __s0.txt, room for
        `room` bytes, when it has less. A temporary serves many statements,
        so it keeps the most any of them needs. The room is also recorded for
        its current use (use_room)."""
        name = temporary.split(".")[0]
        variable = next(variable for variable in self.generated if variable.name == name)
        variable.room = max(variable.room, room)
        key = (temporary, self.uses.get(temporary))
        self.use_rooms[key] = max(self.use_rooms.get(key, 0), room)

    def check_new_name(self, name: str, number: int, what: str):
        """Raises NxwrightError when `name` cannot be given to a new `what`:
        "constant", "function", "parameter", or "local"."""
        if name.startswith(GENERATED_PREFIX):
            raise NxwrightError("%s `%s` may not start with `%s`, this prefix is "
                                "reserved" % (what, name, GENERATED_PREFIX), line=number)
        # A local or parameter may share a component's name: bare, the name is
        # the local; with a field, such as name.txt, it is the component. A
        # library function cannot know the components of the pages including it.
        may_shadow = what in ("local", "parameter")
        if ((name in self.component_names and not may_shadow) or name in EDITOR_SYSTEM_VARIABLES
                or name in _KEYWORDS or name in self.variables):
            raise NxwrightError("%s `%s` has the name of a component, variable, or "
                                "keyword" % (what, name), line=number)
        if name in self.constants:
            raise NxwrightError("`%s` already exists as a constant, it cannot be redefined" % name, line=number)
        if self.functions and name in self.functions:
            raise NxwrightError("`%s` already exists as a function, it cannot be redefined" % name, line=number)


class _Scope:
    """The names an event or function can use: its locals and parameters, and
    the page's constants and functions."""

    def __init__(self, page: _PageState):
        self.page, self.locals = page, {}

    def lookup(self, name: str):
        """Returns the Local or the constant's Literal that `name` stands for, or None."""
        return self.locals.get(name) or self.page.constants.get(name)

    def function(self, name: str, number: int) -> Function:
        if self.page.functions is None:
            raise NxwrightError("program.nx cannot call functions", line=number)
        if name not in self.page.functions:
            raise NxwrightError("unknown function `%s`" % name, line=number)
        return self.page.functions[name]


@dataclass(eq=False)
class _Block:
    """A block of code open while an event compiles. It records what to write
    when it closes, and the `break` and `continue` that may have run inside."""
    kind: str           # "if" (an if or else-if), "else", "while", "for", "switch", "case"
    recompute: list = field(default_factory=list)   # code to run again before the closing "}"
    # How many "}" to add when its if chain ends: one for each `else if`
    # written as `else { ... if`.
    extra: int = 0
    on_open: list = field(default_factory=list)     # code to run first inside the "{"
    braces: bool = True                 # False for a switch: no Editor block
    flag: str = ""                      # a loop's or switch's control variable
    # The jumps that may have run inside it, each as (control variable, the
    # loop or switch it leaves). `pending` holds those the next statement
    # must be guarded against: guard() puts it inside an `if` testing them.
    jumps: set = field(default_factory=set)
    pending: set = field(default_factory=set)
    guards: int = 0                     # those `if` blocks, closed with this block
    indent: str = ""
    switch: tuple = ()                  # a switch's (value, matched, no-case-matches) variables, and kind


def _read_constants(lines: list, page: _PageState):
    """Adds the `const` lines among `lines` [(number, text)] to the page's constants.
    Raises NxwrightError for a line that is not a constant, comment, or blank."""
    for number, text in lines:
        indent, code, _ = split_line(text, number)
        if not code:
            continue
        if not _CONST_LINE.match(code):
            raise NxwrightError("only `include` lines and constants can come before the "
                                "first event or function", line=number)
        name, value = _parse_constant(code, number)
        page.check_new_name(name, number, "constant")
        page.constants[name] = value


def _parse_constant(code: str, number: int) -> tuple:
    """Returns (name, Literal) of a `const` line."""
    _check_no_own_attribute(code, number, _IN_A_CONSTANT)
    tokens = tokenize(code, number)
    if len(tokens) < 4 or tokens[1][0] != "name" or tokens[2][1] != "=":
        raise NxwrightError("a constant is written `const NAME = <number or text>`", line=number)
    rest = tokens[3:]
    if len(rest) == 2 and rest[0][1] == "-" and rest[1][0] == "number":
        return tokens[1][1], Literal(editor_number("-" + rest[1][1]), NUMBER)
    if len(rest) == 1 and rest[0][0] == "number":
        return tokens[1][1], Literal(editor_number(rest[0][1]), NUMBER)
    if len(rest) == 1 and rest[0][0] == "string":
        return tokens[1][1], Literal(rest[0][1], TEXT)
    raise NxwrightError("a constant's value must be a number or text", line=number)


# Where nxlang rejects the form '&name&': outside an event of an object,
# which replaces it before its lines are compiled (compile_page). A
# function's body runs from a hotspot nxlang adds, so the form would give the
# hotspot's attributes. A constant's text reaches every line that uses the
# constant, a function's too.
_IN_A_FUNCTION = "cannot be used in a function"
_IN_A_CONSTANT = "cannot be used in a constant"
_IN_NO_EVENT = "can only be used in an object's event"


def _with_owner(lines: list, owner) -> tuple:
    """Returns an event's lines, [(line number, text)], with the form
    '&name&' replaced in each line's code part by `owner`'s ID or attribute,
    in a quoted text too, as the Nextion Editor reads it
    (with_own_attributes), and {line number: (code as written, code as
    read)} of the lines it changed. Every line is replaced before any is
    compiled, so that what reads lines ahead, such as a switch's case labels,
    reads them replaced."""
    replaced, written = [], {}
    for number, text in lines:
        indent, code, comment = split_line(text, number)
        read = with_own_attributes(code, owner)
        if read != code:
            written[number] = (code, read)
            text = indent + read + comment
        replaced.append((number, text))
    return replaced, written


def _check_no_own_attribute(code: str, number: int, where: str):
    """Raises NxwrightError for a line's code part using the form '&name&',
    in a quoted text too, saying why it is refused `where`: _IN_A_FUNCTION,
    _IN_A_CONSTANT, or _IN_NO_EVENT. The Editor would replace it by an
    attribute of the object whose event holds the line."""
    if OWN_ATTRIBUTE.search(code):
        raise NxwrightError("the form `'&name&'` %s. Use the object's name, as in `n0.val`."
                            % where, line=number)


def _check_array_attributes(code: str, number: int):
    """Raises NxwrightError if the name after a component reached through
    `b[]` is not an attribute of any component type, as in `b[1].foo` or
    `p[0].b[1].foo`. The Nextion Editor compiles any name after `b[]`, and
    the screen then sends the error code 0x1A when the code runs. This
    check does not look for the component that the index reaches, so a
    name passes if at least one type has it. When the index is a number,
    the build's checks later find that component, and check the name
    against it (code_checks.ObjectNames.ids). A name before a parenthesis
    is a method call, which has its own check (Parser.method_call)."""
    bare = STRING_LITERAL.sub('""', code)
    for array in _SCREEN_ARRAY.finditer(bare):
        end = _after_closing_bracket(bare, array.end())
        attribute = _ATTRIBUTE_AFTER_ARRAY.match(bare, end) if end is not None else None
        if attribute and not some_type_has(attribute[1]):
            raise NxwrightError("`%s` is not an attribute of any component type" % attribute[1],
                                line=number)


def _after_closing_bracket(code: str, start: int):
    """Returns the place after the `]` that closes the `[` just before
    `start`, or None if the line does not close it. Brackets may be nested,
    as in `b[b[1].val]`."""
    depth = 1
    for place in range(start, len(code)):
        depth += {"[": 1, "]": -1}.get(code[place], 0)
        if depth == 0:
            return place + 1
    return None


def is_constant_line(text: str) -> bool:
    """True for a `const` line of program.nx or of a page's preamble."""
    return _CONST_LINE.match(text.lstrip(" \t")) is not None


def compile_page(page_name: str, component_names, program: ProgramNames, preambles: list,
                 events: dict, functions: dict = None, page_id: int = 0,
                 object_types: dict = None, owners: dict = None,
                 codec: TextCodec = None, text_limits: dict = None) -> CompiledPage:
    """Compiles a page's code, from its .nx file and the files it includes,
    into lines for the preprocessor. `program` is what program.nx declares.
    `preambles` is [(file, lines)]: each file's constants, the page's own
    file last. `events` is {(object, event): (file, [(line number, text)])}.
    `functions` is {name: (file, heading line number, heading, body lines)};
    those the page calls run in the Touch Press event of their depth's
    hotspot, and the page's Preinitialize event turns their touch off first.
    The others are checked only. `page_id` numbers the page's globals.
    `object_types` gives the types of the pages' objects, {page: {name:
    type}}, types as page files name them ("data-record"), as the build's
    checks hold them (code_checks.ObjectNames): the page's own at
    least, a page's None while unknown. A component's type gives the kind of
    its attributes (attribute_kind) and the methods that code can call as
    values (_Emitter.method_call), and the page's data records have their
    calls compiled (_EventCompiler.data_record_call). `owners` gives an
    event's owner, {(object, event): Owner}, the object whose event it is:
    its lines have the form '&name&' replaced before they are compiled, as
    the Nextion Editor reads them (_with_owner). An event without one, a
    function, and a constant refuse the form. `codec` is the project's
    encoding: a text the Nextion Editor would read to another end, by its
    bytes in that encoding, goes into a text temporary first
    (_refused_in_condition, _Emitter.atom). Without it, no text does.

    Raises NxwrightError naming the file and line of anything it cannot compile.
    """
    functions, owners = functions or {}, owners or {}
    page_file = preambles[-1][0] if preambles else page_file_stem(page_name) + ".nx"
    for name in component_names:
        if name.startswith(GENERATED_PREFIX):
            raise NxwrightError("component `%s` may not start with `%s`, this prefix is reserved"
                                % (name, GENERATED_PREFIX))
    for name in program.constants:
        if name in component_names:
            raise NxwrightError("program.nx constant `%s` has the name of a component of page `%s`"
                                % (name, page_name))
    page = _PageState(page_name, component_names, program, page_id, object_types, codec)
    page.text_limits = text_limits or {}
    for file, lines in preambles:
        with _naming(file):
            _read_constants(lines, page)
    page.functions = {}
    for name, (file, number, heading, _) in functions.items():
        with _naming(file):
            page.functions[name] = _declare_function(page, heading, number, file)
    # Each parameter was checked only against the functions declared before
    # its own: check it against all of them.
    for function in page.functions.values():
        for parameter, _ in function.parameters:
            if parameter in page.functions:
                raise NxwrightError("`%s` already exists as a function, it cannot be redefined"
                                    % parameter, file=function.file, line=function.number)
    callees = {name: _calls_in(lines, page.functions) for name, (_, _, _, lines) in functions.items()}
    _check_no_cycle(callees, page.functions)
    # A macro's click gives an object's ID, which each event's owner holds.
    objects = {owner.id: owner.name for owner in owners.values() if owner is not None}
    graph, called = _runs_during(page, events, functions, callees, program.macros, objects)
    order = _callees_first(graph, events, page.functions)
    depths, deepest_caller = _depths(graph, order)
    for name, function in page.functions.items():
        if name in called:
            _name_variables(page, function, NUMBER)
    hotspots = _place_functions(page, callees, depths)
    chain = _deepest_chain(depths, deepest_caller)
    _check_nesting(chain, events, page.functions)
    compiled = CompiledPage({}, functions={name: function for name, function in page.functions.items()
                                           if name in called},
                            deepest_chain=[_owner_label(owner) for owner in chain])
    # Each owner's shared text variables start after those of everything
    # that may run during it, so none of those can change them. Owners on
    # separate chains share variables.
    results, ends = {}, {}
    for owner in order:
        if isinstance(owner, _MacroRun):
            # A macro owns no variables: those of what runs during it come
            # before its caller's.
            ends[owner] = max((ends[runs] for runs in graph[owner]), default=0)
            continue
        page.start_owner(max((ends[runs] for runs in graph[owner]), default=0))
        page.current_owner = _owner_label(owner)
        if isinstance(owner, tuple):
            file, lines = events[owner]
            page.current_file = file
            with _naming(file):
                written = {}
                if owners.get(owner) is not None:
                    lines, written = _with_owner(lines, owners[owner])
                compiler = _EventCompiler(page, page.temporaries(depths[owner]), written=written)
                results[owner] = compiler.compile(lines)
        else:
            function = page.functions[owner]
            page.current_file = function.file
            with _naming(function.file):
                _name_variables(page, function, TEXT)
                compiler = _EventCompiler(page, page.temporaries(function.depth), function)
                results[owner] = compiler.compile(functions[owner][3])
        compiled.local_names[_owner_label(owner)] = compiler.local_names()
        ends[owner] = page.end_owner()
    for key, (file, _) in events.items():
        compiled.sources[key] = file
        compiled.events[key] = results[key]
    bodies = {}
    for name, function in compiled.functions.items():
        body = results[name]
        compiled.bodies[name] = body
        bodies.setdefault(function.hotspot, []).extend(
            [(function.number, "// " + function.signature),
             (function.number, "if(%s==%d)" % (function.which, function.index)),
             (function.number, "{")]
            + [(number, "  " + text) for number, text in body] + [(function.number, "}")])
    _check_uncalled(page, functions, called)
    for hotspot in hotspots:
        compiled.events[(hotspot, "down")] = bodies[hotspot]
    if hotspots:
        load = (page_name, "load")
        compiled.sources.setdefault(load, page_file)
        compiled.events[load] = ([(0, "tsw %s,0" % hotspot) for hotspot in hotspots]
                                 + compiled.events.get(load, []))
    compiled.generated = page.generated
    compiled.globals = page.globals
    compiled.cut_texts = _cut_texts(page, compiled.local_names)
    return compiled


def _cut_texts(page: "_PageState", local_names: dict) -> list:
    """Returns (file, line, message) for each text recorded during the
    compile (_CutCandidate) that may not fit in its variable's final room.
    The parts of a text may need the bytes of its quoted texts, the most
    bytes of each component's text, and the room of each generated variable
    for its use (use_room). A variable ends up with the most room that any
    statement gives it, so this is known only once the page is compiled.

    Only a text with a component's text among its parts, or a generated
    variable of more than TEXT_TEMPORARY_SIZE, is checked. Otherwise almost
    every join of short texts would give a warning. `local_names` is
    CompiledPage.local_names, which gives the nxlang names of the locals and
    parameters for the message."""
    rooms, found = page.text_rooms(), []
    for candidate in page.cut_candidates:
        room = rooms[candidate.target]
        parts = [(name, page.use_room(name, use)) for name, use in candidate.generated]
        long = [(name, part_room) for name, part_room in parts if part_room > TEXT_TEMPORARY_SIZE]
        if not candidate.components and not long:
            continue
        needed = (candidate.quoted + sum(most for _, most in candidate.components)
                  + sum(part_room for _, part_room in parts))
        if needed <= room:
            continue
        names = local_names.get(candidate.owner, {})
        rooms_of_parts = listed_in_words(
            ["`%s` has room for %d bytes" % component for component in candidate.components]
            + ["`%s` has room for %d bytes" % (names[name], part_room) if name in names
               and names[name] != "(result)" else "a hidden variable has room for %d bytes"
               % part_room for name, part_room in long])
        found.append((candidate.file, candidate.line,
                      "this text may be cut. It can be up to %d bytes long, since %s, and "
                      "nxlang keeps it in a variable with room for %d bytes. To keep it whole, "
                      "put it in a variable component whose `txt_maxl` is at least %d."
                      % (needed, rooms_of_parts, room, needed)))
    return found


def _check_uncalled(page: _PageState, functions: dict, called: set):
    """Compiles the functions the page does not call, in a copy of the page
    that is then dropped: they are checked, and generate nothing."""
    scratch = page.scratch()
    unused = [function for name, function in page.functions.items() if name not in called]
    # Their variables first: one may call another.
    for function in unused:
        _name_variables(scratch, function, NUMBER)
        _name_variables(scratch, function, TEXT)
    for function in unused:
        with _naming(function.file):
            _EventCompiler(scratch, scratch.temporaries(1), function).compile(
                functions[function.name][3])


@contextmanager
def _naming(file: str):
    """Puts the file's name before the line number of an error raised inside."""
    try:
        yield
    except NxwrightError as error:
        raise error.in_file(file) from None


def _reachable(start: set, callees: dict) -> set:
    """Returns `start` and every function they call, directly or not."""
    found, waiting = set(), list(start)
    while waiting:
        name = waiting.pop()
        if name not in found:
            found.add(name)
            waiting.extend(callees.get(name, ()))
    return found


def _clicks_in(lines: list, page: _PageState) -> set:
    """Returns the events that the `click` commands among `lines` run:
    (component, "down") for `click name,1`, (component, "up") for 0.

    Raises NxwrightError for a click that does not name its component and
    0 or 1: the build could not tell which event it runs.
    """
    clicked = set()
    for number, text in lines:
        code = split_line(text, number)[1].rstrip(" \t")
        if not re.match(r"click(\s|$)", code):
            continue
        match = _CLICK.fullmatch(code)
        if match is None or match[1] in page.constants:
            raise NxwrightError("`click` must be called with a component's name and 0 or 1, "
                                "as in `click b0,1`", line=number)
        clicked.add((match[1], "down" if match[2] == "1" else "up"))
    return clicked


def _runs_during(page: _PageState, events: dict, functions: dict, callees: dict, macros: dict,
                 objects: dict) -> tuple:
    """Returns {owner: what may run during it directly}, for each event and
    called function: the functions it calls, the events of this page its
    clicks run, and the macros it calls, and for each such macro what may
    run during it (_follow_macros). `macros` are macros.nx's {name: Macro},
    and `objects` the page's {ID: object name}. Also returns the names of
    the called functions. Every function's clicks are checked, called or not."""
    clicks = {}
    for name, (file, _, _, lines) in functions.items():
        with _naming(file):
            clicks[name] = _clicks_in(lines, page)
    graph = {}
    for key, (file, lines) in events.items():
        with _naming(file):
            graph[key] = _calls_in(lines, page.functions) | (_clicks_in(lines, page) & events.keys())
        graph[key] |= _macros_called_in(lines, macros)
    called = _reachable(set().union(*(graph[key] for key in events)) & page.functions.keys(), callees)
    graph.update({name: callees[name] | (clicks[name] & events.keys())
                  | _macros_called_in(functions[name][3], macros)
                  for name in page.functions if name in called})
    _follow_macros(graph, macros, objects, events)
    return graph, called


# A click in a macro: a component's ID, then 1 (Touch Press) or 0 (Touch
# Release). A macro gives a component by its ID alone (macros_source.py).
_MACRO_CLICK = re.compile(r"click\s+([0-9]+)\s*,\s*([01])")


def _code_of(lines: list):
    """Yields (line number, code) of `lines`, comments left out. A line
    that does not read is skipped: the build reports it where it compiles
    that line."""
    for number, text in lines:
        try:
            yield number, split_line(text, number)[1]
        except NxwrightError:
            continue


def _macros_called_in(lines: list, macros: dict) -> set:
    """Returns the macros of `macros`, {name: Macro}, that the `call` lines
    among `lines` run, as _MacroRun. A call of a macro the folder lacks runs
    none: the build's checks refuse it (code_checks.py)."""
    called = set()
    for _, code in _code_of(lines):
        if command_word(code) == "call":
            name = code[len("call"):].strip(" \t")
            if name in macros:
                called.add(_MacroRun(name, macros[name].file, macros[name].number))
    return called


def _follow_macros(graph: dict, macros: dict, objects, events: dict):
    """Adds to `graph` each macro that its owners call, directly or not,
    with what may run during it: the macros it calls, and the events its
    clicks run. A click gives the ID of an object of `objects`, {ID: object
    name}, the page whose code calls it; an ID it lacks runs nothing.
    `objects` is None for program.nx, which has no page.

    Raises NxwrightError, naming the macro's line, for a click whose ID or
    event is not a written number, as nxlang refuses such a click in its
    own code; and without a page, for any click."""
    waiting = [node for runs in list(graph.values()) for node in runs
               if isinstance(node, _MacroRun)]
    while waiting:
        node = waiting.pop()
        if node in graph:
            continue
        macro = macros[node.name]
        runs = _macros_called_in(macro.lines, macros)
        for number, code in _code_of(macro.lines):
            if not re.match(r"click(\s|$)", code):
                continue
            match = _MACRO_CLICK.fullmatch(code)
            if match is None:
                raise NxwrightError("`%s`: in a macro, `click` must be called with a "
                                    "component's ID and 0 or 1, as in `click 3,1`" % code,
                                    file=macro.file, line=number)
            if objects is None:
                raise NxwrightError("`%s`: macro `%s` is called from program.nx, which does "
                                    "not support clicks"
                                    % (code, node.name), file=macro.file, line=number)
            if int(match[1]) in objects:
                runs.add((objects[int(match[1])], "down" if match[2] == "1" else "up"))
        graph[node] = {item for item in runs if isinstance(item, _MacroRun) or item in events}
        waiting.extend(item for item in runs if isinstance(item, _MacroRun))


def _owner_label(owner) -> str:
    """Returns an event as component.event, a function as its name, and a
    macro as `macro <name>`."""
    if isinstance(owner, _MacroRun):
        return "macro %s" % owner.name
    return "%s.%s" % owner if isinstance(owner, tuple) else owner


def _owner_place(owner, events: dict, functions: dict) -> tuple:
    """Returns the file and line where an event, function, or macro starts, for errors."""
    if isinstance(owner, _MacroRun):
        return owner.file, owner.number
    if isinstance(owner, tuple):
        file, lines = events[owner]
        return file, lines[0][0] if lines else 0
    return functions[owner].file, functions[owner].number


def _callees_first(graph: dict, events: dict, functions: dict) -> list:
    """Returns the events and functions of `graph` {owner: what may run
    during it}, each after everything that may run during it.

    Raises NxwrightError when calls and clicks come back to an owner already
    running: it has one set of variables, which the second run would overwrite.
    Coming back to a macro is refused too: how deep it nests cannot be counted.
    """
    def refuse(cycle: list):
        owner = cycle[0]
        file, number = _owner_place(owner, events, functions)
        if isinstance(owner, _MacroRun):
            what = "macro `%s`" % owner.name
        elif isinstance(owner, tuple):
            what = "event `%s.%s`" % owner
        else:
            what = "function `%s`" % owner
        raise NxwrightError("%s calls itself (%s). nxlang forbids recursion."
                            % (what, " -> ".join(_owner_label(item) for item in cycle)),
                            file=file, line=number)
    return _depth_first(graph, lambda owner: sorted(graph[owner], key=_owner_label), refuse)


def _depth_first(nodes, edges, refuse_cycle) -> list:
    """Returns the nodes reached from `nodes`, depth first, each after every
    node it leads to. `edges(node)` gives those, in the order to follow
    them. Each node is visited once. A path that comes back to a node whose
    search is still open is a cycle: `refuse_cycle` is given that path, from
    the node back to itself, and raises."""
    order, state = [], {}

    def visit(node, path: list):
        if state.get(node) == "done":
            return
        if state.get(node) == "open":
            refuse_cycle(path[path.index(node):] + [node])
        state[node] = "open"
        for following in edges(node):
            visit(following, path + [node])
        state[node] = "done"
        order.append(node)
    for node in nodes:
        visit(node, [])
    return order


def _depths(graph: dict, order: list) -> tuple:
    """Returns {owner: its depth}, the most calls and clicks leading to it
    from an event that nothing runs, and {owner: the caller on that chain}."""
    depths = {owner: 0 for owner in order}
    deepest_caller = {}
    for owner in reversed(order):
        for runs in graph[owner]:
            if depths[owner] + 1 > depths[runs]:
                depths[runs] = depths[owner] + 1
                deepest_caller[runs] = owner
    return depths, deepest_caller


def _deepest_chain(depths: dict, deepest_caller: dict) -> list:
    """Returns the longest chain of owners, from an event that nothing runs
    to the deepest event or function, or [] for a page with no code."""
    deepest = max(depths, key=depths.get, default=None)
    if deepest is None:
        return []
    chain = [deepest]
    while chain[0] in deepest_caller:
        chain.insert(0, deepest_caller[chain[0]])
    return chain


def _check_nesting(chain: list, events: dict, functions: dict):
    """Refuses a chain of more than MOST_CALL_DEPTH calls and clicks: each
    nests one event, and `click` nests 9 at most. The error names the
    deepest event or function of the chain."""
    if len(chain) - 1 <= MOST_CALL_DEPTH:
        return
    file, number = _owner_place(chain[-1], events, functions)
    raise NxwrightError("too many calls and clicks in a chain: %d, and the limit is %d (%s)"
                        % (len(chain) - 1, MOST_CALL_DEPTH,
                           " -> ".join(_owner_label(owner) for owner in chain)),
                        file=file, line=number)


def _calls_in(lines: list, functions: dict) -> set:
    """Returns the names of the page's functions that `lines` call."""
    called = set()
    for number, text in lines:
        try:
            tokens = tokenize(split_line(text, number)[1], number)
        except NxwrightError:
            continue    # a command with unusual arguments: it calls nothing
        for position, (kind, name) in enumerate(tokens[:-1]):
            if kind == "name" and name in functions and tokens[position + 1][1] == "(":
                called.add(name)
    return called


def _longest_chains(names, callees: dict) -> dict:
    """Returns {name: the longest chain of `names` calling down to it, itself last}."""
    callers = {name: [caller for caller in names if name in callees.get(caller, ())]
               for name in names}
    chains = {}

    def chain(name: str) -> list:
        if name not in chains:
            longest = max((chain(caller) for caller in callers[name]), key=len, default=[])
            chains[name] = longest + [name]
        return chains[name]
    return {name: chain(name) for name in names}


def _place_functions(page: _PageState, callees: dict, depths: dict) -> list:
    """Gives each called function its call depth from `depths`, its depth's
    hotspot and "which function" global, and its index there; returns the
    hotspots in order.

    Raises NxwrightError for a call chain of more than MOST_CALL_DEPTH calls
    among all the functions, called or not, so that a library's functions are
    checked on every page. _check_nesting checks the page's own chains.
    """
    for name, chain in _longest_chains(list(page.functions), callees).items():
        if len(chain) > MOST_CALL_DEPTH:
            function = page.functions[name]
            raise NxwrightError("too many calls in a chain: %d, and the limit is %d (%s)"
                                % (len(chain), MOST_CALL_DEPTH, " -> ".join(chain)),
                                file=function.file, line=function.number)
    by_depth = {}
    for name, function in page.functions.items():
        if name in depths:
            function.depth = depths[name]
            by_depth.setdefault(function.depth, []).append(function)
    hotspots = []
    for depth in sorted(by_depth):
        hotspot = page.generate(HOTSPOT_PREFIX, HOTSPOT, by_depth[depth][0].number)
        which = page.variable("", NUMBER, by_depth[depth][0].number)
        for index, function in enumerate(by_depth[depth]):
            function.hotspot, function.which, function.index = hotspot, which, index
        hotspots.append(hotspot)
    return hotspots


def _declare_function(page: _PageState, heading: str, number: int, file: str) -> Function:
    """Reads a function heading; _name_variables names its variables."""
    match = FUNCTION_SIGNATURE.fullmatch(heading)
    if not match:
        raise NxwrightError("a function is written `function name(parameters):`, with "
                            "`-> number` or `-> text` before the `:` if it has a result",
                            line=number)
    name, parameter_text, result = match.groups()
    if page.functions and name in page.functions:
        raise NxwrightError("function `%s` is already defined" % name, line=number)
    page.check_new_name(name, number, "function")
    parameters = []
    for part in parameter_text.split(",") if parameter_text.strip() else []:
        parameter = PARAMETER.fullmatch(part)
        if not parameter:
            raise NxwrightError("a parameter is written `name: number` or `name: text`", line=number)
        if parameter[1] in [known for known, _ in parameters]:
            raise NxwrightError("parameter `%s` is already declared" % parameter[1], line=number)
        page.check_new_name(parameter[1], number, "parameter")
        parameters.append((parameter[1], parameter[2]))
    return Function(name, parameters, result, heading.strip()[:-1].rstrip(), number, file)


def _name_variables(page: _PageState, function: Function, kind: str):
    """Gives the function's parameters and result of `kind` their generated
    variables. Numbers get theirs before anything compiles. Text gets shared
    text variables when the function starts compiling, numbered with its own."""
    if not function.parameter_variables:
        function.parameter_variables = [""] * len(function.parameters)
    for index, (_, parameter_kind) in enumerate(function.parameters):
        if parameter_kind == kind:
            function.parameter_variables[index] = page.variable(SHARED_PREFIX, kind, function.number)
    if function.result == kind:
        function.result_variable = page.variable(SHARED_PREFIX, kind, function.number)


def _check_no_cycle(callees: dict, functions: dict):
    """Refuses functions calling themselves, directly or through others: each
    has one set of variables, which a second call would overwrite."""
    def refuse(cycle: list):
        name = cycle[0]
        raise NxwrightError("function `%s` calls itself (%s). nxlang forbids recursion."
                            % (name, " -> ".join(cycle)),
                            file=functions[name].file, line=functions[name].number)
    _depth_first(functions, lambda name: sorted(callees.get(name, ())), refuse)


def compile_program(lines: list, program: ProgramNames, pages=None) -> list:
    """Compiles program.nx's lines, its `const` lines left out (read them first
    with read_program_names). Its code cannot have locals or temporaries.
    With `pages`, the names of the folder's pages, a `page` command must
    give one of them, or a value (check_page_argument)."""
    page = _PageState("program", (), program, pages=pages)
    kept = [(number, text) for number, text in lines
            if not _CONST_LINE.match(split_line(text, number)[1])
            and not _INCLUDE_LINE.match(split_line(text, number)[1])]
    _check_program_macros(kept, program.macros)
    return _EventCompiler(page, None, allow_locals=False).compile(_declarations_first(kept))


def _declarations_first(lines: list) -> list:
    """Returns program.nx's `lines`, (line number, text), with each `int`
    line that follows other code moved right before the first line of other
    code, unindented, the `int` lines kept in order. The Nextion Editor
    takes an int only before program.s's other code. A starting value is a constant, so
    the move does not change what the line means, even out of a block.
    Comments and blank lines are not code."""
    codes = [split_line(text, number)[1] for number, text in lines]
    first = next((place for place, code in enumerate(codes)
                  if code and not _INT_LINE.match(code)), len(lines))
    after = list(zip(lines[first:], codes[first:]))
    return (lines[:first]
            + [(number, text.lstrip(" \t")) for (number, text), code in after
               if _INT_LINE.match(code)]
            + [line for line, code in after if not _INT_LINE.match(code)])


def _check_program_macros(lines: list, macros: dict):
    """Refuses what program.nx's `call` lines would run that the build cannot
    follow: a macro that clicks, directly or through the macros it calls,
    since program.nx has no page; calls coming back to a macro already
    running; and a chain of more than MOST_CALL_DEPTH."""
    # program.nx's code stands in as an event, labelled program.nx.
    root = ("program", "nx")
    events = {root: ("program.nx", lines)}
    graph = {root: _macros_called_in(lines, macros)}
    _follow_macros(graph, macros, None, events)
    depths, deepest_caller = _depths(graph, _callees_first(graph, events, {}))
    _check_nesting(_deepest_chain(depths, deepest_caller), events, {})


def read_program_names(lines: list, included: list = (), defines: dict = None) -> ProgramNames:
    """Returns the constants and `int` variables that program.nx's `lines`
    declare. The constants include those of the files program.nx includes,
    `included` [(file, lines)], and app.toml's `defines`, {name: int or
    str}. Errors name the file."""
    variables = set()
    with _naming("program.nx"):
        _read_int_names(lines, variables)
    page = _PageState("program", (), ProgramNames({}, frozenset(variables)))
    for file, file_lines in included:
        with _naming(file):
            _read_constants(file_lines, page)
    with _naming("program.nx"):
        _read_constants([(number, text) for number, text in lines
                         if _CONST_LINE.match(split_line(text, number)[1])], page)
    # Read after program.nx's own constants, so that a name clash is reported
    # on the define, with a message that says it comes from app.toml.
    with _naming("app.toml"):
        _read_defines(defines or {}, page)
    return ProgramNames(page.constants, frozenset(variables))


def _read_defines(defines: dict, page: "_PageState"):
    """Adds app.toml's `defines`, {name: int or str}, to the page's
    constants. Each define is checked the same way as the line
    `const NAME = value`, with a text quoted and escaped the way code writes
    it. Raises NxwrightError naming the define."""
    for name, value in defines.items():
        try:
            if isinstance(value, str) and "\n" in value:
                raise NxwrightError("a quoted text cannot contain a line break")
            literal = (str(value) if isinstance(value, int) else '"%s"' % value.replace(
                "\\", "\\\\").replace('"', '\\"').replace("\r", "\\r"))
            _, constant = _parse_constant("const %s = %s" % (name, literal), None)
            page.check_new_name(name, None, "constant")
        except NxwrightError as error:
            raise NxwrightError("in `[defines]`, `%s`: %s" % (name, error.reason)) from None
        page.constants[name] = constant


def _read_int_names(lines: list, variables: set):
    """Adds the names that the `int` lines among `lines` declare to `variables`."""
    for number, text in lines:
        declared = declared_int_names(split_line(text, number)[1])
        for name in declared:
            if name.startswith(GENERATED_PREFIX):
                raise NxwrightError("int `%s` may not start with `%s`, this prefix "
                                    "is reserved" % (name, GENERATED_PREFIX),
                                    line=number)
        variables.update(declared)


class _EventCompiler:
    """Compiles the lines of one event, one function's body, or program.nx,
    keeping a stack of the blocks open at each line."""

    def __init__(self, page: _PageState, temporaries, function: Function = None,
                 allow_locals: bool = True, written: dict = None):
        self.page, self.temporaries, self.allow_locals = page, temporaries, allow_locals
        self.function = function    # the function whose body this is, or None
        # An event's lines whose form '&name&' its owner replaced: {line
        # number: (the code as written, the code as read)}. The message of an
        # error in the line gives both.
        self.written = written or {}
        self.scope = _Scope(page)
        if function:
            for (name, kind), variable in zip(function.parameters, function.parameter_variables):
                self.scope.locals[name] = Local(variable, kind)
        self.returned = False
        self.out = []
        # `stack` holds the open blocks. `pending` is a block whose head was
        # read, waiting for its "{" on the next line. After the "}" of an if
        # followed by else, `carry` is the "}" count (_Block.extra) the else takes over.
        self.stack, self.pending, self.carry = [], None, None
        self.carry_jumps = set()    # jumps of the closed blocks of the current if chain
        # A function's labels: {label as written: its name}, the labels
        # placed, and each goto as (line number, label).
        self.label_names, self.placed_labels, self.gotos = {}, set(), []

    def compile(self, lines: list) -> list:
        for position, (number, text) in enumerate(lines):
            self.line(number, text, lines[position + 1:])
        if self.pending or self.stack:
            raise NxwrightError("a block is not closed", line=lines[-1][0] if lines else 0)
        for number, label in self.gotos:
            if label not in self.placed_labels:
                raise NxwrightError("function `%s` has no label `%s`"
                                    % (self.function.name, label), line=number)
        if self.function and self.function.result and not self.returned:
            raise NxwrightError("function `%s` must end with `return`"
                                % self.function.name, line=self.function.number)
        return self.out

    def put(self, number: int, text: str):
        self.out.append((number, text))

    def put_lines(self, number: int, lines: list, comment: str):
        """Writes `lines`, compiled from the source line `number`, the last
        with that line's `comment`."""
        for line in lines[:-1]:
            self.put(number, line)
        self.put(number, lines[-1] + comment)

    def local_names(self) -> dict:
        """Returns {generated variable: nxlang name} of the locals and
        parameters the code declared, and of a function's result, named
        "(result)", which no nxlang name can be."""
        names = {local.variable: name for name, local in self.scope.locals.items()}
        if self.function is not None and self.function.result_variable:
            names[self.function.result_variable] = "(result)"
        return names

    def emitter(self, indent: str, number: int) -> _Emitter:
        """Returns an emitter for a new statement, which takes temporaries
        from the first again."""
        if self.temporaries is not None:
            self.temporaries.start_statement()
        return self.same_statement(indent, number)

    def same_statement(self, indent: str, number: int) -> _Emitter:
        """Returns an emitter for another part of the current statement."""
        return _Emitter(self.temporaries, indent, number, self.page.variables)

    def line(self, number: int, text: str, following: list):
        """Compiles one line. `following` holds the lines after it, for those
        that read ahead, such as a loop's head looking for `break`. For an
        error in a line whose form '&name&' was replaced, the message gives
        the line as written, then the line as read."""
        try:
            self._compile_line(number, text, following)
        except NxwrightError as error:
            lines = self.written.get(number)
            if lines is None or error.line != number:
                raise
            raise type(error)(message_with_both_lines(*lines, error.reason), line=number,
                              fix=error.fix) from None

    def _compile_line(self, number: int, text: str, following: list):
        indent, code, comment = split_line(text, number)
        _check_no_own_attribute(code, number, _IN_A_FUNCTION if self.function else _IN_NO_EVENT)
        _check_array_attributes(code, number)
        if self.pending is not None and code != "{":
            raise NxwrightError("expected `{` on the line after `if`, `while`, `for`, or `else`",
                                line=number)
        if not code:
            self.put(number, text)
            return
        if code == "{":
            if self.pending is None:
                raise NxwrightError("`{` must follow `if`, `while`, `for`, or `else`", line=number)
            block, self.pending = self.pending, None
            if block.braces:
                self.put(number, text)
            self.enter(block, number, indent)
            return
        rest = code
        if rest.startswith("}"):
            rest = rest[1:].lstrip(" \t")
            self.close(number, indent, comment if not rest else "", rest, following)
            if not rest:
                return
        opens = rest.endswith("{")
        if opens:
            rest = rest[:-1].rstrip(" \t")
        bare = STRING_LITERAL.sub("", rest)
        if "{" in bare or "}" in bare:
            raise NxwrightError("`{` and `}` go at the start or end of a line", line=number)
        head = _NAME.match(rest)
        word = head[0] if head else ""
        if word == "else":
            self.else_head(number, indent, rest, comment, opens)
            return
        if not opens and (_CASE_LABEL.fullmatch(rest) or _DEFAULT_LABEL.fullmatch(rest)):
            self.case_label(number, indent, rest, comment)
            return
        self.guard(number, indent)
        heads = rest[len(word):].lstrip(" \t").startswith("(")
        if word in ("if", "while", "for") and heads:
            self.head(number, indent, word, rest, comment, opens, following)
        elif word == "switch" and heads:
            self.switch_head(number, indent, rest, comment, opens, following)
        elif opens:
            raise NxwrightError("`{` can only end an `if`, `while`, `for`, or `else` line",
                                line=number)
        else:
            self.statement(number, indent, rest, comment, following)

    def close(self, number: int, indent: str, comment: str, rest: str, following: list):
        """Compiles a "}", closing the innermost block. `rest` is what follows
        it on its line, which only else may be."""
        if not self.stack:
            raise NxwrightError("`}` does not close a block", line=number)
        if self.stack[-1].kind == "case":
            self.close_case(number)
        block = self.stack.pop()
        for _ in range(block.guards):
            self.put(number, indent + "  }")
        for code in block.recompute:
            self.put(number, indent + "  " + code)
        if block.braces:
            self.put(number, indent + "}" + comment)
        elif comment:
            self.put(number, indent + comment.lstrip(" \t"))
        continues = rest.startswith("else") or (not rest and _next_is_else(following))
        if continues and block.kind != "if":
            raise NxwrightError("`else` must follow the block of an `if`", line=number)
        if rest and not rest.startswith("else"):
            raise NxwrightError("only `else` can follow `}` on its line", line=number)
        # Jumps that may have run inside leave the rest of the enclosing
        # blocks to skip, up to the loop or switch they leave.
        leaving = {jump for jump in block.jumps if jump[1] is not block}
        if continues:
            # The else block takes them over, and hands them on when it closes.
            self.carry, self.carry_jumps = block.extra, leaving
        else:
            for _ in range(block.extra):
                self.put(number, indent + "}")
            if leaving:
                self.stack[-1].jumps |= leaving
                self.stack[-1].pending |= leaving

    def guard(self, number: int, indent: str):
        """Before a statement: puts it inside an `if` when a jump may have run."""
        if not self.stack:
            return
        block = self.stack[-1]
        if block.kind == "switch":
            raise NxwrightError("code before the first `case` of a switch is not allowed", line=number)
        if block.pending:
            condition = "&&".join(sorted(flag + "==0" for flag, _ in block.pending))
            self.put(number, indent + "if(%s)" % condition)
            self.put(number, indent + "{")
            block.guards += 1
            block.pending = set()

    def head(self, number: int, indent: str, word: str, rest: str, comment: str, opens: bool,
             following: list):
        """Compiles the head of an if, while, or for. A loop holding its own
        `break` or `continue` gets a control variable."""
        tokens = tokenize(rest, number)[1:]
        brace = " {" if opens else ""
        flag = ""
        if word in ("while", "for") and any(_loop_jumps(following, opens)):
            self.need_page(number, "`break` and `continue`")
            flag = self.page.variable("_k", NUMBER, number)
        if word == "for":
            block = self.for_head(number, indent, tokens, comment, brace, flag)
        else:
            emitter = self.emitter(indent, number)
            condition = self.condition(tokens, number, emitter, flag)
            if flag:
                self.put(number, indent + flag + "=0")
            for line in emitter.lines:
                self.put(number, line)
            self.put(number, "%s%s(%s)%s%s" % (indent, word, condition, brace, comment))
            recompute = [line[len(indent):] for line in emitter.lines] if word == "while" else []
            block = _Block(word, recompute, flag=flag)
        if flag:
            block.on_open = [flag + "=0"]
        self.open(block, opens, number, indent)

    def for_head(self, number, indent, tokens, comment, brace, flag) -> _Block:
        """Compiles a for head into one Editor for line when it fits, else
        into its start and a while loop. Returns the block it opens."""
        start, condition_tokens, step_tokens = _split_for(tokens, number)
        # One statement: the three parts use different temporaries.
        init = self.emitter(indent, number)
        test = self.same_statement(indent, number)
        step = self.same_statement("", number)
        if start:
            self.statement_lines(start, number, init)
        condition = self.condition([("operator", "(")] + condition_tokens + [("operator", ")")],
                                   number, test, flag)
        if step_tokens:
            self.statement_lines(step_tokens, number, step)
        if (len(init.lines) <= 1 and not test.lines and len(step.lines) <= 1 and not flag
                and not init.wrote_a_call and not step.wrote_a_call
                and not _holds_semicolon_text(init.lines + [condition] + step.lines)):
            self.put(number, "%sfor(%s;%s;%s)%s%s" % (indent, "".join(init.lines)[len(indent):],
                                                      condition, "".join(step.lines), brace, comment))
            return _Block("for")
        # Some for heads cannot be written as one for line, such as a head
        # with a part that needs temporaries, with a text the Nextion Editor
        # rejects there, or with a method call in its start or step. The
        # Nextion Editor rejects a call in the step. It compiles the start
        # without the call's parentheses, so the screen does not run the
        # call.
        # A head of this kind becomes its start, then a while loop that runs
        # the step and recomputes the condition's parts at the end of each
        # pass. After a break, the step does not run, as in C.
        if flag:
            self.put(number, indent + flag + "=0")
        for line in init.lines + test.lines:
            self.put(number, line)
        self.put(number, "%swhile(%s)%s%s" % (indent, condition, brace, comment))
        steps = step.lines
        if flag and steps:
            steps = ["if(%s!=2)" % flag, "{"] + ["  " + line for line in steps] + ["}"]
        return _Block("while", steps + [line[len(indent):] for line in test.lines], flag=flag)

    def need_page(self, number: int, what: str):
        """Refuses `what` in program.nx, which has no page to hold its variables."""
        if self.temporaries is None:
            raise NxwrightError("%s cannot be used in program.nx" % what, line=number)

    def switch_head(self, number: int, indent: str, rest: str, comment: str, opens: bool,
                    following: list):
        """Compiles a switch head: puts its value in a variable of its own and
        sets its control variables. It reads its case labels ahead, to check
        them and, with a default, to know before the first case whether any
        case can match."""
        self.need_page(number, "`switch`")
        tokens = tokenize(rest, number)[1:]
        parser = Parser(_inside_parentheses(tokens, number), number, self.scope)
        expression = _whole_expression(parser)
        kind = kind_of(expression, number)
        emitter = self.emitter(indent, number)
        emitter.copy_results = _count_calls(expression) > 1
        value = self.page.variable(SHARED_PREFIX, kind, number)
        emitter.assign(value, kind, "=", expression)
        values, has_default = [], False
        for label_number, label in _switch_labels(following, opens):
            if _DEFAULT_LABEL.fullmatch(label):
                if has_default:
                    raise NxwrightError("a switch has at most one `default`", line=label_number)
                has_default = True
                continue
            case_value = self.case_value(label, label_number, kind)
            # Numbers compare by value in 32 bits, as C compares them: 1, 01,
            # and 0x1 are the same case, and so are -1 and 0xFFFFFFFF.
            same = int32(_number_value(case_value)) if kind == NUMBER else case_value
            if same in [int32(_number_value(known)) if kind == NUMBER else known
                        for known in values]:
                raise NxwrightError("case `%s` is already in this switch"
                                    % _CASE_LABEL.fullmatch(label)[1].strip(), line=label_number)
            values.append(case_value)
        flag, matched = (self.page.variable("_k", NUMBER, number) for _ in range(2))
        no_match = self.page.variable("_k", NUMBER, number) if has_default else ""
        for line in emitter.lines:
            self.put(number, line)
        self.put(number, indent + flag + "=0" + comment)
        self.put(number, indent + matched + "=0")
        if has_default:
            # default runs when no case can match: known before the first case.
            self.put(number, indent + no_match + "=1")
            for case_value in values:
                self.put(number, indent + "if(%s)" % self.case_test(number, indent, value,
                                                                     case_value))
                self.put(number, indent + "{")
                self.put(number, indent + "  " + no_match + "=0")
                self.put(number, indent + "}")
        block = _Block("switch", braces=False, flag=flag, switch=(value, matched, no_match, kind))
        self.open(block, opens, number, indent)

    def case_value(self, label: str, number: int, kind: str) -> str:
        """Returns the Editor text of a case's value: a number, text, or constant."""
        parser = Parser(tokenize(_CASE_LABEL.fullmatch(label)[1], number), number, self.scope)
        try:
            value = parser.whole_expression()
        except NotParsed:
            value = None
        if not isinstance(value, Literal) or value.text.startswith("@"):
            raise NxwrightError("a case must be a number, text, or a constant", line=number)
        if value.kind != kind:
            raise NxwrightError("the case's value and the switch's value must both be numbers, or both texts", line=number)
        return value.text

    def case_test(self, number: int, indent: str, value: str, case_value: str) -> str:
        """Returns the test of a case, `value==case_value`. A case's text
        the Editor refuses in a condition (_refused_in_condition) is put
        into a text temporary first, on lines of its own, with room for it
        (_Emitter.emit_assignment). So is one that makes the comparison too
        long for a line (_Emitter.fit_comparison)."""
        codec = None if self.temporaries is None else self.page.codec
        too_long = (self.temporaries is not None
                    and _utf8_size(value) + _utf8_size(case_value) + 7 > LONGEST_LINE)
        if not too_long and not _refused_in_condition(Literal(case_value, TEXT), codec):
            return "%s==%s" % (value, case_value)
        emitter = self.emitter(indent, number)
        target = emitter.temporary(TEXT)
        emitter.emit_assignment(target, TEXT, "=", [(None, case_value)])
        for line in emitter.lines:
            self.put(number, line)
        return "%s==%s" % (value, target)

    def case_label(self, number: int, indent: str, label: str, comment: str):
        """Compiles a case or default label: closes the case before it, and
        opens the `if` that runs its code once a case has matched."""
        if self.stack and self.stack[-1].kind == "case":
            self.close_case(number)
        if not self.stack or self.stack[-1].kind != "switch":
            raise NxwrightError("`case` and `default` can only be used in a switch", line=number)
        switch = self.stack[-1]
        value, matched, no_match, kind = switch.switch
        if _DEFAULT_LABEL.fullmatch(label):
            test = no_match + "==1"
        else:
            test = self.case_test(number, indent, value, self.case_value(label, number, kind))
        self.put(number, indent + "if(%s)%s" % (test, comment))
        self.put(number, indent + "{")
        self.put(number, indent + "  " + matched + "=1")
        self.put(number, indent + "}")
        # Its code runs once a case matched, falling through, until a jump.
        flags = sorted({flag for flag, _ in switch.jumps} | {switch.flag})
        self.put(number, indent + "if(%s)" % "&&".join([matched + "==1"]
                                                         + [flag + "==0" for flag in flags]))
        self.put(number, indent + "{")
        self.stack.append(_Block("case", indent=indent))
        # The jumps of earlier cases are tested above; none is pending here.
        switch.pending = set()

    def close_case(self, number: int):
        """Closes the current case's `if` blocks, and hands its jumps to the switch."""
        block = self.stack.pop()
        for _ in range(block.guards):
            self.put(number, block.indent + "  }")
        self.put(number, block.indent + "}")
        leaving = {jump for jump in block.jumps if jump[1] is not block}
        self.stack[-1].jumps |= leaving
        self.stack[-1].pending |= leaving

    def function_label(self, number: int, code: str) -> str:
        """Returns a function's label, or a goto in it, with the label
        renamed by _PageState.label. A label placed twice is refused here;
        a goto to a label the function lacks, once the function is read."""
        target = goto_label(code)
        label = target if target is not None else LABEL.fullmatch(code)[1]
        if target is not None:
            self.gotos.append((number, label))
        elif label in self.placed_labels:
            raise NxwrightError("function `%s` already has the label `%s`"
                                % (self.function.name, label), line=number)
        else:
            self.placed_labels.add(label)
        if label not in self.label_names:
            self.label_names[label] = self.page.label()
        name = self.label_names[label]
        return "goto " + name if target is not None else name + ":"

    def data_record_call(self, number: int, indent: str, call, comment: str):
        """Compiles a call of a data record's method on its own line, `call`
        matching DATA_RECORD_CALL. _Emitter.data_record_operands compiles
        its arguments."""
        name = "%s.%s" % (call[1], call[2])
        arguments = self.arguments(call[3], number)
        emitter = self.emitter(indent, number)
        emitter.copy_results = sum(_count_calls(argument) for argument in arguments) > 1
        operands = emitter.data_record_operands(name, call[2], arguments)
        emitter.emit("%s(%s)" % (name, ",".join(operands)))
        self.put_lines(number, emitter.lines, comment)

    def command_with_operands(self, number: int, indent: str, word: str, rest: str,
                              comment: str):
        """Compiles get, print, prints, or covx (ONE_OPERAND_FIRST), `rest`
        being its arguments. The Editor takes its first argument as one text
        or number, so one of more operands is computed into a temporary
        first. Its other numbers, prints' length and covx's length and form,
        the Editor takes as arithmetic, so they are written as such. A print
        of a text too long for one line is written as several prints of its
        parts, which send the same bytes (_cut_text). A print of joined texts
        is written as a print of each part, every part computed first, so
        that no temporary cuts the text short."""
        arguments = self.arguments(rest, number)
        emitter = self.emitter(indent, number)
        emitter.copy_results = sum(_count_calls(argument) for argument in arguments) > 1
        if (word == "print" and len(arguments) == 1 and isinstance(arguments[0], Binary)
                and kind_of(arguments[0], number) == TEXT):
            parts = [operand for _, operand in emitter.text_chain(arguments[0])]
            for part in parts:
                for piece in _cut_text(part, LONGEST_LINE - _utf8_size("print ")):
                    emitter.emit("print " + piece)
            self.put_lines(number, emitter.lines, comment)
            return
        # prints reads its text before a comma byte by byte.
        byte_by_byte = word in TEXTS_READ_BYTE_BY_BYTE and len(arguments) > 1
        operands = [emitter.value(argument, read_byte_by_byte=byte_by_byte)
                    if place == 0 else emitter.value(argument) if _is_atomic(argument)
                    else _render_chain(emitter.chain(argument))
                    for place, argument in enumerate(arguments)]
        if word == "print" and len(operands) == 1:
            for part in _cut_text(operands[0], LONGEST_LINE - _utf8_size("print ")):
                emitter.emit("print " + part)
        else:
            emitter.emit("%s %s" % (word, ",".join(operands)))
        self.put_lines(number, emitter.lines, comment)

    def xstr_text_computed(self, number: int, indent: str, code: str, comment: str) -> bool:
        """Compiles an xstr whose text, its last argument, is more than one
        operand, which the Editor refuses there: computes the text into a
        temporary first, as command_with_operands computes a first
        argument, and writes the other arguments as substitute_command
        writes them. Returns False, writing nothing, when the text is one
        operand as the build's check reads it (code_checks.is_one_operand):
        the line is then written as any other command, as before."""
        start = _last_argument_start(code)
        if start is None or is_one_operand(code[start:]):
            return False
        text = code[start:]
        try:
            expression = Parser(tokenize(text, number), number, self.scope).whole_expression()
        except NotParsed as error:
            raise NxwrightError(error.reason, line=error.line) from None
        if _is_negative_number(expression):
            return False
        emitter = self.emitter(indent, number)
        operand = emitter.value(expression)
        spaces = text[:len(text) - len(text.lstrip())]
        emitter.emit(self.substitute_command(code[:start], number) + spaces + operand)
        self.put_lines(number, emitter.lines, comment)
        return True

    def arguments(self, text: str, number: int) -> list:
        """Returns the expressions of `text`, a call's or a command's
        arguments, separated by commas: none when it is empty."""
        if not text.strip():
            return []
        parser = Parser(tokenize(text, number), number, self.scope)
        arguments = []
        try:
            arguments.append(parser.expression())
            while parser.peek() == ",":
                parser.take()
                arguments.append(parser.expression())
            parser.expect_end()
        except NotParsed as error:
            raise NxwrightError(error.reason, line=error.line) from None
        return arguments

    def jump(self, number: int, indent: str, word: str, comment: str):
        """Compiles `break` or `continue`: sets the control variable of the
        loop or switch it leaves; the code after it is skipped by guard()."""
        kinds = ("while", "for", "switch") if word == "break" else ("while", "for")
        target = next((block for block in reversed(self.stack) if block.kind in kinds), None)
        if target is None:
            raise NxwrightError("`%s` can only be used in a loop%s"
                                % (word, " or a switch" if word == "break" else ""), line=number)
        self.put(number, indent + "%s=%d" % (target.flag, 2 if word == "break" else 1) + comment)
        self.stack[-1].jumps.add((target.flag, target))
        self.stack[-1].pending.add((target.flag, target))

    def else_head(self, number: int, indent: str, rest: str, comment: str, opens: bool):
        """Compiles an else or else if line."""
        if self.carry is None:
            raise NxwrightError("`else` must follow the `}` of an `if`", line=number)
        extra, self.carry = self.carry, None
        jumps, self.carry_jumps = self.carry_jumps, set()
        brace = " {" if opens else ""
        tokens = tokenize(rest, number)[1:]
        if not tokens:
            self.put(number, indent + "else" + brace + comment)
            self.open(_Block("else", extra=extra, jumps=jumps), opens, number, indent)
            return
        if tokens[0][1] != "if":
            raise NxwrightError("expected `else` or `else if`", line=number)
        emitter = self.emitter(indent, number)
        condition = self.condition(tokens[1:], number, emitter)
        if not emitter.lines:
            self.put(number, "%selse if(%s)%s%s" % (indent, condition, brace, comment))
            self.open(_Block("if", extra=extra, jumps=jumps), opens, number, indent)
            return
        # Its parts must be computed between "else" and its "if", so the rest
        # of the chain nests inside an else block, closed when the chain ends.
        self.put(number, indent + "else")
        self.put(number, indent + "{")
        for line in emitter.lines:
            self.put(number, line)
        self.put(number, "%sif(%s)%s%s" % (indent, condition, brace, comment))
        self.open(_Block("if", extra=extra + 1, jumps=jumps), opens, number, indent)

    def open(self, block: _Block, opens: bool, number: int, indent: str):
        """Enters the block now when its head ends with "{", else waits for
        the "{" on the next line."""
        if opens:
            self.enter(block, number, indent)
        else:
            self.pending = block

    def enter(self, block: _Block, number: int, indent: str):
        """Starts a block, after its "{"."""
        block.indent = indent
        self.stack.append(block)
        for code in block.on_open:
            self.put(number, indent + "  " + code)

    def condition(self, tokens: list, number: int, emitter: _Emitter, flag: str = "") -> str:
        """Compiles a condition; with a loop's control variable `flag`, the
        condition first tests that no `break` ran."""
        parser = Parser(_inside_parentheses(tokens, number), number, self.scope)
        expression = _whole_expression(parser)
        if flag:
            expression = Binary("&&", Binary("!=", Literal(flag, NUMBER), Literal("2", NUMBER)),
                                expression)
        emitter.copy_results = _count_calls(expression) > 1
        return emitter.condition(expression)

    def statement(self, number: int, indent: str, code: str, comment: str, following: list):
        """Compiles a line that opens no block: an assignment, a call, var,
        return, break, continue, an `int` declaration, or a command."""
        word = _NAME.match(code)
        word = word[0] if word else ""
        if word == "const":
            raise NxwrightError("constants go at the top of the file, before the "
                                "first event", line=number)
        if word == "return":
            self.return_statement(number, indent, code, comment, following)
            return
        if code in ("break", "continue"):
            self.jump(number, indent, code, comment)
            return
        if word == "int":
            if self.allow_locals:
                # An event's or a function's line: program.nx alone has no locals.
                # The Nextion Editor rejected an int in an event ("Global variable
                # definitions must precede all code in the program.c").
                raise NxwrightError("`%s`: `int` declares a global in program.nx. For a local, "
                                    "write `var`." % code, line=number)
            self.put(number, indent + _int_line(code, self.page.constants, number) + comment)
            return
        if goto_label(code) is not None or LABEL.fullmatch(code):
            # A goto names a label, never a local or a constant to replace.
            # Labels outside a function are written as they are.
            written = self.function_label(number, code) if self.function is not None else code
            self.put(number, indent + written + comment)
            return
        if command_word(code) == "call":
            # A macro's name, never a local or a constant to replace. What
            # the macro runs is followed before compiling (_follow_macros).
            self.put(number, indent + code + comment)
            return
        call = DATA_RECORD_CALL.fullmatch(code)
        if call and call[1] in self.page.data_records:
            self.data_record_call(number, indent, call, comment)
            return
        command = command_word(code)
        if command == "page":
            self.check_page_argument(code, number)
        if command in COMPONENT_PLACES:
            code = self.component_arguments(command, code, number)
        if ((command in NUMBER_PLACES and command not in ONE_OPERAND_FIRST
             or command in READ_ONE_OPERAND_PLACES or command in CONDITIONAL_READ_PLACES)
                and self.computed_arguments(number, indent, command, code, comment)):
            return
        if command in ONE_OPERAND_FIRST:
            self.command_with_operands(number, indent, command, code[len(command):], comment)
            return
        if command == "xstr" and self.xstr_text_computed(number, indent, code, comment):
            return
        emitter = self.emitter(indent, number)
        try:
            tokens = tokenize(code, number)
        except NxwrightError:
            if _CALL_START.match(code):
                raise
            tokens = None   # not an expression: a command with unusual arguments
        lines = self.statement_lines(tokens, number, emitter, code) if tokens else None
        if lines is None:
            self.put(number, indent + self.substitute_command(code, number) + comment)
            return
        self.put_lines(number, lines, comment)

    def statement_lines(self, tokens: list, number: int, emitter: _Emitter, code: str = None):
        """Compiles an assignment, ++, --, or var; returns its lines, or None
        when `tokens` are a command. In a for header (no `code`), anything else is refused."""
        if tokens and tokens[0][1] == "var":
            return self.declare(tokens, number, emitter)
        parser = Parser(tokens, number, self.scope)
        calls = code is not None and _CALL_START.match(code) is not None
        try:
            target = parser.primary() if tokens and tokens[0][0] == "name" else None
            if isinstance(target, Call) and parser.at_end():
                # A call as a statement: its result, if any, is not used.
                emitter.copy_results = _count_calls(target) > 1
                emitter.call(target)
                return emitter.lines
            if isinstance(target, MethodCall) and parser.at_end():
                # A method call on its own line is a command: nxlang writes
                # it as it is, and the build checks it.
                raise NotParsed("a method call is not an assignment", line=number)
            operator = parser.peek()
            if target is None or not (operator == "=" or operator in COMPOUND_ASSIGNMENTS
                                      or operator in ("++", "--")):
                raise NotParsed("unexpected `%s`" % operator, line=number)
        except NotParsed as error:
            if calls:
                raise NxwrightError(error.reason, line=error.line) from None
            if code is None:
                raise NxwrightError("the start and the step of a `for` header must be assignments",
                                    line=number) from None
            return None
        parser.take()
        if isinstance(target, Literal):
            raise NxwrightError("a constant cannot be assigned", line=number)
        if isinstance(target, (Call, MethodCall)):
            raise NxwrightError("a call cannot be assigned to", line=number)
        target_text = emitter.atom(target)
        target_kind = kind_of(target, number)
        if operator in ("++", "--"):
            if not parser.at_end() or target_kind != NUMBER:
                raise NxwrightError("`%s` can only be used on a number, with nothing after it"
                                    % operator, line=number)
            emitter.emit(target_text + operator)
            return emitter.lines
        expression = _whole_expression(parser)
        emitter.copy_results = _count_calls(expression) + _count_calls(target) > 1
        emitter.assign(target_text, target_kind, operator, expression)
        return emitter.lines

    def return_statement(self, number: int, indent: str, code: str, comment: str,
                         following: list):
        function = self.function
        if function is None:
            raise NxwrightError("`return` can only be used in a function", line=number)
        if function.result is None:
            raise NxwrightError("function `%s` has no result to return"
                                % function.name, line=number)
        if self.stack or any(split_line(text, line)[1] for line, text in following):
            raise NxwrightError("`return` must be the last line of the function, "
                                "outside any block", line=number)
        parser = Parser(tokenize(code, number)[1:], number, self.scope)
        expression = _whole_expression(parser)
        emitter = self.emitter(indent, number)
        emitter.copy_results = _count_calls(expression) > 1
        emitter.assign(function.result_variable, function.result, "=", expression)
        self.put_lines(number, emitter.lines, comment)
        self.returned = True

    def declare(self, tokens: list, number: int, emitter: _Emitter) -> list:
        """Compiles `var name = <expression>`; returns its lines."""
        if not self.allow_locals:
            raise NxwrightError("program.nx cannot have locals", line=number)
        if len(tokens) < 4 or tokens[1][0] != "name" or tokens[2][1] != "=":
            raise NxwrightError("a local is written `var name = <expression>`", line=number)
        name = tokens[1][1]
        if name in self.scope.locals:
            raise NxwrightError("local `%s` is already declared" % name, line=number)
        self.page.check_new_name(name, number, "local")
        parser = Parser(tokens[3:], number, self.scope)
        expression = _whole_expression(parser)
        kind = kind_of(expression, number)
        local = Local(self.page.variable(SHARED_PREFIX, kind, number), kind)
        emitter.copy_results = _count_calls(expression) > 1
        emitter.assign(emitter.atom(local), kind, "=", expression)
        # Declared after its value, so "var x = x" cannot read itself.
        self.scope.locals[name] = local
        return emitter.lines

    def component_arguments(self, word: str, code: str, number: int) -> str:
        """Returns the command `code`, whose first word `word` is one of
        COMPONENT_PLACES, with the components it gives checked as nxlang
        checks every name. A name alone must be a component of the page or
        the page itself, a constant, a local, an int variable, a system
        variable, or a colour, which nxlang passes on in a command's
        arguments as written, as in `cls RED`.

        In program.nx, `b[i]` becomes `i` when `i` is a number or a name, so
        `vis b[1],0` becomes `vis 1,0`. The Nextion Editor refuses `b[1]` in
        program.s, but takes `1`. Both mean the component with ID 1 on the
        page that is showing: in the simulator, each hid it. Any other form
        is left to the build's checks."""
        arguments = command_arguments(code[len(word):])
        # program.nx alone is compiled without temporaries (compile_program).
        in_program = self.temporaries is None
        rewritten = False
        for place in COMPONENT_PLACES[word]:
            if place >= len(arguments):
                continue
            component = arguments[place].strip()
            array = SCREEN_ARRAY.fullmatch(component)
            if (in_program and array and not component.startswith("p[")
                    and re.fullmatch(r"[0-9]+|[A-Za-z_]\w*", array[1].strip())):
                arguments[place] = arguments[place].replace(component, array[1].strip())
                rewritten = True
                # The name written in its place is checked as any other.
                component = array[1].strip()
            if (re.fullmatch(r"[A-Za-z_]\w*", component)
                  and not self.is_value_name(component)
                  and component not in self.page.component_names
                  and (in_program or component != self.page.page_name)):
                if component in EDITOR_PROGRAM_VARIABLES:
                    raise NxwrightError(UNDECLARED_PROGRAM_VARIABLE % component, line=number,
                                        fix={"kind": "declare", "variable": component})
                # program.nx does not belong to any page, so its message does
                # not offer a component.
                raise NxwrightError("unknown name `%s`: not %s%s"
                                    % (component, "" if in_program else "a component of this page, ",
                                       _kinds_of_value(in_program)), line=number)
        # Joined again only when rewritten, as the split drops an empty
        # argument, which the line is otherwise written with.
        return code[:len(word)] + ",".join(arguments) if rewritten else code

    def is_value_name(self, name: str) -> bool:
        """Whether `name`, alone in a command's argument, gives a value: a
        constant, a local, an int variable, a system variable, or a colour."""
        return (self.scope.lookup(name) is not None or name in self.page.variables
                or name in EDITOR_SYSTEM_VARIABLES or name in EDITOR_COLOURS)

    def check_page_argument(self, code: str, number: int):
        """Raises NxwrightError if the `page` command in the line `code` has
        a name alone that `page` does not take
        (code_checks.refused_page_name). `page` takes a page's name as its
        whole argument, and otherwise only names that give a value
        (is_value_name). If the folder's pages are not known, nothing is
        checked."""
        pages = self.page.pages
        if pages is None:
            return
        name = refused_page_name(code[len("page"):].strip(), pages, self.is_value_name)
        if name is None:
            return
        if name in EDITOR_PROGRAM_VARIABLES:
            raise NxwrightError(UNDECLARED_PROGRAM_VARIABLE % name, line=number,
                                fix={"kind": "declare", "variable": name})
        raise NxwrightError(page_name_refusal(code, name, pages,
                                              _kinds_of_value(self.temporaries is None)),
                            line=number)

    def computed_arguments(self, number: int, indent: str, word: str, code: str,
                           comment: str) -> bool:
        """Compiles the command `code`, whose first word is `word`, when one
        of its arguments must be put in a temporary first. Three kinds of
        argument may need it:
          - an argument that takes a number (NUMBER_PLACES), given a value
            the Nextion Editor does not read, such as a minus before a
            name. `cls -x.val` becomes `__g0_0=0-x.val`, then `cls __g0_0`.
          - an argument the command only reads (READ_ONE_OPERAND_PLACES),
            given an expression or a minus before a name. `strlen t0.txt+"a",n0.val`
            becomes `__s0.txt=t0.txt+"a"`, then `strlen __s0.txt,n0.val`.
          - another argument the command only reads (CONDITIONAL_READ_PLACES),
            given a `? :`. `vis b0,x.val>1?1:0` becomes an if and an else
            that put 1 or 0 in `__g0_0`, then `vis b0,__g0_0`.

        wepo is the exception for texts. When wepo saves a text, it writes
        as many bytes as the text field has room for, plus one. A text
        temporary has room for 255 characters, so wepo would write 256
        bytes. So a text expression in wepo is left as written.

        Returns False, writing nothing, when no argument needs a temporary,
        or in program.nx, which has no temporaries. A value nxlang cannot
        read either, such as `cls 5a`, is also left as written. The build
        then refuses the line."""
        # program.nx alone is compiled without temporaries (compile_program).
        if self.temporaries is None:
            return False
        arguments = command_arguments(code[len(word):])
        number_places = NUMBER_PLACES.get(word, ())
        read_places = READ_ONE_OPERAND_PLACES.get(word, ())
        conditional_places = CONDITIONAL_READ_PLACES.get(word, ())
        emitter = None
        for place in number_places + read_places + conditional_places:
            if place >= len(arguments):
                continue
            text = arguments[place].strip()
            if not text:
                continue
            if place in conditional_places and "?" not in STRING_LITERAL.sub("", text):
                continue
            if place in number_places and (STRING_LITERAL.fullmatch(text)
                                           or chain_parts(text) is not None):
                continue
            # The Nextion Editor reads the text before a comma of these
            # commands byte by byte. A literal it would read to another end
            # goes into a temporary like an expression.
            byte_by_byte = (word in TEXTS_READ_BYTE_BY_BYTE and place < len(arguments) - 1
                            and misread_byte_by_byte(text, self.page.codec))
            if place in read_places and is_one_operand(text) and not byte_by_byte:
                continue
            try:
                expression = Parser(tokenize(text, number), number, self.scope).whole_expression()
            except (NotParsed, NxwrightError):
                continue
            if _is_negative_number(expression) or (word == "wepo"
                                                   and kind_of(expression, number) == TEXT):
                continue
            emitter = emitter or self.emitter(indent, number)
            arguments[place] = arguments[place].replace(
                text, emitter.value(expression, read_byte_by_byte=byte_by_byte))
        if emitter is None:
            return False
        emitter.emit(self.substitute_command(code[:len(word)] + ",".join(arguments), number))
        self.put_lines(number, emitter.lines, comment)
        return True

    def substitute_command(self, code: str, number: int) -> str:
        """Replaces locals and constants in a command's arguments, keeping its
        spacing. Their other values reach the Editor as written, so a
        conditional, which the Editor has not, is refused."""
        word = _NAME.match(code)
        start = word.end() if word else 0
        if "?" in STRING_LITERAL.sub("", code[start:]):
            # program.nx alone is compiled without temporaries, which a `? :`
            # requires in any argument.
            if self.temporaries is None:
                raise NxwrightError("`? :` cannot be used in program.nx", line=number)
            raise NxwrightError("`? :` cannot be used here", line=number)

        def replace(match) -> str:
            found = self.scope.lookup(match[2]) if match[2] else None
            if found is None:
                return match[0]
            return found.text if isinstance(found, Literal) else _Emitter(None, "", number).atom(found)

        bytes_only = word is not None and word[0] in BYTE_COMMANDS

        def number(match) -> str:
            # A minus right after an operand subtracts; any other is the number's sign.
            sign, written = match[1], match[2]
            if bytes_only and not written.startswith("0x"):
                return match[0]
            if sign and not minus_is_sign(match.string[:match.start()]):
                return sign + editor_number(written)
            return editor_number(sign + written)

        def arguments(part: str) -> str:
            return _COMMAND_NUMBER.sub(number, _COMMAND_NAME.sub(replace, part))
        return code[:start] + outside_strings(code[start:], arguments)


def editor_number(text: str) -> str:
    """Returns a number constant, as nxlang reads it, written so that the
    Editor's code reads it alike. `text` is decimal, or hexadecimal after
    0x, with or without a minus sign.

    nxlang reads numbers as C does, in 32 bits. The Editor reads hex digits
    in pairs, a byte each, and refuses hex past 32 bits or with a sign (the
    vendor's instruction set, rule 1.8, and compiling in the Editor). So a
    decimal number within 32 bits, and a hex one the Nextion Editor reads, is kept
    as written; otherwise:
      - a decimal number past 32 bits is written as its low 32 bits, as C
        keeps them: 4294967295 is -1, and 2147483648 is -2147483648;
      - hex past 32 bits keeps its low 32 bits, its last 8 digits, as C
        keeps them: 0x0100000005 is 0x00000005;
      - hex of an odd count of digits gains a leading zero: 0x1 is 0x01;
      - hex with a minus sign is written in decimal: -0x10 is -16, and
        -0xFFFFFFFF is 1, in 32 bits."""
    digits = text.lstrip("-")
    if not digits.startswith("0x"):
        value = int(text)
        return text if value == int32(value) else str(int32(value))
    digits = digits[2:]
    if int(digits, 16) > 0xFFFFFFFF:
        digits = digits[-8:]
    if len(digits) % 2:
        digits = "0" + digits
    if text.startswith("-"):
        return str(int32(-int(digits, 16)))
    return "0x" + digits


def _int_line(code: str, constants: dict, number: int) -> str:
    """Returns the `int` line `code` in a form the Nextion Editor accepts. The
    line changes where the Nextion Editor would misread or reject it:

    - Whitespace after `int` that contains a tab becomes one space. The
      Nextion Editor reads a tab after `int` as part of the name.
    - A starting value in hex, or in decimal past 32 bits, becomes a decimal
      number made from its low 32 bits (_int_starting_value).
      `int mask=0x8005` becomes `int mask=32773`, and `int all=4294967295`
      becomes `int all=-1`.
    - A space between a sign and its number is dropped: `int a=- 5` becomes
      `int a=-5`.
    - A starting value that is the name of one of `constants`,
      {name: Literal}, becomes that constant's value in decimal, because the
      Nextion Editor has no constants. With `const LIMIT = 5`,
      `int count=LIMIT` becomes `int count=5`, and `int back=-LIMIT` becomes
      `int back=-5`.

    Raises NxwrightError naming line `number` for any other starting value
    (_check_int_starts)."""
    _check_int_starts(code, constants, number)

    def constant_number(match) -> str:
        constant = constants.get(match[3])
        if constant is None:
            # _check_int_starts has already rejected a starting value that is
            # not a constant, so this name is not a starting value. It comes
            # from a malformed declaration, such as `int 5=x`. The line is
            # kept as written, and the build's check of the line then rejects
            # it.
            return match[0]
        value = _int_starting_value(constant.text)
        return match[1] + str(int32(-value) if match[2] == "-" else value)

    def decimal(match) -> str:
        sign, spaces, written = match[2].replace("+", ""), match[3], match[4]
        value = _int_starting_value(sign + written)
        if not written.startswith("0x") and value == int(sign + written) and not spaces:
            return match[0]
        return match[1] + str(value)
    spaced = _INT_START.sub("int ", code, count=1)
    return _INT_VALUE.sub(decimal, _INT_NAMED_VALUE.sub(constant_number, spaced))


def _check_int_starts(code: str, constants: dict, number: int):
    """Raises NxwrightError naming line `number` for a starting value of the
    `int` line `code` that nxlang cannot write as a number. nxlang accepts a
    whole number, in decimal or in hexadecimal, or one of `constants`,
    {name: Literal}, whose value is a number. Either can have a sign.

    The Nextion Editor accepts only a decimal number, so nxlang must be
    able to write the starting value as one. It cannot do that for
    arithmetic, because nxlang does not compute arithmetic itself, or for
    an `int` variable, because a variable has no value before the screen
    runs. A text, a constant whose value is a text, and a name that is not
    a constant, such as a misspelt constant, are rejected too."""
    for name, value in declared_ints(code):
        if value is None:
            continue
        form = _INT_START_VALUE.fullmatch(value)
        if form is None:
            raise NxwrightError("`%s`: the initial value of `%s` must be a whole number or a "
                                "constant" % (code, name), line=number)
        named = form[1]
        if named is None:
            continue
        if named not in constants:
            raise NxwrightError("`%s`: `%s` is not a constant. An int's initial value must be "
                                "a whole number or a constant." % (code, named), line=number)
        if constants[named].kind != NUMBER:
            raise NxwrightError("`%s`: the constant `%s` is text. An int's initial value must "
                                "be a number." % (code, named), line=number)


def _int_starting_value(text: str) -> int:
    """Returns the value an `int` of program.nx starts at, given its
    starting value `text` as nxlang reads it: decimal, or hex after 0x, with
    or without a minus sign, in 32 bits, as editor_number writes it."""
    return int32(_number_value(editor_number(text)))


def _number_value(text: str) -> int:
    """Returns the value of a number as written: decimal, or hexadecimal after 0x."""
    digits = text.lstrip("-")
    value = int(digits, 16) if digits.lower().startswith("0x") else int(digits, 10)
    return -value if text.startswith("-") else value


def _inner_lines(following: list, opens: bool):
    """Yields ([kinds of the blocks around it], line number, code) for each
    code line inside the block a head opens, `opens` telling whether its "{"
    is on the head's line. A kind is "loop", "switch", or "other"."""
    kinds, waiting, started = [], None, opens
    for number, text in following:
        code = split_line(text, number)[1]
        if not code:
            continue
        if not started:
            if code != "{":
                return
            started = True
            continue
        if code == "{":
            kinds.append(waiting or "other")
            waiting = None
            continue
        if code.startswith("}"):
            if not kinds:
                return
            kinds.pop()
            code = code[1:].lstrip(" \t")
            if not code:
                continue
        opens_line = code.endswith("{")
        if opens_line:
            code = code[:-1].rstrip(" \t")
        yield list(kinds), number, code
        word = _NAME.match(code)
        word = word[0] if word else ""
        heads = code[len(word):].lstrip(" \t").startswith("(")
        kind = ("loop" if word in ("while", "for") and heads else
                "switch" if word == "switch" and heads else
                "other" if word in ("if", "else") else None)
        if kind and opens_line:
            kinds.append(kind)
        elif kind:
            waiting = kind


def _loop_jumps(following: list, opens: bool) -> tuple:
    """Returns (whether a `break`, whether a `continue`) leaves the loop whose
    head comes just before `following`."""
    breaks = continues = False
    for kinds, _, code in _inner_lines(following, opens):
        if code == "break" and "loop" not in kinds and "switch" not in kinds:
            breaks = True
        if code == "continue" and "loop" not in kinds:
            continues = True
    return breaks, continues


def _switch_labels(following: list, opens: bool) -> list:
    """Returns [(line number, label)] of the `case` and `default` lines of a switch."""
    return [(number, code) for kinds, number, code in _inner_lines(following, opens)
            if not kinds and (_CASE_LABEL.fullmatch(code) or _DEFAULT_LABEL.fullmatch(code))]


def _next_is_else(following: list) -> bool:
    for number, text in following:
        code = split_line(text, number)[1]
        if code:
            return bool(re.match(r"else\b", code))
    return False


def _inside_parentheses(tokens: list, number: int) -> list:
    """Returns the tokens inside the parentheses that wrap all of `tokens`."""
    depth = 0
    for position, (kind, text) in enumerate(tokens):
        if kind == "operator" and text == "(":
            depth += 1
        elif kind == "operator" and text == ")":
            depth -= 1
        if depth == 0 and (position == 0 or position < len(tokens) - 1):
            raise NxwrightError("expected a condition in parentheses", line=number)
    if len(tokens) < 3:
        raise NxwrightError("expected a condition in parentheses", line=number)
    return tokens[1:-1]


def _split_for(tokens: list, number: int) -> list:
    """Returns the tokens of a for header's start, condition, and step."""
    parts, current, depth = [], [], 0
    try:
        inside = _inside_parentheses(tokens, number)
    except NxwrightError:
        raise NxwrightError("a `for` header is written `for (start; condition; step)`",
                            line=number) from None
    for kind, text in inside:
        if kind == "operator" and text in ("(", "["):
            depth += 1
        elif kind == "operator" and text in (")", "]"):
            depth -= 1
        if text == ";" and depth == 0:
            parts.append(current)
            current = []
        else:
            current.append((kind, text))
    parts.append(current)
    if len(parts) != 3:
        raise NxwrightError("a `for` header is written `for (start; condition; step)`", line=number)
    return parts
