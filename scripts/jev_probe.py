#!/usr/bin/env python3
"""Alpha Trion — Jev probe: measures latency, cost, and calibration of the real router.

Validates the Jev integration against the TypeSafe API with real candidates.
Requires TYPESAFE_API_KEY in the environment. READ-ONLY against Jev (only
classification POSTs; executes and installs nothing).

Usage:
    # probe with real candidates from a search:
    python jev_probe.py --problem "parse CSV robustly" --stack python
    # or from a previous search JSON:
    python jev_probe.py --from-file search.json --problem "..." --stack python

Output: JSON with per-call latency, token usage, noul scores, and a
calibration verdict (do the scores separate good candidates from bad ones?).
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

UA = "alpha-trion-skill/0.1 (community-code-adoption)"
JEV_ENDPOINT = "https://api.typesafe.ai/v1/systemone"
JEV_MODEL = "jev-latest"
TIMEOUT = 10


def log(msg: str) -> None:
    print(f"[probe] {msg}", file=sys.stderr)


def ask_jev(key: str, state: str, problem: str, stack: str, commercial: bool) -> dict:
    """One run of 3 noul questions. Returns answers + usage + latency ms."""
    body = {
        "model": JEV_MODEL,
        "state": state,
        "questions": {
            "stack_match": {
                "type": "noul",
                "instructions": f"The repository's tech stack matches '{stack}'",
            },
            "solves": {
                "type": "noul",
                "instructions": f"The repository plausibly solves: {problem}",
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
    t0 = time.monotonic()
    req = urllib.request.Request(
        JEV_ENDPOINT,
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": UA},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    latency_ms = round((time.monotonic() - t0) * 1000)
    answers = data.get("answers", {})
    return {
        "latency_ms": latency_ms,
        "model_answered": data.get("model"),
        "usage": data.get("usage", {}),
        "scores": {k: v.get("noul") for k, v in answers.items()},
    }


def candidate_state(c: dict) -> str:
    return json.dumps(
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


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    key = os.environ.get("TYPESAFE_API_KEY")
    if not key:
        raise SystemExit("[probe] TYPESAFE_API_KEY not set. Get one at console.typesafe.ai")

    ap = argparse.ArgumentParser(description="Alpha Trion Jev probe")
    ap.add_argument("--problem", required=True)
    ap.add_argument("--stack", default="")
    ap.add_argument("--commercial", action="store_true")
    ap.add_argument("--from-file", help="search JSON (output of search_repos.py)")
    ap.add_argument("--search-query", help="if no --from-file, search GitHub for this")
    ap.add_argument("--limit", type=int, default=6, help="candidates to probe")
    args = ap.parse_args()

    if args.from_file:
        # utf-8-sig: PowerShell Out-File writes a BOM; tolerate both.
        with open(args.from_file, encoding="utf-8-sig") as f:
            candidates = json.load(f).get("candidates", [])
    elif args.search_query:
        log(f"fetching candidates: {args.search_query}")
        out = subprocess.run(
            [sys.executable, os.path.join(os.path.dirname(__file__), "search_repos.py"),
             args.search_query, "--provider", "github", "--limit", str(args.limit)],
            capture_output=True, text=True, encoding="utf-8",
        )
        candidates = json.loads(out.stdout).get("candidates", [])
    else:
        raise SystemExit("[probe] provide --from-file or --search-query")

    if not candidates:
        raise SystemExit("[probe] no candidates")

    results = []
    total_input_tokens = 0
    for c in candidates[: args.limit]:
        name = c.get("full_name") or c.get("repo")
        try:
            r = ask_jev(key, candidate_state(c), args.problem, args.stack, args.commercial)
            r["repo"] = name
            r["stars"] = c.get("stars")
            r["license"] = c.get("license")
            results.append(r)
            total_input_tokens += r["usage"].get("input_tokens", 0)
            log(f"{name}: solves={r['scores'].get('solves')} stack={r['scores'].get('stack_match')} "
                f"lic={r['scores'].get('license_ok')} ({r['latency_ms']}ms)")
        except urllib.error.HTTPError as e:
            log(f"{name}: HTTP {e.code} — {e.read().decode('utf-8', 'replace')[:200]}")
            results.append({"repo": name, "error": f"HTTP {e.code}"})
        except Exception as e:  # noqa: BLE001
            log(f"{name}: {e}")
            results.append({"repo": name, "error": str(e)})
        time.sleep(0.3)  # polite pacing

    ok = [r for r in results if "scores" in r]
    latencies = [r["latency_ms"] for r in ok]
    # Simple calibration: do the scores separate? (high vs low solves range)
    solves = sorted((r["scores"].get("solves") or 0) for r in ok)
    calibration = {
        "n_ok": len(ok),
        "latency_avg_ms": round(sum(latencies) / len(latencies)) if latencies else None,
        "latency_p95_ms": sorted(latencies)[int(len(latencies) * 0.95) - 1] if len(latencies) >= 2 else (latencies[0] if latencies else None),
        "solves_min": solves[0] if solves else None,
        "solves_max": solves[-1] if solves else None,
        "separation": round(solves[-1] - solves[0], 3) if len(solves) >= 2 else None,
        "total_input_tokens": total_input_tokens,
        "estimated_cost_usd": round(total_input_tokens / 1_000_000 * 0.13, 5),  # order of magnitude; adjust with official pricing
    }
    json.dump({"calibration": calibration, "results": results}, sys.stdout, indent=2, ensure_ascii=False)
    print()


if __name__ == "__main__":
    main()