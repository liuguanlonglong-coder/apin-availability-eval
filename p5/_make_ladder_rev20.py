"""Rebuild the per-run availability ladder audit at Rev.20 (评估时 flags)口径.

只读冻结文件（predictions.jsonl / _cells_*.json / p5_analysis_*.json），
输出 p5/_audit_ladder_rev20.json，并与旧 p5/_audit_ladder.json 对比。
"""
import json, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS = {
    "S1_run1": ("p5_census_flash_01", "_cells_s1_run1.json", "p5_analysis_flash_01.json"),
    "S1_rep2": ("p5_census_flash_rep2", "_cells_rep2.json", "p5_analysis_flash_rep2.json"),
    "S1_rep3": ("p5_census_flash_rep3", "_cells_rep3.json", "p5_analysis_flash_rep3.json"),
    "S1NT_1": ("p5_census_flash_nothink_01", "_cells_nothink1_v2.json", "p5_analysis_flash_nothink_01.json"),
    "S1NT_2": ("p5_census_flash_nothink_rep2", "_cells_nothink2_v2.json", "p5_analysis_flash_nothink_rep2.json"),
    "S2_run1": ("p5_census_qwen37plus_01", "_cells_qwen_run1.json", "p5_analysis_qwen37plus_01.json"),
    "S2_rep2": ("p5_census_qwen37plus_rep2", "_cells_qwen_run2.json", "p5_analysis_qwen37plus_rep2.json"),
    "S3_run1": ("p5_census_glm53flash_02", "_cells_glm_run1.json", "p5_analysis_glm53flash_02.json"),
    "S3_rep2": ("p5_census_glm53flash_rep2", "_cells_glm_run2.json", "p5_analysis_glm53flash_rep2.json"),
    "S3_rep3": ("p5_census_glm53flash_rep3", "_cells_glm_run3.json", "p5_analysis_glm53flash_rep3.json"),
}
ARMS = ("A_full_constraint", "B_no_constraint_aligned", "C_no_constraint_no_retry")


def exec_fail(flag):
    return bool(flag) and not str(flag).startswith("gen_rows_gt_gold")


def ladder(run_dir, cells_file, analysis_file):
    cells = json.load(open(os.path.join(ROOT, "p5", cells_file), encoding="utf-8"))
    flags = json.load(open(os.path.join(ROOT, "p5", analysis_file), encoding="utf-8")).get("flags") or {}
    cat = {}
    for line in open(os.path.join(ROOT, "runs_p5", run_dir, "predictions.jsonl"), encoding="utf-8"):
        p = json.loads(line)
        cat[(p["sample_id"], p["arm"])] = p.get("p2_category")
    n = len(cells)
    L1 = sum(1 for c in cells if cat.get((c["sid"], c["arm"])) != "parse_failed")
    U = sum(int(c["u"]) for c in cells)
    Up = sum(int(c["u"]) == 1 and not exec_fail(flags.get(f"{c['sid']}|{c['arm']}")) for c in cells)
    EX = sum(int(c["y"]) for c in cells)
    by_task = {}
    for c in cells:
        by_task.setdefault(c["sid"], {})[c["arm"]] = c
    anyU = anyUp = anyEXloss = 0
    for sid, arms in by_task.items():
        if any(int(a["u"]) == 0 for a in arms.values()):
            anyU += 1
        if any(int(a["u"]) == 1 and exec_fail(flags.get(f"{sid}|{a['arm']}")) or int(a["u"]) == 0 for a in arms.values()):
            anyUp += 1
        if any(int(a["y"]) == 0 for a in arms.values()):
            anyEXloss += 1
    pf = n - L1
    return {"n": n, "L0": n, "L1": L1, "U": U, "Up": Up, "EX": EX,
            "anyU": anyU, "anyUp": anyUp, "anyEXloss": anyEXloss, "pf": pf}


def main():
    new = {k: ladder(*v) for k, v in RUNS.items()}
    with open(os.path.join(ROOT, "p5", "_audit_ladder_rev20.json"), "w", encoding="utf-8") as f:
        json.dump(new, f, ensure_ascii=False, indent=1)
    old_path = os.path.join(ROOT, "p5", "_audit_ladder.json")
    old = json.load(open(old_path, encoding="utf-8")) if os.path.exists(old_path) else {}
    diffs = []
    for k, row in new.items():
        o = old.get(k, {})
        for fld, val in row.items():
            if o.get(fld) != val:
                diffs.append((k, fld, o.get(fld), val))
    print("rebuilt:", json.dumps(new, ensure_ascii=False))
    print("diffs vs old _audit_ladder.json:", len(diffs))
    for d in diffs:
        print("  ", d)


if __name__ == "__main__":
    main()
