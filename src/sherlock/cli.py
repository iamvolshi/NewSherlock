"""Sherlock command-line entry point.

The only supported command is ``run``: start the Sherlock application bound to
ERIE, verify startup, print its status, and shut it down cleanly. It exercises
the application startup path without any UI or investigation behavior.
"""

from __future__ import annotations

import argparse
import sys

from sherlock.binding import shutdown, start, status
from sherlock.claims import (
    attach_evidence_to_claim,
    close_claim,
    create_claim,
    inspect_claim,
    list_claims,
)
from sherlock.collections import (
    add_member,
    close_collection,
    create_collection,
    inspect_collection,
    list_collections,
)
from sherlock.evidence import (
    inspect_evidence,
    register_investigator_evidence,
    remove_evidence,
    retrieve_evidence,
)
from sherlock.exceptions import SherlockError, SherlockValidationError
from sherlock.findings import (
    attach_claim_to_finding,
    attach_evidence_to_finding,
    close_finding,
    create_finding,
    inspect_finding,
    list_findings,
)
from sherlock.intake import register_file
from sherlock.investigation import (
    InvestigationContext,
    close_investigation,
    inspect_investigation,
    open_investigation,
)
from sherlock.manifest import (
    build_manifest,
    inspect_manifest,
    validate_manifest,
)
from sherlock.relationships import (
    close_relationship,
    create_relationship,
    inspect_relationship,
    list_relationships,
)
from sherlock.sources import (
    attach_evidence_to_source,
    create_source,
    detach_evidence_from_source,
    inspect_source,
    list_sources,
)
from sherlock.timeline import (
    inspect_timeline,
    list_events,
    validate_timeline,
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
    investigate.add_argument(
        "--create-source",
        action="append",
        default=[],
        metavar="NAME",
        help=(
            "Create an evidence source (becomes the active source). "
            "Repeatable."
        ),
    )
    investigate.add_argument(
        "--evidence",
        action="append",
        default=[],
        metavar="CONTENT",
        help=(
            "Register investigator-supplied text content as new ERIE evidence, "
            "attaching it to the active source when one exists. Repeatable."
        ),
    )
    investigate.add_argument(
        "--register-file",
        action="append",
        default=[],
        metavar="PATH",
        help=(
            "Register an investigator-supplied file as canonical ERIE evidence, "
            "attaching it to the source named by --source or the active source "
            "when one exists. Repeatable."
        ),
    )
    investigate.add_argument(
        "--source",
        default="",
        metavar="NAME",
        help=(
            "Name of the Evidence Source to which registered files are attached "
            "(default: the active source)."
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
    investigate.add_argument(
        "--detach",
        action="append",
        default=[],
        metavar="EVIDENCE_ID",
        help=(
            "Detach an evidence reference from the active source. Repeatable."
        ),
    )
    investigate.add_argument(
        "--list-sources",
        action="store_true",
        help="Print the ordered source identities in the workspace.",
    )
    investigate.add_argument(
        "--inspect-source",
        nargs="?",
        const="",
        default=None,
        metavar="SOURCE_ID",
        help="Print a status summary of a source (default: the active source).",
    )
    investigate.add_argument(
        "--build-manifest",
        action="store_true",
        help="Build and print the investigation's evidence manifest.",
    )
    investigate.add_argument(
        "--inspect-manifest",
        action="store_true",
        help="Print a status summary of the evidence manifest.",
    )
    investigate.add_argument(
        "--validate-manifest",
        action="store_true",
        help="Validate the evidence manifest and report integrity.",
    )
    investigate.add_argument(
        "--inspect-timeline",
        action="store_true",
        help="Print a status summary of the investigation timeline.",
    )
    investigate.add_argument(
        "--list-events",
        action="store_true",
        help="List the ordered timeline events.",
    )
    investigate.add_argument(
        "--validate-timeline",
        action="store_true",
        help="Validate the investigation timeline and report integrity.",
    )
    investigate.add_argument(
        "--create-finding",
        action="append",
        default=[],
        metavar="STATEMENT",
        help=(
            "Create an investigator finding (becomes the active finding). "
            "Repeatable."
        ),
    )
    investigate.add_argument(
        "--finding-evidence",
        action="append",
        default=[],
        metavar="EVIDENCE_ID",
        help="Attach evidence to the active finding. Repeatable.",
    )
    investigate.add_argument(
        "--list-findings",
        action="store_true",
        help="Print the ordered finding identities in the workspace.",
    )
    investigate.add_argument(
        "--inspect-finding",
        action="store_true",
        help="Print a status summary of the active finding.",
    )
    investigate.add_argument(
        "--close-finding",
        action="store_true",
        help="Close the active finding.",
    )
    investigate.add_argument(
        "--create-claim",
        action="append",
        default=[],
        metavar="STATEMENT",
        help=(
            "Create an investigator claim (becomes the active claim). "
            "Repeatable."
        ),
    )
    investigate.add_argument(
        "--claim-evidence",
        action="append",
        default=[],
        metavar="EVIDENCE_ID",
        help="Attach evidence to the active claim. Repeatable.",
    )
    investigate.add_argument(
        "--finding-claim",
        action="append",
        default=[],
        metavar="CLAIM_ID",
        help="Attach a claim to the active finding. Repeatable.",
    )
    investigate.add_argument(
        "--list-claims",
        action="store_true",
        help="Print the ordered claim identities in the workspace.",
    )
    investigate.add_argument(
        "--inspect-claim",
        action="store_true",
        help="Print a status summary of the active claim.",
    )
    investigate.add_argument(
        "--close-claim",
        action="store_true",
        help="Close the active claim.",
    )
    investigate.add_argument(
        "--relationship",
        nargs=5,
        action="append",
        default=[],
        metavar=("TYPE", "SOURCE_KIND", "SOURCE_REF", "TARGET_KIND", "TARGET_REF"),
        help=(
            "Create an explicit relationship: TYPE SOURCE_KIND SOURCE_REF "
            "TARGET_KIND TARGET_REF. Repeatable."
        ),
    )
    investigate.add_argument(
        "--inspect-relationship",
        action="append",
        default=[],
        metavar="RELATIONSHIP_ID",
        help="Print a status summary of a relationship. Repeatable.",
    )
    investigate.add_argument(
        "--list-relationships",
        action="store_true",
        help="Print the ordered relationship identities in the workspace.",
    )
    investigate.add_argument(
        "--close-relationship",
        action="append",
        default=[],
        metavar="RELATIONSHIP_ID",
        help="Close a relationship. Repeatable.",
    )
    investigate.add_argument(
        "--create-collection",
        action="append",
        default=[],
        metavar="NAME",
        help=(
            "Create an investigator collection (becomes the active collection). "
            "Repeatable."
        ),
    )
    investigate.add_argument(
        "--collection-member",
        action="append",
        default=[],
        metavar="KIND:REFERENCE",
        help="Add a member (kind:reference) to the active collection. Repeatable.",
    )
    investigate.add_argument(
        "--list-collections",
        action="store_true",
        help="Print the ordered collection identities in the workspace.",
    )
    investigate.add_argument(
        "--inspect-collection",
        action="store_true",
        help="Print a status summary of the active collection.",
    )
    investigate.add_argument(
        "--close-collection",
        action="store_true",
        help="Close the active collection.",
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


def _ordered_evidence_ops(argv: list[str] | None) -> list[tuple[str, str]]:
    """Return ``(op, value)`` pairs for ordered application operations."""
    ops: list[tuple[str, str]] = []
    if not argv:
        return ops
    i = 0
    while i < len(argv):
        if argv[i] in (
            "--create-source",
            "--evidence",
            "--register-file",
            "--create-finding",
            "--finding-evidence",
            "--create-claim",
            "--claim-evidence",
            "--finding-claim",
            "--create-collection",
            "--collection-member",
        ):
            mapping = {
                "--create-source": "create_source",
                "--evidence": "evidence",
                "--register-file": "file",
                "--create-finding": "finding",
                "--finding-evidence": "finding_evidence",
                "--create-claim": "claim",
                "--claim-evidence": "claim_evidence",
                "--finding-claim": "finding_claim",
                "--create-collection": "collection",
                "--collection-member": "collection_member",
            }
            op = mapping[argv[i]]
            i += 1
            if i < len(argv):
                ops.append((op, argv[i]))
        i += 1
    return ops


def _source_id_by_name(context: InvestigationContext, source_name: str) -> str:
    for source in context.workspace.sources:
        if source.source_name == source_name:
            return source.source_id
    raise SherlockValidationError(f"source {source_name!r} is not in the workspace.")


def _investigate(args: argparse.Namespace, argv: list[str] | None) -> int:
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

    active_finding: str | None = None
    active_claim: str | None = None
    active_collection: str | None = None
    try:
        for op, value in _ordered_evidence_ops(argv):
            if op == "create_source":
                context = create_source(context, value)
                print(f"sherlock: created source {value!r}")
                continue
            before = set(context.workspace.evidence_ids)
            if op == "file":
                source_id = None
                if args.source:
                    source_id = _source_id_by_name(context, args.source)
                elif context.workspace.active_source_id:
                    source_id = context.workspace.active_source_id
                context = register_file(context, value, source_id=source_id)
                new_ids = set(context.workspace.evidence_ids) - before
                evidence_id = new_ids.pop()
                print(f"sherlock: registered file {value!r} as {evidence_id}")
            elif op == "evidence":
                context = register_investigator_evidence(
                    context,
                    content=value,
                    source_type="investigator",
                    location=value,
                )
                new_ids = set(context.workspace.evidence_ids) - before
                evidence_id = new_ids.pop()
                active_source = context.workspace.active_source_id
                if active_source:
                    context = attach_evidence_to_source(
                        context, active_source, evidence_id
                    )
                    print(f"sherlock: registered + attached {evidence_id}")
                else:
                    print(f"sherlock: registered evidence {evidence_id}")
            elif op == "finding":
                before_findings = set(list_findings(context))
                context = create_finding(context, value)
                new_findings = set(list_findings(context)) - before_findings
                active_finding = new_findings.pop()
                print(f"sherlock: created finding {active_finding}")
            elif op == "finding_evidence":
                if active_finding is None:
                    raise SherlockValidationError(
                        "no active finding to attach evidence to."
                    )
                context = attach_evidence_to_finding(context, active_finding, value)
                print(f"sherlock: attached evidence {value} to finding {active_finding}")
            elif op == "claim":
                before_claims = set(list_claims(context))
                context = create_claim(context, value)
                new_claims = set(list_claims(context)) - before_claims
                active_claim = new_claims.pop()
                print(f"sherlock: created claim {active_claim}")
            elif op == "claim_evidence":
                if active_claim is None:
                    raise SherlockValidationError(
                        "no active claim to attach evidence to."
                    )
                context = attach_evidence_to_claim(context, active_claim, value)
                print(f"sherlock: attached evidence {value} to claim {active_claim}")
            elif op == "finding_claim":
                if active_finding is None:
                    raise SherlockValidationError(
                        "no active finding to attach a claim to."
                    )
                context = attach_claim_to_finding(context, active_finding, value)
                print(f"sherlock: attached claim {value} to finding {active_finding}")
            elif op == "collection":
                before_collections = set(list_collections(context))
                context = create_collection(context, value)
                new_collections = set(list_collections(context)) - before_collections
                active_collection = new_collections.pop()
                print(f"sherlock: created collection {active_collection}")
            elif op == "collection_member":
                if active_collection is None:
                    raise SherlockValidationError(
                        "no active collection to add a member to."
                    )
                kind, _, reference = value.partition(":")
                context = add_member(context, active_collection, kind, reference)
                print(
                    f"sherlock: added member {kind}:{reference} to collection "
                    f"{active_collection}"
                )
        for evidence_id in args.retrieve:
            evidence = retrieve_evidence(context, evidence_id)
            print(f"sherlock: retrieved {evidence_id}: {evidence.content!r}")
        for evidence_id in args.detach:
            context = detach_evidence_from_source(
                context, context.workspace.active_source_id, evidence_id
            )
            print(f"sherlock: detached {evidence_id} from active source")
        for evidence_id in args.remove:
            context = remove_evidence(context, evidence_id)
            print(f"sherlock: removed {evidence_id}")
        print(f"sherlock: {inspect_evidence(context)}")
        if args.list_sources:
            print(f"sherlock: sources: {list_sources(context)}")
        if args.inspect_source is not None:
            source_id = args.inspect_source or context.workspace.active_source_id
            print(f"sherlock: {inspect_source(context, source_id)}")
        if args.build_manifest:
            manifest = build_manifest(context)
            print(f"sherlock: {inspect_manifest(context)}")
            for entry in manifest.entries:
                print(
                    f"sherlock:   {entry.evidence_id} "
                    f"available={entry.available} registered={entry.registered} "
                    f"sources={entry.source_ids}"
                )
        elif args.inspect_manifest:
            print(f"sherlock: {inspect_manifest(context)}")
        if args.validate_manifest:
            result = validate_manifest(context)
            if result.valid:
                print("sherlock: manifest is valid.")
            else:
                for issue in result.issues:
                    print(f"sherlock: manifest issue: {issue.message}")
                raise SherlockValidationError("evidence manifest is inconsistent.")
        if args.inspect_timeline:
            print(f"sherlock: {inspect_timeline(context)}")
        if args.list_events:
            for event in list_events(context):
                refs = " ".join(
                    part
                    for part in (
                        f"source={event.source_id}" if event.source_id else "",
                        f"evidence={event.evidence_id}" if event.evidence_id else "",
                    )
                    if part
                )
                print(
                    f"sherlock:   #{event.sequence} {event.event_type.value}"
                    f"{' ' + refs if refs else ''}"
                )
        if args.validate_timeline:
            result = validate_timeline(context)
            if result.valid:
                print("sherlock: timeline is valid.")
            else:
                for issue in result.issues:
                    print(f"sherlock: timeline issue: {issue.message}")
                raise SherlockValidationError("investigation timeline is inconsistent.")
        if args.list_findings:
            print(f"sherlock: findings: {list_findings(context)}")
        if args.inspect_finding and active_finding is not None:
            print(f"sherlock: {inspect_finding(context, active_finding)}")
        if args.close_finding and active_finding is not None:
            context = close_finding(context, active_finding)
            print(f"sherlock: closed finding {active_finding}")
        if args.list_claims:
            print(f"sherlock: claims: {list_claims(context)}")
        if args.inspect_claim and active_claim is not None:
            print(f"sherlock: {inspect_claim(context, active_claim)}")
        if args.close_claim and active_claim is not None:
            context = close_claim(context, active_claim)
            print(f"sherlock: closed claim {active_claim}")
        for rel in args.relationship:
            rtype, source_kind, source_ref, target_kind, target_ref = rel
            context = create_relationship(
                context,
                rtype,
                source_kind,
                source_ref,
                target_kind,
                target_ref,
            )
            print(
                f"sherlock: created relationship {list_relationships(context)[-1]}"
            )
        for relationship_id in args.inspect_relationship:
            print(f"sherlock: {inspect_relationship(context, relationship_id)}")
        if args.list_relationships:
            print(f"sherlock: relationships: {list_relationships(context)}")
        for relationship_id in args.close_relationship:
            context = close_relationship(context, relationship_id)
            print(f"sherlock: closed relationship {relationship_id}")
        if args.list_collections:
            print(f"sherlock: collections: {list_collections(context)}")
        if args.inspect_collection and active_collection is not None:
            print(f"sherlock: {inspect_collection(context, active_collection)}")
        if args.close_collection and active_collection is not None:
            context = close_collection(context, active_collection)
            print(f"sherlock: closed collection {active_collection}")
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
    if argv is None:
        argv = sys.argv[1:]
    args = _build_parser().parse_args(argv)
    if args.command == "run":
        return _run(args)
    if args.command == "investigate":
        return _investigate(args, argv)
    _build_parser().print_help(sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
