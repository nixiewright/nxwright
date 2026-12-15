"""Says whether the newest release of the Nextion Editor, or of the TJC
Editor, is the one nxwright is tested with (tested_editor.toml).

    python tools/editor/latest_release.py [nextion | tjc]

Run it with nxwright's own Python. It checks the Nextion Editor unless it
is given `tjc`.

The script sends the editor's server the request that the Nextion Editor
sends when it checks for a newer version. TJC's server answers the same
request in the same form, but only over plain HTTP. The request gives the
tested version as `dver`, because when it is left out, both servers have
answered 1.68 rather than a version of three numbers. The request does not
identify the computer.

The answer is a series of fields, each written as &*@name=value. `ver` gives the newest version, `exeadd` its installer's
address, whose file name gives the version again, and `uptext` the release
notes, which may run over several lines. Both `ver` and `exeadd` must give
the same version, so that a change to the answer's form is reported, not
taken for "no new release".

The script prints what it found, with the release notes when the release
is new, and exits with:
  - 0 when the server offers the tested version;
  - 1 when it offers another;
  - 2 when the server's answer cannot be read, or when the server rejects
    the request with an error such as 404 Not Found, which may mean that
    the check has moved to another address;
  - 3 when the server cannot be reached: the connection fails or times
    out, the answer is cut off before its end, or the server answers with
    a server error, such as 502 Bad Gateway. This is usually a short
    outage.
"""
import argparse
from dataclasses import dataclass
import http.client
from pathlib import Path
import re
import sys
import tomllib
import urllib.error
import urllib.request

TESTED_FILE = Path(__file__).resolve().with_name("tested_editor.toml")
# Nextion's server refuses Python's own User-Agent (403 Forbidden), so the
# requests name nxwright.
USER_AGENT = "nxwright"
# How long the server may take to answer, in seconds.
ANSWER_WAIT = 30
_FIELD_START = "&*@"
_VERSION = re.compile(r"\d+\.\d+\.\d+")


@dataclass(frozen=True)
class CheckedEditor:
    """An editor whose newest release the script asks for.

    - `company`: who offers it, such as "Nextion".
    - `editor`: its name in a sentence, such as "the Nextion Editor".
    - `tested_key`: the key of its tested version in tested_editor.toml.
    - `version_check`: the address of its check for a newer version, with %s
      where the tested version goes.
    - `installer`: a pattern for its installer's file name, whose three
      groups give the version's three numbers.
    """
    company: str
    editor: str
    tested_key: str
    version_check: str
    installer: re.Pattern


NEXTION_EDITOR = CheckedEditor("Nextion", "the Nextion Editor", "version",
                               "https://nextion.tech/ver/ver.php?state=0&dver=%s",
                               re.compile(r"nextion-setup-v(\d+)-(\d+)-(\d+)\.exe"))
TJC_EDITOR = CheckedEditor("TJC", "the TJC Editor", "tjc_version",
                           "http://hmi.tjc1688.com/ver/ver.php?state=0&dver=%s",
                           re.compile(r"USARTHMIsetup_(\d+)\.(\d+)\.(\d+)\.exe"))
EDITORS = {"nextion": NEXTION_EDITOR, "tjc": TJC_EDITOR}


def tested_version() -> str:
    """Returns the version of the Nextion Editor that nxwright is tested
    with, such as "1.68.2", read from tested_editor.toml."""
    return _tested(NEXTION_EDITOR)


def tested_tjc_version() -> str:
    """Returns the version of the TJC Editor that nxwright is tested with,
    such as "1.68.3", read from tested_editor.toml."""
    return _tested(TJC_EDITOR)


def _tested(checked: CheckedEditor) -> str:
    """Returns the version of `checked` that nxwright is tested with."""
    return tomllib.loads(TESTED_FILE.read_text(encoding="utf-8"))[checked.tested_key]


def check(text: str, tested: str, checked: CheckedEditor = NEXTION_EDITOR) -> tuple:
    """Returns (the exit code, what to print) for `text`, the decoded answer
    from the server of `checked`, when nxwright is tested with version
    `tested`."""
    fields = _fields(text)
    version = fields.get("ver", "").strip()
    installer = checked.installer.search(fields.get("exeadd", ""))
    if not _VERSION.fullmatch(version) or installer is None:
        return 2, ("%s's answer could not be read: `ver` or the installer's name in "
                   "`exeadd` gives no version." % checked.company)
    if ".".join(installer.groups()) != version:
        return 2, ("%s's answer could not be read: `ver` gives %s, but the installer's "
                   "name gives %s." % (checked.company, version, ".".join(installer.groups())))
    if version == tested:
        return 0, ("%s offers %s %s, the version nxwright is tested with."
                   % (checked.company, checked.editor, version))
    notes = _shown_in_a_log(fields.get("uptext", "").replace("\r\n", "\n").strip())
    return 1, ("%s offers %s %s, but nxwright is tested with %s.%s"
               % (checked.company, checked.editor, version, tested,
                  " Release notes:\n" + notes if notes
                  else " The answer gives no release notes."))


def _shown_in_a_log(notes: str) -> str:
    """Returns the release notes `notes` with a space before each line that
    starts with ::. GitHub's runner reads such a line in a workflow's log as a
    command, and the space keeps notes written by the server from giving the
    runner commands."""
    return "\n".join(" " + line if line.startswith("::") else line
                     for line in notes.split("\n"))


def _fields(text: str) -> dict:
    """Returns the fields of the server's answer `text`, as {name: value}. It
    skips the byte order marks before the first field, and any part without
    =."""
    fields = {}
    for part in text.split(_FIELD_START)[1:]:
        name, equals, value = part.partition("=")
        if equals:
            fields[name] = value
    return fields


def main(arguments: list = None) -> int:
    parser = argparse.ArgumentParser(description="Compares the newest release of the Nextion "
                                     "Editor or the TJC Editor with the one nxwright is tested "
                                     "with.")
    parser.add_argument("editor", nargs="?", choices=sorted(EDITORS), default="nextion",
                        help="the editor to check: nextion, the default, or tjc")
    checked = EDITORS[parser.parse_args(arguments).editor]
    # The release notes and the network's errors may contain characters that
    # Windows' console cannot encode, such as the Chinese in the TJC Editor's
    # release notes.
    sys.stdout.reconfigure(encoding="utf-8")
    tested = _tested(checked)
    request = urllib.request.Request(checked.version_check % tested,
                                     headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=ANSWER_WAIT) as response:
            text = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        # A server error, such as 502 Bad Gateway, usually means a short outage.
        # Any other error, such as 404 Not Found, means that the server rejected
        # the request. An outage does not cause that, so the check fails.
        if error.code >= 500:
            print("%s's server could not be reached: %s" % (checked.company, error))
            return 3
        print("%s's server rejected the request: %s. The address where %s checks for a "
              "newer version may have changed." % (checked.company, error, checked.editor))
        return 2
    # http.client.HTTPException covers an answer cut off before its end.
    except (urllib.error.URLError, OSError, http.client.HTTPException) as error:
        print("%s's server could not be reached: %s" % (checked.company, error))
        return 3
    code, said = check(text, tested, checked)
    print(said)
    return code


if __name__ == "__main__":
    sys.exit(main())
