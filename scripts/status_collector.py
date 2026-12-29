"""Collect per-forge version-verification status for examples.livery.sh.

Each forge (GitHub, GitLab, self-hosted Gitea) polls ONLY its own
``livery-examples`` repositories using ``livery.forge``, reads the public
shards currently published at ``https://examples.livery.sh/status/shards/``,
upserts its own ``(workshop, repo, forge)`` rows into
``dist/status/shards/<forge>.jsonl``, and merges all shards into
``dist/status/history.jsonl`` and ``dist/status/latest.json``.

Zero Cloudflare credentials are required here; the Tier-1 isolated
``cloudflare-r2`` destination job syncs ``dist/status/`` into R2 with
``prefix = "status"`` and ``delete-stale = false``.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPOS: tuple[str, ...] = (
    "example-python",
    "example-native",
    "example-rust",
    "example-web",
    "example-extension",
)
SITE_ONLY_REPOS: frozenset[str] = frozenset({"example-web"})
ALL_FORGES: tuple[str, ...] = ("github", "gitlab", "gitea")
PUBLIC_SHARDS_BASE = "https://examples.livery.sh/status/shards"
DECISIVE_CONCLUSIONS: frozenset[str] = frozenset({"success", "failure"})
IGNORED_WORKFLOWS: frozenset[str] = frozenset(
    {
        "audit.yml",
        "govern.yml",
        "maintenance.yml",
        "pages.yml",
        "queue.yml",
        "scheduled.yml",
        "warm-cache.yml",
    }
)
IGNORED_EVENTS: frozenset[str] = frozenset(
    {"pull_request", "pull_request_target", "merge_request_event", "schedule"}
)
_WORKSHOP_VER_RE = re.compile(
    r'\[\[package\]\]\s*\nname\s*=\s*"livery-workshop"\s*\nversion\s*=\s*"([^"]+)"'
)
_PRIVATE_HOST_MARKERS: tuple[str, ...] = (
    "humain-studios.com",
    "127.0.0.1",
    "localhost",
)


def _parse_iso(ts: str) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def _duration_seconds(start_iso: str, end_iso: str) -> int | None:
    start = _parse_iso(start_iso)
    end = _parse_iso(end_iso)
    if start is None or end is None:
        return None
    return max(0, round((end - start).total_seconds()))


def _normalize_ts(ts: str) -> str:
    dt = _parse_iso(ts)
    if dt is None:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _extract_workshop_version(lock_text: str) -> str:
    match = _WORKSHOP_VER_RE.search(lock_text)
    return match.group(1) if match else ""


def _read_uv_lock_version(
    *,
    forge_kind: str,
    forge_url: str,
    owner: str,
    repo_name: str,
    sha: str,
    token: str,
) -> str:
    if not sha:
        return ""
    base = forge_url.rstrip("/")
    headers: dict[str, str] = {"User-Agent": "livery-examples-status/1"}
    if forge_kind == "github":
        api = "https://api.github.com" if "github.com" in base else f"{base}/api/v3"
        url = (
            f"{api}/repos/{urllib.parse.quote(owner)}/"
            f"{urllib.parse.quote(repo_name)}/contents/uv.lock"
            f"?ref={urllib.parse.quote(sha)}"
        )
        headers["Accept"] = "application/vnd.github.raw+json"
        if token:
            headers["Authorization"] = f"Bearer {token}"
    elif forge_kind == "gitlab":
        proj = urllib.parse.quote(f"{owner}/{repo_name}", safe="")
        url = (
            f"{base}/api/v4/projects/{proj}/repository/files/uv.lock/raw"
            f"?ref={urllib.parse.quote(sha)}"
        )
        if token:
            headers["PRIVATE-TOKEN"] = token
    else:
        url = (
            f"{base}/api/v1/repos/{urllib.parse.quote(owner)}/"
            f"{urllib.parse.quote(repo_name)}/raw/uv.lock"
            f"?ref={urllib.parse.quote(sha)}"
        )
        if token:
            headers["Authorization"] = f"token {token}"

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            text = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403) and (
            "Authorization" in headers or "PRIVATE-TOKEN" in headers
        ):
            anon_headers = {
                k: v
                for k, v in headers.items()
                if k not in ("Authorization", "PRIVATE-TOKEN")
            }
            try:
                with urllib.request.urlopen(
                    urllib.request.Request(url, headers=anon_headers), timeout=20
                ) as resp:
                    text = resp.read().decode("utf-8", "replace")
            except Exception:
                return ""
        else:
            return ""
    except Exception:
        return ""
    return _extract_workshop_version(text)


def _run_ts(run: Any) -> str:
    return _normalize_ts(
        run.completed_at or run.started_at or run.created_at
    )


def _pick_decisive_run(
    runs: tuple[Any, ...],
    *,
    want_workflow: str,
    require_main: bool,
) -> Any | None:
    for run in runs:
        if run.status != "completed":
            continue
        if run.conclusion not in DECISIVE_CONCLUSIONS:
            continue
        if run.event in IGNORED_EVENTS:
            continue
        wf = (run.workflow or "").rsplit("/", 1)[-1]
        if wf in IGNORED_WORKFLOWS or wf.startswith("deploy-"):
            continue
        if want_workflow:
            if wf and wf != want_workflow:
                continue
            if not wf and want_workflow != "ci.yml":
                continue
        if require_main and run.ref and run.ref != "main":
            continue
        return run
    return None


def _pick_scheduled_run(
    runs: tuple[Any, ...], *, workflow_name: str = "maintenance.yml"
) -> Any | None:
    """Return the latest completed decisive maintenance/scheduled run on main."""
    for run in runs:
        if run.status != "completed":
            continue
        if run.conclusion not in DECISIVE_CONCLUSIONS:
            continue
        wf = (run.workflow or "").rsplit("/", 1)[-1]
        if wf != workflow_name and run.event != "schedule":
            continue
        if run.ref and run.ref != "main":
            continue
        return run
    return None


def _pick_gitlab_push_release_run(
    repo: Any,
    ci_runs: tuple[Any, ...],
    current_release_run: Any | None,
) -> Any | None:
    """Detect GitLab push-triggered release pipelines (which run under workflow 'ci.yml')."""
    floor_ts = _run_ts(current_release_run) if current_release_run is not None else ""
    checked = 0
    for run in ci_runs:
        if _pick_decisive_run((run,), want_workflow="ci.yml", require_main=True) is None:
            continue
        if floor_ts and _run_ts(run) <= floor_ts:
            break
        checked += 1
        if checked > 5:
            break
        try:
            jobs = repo.checks.jobs(run.id)
        except Exception:
            continue
        for job in jobs:
            if job.name == "publish" and job.conclusion in DECISIVE_CONCLUSIONS:
                return replace(run, conclusion=job.conclusion)
    return current_release_run


def _run_duration_and_failed_job(
    repo: Any, run: Any
) -> tuple[int | None, str | None]:
    failed_job: str | None = None
    jobs: tuple[Any, ...] = ()
    dur = _duration_seconds(run.started_at, run.completed_at)
    if run.conclusion == "failure" or dur is None:
        try:
            jobs = repo.checks.jobs(run.id)
        except Exception:
            jobs = ()
    if run.conclusion == "failure":
        for job in jobs:
            if job.conclusion == "failure":
                failed_job = job.name
                break
    if dur is None and jobs:
        starts = [dt for j in jobs if (dt := _parse_iso(j.started_at)) is not None]
        ends = [dt for j in jobs if (dt := _parse_iso(j.completed_at)) is not None]
        if starts and ends:
            dur = max(0, round((max(ends) - min(starts)).total_seconds()))
    if dur is None:
        dur = _duration_seconds(run.created_at, run.completed_at)
    return dur, failed_job


def _latest_release_tag(repo: Any) -> str | None:
    try:
        releases = repo.releases.list()
    except Exception:
        return None
    for rel in releases:
        if rel.tag:
            return str(rel.tag)
    return None


def _resolve_forge_settings(root: Path) -> tuple[str, str, str, Any]:
    from livery.forge import GiteaForge, GithubForge, GitlabForge
    from livery.workshop import this_forge
    from livery.workshop._contract import load_contract
    from livery.workshop._tokens import admin_token, forge_token, resolve_role_token

    contract = load_contract(root / "workshop.toml")
    forge_cfg = contract.get("forge") or {}
    kind = str(forge_cfg.get("kind") or "github").strip().lower()
    owner = str(forge_cfg.get("owner") or "livery-examples").strip()
    url = str(forge_cfg.get("url") or "").strip()
    if not url:
        if kind == "github":
            url = "https://github.com"
        elif kind == "gitlab":
            url = "https://gitlab.com"
        elif kind == "gitea":
            url = os.environ.get("GITEA_URL", "").strip()
    if not url:
        raise RuntimeError(f"cannot resolve forge URL for forge kind {kind!r}")
    token = (
        resolve_role_token(root, "automation")[0]
        or forge_token(kind, url)[0]
        or admin_token(kind, url)[0]
    )
    if token:
        if kind == "github":
            forge: Any = GithubForge.connect(url=url, token=token)
        elif kind == "gitlab":
            forge = GitlabForge.connect(url=url, token=token)
        elif kind == "gitea":
            forge = GiteaForge.connect(url=url, token=token)
        else:
            raise RuntimeError(f"unsupported forge kind {kind!r}")
    else:
        forge = this_forge(root)
    return kind, owner, url, forge


def _is_auth_or_rate_error(exc: BaseException) -> bool:
    status = getattr(exc, "status", None)
    return status in (401, 403, 429)


def _open_update_pr_info(repo: Any, kind: str) -> dict[str, Any] | None:
    """Return status metadata for an open ``workflow/update/dependencies`` PR."""
    try:
        pr = repo.pr.find_by_head("workflow/update/dependencies")
    except Exception as exc:
        if _is_auth_or_rate_error(exc):
            raise
        return None
    if pr is None or pr.state != "open":
        return None
    body = pr.body or ""
    labels = {str(lbl).lower() for lbl in (getattr(pr, "labels", ()) or ())}
    blocked = (
        "Gate-Status: failed" in body
        or "## Gate Failures" in body
        or getattr(pr, "mergeable", None) is False
        or "ci:failed" in labels
    )
    if not blocked:
        try:
            hold = str(repo.pr.merge_hold(pr.number) or "").lower()
            if hold in ("dirty", "conflict", "cannot_be_merged") or "conflict" in hold:
                blocked = True
        except Exception as exc:
            if _is_auth_or_rate_error(exc):
                raise
    if not blocked:
        head_sha = getattr(pr, "head_sha", "") or ""
        if head_sha:
            try:
                cs = repo.checks.status(head_sha)
                if getattr(cs, "state", None) == "failure":
                    blocked = True
            except Exception as exc:
                if _is_auth_or_rate_error(exc):
                    raise
    public_url: str | None = (
        pr.url
        if kind in ("github", "gitlab") and str(pr.url).startswith("https://")
        else None
    )
    return {
        "number": pr.number,
        "status": "blocked" if blocked else "in_progress",
        "url": public_url,
    }


def collect_forge_rows(root: Path) -> tuple[str, list[dict[str, Any]]]:
    """Collect decisive status rows for the current forge alone."""
    kind, owner, url, forge = _resolve_forge_settings(root)
    token = str(getattr(forge, "token", "") or "")

    rows: list[dict[str, Any]] = []
    for repo_name in REPOS:
        repo = forge.repository(owner, repo_name)
        release_run = None
        if repo_name not in SITE_ONLY_REPOS:
            try:
                rel_runs = repo.checks.runs(workflow="release.yml", limit=15)
            except Exception as exc:
                if _is_auth_or_rate_error(exc):
                    raise
                rel_runs = ()
            release_run = _pick_decisive_run(
                rel_runs, want_workflow="release.yml", require_main=False
            )
        try:
            ci_runs = repo.checks.runs(workflow="ci.yml", limit=25)
        except Exception as exc:
            if _is_auth_or_rate_error(exc):
                raise
            ci_runs = ()
        ci_run = _pick_decisive_run(
            ci_runs, want_workflow="ci.yml", require_main=True
        )
        if kind == "gitlab" and repo_name not in SITE_ONLY_REPOS:
            release_run = _pick_gitlab_push_release_run(repo, ci_runs, release_run)
        if release_run is None and ci_run is None:
            continue

        ci_ok = (ci_run is not None and ci_run.conclusion == "success") or (
            ci_run is None and release_run is not None
        )
        ci_verdict = "pass" if ci_ok else "fail"
        if release_run is not None:
            release_verdict = "pass" if release_run.conclusion == "success" else "fail"
        else:
            release_verdict = "skipped"

        if ci_run is not None and ci_run.conclusion == "failure":
            primary = ci_run
        elif release_run is not None and release_run.conclusion == "failure":
            primary = release_run
        else:
            candidates = [r for r in (ci_run, release_run) if r is not None]
            primary = max(candidates, key=_run_ts)

        dur, failed_job = _run_duration_and_failed_job(repo, primary)
        workshop_ver = _read_uv_lock_version(
            forge_kind=kind,
            forge_url=url,
            owner=owner,
            repo_name=repo_name,
            sha=primary.head_sha,
            token=token,
        )
        rel_tag = (
            None if repo_name in SITE_ONLY_REPOS else _latest_release_tag(repo)
        )
        public_url: str | None = (
            primary.url
            if kind in ("github", "gitlab")
            and primary.url.startswith("https://")
            else None
        )
        update_pr = _open_update_pr_info(repo, kind)
        ts = _run_ts(primary)
        row: dict[str, Any] = {
            "ts": ts,
            "forge": kind,
            "repo": repo_name,
            "workshop": workshop_ver,
            "ci": ci_verdict,
            "release": release_verdict,
            "duration_s": dur,
            "failed_job": failed_job,
            "url": public_url,
            "release_version": rel_tag,
        }
        if update_pr is not None:
            row["update_pr"] = update_pr
        rows.append(row)
    return kind, rows


def _parse_jsonl(text: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in text.splitlines():
        trimmed = line.strip()
        if not trimmed:
            continue
        try:
            item = json.loads(trimmed)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict) and item.get("repo") and item.get("forge") and item.get("ts"):
            rows.append(item)
    return rows


def _fetch_public_shard(forge: str, *, base_url: str = PUBLIC_SHARDS_BASE) -> list[dict[str, Any]]:
    url = f"{base_url.rstrip('/')}/{forge}.jsonl?t={int(time.time())}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "livery-examples-status/1",
            "Cache-Control": "no-cache",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return _parse_jsonl(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return []
        raise
    except Exception:
        return []


def upsert_rows(
    existing: list[dict[str, Any]], incoming: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Upsert rows keyed by ``(workshop, repo, forge)``, keeping the newest ts."""
    by_key: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in existing:
        key = (
            str(row.get("workshop") or row.get("ts", "")[:10]),
            str(row["repo"]),
            str(row["forge"]),
        )
        prev = by_key.get(key)
        if prev is None or str(row.get("ts", "")) >= str(prev.get("ts", "")):
            by_key[key] = row
    for row in incoming:
        key = (
            str(row.get("workshop") or row.get("ts", "")[:10]),
            str(row["repo"]),
            str(row["forge"]),
        )
        prev = by_key.get(key)
        if prev is None or str(row.get("ts", "")) >= str(prev.get("ts", "")):
            by_key[key] = row
    return sorted(
        by_key.values(),
        key=lambda r: (str(r.get("ts", "")), str(r.get("repo", "")), str(r.get("forge", ""))),
    )


def _assert_no_private_hosts(payload: str) -> None:
    lowered = payload.lower()
    for marker in _PRIVATE_HOST_MARKERS:
        if marker in lowered:
            raise RuntimeError(
                f"refusing to publish status containing private host marker {marker!r}"
            )


def _version_sort_key(ver: str) -> tuple[int, ...]:
    parts = re.findall(r"\d+", ver)
    return tuple(int(p) for p in parts) if parts else (0,)


def build_status_bundle(
    root: Path,
    *,
    out_dir: Path | None = None,
    dry_run: bool = False,
    public_base: str = PUBLIC_SHARDS_BASE,
) -> Path:
    """Collect this forge's rows, merge with public shards, and write dist/status."""
    kind, fresh_rows = collect_forge_rows(root)
    if not fresh_rows:
        raise RuntimeError(
            f"status.collect ({kind}): collected 0 rows; refusing to publish empty shard"
        )
    shards: dict[str, list[dict[str, Any]]] = {}
    for forge in ALL_FORGES:
        existing = _fetch_public_shard(forge, base_url=public_base)
        if forge == kind:
            shards[forge] = upsert_rows(existing, fresh_rows)
        else:
            shards[forge] = existing

    merged = upsert_rows([], [r for items in shards.values() for r in items])
    latest_by_pair: dict[tuple[str, str], dict[str, Any]] = {}
    releases: dict[str, str] = {}
    workshops: list[str] = []
    for row in merged:
        latest_by_pair[(str(row["repo"]), str(row["forge"]))] = row
        rel = row.get("release_version")
        if isinstance(rel, str) and rel:
            releases[str(row["repo"])] = rel
        ws = row.get("workshop")
        if isinstance(ws, str) and ws:
            workshops.append(ws)

    latest_workshop = max(workshops, key=_version_sort_key) if workshops else ""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    latest_payload = {
        "workshop": latest_workshop,
        "updated_at": now_iso,
        "releases": dict(sorted(releases.items())),
        "rows": sorted(
            latest_by_pair.values(),
            key=lambda r: (str(r["repo"]), str(r["forge"])),
        ),
    }

    own_shard_text = "".join(
        json.dumps(row, separators=(",", ":"), sort_keys=True) + "\n"
        for row in shards[kind]
    )
    history_text = "".join(
        json.dumps(row, separators=(",", ":"), sort_keys=True) + "\n"
        for row in merged
    )
    latest_text = json.dumps(latest_payload, indent=2, sort_keys=True) + "\n"

    _assert_no_private_hosts(own_shard_text)
    _assert_no_private_hosts(history_text)
    _assert_no_private_hosts(latest_text)

    if dry_run:
        print(f"  status.collect ({kind}): {len(fresh_rows)} fresh row(s), {len(merged)} total")
        print(latest_text)
        return root / "dist" / "status"

    dest = out_dir or (root / "dist" / "status")
    (dest / "shards").mkdir(parents=True, exist_ok=True)
    # Write ONLY this forge's shard so other forges' shards in R2 are untouched.
    (dest / "shards" / f"{kind}.jsonl").write_text(own_shard_text, encoding="utf-8")
    (dest / "history.jsonl").write_text(history_text, encoding="utf-8")
    (dest / "latest.json").write_text(latest_text, encoding="utf-8")
    print(
        f"  status.collect ({kind}): wrote {len(fresh_rows)} fresh row(s),"
        f" {len(merged)} merged history row(s) to {dest}"
    )
    return dest
