// What "Switch to a screen of the other brand" does (src/brandSwitch.ts,
// compiled to out/ before the tests run).
import assert from "node:assert/strict";
import { test } from "node:test";
import { CONTINUE, PICK_ANOTHER, SWITCH, switchBrand } from "../out/brandSwitch.js";

const model = (name, sameSeries = true, size = "800 x 480") =>
  ({ name, size, specs: `${size} specs`, sameSeries });
const CHOICES = { brand: "TJC", kind: "same size", screen: "NX8048P050", size: "800 x 480",
                  models: [model("TJC8048X250"), model("TJC8048X550"),
                           model("TJC8048T050", false)] };
const CLEAN = { refusals: [], pastTheEdge: [], impossible: null };

// Steps that answer from `answers`, in order, and record each call. A
// preview comes from `previews`, by model, or is clean.
function steps(answers, previews = {}) {
  const calls = [];
  const next = () => answers.shift();
  return {
    calls,
    warn: async (message, button) => { calls.push(["warn", message]); return next() === button; },
    pick: async (title, items) => { calls.push(["pick", items.map((item) => item.label)]);
                                    return next(); },
    preview: async (name) => { calls.push(["preview", name]); return previews[name] ?? CLEAN; },
    confirm: async (message, detail, buttons) => { calls.push(["confirm", message, detail,
                                                               buttons]);
                                                   return next(); },
    switchTo: async (name) => { calls.push(["switchTo", name]); },
    fail: async (message) => { calls.push(["fail", message]); },
  };
}

test("a pick among several, then the switch", async () => {
  const taken = steps([1, SWITCH]);
  assert.equal(await switchBrand("app", CHOICES, taken), "TJC8048X550");
  assert.deepEqual(taken.calls.map((call) => call[0]),
                   ["pick", "preview", "confirm", "switchTo"]);
  assert.deepEqual(taken.calls[2][3], [SWITCH, PICK_ANOTHER]);
});

test("a single candidate is confirmed without a pick, and without Pick another", async () => {
  const taken = steps([SWITCH]);
  const single = { ...CHOICES, models: [model("TJC8048X550")] };
  assert.equal(await switchBrand("app", single, taken), "TJC8048X550");
  assert.deepEqual(taken.calls[1][3], [SWITCH]);
});

test("a warning comes first when only bigger screens are offered, and can stop the switch",
     async () => {
  const bigger = { ...CHOICES, kind: "closest bigger size", brand: "Nextion",
                   screen: "TJC1612T118", size: "128 x 160",
                   models: [model("NX3224F024", true, "240 x 320")] };
  const taken = steps([undefined]);
  assert.equal(await switchBrand("app", bigger, taken), undefined);
  assert.deepEqual(taken.calls, [["warn", "Nextion has no screen of 128 x 160 like the " +
                                  "TJC1612T118. Continue with a screen of 240 x 320?"]]);
});

test("a warning comes first when no screen is as big, and gives the biggest size", async () => {
  const biggest = { ...CHOICES, kind: "none as big", brand: "Nextion", screen: "TJC8548X250",
                    size: "480 x 854", models: [model("NX1060P070", true, "1024 x 600")] };
  const taken = steps([CONTINUE, SWITCH]);
  assert.equal(await switchBrand("app", biggest, taken), "NX1060P070");
  assert.deepEqual(taken.calls[0], ["warn", "Nextion has no screen as big as the TJC8548X250 " +
                                    "(480 x 854). Continue with a screen of 1024 x 600, the " +
                                    "biggest Nextion makes?"]);
});

test("a preview the server fails to give stops the switch", async () => {
  const taken = steps([0]);
  taken.preview = async () => undefined;
  assert.equal(await switchBrand("app", CHOICES, taken), undefined);
  assert.equal(taken.calls.some((call) => call[0] === "switchTo"), false);
});

test("when no candidate can be switched to, the switch fails with the last reason", async () => {
  const previews = { TJC8048X550: { refusals: [], pastTheEdge: [], impossible: "no" } };
  const single = { ...CHOICES, models: [model("TJC8048X550")] };
  const taken = steps([], previews);
  assert.equal(await switchBrand("app", single, taken), undefined);
  assert.deepEqual(taken.calls.at(-1), ["fail", "Cannot switch app to the TJC8048X550: no"]);
});

test("the preview's errors are in the question, and Pick another goes back", async () => {
  const previews = { TJC8048X250: { refusals: ["pages/page0.page.toml:9: video"],
                                    pastTheEdge: [], impossible: null } };
  const taken = steps([0, PICK_ANOTHER, 1, SWITCH], previews);
  assert.equal(await switchBrand("app", CHOICES, taken), "TJC8048X550");
  assert.match(taken.calls[2][2], /the build would fail with these errors:\npages\/page0/);
});

test("a change that cannot be made offers the others", async () => {
  const previews = { TJC8048X250: { refusals: [], pastTheEdge: [],
                                    impossible: "the picture is partly transparent" } };
  const taken = steps([0, PICK_ANOTHER, 0, SWITCH], previews);
  assert.equal(await switchBrand("app", CHOICES, taken), "TJC8048X550");
  assert.deepEqual(taken.calls[3], ["pick", ["TJC8048X550", "TJC8048T050"]]);
});

test("the last candidate left is confirmed as the only one that fits", async () => {
  const previews = { TJC8048X250: { refusals: [], pastTheEdge: [], impossible: "no" } };
  const two = { ...CHOICES, models: [model("TJC8048X250"), model("TJC8048X550")] };
  const taken = steps([0, PICK_ANOTHER, SWITCH], previews);
  assert.equal(await switchBrand("app", two, taken), "TJC8048X550");
  const confirmed = taken.calls.find((call) => call[0] === "confirm");
  assert.match(confirmed[2], /^The TJC8048X550 is the only TJC screen this project can switch/);
});

test("nothing is switched when the user stops at the pick or the question", async () => {
  for (const answers of [[undefined], [0, undefined]]) {
    const taken = steps(answers);
    assert.equal(await switchBrand("app", CHOICES, taken), undefined);
    assert.equal(taken.calls.some((call) => call[0] === "switchTo"), false);
  }
});
