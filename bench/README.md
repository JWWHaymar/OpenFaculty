# bench/ — the measurement that decided against SPECTER-2

This directory exists to answer one question the `openfaculty-generalise`
release note carried unanswered for five days:

> Does a SPECTER-2 embedding layer beat the hand-written `concepts.py`, on
> phage, where we have ground truth?

**Answer: no. It does not ship, and `pyproject.toml` still reads
`dependencies = []`.**

## Per-field bench (F5, 2026-11-29)

The `openfaculty-generalise` goal is multi-field; phage is the only field
with a measured scorer. This table tracks what is actually benched, field by
field, as each one gets measured -- not what the tool merely collects.

| field | source | n | labelling | relevance scorer | result |
|---|---|---|---|---|---|
| phage (bench/labels.jsonl) | NIH | n=133 | Groq subject/tool-only/absent, stratified by incumbent tier | `concepts.py` | F1 0.826, AUROC 0.895 (see "The result" below) |
| civil engineering (bench/labels-civil.jsonl) | NSF | n=70 | Groq subject/tool-only/absent, round-robin across 7 measured query stems | `concepts.generic_relevance` via `nsf.read_lead(field="civil-engineering")` | re-scored by `bench/score.py --field civil-engineering`, no new Groq calls: precision 0.000, recall 0.000, F1 0.000, AUROC 0.500 (n=70, 23 true subject by the independent labels). No longer refused -- it runs and reports a number -- but the number says there is no signal: the shipped `civil-engineering.json` pack ships with `"concepts": []`, so every abstract reads 0 concepts and lands on tier 1 regardless of the label. Collection works (776 rows, 7 topics); the pack still has no written concept list, so this is an honest null, not a working ranking. |

Civil engineering was chosen because it is the only second field with
measured NSF/UKRI query stems already in `nsf.py` (`FIELDS_OF_STUDY`), so
collection needed no new code -- it isolates the measurement to labelling and
scoring, which is this packet's scope. See the loop report for uid
`20261128-1108-finn-field-bench` in the project's internal tracker for the
full write-up, including the question text and the raw refusal output.

## The result

| | precision | recall | F1 | AUROC |
|---|---|---|---|---|
| `concepts.py` **before** this work | 0.613 | 0.980 | 0.754 | 0.851 |
| SPECTER-2, threshold **fitted on the test labels** | 0.742 | 0.920 | 0.821 | 0.876 |
| SPECTER-2, 5-fold **cross-validated** | — | — | 0.796 | 0.876 |
| `concepts.py` **after** the two fixes this measurement exposed | **0.704** | **1.000** | **0.826** | **0.895** |

The embedding layer looked like a winner against the *original* scorer and lost
to the *fixed* one. The paired bootstrap is the number to quote: over 2000
resamples the 95% interval on the AUROC difference is **[-0.070, +0.024]**,
which contains zero. There is **no measured difference**, and no measured
difference loses, because the challenger costs **5.8 GB installed** and the
incumbent costs nothing.

## Two things the release note assumed that turned out to be wrong

1. **"~440 MB model, ~2 GB of PyTorch."** Actually **5.8 GB** in a fresh venv on
   this machine, of which **3.2 GB is NVIDIA CUDA libraries** that
   `torch.cuda.is_available()` reports as unusable. `pip install
   sentence-transformers` does not know the target is a CPU-only Intel N150.
2. **"ships only if it reproduces the 28-PI phage ordering."** That ordering
   *is* `concepts.py`'s own output, so scoring a challenger against it measures
   **agreement, not correctness** — a perfect score would mean the new layer is
   a 5.8 GB copy of the old one, and the old layer's mistakes would be the
   target. So the comparison was re-based on an independent label set.

## What the measurement actually bought

The labels were worth more than the verdict. They exposed **two real defects in
the shipped scorer**, both fixed with zero dependencies:

* **A third disqualifier family.** 23 of the scorer's false positives were
  phage used as *instrumentation* — phage-assisted evolution (PACE/PANCS), a T4
  capsid as a gene-therapy nanoparticle, T7 ligase as a reagent, MS2 as a
  reference aerosol, phage Mu for crosslinking. `concepts.py` already had the
  *idea* (it names phage display and VLP scaffolds); the *list* was short by
  exactly these families.
* **A disqualifier was a veto, and should be a vote.** The first match anywhere
  in a long NIH abstract killed the lead. That cost two genuine phage labs:
  Brandt's jumbophage RNA-polymerase grant, disqualified for benchmarking
  against "the current gold-standard T7 RNA polymerase", and Kessler's phage
  recombinase grant, disqualified for the word "recombineering". The subject now
  has to outnumber the disqualifier **3:1**, a ratio swept against the labels
  rather than picked — and note that **1:1, the obvious rule, was the worst
  option measured** (F1 0.694).

Net effect on the live 968-grant table: **24 leads demoted out of the
shortlist, 0 promoted in error**, recall on the labelled set **0.980 → 1.000**.
A CRISPR spacer-acquisition grant (Castellan, Rockefeller) now reaches tier 4;
it was previously tier 1, because the antiphage pattern never named CRISPR even
though the module's own docstring argues that it should.

## The files

| File | What it does | Costs |
|---|---|---|
| `label.py` | `--field NAME` labels any pack: phage samples NIH, any other field samples NSF by the pack's own topics. Merged from the former `label.py` + `label_civil.py` into one script. Asks a model that has seen neither scorer one question per abstract, and keeps the sentence it quoted. Resumable. | Groq |
| `score.py` | `--field NAME` scores a field's existing label file against its ranker and prints precision/recall/F1/AUROC with n; never calls Groq. | free |
| `labels.jsonl` | 133 labels, stratified 40 per incumbent tier. | — |
| `semantic.py` | The candidate: SPECTER-2 with WANT and NOT-WANT anchors, scored as a margin. Resumable. | 5.8 GB venv |
| `scores.jsonl` | The challenger's margin per abstract. | — |
| `compare.py` | The head-to-head. Deliberately unfair **in the challenger's favour**. | free |
| `honest.py` | Cross-validates the threshold and runs the paired bootstrap. Exit 1 = does not ship. | free |
| `adjudicate.py` | The label set's own error rate, by project, with reasons. 8 of 31 false positives were the *labeller's* fault. | free |
| `test_bench.py` | Guards on the measurement: tie-corrected AUROC against brute force, sign convention, and a noise challenger that must lose. | free |

Nothing here is imported by the package. `bench/` is the evidence, not the tool.

## Re-running it

```bash
source ~/.config/awy/groq.env
python3 bench/test_bench.py                 # the benchmark's own tests
python3 bench/label.py --field phage --per-tier 40   # ~8 min, resumable
python3 bench/compare.py                    # the raw head-to-head
python3 bench/score.py --field civil-engineering  # any field's F1/AUROC, no Groq
python3 bench/honest.py                     # the verdict; exit 1 = does not ship
python3 bench/adjudicate.py                 # exit 1 if it has gone stale
```

`semantic.py` needs `sentence-transformers` in a throwaway venv and takes about
8 minutes for 133 abstracts on this CPU. It is **not** needed to reproduce the
incumbent's numbers, only to re-run the challenger.

## What would change this answer

Stated so a later session can check it rather than re-argue it:

* **A larger label set.** n=133 with 50 positives is why the bootstrap interval
  straddles zero. At n≈500 a 0.02 AUROC difference would be resolvable.
* **A second field.** The 776 NSF civil-engineering awards have no hand-written
  layer at all, so there the comparison is embeddings against *nothing* — a much
  lower bar, and the honest place for a semantic layer to earn its way in.
* **A smaller model.** The case against is mostly the 5.8 GB. A ~90 MB MiniLM
  scoring within noise of SPECTER-2 would change the arithmetic, and the anchor
  machinery here would be reused unchanged.
