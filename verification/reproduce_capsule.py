#!/usr/bin/env python3
"""Standalone offline CLI verifier for Callosum · Research .repro.json capsules.

Reproduces any exported Callosum · Research capsule completely outside the browser in a fresh
temporary sandbox with zero prior outputs exposed, optionally runs 3 negative-control perturbation
challenges, and optionally extracts a clean primary-input directory + PLAN.json inventory compatible
with Patrick's evidence_check.py / Tree of Life Cycle workflow.

Usage:
  python3 -IB verification/reproduce_capsule.py path/to/study.repro.json
  python3 -IB verification/reproduce_capsule.py path/to/study.repro.json --extract-clean /tmp/clean_inputs
"""
import argparse
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(ROOT / "research_app"),
    str(ROOT / "toolkit_app"),
    str(ROOT / "crossfield"),
]
import research_repro as rrepro  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("capsule", type=Path, help="Path to a Callosum · Research .repro.json capsule")
    ap.add_argument("--no-controls", action="store_true", help="Skip negative-control corruption challenges")
    ap.add_argument("--extract-clean", type=Path, help="Extract verified primary vault trees + PLAN.json to a fresh directory")
    ap.add_argument("--json", action="store_true", help="Print full verification report as JSON")
    args = ap.parse_args()

    try:
        capsule_doc = json.loads(args.capsule.read_text(encoding="utf-8"))
        report = rrepro.verify_repro_capsule(capsule_doc, run_controls=not args.no_controls)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"STOP: cannot verify capsule {args.capsule}: {exc}", file=sys.stderr)
        return 1

    if args.extract_clean:
        if not report["inputs_hold"] or not report["fully_reproduced"]:
            print(
                "STOP: refusing --extract-clean because capsule verification did not hold bit-for-bit.",
                file=sys.stderr,
            )
            return 1
        dest = args.extract_clean.resolve()
        if dest.exists() and any(dest.iterdir()):
            print(f"STOP: --extract-clean target already exists and is non-empty: {dest}", file=sys.stderr)
            return 1
        dest.mkdir(parents=True, exist_ok=True)
        for idx, v in enumerate(capsule_doc.get("vaults", [])):
            rrepro.materialize_vault_tree(dest / f"vault_{idx}", v["files"], v["tree_sha256"])
        (dest / "PLAN.json").write_text(
            json.dumps(capsule_doc.get("evidence_inventory", []), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        (dest / "ENVIRONMENT.json").write_text(
            json.dumps(capsule_doc.get("environment", {}), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        verdict = "FULLY REPRODUCED" if report["fully_reproduced"] else "FAILED / NOT REPRODUCED"
        print(f"Callosum · Research Capsule Verification: {verdict}")
        print(f"  Analysis kind      : {report['kind']}")
        print(f"  Written            : {report['written']}")
        print(f"  Recorded result    : {report['recorded_result_sha256']}")
        print(f"  Recomputed result  : {report['recomputed_result_sha256']}")
        print("  Scope Ledger:")
        for row in report["scope_table"]:
            print(f"    [{row['status'].upper():12s}] {row['scope']} — {row['meaning']}")
        if report["findings"]:
            print("  Findings:")
            for f in report["findings"]:
                print(f"    - {f}")
        if args.extract_clean:
            print(f"  Extracted clean primary inputs + PLAN.json to: {args.extract_clean.resolve()}")

    return 0 if report["fully_reproduced"] else 1


if __name__ == "__main__":
    sys.exit(main())
