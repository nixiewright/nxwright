// This file walks the user through the command Switch to a screen of the
// other brand. It works from the language server's answers to the requests
// nxwright/brandSwitch and nxwright/devicePreview (see brand_switch.py and
// device_change.py). It does not use VS Code, so that its tests can run
// without VS Code.

// The server's answer to nxwright/brandSwitch. `kind` gives how the size of
// the other brand's screens compares with the folder's screen, and `models`
// lists the candidates in the order to offer them.
export interface BrandSwitchChoices {
  brand: string;
  kind: "same size" | "closest bigger size" | "none as big";
  screen: string;
  size: string;
  models: { name: string; size: string; specs: string; sameSeries: boolean }[];
}

// The server's answer to nxwright/devicePreview for one screen model.
// `refusals` lists the errors the build would report on that screen, and
// `pastTheEdge` the components that would reach past its edge. `impossible`
// gives why the project cannot switch to that screen, or is null.
export interface DevicePreview {
  refusals: string[];
  pastTheEdge: string[];
  impossible: string | null;
}

// The steps of a switch that use VS Code, passed in so that the tests can
// replace them:
//  - warn: shows `message` in a modal warning, with `detail` under it when
//    given, and returns whether the user chose `button`;
//  - pick: shows `items` in a quick pick titled `title`, and returns the
//    index of the one picked, or undefined;
//  - preview: asks the server for the preview of `model`. If the request
//    fails, it shows the error and returns undefined;
//  - confirm: shows `message` and `detail` in a modal warning with
//    `buttons`, and returns the button chosen, or undefined;
//  - switchTo: runs `nxwright device --screen` with `model`;
//  - fail: shows `message` as an error.
export interface BrandSwitchSteps {
  warn(message: string, button: string, detail?: string): Promise<boolean>;
  pick(title: string, items: { label: string; description: string }[]):
    Promise<number | undefined>;
  preview(model: string): Promise<DevicePreview | undefined>;
  confirm(message: string, detail: string, buttons: string[]): Promise<string | undefined>;
  switchTo(model: string): Promise<void>;
  fail(message: string): Promise<void>;
}

export const SWITCH = "Switch";
export const PICK_ANOTHER = "Pick another";
export const CONTINUE = "Continue";

// Walks the user through switching the project `name` to a screen of the
// other brand. Returns the model switched to, or undefined if the user
// stopped or no screen could be switched to.
export async function switchBrand(name: string, choices: BrandSwitchChoices,
                                  steps: BrandSwitchSteps): Promise<string | undefined> {
  const warning = sizeWarning(choices);
  if (warning && !(await steps.warn(warning, CONTINUE))) {
    return undefined;
  }
  let candidates = choices.models;
  for (;;) {
    let chosen = candidates[0];
    if (candidates.length > 1) {
      const index = await steps.pick(
        `${choices.brand} screens for ${name}, now on the ${choices.screen} (${choices.size})`,
        candidates.map((model) => ({
          label: model.name,
          description: model.sameSeries ? `${model.specs}, same series` : model.specs,
        })));
      if (index === undefined) {
        return undefined;
      }
      chosen = candidates[index];
    }
    const preview = await steps.preview(chosen.name);
    if (!preview) {
      return undefined;
    }
    if (preview.impossible !== null) {
      candidates = candidates.filter((model) => model !== chosen);
      if (candidates.length === 0) {
        await steps.fail(`Cannot switch ${name} to the ${chosen.name}: ${preview.impossible}`);
        return undefined;
      }
      if (!(await steps.warn(`Cannot switch ${name} to the ${chosen.name}. Pick another screen?`,
                             PICK_ANOTHER, preview.impossible))) {
        return undefined;
      }
      continue;
    }
    // A lone candidate was not picked from a list, so the question says why
    // it is the one offered.
    const lone = candidates.length === 1;
    const answer = await steps.confirm(`Switch ${name} to the ${chosen.name} screen?`,
                                       previewDetail(choices.brand, chosen.name, preview, lone),
                                       lone ? [SWITCH] : [SWITCH, PICK_ANOTHER]);
    if (answer === SWITCH) {
      await steps.switchTo(chosen.name);
      return chosen.name;
    }
    if (answer !== PICK_ANOTHER) {
      return undefined;
    }
  }
}

// Returns the warning that the other brand has no screen of the folder's
// size, or undefined if it has one.
export function sizeWarning(choices: BrandSwitchChoices): string | undefined {
  const offered = choices.models[0]?.size;
  if (choices.kind === "closest bigger size") {
    return `${choices.brand} has no screen of ${choices.size} like the ${choices.screen}. ` +
           `Continue with a screen of ${offered}?`;
  }
  if (choices.kind === "none as big") {
    return `${choices.brand} has no screen as big as the ${choices.screen} ` +
           `(${choices.size}). Continue with a screen of ${offered}, the biggest ` +
           `${choices.brand} makes?`;
  }
  return undefined;
}

// Returns the details of the question that confirms the switch to `model`,
// a screen of `brand`. They list the errors the build would report on
// `model`, and the components that would reach past its edge. If there are
// none, they say what a change of screen does instead. When `lone` is true,
// they start by saying that `model` is the only screen offered.
export function previewDetail(brand: string, model: string, preview: DevicePreview,
                              lone: boolean): string {
  const parts = [];
  if (lone) {
    parts.push(`The ${model} is the only ${brand} screen this project can switch to.`);
  }
  if (preview.refusals.length > 0) {
    parts.push(`On the ${model}, the build would fail with these errors:\n` +
               preview.refusals.join("\n"));
  }
  if (preview.pastTheEdge.length > 0) {
    parts.push(`These components would reach past the edge of the ${model}:\n` +
               preview.pastTheEdge.join("\n"));
  }
  if (preview.refusals.length === 0 && preview.pastTheEdge.length === 0) {
    parts.push("Every page will be resized to the new screen, and every component will keep " +
               "its place and size.");
  }
  return parts.join("\n\n");
}
