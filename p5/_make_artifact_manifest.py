"""Build a read-only SHA-256 manifest of frozen inputs, per-run files, and audit scripts.

输出 p5/artifact_manifest.json；不修改任何文件，仅计算哈希。
"""
import hashlib, json, os, glob

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MAIN_RUNS = {
    "S1_run1": ("p5_census_flash_01", "p5_analysis_flash_01.json", "_cells_s1_run1.json"),
    "S1_rep2": ("p5_census_flash_rep2", "p5_analysis_flash_rep2.json", "_cells_rep2.json"),
    "S1_rep3": ("p5_census_flash_rep3", "p5_analysis_flash_rep3.json", "_cells_rep3.json"),
    "S1NT_1": ("p5_census_flash_nothink_01", "p5_analysis_flash_nothink_01.json", "_cells_nothink1_v2.json"),
    "S1NT_2": ("p5_census_flash_nothink_rep2", "p5_analysis_flash_nothink_rep2.json", "_cells_nothink2_v2.json"),
    "S2_run1": ("p5_census_qwen37plus_01", "p5_analysis_qwen37plus_01.json", "_cells_qwen_run1.json"),
    "S2_rep2": ("p5_census_qwen37plus_rep2", "p5_analysis_qwen37plus_rep2.json", "_cells_qwen_run2.json"),
    "S3_run1": ("p5_census_glm53flash_02", "p5_analysis_glm53flash_02.json", "_cells_glm_run1.json"),
    "S3_rep2": ("p5_census_glm53flash_rep2", "p5_analysis_glm53flash_rep2.json", "_cells_glm_run2.json"),
    "S3_rep3": ("p5_census_glm53flash_rep3", "p5_analysis_glm53flash_rep3.json", "_cells_glm_run3.json"),
}
EXTRA_RUNS = ["e2_baseline_01", "e2_forced_answer_01", "e2_forced_answer_02",
              "e5_precision_hint_01", "e5_precision_hint_02", "e5_control_hint_01"]

CORE = [
    "p5/p5_inputs.jsonl", "p2/p2_config.json", "p5/gold_cache_p5.json",
    "p5/e5_inputs_near_miss31.jsonl", "p5/p5_frame_manifest.json",
    "p5/_audit_review_fixes.json", "p5/_audit_ladder_rev20.json",
]
SCRIPTS = [
    "metrics_v2.py", "p5/p5_eval_fast.py", "p5/_probe_radius.py",
    "p5/_probe_radius_real.py", "p5/_probe_radius_verify.py",
    "p5/_probe_comparator_clean.py", "p5/_probe_noretry.py",
    "p5/_probe_oracle_fast.py", "p5/_audit_l14_16.py",
    "p5/_audit_review_fixes.py", "p5/_make_ladder_rev20.py",
    "p5/_make_gold_audit_worksheet.py", "p5/_make_artifact_manifest.py",
    "p5/_probe_radius_independent.py", "p5/_audit_truncation_comparator.py",
    "p5/_audit_round_identity.py", "p5/_audit_l13_stratified.py",
]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def entry(rel):
    p = os.path.join(ROOT, rel)
    if not os.path.exists(p):
        return {"path": rel, "exists": False}
    return {"path": rel, "exists": True, "bytes": os.path.getsize(p), "sha256": sha256(p)}


def main():
    out = {"core": [], "runs": {}, "extra_runs": {}, "scripts": [], "exec_rows_cap": {}}
    for rel in CORE:
        out["core"].append(entry(rel))
    for name, (run_dir, analysis, cells) in MAIN_RUNS.items():
        items = []
        for rel in [f"runs_p5/{run_dir}/run_manifest.json", f"runs_p5/{run_dir}/predictions.jsonl",
                    f"runs_p5/{run_dir}/run_log.jsonl", f"runs_p5/{run_dir}/run_summary.json",
                    f"p5/{analysis}", f"p5/{cells}"]:
            items.append(entry(rel))
        out["runs"][name] = items
        # exec row-cap check
        capped = 0
        total = 0
        for fn in glob.glob(os.path.join(ROOT, f"runs_p5/{run_dir}/exec", "*.json")):
            total += 1
            try:
                d = json.load(open(fn, encoding="utf-8"))
            except Exception:
                continue
            rows = d.get("rows")
            nr = d.get("n_rows")
            if isinstance(rows, list) and isinstance(nr, int) and nr > len(rows):
                capped += 1
        out["exec_rows_cap"][name] = {"exec_files": total, "rows_truncated": capped}
    for run_dir in EXTRA_RUNS:
        items = []
        for rel in [f"runs_p5/{run_dir}/run_manifest.json", f"runs_p5/{run_dir}/predictions.jsonl",
                    f"runs_p5/{run_dir}/run_log.jsonl"]:
            items.append(entry(rel))
        out["extra_runs"][run_dir] = items
    for rel in SCRIPTS:
        out["scripts"].append(entry(rel))
    dst = os.path.join(ROOT, "p5", "artifact_manifest.json")
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("wrote", dst)
    print("missing:", [e["path"] for e in out["core"] + out["scripts"] if not e["exists"]])
    for run_dir in EXTRA_RUNS:
        miss = [e["path"] for e in out["extra_runs"][run_dir] if not e["exists"]]
        if miss:
            print("missing extra:", run_dir, miss)
    print("truncated exec:", {k: v for k, v in out["exec_rows_cap"].items() if v["rows_truncated"]})


if __name__ == "__main__":
    main()
