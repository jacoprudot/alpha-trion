#!/usr/bin/env python3
"""Alpha Trion — repo/code search over GitHub + GitLab public APIs.

Zero dependencies (stdlib only). Works without auth (rate-limited);
respects GITHUB_TOKEN / GITLAB_TOKEN env vars when present.

Usage:
    python search_repos.py "django pagination" --stack python --limit 15
    python search_repos.py "csv parser" --provider gitlab --kind code

Output: JSON array of candidates to stdout (the harness model consumes it).
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "alpha-trion-skill/0.1 (community-code-adoption)"
TIMEOUT = 15


def _get(url: str, headers: dict):
    req = urllib.request.Request(url, headers={"User-Agent": UA, **headers})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8")), dict(resp.headers)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:300]
        if e.code == 403 and "rate limit" in body.lower():
            reset = e.headers.get("X-RateLimit-Reset")
            raise SystemExit(
                f"[rate-limit] {url}\nReset at epoch {reset}. "
                "Set GITHUB_TOKEN/GITLAB_TOKEN or wait."
            )
        raise SystemExit(f"[http {e.code}] {url}\n{body}")
    except urllib.error.URLError as e:
        raise SystemExit(f"[network] {url}: {e.reason}")


def gh_headers() -> dict:
    tok = os.environ.get("GITHUB_TOKEN")
    return {"Authorization": f"Bearer {tok}"} if tok else {}


def gl_headers() -> dict:
    tok = os.environ.get("GITLAB_TOKEN")
    return {"PRIVATE-TOKEN": tok} if tok else {}


KNOWN_LANGUAGES = {
    "python", "javascript", "typescript", "go", "rust", "java", "c", "cpp", "c++",
    "ruby", "php", "c#", "csharp", "elixir", "kotlin", "swift", "scala", "haskell",
    "dart", "lua", "perl", "r", "julia", "zig",
}


def build_repo_query(keywords: str, stack: str | None, kind: str) -> str:
    parts = [keywords]
    if kind == "repos" and stack:
        s = stack.lower().strip()
        # language: is more reliable for real languages; topic: for frameworks/ecosystems.
        parts.append(f"language:{s}" if s in KNOWN_LANGUAGES else f"topic:{s}")
    return " ".join(parts)


def search_github_repos(query: str, limit: int) -> list[dict]:
    # Sort by best-match; stars filter optional via "stars:>N" in query.
    url = (
        "https://api.github.com/search/repositories?"
        + urllib.parse.urlencode(
            {"q": query, "sort": "best match", "order": "desc", "per_page": min(limit, 100)}
        )
    )
    data, _ = _get(url, gh_headers())
    out = []
    for item in data.get("items", [])[:limit]:
        out.append(
            {
                "provider": "github",
                "kind": "repo",
                "full_name": item.get("full_name"),
                "url": item.get("html_url"),
                "description": (item.get("description") or "")[:200],
                "stars": item.get("stargazers_count"),
                "language": item.get("language"),
                "license": (item.get("license") or {}).get("spdx_id") if item.get("license") else None,
                "topics": item.get("topics", [])[:10],
                "updated_at": item.get("pushed_at"),
                "archived": item.get("archived", False),
                "fork": item.get("fork", False),
            }
        )
    return out


def search_github_code(query: str, limit: int) -> list[dict]:
    url = (
        "https://api.github.com/search/code?"
        + urllib.parse.urlencode({"q": query, "per_page": min(limit, 100)})
    )
    data, _ = _get(url, gh_headers())
    out = []
    for item in data.get("items", [])[:limit]:
        repo = item.get("repository") or {}
        out.append(
            {
                "provider": "github",
                "kind": "code",
                "path": item.get("path"),
                "url": item.get("html_url"),
                "repo": repo.get("full_name"),
                "repo_url": repo.get("html_url"),
                "license": (repo.get("license") or {}).get("spdx_id") if repo.get("license") else None,
                "stars": repo.get("stargazers_count"),
            }
        )
    return out


def search_gitlab(query: str, kind: str, limit: int) -> list[dict]:
    if kind == "repos":
        url = (
            "https://gitlab.com/api/v4/projects?"
            # No order_by: relevance is the default for search; "relevance" is not a valid value.
            + urllib.parse.urlencode(
                {"search": query, "per_page": min(limit, 100), "simple": "true"}
            )
        )
        data, _ = _get(url, gl_headers())
        return [
            {
                "provider": "gitlab",
                "kind": "repo",
                "full_name": p.get("path_with_namespace"),
                "url": p.get("web_url"),
                "description": (p.get("description") or "")[:200],
                "stars": p.get("star_count"),
                "language": None,
                "license": None,  # requires per-project detail call; leave for vetting stage
                "topics": [],
                "updated_at": p.get("last_activity_at"),
            }
            for p in data[:limit]
        ]
    # GitLab has no public global code search; degrade to project search.
    print("[warn] GitLab has no public global code search; falling back to project search.", file=sys.stderr)
    return search_gitlab(query, "repos", limit)


def main() -> None:
    # Windows console defaults (cp1252) choke on unicode in repo descriptions.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser(description="Alpha Trion repo/code search (GitHub + GitLab)")
    ap.add_argument("query", help="problem keywords")
    ap.add_argument("--stack", help="stack/technology (e.g. python, react)")
    ap.add_argument("--provider", choices=["github", "gitlab", "both"], default="both")
    ap.add_argument("--kind", choices=["repos", "code"], default="repos")
    ap.add_argument("--limit", type=int, default=15)
    ap.add_argument("--stars", type=int, help="minimum stars filter (GitHub repos only)")
    args = ap.parse_args()

    query = build_repo_query(args.query, args.stack, args.kind)
    if args.stars and args.provider in ("github", "both") and args.kind == "repos":
        query += f" stars:>{args.stars}"

    results: list[dict] = []
    providers = ["github", "gitlab"] if args.provider == "both" else [args.provider]
    for prov in providers:
        try:
            if prov == "github":
                if args.kind == "repos":
                    results += search_github_repos(query, args.limit)
                else:
                    results += search_github_code(query, args.limit)
            else:
                results += search_gitlab(query, args.kind, args.limit)
        except SystemExit as e:
            # One provider failing (rate limit) must not kill the other.
            print(f"[warn] {prov}: {e}", file=sys.stderr)
        time.sleep(1)  # gentle pacing, avoid unauthenticated rate limits

    # Dedup by url, keep order.
    seen: set[str] = set()
    deduped = []
    for r in results:
        key = r.get("url") or r.get("repo_url")
        if key and key not in seen:
            seen.add(key)
            deduped.append(r)

    json.dump({"query": query, "count": len(deduped), "candidates": deduped}, sys.stdout, indent=2, ensure_ascii=False)
    print()


if __name__ == "__main__":
    main()