Bunson Lab Tracker and Provisioning Tool
========================================
A hosted lab tool for tracking and provisioning lab systems.

Bunson tracks IBM PowerVM CECs and LPARs plus x86 machines, reserves them, provisions
them dynamically on request, and runs tmt jobs against them — Beaker's model without
the legacy surface.

- [`docs/design/`](docs/design/README.md) — the specification, with a document map and
  a one-paragraph architecture summary. Start at
  [overview.md](docs/design/overview.md).
- [`docs/adr/`](docs/adr/README.md) — one decision per file; the directory listing is
  the index. Records are immutable once merged and retired by a supersession banner,
  gated by `.github/workflows/records.yml` on every pull request.

## Development setup

Install Python 3.11 or 3.13, Git, Docker, [uv 0.12.1](https://docs.astral.sh/uv/),
[just 1.57.0](https://just.systems/), actionlint 1.7.12, and zizmor 1.29.0. Actionlint and
zizmor should be built from their native Go and Rust sources so the tools are available on
every supported development architecture.

From a fresh checkout, install the locked Python environment and verification hook:

```console
uv sync --frozen --python 3.13
uv run prek install
uv run prek run --all-files
```

Run the same repository gate used by CI:

```console
just verify
```
