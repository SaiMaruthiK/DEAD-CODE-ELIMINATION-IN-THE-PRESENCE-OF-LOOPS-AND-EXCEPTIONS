"""
cfg_builder.py
--------------
Parses a Python source string into a Control Flow Graph (CFG).
Each node is a BasicBlock containing a list of AST statements.
Edges model:
  - Sequential flow
  - Conditional branches (if/elif/else)
  - Loop back-edges (for / while)
  - Exception-flow edges (try/except/finally)
  - return / raise / break / continue jumps
"""

import ast
from collections import defaultdict


class BasicBlock:
    _id_counter = 0

    def __init__(self):
        BasicBlock._id_counter += 1
        self.id = BasicBlock._id_counter
        self.stmts: list = []               # AST statement nodes
        self.successors: list = []          # outgoing BasicBlock edges
        self.predecessors: list = []        # incoming BasicBlock edges
        self.is_exception_handler: bool = False
        # Dataflow sets (populated later)
        self.reach: bool = False
        self.live_in: set = set()
        self.live_out: set = set()
        self.use: set = set()
        self.defs: set = set()

    def add_successor(self, block: "BasicBlock"):
        if block not in self.successors:
            self.successors.append(block)
        if self not in block.predecessors:
            block.predecessors.append(self)

    def __repr__(self):
        return f"B{self.id}(stmts={len(self.stmts)})"


class CFGBuilder(ast.NodeVisitor):
    def __init__(self):
        self.entry: BasicBlock = None
        self.all_blocks: list = []
        self._current: BasicBlock = None
        self._loop_exit_stack: list = []    # stack of (loop_header, loop_exit) blocks
        self._break_targets: list = []
        self._continue_targets: list = []

    # ── helpers ──────────────────────────────────────────────────────────────

    def _new_block(self) -> BasicBlock:
        b = BasicBlock()
        self.all_blocks.append(b)
        return b

    def _seal(self, block: BasicBlock) -> BasicBlock:
        """Finish current block, start a new one connected by fall-through."""
        nxt = self._new_block()
        block.add_successor(nxt)
        self._current = nxt
        return nxt

    def _emit(self, stmt):
        self._current.stmts.append(stmt)

    # ── public API ───────────────────────────────────────────────────────────

    def build(self, source: str) -> BasicBlock:
        BasicBlock._id_counter = 0
        tree = ast.parse(source)
        self.entry = self._new_block()
        self._current = self.entry
        self._process_stmts(tree.body)
        return self.entry

    # ── statement processing ─────────────────────────────────────────────────

    def _process_stmts(self, stmts):
        for stmt in stmts:
            self._process_stmt(stmt)

    def _process_stmt(self, stmt):
        if isinstance(stmt, (ast.If,)):
            self._handle_if(stmt)
        elif isinstance(stmt, ast.While):
            self._handle_while(stmt)
        elif isinstance(stmt, ast.For):
            self._handle_for(stmt)
        elif isinstance(stmt, ast.Try):
            self._handle_try(stmt)
        elif isinstance(stmt, (ast.Return, ast.Raise)):
            self._emit(stmt)
            # code after return/raise is unreachable — start disconnected block
            dead = self._new_block()
            self._current = dead          # disconnected (no predecessor edge)
        elif isinstance(stmt, ast.Break):
            self._emit(stmt)
            if self._break_targets:
                self._current.add_successor(self._break_targets[-1])
            dead = self._new_block()
            self._current = dead
        elif isinstance(stmt, ast.Continue):
            self._emit(stmt)
            if self._continue_targets:
                self._current.add_successor(self._continue_targets[-1])
            dead = self._new_block()
            self._current = dead
        else:
            self._emit(stmt)

    # ── if / elif / else ─────────────────────────────────────────────────────

    def _handle_if(self, stmt: ast.If):
        self._emit(stmt)          # condition lives in current block header
        header = self._current

        # True branch
        true_block = self._new_block()
        header.add_successor(true_block)
        self._current = true_block
        self._process_stmts(stmt.body)
        true_exit = self._current

        # False / elif branch
        false_block = self._new_block()
        header.add_successor(false_block)
        self._current = false_block
        if stmt.orelse:
            self._process_stmts(stmt.orelse)
        false_exit = self._current

        # Merge block
        merge = self._new_block()
        true_exit.add_successor(merge)
        false_exit.add_successor(merge)
        self._current = merge

    # ── while loop ───────────────────────────────────────────────────────────

    def _handle_while(self, stmt: ast.While):
        # Loop header (condition check)
        header = self._new_block()
        self._current.add_successor(header)
        self._current = header
        self._emit(stmt)          # condition node

        # Loop exit block
        loop_exit = self._new_block()

        self._break_targets.append(loop_exit)
        self._continue_targets.append(header)

        # Loop body
        body_block = self._new_block()
        header.add_successor(body_block)
        self._current = body_block
        self._process_stmts(stmt.body)
        # Back-edge
        self._current.add_successor(header)

        # else clause
        if stmt.orelse:
            else_block = self._new_block()
            header.add_successor(else_block)
            self._current = else_block
            self._process_stmts(stmt.orelse)
            self._current.add_successor(loop_exit)
        else:
            header.add_successor(loop_exit)

        self._break_targets.pop()
        self._continue_targets.pop()
        self._current = loop_exit

    # ── for loop ─────────────────────────────────────────────────────────────

    def _handle_for(self, stmt: ast.For):
        # Header block holds the iterator + condition
        header = self._new_block()
        self._current.add_successor(header)
        self._current = header
        self._emit(stmt)

        loop_exit = self._new_block()
        self._break_targets.append(loop_exit)
        self._continue_targets.append(header)

        body_block = self._new_block()
        header.add_successor(body_block)
        self._current = body_block
        self._process_stmts(stmt.body)
        # Back-edge from body exit to header
        self._current.add_successor(header)

        if stmt.orelse:
            else_block = self._new_block()
            header.add_successor(else_block)
            self._current = else_block
            self._process_stmts(stmt.orelse)
            self._current.add_successor(loop_exit)
        else:
            header.add_successor(loop_exit)

        self._break_targets.pop()
        self._continue_targets.pop()
        self._current = loop_exit

    # ── try / except / finally ───────────────────────────────────────────────

    def _handle_try(self, stmt: ast.Try):
        # Handler blocks (created first so try-body blocks can reference them)
        handler_blocks = []
        for handler in stmt.handlers:
            hb = self._new_block()
            hb.is_exception_handler = True
            handler_blocks.append(hb)

        finally_block = self._new_block() if stmt.finalbody else None
        merge_block = self._new_block()

        # Try body — every block inside gets exception-flow edges to all handlers
        try_entry = self._new_block()
        self._current.add_successor(try_entry)
        self._current = try_entry
        self._process_stmts(stmt.body)
        try_exit = self._current

        # Exception-flow edges from every block in try scope to each handler
        try_blocks = self._collect_blocks_since(try_entry)
        for tb in try_blocks:
            for hb in handler_blocks:
                tb.add_successor(hb)

        # Normal fall-through from try body
        if finally_block:
            try_exit.add_successor(finally_block)
        else:
            try_exit.add_successor(merge_block)

        # Process each handler
        for i, handler in enumerate(stmt.handlers):
            hb = handler_blocks[i]
            self._current = hb
            self._process_stmts(handler.body)
            if finally_block:
                self._current.add_successor(finally_block)
            else:
                self._current.add_successor(merge_block)

        # Finally block
        if finally_block:
            self._current = finally_block
            self._process_stmts(stmt.finalbody)
            self._current.add_successor(merge_block)

        # Else clause (runs if no exception)
        if stmt.orelse:
            else_b = self._new_block()
            try_exit.add_successor(else_b)
            self._current = else_b
            self._process_stmts(stmt.orelse)
            self._current.add_successor(merge_block)

        self._current = merge_block

    def _collect_blocks_since(self, start: BasicBlock) -> list:
        """BFS from start to _current through successors, collecting visited blocks."""
        visited, queue = [], [start]
        seen = set()
        while queue:
            b = queue.pop(0)
            if id(b) in seen:
                continue
            seen.add(id(b))
            visited.append(b)
            for s in b.successors:
                if id(s) not in seen:
                    queue.append(s)
        return visited


def build_cfg(source: str):
    builder = CFGBuilder()
    entry = builder.build(source)
    return entry, builder.all_blocks
