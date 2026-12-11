# Vetting Checklist — Alpha Trion

Apply per finalist (max 3-5). Everything is **static, read-only analysis** —
the skill NEVER executes code from the candidate repo.

Final verdict per candidate: `ADOPTABLE` / `ADOPTABLE-WITH-CONDITIONS` /
`REJECTED` + written reasons.

---

## 1. License

- [ ] Does `LICENSE` / `LICENSE.md` / `COPYING` exist at the root?
- [ ] Identifiable SPDX (MIT, Apache-2.0, BSD, ISC, MPL, GPL, AGPL, ...)?
- [ ] Source files with SPDX headers contradicting the root LICENSE?
- [ ] Dependencies with stricter licenses than the repo (GPL deps inside an
      MIT repo)?
- [ ] **No license = not licensed.** Not adoptable without the author's
      written permission.

### Compatibility matrix (destination → source)

| Destination | Acceptable source | Alarm source |
|---|---|---|
| Commercial closed | MIT, BSD, Apache-2.0, ISC, Unlicense, Public domain | GPL, AGPL, LGPL (dynamic linking), SSPL, BUSL |
| Open-source copyleft | everything (copyleft-compatible) | AGPL if you do not offer your service code |
| Open-source permissive | everything | GPL if you distribute and do not accept copyleft |

**Rule**: on alarm → inform the human with details. The skill does NOT
decide; the human decides.

## 2. Malware heuristics (known-bad signals)

Flag any of these → `REJECTED`, or at least `ADOPTABLE-WITH-CONDITIONS` with
human review:

- [ ] `postinstall` / `preinstall` hooks in `package.json` that execute code
      (especially if they download from the network)
- [ ] Install scripts doing `curl | sh`, `wget` + `chmod +x` + execution
- [ ] Obfuscated code: 1-2 character variables in loops, long base64/hex
      strings, `eval`/`Function()` with dynamic content
- [ ] Credential reading: `process.env` tokens/API keys sent over HTTP,
      `~/.aws`, `~/.ssh`, keychains, the user's `.env`
- [ ] Binary blobs (.exe, .dll, .so, .bin) without clear purpose or
      verifiable signature
- [ ] Install scripts pulling from a registry different from the declared one
      (typosquatting: `lodash` vs `1odash`, `requests` vs `guquests`)
- [ ] CI workflows exfiltrating secrets (`ACTIONS_STEP_DEBUG`, printed
      `secrets`, uploads to external domains)
- [ ] Commits with "update" messages touching only install scripts (typical
      package-compromise pattern)
- [ ] Repo forked from a famous project with inflated stars or fake
      contributors

## 3. Dependencies / supply chain

- [ ] Count direct and transitive deps (does the library drag 200 packages?)
- [ ] Unmaintained deps (last release > 2-3 years) with known CVEs?
- [ ] New deps (< 6 months) with names suspiciously similar to famous
      packages?
- [ ] Lockfile committed? (good signal for reproducible builds)
- [ ] Can the vetted code work with minimal deps, or does it demand the full
      tree?

## 4. Repo health (weak signal, not a hard filter)

- [ ] Recently updated? (dead repo ≠ malicious, but risky)
- [ ] Issues active and answered? PRs merged by a real maintainer?
- [ ] Existing tests? (not mandatory, but their absence raises adoption risk)
- [ ] Proportional stars/forks? (1000 stars and 0 contributors is unusual)
- [ ] Security issues closed without response?

## 5. Forced comprehension (final gate)

Before emitting `ADOPTABLE`, the skill must be able to write, without
executing anything:

- [ ] **What it does**: 1-2 concrete sentences.
- [ ] **What it requires**: runtime, deps, configuration.
- [ ] **What it breaks / what it assumes**: versions, globals, side effects.
- [ ] **How it integrates** into the destination stack (target file, entry
      point).

If it cannot be explained → NOT adopted. Return to Search with better
candidates, or write from scratch.

---

## Vetting output format

```yaml
candidate: <owner>/<repo> @ <commit-sha>
license: <SPDX> | MISSING | AMBIGUOUS
malware_signals: [list or empty]
supply_chain: <deps summary>
repo_health: <1-line summary>
comprehension: <what it does / requires / breaks>
verdict: ADOPTABLE | ADOPTABLE-WITH-CONDITIONS | REJECTED
conditions: [if applicable]
attribution:
  author: @<author>
  url: <repo-url>
  license: <SPDX>
  commit: <short-sha>
```