#!/usr/bin/env python3
"""
label_civil.py - an INDEPENDENT label set for civil engineering, same method
as bench/label.py's phage labels.

WHY A SEPARATE SCRIPT INSTEAD OF A --field FLAG ON label.py
-------------------------------------------------------------
`label.py` samples from `grant_leads` (NIH) and stratifies by
`openfaculty.grants.relevance`, which is a phage-specific tiering function.
Civil engineering is NOT in NIH (nsf.py's own comment: "NIH cannot fund it"),
and the tool has NO relevance scorer for this field -- `nsf.read_lead` always
returns tier 1 or 2 for a civil-engineering abstract because it only looks for
phage/bacteriology concepts. So there is nothing to stratify BY, and
`label.py` would have to grow a special case for "no scorer exists" rather
than this file just not calling one. The instruction says do not change any
scorer in this packet; this keeps the phage path in `label.py` untouched and
adds the smallest standalone measurement for the second field.

THE QUESTION, in the style of label.py's phage question, written BEFORE
looking at any score (there is no score to look at: see run_civil below).

    Is CIVIL ENGINEERING RESEARCH the SUBJECT of this award -- the design,
    behaviour, or performance of built infrastructure (geotechnical,
    structural, seismic, pavement, earthquake-resistant construction) is what
    is being studied -- as opposed to a civil-engineering TERM appearing only
    as a comparator, background motivation, or a different discipline's
    application (e.g. "liquefaction" in a planetary-science paper about an
    icy moon, "pavement" in a materials-chemistry abstract about an unrelated
    coating), or the term not meaningfully present at all?

OUTPUT: bench/labels-civil.jsonl, one row per award:
  {award_id, subject: bool, tool_only: bool, quote, organisms: [],
   source: "nsf", topic}
`organisms` is kept for schema parity with labels.jsonl but is expected to be
empty for civil engineering; it is not read by anything downstream.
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
LABELS = HERE / "labels-civil.jsonl"
DB = Path(os.environ.get("OPENFACULTY_DB", Path.home() / ".openfaculty" / "openfaculty.db"))
MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
URL = "https://api.groq.com/openai/v1/chat/completions"

CIVIL_TOPICS = (
    "geotechnical", "liquefaction", "structural", "seismic", "pavement",
    "earthquake engineering", "construction materials",
)

PROMPT = """You are reading one NSF award abstract. Answer ONE question about it.

QUESTION: Is CIVIL ENGINEERING RESEARCH the SUBJECT of this award?

"Subject" means the design, behaviour, or performance of built infrastructure
is what is being studied: geotechnical engineering, structural engineering,
seismic/earthquake-resistant design, pavement engineering, or construction
materials for civil infrastructure.

"Subject" is FALSE when a civil-engineering TERM appears only as a
comparator, background motivation, analogy, or in service of a different
discipline (e.g. "liquefaction" in a planetary-science abstract about an icy
moon, "pavement" in a materials-chemistry abstract about an unrelated
coating, "seismic" meaning literal earthquake monitoring in a geophysics
abstract with no engineering design content). It is also FALSE when the term
is not meaningfully present.

Return STRICT JSON, no prose, no markdown fence:
{"subject": true|false, "tool_only": true|false, "quote": "<=200 chars copied VERBATIM from the abstract that decides it, or \\"\\" if absent", "organisms": []}

ABSTRACT:
TITLE: %s

%s
"""


def ask(key: str, title: str, abstract: str, tries: int = 4) -> dict | None:
    body = json.dumps({
        "model": MODEL,
        "temperature": 0,
        "max_tokens": 1600,
        "reasoning_effort": "low",
        "messages": [{"role": "user", "content": PROMPT % (title, abstract[:6000])}],
    }).encode()
    req = urllib.request.Request(
        URL, data=body,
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
                "organisms": [],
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


def sample(n: int, seed: int = 7) -> list[dict]:
    """n awards, drawn evenly across the measured civil-engineering topics so
    one high-volume topic (structural: 344 rows) does not dominate the set."""
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    placeholders = ",".join("?" * len(CIVIL_TOPICS))
    rows = [dict(r) for r in conn.execute(
        f"select award_id, title, abstract, topic from nsf_leads"
        f" where topic in ({placeholders})"
        f" and abstract is not null and length(abstract) > 300",
        CIVIL_TOPICS)]
    conn.close()
    rng = random.Random(seed)
    rng.shuffle(rows)
    # One pass per topic round-robin so small topics are not starved by
    # structural's 344 rows; then top up with whatever's left.
    by_topic: dict[str, list[dict]] = {}
    for r in rows:
        by_topic.setdefault(r["topic"], []).append(r)
    out, i = [], 0
    while len(out) < n and any(by_topic.values()):
        for t in list(by_topic):
            if by_topic[t]:
                out.append(by_topic[t].pop())
                if len(out) >= n:
                    break
    return out[:n]


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=70)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    rows = sample(a.n)
    done = {}
    if LABELS.exists():
        for line in LABELS.read_text().splitlines():
            if line.strip():
                d = json.loads(line)
                done[d["award_id"]] = d
    todo = [r for r in rows if r["award_id"] not in done]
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
                print(f"  [{i}/{len(todo)}] FAILED {r['award_id']}")
                continue
            d["award_id"] = r["award_id"]
            d["topic"] = r["topic"]
            d["source"] = "nsf"
            fh.write(json.dumps(d) + "\n")
            fh.flush()
            if i % 20 == 0:
                print(f"  [{i}/{len(todo)}] ok")
    print(f"done; {failed} failed")
    return 1 if failed > len(todo) * 0.1 else 0


if __name__ == "__main__":
    raise SystemExit(main())
