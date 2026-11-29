#!/usr/bin/env python3
"""
score.py - one scoring command for any benched field pack.

WHY ONE SCRIPT INSTEAD OF compare.py's PHAGE-ONLY LOGIC
---------------------------------------------------------
`compare.py` hard-codes `grant_leads` (NIH) and `openfaculty.grants.relevance`.
That is correct for phage but has no notion of a second field. This script
reads a field's ground truth (an existing `bench/labels*.jsonl` file -- never
makes a new Groq call) and the pack's own ranking function, and prints
precision/recall/F1/AUROC with n, the same four numbers for every field:

  * phage            -- `openfaculty.grants.relevance` (tier >= 3 ships),
                         calibrated against `bench/labels.jsonl` / NIH
                         `grant_leads`. Unchanged from `compare.py`'s numbers.
  * civil-engineering -- `openfaculty.nsf.read_lead(..., field=...)`, which
                         for an unmeasured pack is `concepts.generic_relevance`
                         (a concept count, not a calibrated scorer) against
                         `bench/labels-civil.jsonl` / NSF `nsf_leads`. No new
                         Groq calls: this re-reads the 70 labels already on
                         disk, through the pack's generic ranker instead of
                         the "no scorer" refusal `compare.py`'s era shipped.
  * any other shipped or user pack follows the civil-engineering path (NSF
    source, generic ranker) since that is the only non-phage source wired
    to a labels file today.

Any field without a `bench/labels*.jsonl` file has nothing to score and this
exits with an explicit message rather than printing zeros.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from compare import auroc, prf  # noqa: E402

DB = Path(os.environ.get("OPENFACULTY_DB", Path.home() / ".openfaculty" / "openfaculty.db"))

# field name -> (labels file, sqlite table, label's id column, award id column)
SOURCES = {
    "phage": dict(labels=HERE / "labels.jsonl", table="grant_leads", key="project_num"),
}
DEFAULT_NSF = dict(table="nsf_leads", key="award_id")


def _labels_path(field: str) -> Path:
    if field in SOURCES:
        return SOURCES[field]["labels"]
    # civil-engineering's labels predate the --field flag and are named
    # labels-civil.jsonl (see the retired label_civil.py); any later
    # NSF-sourced pack follows the field-name convention bench/labels-<field>.jsonl
    for candidate in (HERE / "labels-civil.jsonl" if field == "civil-engineering" else None,
                      HERE / f"labels-{field}.jsonl"):
        if candidate is not None and candidate.is_file():
            return candidate
    raise SystemExit(
        f"no labels file for field {field!r} -- looked for "
        f"{HERE / f'labels-{field}.jsonl'}.\n"
        f"  This script never calls Groq; it only re-scores labels already on disk.")


def _log_groq_usage(n_calls: int = 0) -> None:
    """Record Groq usage in the vault's ledger if it is importable. The repo
    must not depend on the vault: any import failure is silently ignored.
    score.py makes zero Groq calls itself, so this is a no-op today -- it
    exists so a future caller that DOES call Groq inside this module has one
    place to log from."""
    if n_calls <= 0:
        return
    path = os.environ.get("AWY_GROQLOG")
    if not path:
        return
    try:
        sys.path.insert(0, path)
        import groqlog  # type: ignore
        groqlog.record(n_calls)
    except Exception:
        pass


def score_phage(labels: list[dict]) -> tuple[list[float], list[bool], int]:
    from openfaculty.grants import relevance

    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    tiers, truths = [], []
    for lab in labels:
        r = conn.execute(
            "select title, abstract, dept_type from grant_leads where project_num=?",
            (lab["project_num"],)).fetchone()
        if not r:
            continue
        tiers.append(float(relevance(r["title"], r["dept_type"] or "", r["abstract"] or "")))
        truths.append(bool(lab["subject"]) and not bool(lab.get("tool_only")))
    return tiers, truths, 3  # ships at tier >= 3


def score_generic_nsf(field: str, labels: list[dict]) -> tuple[list[float], list[bool], int]:
    from openfaculty.nsf import read_lead

    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    tiers, truths = [], []
    for lab in labels:
        r = conn.execute(
            "select title, abstract, topic from nsf_leads where award_id=?",
            (lab["award_id"],)).fetchone()
        if not r:
            continue
        tier, _u = read_lead(r, field=field)
        tiers.append(float(tier))
        truths.append(bool(lab["subject"]) and not bool(lab.get("tool_only")))
    return tiers, truths, 2  # generic_relevance: 1 concept found ships


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--field", default="phage")
    ap.add_argument("--update-readme", action="store_true",
                     help="append/replace this field's row in bench/README.md")
    a = ap.parse_args()

    labels_path = _labels_path(a.field)
    labels = [json.loads(l) for l in labels_path.read_text().splitlines() if l.strip()]
    if not labels:
        print(f"no labels in {labels_path}", file=sys.stderr)
        return 2

    if a.field == "phage":
        tiers, truths, ship_at = score_phage(labels)
    else:
        tiers, truths, ship_at = score_generic_nsf(a.field, labels)

    n = len(tiers)
    pos = sum(1 for t in truths if t)
    if n == 0:
        print(f"no scoreable rows for field {a.field!r}", file=sys.stderr)
        return 2

    tp = sum(1 for t, y in zip(tiers, truths) if t >= ship_at and y)
    fp = sum(1 for t, y in zip(tiers, truths) if t >= ship_at and not y)
    fn = sum(1 for t, y in zip(tiers, truths) if t < ship_at and y)
    p, rc, f1 = prf(tp, fp, fn)
    a_auc = auroc(tiers, truths)

    print(f"\n  field {a.field!r}: n={n}  ({pos} positive by the independent labels)")
    print(f"    precision {p:.3f}  recall {rc:.3f}  F1 {f1:.3f}  (ships at tier >= {ship_at})")
    print(f"    AUROC {a_auc:.3f}\n")

    if a.update_readme:
        _update_readme(a.field, n, p, rc, f1, a_auc)

    _log_groq_usage(0)
    return 0


def _update_readme(field: str, n: int, p: float, rc: float, f1: float, auc: float) -> None:
    readme = HERE / "README.md"
    text = readme.read_text()
    row = f"| {field} (re-scored by bench/score.py) | n={n} | P {p:.3f} R {rc:.3f} F1 {f1:.3f} AUROC {auc:.3f} |\n"
    marker = "## score.py results\n"
    if marker in text:
        head, tail = text.split(marker, 1)
        lines = tail.splitlines(keepends=True)
        table_end = 0
        for i, ln in enumerate(lines):
            if ln.startswith("|"):
                table_end = i + 1
            elif table_end:
                break
        lines = [l for l in lines[:table_end] if not l.startswith(f"| {field} ")] + [row] + lines[table_end:]
        readme.write_text(head + marker + "".join(lines))
    else:
        readme.write_text(
            text.rstrip() + f"\n\n{marker}\n| field | n | metrics |\n|---|---|---|\n{row}")


if __name__ == "__main__":
    raise SystemExit(main())
