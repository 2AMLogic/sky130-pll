"""Shared `spec_rows` declaration validation and formatting for the
evidence-record renderers.

Used by `sim/harness/report.py` (the simulation evidence trail),
`layout/bin/render_common.py` (the layout DRC/LVS evidence trail) and
`measurements/aggregate.py` (the rollup that resolves a pre-convention
record's citation from its experiment's declaration) to answer the same
question for three otherwise-independent trees: "which spec/target-spec.md
row(s) does this experiment measure, and is that declaration well-formed?"

The contract is the one `measurements/README.md`'s citation convention
documents (issue #152): `spec_rows` is a **required** key of a JSON object,
a list of non-negative row numbers, and `"spec_rows": []` is an explicit
"measures no spec row" claim that must carry a non-empty `spec_rows_note`
arguing why. It lives in exactly one place because the last copy that was
not this one -- aggregate.py's hand-rolled fallback -- had drifted to accept
`[]` without a note, drop non-integer entries, keep negative ones, and read
corrupt JSON as "nothing declared".

Lives at the repo root (not under `sim/`, `layout/` or `measurements/`)
because those trees are otherwise independent per this repo's
harness-bootstrap provenance convention (see CLAUDE.md) -- like
`git_status.py` beside it, this is one piece of logic all of them need.
Standard library only.
"""

from __future__ import annotations


class SpecRowsError(ValueError):
    """A `spec_rows` declaration is missing or malformed.

    Subclasses `ValueError`, which is also what a failed `json.load`
    raises, so a caller that wraps its file read in this class keeps one
    exception type for "the declaration is wrong" however it is wrong.
    """


def parse_spec_rows_declaration(
    declaration: object, *, section: dict | None = None, where: str = "manifest"
) -> tuple[list[int], str]:
    """Resolve the `(rows, note)` behind a record's `**Spec row(s)**:` line.

    - `"spec_rows": [6, 7]` -- this experiment measures spec/target-spec.md
      rows 6 and 7. `spec_rows_note` is optional context.
    - `"spec_rows": []` -- this experiment deliberately measures **no** spec
      row (harness plumbing, a negative control, ...). `spec_rows_note` is
      then **required**: an empty list is an explicit claim and has to say
      why, so "measures none" is never confusable with "nobody thought about
      it".

    Raises `SpecRowsError` for anything else: a `declaration` that is not a
    JSON object, a missing or non-list `spec_rows`, an entry that is not a
    non-negative `int` (a `bool` is an `int` subclass and is rejected -- it
    would otherwise cite row 1), or `[]` without a non-empty note. Nothing is
    salvaged from a half-well-formed declaration: one bad entry rejects it.

    `section` is an optional per-mode override block (today: a sim
    manifest's `monte_carlo` block), consulted only when it carries its own
    `spec_rows` key -- the same fall-back shape `claim`/`methodology_note`/
    `analysis` already use in `sim/harness/cli.py`. An override is held to
    exactly the same rules as the manifest.

    `where` names the declaration's location for the error messages: sim
    leaves the default (its caller already prefixes the manifest path),
    layout and the aggregator pass the `spec-rows.json` / `tb.json` path.
    The returned `note` is stripped; it is `""` when no note was given.
    """

    if not isinstance(declaration, dict):
        raise SpecRowsError(
            f"{where} must be a JSON object carrying `spec_rows`, got "
            f"{type(declaration).__name__}"
        )
    source = section if (section and "spec_rows" in section) else declaration
    if "spec_rows" not in source:
        raise SpecRowsError(
            f"{where} declares no `spec_rows` -- every testbench must state "
            "which spec/target-spec.md row(s) it measures (e.g. "
            '`"spec_rows": [6, 7]`), or declare `"spec_rows": []` with a '
            '`"spec_rows_note"` saying why it measures none. See '
            "measurements/README.md's citation convention."
        )
    raw = source["spec_rows"]
    if not isinstance(raw, list):
        raise SpecRowsError(
            f"{where}'s `spec_rows` must be a list of row numbers, got {type(raw).__name__}"
        )
    rows: list[int] = []
    for entry in raw:
        if isinstance(entry, bool) or not isinstance(entry, int) or entry < 0:
            raise SpecRowsError(
                f"{where}'s `spec_rows` entry {entry!r} is not a non-negative "
                "spec/target-spec.md row number"
            )
        rows.append(entry)

    note = str(source.get("spec_rows_note", "") or "").strip()
    if not rows and not note:
        raise SpecRowsError(
            f'{where} declares `"spec_rows": []` (this experiment measures no '
            "spec/target-spec.md row) without a `spec_rows_note` saying why -- "
            "an explicit 'measures none' is a claim and must be argued, not "
            "left blank"
        )
    return rows, note


def format_spec_rows(rows: list[int], note: str) -> str:
    """Render the value half of the `- **Spec row(s)**: ...` record line.

    The row numbers come first and are comma-separated, so
    `measurements/aggregate.py`'s `**Spec row(s)**: <digits>` match reads them
    without having to understand the prose that may follow.
    """
    body = ", ".join(str(n) for n in rows) if rows else "none"
    return f"{body} -- {note}" if note else body
