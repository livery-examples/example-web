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
from typing import Annotated

from livery.footman import doc, group

status = group("status", "Version-verification status feed tasks.")


@status.task(name="collect")
def status_collect(
    dry_run: Annotated[
        bool,
        doc("Collect rows and print latest.json without writing dist/status."),
    ] = False,
) -> None:
    """Collect this forge's example status rows and build dist/status."""
    import sys

    root = Path(__file__).resolve().parent
    scripts_dir = str(root / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from status_collector import build_status_bundle

    build_status_bundle(root, dry_run=dry_run)
# -- workshop: end tasks --
