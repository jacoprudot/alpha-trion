# Changelog

All notable changes to this project are documented in this file.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versioning follows [SemVer](https://semver.org/).

## [0.1.0] — 2026-12-11

First public release. Early stage: the pipeline is proven end-to-end on real
cases, but it is being dogfooded through active development workflows before
the API stabilizes.

### Added

- `SKILL.md` — the full adoption pipeline as an agent skill procedure:
  intake → search → route → vet → adopt + credit. Includes non-negotiable
  rules (never execute vetted code, non-removable attribution block,
  license alarms go to the human, router never on the critical path).
- `scripts/search_repos.py` — GitHub + GitLab repo/code search, stdlib only,
  works without auth, respects `GITHUB_TOKEN` / `GITLAB_TOKEN`.
- `scripts/route_candidates.py` — three-layer pre-filter: vendor-free
  heuristic ranking (default, zero config), optional Jev router via
  `TYPESAFE_API_KEY`, logged fallback on failure.
- `scripts/vet_repo.py` — static heuristic vetting (license/SPDX, malware
  patterns, supply-chain surface) with per-repo@commit verdict cache
  (TTL 30 days). READ-ONLY by design.
- `scripts/jev_probe.py` — latency/cost/calibration probe for the Jev router
  mode (requires `TYPESAFE_API_KEY`).
- `references/vetting-checklist.md` — detailed Etapa 4 checklist: license
  compatibility matrix, malware heuristics, dependency surface, forced
  comprehension.
- `examples/demo.md` — real end-to-end run output ("csv parser" → csvkit).

### Known limitations

- Vetting is heuristic and static. Absence of signals is not a guarantee of
  innocence; it is a safety net, not a certification seal.
- The final adoption decision is always human.