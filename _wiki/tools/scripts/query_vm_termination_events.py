#!/usr/bin/env python3
"""Scoped Cloud Audit Log query for GCE VM termination / host events."""

import argparse
import importlib
import json
import os
import sys
from typing import Any

if __package__:
  log_query = importlib.import_module(".log_query", __package__)
else:
  sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
  log_query = importlib.import_module("log_query")

_VM_METHODS = (
    'protoPayload.methodName:"compute.instances.hostError"',
    'protoPayload.methodName:"compute.instances.terminate"',
    'protoPayload.methodName:"compute.instances.terminateOnHostMaintenance"',
    'protoPayload.methodName:"compute.instances.preempted"',
    'protoPayload.methodName:"compute.instances.repair.recreateInstance"',
    'protoPayload.methodName:"compute.instances.guestTerminate"',
)


def resolve_effective_node_filter(
    node_filter: str = "", node_filter_clause: str = ""
) -> str:
  """Resolves node scoping filter from --node_filter or --node_filter_clause.

  Rejects k8s_node `resource.labels.node_name` filters when no valid
  `--node_filter_clause` is supplied, because GCE `system_event` audit logs do
  not carry `resource.labels.node_name`.

  Args:
    node_filter: Raw `--node_filter` string.
    node_filter_clause: Preferred GCE-compatible `--node_filter_clause` string.

  Returns:
    The effective node filter clause, or an empty string if no valid GCE node
    scoping filter is available.
  """
  normalized_node_filter = (node_filter or "").strip()
  normalized_node_filter_clause = (node_filter_clause or "").strip()
  if normalized_node_filter_clause and (
      not normalized_node_filter
      or "resource.labels.node_name" in normalized_node_filter
  ):
    return normalized_node_filter_clause
  if "resource.labels.node_name" in normalized_node_filter:
    return ""
  return normalized_node_filter or normalized_node_filter_clause


def build_vm_termination_filter(
    start: str,
    end: str,
    effective_node_filter: str,
) -> str:
  """Builds the node-scoped Cloud Audit Log filter for VM events."""
  methods_clause = " OR ".join(_VM_METHODS)
  return (
      'logName:"cloudaudit.googleapis.com%2Fsystem_event" AND '
      f'timestamp>="{start}" AND timestamp<="{end}" AND '
      f"({methods_clause}) AND ({effective_node_filter})"
  )


def _parse_args() -> argparse.Namespace:
  """Parses CLI arguments for VM termination event queries."""
  parser = argparse.ArgumentParser(
      description="Query node-scoped GCE VM termination and host events."
  )
  parser.add_argument("--project_id", required=True)
  parser.add_argument("--start", required=True)
  parser.add_argument("--end", required=True)
  parser.add_argument("--node_filter", default="")
  parser.add_argument("--node_filter_clause", default="")
  parser.add_argument(
      "--output_file", default="scratch/vm_termination_events.json"
  )
  parser.add_argument("--limit", type=int, default=200)
  return parser.parse_args()


def _run_query(args: argparse.Namespace) -> dict[str, Any]:
  """Validates filters, queries Cloud Audit Logs, writes output, and summarizes."""
  effective_filter = resolve_effective_node_filter(
      args.node_filter, args.node_filter_clause
  )
  if not effective_filter:
    print(
        json.dumps(
            {
                "status": "FAILED_VALIDATION",
                "error": (
                    "Missing required GCE node scoping filter (--node_filter "
                    "without resource.labels.node_name, or "
                    "--node_filter_clause). Refusing to run an unscoped "
                    "project-wide VM termination query."
                ),
            },
            indent=2,
        ),
        file=sys.stderr,
    )
    sys.exit(1)

  query_filter = build_vm_termination_filter(
      args.start, args.end, effective_filter
  )
  entries: list[dict[str, Any]] = []
  try:
    log_query.preflight(args.project_id)
    entries = log_query.read_entries(
        args.project_id,
        query_filter,
        limit=args.limit,
        order="asc",
    )
  except log_query.LoggingQueryError as exc:
    log_query.fail(
        exc, context=f"query-vm-termination-events project={args.project_id}"
    )

  out_dir = os.path.dirname(os.path.abspath(args.output_file))
  if out_dir:
    os.makedirs(out_dir, exist_ok=True)
  with open(args.output_file, "w", encoding="utf-8") as f:
    json.dump(entries, f, indent=2)

  return {
      "event_count": len(entries),
      "methods": sorted({
          entry.get("protoPayload", {}).get("methodName", "?")
          for entry in entries
          if isinstance(entry, dict)
      }),
      "nodes": sorted({
          str(entry.get("protoPayload", {}).get("resourceName", "?")).split(
              "/"
          )[-1]
          for entry in entries
          if isinstance(entry, dict)
      }),
      "output_file": args.output_file,
      "verdict_hint": (
          "No VM Termination" if not entries else "VM/host events found"
      ),
  }


def main() -> None:
  summary = _run_query(_parse_args())
  print(json.dumps(summary, indent=2))
  print("\n--- SUMMARY REPORT (summary_fields) ---")
  for field_name, field_value in summary.items():
    print(f"  {field_name}: {field_value}")
  print("---------------------------------------")


if __name__ == "__main__":
  main()
