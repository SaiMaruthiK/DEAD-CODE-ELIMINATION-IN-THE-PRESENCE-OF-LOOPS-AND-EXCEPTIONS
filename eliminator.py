"""
eliminator.py
-------------
Identifies and removes dead code from the CFG after dataflow analysis.

Two categories eliminated:
  1. Unreachable Blocks   — entire block has block.reach == False
  2. Dead Definitions     — x = <pure_expr> where x ∉ LiveOut at that point
                            and the RHS has no observable side effects

Conservative rule: assignments whose RHS contains a function call,
attribute access write, subscript write, or any I/O expression are
NEVER eliminated regardless of liveness, to preserve side effects.
"""

import ast


# ─────────────────────────────────────────────────────────────────────────────
# Purity checker
# ─────────────────────────────────────────────────────────────────────────────

def _is_pure(expr) -> bool:
    """
    Return True if the expression has no observable side effects.
    Conservative: any Call, Attribute store, Subscript store => impure.
    """
    for node in ast.walk(expr):
        if isinstance(node, ast.Call):
            return False
        if isinstance(node, ast.Yield):
            return False
        if isinstance(node, ast.YieldFrom):
            return False
        if isinstance(node, ast.Await):
            return False
    return True


# ─────────────────────────────────────────────────────────────────────────────
# Dead Definition Detector (per block, instruction-level)
# ─────────────────────────────────────────────────────────────────────────────

def _find_dead_defs_in_block(block) -> list:
    """
    Simulate a forward pass through the block tracking which variables are live
    at each program point, then flag assignments to dead variables.

    Returns a list of (index, stmt, reason) tuples for dead statements.
    """
    dead = []
    # Start with what's live at the block exit
    live = set(block.live_out)

    # Walk backwards through statements
    for i in range(len(block.stmts) - 1, -1, -1):
        stmt = block.stmts[i]

        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            target = stmt.targets[0]
            if isinstance(target, ast.Name):
                var = target.id
                if var not in live and _is_pure(stmt.value):
                    dead.append((i, stmt, f"'{var}' defined but never used (pure dead definition)"))
                    # Don't add var to live — it's being eliminated
                    # But DO process RHS uses (they're still needed if we kept it)
                    # Since we're eliminating, just skip updating live with RHS
                    continue
                else:
                    # var IS live or RHS is impure — keep it
                    live.discard(var)
                    for n in ast.walk(stmt.value):
                        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
                            live.add(n.id)
            else:
                # Complex target (tuple unpack, subscript, attr) — keep
                _update_live_for_stmt(stmt, live)
        else:
            _update_live_for_stmt(stmt, live)

    return dead


def _update_live_for_stmt(stmt, live: set):
    """Update live set (backwards) for a retained statement."""
    import ast as _ast
    # Remove definitions
    for n in _ast.walk(stmt):
        if isinstance(n, _ast.Name) and isinstance(n.ctx, _ast.Store):
            live.discard(n.id)
    # Add uses
    for n in _ast.walk(stmt):
        if isinstance(n, _ast.Name) and isinstance(n.ctx, _ast.Load):
            live.add(n.id)


# ─────────────────────────────────────────────────────────────────────────────
# Main Eliminator
# ─────────────────────────────────────────────────────────────────────────────

class DeadCodeEliminator:

    def __init__(self):
        self.unreachable_blocks: list = []          # list of BasicBlock
        self.dead_definitions: list = []            # list of (block, index, stmt, reason)
        self.total_eliminated: int = 0

    def eliminate(self, all_blocks: list):
        """
        Run elimination pass over all blocks.
        Populates self.unreachable_blocks and self.dead_definitions.
        """
        self.unreachable_blocks = []
        self.dead_definitions = []

        for block in all_blocks:
            if not block.reach:
                self.unreachable_blocks.append(block)
                self.total_eliminated += len(block.stmts)
                # Mark all stmts as eliminated
                block.stmts = []
                continue

            # Reachable block — check for dead definitions
            dead = _find_dead_defs_in_block(block)
            if dead:
                # Remove in reverse order so indices stay valid
                for (idx, stmt, reason) in sorted(dead, reverse=True):
                    self.dead_definitions.append((block, idx, stmt, reason))
                    block.stmts.pop(idx)
                    self.total_eliminated += 1

        return self

    def report(self) -> str:
        lines = []
        lines.append("\n" + "=" * 72)
        lines.append("  DEAD CODE ELIMINATION REPORT")
        lines.append("=" * 72)

        lines.append(f"\n  Total dead instructions eliminated : {self.total_eliminated}")
        lines.append(f"  Unreachable blocks                : {len(self.unreachable_blocks)}")
        lines.append(f"  Dead definitions removed          : {len(self.dead_definitions)}")

        if self.unreachable_blocks:
            lines.append("\n  ── Unreachable Blocks ──────────────────────────────────────────")
            for b in self.unreachable_blocks:
                lines.append(f"    Block B{b.id}  →  entire block unreachable (no path from entry)")

        if self.dead_definitions:
            lines.append("\n  ── Dead Definitions ────────────────────────────────────────────")
            for (block, idx, stmt, reason) in self.dead_definitions:
                src = ast.unparse(stmt) if hasattr(ast, 'unparse') else str(stmt)
                lines.append(f"    Block B{block.id}  stmt[{idx}]  `{src}`  →  {reason}")

        lines.append("\n" + "=" * 72)
        return "\n".join(lines)
