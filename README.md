# Alpha Trion

> *"Ellos eran muchos, pero nosotros éramos uno."* — unite the code already written, verified, and adopted with credit.

**Safe adoption of community code.** When you hit a wall that someone on
GitHub/GitLab has already solved, Alpha Trion is the pipeline that finds it,
verifies it, and adopts it *with credit* — instead of copy-pasting blind.

It is **not a search engine**. The search already exists (GitHub's API). The
value is in the **vetting** and in **adoption with forced comprehension and
attribution**.

[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![Dependencies](https://img.shields.io/badge/dependencies-zero-brightgreen)]()
[![License: MIT](https://img.shields.io/badge/license-MIT-yellow)](LICENSE)
[![Status](https://img.shields.io/badge/status-v0.1.0--dogfooding-orange)]()

## Why

Every day, developers (and AI agents) copy code from GitHub into production
projects with:

- **No license check** — GPL code inside a commercial product is a lawsuit generator.
- **No malware scan** — `postinstall` hooks, obfuscated scripts, credential exfiltration.
- **No supply-chain review** — dependency surfaces nobody looked at.
- **No attribution** — the original author gets nothing; the community starves.

Alpha Trion makes "find it, check it, credit it" the default path instead of
the exception. It is designed as an **agent skill** (a procedure any LLM
harness can follow) plus zero-dependency Python scripts that do the mechanical
parts.

## Pipeline

```
intake → search → route → vet → adopt + credit
```

| Stage | What happens | Tooling |
|---|---|---|
| **1. Intake** | Frame the problem as a searchable phrase; identify destination stack + license | Agent + user |
| **2. Search** | Repo/code search on GitHub + GitLab, with `language:`/`topic:`/`stars:` filters | `scripts/search_repos.py` |
| **3. Route** | Cheap pre-filter: stack match, license compatibility, "does it solve it or just touch it?" | `scripts/route_candidates.py` (vendor-free default, optional Jev router) |
| **4. Vet** | License/SPDX + copyleft alarm, malware heuristics, supply-chain surface, forced comprehension | `references/vetting-checklist.md` + `scripts/vet_repo.py` as signal |
| **5. Adopt + Credit** | Integrate into the stack with a **non-removable attribution block** + star suggestion to the author | Agent |

## Quickstart

As a standalone toolchain (no config, no auth required):

```console
# 1. Find candidates
python scripts/search_repos.py "csv" --stack python --limit 15

# 2. Pre-filter (vendor-free heuristics)
python scripts/search_repos.py "csv" --stack python | python scripts/route_candidates.py --stdin --problem "parse CSV robustly" --stack python --top 3

# 3. Static vetting of a finalist
python scripts/vet_repo.py wireservice/csvkit
```

As an agent skill: point your harness at [`SKILL.md`](SKILL.md) — it contains
the full procedure, the non-negotiable rules, and edge-case behavior. The
scripts are its mechanical arms; the judgment stays with the model.

Real end-to-end output: [`examples/demo.md`](examples/demo.md).

## Router architecture (three layers)

The route stage is deliberately cheap and never a bottleneck:

1. **Vendor-free (default)** — heuristic ranking: license gate (copyleft alarm
   on commercial destinations), recency, stars, stack signal. Zero config.
2. **Jev router (optional)** — if `TYPESAFE_API_KEY` is set, one cheap
   classification question per requirement per candidate (~350ms, ~$0.00005/call,
   measured). On any failure: automatic fallback to layer 1, logged.
3. **Harness model** — if no router runs, the agent's model filters the search
   output directly.

The router **orders candidates; it never delivers the final verdict.** It does
not see cross-file context and is never on the critical path. The final
judgment (Etapa 4) is always made by the harness model against
[`references/vetting-checklist.md`](references/vetting-checklist.md).

## Security posture — non-negotiables

1. **The skill never executes vetted code.** Read-only analysis only. No
   `npm install`, no `pip install`, no running candidate scripts.
2. **The attribution block is not removable.** Adopted code ships with credit.
3. **Licenses: alarm, never decide.** Copyleft detected on a commercial
   destination → the human decides, always.
4. **The external router is never on the critical path.** Pipeline completes
   without it, with a logged fallback.
5. **No license = not licensed.** Not adoptable without the author's permission.

## Requirements

- **Python 3.10+** — stdlib only, zero dependencies.
- **No auth required** — works out of the box (lower rate limits). With
  `GITHUB_TOKEN` or authenticated `gh`, search quality and limits improve.
- **No MCP, no config** — any harness that can read Markdown and run Python
  can use it.

## Honest limitations

- Vetting is **heuristic and static**. Absence of signals is *not* a guarantee
  of innocence — it is a safety net, not a certification seal.
- The pipeline optimizes for *finding and screening*, not for deep code audit.
  A finalist still deserves a human read before production.
- The final adoption decision is **always human**.

## Status & roadmap

**v0.1.0 — dogfooding.** The pipeline is proven end-to-end on real cases
(see [`examples/demo.md`](examples/demo.md)) and is now embedded in active
development workflows: every real "wall" triggers a run, and every run is
logged. If two weeks of real usage produce zero adoptions, the gate says
archive it without guilt.

Roadmap ideas (not commitments):

- [ ] Code-search-assisted vetting (fetch specific suspicious files automatically)
- [ ] Verdict export formats (SARIF, JSON report)
- [ ] More router backends behind the same interface

## Contributing

Issues and PRs welcome. Ground rules:

- Zero dependencies is a feature — keep stdlib-only in `scripts/`.
- Never add execution of candidate-repo code anywhere in the pipeline.
- License decisions belong to humans; contributions that change that default
  will be rejected.

## License

[MIT](LICENSE) © Leon Gael LLC

---

*Named after the Archive Keeper of Cybertron: the one who unites what was
scattered, keeps it alive, and carries the memory forward.*