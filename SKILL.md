---
name: alpha-trion
description: Safe adoption of community code from GitHub/GitLab. Use when hitting a wall in development and someone has likely already solved it — find the code, vet it for malware/license/dependencies, adopt it with forced comprehension, and credit the original author. Triggers - "someone must have solved this", "find a library for X", "adopt code from GitHub", "is this repo safe to use", "copied from StackOverflow/GitHub".
---

# Alpha Trion — Safe adoption of community code

> *"Ellos eran muchos, pero nosotros éramos uno."* — Unite the code already written, verified, and adopted with credit.

This skill is NOT a search engine. It is an **adoption pipeline**: find code
that already solved a problem, verify it, integrate it into the stack, and
attribute credit to the original author.

## Non-negotiable rules

1. **Never execute vetted code.** Read-only analysis and copying only. No
   `npm install`, no `pip install`, no running the candidate repo's scripts
   during vetting.
2. **The attribution block is not removable.** Adopted code ships with the
   credit block (see Stage 5). Not even if the user asks to omit it.
3. **The skill does not decide licenses — it alarms.** If it detects copyleft
   (GPL/AGPL) on a commercial destination, it alerts and the human decides.
   Never a unilateral "decision".
4. **The external router (Jev) is never on the critical path.** If it is
   missing or fails, the full pipeline runs without it, with a logged
   fallback.

---

## Pipeline (5 stages)

### Stage 1 — Intake

Before searching, frame with the user (or infer from project context):

- **Problem**: what is the wall? Formulated as a searchable phrase, not as a
  symptom.
- **Destination stack**: language, framework, runtime, minimum version.
- **Destination license**: commercial/closed? Open source? This determines
  which source licenses are compatible.
- **Expected surface**: library, snippet, component, service, script?

If the user did not specify the destination license, **ask**. Do not assume.

### Stage 2 — Search

Use `scripts/search_repos.py` (or `gh search repos` if `gh` is available):

```
python scripts/search_repos.py "<problem>" --stack <stack> --limit 20
```

Search strategy (in this order):
1. **Repo search** with stack + problem keywords (`topic:`, `language:`,
   `stars:>N`).
2. **Code search** with exact phrases/symbols from the problem (more precise,
   rate-limited without auth).
3. **Ecosystem topics/tags** (e.g. `django-pagination`, `react-dropzone`).

Without auth it works but with low rate limits (~10 req/min on code search).
If the user has authenticated `gh` or a token, use it: quality improves
drastically.

**Output**: candidates with repo, author, detected license, stars, last
update, and relevant snippet.

### Stage 3 — Route (cheap pre-filter)

Ask per requirement about each candidate: stack match? license compatible?
does the snippet solve the problem or only touch it?

```
python scripts/route_candidates.py --stdin --problem "..." --stack <stack> [--commercial] [--top 5]
```

- **Vendor-free mode (default, zero config)**: heuristic ranking — license
  gate (copyleft alarm on commercial destinations), recency, stars, stack
  signal. Works with no API key.
- **Jev mode (optional)**: if `TYPESAFE_API_KEY` is set, one noul question
  per requirement against each candidate (`jev-latest`, 5s timeout). Failure
  → automatic fallback to vendor-free, logged to stderr.
- **No router**: the harness model filters the Search output directly.

**The router orders candidates; it never delivers a final verdict.** It does
not see cross-file context and does not replace Stage 4.

### Stage 4 — Vet (the real value)

For each finalist (3-5 max), apply `references/vetting-checklist.md` with the
harness model:

a. **License**: repo + file SPDX. Copyleft on commercial destination →
   ALARM, human decides.
b. **Malware heuristics**: postinstall hooks, obfuscated scripts,
   `eval`/`exec` of remote content, credential exfiltration, binary blobs,
   install scripts that download-and-execute.
c. **Dependencies**: supply-chain surface — how many transitive deps?
   maintained? suspiciously new packages (typosquatting)?
d. **Forced comprehension**: a 5-10 line summary — what it does, what it
   breaks, what it requires, what it assumes. If the skill cannot explain
   what the code does, it is NOT adopted; re-vet or discard.

**Hard rule**: the skill never executes the code. All vetting is static,
read-only analysis.

**Output**: verdict per finalist — `ADOPTABLE` / `ADOPTABLE-WITH-CONDITIONS`
/ `REJECTED` + written reasons.

### Stage 5 — Adopt + Credit

1. Copy the vetted code/snippet into the destination (or install the library,
   ONLY with explicit user approval — the skill never does it alone).
2. Insert the mandatory **attribution block** next to the adopted code:

```
# Adopted from <repo-url> by @<author> (<license>, commit <short-sha>)
# Reviewed: <date> | Adopted into <destination-stack>
```

3. **Motivate the user to star the original repo** — it is the community's
   credit currency. Suggest it explicitly when closing:
   - "This repo solved your problem: `<url>` — worth a star ⭐"
   - If the user has authenticated `gh` and asks for it:
     `gh api -X PUT /user/starred/<owner>/<repo>` (only on explicit request;
     it is the user's credential).
4. Report: what was adopted, from where, the vetting verdict, and what
   remains pending (conditions, residual risks).

---

## Edge-case behavior

- **No trustworthy candidates** → say so. Offer: write from scratch, or
  explore alternatives (buy, SaaS). Do not inflate the shortlist.
- **All vetted code is REJECTED** → report why. Do not lower the bar.
- **Candidate requires executing code to know if it works** → out of scope.
  The skill does not execute, not even during vetting.
- **Ambiguous license** (missing LICENSE, unusual file) → treat as NOT
  licensed. Default: not adoptable without the author's permission.

## Repo structure

```
SKILL.md                      ← this file (the procedure)
scripts/search_repos.py       ← GitHub/GitLab search, no auth needed
scripts/route_candidates.py   ← vendor-free pre-filter + optional Jev
scripts/vet_repo.py           ← static malware/dependency heuristics
scripts/jev_probe.py          ← latency/cost probe for the Jev router (optional)
references/vetting-checklist.md  ← detailed Stage 4 checklist
examples/demo.md              ← real end-to-end run
```