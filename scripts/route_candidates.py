#!/usr/bin/env python3
"""Alpha Trion — candidate router (pre-filter).

Takes search candidates and ranks/shortlists them by requirement fit.

Two modes:
  1. vendor-free (default, no API key needed): heuristic ranking —
     license compatibility + recency + stars + stack signal.
  2. Jev router (TYPESAFE_API_KEY set): one noul/choice question per
     requirement against each candidate's summary. Cheap pre-filter only.

Jev is NEVER the final evaluator and NEVER in the critical path: on any
failure (no key, timeout, 429/529, malformed answer) the script logs to
stderr and falls back to the vendor-free ranking. Exit code is always 0
unless the input itself is invalid.

Usage:
    python route_candidates.py candidates.json --problem "..." --stack python [--commercial] [--top 5]
    python route_candidates.py --stdin ...   (read search output from stdin)
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

UA = "alpha-trion-skill/0.1 (community-code-adoption)"
JEV_ENDPOINT = "https://api.typesafe.ai/v1/systemone"
JEV_MODEL = "jev-latest"
JEV_TIMEOUT = 5  # short, per non-negotiable rule: Jev never in critical path

# License compatibility by destination type.
COMPATIBLE_COMMERCIAL = {"MIT", "BSD-2-Clause", "BSD-3-Clause", "Apache-2.0", "ISC", "Unlicense", "0BSD", " WTFPL", "NONE"}
ALARM_COMMERCIAL = {"GPL-2.0", "GPL-3.0", "AGPL-3.0", "LGPL-2.1", "LGPL-3.0", "MPL-2.0", "SSPL-1.0", "BUSL-1.1"}
# Permissive OSS destinations accept everything except strong-copyleft surprises; keep simple.
COMPATIBLE_OSS = COMPATIBLE_COMMERCIAL | ALARM_COMMERCIAL


def log(msg: str) -> None:
    print(f"[route] {msg}", file=sys.stderr)


def heuristic_score(c: dict, commercial: bool) -> tuple[float, list[str]]:
    """Vendor-free ranking: license gate + recency + stars + stack match."""
    score = 0.0
    notes: list[str] = []
    lic = (c.get("license") or "NONE").upper()

    if commercial and lic in ALARM_COMMERCIAL:
        return -1.0, [f"ALARM: {lic} copyleft on commercial destination — human decides"]
    if lic in COMPATIBLE_COMMERCIAL or lic in COMPATIBLE_OSS:
        score += 2.0
    else:
        notes.append(f"license '{lic}' not in the map — review manually")

    stars = c.get("stars") or 0
    if stars >= 5000:
        score += 3.0
    elif stars >= 500:
        score += 2.0
    elif stars >= 50:
        score += 1.0

    pushed = c.get("updated_at") or ""
    if pushed >= "2025":
        score += 2.0
    elif pushed >= "2023":
        score += 1.0
    else:
        notes.append("repo not updated recently")

    if c.get("archived"):
        score -= 3.0
        notes.append("repo archived")
    if c.get("fork"):
        score -= 1.0
        notes.append("is a fork")

    stack = (c.get("language") or "").lower()
    if stack and stack in (c.get("_stack_hint") or "").lower():
        score += 1.0

    return score, notes


def jev_route(candidates: list[dict], problem: str, stack: str, commercial: bool) -> list[dict] | None:
    """Ask Jev per-candidate. Returns None on ANY failure (fallback engaged)."""
    key = os.environ.get("TYPESAFE_API_KEY")
    if not key:
        log("TYPESAFE_API_KEY not set → vendor-free mode (heuristic ranking)")
        return None

    scored = []
    for c in candidates:
        summary = json.dumps(
            {
                "repo": c.get("full_name") or c.get("repo"),
                "description": c.get("description"),
                "language": c.get("language"),
                "license": c.get("license"),
                "stars": c.get("stars"),
                "topics": c.get("topics"),
            },
            ensure_ascii=False,
        )
        body = {
            "model": JEV_MODEL,
            "state": summary,
            "questions": {
                "stack_match": {
                    "type": "noul",
                    "instructions": f"The repository's tech stack matches the required stack '{stack}'",
                },
                "solves": {
                    "type": "noul",
                    "instructions": f"The repository plausibly solves this problem: {problem}",
                },
                "license_ok": {
                    "type": "noul",
                    "instructions": (
                        "The license is compatible with a commercial closed-source destination"
                        if commercial
                        else "The license is compatible with an open-source destination"
                    ),
                },
            },
        }
        try:
            req = urllib.request.Request(
                JEV_ENDPOINT,
                data=json.dumps(body).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                    "User-Agent": UA,
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=JEV_TIMEOUT) as resp:
                answers = json.loads(resp.read().decode("utf-8")).get("answers", {})
            stack_p = answers.get("stack_match", {}).get("noul", 0.0)
            solves_p = answers.get("solves", {}).get("noul", 0.0)
            lic_p = answers.get("license_ok", {}).get("noul", 0.0)
            score = solves_p * 3.0 + stack_p * 2.0 + lic_p * 2.0
            out = dict(c)
            out["_jev"] = {"stack_match": stack_p, "solves": solves_p, "license_ok": lic_p, "score": round(score, 3)}
            scored.append(out)
            log(f"jev: {out.get('full_name') or out.get('repo')} → score {score:.2f}")
        except urllib.error.HTTPError as e:
            if e.code in (429, 529):
                time.sleep(1)  # one gentle backoff, then give up
            log(f"jev HTTP {e.code} on {c.get('full_name')} → vendor-free fallback for the rest")
            return None
        except Exception as e:  # noqa: BLE001 — router failure must never break pipeline
            log(f"jev failed ({e}) → vendor-free fallback for the rest")
            return None
    return scored


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser(description="Alpha Trion candidate router")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("file", nargs="?", help="search JSON (output of search_repos.py)")
    src.add_argument("--stdin", action="store_true", help="read JSON from stdin")
    ap.add_argument("--problem", required=True, help="problem, formulated as a phrase")
    ap.add_argument("--stack", default="", help="destination stack")
    ap.add_argument("--commercial", action="store_true", help="commercial closed-source destination")
    ap.add_argument("--top", type=int, default=5, help="shortlist size")
    ap.add_argument("--no-jev", action="store_true", help="force vendor-free mode")
    args = ap.parse_args()

    if args.no_jev:
        os.environ.pop("TYPESAFE_API_KEY", None)

    # utf-8-sig: PowerShell Out-File writes a BOM; tolerate both.
    raw = sys.stdin.read() if args.stdin else open(args.file, encoding="utf-8-sig").read()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise SystemExit(f"[input] invalid JSON: {e}")
    candidates = data.get("candidates", data if isinstance(data, list) else [])
    if not candidates:
        raise SystemExit("[input] no candidates in the JSON.")

    for c in candidates:
        c["_stack_hint"] = args.stack

    # Always compute heuristic ranking first (it is the fallback AND the floor).
    ranked = []
    for c in candidates:
        score, notes = heuristic_score(c, args.commercial)
        out = dict(c)
        out["_heuristic"] = {"score": round(score, 2), "notes": notes}
        ranked.append(out)

    jev_results = None if args.no_jev else jev_route(ranked, args.problem, args.stack, args.commercial)

    if jev_results is not None:
        # Merge: jev score dominates ordering; heuristic notes preserved.
        heur_by_repo = {r.get("full_name") or r.get("repo"): r for r in ranked}
        for r in jev_results:
            key = r.get("full_name") or r.get("repo")
            r["_heuristic"] = heur_by_repo.get(key, {}).get("_heuristic", {})
        final = sorted(jev_results, key=lambda r: r["_jev"]["score"], reverse=True)
        mode = "jev+heuristic"
    else:
        final = sorted(ranked, key=lambda r: r["_heuristic"]["score"], reverse=True)
        mode = "vendor-free"

    shortlist = final[: args.top]
    result = {
        "mode": mode,
        "problem": args.problem,
        "stack": args.stack,
        "destination": "commercial" if args.commercial else "open-source",
        "total_candidates": len(final),
        "shortlist": shortlist,
        "note": "The router pre-filters; the final verdict is issued by the harness model using references/vetting-checklist.md.",
    }
    json.dump(result, sys.stdout, indent=2, ensure_ascii=False)
    print()


if __name__ == "__main__":
    main()