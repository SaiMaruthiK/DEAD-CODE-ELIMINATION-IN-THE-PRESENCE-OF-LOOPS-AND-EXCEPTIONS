"""
main.py
-------
CLI controller and interactive shell for the
Dead Code Elimination (DCE) tool.

Usage:
  Interactive mode:   python main.py
  File mode:          python main.py --file path/to/source.py
  Verbose mode:       python main.py --file source.py --verbose
"""

import sys
import argparse

from cfg_builder import build_cfg
from dataflow import ReachabilityAnalyzer, LivenessAnalyzer
from eliminator import DeadCodeEliminator


# ─────────────────────────────────────────────────────────────────────────────
# Pretty-printer helpers
# ─────────────────────────────────────────────────────────────────────────────

def _fmt_set(s: set) -> str:
    return "{" + ", ".join(sorted(s)) + "}" if s else "∅"


def print_cfg_table(all_blocks, verbose=False):
    """Print a formatted ASCII table of all CFG blocks and dataflow info."""
    COL = [6, 12, 8, 22, 22, 22, 22]
    HDR = ["Block", "Successors", "Reach", "Use", "Def", "LiveIn", "LiveOut"]

    sep = "+" + "+".join("-" * c for c in COL) + "+"
    hdr_row = "|" + "|".join(f" {h:<{COL[i]-1}}" for i, h in enumerate(HDR)) + "|"

    print("\n" + sep)
    print(hdr_row)
    print(sep)

    for b in all_blocks:
        succs = ",".join(f"B{s.id}" for s in b.successors) or "—"
        reach = "YES" if b.reach else "NO "
        row = [
            f"B{b.id}",
            succs,
            reach,
            _fmt_set(b.use),
            _fmt_set(b.defs),
            _fmt_set(b.live_in),
            _fmt_set(b.live_out),
        ]
        print("|" + "|".join(f" {v:<{COL[i]-1}}" for i, v in enumerate(row)) + "|")

    print(sep)


def print_blocks_verbose(all_blocks):
    """Print each block's statements for debugging."""
    import ast
    print("\n  ── Basic Block Contents ────────────────────────────────────────")
    for b in all_blocks:
        stmts_src = []
        for s in b.stmts:
            try:
                stmts_src.append(ast.unparse(s))
            except Exception:
                stmts_src.append(str(type(s).__name__))
        eh = " [EXCEPTION HANDLER]" if b.is_exception_handler else ""
        print(f"  B{b.id}{eh}: {stmts_src if stmts_src else '(empty)'}")


# ─────────────────────────────────────────────────────────────────────────────
# Core pipeline
# ─────────────────────────────────────────────────────────────────────────────

def run_dce(source: str, verbose: bool = False):
    """Full DCE pipeline: parse → CFG → reachability → liveness → eliminate."""

    # 1. Build CFG
    try:
        entry, all_blocks = build_cfg(source)
    except SyntaxError as e:
        print(f"\n  [ERROR] Syntax error in input: {e}")
        return

    print(f"\n  CFG built  →  {len(all_blocks)} basic blocks")

    if verbose:
        print_blocks_verbose(all_blocks)

    # 2. Reachability analysis
    reach = ReachabilityAnalyzer()
    reach.analyze(entry, all_blocks)
    reachable = sum(1 for b in all_blocks if b.reach)
    print(f"  Reachability done  →  {reachable}/{len(all_blocks)} blocks reachable")

    # 3. Liveness analysis
    liveness = LivenessAnalyzer()
    iters = liveness.analyze(all_blocks)
    print(f"  Liveness fixed-point converged in {iters} iteration(s)")

    # 4. Print CFG dataflow table
    print_cfg_table(all_blocks, verbose)

    # 5. Dead code elimination
    elim = DeadCodeEliminator()
    elim.eliminate(all_blocks)
    print(elim.report())


# ─────────────────────────────────────────────────────────────────────────────
# Interactive shell
# ─────────────────────────────────────────────────────────────────────────────

SAMPLE_CODE = '''\
def compute(n):
    x = 10          # dead if x never used below
    y = n * 2
    z = y + 1       # dead — z never used
    return y

def unreachable_demo():
    return 42
    dead_var = "never reached"   # unreachable
    another  = dead_var + "!"    # unreachable
'''

def interactive_mode(verbose: bool):
    print("=" * 60)
    print("  Dead Code Eliminator — Interactive Mode")
    print("  Type your Python code, then type 'EOF' on a new line.")
    print("  Type 'sample' to load a built-in demo.")
    print("  Type 'exit' to quit.")
    print("=" * 60)

    while True:
        print("\nEnter your Python code (or 'sample' / 'exit'):")
        lines = []
        while True:
            try:
                line = input()
            except EOFError:
                break
            if line.strip().lower() == "exit":
                print("Goodbye.")
                sys.exit(0)
            if line.strip().lower() == "sample":
                print("\n[Sample code loaded]\n")
                print(SAMPLE_CODE)
                run_dce(SAMPLE_CODE, verbose)
                break
            if line.strip() == "EOF":
                if lines:
                    run_dce("\n".join(lines), verbose)
                break
            lines.append(line)


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Dead Code Elimination in the Presence of Loops and Exceptions"
    )
    parser.add_argument(
        "--file", "-f", type=str, default=None,
        help="Path to a Python source file to analyze"
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true",
        help="Print basic block contents alongside the dataflow table"
    )
    parser.add_argument(
        "--sample", "-s", action="store_true",
        help="Run the built-in sample demo and exit"
    )
    args = parser.parse_args()

    if args.sample:
        print("\n[Running built-in sample demo]\n")
        print(SAMPLE_CODE)
        run_dce(SAMPLE_CODE, args.verbose)
        return

    if args.file:
        try:
            with open(args.file, "r", encoding="utf-8") as f:
                source = f.read()
            print(f"\n  Analyzing: {args.file}")
            run_dce(source, args.verbose)
        except FileNotFoundError:
            print(f"  [ERROR] File not found: {args.file}")
        return

    # Default: interactive
    interactive_mode(args.verbose)


if __name__ == "__main__":
    main()
