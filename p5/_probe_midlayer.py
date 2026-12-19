"""只读探查：中间推理产物层的跨 run 稳定性 vs 最终 SQL 实现层。
不修改任何冻结数据。用于判断是否存在未被挖掘的创新点。"""
import json, collections, itertools

BASE = "runs_p5"

def load(run):
    return [json.loads(l) for l in open(f"{BASE}/{run}/predictions.jsonl", encoding="utf-8")]

def idx(lines):
    return {(x["sample_id"], x["arm"]): x for x in lines}

def dec_of(x):
    o = x.get("output")
    if not o:
        return "NO_OUTPUT"
    return o.get("decision") or "NONE"

def sql_of(x):
    o = x.get("output")
    if not o:
        return None
    s = o.get("generated_sql")
    return s.strip() if isinstance(s, str) else None

S1 = ["p5_census_flash_01", "p5_census_flash_rep2", "p5_census_flash_rep3"]
I = {r: idx(load(r)) for r in S1}
keys = sorted(set.intersection(*[set(I[r]) for r in S1]))
print("aligned keys:", len(keys))

# ---- 1. decision 层逐格稳定性（三 run） ----
dec_trip = collections.Counter()
dec_pair_same = {a + '-' + b: 0 for a, b in itertools.combinations(S1, 2)}
for k in keys:
    ds = [dec_of(I[r][k]) for r in S1]
    dec_trip[tuple(sorted(ds))] += 1
    for a, b in itertools.combinations(S1, 2):
        if dec_of(I[a][k]) == dec_of(I[b][k]):
            dec_pair_same[a + '-' + b] += 1

all_same = sum(v for k, v in dec_trip.items() if len(set(k)) == 1)
print("\n[1] decision 逐格三 run 全同:", all_same, "/", len(keys), "=", round(100*all_same/len(keys), 2), "%")
for a, b in itertools.combinations(S1, 2):
    tag = a + '-' + b
    print(f"    decision 两两同 {a.split('census_')[-1]}-{b.split('census_')[-1]}: {dec_pair_same[tag]}/540 = {round(100*dec_pair_same[tag]/540,2)}%")

# ---- 2. 在 decision 三 run 全 ACCEPT 的格里，SQL 文本一致率 ----
stable_accept = [k for k in keys if all(dec_of(I[r][k]) == "ACCEPT" for r in S1)]
sql_all_same = 0
sql_pair_same = {a + '-' + b: 0 for a, b in itertools.combinations(S1, 2)}
for k in stable_accept:
    ss = [sql_of(I[r][k]) for r in S1]
    if len(set(ss)) == 1:
        sql_all_same += 1
    for a, b in itertools.combinations(S1, 2):
        if sql_of(I[a][k]) == sql_of(I[b][k]):
            sql_pair_same[a + '-' + b] += 1
print("\n[2] 三 run 全 ACCEPT 的格:", len(stable_accept))
print("    其中 SQL 文本三 run 全同:", sql_all_same, "=", round(100*sql_all_same/len(stable_accept), 2), "%")
for a, b in itertools.combinations(S1, 2):
    tag = a + '-' + b
    print(f"    SQL 文本两两同 {tag.split('_')[-2]}-{tag.split('_')[-1]}: {sql_pair_same[tag]}/{len(stable_accept)} = {round(100*sql_pair_same[tag]/len(stable_accept),2)}%")

# ---- 3. 任务级 any-abstain 集合跨 run ----
def abstain_tasks(r):
    s = set()
    for (sid, arm), x in I[r].items():
        if dec_of(x) in ("UNDECIDABLE", "NO_OUTPUT"):
            s.add(sid)
    return s
A = {r: abstain_tasks(r) for r in S1}
print("\n[3] 任务级 any-abstain(含截断) 集合大小:", {r.split('census_')[-1]: len(A[r]) for r in S1})
print("    三 run 并集:", len(set.union(*[A[r] for r in S1])), "交集:", len(set.intersection(*[A[r] for r in S1])))
for a, b in itertools.combinations(S1, 2):
    print(f"    两两交集 {a.split('census_')[-1]}-{b.split('census_')[-1]}: {len(A[a]&A[b])}")

# ---- 4. 弃答前置信号的稳定性：coverage.uncovered / conflicts（仅 UNDECIDABLE 格） ----
def sig(x):
    o = x.get("output") or {}
    cov = o.get("coverage") or {}
    unc = cov.get("uncovered") or []
    conf = o.get("conflicts") or []
    return (tuple(sorted(unc) if isinstance(unc, list) else []), len(conf))
und_keys = [k for k in keys if any((I[r][k].get('output') or {}).get('decision') == 'UNDECIDABLE' for r in S1)]
print("\n[4] 任一 run 出现 UNDECIDABLE 的格数:", len(und_keys))
# 对每个 such (sid,arm)，看跨 run 的 decision 序列
seq = collections.Counter()
for k in und_keys:
    seq[tuple('U' if dec_of(I[r][k]) == 'UNDECIDABLE' else ('N' if dec_of(I[r][k]) == 'NO_OUTPUT' else 'A') for r in S1)] += 1
print("    decision 序列分布 (U=弃答 A=接受 N=无输出):", dict(seq))
# 稳定三跑都弃答的格里，uncovered 集合是否相同
stable_und = [k for k in keys if all(dec_of(I[r][k]) == 'UNDECIDABLE' for r in S1)]
print("    三 run 全弃答的格:", len(stable_und))
same_sig = sum(1 for k in stable_und if len({sig(I[r][k]) for r in S1}) == 1)
print("    其中 uncovered/conflicts 信号三 run 完全相同:", same_sig)
