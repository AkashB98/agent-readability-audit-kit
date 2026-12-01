#!/usr/bin/env python3
"""CLI for the readability auditor.

Usage:
  python3 cli.py audit-all [--format md|json]
  python3 cli.py audit <fixture-name> [--format md|json]
  python3 cli.py demo

'audit' takes a fixture name from fixtures/manifest.json (e.g.
good_product) or a path to an .html file, audited with no golden
fields (extraction_yield then reports against an empty list; use
audit-all for the golden-field audit).

Exit code: 0 when the audit ran (per-check results are in the report),
2 on usage errors.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from auditor import audit_all, audit_html, load_manifest, render_markdown  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))
FIXTURES_DIR = os.path.join(ROOT, "fixtures")


def emit(report, fmt):
    if fmt == "json":
        print(json.dumps(report, sort_keys=True, indent=2))
    else:
        print(render_markdown(report), end="")


def main(argv):
    fmt = "md"
    args = []
    i = 0
    while i < len(argv):
        if argv[i] == "--format" and i + 1 < len(argv):
            fmt = argv[i + 1]
            i += 2
        else:
            args.append(argv[i])
            i += 1
    if fmt not in ("md", "json"):
        print("error: --format must be md or json", file=sys.stderr)
        return 2
    if not args:
        print(__doc__, file=sys.stderr)
        return 2
    if args[0] == "audit-all":
        emit(audit_all(FIXTURES_DIR), fmt)
        return 0
    if args[0] == "demo":
        emit(audit_all(FIXTURES_DIR), fmt)
        return 0
    if args[0] == "audit" and len(args) == 2:
        manifest = load_manifest(FIXTURES_DIR)
        by_name = {e["name"]: e for e in manifest["fixtures"]}
        if args[1] in by_name:
            entry = by_name[args[1]]
            report = audit_all(FIXTURES_DIR)
            emit({"suite": "agent-readability-audit-kit audit",
                  "fixtures": [f for f in report["fixtures"]
                               if f["fixture"] == args[1]]}, fmt)
            return 0
        path = args[1] if os.path.isabs(args[1]) else os.path.join(ROOT, args[1])
        if not os.path.isfile(path):
            print("error: no such fixture: " + args[1], file=sys.stderr)
            return 2
        with open(path, encoding="utf-8") as fh:
            result = audit_html(fh.read(), [],
                                os.path.splitext(os.path.basename(path))[0])
        emit({"suite": "agent-readability-audit-kit audit",
              "fixtures": [result]}, fmt)
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
