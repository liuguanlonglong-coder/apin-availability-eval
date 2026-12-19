#!/usr/bin/env python3
"""F1 - reference implementation of the comparison procedure in Box 1.

Reads a task-by-arm table with one row per task and columns
    task_id, u_X, y_X, u_Y, y_Y
where u = 1 if the arm's output is available under the chosen gate and
y = 1 if that output is EXACT under the chosen comparator and gold convention
(y must be blank or 0 when u = 0).  Emits the four cells c, d, e, z,
u_X, u_Y, S_X, S_Y, Delta_obs, the worst-case interval I(T), the three-state
decision and the six-field reporting card.

No model is called and no file is modified.  Standard library only.

Example:
    python protocol_card.py --csv cells.csv --gate U --retry-budget 3 \
        --comparator perm6 --gold-convention round-in-gold
"""
import argparse
import csv
import json
import sys

FIELDS = ("task_id", "u_X", "y_X", "u_Y", "y_Y")


def _bit(v, name, row):
    v = (v or "").strip()
    if v == "":
        return None
    if v not in ("0", "1"):
        raise ValueError("%s must be 0 or 1 (got %r in row %r)" % (name, v, row))
    return int(v)


def load_rows(path):
    rows = []
    seen = set()
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        missing = [f for f in FIELDS if f not in (reader.fieldnames or [])]
        if missing:
            raise ValueError("missing columns: %s" % ", ".join(missing))
        for i, raw in enumerate(reader, start=2):
            row = {k: (raw.get(k) or "").strip() for k in FIELDS}
            tid = row["task_id"]
            if not tid:
                raise ValueError("empty task_id at line %d" % i)
            if tid in seen:
                raise ValueError("duplicate task_id %r at line %d" % (tid, i))
            seen.add(tid)
            ux = _bit(row["u_X"], "u_X", row)
            uy = _bit(row["u_Y"], "u_Y", row)
            yx = _bit(row["y_X"], "y_X", row)
            yy = _bit(row["y_Y"], "y_Y", row)
            if ux is None or uy is None:
                raise ValueError("u_X and u_Y are required (line %d)" % i)
            if ux == 0 and yx not in (None, 0):
                raise ValueError("y_X must be blank or 0 when u_X = 0 (line %d)" % i)
            if uy == 0 and yy not in (None, 0):
                raise ValueError("y_Y must be blank or 0 when u_Y = 0 (line %d)" % i)
            if ux == 1 and yx is None:
                raise ValueError("y_X is required when u_X = 1 (line %d)" % i)
            if uy == 1 and yy is None:
                raise ValueError("y_Y is required when u_Y = 1 (line %d)" % i)
            rows.append((tid, ux, yx or 0, uy, yy or 0))
    if not rows:
        raise ValueError("no data rows")
    return rows


def analyse(rows):
    c = d = e = z = 0
    sx = sy = 0
    for _tid, ux, yx, uy, yy in rows:
        if ux and uy:
            c += 1
        elif ux and not uy:
            d += 1
        elif uy and not ux:
            e += 1
        else:
            z += 1
        if ux:
            sx += yx
        if uy:
            sy += yy
    n = len(rows)
    u_x = c + d
    u_y = c + e
    assert u_x == c + d and u_y == c + e and c + d + e + z == n
    assert d + z == n - u_y and e + z == n - u_x
    delta = sx - sy
    lo = delta - (d + z)
    hi = delta + (e + z)
    assert lo <= hi
    if lo == hi:
        decision = "POINT0" if lo == 0 else ("POINT+" if lo > 0 else "POINT-")
    elif lo > 0:
        decision = "DIR+"
    elif hi < 0:
        decision = "DIR-"
    else:
        decision = "UNDET"
    # rho: one-sided availability-reclassification radius (Proposition 5)
    rho = None
    if decision in ("DIR+", "POINT+"):
        delta_end = lo
        pool = sum(1 for _t, ux, yx, _uy, _yy in rows if ux and yx)
        rho = delta_end if pool >= delta_end else None
    elif decision in ("DIR-", "POINT-"):
        delta_end = -hi
        pool = sum(1 for _t, _ux, _yx, uy, yy in rows if uy and yy)
        rho = delta_end if pool >= delta_end else None
    return {
        "n": n,
        "cells": {"c": c, "d": d, "e": e, "z": z},
        "u_X": u_x,
        "u_Y": u_y,
        "S_X": sx,
        "S_Y": sy,
        "Delta_obs": delta,
        "I_T": [lo, hi],
        "W": hi - lo,
        "decision": decision,
        "rho": rho,
        "pool": pool if rho is not None else None,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Comparison procedure (Box 1) reference implementation")
    ap.add_argument("--csv", required=True, help="task-by-arm table (task_id,u_X,y_X,u_Y,y_Y)")
    ap.add_argument("--gate", required=True, help="availability gate: U, U' or U''")
    ap.add_argument("--retry-budget", required=True, help="retries allowed at the model-call layer")
    ap.add_argument("--comparator", required=True, help="result comparator, e.g. perm6")
    ap.add_argument("--gold-convention", required=True, help="gold convention, e.g. round-in-gold")
    ap.add_argument("--json", help="optional path to write the JSON result")
    args = ap.parse_args(argv)

    try:
        rows = load_rows(args.csv)
    except (OSError, ValueError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    out = analyse(rows)
    out["card"] = {
        "n": out["n"],
        "Delta_obs": out["Delta_obs"],
        "U_X": out["u_X"],
        "U_Y": out["u_Y"],
        "retry_budget": args.retry_budget,
        "comparator": args.comparator,
        "gate": args.gate,
        "gold_convention": args.gold_convention,
    }
    text = json.dumps(out, ensure_ascii=False, indent=2)
    if args.json:
        with open(args.json, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
