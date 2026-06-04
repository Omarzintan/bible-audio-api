#!/usr/bin/env python3
"""
Bible audio pipeline orchestrator.

Runs the full generate → validate → remediate loop on Modal.

Usage:
    python scripts/run_modal_audio_pipeline.py                              # validate + remediate loop only
    python scripts/run_modal_audio_pipeline.py --generate                   # include generation step first
    python scripts/run_modal_audio_pipeline.py --start-book mat             # NT only
    python scripts/run_modal_audio_pipeline.py --max-rounds 3               # stop after 3 remediation rounds
    python scripts/run_modal_audio_pipeline.py --min-severity critical      # only fix critical faults
    python scripts/run_modal_audio_pipeline.py --dry-run                    # preview modal commands, don't run
"""

import argparse
import json
import os
import subprocess
import sys
from typing import List, Optional


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def run_modal(args: List[str], dry_run: bool = False) -> int:
    """Run a modal command, streaming output live. Returns exit code."""
    cmd = ["modal", "run"] + args
    print(f"\n$ {' '.join(cmd)}\n{'─' * 60}")
    if dry_run:
        print("  [dry-run — skipped]")
        return 0
    result = subprocess.run(cmd, cwd=os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))))
    return result.returncode


def count_faults_by_severity(faults_path: str) -> dict:
    """Return {severity: count} of faulty verses from faults.json."""
    if not os.path.exists(faults_path):
        return {}
    with open(faults_path) as f:
        chapters = json.load(f)
    counts = {}
    for ch in chapters:
        for verse in ch.get("verses", []):
            s = verse.get("severity", "unknown")
            counts[s] = counts.get(s, 0) + 1
    return counts


def has_faults_above(counts: dict, min_severity: str) -> bool:
    order = ["minor", "major", "critical"]
    min_idx = order.index(min_severity) if min_severity in order else 0
    return any(counts.get(s, 0) > 0 for s in order[min_idx:])


def print_fault_summary(counts: dict, round_num: Optional[int] = None):
    label = f"Round {round_num}" if round_num is not None else "Faults"
    total = sum(counts.values())
    print(f"\n  📊 {label}: {total} faulty verses", end="")
    for sev in ("critical", "major", "minor"):
        if counts.get(sev):
            print(f"  {sev}={counts[sev]}", end="")
    print()


# ---------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------

def step_generate(version: str, voice_alias: str, start_book: Optional[str],
                  end_book: Optional[str], skip_existing: bool, use_turbo: bool,
                  exaggeration: float, cfg_weight: float, chunk_size: int,
                  force_realignment: bool, dry_run: bool) -> int:
    print("\n" + "=" * 60)
    print("🎙️  STEP: Generate audio")
    print("=" * 60)
    args = ["modal/modal_generate_chatterbox.py", f"--version={version}",
            f"--exaggeration={exaggeration}", f"--cfg-weight={cfg_weight}",
            f"--chunk-size={chunk_size}"]
    if start_book:
        args.append(f"--start-book={start_book}")
    if end_book:
        args.append(f"--end-book={end_book}")
    if skip_existing:
        args.append("--skip-existing")
    if not use_turbo:
        args.append("--no-use-turbo")
    if force_realignment:
        args.append("--force-realignment")
    return run_modal(args, dry_run)


def step_validate(version: str, voice_alias: str, start_book: Optional[str],
                  end_book: Optional[str], faults_path: str, dry_run: bool) -> int:
    print("\n" + "=" * 60)
    print("🔍 STEP: Validate")
    print("=" * 60)
    args = [
        "modal/modal_validate_tts.py",
        f"--version={version}",
        f"--voice-alias={voice_alias}",
        f"--output={faults_path}",
    ]
    if start_book:
        args.append(f"--start-book={start_book}")
    if end_book:
        args.append(f"--end-book={end_book}")
    return run_modal(args, dry_run)


def step_remediate(faults_path: str, version: str, voice_alias: str,
                   min_severity: str, use_turbo: bool, dry_run: bool) -> int:
    print("\n" + "=" * 60)
    print("🔧 STEP: Remediate")
    print("=" * 60)
    args = [
        "modal/modal_remediate.py::main",
        f"--faults-path={faults_path}",
        f"--version={version}",
        f"--voice-alias={voice_alias}",
        f"--min-severity={min_severity}",
    ]
    if not use_turbo:
        args.append("--no-use-turbo")
    return run_modal(args, dry_run)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Bible audio pipeline orchestrator")
    parser.add_argument("--version",       default="web")
    parser.add_argument("--voice-alias",   default="marcus")
    parser.add_argument("--start-book",    default=None)
    parser.add_argument("--end-book",      default=None)
    parser.add_argument("--generate",      action="store_true",
                        help="Run generation step first")
    parser.add_argument("--skip-existing", action="store_true",
                        help="Skip already-generated chapters")
    parser.add_argument("--min-severity",  default="major",
                        choices=["minor", "major", "critical"])
    parser.add_argument("--max-rounds",    type=int, default=5,
                        help="Max validate→remediate cycles (default: 5)")
    parser.add_argument("--faults-path",   default="faults.json")
    parser.add_argument("--no-use-turbo",       action="store_true",
                        help="Use full Chatterbox model (slower, respects cfg_weight/exaggeration)")
    parser.add_argument("--exaggeration",        type=float, default=0.5)
    parser.add_argument("--cfg-weight",          type=float, default=0.5)
    parser.add_argument("--chunk-size",          type=int,   default=120)
    parser.add_argument("--force-realignment",   action="store_true",
                        help="Force re-run of forced alignment even if timestamps exist")
    parser.add_argument("--dry-run",       action="store_true",
                        help="Print commands without running them")
    args = parser.parse_args()

    scope = f"{args.start_book or 'gen'} → {args.end_book or 'rev'}"
    print(f"\n{'=' * 60}")
    print(f"📖 Bible Audio Pipeline")
    print(f"   Version      : {args.version}  voice={args.voice_alias}")
    print(f"   Scope        : {scope}")
    print(f"   Min severity : {args.min_severity}")
    print(f"   Max rounds   : {args.max_rounds}")
    print(f"   Turbo model  : {not args.no_use_turbo}")
    print(
        f"   Exaggeration : {args.exaggeration}  cfg_weight={args.cfg_weight}  chunk_size={args.chunk_size}")
    print(f"   Dry run      : {args.dry_run}")
    print(f"{'=' * 60}")

    # --- Step 1: Generate (optional) ---
    if args.generate:
        rc = step_generate(args.version, args.voice_alias, args.start_book,
                           args.end_book, args.skip_existing, not args.no_use_turbo,
                           args.exaggeration, args.cfg_weight, args.chunk_size,
                           args.force_realignment, args.dry_run)
        if rc != 0:
            print(f"\n❌ Generation failed (exit {rc}). Aborting.")
            sys.exit(rc)

    # --- Steps 2-3: Validate → Remediate loop ---
    for round_num in range(1, args.max_rounds + 1):
        print(f"\n{'─' * 60}")
        print(f"🔁 Round {round_num}/{args.max_rounds}")

        rc = step_validate(args.version, args.voice_alias, args.start_book,
                           args.end_book, args.faults_path, args.dry_run)
        if rc != 0:
            print(f"\n❌ Validation failed (exit {rc}). Aborting.")
            sys.exit(rc)

        counts = count_faults_by_severity(args.faults_path)
        print_fault_summary(counts, round_num)

        if not has_faults_above(counts, args.min_severity):
            print(
                f"\n✅ No {args.min_severity}+ faults remaining. Pipeline complete!")
            break

        rc = step_remediate(args.faults_path, args.version, args.voice_alias,
                            args.min_severity, not args.no_use_turbo, args.dry_run)
        if rc != 0:
            print(f"\n❌ Remediation failed (exit {rc}). Aborting.")
            sys.exit(rc)
    else:
        print(
            f"\n⚠️  Reached max rounds ({args.max_rounds}). Some faults may remain.")
        counts = count_faults_by_severity(args.faults_path)
        print_fault_summary(counts)
        sys.exit(1)


if __name__ == "__main__":
    main()
