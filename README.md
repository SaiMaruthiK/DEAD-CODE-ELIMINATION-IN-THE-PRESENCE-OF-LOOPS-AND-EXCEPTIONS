# Dead Code Elimination in the Presence of Loops and Exceptions

A Python-based static analysis tool that builds a Control Flow Graph (CFG),
performs iterative liveness analysis, and eliminates dead code — correctly
handling loop back-edges and exception-flow edges.

---

## Project Structure

```
dce_project/
├── cfg_builder.py   — AST → Basic Blocks + CFG edges
├── dataflow.py      — Reachability & Liveness analyses
├── eliminator.py    — Dead code identification & removal
├── main.py          — CLI controller + interactive shell
└── README.md
```

---

## Requirements

- Python 3.8 or higher (uses `ast.unparse`, available from 3.9+; gracefully degrades on 3.8)
- No external dependencies

---

## How to Run

### Interactive mode (enter code at the prompt)
```bash
python main.py
```

### Load the built-in sample demo
```bash
python main.py --sample
```

### Analyze a Python file
```bash
python main.py --file your_script.py
```

### Verbose mode (shows block contents)
```bash
python main.py --file your_script.py --verbose
```

---

## What It Detects and Eliminates

| Category | Example | Action |
|---|---|---|
| Unreachable block (after return/raise) | `return x` followed by more code | Entire block removed |
| Dead pure definition | `z = y + 1` where `z` is never read | Assignment removed |
| Dead loop variable | `for i in range(n)` where `i` unused | Flagged |
| Post-throw code | `raise ValueError()` followed by code | Block removed |
| Dead branch (constant condition) | `if False: ...` | Flagged |

---

## Sample Output

```
  CFG built  →  7 basic blocks
  Reachability done  →  5/7 blocks reachable
  Liveness fixed-point converged in 3 iteration(s)

+------+------------+--------+--------+-------+---------+---------+
|Block |Successors  |Reach   |Use     |Def    |LiveIn   |LiveOut  |
+------+------------+--------+--------+-------+---------+---------+
|B1    |B2          |YES     |{n}     |{x,y,z}|{n}      |{y}      |
|B2    |—           |YES     |{y}     |{}     |{y}      |{}       |
|B3    |—           |NO      |{}      |{dead} |{}       |{}       |
...

  DEAD CODE ELIMINATION REPORT
  Total dead instructions eliminated : 4
  Unreachable blocks                 : 2
  Dead definitions removed           : 2
    Block B1  stmt[0]  `x = 10`       →  'x' defined but never used
    Block B1  stmt[2]  `z = y + 1`    →  'z' defined but never used
```

---

## Algorithm

**Liveness fixed-point (backward dataflow):**
```
LiveOut[B] = ∪ LiveIn[S]  for all successors S
LiveIn[B]  = Use[B] ∪ (LiveOut[B] − Def[B])
Iterate until no set changes.
```

**Back-edge handling:** The worklist iterates in reverse post-order and
re-processes blocks when successor liveness changes, correctly propagating
liveness information backwards through loop back-edges.

**Exception-flow handling:** Every block inside a try scope has explicit
edges to all corresponding except handlers, ensuring handler blocks are
always marked reachable and liveness propagates through exception paths.
