"""Sherlock command-line entry point.

The only supported command is ``run``: start the Sherlock application bound to
ERIE, verify startup, print its status, and shut it down cleanly. It exercises
the application startup path without any UI or investigation behavior.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime

from erie.api.evidence import Evidence, EvidenceReference
from erie.evidence import source_id as evidence_source_id

from sherlock.binding import shutdown, start, status
from sherlock.evidence import (
    inspect_evidence,
    register_evidence,
    remove_evidence,
    retrieve_evidence,
)
from sherlock.exceptions import SherlockError
from sherlock.investigation import (
    close_investigation,
    evidence_canonical_id,
    inspect_investigation,
    open_investigation,
)

__all__ = ["main"]


def _evidence_from(descriptor: str) -> Evidence:
    """Build an ERIE ``Evidence`` for a caller-supplied descriptor.

    Uses ERIE's deterministic source identity and a fixed reference timestamp so
    the resulting evidence reference is stable across invocations.
    """
    return Evidence(
        content=descriptor,
        reference=EvidenceReference(
            source_id=evidence_source_id("investigator", descriptor),
            location=descriptor,
            acquired_at=datetime(1970, 1, 1),
        ),
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sherlock",
        description="Sherlock — epistemic investigation application powered by ERIE.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run = subparsers.add_parser(
        "run", help="Start Sherlock, verify its ERIE binding, then shut down."
    )
    run.add_argument(
        "--name",
        default="Sherlock",
        help="Sherlock application name (default: Sherlock).",
    )
    run.add_argument(
        "--platform",
        default="sherlock_platform",
        help="ERIE platform name (default: sherlock_platform).",
    )

    investigate = subparsers.add_parser(
        "investigate",
        help=(
            "Start Sherlock, open an ERIE investigation and session, "
            "then close and shut down."
        ),
    )
    investigate.add_argument(
        "--name",
        default="Sherlock",
        help="Sherlock application name (default: Sherlock).",
    )
    investigate.add_argument(
        "--platform",
        default="sherlock_platform",
        help="ERIE platform name (default: sherlock_platform).",
    )
    investigate.add_argument(
        "--workspace",
        default="default",
        help="Sherlock workspace name (default: default).",
    )
    investigate.add_argument(
        "--investigation",
        default="default",
        help="ERIE investigation name (default: default).",
    )
    investigate.add_argument(
        "--evidence",
        action="append",
        default=[],
        metavar="DESCRIPTOR",
        help=(
            "Register an evidence record built from DESCRIPTOR into the ERIE "
            "Evidence Store. Repeatable."
        ),
    )
    investigate.add_argument(
        "--retrieve",
        action="append",
        default=[],
        metavar="EVIDENCE_ID",
        help=(
            "Retrieve and print an evidence record by canonical ERIE evidence "
            "identity. Repeatable."
        ),
    )
    investigate.add_argument(
        "--remove",
        action="append",
        default=[],
        metavar="EVIDENCE_ID",
        help=(
            "Remove an evidence reference by canonical ERIE evidence identity "
            "after registering. Repeatable."
        ),
    )
    return parser


def _run(args: argparse.Namespace) -> int:
    try:
        binding = start(args.name, platform_name=args.platform)
    except SherlockError as exc:
        print(f"sherlock: failed to start: {exc}", file=sys.stderr)
        return 1

    print(status(binding))
    binding = shutdown(binding)
    if binding.state.value != "stopped":
        print("sherlock: shutdown did not complete cleanly.", file=sys.stderr)
        return 1
    print("sherlock: shut down cleanly.")
    return 0


def _investigate(args: argparse.Namespace) -> int:
    try:
        binding = start(args.name, platform_name=args.platform)
    except SherlockError as exc:
        print(f"sherlock: failed to start: {exc}", file=sys.stderr)
        return 1

    print(status(binding))
    try:
        context = open_investigation(
            binding,
            args.workspace,
            args.investigation,
        )
    except SherlockError as exc:
        print(f"sherlock: failed to open investigation: {exc}", file=sys.stderr)
        shutdown(binding)
        return 1

    print(f"sherlock: opened {inspect_investigation(context)}")

    try:
        for descriptor in args.evidence:
            evidence = _evidence_from(descriptor)
            evidence_id = evidence_canonical_id(evidence)
            context = register_evidence(context, evidence)
            print(f"sherlock: registered {evidence_id}")
        for evidence_id in args.retrieve:
            evidence = retrieve_evidence(context, evidence_id)
            print(f"sherlock: retrieved {evidence_id}: {evidence.content!r}")
        print(f"sherlock: {inspect_evidence(context)}")
        for evidence_id in args.remove:
            context = remove_evidence(context, evidence_id)
            print(f"sherlock: removed {evidence_id}")
        if args.remove:
            print(f"sherlock: {inspect_evidence(context)}")
    except SherlockError as exc:
        print(f"sherlock: evidence operation failed: {exc}", file=sys.stderr)
        close_investigation(context)
        shutdown(binding)
        return 1

    context = close_investigation(context)
    print(f"sherlock: closed {inspect_investigation(context)}")

    binding = shutdown(binding)
    if binding.state.value != "stopped":
        print("sherlock: shutdown did not complete cleanly.", file=sys.stderr)
        return 1
    print("sherlock: shut down cleanly.")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Run the Sherlock CLI, returning a process exit code."""
    args = _build_parser().parse_args(argv)
    if args.command == "run":
        return _run(args)
    if args.command == "investigate":
        return _investigate(args)
    _build_parser().print_help(sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
