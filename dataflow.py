"""
dataflow.py
-----------
Two dataflow analyses over a CFG:

1. ReachabilityAnalyzer  — forward BFS from entry; marks reachable blocks.
2. LivenessAnalyzer      — backward fixed-point iteration;
                           computes Use[B], Def[B], LiveIn[B], LiveOut[B].

Both analyses correctly handle:
  - Loop back-edges (cyclic CFG)
  - Exception-flow edges
"""

import ast
from collections import deque
from cfg_builder import BasicBlock


# ─────────────────────────────────────────────────────────────────────────────
# Helpers: extract variable names used / defined in a single statement
# ─────────────────────────────────────────────────────────────────────────────

def _names_used(node) -> set:
    """Return all Name nodes loaded (read) within an AST subtree."""
    used = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
            used.add(n.id)
    return used


def _names_defined(stmt) -> set:
    """Return variable names that are assigned (defined) by a statement."""
    defs = set()
    if isinstance(stmt, ast.Assign):
        for target in stmt.targets:
            for n in ast.walk(target):
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                    defs.add(n.id)
    elif isinstance(stmt, (ast.AugAssign, ast.AnnAssign)):
        target = stmt.target
        for n in ast.walk(target):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                defs.add(n.id)
    elif isinstance(stmt, (ast.For,)):
        # Loop variable is defined by the for statement
        for n in ast.walk(stmt.target):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                defs.add(n.id)
    elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        defs.add(stmt.name)
    elif isinstance(stmt, ast.Import):
        for alias in stmt.names:
            defs.add(alias.asname if alias.asname else alias.name.split('.')[0])
    elif isinstance(stmt, ast.ImportFrom):
        for alias in stmt.names:
            defs.add(alias.asname if alias.asname else alias.name)
    elif isinstance(stmt, ast.Global):
        defs.update(stmt.names)
    elif isinstance(stmt, ast.Nonlocal):
        defs.update(stmt.names)
    return defs


def _compute_use_def(block: BasicBlock):
    """
    Compute Use[B] and Def[B] for a block using a forward scan.
    Use[B] = variables used before being defined in B
    Def[B] = variables defined in B (possibly after use)
    """
    use, defs = set(), set()
    for stmt in block.stmts:
        # Variables used by this statement (RHS / condition)
        stmt_use = _names_used(stmt) - defs      # only count if not already defined in block
        # Remove names that are being defined (LHS) from the used set for Assign
        if isinstance(stmt, ast.Assign):
            lhs_names = set()
            for target in stmt.targets:
                for n in ast.walk(target):
                    if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                        lhs_names.add(n.id)
            # RHS is used before definition
            rhs_use = set()
            for n in ast.walk(stmt.value):
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
                    rhs_use.add(n.id)
            stmt_use = rhs_use - defs
        use |= stmt_use
        defs |= _names_defined(stmt)
    block.use = use
    block.defs = defs


# ─────────────────────────────────────────────────────────────────────────────
# 1. Reachability Analysis (Forward)
# ─────────────────────────────────────────────────────────────────────────────

class ReachabilityAnalyzer:
    """
    Forward BFS from the CFG entry block.
    Marks block.reach = True for all reachable blocks.
    Correctly handles back-edges (cycles) by using a visited set.
    """

    def analyze(self, entry: BasicBlock, all_blocks: list):
        # Reset
        for b in all_blocks:
            b.reach = False

        visited = set()
        queue = deque([entry])

        while queue:
            block = queue.popleft()
            if id(block) in visited:
                continue
            visited.add(id(block))
            block.reach = True
            for succ in block.successors:
                if id(succ) not in visited:
                    queue.append(succ)


# ─────────────────────────────────────────────────────────────────────────────
# 2. Liveness Analysis (Backward Fixed-Point)
# ─────────────────────────────────────────────────────────────────────────────

class LivenessAnalyzer:
    """
    Backward dataflow analysis using iterative fixed-point iteration.

    Equations:
        LiveOut[B] = ∪  LiveIn[S]   for all successors S of B
        LiveIn[B]  = Use[B] ∪ (LiveOut[B] − Def[B])

    Iterates in reverse post-order until no set changes (fixed point).
    Correctly converges in the presence of loop back-edges.
    """

    def analyze(self, all_blocks: list):
        # Step 1: compute Use and Def for every block
        for b in all_blocks:
            _compute_use_def(b)

        # Step 2: initialise LiveIn / LiveOut to empty sets
        for b in all_blocks:
            b.live_in = set()
            b.live_out = set()

        # Step 3: reverse post-order traversal (approximated by reversed list)
        order = list(reversed(all_blocks))

        # Step 4: iterate until convergence
        changed = True
        iterations = 0
        while changed:
            changed = False
            iterations += 1
            for b in order:
                # LiveOut[B] = union of LiveIn of all successors
                new_live_out = set()
                for succ in b.successors:
                    new_live_out |= succ.live_in

                # LiveIn[B] = Use[B] ∪ (LiveOut[B] − Def[B])
                new_live_in = b.use | (new_live_out - b.defs)

                if new_live_in != b.live_in or new_live_out != b.live_out:
                    b.live_in = new_live_in
                    b.live_out = new_live_out
                    changed = True

        return iterations   # useful for reporting convergence info
