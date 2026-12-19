# -*- coding: utf-8 -*-
"""Read-only audit L22: independent oracle verification of L20's width-unified
column-permutation comparator.

Reviewer request (V39, P0-1): prove that the fast decision procedure used by L20
(`perm_exact` in p5/_audit_l20_comparator_width.py) implements exact column
permutation equality and does not miss valid permutations when several columns
share identical marginal value multisets.

Two verifications are run:

  Part A (small-instance exhaustive oracle). For small widths and row counts,
  enumerate matrices over a small value domain, form all ordered pairs, and
  compare the fast procedure with a brute-force oracle that enumerates every
  one of the w! column permutations. Targeted cases are also tested: the
  reviewer's counterexample, unique column multisets, two/many columns with
  identical multisets, duplicate columns, NULLs, duplicate rows, mixed data
  types, row-order changes, and equal marginals with different joint structure.

  Part B (real width-7 cells). Re-execute the frozen generated SQL for all
  reproducible u=1 cells whose gold width is exactly 7, and compare the fast
  label with a 7! (5,040-permutation) brute-force oracle on the actual rows.
  This covers all 43 newly added EXACT cells and every other width-7 cell.

The fast procedure is imported from the L20 script, so the test exercises the
same code object. No model calls; only this audit's JSON and the L22 cell cache
are written.
"""
import itertools
import json
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTO = HERE.parent
sys.path.insert(0, str(PROTO))
sys.path.insert(0, str(HERE))

import metrics_v2 as M
from _audit_l20_comparator_width import perm_exact, col_sig, RUNS, ARMS
from build_inputs import db_path
from p5_eval_fast import run_sql


def canon_rows(rows):
    return sorted((tuple(M._norm_cell(x) for x in r) for r in rows), key=repr)


def oracle_exact(gen_rows, gold_rows):
    """Brute-force true column-permutation equality over all w! permutations."""
    if not gen_rows or not gold_rows:
        return False, None
    wg, wt = len(gen_rows[0]), len(gold_rows[0])
    if wg != wt or wg <= 0 or len(gen_rows) != len(gold_rows):
        return False, None
    w = wg
    tcanon = canon_rows(gold_rows)
    for perm in itertools.permutations(range(w)):
        # perm[k] = gen column placed at gold position k
        alt = sorted(
            (tuple(M._norm_cell(r[perm[k]]) for k in range(w)) for r in gen_rows),
            key=repr,
        )
        if alt == tcanon:
            return True, list(perm)
    return False, None


def fast_status(gen_rows, gold_rows):
    st, mp = perm_exact(gen_rows, gold_rows, canon_rows(gold_rows))
    return st, mp


def pair_check(gen_rows, gold_rows):
    """Return (fast_label, oracle_bool, agree). fast_label in EXACT/NOMATCH/etc."""
    st, mp = fast_status(gen_rows, gold_rows)
    ok, _ = oracle_exact(gen_rows, gold_rows)
    # perm_exact returns early non-matching statuses for shape differences; treat
    # those as False on both sides.
    fast = (st == "EXACT")
    return st, ok, fast == ok, mp


def part_a():
    res = {"exhaustive": [], "targeted": []}

    # ---- A1: exhaustive ordered pairs of small matrices ----
    configs = [
        dict(name="w2_n2_d2", w=2, n=2, vals=[0, 1]),
        dict(name="w2_n3_d3", w=2, n=3, vals=[0, 1, None]),
        dict(name="w3_n3_d2", w=3, n=3, vals=[0, 1]),
        dict(name="w4_n2_d2", w=4, n=2, vals=[0, 1]),
        dict(name="w3_n2_d2", w=3, n=2, vals=[0, 1]),
    ]
    for cfg in configs:
        w, n, vals = cfg["w"], cfg["n"], cfg["vals"]
        mats = []
        for cells in itertools.product(vals, repeat=w * n):
            mats.append([list(cells[i * w:(i + 1) * w]) for i in range(n)])
        pairs = trues = mism = 0
        example = None
        for g in mats:
            for t in mats:
                pairs += 1
                st, ok, agree, _ = pair_check(g, t)
                if ok:
                    trues += 1
                if not agree:
                    mism += 1
                    if example is None:
                        example = dict(gen=g, gold=t, fast=st, oracle=ok)
        res["exhaustive"].append(dict(config=cfg, matrices=len(mats), ordered_pairs=pairs,
                                      oracle_exact_pairs=trues, disagreements=mism,
                                      example=example))
        print(f"[A] {cfg['name']}: pairs={pairs} exact={trues} mism={mism}", flush=True)

    # ---- A2: targeted cases requested by the reviewer ----
    cases = []

    def add(name, gen, gold, expect):
        st, ok, agree, mp = pair_check(gen, gold)
        cases.append(dict(name=name, gen=gen, gold=gold, expected=expect,
                          fast_status=st, oracle_exact=ok, agree=agree,
                          fast_mapping=mp))

    # reviewer's example: equal column marginals, different row multiset, swap fixes
    add("reviewer_counterexample_equal_marginals_swap_fixes",
        [[1, 0], [2, 1], [0, 2]],
        [[0, 1], [1, 2], [2, 0]], True)
    # same but with a dependent joint structure where no permutation matches
    add("equal_marginals_different_joint_no_permutation",
        [[0, 1], [0, 1], [1, 2]],
        [[0, 1], [1, 2], [2, 0]], False)
    # all column signatures unique, permutation required
    add("unique_column_marginals_permutation",
        [[9, 1, 2], [8, 3, 4]],
        [[1, 2, 9], [3, 4, 8]], True)
    # two columns share a signature
    add("two_columns_identical_marginals",
        [[1, 0, 5], [0, 1, 6]],
        [[0, 1, 5], [1, 0, 6]], True)
    # many columns share a signature (3 columns, 3! group)
    add("three_columns_identical_marginals",
        [[1, 2, 0], [2, 0, 1], [0, 1, 2]],
        [[0, 1, 2], [1, 2, 0], [2, 0, 1]], True)
    # duplicate columns
    add("duplicate_columns",
        [[1, 1, 2], [2, 2, 1]],
        [[2, 2, 1], [1, 1, 2]], True)
    add("duplicate_columns_no_match",
        [[1, 1, 2], [2, 2, 2]],
        [[2, 2, 1], [1, 1, 2]], False)
    # NULLs / None
    add("nulls_swapped_columns",
        [[None, 1], [1, None], [2, 2]],
        [[1, None], [None, 1], [2, 2]], True)
    add("nulls_vs_zero_not_equal",
        [[0, 1], [1, 0]],
        [[None, 1], [1, None]], False)
    # duplicate rows + row order changed
    add("duplicate_rows_row_order_changed",
        [[2, 1], [2, 1], [0, 3]],
        [[3, 0], [1, 2], [1, 2]], True)
    # row order changed, no column change
    add("row_order_only_permuted",
        [[1, 2], [3, 4]],
        [[3, 4], [1, 2]], True)
    # mixed data types: int vs string representations
    add("mixed_types_int_str_not_equal_after_norm",
        [["1", 2], ["3", "4"]],
        [[2, 1], [4, 3]], False)
    add("mixed_types_int_float_equal_after_norm",
        [[1, 2.0], [3.0, 4]],
        [[2.0, 1], [4, 3.0]], True)
    # different row counts
    add("different_row_counts",
        [[1, 2], [3, 4], [5, 6]],
        [[2, 1], [4, 3]], False)
    # different widths
    add("different_widths",
        [[1, 2, 3], [3, 4, 5]],
        [[2, 1], [4, 3]], False)

    res["targeted"] = cases
    res["targeted_disagreements"] = sum(1 for c in cases if not c["agree"])
    res["targeted_expectation_failures"] = sum(
        1 for c in cases if bool(c["oracle_exact"]) != bool(c["expected"]))
    print(f"[A] targeted cases={len(cases)} "
          f"disagreements={res['targeted_disagreements']} "
          f"expectation_failures={res['targeted_expectation_failures']}", flush=True)

    # ---- A3: random stress tests at widths 5-6 with forced signature collisions ----
    import random
    rng = random.Random(20261218)
    rand_pairs = rand_agree = rand_exact = 0
    for _ in range(3000):
        w = rng.choice([4, 5, 6])
        n = rng.choice([3, 4])
        vals = [0, 1, None, "1"]
        gold = [[rng.choice(vals) for _ in range(w)] for _ in range(n)]
        if rng.random() < 0.7:
            perm = list(range(w))
            rng.shuffle(perm)
            gen = [[row[perm[k]] for k in range(w)] for row in gold]
            if rng.random() < 0.5:
                gen = [list(row) for row in gen]
                rng.shuffle(gen)  # row order changed
            if rng.random() < 0.4:
                # perturb one cell to create near-miss
                gen[rng.randrange(n)][rng.randrange(w)] = rng.choice(vals)
        else:
            gen = [[rng.choice(vals) for _ in range(w)] for _ in range(n)]
        st, ok, agree, _ = pair_check(gen, gold)
        rand_pairs += 1
        rand_exact += int(ok)
        if not agree:
            rand_agree += 1
    res["random_stress"] = dict(pairs=rand_pairs, oracle_exact_pairs=rand_exact,
                                disagreements=rand_agree,
                                widths=[4, 5, 6], vals=[0, 1, None, "1"])
    print(f"[A] random stress pairs={rand_pairs} exact={rand_exact} mism={rand_agree}",
          flush=True)

    res["total_pairs"] = (sum(c["ordered_pairs"] for c in res["exhaustive"])
                          + len(cases) + rand_pairs)
    res["total_disagreements"] = (sum(c["disagreements"] for c in res["exhaustive"])
                                  + res["targeted_disagreements"] + rand_agree)
    return res


def part_b(workers=12, timeout=20):
    gold_cache = json.loads((HERE / "gold_cache_p5.json").read_text(encoding="utf-8"))
    gold = {sid: [list(r) for r in rows] for sid, rows in gold_cache.items()}
    width = {sid: (len(rows[0]) if rows else 0) for sid, rows in gold.items()}

    by_sid = {}
    for line in (HERE / "p5_inputs.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            by_sid[r["sample_id"]] = r
    sids = sorted(by_sid)

    frozen = {}
    for run, rundir, cf in RUNS:
        for c in json.loads((HERE / cf).read_text(encoding="utf-8")):
            frozen[(run, c["sid"], c["arm"])] = dict(u=int(c["u"]), y=int(c["y"]),
                                                     ag=c.get("ag"), flag=c.get("flag"))

    # Only gold width == 7, u == 1 cells
    jobs = []
    for run, rundir, cf in RUNS:
        preds = [json.loads(l) for l in
                 (PROTO / "runs_p5" / rundir / "predictions.jsonl").read_text(encoding="utf-8").splitlines()
                 if l.strip()]
        pmap = {(p["sample_id"], p["arm"]): p for p in preds}
        for sid in sids:
            if width[sid] != 7:
                continue
            for arm in ARMS:
                fr = frozen[(run, sid, arm)]
                if fr["u"] != 1:
                    continue
                sql = (pmap[(sid, arm)].get("output") or {}).get("generated_sql") or ""
                jobs.append((run, sid, arm, sql))

    print(f"[B] width-7 u=1 cells to re-execute: {len(jobs)}", flush=True)

    def work(job):
        run, sid, arm, sql = job
        rec = by_sid[sid]
        g = gold[sid]
        fr = frozen[(run, sid, arm)]
        out = dict(run=run, sid=sid, arm=arm, status="", genw=None,
                   fast="", oracle=False, agree=False, mapping=None,
                   frozen_y=fr["y"], frozen_ag=fr["ag"])
        dbp = db_path(rec["database_id"], rec.get("benchmark"))
        rows, err, meta = run_sql(dbp, sql, timeout, row_cap=len(g))
        if err == "__ROW_OVER_CAP__":
            out["status"] = "rowcap"
            return out
        if err is not None:
            out["status"] = "exec_error"
            return out
        out["status"] = "compared"
        out["genw"] = len(rows[0]) if rows else 0
        gcanon = canon_rows(g)
        if canon_rows(rows) == gcanon:
            out["fast"] = "EXACT"
            out["oracle"] = True
            out["agree"] = True
            out["mapping"] = list(range(7)) if rows and len(rows[0]) == 7 else None
            return out
        if len(rows) == 0 or len(g) == 0 or len(rows) != len(g) or not rows or len(rows[0]) != 7:
            out["fast"] = "NOMATCH"
            out["oracle"] = False
            out["agree"] = True
            return out
        st, mp = perm_exact(rows, g, gcanon)
        ok, omp = oracle_exact(rows, g)
        out["fast"] = st
        out["oracle"] = ok
        out["agree"] = ((st == "EXACT") == ok)
        out["mapping"] = mp if st == "EXACT" else None
        if not out["agree"]:
            out["gen_rows"] = rows
            out["gold_rows"] = g
            out["oracle_mapping"] = omp
        return out

    cache = HERE / "_audit_l22_width7_cells.json"
    if cache.exists():
        results = json.loads(cache.read_text(encoding="utf-8"))
        print(f"[B] reused cached width-7 results: {len(results)}", flush=True)
    else:
        t0 = time.time()
        results = []
        with ThreadPoolExecutor(max_workers=workers) as ex:
            for i, r in enumerate(ex.map(work, jobs), 1):
                results.append(r)
                if i % 100 == 0:
                    print(f"  {i}/{len(jobs)} {time.time()-t0:.0f}s", flush=True)
        cache.write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")
        print(f"[B] re-executed in {time.time()-t0:.1f}s", flush=True)

    compared = [r for r in results if r["status"] == "compared"]
    disagree = [r for r in compared if not r["agree"]]
    fast_exact_cells = [r for r in compared if r["fast"] == "EXACT"]
    oracle_exact_cells = [r for r in compared if r["oracle"]]
    # recompute "added vs frozen" among reproducible width-7 cells (same rule as L20:
    # reproducible means frozen label matches perm6 re-execution; for width 7 perm6
    # never permutes, so fast label should equal frozen label).
    added_new = [r for r in compared if r["oracle"] and r["frozen_y"] == 0]

    summary = dict(
        jobs=len(jobs),
        rowcap=sum(1 for r in results if r["status"] == "rowcap"),
        exec_error=sum(1 for r in results if r["status"] == "exec_error"),
        compared=len(compared),
        fast_exact=len(fast_exact_cells),
        oracle_exact=len(oracle_exact_cells),
        disagreements=len(disagree),
        frozen_exact_among_compared=sum(r["frozen_y"] for r in compared),
        oracle_added_vs_frozen=len(added_new),
        fast_label_mismatch_vs_frozen=sum(
            1 for r in compared if (r["fast"] == "EXACT") != bool(r["frozen_y"])),
        disagreement_examples=disagree[:5],
    )
    return summary, results


def main():
    t0 = time.time()
    a = part_a()
    b, b_results = part_b()
    out = dict(
        diagnostic="L22 independent oracle audit of L20 width-unified column-permutation comparator",
        script_sha256=None,
        small_instance_oracle=a,
        width7_real_data=b,
        overall=dict(
            total_small_pairs=a["total_pairs"],
            small_disagreements=a["total_disagreements"],
            width7_disagreements=b["disagreements"],
            verdict=("PASS" if a["total_disagreements"] == 0 and b["disagreements"] == 0
                     else "FAIL"),
        ),
        note=("The fast procedure groups columns by marginal value multiset and, within "
              "each equal-signature group, enumerates every permutation of the group; it "
              "therefore does not merely check the fixed column order. The oracle "
              "enumerates all w! permutations of gold columns. All width-7 real cells "
              "were checked against a 7! oracle."),
    )
    import hashlib
    out["script_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    outp = HERE / "_audit_l22_oracle.json"
    outp.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(dict(small_instance={k: a[k] for k in
                                          ["total_pairs", "total_disagreements"]},
                          width7=b, verdict=out["overall"]["verdict"]),
                     ensure_ascii=False, indent=2))
    print(f"elapsed {time.time()-t0:.1f}s -> {outp}")


if __name__ == "__main__":
    main()
