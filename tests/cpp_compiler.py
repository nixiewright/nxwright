"""Compiling and running small C++ programs, for the tests of nxwright's C++
MCU library.

The compiler is the one that the environment variable NXWRIGHT_TEST_CXX
gives, as a name or a path, or else the first of c++, g++, clang++, and cl
found on the path. Without a compiler, the tests are skipped. If the
environment variable NXWRIGHT_TEST_CXX_REQUIRED is set, which the tests'
workflow does, a missing compiler is a failure instead.

The tests of the C++ test library also need the JSON library
nlohmann/json, which nxwright does not ship. The tests look for
nlohmann/json.hpp in the folder that the environment variable
NXWRIGHT_TEST_JSON_INCLUDE gives, and otherwise leave the compiler to find
it. Without the header, those tests are skipped, or fail where
NXWRIGHT_TEST_CXX_REQUIRED is set.

A program is compiled as C++11, with the compiler's warnings as errors.
Microsoft's compiler has no C++11 mode, so it compiles as C++14, the oldest
it has. When that compiler is given by its path inside Visual Studio, and
the environment has no INCLUDE, the folders it needs are worked out from
that path, so that the tests run outside a developer command prompt.
"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

COMPILER_VARIABLE = "NXWRIGHT_TEST_CXX"
REQUIRED_VARIABLE = "NXWRIGHT_TEST_CXX_REQUIRED"
JSON_INCLUDE_VARIABLE = "NXWRIGHT_TEST_JSON_INCLUDE"
_NAMES = ("c++", "g++", "clang++", "cl")
# How long a compile or a run may take, in seconds.
_PATIENCE = 120


def find_compiler():
    """Returns the path of the C++ compiler to test with, or None if the
    computer has none (the module's docstring)."""
    given = os.environ.get(COMPILER_VARIABLE)
    if given:
        return shutil.which(given) or (given if Path(given).is_file() else None)
    for name in _NAMES:
        found = shutil.which(name)
        if found:
            return found
    return None


def is_microsoft(compiler: str) -> bool:
    """Whether `compiler` is Microsoft's cl, which takes other options than
    the compilers that follow gcc."""
    return Path(compiler).stem.lower() == "cl"


def _microsoft_environment(compiler: str) -> dict:
    """Returns the environment to run Microsoft's `compiler` in. If the
    environment already has INCLUDE, as in a developer command prompt, it
    is returned as it is. Otherwise INCLUDE and LIB get the folders of the
    compiler's own headers and libraries, and of the newest Windows SDK."""
    environment = dict(os.environ)
    if environment.get("INCLUDE"):
        return environment
    # The compiler is at <tools>/bin/Host<host>/<target>/cl.exe.
    path = Path(compiler).resolve()
    target, tools = path.parent.name, path.parents[3]
    includes, libraries = [tools / "include"], [tools / "lib" / target]
    kits = Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) / "Windows Kits/10"
    versions = sorted(folder.name for folder in (kits / "Include").glob("10.*")
                      if (folder / "ucrt").is_dir())
    if versions:
        includes += [kits / "Include" / versions[-1] / part for part in ("ucrt", "um", "shared")]
        libraries += [kits / "Lib" / versions[-1] / part / target for part in ("ucrt", "um")]
    environment["INCLUDE"] = ";".join(str(folder) for folder in includes)
    environment["LIB"] = ";".join(str(folder) for folder in libraries)
    return environment


class CppTestCase(unittest.TestCase):
    """A test that compiles C++ programs. `folder` is a temporary folder
    for its files."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.compiler = find_compiler()
        if cls.compiler is None:
            reason = ("no C++ compiler: put one on the path, or give one with the environment "
                      "variable %s" % COMPILER_VARIABLE)
            if os.environ.get(REQUIRED_VARIABLE):
                raise AssertionError(reason)
            raise unittest.SkipTest(reason)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def require_json(self):
        """Skips the test, or fails it where a compiler is required, if the
        compiler does not find the header of nlohmann/json."""
        done, _ = self.compiled("#include <nlohmann/json.hpp>\n\nint main() { return 0; }\n",
                                [], name="json_found", json=True)
        if done.returncode != 0:
            reason = ("the compiler does not find nlohmann/json.hpp: install nlohmann/json, or "
                      "give the folder that contains nlohmann/json.hpp with the environment "
                      "variable %s" % JSON_INCLUDE_VARIABLE)
            if os.environ.get(REQUIRED_VARIABLE):
                self.fail(reason + "\n" + done.stdout + done.stderr)
            self.skipTest(reason)

    def compiled(self, source: str, include: list, name: str = "program",
                 sockets: bool = False, json: bool = False):
        """Compiles the C++ program `source`, with the folders `include`
        searched for its headers. Returns (the compiler's finished process,
        the path of the program it made). Pass `sockets` for a program that
        uses the system's sockets. On Windows, gcc and the compilers that
        accept its options then link the sockets library. Pass `json` for a
        program that includes nlohmann/json. The compiler then searches the
        folder of nlohmann/json as a folder of another project's headers, so
        that a warning inside those headers does not fail the compile."""
        json_folder = os.environ.get(JSON_INCLUDE_VARIABLE) if json else None
        (self.folder / (name + ".cpp")).write_text(source, encoding="utf-8", newline="\n")
        program = self.folder / (name + ".exe")
        if is_microsoft(self.compiler):
            command = ([self.compiler, "/nologo", "/std:c++14", "/EHsc", "/W4", "/WX"]
                       + ["/I%s" % folder for folder in include]
                       + (["/external:I%s" % json_folder, "/external:W0"] if json_folder
                          else [])
                       + ["/Fe%s" % program, "/Fo%s\\" % self.folder, name + ".cpp"])
            environment = _microsoft_environment(self.compiler)
        else:
            command = ([self.compiler, "-std=c++11", "-Wall", "-Wextra", "-Werror", "-pedantic"]
                       + ["-I%s" % folder for folder in include]
                       + (["-isystem", json_folder] if json_folder else [])
                       + ["-o", str(program), name + ".cpp"]
                       + (["-lws2_32"] if sockets and os.name == "nt" else []))
            environment = None
        done = subprocess.run(command, cwd=self.folder, capture_output=True, text=True,
                              timeout=_PATIENCE, env=environment)
        return done, program

    def run_program(self, source: str, include: list, name: str = "program") -> str:
        """Compiles and runs the C++ program `source`. The compile must
        succeed, and the program must exit with 0. Returns what the program
        printed."""
        done, program = self.compiled(source, include, name)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        ran = subprocess.run([str(program)], capture_output=True, text=True, timeout=_PATIENCE)
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        return ran.stdout
