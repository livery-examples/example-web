"""Multi-forge parity, fan-out, and pre-PyPI wheel proof helpers for livery-examples.

All 5 example repositories (`example-python`, `example-native`, `example-rust`,
`example-web`, `example-extension`) keep their authored files byte-identical
across GitHub, Work Gitea, and GitLab. Forge-specific files are rendered by
`fm sync` against each org's `workshop-config`, and lockfiles/changelogs move
autonomously under `workflow.canary`.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

REPOS: tuple[str, ...] = (
    "example-python",
    "example-native",
    "example-rust",
    "example-web",
    "example-extension",
)
FORGES: tuple[str, ...] = ("github", "gitea", "gitlab")

_FORGE_GENERATED_PREFIXES: tuple[str, ...] = (
    ".github/",
    ".gitea/",
    ".gitlab/",
    ".workshop-pins/",
    ".release-manifests/",
)
_FORGE_GENERATED_NAMES: frozenset[str] = frozenset(
    {
        ".gitlab-ci.yml",
        ".workshop-governance.toml",
        ".workshop-rendered",
        "CODEOWNERS",
        "setup.sh",
        "setup.ps1",
        "cliff.toml",
        "uv.lock",
        "toolroom.lock",
        "conan.lock",
        "Cargo.lock",
        "package-lock.json",
        "CHANGELOG.md",
    }
)
_LOCK_PKG_RE = re.compile(r'\[\[package\]\]\s*\nname\s*=\s*"([^"]+)"')


def default_examples_root(example_web_root: Path) -> Path:
    """Resolve the parent directory containing GitHub, ``gitea/``, and ``gitlab/``."""
    env = os.environ.get("LIVERY_EXAMPLES_ROOT", "").strip()
    if env:
        return Path(env).resolve()
    return example_web_root.resolve().parent


def checkout_path(examples_root: Path, repo: str, forge: str) -> Path:
    """Return the local checkout directory for *(repo, forge)*."""
    if forge == "github":
        return examples_root / repo
    return examples_root / forge / repo


def _git_ls_files(repo_root: Path) -> tuple[str, ...]:
    proc = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=repo_root,
        env=os.environ.copy(),
        capture_output=True,
        check=True,
    )
    return tuple(
        item.decode("utf-8", "surrogateescape")
        for item in proc.stdout.split(b"\0")
        if item
    )


def _rendered_managed_paths(repo_root: Path, tracked: tuple[str, ...]) -> set[str]:
    """Collect every file managed by a ``.workshop-rendered`` receipt book."""
    managed: set[str] = set()
    for rel in tracked:
        posix = PurePosixPath(rel)
        if posix.name != ".workshop-rendered":
            continue
        managed.add(rel)
        full = repo_root / rel
        try:
            payload = json.loads(full.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        prefix = "" if posix.parent == PurePosixPath(".") else f"{posix.parent.as_posix()}/"
        for key in payload:
            if key.startswith("$"):
                continue
            managed.add(f"{prefix}{key}")
    return managed


def is_authored_path(rel: str, managed: set[str]) -> bool:
    """Whether tracked relative POSIX path *rel* belongs to the authored tree."""
    if rel in managed:
        return False
    if any(rel.startswith(prefix) for prefix in _FORGE_GENERATED_PREFIXES):
        return False
    posix = PurePosixPath(rel)
    if posix.name in _FORGE_GENERATED_NAMES:
        return False
    parts = posix.parts
    if len(parts) >= 4 and parts[0] == "packages" and parts[2:4] == ("src", "chrome"):
        return False
    return True


def authored_files(repo_root: Path) -> dict[str, bytes]:
    """Map every authored file path in *repo_root* to its raw bytes."""
    tracked = _git_ls_files(repo_root)
    managed = _rendered_managed_paths(repo_root, tracked)
    out: dict[str, bytes] = {}
    for rel in tracked:
        if not is_authored_path(rel, managed):
            continue
        path = repo_root / rel
        if path.is_file():
            out[rel] = path.read_bytes()
    return out


def compare_repo_parity(
    examples_root: Path,
    repo: str,
    *,
    forges: tuple[str, ...] = FORGES,
) -> dict[str, Any]:
    """Compare authored trees for *repo* across *forges*."""
    present: dict[str, dict[str, bytes]] = {}
    missing: list[str] = []
    for forge in forges:
        path = checkout_path(examples_root, repo, forge)
        if not (path / ".git").exists():
            missing.append(forge)
            continue
        present[forge] = authored_files(path)

    all_paths: set[str] = set()
    for tree in present.values():
        all_paths.update(tree)

    drifting: dict[str, list[str]] = {}
    for rel in sorted(all_paths):
        digests = {
            forge: tree.get(rel)
            for forge, tree in present.items()
        }
        unique = set(digests.values())
        if len(unique) > 1:
            drifting[rel] = sorted(present)
    return {
        "repo": repo,
        "present": sorted(present),
        "missing": missing,
        "drifting": sorted(drifting),
        "ok": not missing and not drifting,
    }


def check_fleet_parity(
    examples_root: Path,
    *,
    repos: tuple[str, ...] = REPOS,
    forges: tuple[str, ...] = FORGES,
) -> list[dict[str, Any]]:
    """Verify authored-tree parity across every *(repo, forge)* checkout."""
    results = [
        compare_repo_parity(examples_root, repo, forges=forges) for repo in repos
    ]
    for item in results:
        if item["ok"]:
            print(
                f"  parity ok   {item['repo']}: {', '.join(item['present'])}"
            )
        else:
            details: list[str] = []
            if item["missing"]:
                details.append(f"missing: {', '.join(item['missing'])}")
            if item["drifting"]:
                shown = ", ".join(item["drifting"][:8])
                extra = (
                    f" (+{len(item['drifting']) - 8} more)"
                    if len(item["drifting"]) > 8
                    else ""
                )
                details.append(f"drifting: {shown}{extra}")
            print(f"  parity DIFF {item['repo']}: {'; '.join(details)}")
    return results


_COMPOSE_SCRIPT = (
    "from pathlib import Path\n"
    "import livery.workshop._mount  # noqa: F401\n"
    "from livery.workshop import apply_project\n"
    "root = Path.cwd()\n"
    "if (root / 'toolroom.lock').is_file():\n"
    "    from livery.workshop._tools import has_index, lock_is_current, write_lock\n"
    "    if has_index(root) and not lock_is_current(root)[0]:\n"
    "        write_lock(root)\n"
    "apply_project(root)\n"
)


def fanout_repo(
    examples_root: Path,
    repo: str,
    *,
    from_forge: str = "github",
    targets: tuple[str, ...] = (),
    branch: str = "chore/examples-fanout",
    submit: bool = False,
    armed: bool = False,
    title: str = "",
    body: str = "",
    dry_run: bool = False,
) -> dict[str, list[str]]:
    """Copy *repo*'s authored tree from *from_forge* onto target forge checkouts."""
    src_root = checkout_path(examples_root, repo, from_forge)
    if not (src_root / ".git").exists():
        raise RuntimeError(f"source checkout missing: {src_root}")
    src_tree = authored_files(src_root)
    target_forges = targets or tuple(f for f in FORGES if f != from_forge)
    summary: dict[str, list[str]] = {}

    for forge in target_forges:
        if forge == from_forge:
            continue
        dst_root = checkout_path(examples_root, repo, forge)
        if not (dst_root / ".git").exists():
            raise RuntimeError(f"target checkout missing: {dst_root}")
        dst_tree = authored_files(dst_root)
        changed = sorted(
            rel
            for rel in set(src_tree) | set(dst_tree)
            if src_tree.get(rel) != dst_tree.get(rel)
        )
        summary[forge] = changed
        if not changed:
            print(f"  fanout {repo} -> {forge}: already identical")
            continue
        if dry_run:
            print(
                f"  fanout {repo} -> {forge} (dry-run): would update"
                f" {len(changed)} file(s): {', '.join(changed[:8])}"
            )
            continue
        cur = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=dst_root,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        if cur == "main":
            subprocess.run(
                ["git", "checkout", "-B", branch, "main"],
                cwd=dst_root,
                check=True,
            )
        for rel in changed:
            target_file = dst_root / rel
            if rel in src_tree:
                target_file.parent.mkdir(parents=True, exist_ok=True)
                target_file.write_bytes(src_tree[rel])
            elif target_file.exists():
                target_file.unlink()
        subprocess.run(["fm", f"-C={dst_root}", "sync"], cwd=dst_root, check=True)
        subprocess.run(["fm", f"-C={dst_root}", "check"], cwd=dst_root, check=True)
        print(f"  fanout {repo} -> {forge}: synced and checked {len(changed)} file(s)")
        if submit:
            msg = title or f"chore: sync {repo} authored tree from {from_forge}"
            subprocess.run(["git", "add", "-A"], cwd=dst_root, check=True)
            subprocess.run(
                ["git", "commit", "-S", "-m", msg],
                cwd=dst_root,
                check=True,
            )
            cmd = ["fm", f"-C={dst_root}", "submit"]
            if armed:
                cmd.append("--armed")
            if title:
                cmd.append(f"--title={title}")
            if body:
                cmd.append(f"--body={body}")
            subprocess.run(cmd, cwd=dst_root, check=True)
    return summary


def _normalize_dist_name(name: str) -> str:
    return name.lower().replace("_", "-").replace(".", "-")


def collect_wheelhouse(livery_root: Path) -> tuple[tuple[Path, ...], set[str]]:
    """Find every ``packages/**/dist`` dir containing wheels and their dist names."""
    packages_root = livery_root / "packages"
    dirs: list[Path] = []
    dists: set[str] = set()
    if not packages_root.is_dir():
        return (), set()
    for wheel in sorted(packages_root.rglob("dist/*.whl")):
        parent = wheel.parent.resolve()
        if parent not in dirs:
            dirs.append(parent)
        dist_name = wheel.name.split("-", 1)[0]
        dists.add(_normalize_dist_name(dist_name))
    return tuple(dirs), dists


def prove_wheels_against_examples(
    examples_root: Path,
    livery_root: Path,
    *,
    repos: tuple[str, ...] = REPOS,
    forge: str = "github",
) -> list[dict[str, Any]]:
    """Prove candidate ``livery`` wheels against detached worktrees of *repos*."""
    wheel_dirs, available = collect_wheelhouse(livery_root)
    if not wheel_dirs:
        raise RuntimeError(
            f"no wheels found under {livery_root / 'packages'}; run"
            " `fm workflow.release ... --local` first"
        )
    find_links_args = [
        arg for directory in wheel_dirs for arg in ("--find-links", str(directory))
    ]
    results: list[dict[str, Any]] = []
    for repo in repos:
        repo_root = checkout_path(examples_root, repo, forge)
        if not (repo_root / ".git").exists():
            raise RuntimeError(f"example checkout missing: {repo_root}")
        with tempfile.TemporaryDirectory(prefix=f"livery-proof-{repo}-") as tmp:
            wt = Path(tmp) / repo
            clean_env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
            subprocess.run(
                [
                    "git",
                    "worktree",
                    "add",
                    "--detach",
                    str(wt),
                    "HEAD",
                ],
                cwd=repo_root,
                env=clean_env,
                capture_output=True,
                check=True,
            )
            try:
                lock_text = (wt / "uv.lock").read_text(encoding="utf-8")
                locked_names = {
                    _normalize_dist_name(match.group(1))
                    for match in _LOCK_PKG_RE.finditer(lock_text)
                }
                to_upgrade = sorted(available & locked_names)
                if not to_upgrade:
                    results.append({"repo": repo, "upgraded": [], "ok": True})
                    print(f"  prove {repo}: no matching livery wheels in uv.lock")
                    continue
                lock_cmd = [
                    "uv",
                    "lock",
                    "--upgrade",
                    "--exclude-newer-package",
                    "livery-tools=false",
                    *find_links_args,
                ]
                sync_cmd = ["uv", "sync", *find_links_args]
                clean_env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
                proof_env = {**clean_env, "UV_NO_SYNC": "1"}
                failed: dict[str, Any] | None = None
                for step_name, cmd in (
                    ("uv lock", lock_cmd),
                    ("uv sync", sync_cmd),
                ):
                    proc = subprocess.run(
                        cmd,
                        cwd=wt,
                        env=clean_env,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    if proc.returncode != 0:
                        tail = f"{proc.stdout[-2000:]}{proc.stderr[-2000:]}".strip()
                        print(
                            f"  prove FAIL {repo} ({step_name}): exit {proc.returncode}"
                        )
                        failed = {
                            "repo": repo,
                            "upgraded": to_upgrade,
                            "ok": False,
                            "failed_step": step_name,
                            "detail": tail,
                        }
                        break
                if failed is not None:
                    results.append(failed)
                    continue
                receipt = wt / ".venv" / ".workshop-sync-receipt"
                if receipt.parent.is_dir():
                    receipt.write_bytes((wt / "uv.lock").read_bytes())
                pyproject_path = wt / "pyproject.toml"
                pyproject_before = (
                    pyproject_path.read_bytes() if pyproject_path.is_file() else None
                )
                relock_cmd = ["uv", "lock", *find_links_args]
                compose_cmd = ["uv", "run", "--no-sync", "python", "-c", _COMPOSE_SCRIPT]
                steps: list[tuple[str, list[str], dict[str, str]]] = [
                    ("compose (deliver+write_lock+apply_project)", compose_cmd, proof_env),
                ]
                for step_name, cmd, step_env in steps:
                    proc = subprocess.run(
                        cmd,
                        cwd=wt,
                        env=step_env,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    if proc.returncode != 0:
                        tail = f"{proc.stdout[-2000:]}{proc.stderr[-2000:]}".strip()
                        print(
                            f"  prove FAIL {repo} ({step_name}): exit {proc.returncode}"
                        )
                        failed = {
                            "repo": repo,
                            "upgraded": to_upgrade,
                            "ok": False,
                            "failed_step": step_name,
                            "detail": tail,
                        }
                        break
                if failed is not None:
                    results.append(failed)
                    continue
                pyproject_after = (
                    pyproject_path.read_bytes() if pyproject_path.is_file() else None
                )
                followup: list[tuple[str, list[str], dict[str, str]]] = []
                if pyproject_after != pyproject_before:
                    followup.extend(
                        [
                            ("uv lock (post-compose)", relock_cmd, clean_env),
                            ("uv sync (post-compose)", sync_cmd, clean_env),
                            (
                                "re-compose (post-compose)",
                                compose_cmd,
                                proof_env,
                            ),
                        ]
                    )
                followup.append(
                    (
                        "fm drift.check",
                        ["uv", "run", "--no-sync", "fm", "drift.check"],
                        proof_env,
                    )
                )
                for step_name, cmd, step_env in followup:
                    proc = subprocess.run(
                        cmd,
                        cwd=wt,
                        env=step_env,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    if proc.returncode != 0:
                        tail = f"{proc.stdout[-2000:]}{proc.stderr[-2000:]}".strip()
                        print(
                            f"  prove FAIL {repo} ({step_name}): exit {proc.returncode}"
                        )
                        results.append(
                            {
                                "repo": repo,
                                "upgraded": to_upgrade,
                                "ok": False,
                                "failed_step": step_name,
                                "detail": tail,
                            }
                        )
                        break
                    if step_name == "uv sync (post-compose)" and receipt.parent.is_dir():
                        receipt.write_bytes((wt / "uv.lock").read_bytes())
                else:
                    print(
                        f"  prove ok   {repo}: upgraded {', '.join(to_upgrade)}"
                    )
                    results.append(
                        {"repo": repo, "upgraded": to_upgrade, "ok": True}
                    )
            finally:
                subprocess.run(
                    [
                        "git",
                        "worktree",
                        "remove",
                        "--force",
                        str(wt),
                    ],
                    cwd=repo_root,
                    env=clean_env,
                    capture_output=True,
                    check=False,
                )
    return results
