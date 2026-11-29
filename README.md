<div align="center">
  <img src="docs/banner.jpg" alt="OpenFaculty" width="760">
</div>

# OpenFaculty

Finding a lab can be frustrating, whatever you study. Find the corresponding author, go to their faculty page, read more into their work, see if they have a grant. Hours of work, and the work does not accumulate: every lab is five tabs from scratch. OpenFaculty does that comb for you, from the open scholarly record, for **your** research interest — not just one field.

**What it does:** starts from a research topic, finds the people publishing on it, works out which of them run labs, checks whether those labs hold active federal funding (US or UK), and resolves each one to a current faculty page and contact address. You get a ranked shortlist in your terminal, out of a database on your own machine. It never emails anyone — that is enforced by a test, not a promise (see [below](#what-it-refuses-to-do)).

```
  28 people who are FUNDED, PUBLISHING and CONTACTABLE

  [4] SURNAME, FIRSTNAME     (State University, CA)
     name@university.edu
     funded FY2024 · 8 papers since 2020 · matched on california, francisco
     grant: Genetic and Proteomic Approaches to Reveal Bacterial Vulnerabilities
     paper: Bacteriophage genome engineering with CRISPR-Cas13a. (2022)
```

*(Real output, with the names removed. These are real people, so this README does not print any of them.)*

---

## Install

```bash
pip install git+https://github.com/JWWHaymar/OpenFaculty.git
openfaculty quickstart
```

**No dependencies.** Standard library only: `urllib`, `sqlite3`, `json`, `re`. There is no wheel that can fail to build, no API key to register for, no account, and no server. Every source it reads is a free public API.

Declared as Python 3.10+; **tested on 3.12 and 3.14**, each in a fresh virtualenv running the full pipeline against the live APIs. If you run it on 3.10 or 3.11 and something breaks, that is a bug worth an issue, because nobody has put those two through it.

---

## Quickstart

**1. Pick a field pack, or make your own.** A pack is the vocabulary that tells OpenFaculty what your field looks like in a grant abstract. Two ship with the tool:

| pack | measured? | funders wired |
|---|---|---|
| `phage` | **Yes** — F1 0.826, AUROC 0.895 on n=133 labelled abstracts (`bench/score.py --field phage`) | NIH, NSF, UKRI |
| `civil-engineering` | Partial — F1 0.533, AUROC 0.744 on n=70 (`bench/score.py --field civil-engineering`); precision 0.385, so read the leads yourself | NSF, UKRI |

Not your field? Write your own pack with no model call and no API key:

```bash
openfaculty init-field my-field --terms "your term,another term,a third"
```

This writes `~/.openfaculty/fields/my-field.json` and prints that its ranking is **UNMEASURED** — see [`docs/field-packs.md`](docs/field-packs.md) for the pack schema and how to bench one against your own labelled leads.

**2. Collect.** `--pages 1` keeps every step small while you try it out; drop it for a real run.

```bash
openfaculty people --collect --topic "your research topic" --pages 1   # who publishes on this
openfaculty nsf --collect --field civil-engineering --pages 1          # ① or --field my-field, or --field-file path/to/pack.json
openfaculty ukri --collect --field civil-engineering --pages 1         # UK money, all seven research councils
```

NIH RePORTER (`openfaculty grants --collect`) is life-sciences only and has no `--field` flag; it is the `phage` pack's funder.

**3. Shortlist.** For an unmeasured or partially-measured pack, pass `--min-rel 1` and read the leads yourself — the ranking is a concept count, not a calibrated score, until it is benched:

```bash
openfaculty nsf --collect --field civil-engineering --min-rel 1 --pages 1
```

Once you've collected people, money and (for the shipped `phage` pack) run `faculty`/`backfill-emails` too, `openfaculty outreach --write` joins FUNDED ∧ PUBLISHING ∧ CONTACTABLE into one ranked file. `outreach` currently reads NIH's `grant_leads` table, so it is wired for `phage` today; a non-NIH pack's funded leads live in the `nsf_leads`/`ukri_leads` tables above instead.

**Worked example (phage), with timings for a full run**, follows below.

---

## Worked example: phage

```bash
openfaculty people --collect          # ① who publishes on this
openfaculty people --backfill-emails  #    get their addresses
openfaculty grants --collect          # ② who holds NIH money
openfaculty nsf --collect             #    who holds NSF money
openfaculty ukri --collect            #    who holds UK money (all 7 councils)
openfaculty faculty                   # ③ resolve the rest to a faculty page
openfaculty outreach --write          # ④ the shortlist, as a file you keep
```

Each stage writes to the same local SQLite database, so you can stop after any one and look at what it found. Searching your own field instead of the built-in one is `--topic`:

```bash
openfaculty people --collect --topic "chromatin remodeling cancer"
```

### How it fits together

```
                    you type a research topic
                              │
   ① PEOPLE                   ▼
   people.py        Europe PMC  ──▶  papers on that topic
                    last author ──▶  probably the PI
                    ORCID       ──▶  which "J. Smith" is it?
                              │
   ② MONEY                    ▼
   grants.py        NIH RePORTER ──▶ human health
   nsf.py           NSF BIO/OCE  ──▶ ecology, marine, evolution
   ukri.py          UKRI GtR     ──▶ all 7 UK councils, and it NAMES the PI
                    is there live money in this lab?
                              │
   ③ FIND THEM                ▼
   faculty.py       institution ──▶ current faculty page
                    robots.txt respected, rate limited per host
                    refuses rather than guessing
                              │
   ④ SHORTLIST                ▼
   outreach.py      FUNDED ∧ PUBLISHING ∧ CONTACTABLE
                    ranked · your dismissals stick
                              │
                              ▼
                    openfaculty.db — local SQLite
                    no server, no account, no upload
```

---

## Scope, stated up front

**OpenFaculty was built for life-sciences lab search, and the judgement layer is specific to that.** This is the honest boundary, and it is better to know it before you clone than after:

| Layer | Generalises? |
|---|---|
| **Retrieval** — resolve a researcher, find their institution and faculty page | **Yes.** Nothing in it is biology-specific |
| **Funding signal** — active grants as a proxy for a lab that can take people | **Mostly.** NIH RePORTER (biomedical), NSF (BIO/OCE and ENG), and UKRI Gateway to Research, which covers all seven UK research councils including AHRC and ESRC — so humanities and social science have a funder here even though nothing else in the tool serves them yet |
| **Topic and fit scoring** — is this lab actually doing the work you care about | **No.** The concept vocabulary is hand-written for microbiology and phage biology |

So a molecular microbiologist can use this today, and so can a marine microbial ecologist.

**A civil engineer gets halfway, and the half is worth naming precisely.** `nsf.py --field civil-engineering` and `ukri.py --field civil-engineering` both work and both return real funded labs with named PIs: a live run stored 776 NSF awards and 69 UKRI ones. What does *not* work is the ranking. Measured on that NSF run, **41 of 776 awards (5.3%) produce any concept reading at all**, and on the UKRI run every single lead landed in the bottom tier — because the scorer is reading civil engineering abstracts with a phage vocabulary. The leads are good and the ordering is meaningless, so pass `--min-rel 1` and read them yourself.

Replacing the hand-written topic layer with a general one is a rewrite of the hardest module rather than a configuration flag, and pretending otherwise would waste your time. Until then, **a field with no measured concept layer is scored by a generic concept count and printed with an UNMEASURED warning, never given phage keywords it did not earn** — a confident wrong ordering is worse than no ordering, so the honest move is to say the ranking cannot be trusted yet, not to refuse the field outright. Write one with `init-field` (see [Quickstart](#quickstart)) and bench it against your own labels (`docs/field-packs.md`) to turn that warning off.

**What generalises is the part most tools get wrong anyway:** taking a name on a paper and reliably landing on the right person's current page.

---

## What it refuses to do

**It cannot send email, and that is enforced by a test rather than by a promise.**

```bash
$ openfaculty test
PASS: 8 modules checked, none can send mail.
      The tool prepares; you send.
```

The distance between *printing an address* and *mailing 300 addresses* is about four lines of `smtplib`, and whoever writes those four lines will have a good reason at the time. **A bad first email to a lab cannot be retracted, and you get one first contact per lab.** So `test_cannot_send.py` fails the build if any module imports a mail library or mentions a mail transport, even in a string.

It also refuses in smaller ways, all of them deliberate:

- **An empty result is reported as an error, not as a finding.** If a public index returns nothing for a phrase that should match, the query is broken, not the field empty.
- **A faculty page listing forty people yields nothing.** An address is accepted only when the local part looks like the person, it is not a department office, it is the only candidate on the page, and the page's prose names them. `looked-and-refused` and `could-not-look` are counted separately, because they are different facts.
- **Your dismissals stick, and are shown rather than silently applied.** A list that has quietly dropped people is a list whose length means nothing.

---

## Where it can still be wrong

A tool that cannot tell you its own failure modes is asking you to trust it, which is worse than useful.

**The join is on a name, and a name is a bad key.** NIH RePORTER writes `STEVENSON, BRIAN`. Europe PMC writes `Yamaki S`. No source publishes an identifier the others use, so surname plus first initial is the most specific identity they actually agree on. Measured: that alone produced 463 "matches", a large fraction of them two different scientists glued together.

Two independent checks defend it, and **both were needed**:

1. **The institution must agree** between the grant and the paper.
2. **The email must be plausibly US**, because a US federal grant does not come with a `.cn` address.

Institution agreement alone still passed *Caltech ~ Tianjin University of Technology* on the word **technology**, and *Salk ~ Nankai* on **studies**. Found by reading the output, not by a test. Generic institution words are now stripped before matching.

**What can still slip through:** two scientists with the same surname and initial at the *same* institution would merge. Check the name against the grant title before you write to anyone. `--audit` shows you every match that was rejected and why.

**One surname can reach more than one person.** If you dismiss `Wang, T`, the shortlist tells you in writing when that key also covers a different Wang, because you cannot consent to a side effect you cannot see.

---

## How it's built

Nine modules, about 5,600 lines, no dependencies. The six that carry the judgement are below; `config.py`, `store.py` and `cli.py` are plumbing. The interesting parts are the places where it says no.

| Module | What it owns |
|---|---|
| `people.py` | Europe PMC search, last-author extraction, ORCID disambiguation, address backfill from open-access full text |
| `grants.py` | NIH RePORTER. Why `phage` beats `bacteriophage` as a query (456 projects against 278) |
| `nsf.py` | NSF awards. The ecology and evolution half of the field that NIH does not fund and therefore cannot see |
| `ukri.py` | UKRI Gateway to Research: all seven UK councils. The only source here that **states who the PI is** instead of inferring it from author order |
| `faculty.py` | The polite web fetcher: `robots.txt`, per-host rate limiting, an on-disk cache, and the refusal logic |
| `concepts.py` | What the words *mean*. Composition, sense, and the disqualifiers |
| `stipend.py` | Whether the money can actually employ a person. NIH's activity code, grouped by what the mechanism may pay for |
| `matching.py` | Deciding whether two records name the same person. Everything here refuses rather than guesses |

**`concepts.py` is the part worth reading.** A keyword list is spelling, not understanding, and four measured failures are encoded there:

**Make it yours: edit `profile.json`, not the code.** `concepts.py` says what a text IS about (organism patterns, concept wordings). What that means FOR YOU — which organisms you have documented bench work in, and whether a concept is `evidenced`/`adjacent`/`context`/`blocked` for you — lives in `$OPENFACULTY_HOME/profile.json` (default `~/.openfaculty/profile.json`, override with `OPENFACULTY_PROFILE`), not in a constant in this repo. Copy `profile.example.json` and replace every value with your own; with no profile file present the tool runs with every concept `context` and no evidenced organisms, and says so once on stderr.

- **An acronym is not its members.** A term list contained the literal string `eskape`, which appears **zero** times across 831 real texts. What appears is *Klebsiella pneumoniae*, *Acinetobacter baumannii*. Naming a member now counts as naming the group.
- **A macrophage is not a bacteriophage.** `-phage` is Greek for "eater" and names two unrelated things. `\bphage\b` looks safe until a PDF wraps the word across a line: *macrophage* arrives as `macro- phage`, which contains a genuine word boundary. 54 abstracts had that shape, and one put a radiation-immunology grant into the top tier of phage labs. The fix is an allowlist of virological prefixes, not a blocklist of cell types, because a blocklist fails on the next prefix nobody listed.
- **The same word means different work in different contexts.** *Phage display* and *PhIP-Seq* contain "phage" and are antibody methods. They are not suppressed, they are re-labelled as their own concept, because a text can be genuinely about phage display while not being about phage biology at all.
- **A disqualifier is a vote, not a veto.** The rule above was first written as "if a disqualifier appears anywhere, the lead is out". On a 300-word abstract that is reasonable; on a full NIH abstract it is not, and it cost two real phage labs — a jumbophage RNA-polymerase grant, thrown out for benchmarking against "the current gold-standard T7 RNA polymerase", and a phage-recombinase grant, thrown out for the word "recombineering". The subject now has to outnumber the disqualifier **3:1**, a ratio swept against 133 independently labelled abstracts rather than chosen. The obvious rule — "whichever side has more mentions" — was the **worst** option measured.

### The semantic layer that did not ship

The natural next step for a module like this is to replace it with embeddings, and that was scoped, built and **measured against it**: SPECTER-2 over the same abstracts, with anchors for the work you want *and* the work that looks like it.

**It lost, so it is not in this package.** Over 2000 paired bootstrap resamples the 95% interval on the AUROC difference is `[-0.070, +0.024]` — it contains zero, so there is no measured difference, and a `sentence-transformers` install measured **5.8 GB** on a CPU-only machine (3.2 GB of it CUDA libraries that are never used). `dependencies = []` is worth more than a tie.

The measurement was still the most valuable thing in the project that week, because it found the two defects above in the layer that *does* ship: precision `0.613 → 0.704`, recall `0.980 → 1.000`. The evidence, the labels and the script that re-derives the refusal are in [`bench/`](bench/README.md), which the package does not import.

### Relevance is only half the question

A tier-4 lead means *the science is right*. It does not mean *this lab can hire you*, and until `stipend.py` existed those two were conflated, because the tie-break was the dollar amount. Measured on 968 live FY2025-26 NIH phage awards, **18 of the 93 top-tier leads could not pay a bench seat** — and five of them were not labs at all:

```
F31  $39k  SIKIRIC, KATARINA    Hydrogel-mediated Bacteriophage Therapy...
F30  $44k  MORGAN, CHASE        Investigating the mechanism of infection...
F32  $23k  GIBBS, KYLE          Activation of the anti-phage defense DarTG...
```

On a fellowship, RePORTER's `contact_pi_name` is **the trainee**. Those are graduate students and postdocs, stored in a column called `pi_name` and offered as labs that might hire you. Emailing them to ask about openings is a category error, so the report now labels them `(fel)` and never presents them as a PI.

The mechanism is already in the project number — the `R01` in `5R01GM149834-04` — so this costs no extra request:

```bash
openfaculty grants --min-rel 4 --min-stipend 2   # only labs that could hire
```

| | Means | Examples |
|---|---|---|
| **HIRING** | Research project support; personnel are an ordinary budget line | R01, R35, R37, DP2, U01, P01, ZIA |
| **LIMITED** | The money is real but earmarked: one salary, a company, a core, a course | R43/R44 (SBIR — a *company*), R03, K24, T32, P30 |
| **NOT-A-SEAT** | The awardee **is** the trainee, or there is no personnel budget at all | F31, F32, K08, K99, S10 (a *machine*), R13 (a *meeting*) |

This is a distinction worth stating directly: *an R01 can pay a student and a K-award cannot, and right now they rank identically.* A K08 is a superb future supervisor who may hold other money, but the K08 **itself** buys one clinician-scientist's protected time.

An activity code this table does not know is ranked **as hiring** and printed as `UNKNOWN`, because hiding a real lab behind a gap in a lookup table is the costlier mistake, and an unseen code is far more likely to be an ordinary research mechanism than a fellowship.

Every relevance claim carries the phrase that triggered it. A score with no quote behind it is what once matched `rag` inside "b-**rag**-nd new lab space" and reported a retrieval-augmented-generation lab.

---

## Being a good citizen

Every request identifies itself:

```
OpenFaculty/1.0 (one researcher looking up faculty contact pages;
                 respects robots.txt; +https://github.com/JWWHaymar/OpenFaculty)
```

`faculty.py` **parses `robots.txt` before fetching**, waits between requests to the same host, caches every fetch so a second run costs nothing, and never follows a link off the host it started on. There is no spoofed browser string anywhere in the codebase: every source it queries is a public API that wants to know who is calling, and spoofing Chrome at NIH RePORTER would buy nothing while making this paragraph false.

**If you fork this, point that URL at your fork** (`OPENFACULTY_AGENT_URL`). The entire purpose of the `+url` convention is to give an annoyed sysadmin somewhere to look, and leaving it pointed here attributes your traffic to somebody who cannot answer for it.

---

## Data sources, and your responsibility

OpenFaculty is a client. It ships no data and stores nothing on a server: results go to a local SQLite database on your machine. The code is MIT licensed; **the data it retrieves is not covered by that license**, and each source sets its own terms.

| Source | What it provides | Terms |
|---|---|---|
| [NIH RePORTER](https://api.reporter.nih.gov) | federally funded grants | US government data, generally public domain; see NIH's API terms |
| [NSF Award Search](https://www.research.gov) | federally funded grants | US government data; see NSF's terms |
| [UKRI Gateway to Research](https://gtr.ukri.org) | UK publicly funded research | Open Government Licence; see UKRI's API terms |
| [Europe PMC](https://europepmc.org) | publications and abstracts | per-record licence; abstracts vary by publisher |
| [ORCID](https://orcid.org) | author identity and affiliation | public records only, per each researcher's own privacy settings |
| University faculty pages | contact details | **each institution's terms, and its `robots.txt`** |

**You are responsible for the terms of the sources you query**, and for what you do with what comes back. In particular:

- **Contact details belong to real people.** This exists to help you write *one considered email to a lab whose work you have read*. It is not a mailing-list builder, and using it as one is both rude and likely a breach of the terms above.
- **Respect the crawl rules.** Do not patch out the `robots.txt` check.
- **Bulk scraping is out of scope.** This looks up labs you have a reason to look up.

Nothing here is legal advice.

---

## Why this exists

I built it while looking for a PhD lab, because doing it by hand was taking weeks and the work never accumulated: every lab was five tabs from scratch.

It is also, honestly, a record of being wrong in public. Almost every refusal in this codebase is there because an earlier version produced a confident wrong answer and I read the output closely enough to catch it: the address that belonged to a first author rather than the PI, the radiation-immunology grant ranked as phage work, the 23 funded PIs that vanished because two modules disagreed about where a surname ended, the NSF collector that died on the first co-funded award because one JSON field is sometimes a list. None of those were found by a test. They were found by reading what the program said and not believing it.

**So the tool ranks; it does not decide.** You know your own field, and you will know within ten names whether the ordering is sane. The list is a starting point for reading, not a score to trust.

---

## License

MIT. See [LICENSE](LICENSE).

Built by [JWW Haymar](https://jwwhaymar.github.io/), with an AI agent as a working partner rather than a ghostwriter. The measurements quoted throughout are real, and were taken from live runs against the APIs named above.
