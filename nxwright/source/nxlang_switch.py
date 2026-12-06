"""Switching the events of a page to nxlang (switch_events_to_nxlang)."""
from dataclasses import replace

from nxwright import NxwrightError
from nxwright.language.code_checks import ObjectNames, check_nxlang_only
from nxwright.language.code_lines import split_line
from nxwright.language.code_preprocessor import (Owner, preprocess_with_places,
                                                 with_own_attributes)
from nxwright.language.editor_code import editor_equivalent, keep_editor_meaning
from nxwright.language.nxlang import ProgramNames
from nxwright.language.resource_names import ResourceNames
from nxwright.project.device_settings import TextCodec
from nxwright.project.screen_models import ScreenModel
from nxwright.source.nx_files import event_blocks, with_end
from nxwright.source.page_source import (compile_nxlang_page, editor_code_of_block, page_nx_path,
                                         preprocess_compiled)


def switch_events_to_nxlang(events: str, page_name: str, names: ResourceNames,
                            component_names: list, program: ProgramNames,
                            object_types: dict = None, codec: TextCodec = None,
                            objects: ObjectNames = None, screen: ScreenModel = None) -> str:
    """Returns a page's .nx text switched to nxlang. keep_editor_meaning
    rewrites each line that nxlang would read differently.
    `object_types` gives the type of each page's objects,
    {page: {name: type}}, and `codec` the project's encoding. nxlang
    compiles the page with both (nxlang.compile_page).

    Raises NxwrightError when the switched text would not build to the same
    code as `events`. When `objects` is given, the function also raises the
    build's error for a line that builds in strict Nextion syntax but not
    in nxlang, such as `b[1].hig=5` when the component of ID 1 has no `hig`
    attribute (code_checks.check_nxlang_only). `objects` gives the names
    that the page's code may refer to, and `screen` is the folder's screen
    model, which those checks require.
    """
    page_path = page_nx_path(page_name)
    end = []
    blocks = event_blocks(events, page_path, end=end)
    chosen, editor = {}, {}
    for key, block in blocks.items():
        owner = Owner.among(key[0], component_names)
        editor[key] = editor_equivalent(
            _as_built(editor_code_of_block(block, page_name, names, owner), owner))
        chosen[key] = replace(block, lines=keep_editor_meaning(block.lines))
    if all(block.lines == chosen[key].lines for key, block in blocks.items()):
        text = events
    else:
        text = with_end("\n".join(block.text() for block in chosen.values()), end)
    # A page in the Editor's own language includes no file, so none of its
    # events is left out.
    compiled = compile_nxlang_page(text, page_name, component_names, program,
                                   object_types=object_types, codec=codec, page_events=None)
    _check_compiled(compiled, page_name, names, editor, objects, screen)
    return text


def _as_built(code: list, owner: Owner) -> list:
    """Returns an event's lines of Editor code with the form '&name&'
    replaced in each line's code part by `owner`, as nxlang builds them: the
    Nextion Editor's code holds the form as written. Without an owner, the
    lines are as they are. The comments are left alone."""
    if owner is None:
        return code
    out = []
    for text in code:
        indent, body, comment = split_line(text, 0)
        out.append(indent + with_own_attributes(body, owner) + comment)
    return out


def _check_compiled(compiled, page_name: str, names: ResourceNames, editor: dict,
                    objects: ObjectNames = None, screen: ScreenModel = None):
    """Raises NxwrightError if an event that `editor` lists did not compile
    to the code in strict Nextion syntax that `editor` gives for it. The
    error shows the first line that differs. With `objects`, also raises the
    build's error for a line that builds in strict Nextion syntax but not
    in nxlang (code_checks.check_nxlang_only). Those checks require
    `screen`, the folder's screen model."""
    got_all = preprocess_compiled(compiled, page_name, names)
    for key, want in editor.items():
        got = got_all[key]
        if got != want:
            # The first differing line; past the end of the shorter one, "".
            padded = max(len(got), len(want))
            first = next(pair for pair in zip(got + [""] * padded, want + [""] * padded)
                         if pair[0] != pair[1])
            path = compiled.sources.get(key, page_nx_path(page_name))
            raise NxwrightError("%s: %s.%s would not build to the same code in the nxlang "
                                "language (%r instead of %r)" % (path, *key, *first))
    if objects is None:
        return
    # This page's list of IDs also gets the objects that nxlang adds.
    if objects.ids is not None and objects.ids.get(page_name) is not None:
        objects = replace(objects, ids={
            **objects.ids, page_name: list(objects.ids[page_name]) + [
                variable.name for variable in compiled.generated]})
    for key, lines in compiled.events.items():
        for number, text in preprocess_with_places(lines, names):
            try:
                check_nxlang_only(split_line(text, number)[1], objects, screen, number)
            except NxwrightError as error:
                raise error.in_file(compiled.sources.get(key, page_nx_path(page_name))) from None
