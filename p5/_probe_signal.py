"""只读探查：中间推理信号 coverage/conflicts 与 decision/U 的关系。
目标：判断能否构造一个事前可计算的可用性风险诊断量。不改任何冻结数据。"""
import json, collections

def load(run):
    return [json.loads(l) for l in open(f"runs_p5/{run}/predictions.jsonl", encoding="utf-8")]

def cov_stats(x):
    o = x.get("output")
    if not o:
        return None
    cov = o.get("coverage") or {}
    req = cov.get("requirements") or []
    covered = cov.get("covered") or []
    unc = cov.get("uncovered") or []
    return (len(req), len(covered), len(unc))

def dec(x):
    o = x.get("output")
    return (o.get("decision") if o else "NO_OUTPUT")

runs = ["p5_census_flash_01", "p5_census_flash_rep2", "p5_census_flash_rep3",
        "p5_census_flash_nothink_01", "p5_census_flash_nothink_rep2",
        "p5_census_qwen37plus_01", "p5_census_qwen37plus_rep2",
        "p5_census_glm53flash_02", "p5_census_glm53flash_rep2", "p5_census_glm53flash_rep3"]

for run in runs:
    lines = load(run)
    # 交叉表: decision x has_uncovered
    ct = collections.Counter()
    unc_ratio_when_accept = []
    for x in lines:
        cs = cov_stats(x)
        if cs is None:
            ct[(dec(x), 'NO_OUTPUT')] += 1
            continue
        nreq, ncover, nunc = cs
        hasunc = 'unc' if nunc > 0 else 'no_unc'
        ct[(dec(x), hasunc)] += 1
        if dec(x) == 'ACCEPT' and nreq > 0:
            unc_ratio_when_accept.append(nunc / nreq)
    print(f"\n=== {run.split('census_')[-1]} ===")
    for k in sorted(ct, key=str):
        print(f"   {k}: {ct[k]}")
    if unc_ratio_when_accept:
        nz = sum(1 for r in unc_ratio_when_accept if r > 0)
        print(f"   ACCEPT 格中 uncovered>0 的: {nz}/{len(unc_ratio_when_accept)}")
