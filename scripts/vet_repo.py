#!/usr/bin/env python3
"""Alpha Trion — static heuristic vetting of a GitHub repo.

READ-ONLY. Fetches file tree + selected files via GitHub REST API and scans
for known-bad patterns. NEVER executes repo code, never installs anything.

Usage:
    python vet_repo.py owner/repo
    python vet_repo.py https://github.com/owner/repo --max-files 200

Output: JSON verdict with signals (harness model does the final judgment).
Verdicts are cached per repo@commit (~/.alpha-trion/vet-cache.json, TTL 30d).
Env: GITHUB_TOKEN (optional, raises rate limit).
"""

import argparse
import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "alpha-trion-skill/0.1 (community-code-adoption)"
TIMEOUT = 20
MAX_FILE_BYTES = 150_000  # skip huge files; obfuscation hides in big blobs too but keep it sane
CACHE_TTL_DAYS = 30
CACHE_PATH = os.path.join(os.path.expanduser("~"), ".alpha-trion", "vet-cache.json")

SUSPICIOUS_INSTALL_PATTERNS = [
    (r"curl[^|\n]*\|\s*(ba)?sh", "curl-pipe-to-shell in install script"),
    (r"wget[^|\n]*\|\s*(ba)?sh", "wget-pipe-to-shell in install script"),
    (r"Invoke-Expression|iex\s*\(", "PowerShell IEX in install script"),
    (r"chmod\s+\+x[^&|]*&&", "download + chmod +x chained"),
]

EXFIL_PATTERNS = [
    (r"process\.env\.[A-Z_]*(TOKEN|KEY|SECRET|PASSWORD|CREDENTIAL)[A-Z_]*", "credential read from env"),
    (r"~?/\.?(aws|ssh|gnupg)/", "credential directory read (~/.aws, ~/.ssh)"),
    (r"security\s+find-(generic|internet)-password", "macOS keychain access"),
    (r"(requests|urllib|fetch|http\.client)\S{0,40}(post|POST)\s*\(", "network POST (review context manually)"),
]

OBFUSCATION_PATTERNS = [
    (r"eval\s*\(\s*(atob|Buffer\.from|base64)", "eval of base64 content"),
    (r"Function\s*\(\s*[\"'][a-z0-9+/=]{40,}", "Function() with obfuscated string"),
    (r"[A-Za-z0-9+/]{200,}={0,2}", "long suspicious base64/hex string"),
]

BINARY_EXTS = {".exe", ".dll", ".so", ".dylib", ".bin", ".dat", ".o", ".a", ".pyd", ".jar", ".war"}

LIFECYCLE_HOOKS = {"preinstall", "postinstall", "prepare", "prepack", "postpack"}


def _get(url: str, headers: dict):
    req = urllib.request.Request(url, headers={"User-Agent": UA, **headers})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise SystemExit(f"[http {e.code}] {url}\n{e.read().decode('utf-8', 'replace')[:300]}")


def headers() -> dict:
    tok = os.environ.get("GITHUB_TOKEN")
    return {"Authorization": f"Bearer {tok}"} if tok else {}


def parse_repo_arg(arg: str) -> str:
    m = re.search(r"github\.com[/:]([^/]+/[^/#?]+)", arg)
    if m:
        return m.group(1).removesuffix(".git")
    if re.fullmatch(r"[\w.-]+/[\w.-]+", arg):
        return arg
    raise SystemExit(f"[input] Cannot parse '{arg}'. Usage: owner/repo or GitHub URL.")


def scan_text(rel_path: str, text: str) -> list[dict]:
    signals = []
    is_install_script = os.path.basename(rel_path) in {"install.sh", "setup.sh", "postinstall.js", "preinstall.js"} or (
        rel_path.endswith(".sh") and "install" in rel_path.lower()
    )
    for pattern, label in SUSPICIOUS_INSTALL_PATTERNS:
        if is_install_script and re.search(pattern, text, re.IGNORECASE):
            signals.append({"file": rel_path, "signal": label})
    for pattern, label in EXFIL_PATTERNS:
        if re.search(pattern, text):
            signals.append({"file": rel_path, "signal": label})
    for pattern, label in OBFUSCATION_PATTERNS:
        if re.search(pattern, text):
            signals.append({"file": rel_path, "signal": label})
    return signals


def _load_cache() -> dict:
    try:
        with open(CACHE_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def _save_cache(cache: dict) -> None:
    try:
        os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
        with open(CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
    except OSError as e:
        print(f"[cache] could not save ({e})", file=sys.stderr)


def cache_get(full: str, sha: str) -> dict | None:
    entry = _load_cache().get(f"{full}@{sha}")
    if not entry:
        return None
    age_days = (time.time() - entry.get("ts", 0)) / 86400
    if age_days > CACHE_TTL_DAYS:
        return None
    report = dict(entry["report"])
    report["cached"] = True
    report["cache_age_days"] = round(age_days, 1)
    return report


def cache_put(full: str, sha: str, report: dict) -> None:
    if not sha or report.get("errors"):
        return  # don't cache failed/incomplete vettings
    cache = _load_cache()
    cache[f"{full}@{sha}"] = {"ts": time.time(), "report": report}
    _save_cache(cache)


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser(description="Alpha Trion static repo vetting (read-only)")
    ap.add_argument("repo", help="owner/repo or GitHub URL")
    ap.add_argument("--max-files", type=int, default=250, help="max files to scan")
    ap.add_argument("--ref", default=None, help="branch/sha to vet (default: default branch)")
    ap.add_argument("--no-cache", action="store_true", help="ignore and do not write the verdict cache")
    ap.add_argument("--refresh", action="store_true", help="force re-vetting even if cached")
    args = ap.parse_args()

    full = parse_repo_arg(args.repo)
    h = headers()

    meta = _get(f"https://api.github.com/repos/{full}", h)
    branch = args.ref or meta.get("default_branch", "main")
    sha = meta.get("default_branch") and _get(
        f"https://api.github.com/repos/{full}/commits/{branch}", h
    ).get("sha", "")[:12]

    # Verdict cache per repo+commit: do not re-vet the same thing.
    if not args.no_cache and not args.refresh and sha:
        cached = cache_get(full, sha)
        if cached:
            cached["cache_hit"] = True
            json.dump(cached, sys.stdout, indent=2, ensure_ascii=False)
            print()
            return

    report: dict = {
        "repo": full,
        "ref": branch,
        "commit": sha,
        "stars": meta.get("stargazers_count"),
        "language": meta.get("language"),
        "archived": meta.get("archived"),
        "pushed_at": meta.get("pushed_at"),
        "license": (meta.get("license") or {}).get("spdx_id") if meta.get("license") else None,
        "signals": [],
        "scanned_files": 0,
        "skipped_files": 0,
        "errors": [],
    }

    if not report["license"]:
        report["signals"].append({"file": None, "signal": "NO-LICENSE detected — not adoptable by default"})

    # Tree
    try:
        tree = _get(f"https://api.github.com/repos/{full}/git/trees/{branch}?recursive=1", h)
    except SystemExit as e:
        report["errors"].append(str(e))
        json.dump(report, sys.stdout, indent=2)
        return

    entries = [t for t in tree.get("tree", []) if t.get("type") == "blob"]
    truncated = tree.get("truncated", False)

    # package.json check (deps surface + lifecycle hooks)
    pkg = next((t for t in entries if t["path"] == "package.json"), None)
    if pkg and pkg.get("size", 0) <= MAX_FILE_BYTES:
        try:
            raw = _get(f"https://api.github.com/repos/{full}/contents/package.json?ref={branch}", h)
            content = json.loads(base64.b64decode(raw["content"]).decode("utf-8", "replace"))
            scripts = content.get("scripts", {}) or {}
            hooks = LIFECYCLE_HOOKS & set(scripts)
            if hooks:
                report["signals"].append(
                    {"file": "package.json", "signal": f"lifecycle hooks: {sorted(hooks)} — review script contents"}
                )
            deps = {**content.get("dependencies", {}), **content.get("devDependencies", {})}
            report["dependency_count"] = len(deps)
            if len(deps) > 150:
                report["signals"].append({"file": "package.json", "signal": f"{len(deps)} direct deps — broad supply chain"})
        except Exception as e:  # noqa: BLE001 — vetting must degrade, not crash
            report["errors"].append(f"package.json: {e}")

    # Scan priority files first: install scripts, then everything else alphabetically.
    def priority(t: dict) -> tuple:
        name = os.path.basename(t["path"]).lower()
        if name in {"install.sh", "setup.sh", "postinstall.js", "preinstall.js", "makefile", "dockerfile"}:
            return (0, t["path"])
        if name in {"package.json", "setup.py", "pyproject.toml", "cargo.toml", "gemspec"}:
            return (1, t["path"])
        return (2, t["path"])

    candidates = sorted(entries, key=priority)[: args.max_files]
    for t in candidates:
        if t.get("size", 0) > MAX_FILE_BYTES:
            report["skipped_files"] += 1
            continue
        ext = os.path.splitext(t["path"])[1].lower()
        if ext in BINARY_EXTS:
            report["signals"].append({"file": t["path"], "signal": f"binary blob ({ext}) — verify purpose"})
            continue
        try:
            raw = _get(
                f"https://api.github.com/repos/{full}/contents/{urllib.parse.quote(t['path'])}?ref={branch}", h
            )
            text = base64.b64decode(raw["content"]).decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            report["skipped_files"] += 1
            continue
        report["scanned_files"] += 1
        report["signals"].extend(scan_text(t["path"], text))

    report["truncated_tree"] = truncated
    report["verdict_hint"] = (
        "REJECTED-candidate" if any("NO-LICENSE" in s["signal"] for s in report["signals"])
        else "REQUIRES-HUMAN-REVIEW" if report["signals"] else "CLEAN-HEURISTICS"
    )
    report["disclaimer"] = (
        "Static heuristics. Absence of signals does NOT guarantee innocence. "
        "Final decision: harness model + human, per references/vetting-checklist.md."
    )
    if not args.no_cache:
        cache_put(full, sha, report)
    json.dump(report, sys.stdout, indent=2, ensure_ascii=False)
    print()


if __name__ == "__main__":
    main()