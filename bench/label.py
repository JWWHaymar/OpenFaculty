#!/usr/bin/env python3
"""
label.py - an INDEPENDENT label set, because the release standard's ground truth is circular.

THE PROBLEM THIS SOLVES
-----------------------
The release standard says SPECTER-2 "ships only if it reproduces the 28-PI phage
ordering". But that ordering IS `concepts.py`'s output. Scoring a challenger
against the incumbent's own output measures agreement, not correctness: a
perfect score would mean the new layer is a slower copy of the old one, and the
old layer's mistakes would be re-labelled as the target.

So the comparison needs a third party. This script asks a model that has never
seen either scorer ONE question per grant abstract, and keeps the sentence it
quoted as evidence:

    Is this grant about BACTERIOPHAGE BIOLOGY -- phage as the subject of study
    (biology, therapy, ecology, genomics, host interaction, antiphage defence)
    -- as opposed to phage used only as a TOOL (phage display, PhIP-seq, VLP
    vaccine scaffold, lambda-red recombineering) or not mentioned at all?

That is the exact distinction `concepts.py` was written to make, stated without
reference to how it makes it. Groq is used as a RETRIEVAL/READING tool: it is
given the abstract and must quote from it. It is not asked for a score, a tier,
or a confidence (self-reported confidence measured AUROC 0.444 in this project).

OUTPUT
------
JSONL at bench/labels.jsonl: {project_num, subject: bool, tool_only: bool,
quote: str, organisms: [...]}. Re-runnable and resumable; existing rows are
kept so a crashed run does not re-spend tokens.
"""
from __future__ import annotations

import json
import os
import random
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
LABELS = HERE / "labels.jsonl"
DB = Path(os.environ.get("OPENFACULTY_DB", Path.home() / ".openfaculty" / "openfaculty.db"))
MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
URL = "https://api.groq.com/openai/v1/chat/completions"

PROMPT = """You are reading one research grant abstract. Answer ONE question about it.

QUESTION: Is BACTERIOPHAGE BIOLOGY the SUBJECT of this research?

"Subject" means the phage (or the bacterial defence against it) is what is being
studied: phage biology, phage therapy, phage ecology or genomics, phage-host
interaction, phage engineering as a therapeutic, or bacterial antiphage defence
systems (CRISPR against phage, restriction-modification, retrons, CBASS).

"Subject" is FALSE when phage appears only as a laboratory TOOL or scaffold:
phage display for antibody discovery, PhIP-seq serology, phage-derived VLP used
as a vaccine carrier, lambda-red recombineering, M13 as a nanomaterial, or
phage-display libraries. It is also FALSE when phage is not mentioned at all.

Also report which bacterial species are named as study organisms, using full
binomials as written or as expanded from an abbreviation (e.g. "E. coli" ->
"Escherichia coli").

Return STRICT JSON, no prose, no markdown fence:
{"subject": true|false, "tool_only": true|false, "quote": "<=200 chars copied VERBATIM from the abstract that decides it, or \\"\\" if phage is absent", "organisms": ["Genus species", ...]}

ABSTRACT:
TITLE: %s

%s
"""


def ask(key: str, title: str, abstract: str, tries: int = 4) -> dict | None:
    # MEASURED: `openai/gpt-oss-120b` is a REASONING model -- it spends tokens
    # in a `reasoning` field before emitting `content`. At max_tokens=400 the
    # abstract-reading prompt returned content='' with finish_reason='length'
    # every time: the budget was consumed thinking. 1600 plus the lowest
    # reasoning effort leaves room for the answer.
    body = json.dumps({
        "model": MODEL,
        "temperature": 0,
        "max_tokens": 1600,
        "reasoning_effort": "low",
        "messages": [{"role": "user", "content": PROMPT % (title, abstract[:6000])}],
    }).encode()
    req = urllib.request.Request(
        URL, data=body,
        # MEASURED: without a User-Agent, Cloudflare in front of api.groq.com
        # returns HTTP 403 "error code: 1010" for every request -- it rejects
        # urllib's default agent string. 133/133 calls failed on this alone.
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                 "User-Agent": "openfaculty-bench/1.0"},
    )
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                txt = json.load(r)["choices"][0]["message"]["content"].strip()
            if txt.startswith("```"):
                txt = txt.split("\n", 1)[1].rsplit("```", 1)[0]
            d = json.loads(txt)
            if not isinstance(d.get("subject"), bool):
                return None
            return {
                "subject": bool(d["subject"]),
                "tool_only": bool(d.get("tool_only") or False),
                "quote": (d.get("quote") or "")[:300],
                "organisms": [str(o) for o in (d.get("organisms") or [])][:12],
            }
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as e:
            code = getattr(e, "code", None)
            if code in (400, 401, 403):
                print(f"  fatal HTTP {code}: {getattr(e, 'reason', e)}", file=sys.stderr)
                return None
            time.sleep(3 * (attempt + 1))
        except (json.JSONDecodeError, KeyError, IndexError):
            return None
    return None


def sample(n_per_tier: int, seed: int = 7) -> list[dict]:
    """Stratified by the INCUMBENT's tier, so every tier is audited.

    Stratifying on concepts.py does not bias the labels (the labeller never
    sees the tier); it guarantees the audit does not consist almost entirely of
    tier-1 leads, which are 60% of the table.
    """
    sys.path.insert(0, str(HERE.parent))
    from openfaculty.grants import relevance

    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(
        "select project_num, pi_name, title, abstract, dept_type from grant_leads"
        " where abstract is not null and length(abstract) > 300")]
    for r in rows:
        r["tier"] = relevance(r["title"], r["dept_type"] or "", r["abstract"] or "")
    rng = random.Random(seed)
    out = []
    for tier in (1, 2, 3, 4):
        pool = [r for r in rows if r["tier"] == tier]
        rng.shuffle(pool)
        out += pool[:n_per_tier]
    return out


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-tier", type=int, default=40)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    rows = sample(a.per_tier)
    done = {}
    if LABELS.exists():
        for line in LABELS.read_text().splitlines():
            if line.strip():
                d = json.loads(line)
                done[d["project_num"]] = d
    todo = [r for r in rows if r["project_num"] not in done]
    print(f"{len(rows)} sampled, {len(done)} already labelled, {len(todo)} to do")
    if a.dry_run:
        if todo:
            print("---- PROMPT THAT WOULD BE SENT ----")
            print(PROMPT % (todo[0]["title"], (todo[0]["abstract"] or "")[:800]))
        return 0

    key = os.environ.get("GROQ_API_KEY")
    if not key:
        print("GROQ_API_KEY not set; source ~/.config/awy/groq.env", file=sys.stderr)
        return 2

    failed = 0
    with LABELS.open("a") as fh:
        for i, r in enumerate(todo, 1):
            d = ask(key, r["title"], r["abstract"] or "")
            if d is None:
                failed += 1
                print(f"  [{i}/{len(todo)}] FAILED {r['project_num']}")
                continue
            d["project_num"] = r["project_num"]
            d["tier"] = r["tier"]
            fh.write(json.dumps(d) + "\n")
            fh.flush()
            if i % 20 == 0:
                print(f"  [{i}/{len(todo)}] ok")
    print(f"done; {failed} failed")
    return 1 if failed > len(todo) * 0.1 else 0


if __name__ == "__main__":
    raise SystemExit(main())
