Bunson Lab Tracker and Provisioning Tool
========================================
A hosted lab tool for tracking and provisioning lab systems.

Bunson tracks IBM PowerVM CECs and LPARs plus x86 machines, reserves them, provisions
them dynamically on request, and runs tmt jobs against them — Beaker's model without
the legacy surface.

No code yet. The design is the current state of the project.

- [`docs/design/`](docs/design/README.md) — the specification, with a document map and
  a one-paragraph architecture summary. Start at
  [overview.md](docs/design/overview.md).
- [`docs/adr/`](docs/adr/README.md) — one decision per file; the directory listing is
  the index. Records are immutable once merged and retired by a supersession banner,
  gated by `.github/workflows/records.yml` on every pull request.
