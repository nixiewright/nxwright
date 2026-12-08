"""Switching a source folder to a screen of the other brand, Nextion or TJC,
for `nxwright device --brand`.

The candidates are the other brand's models that have the same size in
pixels as the folder's screen. When there are none, they are the models of
the closest bigger size, or the biggest models when none is as big
(screen_models.models_like). The user picks one, and sees what would go
wrong on it before anything is written (device_change.preview_device_change).
The switch then makes the same change as `nxwright device --screen` with the
chosen model.
"""
from pathlib import Path

from nxwright import NxwrightError
from nxwright.project.screen_models import (BIGGER_SIZE, NEXTION, NONE_AS_BIG, TJC,
                                            ScreenModel, models_like)
from nxwright.source.device_change import preview_device_change
from nxwright.source.device_keys import settings_from_keys
from nxwright.source.source_folder import read_app

BRANDS = {brand.name.lower(): brand for brand in (NEXTION, TJC)}


def other_brand(brand):
    """Returns the brand that is not `brand`: TJC for Nextion, and Nextion
    for TJC."""
    return TJC if brand == NEXTION else NEXTION


class NoAnswer(NxwrightError):
    """Raised when the switch must ask the user something and cannot: there
    is no terminal, or its input ended."""


def chosen_model(source_folder: Path, brand_name: str, ask, say) -> str:
    """Asks the user to choose a model of the brand `brand_name` and to
    confirm the switch, then returns the chosen model's name.
    `ask(question)` returns the user's answer, and is None when there is no
    terminal. `say(line)` shows the user one line, such as a candidate or an
    error the switch would cause.

    Raises NxwrightError for an unknown brand, the folder's own brand, a
    folder without device settings, and an answer that stops the switch.
    Raises NoAnswer when nobody can answer. When `ask` is None, the error's
    message lists the candidates."""
    brand = BRANDS.get(brand_name.lower())
    if brand is None:
        raise NxwrightError("invalid brand: %s. Valid values: Nextion, TJC" % brand_name)
    settings = settings_from_keys(read_app(Path(source_folder)))
    if settings is None:
        raise NxwrightError("app.toml does not give the screen model")
    model = settings.model
    if model.brand == brand:
        raise NxwrightError("the %s is already a %s screen. To switch to another %s screen, "
                            "pass --screen." % (model.name, brand.name, brand.name))
    match = models_like(model, brand)
    lines = [_size_line(model, brand, match)]
    lines += ["  %d. %s" % (number, _candidate(candidate, model))
              for number, candidate in enumerate(match.models, 1)]
    if ask is None:
        if len(match.models) == 1:
            only = match.models[0]
            lines += _preview_lines(only, preview_device_change(source_folder, only.name))
        raise NoAnswer("\n".join(lines + [
            "There is no terminal to answer the questions, so nothing was written. To switch, "
            "pass --screen with one of these models."]))
    for line in lines:
        say(line)
    if match.kind in (BIGGER_SIZE, NONE_AS_BIG) and not _yes(
            ask, say, "Switch to a screen of %s?" % _size(match.models[0])):
        raise NxwrightError("switch stopped: nothing was written")
    candidates = list(match.models)
    while True:
        chosen = _pick(ask, say, candidates)
        preview = preview_device_change(source_folder, chosen.name)
        if preview.impossible is None:
            break
        say("Cannot switch to the %s: %s" % (chosen.name, preview.impossible))
        candidates.remove(chosen)
        if not candidates:
            raise NxwrightError("cannot switch to any of the screens listed, so nothing was "
                                "written")
        for number, candidate in enumerate(candidates, 1):
            say("  %d. %s" % (number, _candidate(candidate, model)))
        # _pick takes a lone candidate without asking, but the user never
        # chose this one, so ask here.
        if len(candidates) == 1 and not _yes(
                ask, say, "Switch to the %s instead?" % candidates[0].name):
            raise NxwrightError("switch stopped: nothing was written")
    lines = _preview_lines(chosen, preview)
    if lines:
        for line in lines:
            say(line)
        if not _yes(ask, say, "Switch to the %s anyway?" % chosen.name):
            raise NxwrightError("switch stopped: nothing was written")
    return chosen.name


def _size_line(model: ScreenModel, brand, match) -> str:
    """Returns the line printed above the list of candidates. It says how
    their size compares with the size of `model`."""
    if match.kind == BIGGER_SIZE:
        return ("Warning: no %s screen is %s, like the %s. The closest bigger size is %s:"
                % (brand.name, _size(model), model.name, _size(match.models[0])))
    if match.kind == NONE_AS_BIG:
        return ("Warning: no %s screen is as big as the %s, which is %s. The biggest is %s:"
                % (brand.name, model.name, _size(model), _size(match.models[0])))
    return "%s screens of %s, like the %s:" % (brand.name, _size(model), model.name)


def _candidate(candidate: ScreenModel, model: ScreenModel) -> str:
    """Returns the line that lists `candidate` with its specs, and with
    `same series` when its series is the series of `model`."""
    same = ", same series" if candidate.series == model.series else ""
    return "%s (%s%s)" % (candidate.name, candidate.specs, same)


def _size(model: ScreenModel) -> str:
    return "%d x %d" % (model.width, model.height)


def _pick(ask, say, models: list) -> ScreenModel:
    """Returns the model the user picks among `models`, or the only one."""
    if len(models) == 1:
        return models[0]
    while True:
        try:
            answer = ask("Which one? [1-%d]: " % len(models)).strip()
        except EOFError:
            raise NoAnswer("the input ended, so nothing was written") from None
        if answer.isdigit() and 1 <= int(answer) <= len(models):
            return models[int(answer) - 1]
        if answer == "":
            raise NxwrightError("switch stopped: nothing was written")
        say('Invalid answer to "Which one?": %s. Valid answers: 1 to %d' % (answer, len(models)))


def _yes(ask, say, question: str) -> bool:
    """Asks `question`, followed by ` [y/N]: `, and returns whether the
    user answers yes."""
    while True:
        try:
            answer = ask(question + " [y/N]: ").strip().lower()
        except EOFError:
            raise NoAnswer("the input ended, so nothing was written") from None
        if answer in ("y", "yes"):
            return True
        if answer in ("", "n", "no"):
            return False
        say('Invalid answer to "%s": %s. Valid answers: y, n' % (question, answer))


def _preview_lines(model: ScreenModel, preview) -> list:
    """Returns the lines that say what would go wrong on `model`, from its
    DevicePreview `preview`, or [] when nothing would."""
    if preview.impossible is not None:
        return ["Cannot switch to the %s: %s" % (model.name, preview.impossible)]
    lines = []
    if preview.refusals:
        lines += ["On the %s, the build would fail with these errors:" % model.name]
        lines += ["  " + refusal for refusal in preview.refusals]
    if preview.past_the_edge:
        lines += ["On the %s, these components would reach past the screen's edge:"
                  % model.name]
        lines += ["  " + line for line in preview.past_the_edge]
    return lines
