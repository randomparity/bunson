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

Install Python (any version from 3.11 through 3.15), Git, Docker,
[uv 0.12.1](https://docs.astral.sh/uv/), [just 1.57.0](https://just.systems/),
actionlint 1.7.12, and zizmor 1.29.0. Build actionlint and zizmor from their native
Go and Rust sources so the tools are available on every supported development
architecture.

On Python 3.15, some locked dependencies build from source. Make sure a C compiler,
Python development headers, and Rust with Cargo are available.

From a fresh checkout, install the locked Python environment and verification hook.
Replace `3.13` below with the Python minor version you installed.

```console
uv sync --frozen --python 3.13
uv run prek install
uv run prek run --all-files
```

Run the same repository gate used by CI:

```console
just verify
```
