# Field packs

A field pack is the data that makes OpenFaculty work for a research field: the
NIH/NSF/UKRI/CORDIS search terms, the bench labelling question, and the
concept vocabulary the relevance scorer reads. Two ship with the package
(`openfaculty/fields/phage.json`, `civil-engineering.json`); `init-field`
writes your own to `$OPENFACULTY_HOME/fields/<name>.json` (default
`~/.openfaculty/fields/`).

See [`fields.py`](../openfaculty/fields.py) for the loader (`load()`,
`shipped_packs()`, `home_packs()`) and the shipped JSON files for worked
examples.

## The schema

```jsonc
{
  "name": "civil-engineering",
  "question": "<the bench labelling question for this field>",
  "measured": false,
  "stems": {
    "nih": ["..."],
    "nsf": ["geotechnical", "liquefaction", "..."],
    "ukri": ["..."],
    "cordis": ["..."]
  },
  "concepts": [
    {
      "key": "liquefaction",
      "label": "liquefaction",
      "pattern": "\\bliquefaction\\b",
      "why": "you listed this term",
      "disqualifiers": []
    }
  ]
}
```

Required keys: `name`, `question`, `stems`, `concepts`. `measured` defaults
to `false` if omitted.

- **`stems`** maps a source name (`nih`, `nsf`, `ukri`, `cordis` -- plus
  phage's own `europepmc_*` tracks) to a list of query terms for that
  source's collector. A missing source key means "not collected from this
  source" -- NIH cannot fund civil engineering, so `civil-engineering.json`
  has no `"nih"` key. `FieldPack.stems_for(source)` raises a clear
  `SystemExit` (not a silent empty list) for a field/source pair with no
  stems.
- **`concepts`** is a list of `{key, label, pattern, why, disqualifiers}`
  objects. `pattern` is a regex (word-bounded, via `re.escape`, if you build
  it from a plain term list). May be `[]` for a pack with no concept layer
  yet -- every abstract then reads as "no concept found", which is the
  refusal this project's own rubric asks for, not a guessed scorer.
- **`measured`** is `true` only for a pack whose ranking has an actual bench
  row (see below) -- a calibrated scorer, not a plain concept count.

## Writing one

No model call, no API key:

```bash
openfaculty init-field my-field --terms "term one,term two,term three"
```

This calls `fields.init_field()`: each term becomes a stem for every source
`init-field` can write for (`nih`, `nsf`, `ukri`, `cordis`), and one concept
whose `why` is the fixed, honest string `"you listed this term"`. The pack is
written with `measured: false`, so every caller prints the UNMEASURED
warning until you bench it.

You can also hand-write or edit a pack's JSON directly and pass its path
with `--field-file` instead of a shipped or home name.

## Benching a pack

`generic_relevance()` (in `concepts.py`) scores an unmeasured pack as a
plain concept count: how many of the pack's `concepts` patterns match the
abstract, with no calibration against ground truth. That is enough to
collect and sort real leads, but the ordering has not been checked.

To measure it:

1. **Collect real leads** for the field, e.g.
   `openfaculty nsf --collect --field my-field`.
2. **Label a sample** of the stored abstracts by hand (subject / tool-only /
   absent, matching the pack's `question`) into a `bench/labels-<name>.jsonl`
   file, in the same shape as `bench/labels-civil.jsonl`.
3. **Score it**: `python bench/score.py --field my-field` reads
   `bench/labels-<name>.jsonl` against the pack's own ranking function and
   prints precision/recall/F1/AUROC with `n`. See `bench/score.py`'s
   docstring and `bench/README.md` for the civil-engineering worked example
   (n=70, F1 0.533, AUROC 0.744, precision 0.385 -- read the leads yourself
   even once benched, because that ranking is loose).
4. **Record the result** as a row in `bench/README.md`'s per-field table,
   and set `"measured": true` in the pack's JSON once you trust the number
   enough to rely on it unread.

A bench row does not rewrite the pack's `concepts` for you -- if the labels
expose a real scoring defect (see `concepts.py`'s own measured fixes for
`phage`, e.g. the subject/disqualifier 3:1 ratio), that is still a change
you make to the pack by hand, informed by what the numbers showed.
