# ADR-0016: Captures come from a seeded HARP through Playwright; diagrams are Graphviz text

- **Status**: accepted
- **Date**: 2026-12-26
- **Decided in**: [#2102](https://github.com/msqd/harp/issues/2102)

One command, `make docs-assets`, regenerates the dashboard captures from a real HARP seeded with invented
data, and the architecture diagrams from Graphviz text. The results are committed. CI runs neither Graphviz
nor Chromium, so a maintainer decides when images change.

## Context

Captures and architecture diagrams were made by hand, outside the repository: nobody could refresh them
without a graphics tool, so they drifted. The event class diagrams were generated (`make diagrams`, with
pyreverse), into committed SVG that followed the code only when someone ran it. The README cannot run
Sphinx (GitHub and PyPI render plain reStructuredText), so what it shows must be a file the repository
holds.

## Options

For the captures, Playwright is already a frontend dependency and controls viewport, color scheme and clock.
Rejected:

- **The dashboard's MSW mocks as data source.** No backend needed, but the mocks are hand-written payloads
  that can drift from the backend: a capture would show what they say, not what the product does.
- **Python Playwright.** A second install of the same tool, and a second set of browsers.
- **Hand-taken screenshots with a written procedure.** What drifted.
- **Visual regression snapshots in CI.** Another goal: builds would fail on pixel noise.

For the diagrams, Graphviz is already a docs dependency (`sphinx.ext.graphviz`, installed by Read the Docs).
Rejected:

- **Mermaid.** Not rendered in a reStructuredText README, and Sphinx needs an extension and a browser or
  Node toolchain.
- **D2.** A binary to install in every docs environment, and an extension to maintain.
- **Drawing editors, exported as PNG.** What existed: not diffable, not reviewable.

## Decision

- `docs/_captures/` migrates a throwaway SQLite database, seeds it, serves the dashboard with a frozen clock
  and screenshots it, into `docs/user/images/`.
- Diagrams are `.dot` files in `docs/images/diagrams/`. Sphinx renders them at docs build; the command also
  renders the SVG that sits next to each, for the README.
- Class diagrams of the event hierarchies use `sphinx.ext.inheritance_diagram`, derived from the code.

## Consequences

- Where Graphviz is missing, the docs still build, without the diagrams and with a warning.
- A regeneration changes files only when the dashboard, the version, the installed packages, the fonts or
  the tools changed; the dependencies capture follows the environment it runs in.
- The hand-drawn icons and shadows of the previous diagrams give way to plain boxes.
