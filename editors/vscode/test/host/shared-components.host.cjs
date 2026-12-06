// Tests the commands of the page preview's menu on a component that comes
// from an included file (pages/*.components.toml). The commands open and
// change the component's table in the included file.
const assert = require("node:assert/strict");
const vscode = require("vscode");
const { folderFile, test, waitFor } = require("./runner.cjs");

// The page files on disk do not include shared.components.toml, so the test
// types this include table at the end of one of them.
const INCLUDE = '\n[[component]]\ninclude = "shared.components.toml"\n';

// Discards the unsaved changes of the document of `uri`, if it has any.
async function revert(uri) {
  const document = vscode.workspace.textDocuments
    .find((each) => each.uri.toString() === uri.toString());
  if (document?.isDirty) {
    await vscode.window.showTextDocument(document);
    await vscode.commands.executeCommand("workbench.action.files.revert");
  }
}

test("an included component is opened and changed in the file that has its table", async () => {
  const toml = folderFile("pages", "browsers2.page.toml");
  const shared = folderFile("pages", "shared.components.toml");
  try {
    // The include is typed and not saved, so the folder's files stay as they are.
    const pageFile = await vscode.workspace.openTextDocument(toml);
    const typed = new vscode.WorkspaceEdit();
    typed.insert(toml, pageFile.lineAt(pageFile.lineCount - 1).range.end, INCLUDE);
    assert.ok(await vscode.workspace.applyEdit(typed));
    await vscode.commands.executeCommand("vscode.open", toml);
    await waitFor(() => vscode.window.tabGroups.activeTabGroup.activeTab?.input
      instanceof vscode.TabInputCustom, "the page preview in front");
    // `context` is the argument that the preview's right-click menu passes
    // to its commands. The page's objects are listed again a moment after
    // the edit, so the command is run until it knows the component.
    const context = { page: toml.toString(), component: "sharedNote", components: ["sharedNote"],
                      placedComponents: ["sharedNote"] };
    await waitFor(async () => {
      await vscode.commands.executeCommand("nxwright.goToDefinition", context);
      const editor = vscode.window.activeTextEditor;
      return editor?.document.uri.toString() === shared.toString()
        && editor.selection.active.line === 0;
    }, "sharedNote's table, in the included file", 20000);
    await vscode.commands.executeCommand("nxwright.lockComponents", context);
    const included = await vscode.workspace.openTextDocument(shared);
    await waitFor(() => included.getText().includes("lockobj = 1"),
                  "the lock, written in the included file", 10000);
    assert.equal(pageFile.getText().includes("lockobj"), false);
  } finally {
    await revert(shared);
    await revert(toml);
  }
});
