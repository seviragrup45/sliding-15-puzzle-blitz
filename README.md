[![make.fun](https://make.fun/badge/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012.svg)](https://make.fun/bounty/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012)
[![rank](https://make.fun/badge/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012/seviragrup45/sliding-15-puzzle-blitz/rank.svg)](https://make.fun/bounty/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012/leaderboard)
[![reward](https://make.fun/badge/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012/seviragrup45/sliding-15-puzzle-blitz/reward.svg)](https://make.fun/bounty/u-bryanphan-sliding-15-puzzle-blitz-fastest-solver-15911012)

# sliding-15-puzzle-blitz

Entry for **Sliding 15-Puzzle Blitz: Fastest Solver** (`seviragrup45/sliding-15-puzzle-blitz`).

## Approach

Exact IDA* solver taking the maximum of five admissible 6-6-3 additive pattern-database heuristics (rectangular `6r` + transpose, cross `6x` + transpose, and upper-triangular `6t` with anti-diagonal symmetry), stored in `table.txt` as base64-encoded LZMA2/zlib delta tables using 12-nibble byte-aligned rows and 2x self-symmetry folding. Search uses lazy heuristic evaluation (Manhattan -> incremental `6r` -> incremental `6rT` -> `6x` -> `6xT` -> `6t`), no-reverse-move pruning, root parity tightening, and Manhattan-descending move ordering. Pure Python standard library.

## How to Run

```bash
python3 -P -s main.py [input_dir] [output_dir]
```

Defaults are `/input` and `/output`. Reads the single `<id>.in` file from `input_dir` and writes `<id>.out` to `output_dir`, one minimum slide count per board.
