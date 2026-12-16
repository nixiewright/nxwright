# Roadmap

What nxwright will or might do next. None of it has a date, and each item may change once it is designed. If one of them matters to you, or you would like to work on it, open an issue.

## Matching the screen

Tests and the simulator are meant to behave the way a real Nextion screen does, but in rare cases they do not. Nextion publishes no full specification of the language its screens run, so nxwright follows the Nextion Editor's simulator. That leaves two kinds of gaps:

- **Differences from the Nextion Editor's simulator.** nxwright has not yet compared some behaviours with the Nextion Editor's simulator, and a few are known to differ. See [How nxwright runs Nextion code](docs/screen-code.md#not-compared-yet) and [Simulating your app](docs/simulator.md#known-differences) for what is known so far.
- **Differences from real screens.** Where the Nextion Editor's simulator differs from a real screen, nxwright likely differs too, and it may have inherited that simulator's bugs.

Finding and fixing these gaps comes first, above all the differences from real screens. If your app behaves differently on a real screen than in nxwright, please open an issue. Contributors may not have a screen like yours, so you may need to try out the fixes yourself.

## Newer versions of the Nextion Editor and the TJC Editor

nxwright is tested with one release of the Nextion Editor at a time, and one of the TJC Editor. When Nextion or TJC publishes a new release, nxwright will move to it, to support the component types and attributes it adds and to compile with its firmware. See [tools/editor/RELEASES.md](tools/editor/RELEASES.md) for how nxwright moves to a new release.
