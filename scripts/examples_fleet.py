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
import shutil
import subprocess
import sys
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
_WORKSHOP_VER_RE = re.compile(
    r'\[\[package\]\]\s*\nname\s*=\s*"livery-workshop"\s*\nversion\s*=\s*"([^"]+)"'
)
_REGION_OPEN_RE = re.compile(
    r"^\s*(?:#|//)\s*-- workshop: region ([A-Za-z0-9_-]+), .*--\s*$"
)
_REGION_CLOSE_RE = re.compile(
    r"^\s*(?:#|//)\s*-- workshop: end ([A-Za-z0-9_-]+) --\s*$"
)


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
    from livery.git import index_paths

    return tuple(sorted(index_paths(repo_root)))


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


def extract_user_regions(text: str) -> dict[str, str]:
    """Extract paired ``-- workshop: region <name>`` blocks from *text*."""
    found: dict[str, str] = {}
    open_name = ""
    body: list[str] = []
    for line in text.split("\n"):
        line_no_cr = line.rstrip("\r")
        opened = _REGION_OPEN_RE.match(line_no_cr)
        closed = _REGION_CLOSE_RE.match(line_no_cr)
        if opened and not open_name:
            open_name, body = opened.group(1), []
            continue
        if closed and open_name and closed.group(1) == open_name:
            found[open_name] = "".join(f"{item}\n" for item in body)
            open_name = ""
            continue
        if open_name:
            body.append(line_no_cr)
    return found


def replace_user_regions(text: str, regions: dict[str, str]) -> tuple[str, bool]:
    """Splice matching user-region bodies from *regions* into *text*."""
    out: list[str] = []
    open_name = ""
    body: list[str] = []
    changed = False
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        eol = "\r\n" if line.endswith("\r\n") else "\n"
        opened = _REGION_OPEN_RE.match(stripped)
        closed = _REGION_CLOSE_RE.match(stripped)
        if opened and not open_name:
            open_name, body = opened.group(1), []
            out.append(line)
            continue
        if closed and open_name and closed.group(1) == open_name:
            orig_norm = "".join(f"{item.rstrip(chr(13) + chr(10))}\n" for item in body)
            if open_name in regions and regions[open_name] != orig_norm:
                replacement = "".join(
                    f"{item}{eol}" for item in regions[open_name].splitlines()
                )
                out.append(replacement)
                changed = True
            else:
                out.extend(body)
            out.append(line)
            open_name = ""
            body = []
            continue
        if open_name:
            body.append(line)
        else:
            out.append(line)
    if open_name:
        out.extend(body)
    return "".join(out), changed


def managed_user_regions(repo_root: Path) -> dict[str, dict[str, str]]:
    """Map rendered managed files in *repo_root* to their user-region contents."""
    tracked = _git_ls_files(repo_root)
    managed = _rendered_managed_paths(repo_root, tracked)
    out: dict[str, dict[str, str]] = {}
    for rel in sorted(managed):
        if PurePosixPath(rel).name == ".workshop-rendered":
            continue
        path = repo_root / rel
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        regs = extract_user_regions(text)
        if regs:
            out[rel] = regs
    return out


def compare_repo_parity(
    examples_root: Path,
    repo: str,
    *,
    forges: tuple[str, ...] = FORGES,
) -> dict[str, Any]:
    """Compare authored trees and managed user regions for *repo* across *forges*."""
    present: dict[str, dict[str, bytes]] = {}
    present_regions: dict[str, dict[str, dict[str, str]]] = {}
    missing: list[str] = []
    for forge in forges:
        path = checkout_path(examples_root, repo, forge)
        if not (path / ".git").exists():
            missing.append(forge)
            continue
        present[forge] = authored_files(path)
        present_regions[forge] = managed_user_regions(path)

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

    all_region_files: set[str] = set()
    for rmap in present_regions.values():
        all_region_files.update(rmap)
    for rel in sorted(all_region_files):
        region_names: set[str] = set()
        for rmap in present_regions.values():
            region_names.update(rmap.get(rel, ()))
        for region_name in sorted(region_names):
            values = {
                present_regions.get(forge, {}).get(rel, {}).get(region_name)
                for forge in present
            }
            if len(values) > 1:
                drifting[f"{rel}#region:{region_name}"] = sorted(present)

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
    "import os\n"
    "from pathlib import Path\n"
    "import livery.workshop._mount  # noqa: F401\n"
    "from livery.workshop import apply_project\n"
    "from livery.workshop._env_tasks import apply_declared, apply_entry\n"
    "from livery.workshop._reconcile import record_receipt\n"
    "from livery.workshop._shipped_files import deliver\n"
    "from livery.workshop._sync import prepare_installs\n"
    "from livery.workshop._templates import apply_generated\n"
    "from livery.workshop._tool_tasks import sync_tools\n"
    "root = Path.cwd()\n"
    "deliver(root, local_only=False)\n"
    "if (root / 'toolroom.lock').is_file():\n"
    "    from livery.workshop._tools import has_index, lock_is_current, write_lock\n"
    "    if has_index(root) and not lock_is_current(root)[0]:\n"
    "        write_lock(root)\n"
    "    sync_tools(root, frozen=True, offline=False)\n"
    "apply_declared(root, os.environ)\n"
    "apply_entry(root, os.environ)\n"
    "prepare_installs(root, offline=False, before_venv=False)()\n"
    "apply_project(root)\n"
    "apply_generated(root)\n"
    "deliver(root, local_only=True)\n"
    "record_receipt(root)\n"
)

_NARROWED_CHILD_SCRIPT = (
    "import os\n"
    "import sys\n"
    "from pathlib import Path\n"
    "import livery.workshop._mount  # noqa: F401\n"
    "from livery.workshop import discover_packages, run_phase_over\n"
    "from livery.workshop._env_tasks import apply_declared, apply_entry\n"
    "root = Path.cwd()\n"
    "target = sys.argv[1]\n"
    "apply_declared(root, os.environ)\n"
    "apply_entry(root, os.environ)\n"
    "matches = [pkg for pkg in discover_packages(root) if pkg.path == target]\n"
    "if not matches:\n"
    "    raise RuntimeError(f'package not found: {target}')\n"
    "pkg = matches[0]\n"
    "for phase in ('build', 'test'):\n"
    "    print(f'    phase {phase} -> {pkg.path}', flush=True)\n"
    "    run_phase_over(phase, (pkg,))\n"
)

_NARROWED_DRIVER_SCRIPT = (
    "import os\n"
    "import shutil\n"
    "import subprocess\n"
    "import sys\n"
    "from pathlib import Path\n"
    "import livery.workshop._mount  # noqa: F401\n"
    "from livery.workshop import discover_packages\n"
    "from livery.workshop._ci_generate import leg_tool_subset\n"
    "from livery.workshop._runners import filter_packages_for_leg\n"
    "from livery.workshop._scope import MARKER, write_marker\n"
    "from livery.workshop._sync import materialise_tools\n"
    "from livery.workshop._tool_tasks import sync_tools\n"
    "from livery.workshop._tools import emission\n"
    "root = Path.cwd()\n"
    "base_path = sys.argv[1]\n"
    "child_code = sys.argv[2]\n"
    "full_tool_env = {}\n"
    "try:\n"
    "    _, full_tool_env = emission(root)\n"
    "except Exception:\n"
    "    full_tool_env = {}\n"
    "pkgs = filter_packages_for_leg(root, discover_packages(root))\n"
    "marker_path = root / MARKER\n"
    "try:\n"
    "    for pkg in pkgs:\n"
    "        subset, skip_native = leg_tool_subset(root, (pkg.path,))\n"
    "        print(\n"
    "            f'  narrowed proof {pkg.path}: tools={list(subset)}'\n"
    "            f' skip_native={skip_native}',\n"
    "            flush=True,\n"
    "        )\n"
    "        shutil.rmtree(root / '.toolroom', ignore_errors=True)\n"
    "        if subset:\n"
    "            materialise_tools(root, offline=True, names=subset)\n"
    "        write_marker(root, 'nothing', ())\n"
    "        try:\n"
    "            child_env = {k: v for k, v in os.environ.items() if k not in full_tool_env}\n"
    "            child_env['PATH'] = base_path\n"
    "            child_env['VIRTUAL_ENV'] = str(root / '.venv')\n"
    "            child_env['UV_NO_SYNC'] = '1'\n"
    "            child_env['WORKSHOP_SYNC_TOOLS'] = ','.join(subset)\n"
    "            child_env['WORKSHOP_SKIP_NATIVE_SYNC'] = '1' if skip_native else '0'\n"
    "            proc = subprocess.run(\n"
    "                [sys.executable, '-c', child_code, pkg.path],\n"
    "                cwd=root,\n"
    "                env=child_env,\n"
    "                check=False,\n"
    "            )\n"
    "            if proc.returncode != 0:\n"
    "                sys.exit(proc.returncode)\n"
    "        finally:\n"
    "            if marker_path.exists():\n"
    "                marker_path.unlink()\n"
    "finally:\n"
    "    if (root / 'toolroom.lock').is_file():\n"
    "        sync_tools(root, frozen=True, offline=True)\n"
)


def _scrubbed_base_path(wt: Path) -> str:
    """Build a minimal PATH excluding Homebrew and /usr/local tool leakage."""
    venv_dir = wt / ".venv" / ("Scripts" if os.name == "nt" else "bin")
    entries: list[str] = [str(venv_dir)]
    uv_bin = shutil.which("uv")
    if uv_bin:
        uv_path = Path(uv_bin).resolve()
        uv_parent = uv_path.parent
        forbidden = {
            "/opt/homebrew/bin",
            "/opt/homebrew/sbin",
            "/usr/local/bin",
            "/usr/local/sbin",
        }
        if str(uv_parent) in forbidden:
            shim_dir = wt.parent / "_uv_bin"
            shim_dir.mkdir(parents=True, exist_ok=True)
            for name in ("uv", "uvx"):
                src = uv_parent / name
                dst = shim_dir / name
                if src.is_file() and not dst.exists():
                    dst.symlink_to(src)
            entries.append(str(shim_dir))
        else:
            entries.append(str(uv_parent))
    if os.name == "nt":
        sys_root = os.environ.get("SystemRoot", r"C:\Windows")
        entries.extend(
            [
                str(Path(sys_root) / "System32"),
                sys_root,
                str(Path(sys_root) / "System32" / "Wbem"),
            ]
        )
    else:
        entries.extend(["/usr/bin", "/bin", "/usr/sbin", "/sbin"])
    return os.pathsep.join(entries)


def _locked_workshop_version(repo_root: Path) -> tuple[int, ...]:
    """Return the parsed numeric ``livery-workshop`` version locked in *repo_root*."""
    lock_path = repo_root / "uv.lock"
    if not lock_path.is_file():
        return ()
    match = _WORKSHOP_VER_RE.search(lock_path.read_text(encoding="utf-8"))
    if not match:
        return ()
    return tuple(int(part) for part in re.findall(r"\d+", match.group(1)))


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
    src_regions = managed_user_regions(src_root)
    src_ws_ver = _locked_workshop_version(src_root)
    target_forges = targets or tuple(f for f in FORGES if f != from_forge)
    summary: dict[str, list[str]] = {}
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}

    for forge in target_forges:
        if forge == from_forge:
            continue
        dst_root = checkout_path(examples_root, repo, forge)
        if not (dst_root / ".git").exists():
            raise RuntimeError(f"target checkout missing: {dst_root}")
        dst_tree = authored_files(dst_root)
        changed_authored = sorted(
            rel
            for rel in set(src_tree) | set(dst_tree)
            if src_tree.get(rel) != dst_tree.get(rel)
        )
        region_updates: dict[str, str] = {}
        for rel in sorted(src_regions):
            dst_file = dst_root / rel
            if not dst_file.is_file():
                continue
            try:
                dst_text = dst_file.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            updated_text, did_change = replace_user_regions(dst_text, src_regions[rel])
            if did_change:
                region_updates[rel] = updated_text
        needs_lock_upgrade = bool(src_ws_ver) and src_ws_ver > _locked_workshop_version(
            dst_root
        )
        changed = changed_authored + [f"{rel}#regions" for rel in sorted(region_updates)]
        if needs_lock_upgrade:
            changed.append("uv.lock#upgrade")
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
            env=env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        if cur == "main":
            subprocess.run(
                ["git", "checkout", "-B", branch, "main"],
                cwd=dst_root,
                env=env,
                check=True,
            )
        for rel in changed_authored:
            target_file = dst_root / rel
            if rel in src_tree:
                target_file.parent.mkdir(parents=True, exist_ok=True)
                target_file.write_bytes(src_tree[rel])
            elif target_file.exists():
                target_file.unlink()
        for rel, updated_text in region_updates.items():
            (dst_root / rel).write_text(updated_text, encoding="utf-8")
        if needs_lock_upgrade:
            subprocess.run(
                ["fm", f"-C={dst_root}", "lock", "--upgrade"],
                cwd=dst_root,
                env=env,
                check=True,
            )
        subprocess.run(
            ["fm", f"-C={dst_root}", "sync"], cwd=dst_root, env=env, check=True
        )
        subprocess.run(
            ["fm", f"-C={dst_root}", "check"], cwd=dst_root, env=env, check=True
        )
        print(f"  fanout {repo} -> {forge}: synced and checked {len(changed)} file(s)")
        if submit:
            msg = title or f"chore: sync {repo} authored tree from {from_forge}"
            subprocess.run(["git", "add", "-A"], cwd=dst_root, env=env, check=True)
            subprocess.run(
                ["git", "commit", "-S", "-m", msg],
                cwd=dst_root,
                env=env,
                check=True,
            )
            cmd = ["fm", f"-C={dst_root}", "submit"]
            if armed:
                cmd.append("--armed")
            if title:
                cmd.append(f"--title={title}")
            if body:
                cmd.append(f"--body={body}")
            subprocess.run(cmd, cwd=dst_root, env=env, check=True)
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
    check: bool = True,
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
                if check:
                    venv_py = (
                        wt
                        / ".venv"
                        / ("Scripts" if os.name == "nt" else "bin")
                        / ("python.exe" if os.name == "nt" else "python")
                    )
                    base_path = _scrubbed_base_path(wt)
                    followup.extend(
                        [
                            (
                                "fm ci.plan",
                                [
                                    "uv",
                                    "run",
                                    "--no-sync",
                                    "fm",
                                    "ci.plan",
                                    "--trigger=pull-request",
                                ],
                                proof_env,
                            ),
                            (
                                "narrowed scope=nothing proof",
                                [
                                    str(venv_py),
                                    "-c",
                                    _NARROWED_DRIVER_SCRIPT,
                                    base_path,
                                    _NARROWED_CHILD_SCRIPT,
                                ],
                                proof_env,
                            ),
                        ]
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
