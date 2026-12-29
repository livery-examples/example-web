# Composed by `fm sync` from the base's template; the gate keeps
# it matching. Edit inside the region below, which is the repository's
# own; an edit anywhere else is drift.
"""The dev loop.

Run with ``fm <task>``. ``fm check`` is the whole local gate;
CI runs the same command. Nothing here mounts anything: the workshop and
every plugin this project depends on directly arrive through the
runner's project rung, and the workshop mounts the extensions the
contract lists. The region below is the repository's own, for tasks of
its own or a plugin it mounts by hand.
"""

# -- workshop: region tasks, yours to edit; the render keeps it --
from pathlib import Path
from typing import Annotated, Any

from livery.footman import doc, dry_run, fail, group

status = group("status", "Version-verification status feed tasks.")
examples = group("examples", "Multi-forge examples parity, fan-out, and wheel proof.")


@status.task(name="collect", rehearse=True)
def status_collect() -> None:
    """Collect this forge's example status rows and build dist/status."""
    import sys

    root = Path(__file__).resolve().parent
    scripts_dir = str(root / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from status_collector import build_status_bundle

    build_status_bundle(root, dry_run=dry_run())


def _import_fleet() -> tuple[Path, Any]:
    import sys

    root = Path(__file__).resolve().parent
    scripts_dir = str(root / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import examples_fleet

    return root, examples_fleet


@examples.task(name="parity")
def examples_parity(
    repos: Annotated[str, doc("comma-separated repo names (default: all 5)")] = "",
) -> None:
    """Verify authored-tree parity across GitHub, Gitea, and GitLab checkouts."""
    root, examples_fleet = _import_fleet()
    fleet_root = examples_fleet.default_examples_root(root)
    selected = (
        tuple(item.strip() for item in repos.split(",") if item.strip())
        if repos
        else examples_fleet.REPOS
    )
    results = examples_fleet.check_fleet_parity(fleet_root, repos=selected)
    failed = [item["repo"] for item in results if not item["ok"]]
    if failed:
        fail(f"authored-tree parity drift in: {', '.join(failed)}")


@examples.task(name="fanout", rehearse=True)
def examples_fanout(
    repo: str,
    from_forge: Annotated[str, doc("source forge checkout (default: github)")] = "github",
    targets: Annotated[str, doc("comma-separated target forges")] = "",
    branch: Annotated[str, doc("branch created when target is on main")] = "chore/examples-fanout",
    submit: Annotated[bool, doc("run fm submit on updated targets")] = False,
    armed: Annotated[bool, doc("pass --armed when submitting")] = False,
    title: Annotated[str, doc("PR title when submitting")] = "",
    body: Annotated[str, doc("PR body when submitting")] = "",
) -> None:
    """Propagate *repo*'s authored tree from one forge checkout to the others."""
    root, examples_fleet = _import_fleet()
    fleet_root = examples_fleet.default_examples_root(root)
    target_tuple = tuple(item.strip() for item in targets.split(",") if item.strip())
    examples_fleet.fanout_repo(
        fleet_root,
        repo,
        from_forge=from_forge,
        targets=target_tuple,
        branch=branch,
        submit=submit,
        armed=armed,
        title=title,
        body=body,
        dry_run=dry_run(),
    )


@examples.task(name="prove-wheels")
def examples_prove_wheels(
    livery_root: Annotated[
        str, doc("path to livery checkout holding rehearsed packages/**/dist/*.whl")
    ] = "/Users/willem/Documents/Repositories/livery",
    repos: Annotated[str, doc("comma-separated repo names (default: all 5)")] = "",
    forge: Annotated[str, doc("which forge checkout to branch temp worktrees from")] = "github",
    check: Annotated[
        bool, doc("run ci.plan and narrowed-PATH scope=nothing per-package proof")
    ] = True,
) -> None:
    """Prove locally built livery wheels against detached worktrees of the examples."""
    root, examples_fleet = _import_fleet()
    fleet_root = examples_fleet.default_examples_root(root)
    selected = (
        tuple(item.strip() for item in repos.split(",") if item.strip())
        if repos
        else examples_fleet.REPOS
    )
    results = examples_fleet.prove_wheels_against_examples(
        fleet_root,
        Path(livery_root).resolve(),
        repos=selected,
        forge=forge,
        check=check,
    )
    failed = [item for item in results if not item["ok"]]
    if failed:
        lines = "\n".join(
            f"  {item['repo']} ({item['failed_step']}):\n{item['detail']}"
            for item in failed
        )
        fail(f"wheel proof failed in {len(failed)} repo(s):\n{lines}")
# -- workshop: end tasks --
