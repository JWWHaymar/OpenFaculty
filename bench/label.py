#!/usr/bin/env python3
"""
label.py - an INDEPENDENT label set, for any field pack, because the release
standard's ground truth is circular (see the long version of this argument in
`bench/README.md`: scoring a challenger against the incumbent's own output
measures agreement, not correctness).

ONE SCRIPT, NOT ONE PER FIELD
------------------------------
This used to be two near-identical files (`label.py` for phage/NIH,
`label_civil.py` for civil-engineering/NSF) that differed only in: which
table they sampled from, how they stratified, and the wording of one
question. Both are now `--field NAME`:

  * `--field phage` (default) samples NIH `grant_leads`, stratified by the
    INCUMBENT's tier (`openfaculty.grants.relevance`) so every tier gets
    audited. Writes `bench/labels.jsonl`. Unchanged behaviour/output from the
    original `label.py`.
  * any other field samples NSF `nsf_leads` restricted to the pack's own
    `stems["nsf"]` topics, round-robin across topics so one high-volume topic
    does not dominate. Writes `bench/labels-<field>.jsonl` (civil-engineering
    keeps its original `bench/labels-civil.jsonl` name for compatibility with
    labels already collected; a brand-new field gets `labels-<field>.jsonl`).

The labelling QUESTION comes from the pack's `question` field. If a pack has
no usable question (empty/missing -- a hand-written pack someone forgot to
fill in), a generic default is built from the pack's name, in the same style
`fields.init_field()` already uses for packs it writes itself.

The key comes from `GROQ_API_KEY`; with no key set this exits cleanly (2),
because users bring their own key -- this project makes no Groq calls on
their behalf without one.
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
sys.path.insert(0, str(HERE.parent))
DB = Path(os.environ.get("OPENFACULTY_DB", Path.home() / ".openfaculty" / "openfaculty.db"))
MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
URL = "https://api.groq.com/openai/v1/chat/completions"

# civil-engineering's labels predate --field and already exist under this name.
LABELS_ALIASES = {"civil-engineering": "labels-civil.jsonl", "phage": "labels.jsonl"}


def labels_path(field: str) -> Path:
    return HERE / LABELS_ALIASES.get(field, f"labels-{field}.jsonl")


def question_for(field: str) -> str:
    from openfaculty import fields as _fields
    pack = _fields.load(field)
    q = (pack.question or "").strip()
    if q:
        return q
    return (f"Is {field.replace('-', ' ')} research the SUBJECT of this text -- "
            f"does it study the topic directly, rather than mentioning it only "
            f"in passing or as a tool for something else?")


def build_prompt(field: str) -> str:
    question = question_for(field)
    return f"""You are reading one research abstract. Answer ONE question about it.

QUESTION: {question}

Also report which bacterial species (if any) are named as study organisms,
using full binomials as written or as expanded from an abbreviation (e.g.
"E. coli" -> "Escherichia coli"). Leave this empty for a non-biology field.

Return STRICT JSON, no prose, no markdown fence:
{{"subject": true|false, "tool_only": true|false, "quote": "<=200 chars copied VERBATIM from the abstract that decides it, or \\"\\" if absent", "organisms": ["Genus species", ...]}}

ABSTRACT:
TITLE: %s

%s
"""


def ask(key: str, prompt_tmpl: str, title: str, abstract: str, tries: int = 4) -> dict | None:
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
        "messages": [{"role": "user", "content": prompt_tmpl % (title, abstract[:6000])}],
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


def sample_phage(n_per_tier: int, seed: int = 7) -> tuple[list[dict], str]:
    """Stratified by the INCUMBENT's tier, so every tier is audited.

    Stratifying on concepts.py does not bias the labels (the labeller never
    sees the tier); it guarantees the audit does not consist almost entirely
    of tier-1 leads, which are 60% of the table.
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
        r["id_key"] = "project_num"
    rng = random.Random(seed)
    out = []
    for tier in (1, 2, 3, 4):
        pool = [r for r in rows if r["tier"] == tier]
        rng.shuffle(pool)
        out += pool[:n_per_tier]
    return out, "project_num"


def sample_nsf(field: str, n: int, seed: int = 7) -> tuple[list[dict], str]:
    """n awards for `field`, drawn evenly across the pack's own NSF topic
    stems so one high-volume topic does not dominate."""
    sys.path.insert(0, str(HERE.parent))
    from openfaculty import fields as _fields

    pack = _fields.load(field)
    topics = pack.stems.get("nsf") or []
    if not topics:
        raise SystemExit(f"field {field!r} has no NSF stems to sample from "
                          f"(pack.stems['nsf'] is empty)")

    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    placeholders = ",".join("?" * len(topics))
    rows = [dict(r) for r in conn.execute(
        f"select award_id, title, abstract, topic from nsf_leads"
        f" where topic in ({placeholders})"
        f" and abstract is not null and length(abstract) > 300",
        topics)]
    conn.close()
    rng = random.Random(seed)
    rng.shuffle(rows)
    by_topic: dict[str, list[dict]] = {}
    for r in rows:
        by_topic.setdefault(r["topic"], []).append(r)
    out: list[dict] = []
    while len(out) < n and any(by_topic.values()):
        for t in list(by_topic):
            if by_topic[t]:
                out.append(by_topic[t].pop())
                if len(out) >= n:
                    break
    return out[:n], "award_id"


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--field", default="phage")
    ap.add_argument("--per-tier", type=int, default=40, help="phage only")
    ap.add_argument("--n", type=int, default=70, help="non-phage fields only")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    prompt_tmpl = build_prompt(a.field)
    if a.field == "phage":
        rows, id_key = sample_phage(a.per_tier)
    else:
        rows, id_key = sample_nsf(a.field, a.n)

    out_path = labels_path(a.field)
    done = {}
    if out_path.exists():
        for line in out_path.read_text().splitlines():
            if line.strip():
                d = json.loads(line)
                done[d[id_key]] = d
    todo = [r for r in rows if r[id_key] not in done]
    print(f"{len(rows)} sampled, {len(done)} already labelled, {len(todo)} to do")
    if a.dry_run:
        if todo:
            print("---- PROMPT THAT WOULD BE SENT ----")
            print(prompt_tmpl % (todo[0]["title"], (todo[0]["abstract"] or "")[:800]))
        return 0

    key = os.environ.get("GROQ_API_KEY")
    if not key:
        print("GROQ_API_KEY not set; source ~/.config/awy/groq.env", file=sys.stderr)
        return 2

    failed = 0
    with out_path.open("a") as fh:
        for i, r in enumerate(todo, 1):
            d = ask(key, prompt_tmpl, r["title"], r["abstract"] or "")
            if d is None:
                failed += 1
                print(f"  [{i}/{len(todo)}] FAILED {r[id_key]}")
                continue
            d[id_key] = r[id_key]
            if a.field == "phage":
                d["tier"] = r["tier"]
            else:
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
