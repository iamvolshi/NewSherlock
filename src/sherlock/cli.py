"""Sherlock command-line entry point.

The only supported command is ``run``: start the Sherlock application bound to
ERIE, verify startup, print its status, and shut it down cleanly. It exercises
the application startup path without any UI or investigation behavior.
"""

from __future__ import annotations

import argparse
import sys

from sherlock.binding import shutdown, start, status
from sherlock.exceptions import SherlockError
from sherlock.investigation import (
    close_investigation,
    inspect_investigation,
    open_investigation,
)

__all__ = ["main"]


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
