# sky130-pll — agent instructions

Design canary: an integer-N ring-oscillator PLL on the sky130 open PDK,
designed and verified by AI agents. A sky130 port of the sibling canary
`2AMLogic/gf180-pll` — same block, a second PDK, as a portability proof.
Apache-2.0.

- **PDK**: sky130 (open PDK). Open-source flow: xschem + ngspice for
  design/sim, klayout-tools (`klt`) for layout work. Install the PDK with
  `ciel` and mirror the sky130 plumbing (`xschemrc`, `spiceinit`, the sky130
  `klt` decks) from `2AMLogic/sky130-bandgap` rather than reinventing it. The
  sky130 device menu is **not** gf180's: gf180-pll is built on 3.3 V I/O
  devices (`nfet_03v3`/`pfet_03v3`); the sky130 supply flavor — 1.8 V core
  (`nfet_01v8`/`pfet_01v8`) vs. a medium-voltage arrangement — is an **open
  question the spec must settle first** (see `spec/target-spec.md` and #1). Do
  not assume gf180's flavor or supply carries over.
- **Reverse-engineering-free.** This is a forward design from a ratified spec,
  not a part recovered from silicon or another netlist. Nothing here originates
  in reverse engineering, and nothing should.
- **Friction protocol (the canary's job)**: every time klayout-tools is
  awkward, missing a capability, or wrong for what you need, file an issue at
  `2AMLogic/klayout-tools` describing the tool gap **generically** — that
  tracker is scoped to the tool, so keep design-specific detail (this repo's
  spec values, its topology, its content) out of it and describe the gap, not
  the design. A tool issue that only makes sense to someone who has read this
  repo's spec is a bad tool issue.
- **Verification is the product**: no claim without a testbench. PVT corners on
  every recorded result. `sim/` results are append-only evidence — a re-run
  mints a new record that names the one it supersedes; records are never edited
  or deleted.
- **Spec changes go through `spec/` with a decision record.** Copy
  `spec/decision-records/TEMPLATE.md` to `DR-NNN-<slug>.md`, one decision per
  record. Agents **never relax a ratified spec to make results pass** — a
  result that misses the spec is recorded as a miss, and the spec is changed
  only by a decision record that argues the change on its own merits, not to
  launder a failing number.
- **Visibility / firewall**: this repo is **public** and binds under the 2AM
  Logic invention firewall. Changing the repository's visibility is an
  **operator** action, never an agent one. Write every commit message, issue,
  and document as if a stranger will read it — now one can. Nothing about
  business positioning, commercial terms, or the contents of other 2AM Logic
  repositories belongs here.
- **Harness bootstrap**: seed the sim harness (PVT corner runner + testbench
  structure) from `2AMLogic/gf180-pll`, and the sky130 open-PDK flow (PDK
  install, `xschemrc`, `spiceinit`, sky130 `klt` DRC/LVS decks) from
  `2AMLogic/sky130-bandgap`. Copy the proven patterns rather than reinventing;
  record provenance (source repo, file, commit) where you do.

## Headless audit entry command

Auditors on a host without Python 3 or `klt` run the PDK-free checks with:

```
bash scripts/audit-headless.sh
```

It uses `uv` (a prerequisite it never installs; so are bash, node and npm) to
build a cached Python 3.11 + `klayout-tools==0.10.0` environment outside the
checkout, then runs `npm run check:ci` and `bash signoff/run-signoff.sh --check`
with that environment on PATH, stopping at the first failure. It never runs
simulation, installs the PDK or regenerates signoff evidence. When reporting,
quote its summary block (commit, tool versions, both statuses); a missing
prerequisite (exit 2) or provisioning failure (exit 3) is a host capability
gap, not a repository regression. Do not call this wrapper from `check:ci`.

## Direction

Where this project is going, and what is next, is in [`docs/ROADMAP.md`](docs/ROADMAP.md).
Read it before proposing or planning work. `WORK_PLAN.md` is a generated
snapshot of the tracker, not direction.

<!-- BEGIN LOOM ORCHESTRATION -->
This repository uses [Loom](https://github.com/rjwalters/loom) for AI-powered development orchestration — see the Loom repository for the full guide (roles, labels, worktrees, configuration). When installed, Loom also writes a locally-substituted copy of that guide to `.loom/CLAUDE.md`.
<!-- END LOOM ORCHESTRATION -->
<!-- BEGIN REPO-SKILLS -->
This repository has [Repo Skills](https://github.com/2AMLogic/repo) v0.29.20 installed —
general repository hygiene and environment commands invoked as `/repo:<command>`. Run
`/repo:help` for the command list, or see `.claude/skills/repo/SKILL.md` for the full
guide. Hygiene commands apply safe, reversible fixes by default and report each
change; run with `--ask` to review first, and `--prune` to allow irreversible
removals. Managed by `install.sh` — edit outside the markers only.
<!-- END REPO-SKILLS -->
