"""Tests of how tools/editor/catalog_variants.py catalogs the every-component
project and its variants. A stand-in replaces the Editor tool, so the tests
need neither editor nor pywinauto."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

from tools.editor import catalog_variants

STA_HINT = "Background fill:0-crop image;1-solid color;2-image;3-transparency"


def catalog(variant: str) -> dict:
    """Returns a catalog of one text component, in the form that `editor.py
    catalog` writes."""
    return {"variant": variant, "project": "every-component.HMI", "objects": [
        {"page": "page0", "component": "t0", "type": 116, "attributes": [
            {"name": "sta", "value": "solid color", "hint": STA_HINT, "code_can_change": True}]}]}


class AllCatalogsTest(unittest.TestCase):

    def test_a_variant_the_editor_refuses_is_returned_with_the_reason(self):
        # The hint of `sta` lists choices 0 to 3, so the run has four variants.
        # The test writes every project, and every catalog except variant 1's,
        # as if an earlier run had left them, so the run reuses them. Only
        # variant 1 reaches the stand-in Editor tool, which fails.
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        folder = Path(work.name)
        project = folder / "every-component.HMI"
        (folder / "defaults.json").write_text(json.dumps(catalog("defaults")), encoding="utf-8")
        for choice in range(4):
            (folder / ("choice-%d.HMI" % choice)).write_bytes(b"")
            if choice != 1:
                (folder / ("choice-%d.json" % choice)).write_text(
                    json.dumps(catalog("choice %d" % choice)), encoding="utf-8")
        refused = subprocess.CompletedProcess([], 1, "", "the Editor stopped responding\n")
        with mock.patch.object(catalog_variants, "_editor", return_value=refused), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            catalogs, skipped = catalog_variants._all_catalogs(folder, project)
        self.assertEqual([each["variant"] for each in catalogs],
                         ["defaults", "choice 0", "choice 2", "choice 3"])
        self.assertEqual(skipped, {"choice 1": "the Editor stopped responding"})


if __name__ == "__main__":
    unittest.main()
