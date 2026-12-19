# -*- coding: utf-8 -*-
"""Read-only pure-python recomputation of figures for doc edits (no sqlite execution)."""
import json, re, statistics, collections, random

RUNS = {
 'S1_run1': ('p5_census_flash_01', '_cells_s1_run1.json', 'p5_analysis_flash_01.json'),
 'S1_rep2': ('p5_census_flash_rep2', '_cells_rep2.json', 'p5_analysis_flash_rep2.json'),
 'S1_rep3': ('p5_census_flash_rep3', '_cells_rep3.json', 'p5_analysis_flash_rep3.json'),
 'S1NT_1': ('p5_census_flash_nothink_01', '_cells_nothink1_v2.json', 'p5_analysis_flash_nothink_01.json'),
 'S1NT_2': ('p5_census_flash_nothink_rep2', '_cells_nothink2_v2.json', 'p5_analysis_flash_nothink_rep2.json'),
 'S2_run1': ('p5_census_qwen37plus_01', '_cells_qwen_run1.json', 'p5_analysis_qwen37plus_01.json'),
 'S2_rep2': ('p5_census_qwen37plus_rep2', '_cells_qwen_run2.json', 'p5_analysis_qwen37plus_rep2.json'),
 'S3_run1': ('p5_census_glm53flash_02', '_cells_glm_run1.json', 'p5_analysis_glm53flash_02.json'),
 'S3_rep2': ('p5_census_glm53flash_rep2', '_cells_glm_run2.json', 'p5_analysis_glm53flash_rep2.json'),
 'S3_rep3': ('p5_census_glm53flash_rep3', '_cells_glm_run3.json', 'p5_analysis_glm53flash_rep3.json'),
}
ARMS = ['A_full_constraint', 'B_no_constraint_aligned', 'C_no_constraint_no_retry']
PAIRS = [('S1_run1','S1_rep2'),('S1_run1','S1_rep3'),('S1_rep2','S1_rep3'),('S1NT_1','S1NT_2'),
         ('S2_run1','S2_rep2'),('S3_run1','S3_rep2'),('S3_run1','S3_rep3'),('S3_rep2','S3_rep3')]
recs = [json.loads(l) for l in open('p5/p5_inputs.jsonl', encoding='utf-8')]
frame = [r['sample_id'] for r in recs]; by = {r['sample_id']: r for r in recs}
D = {}
for lab, (rd, cf, af) in RUNS.items():
    an = json.load(open('p5/' + af, encoding='utf-8'))
    cells = {(c['sid'], c['arm']): c for c in json.load(open('p5/' + cf, encoding='utf-8'))}
    preds = [json.loads(l) for l in open(f'runs_p5/{rd}/predictions.jsonl', encoding='utf-8')]
    D[lab] = {'an': an, 'cells': cells, 'preds': preds, 'pm': {(p['sample_id'], p['arm']): p for p in preds}}
out = {}

print('===== L10 frame-order stats =====')
AGG = {s: [D[lab]['cells'][(s, a)]['y'] for lab in RUNS for a in ARMS] for s in frame}
qrows = []
for q in range(5):
    sub = frame[q*36:(q+1)*36]
    aw = sum(1 for s in sub if sum(AGG[s]) == 0)
    hr = [sum(AGG[s])/30 for s in sub if 0 < sum(AGG[s]) < 30]
    qrows.append(dict(aw=aw, hit=round(statistics.mean(hr), 3), n=len(hr)))
    print('Q', q+1, 'aw', aw, 'hit', round(statistics.mean(hr), 3), 'n', len(hr))
out['l10_frame_q'] = qrows
frame_q = {lab: [round(100*sum(D[lab]['cells'][(s, a)]['y'] for s in frame[q*36:(q+1)*36] for a in ARMS)/108, 1) for q in range(5)] for lab in RUNS}
out['l10_frame'] = frame_q
print('frame table', frame_q)

# A-arm near-miss cell counts (from stored cells only, no re-execution)
near = [json.loads(l)['sample_id'] for l in open('p5/e5_inputs_near_miss31.jsonl', encoding='utf-8')]
for arm in ['A_full_constraint', 'B_no_constraint_aligned']:
    cu = collections.Counter(); n = 0
    for lab in RUNS:
        for s in near:
            c = D[lab]['cells'][(s, arm)]; n += 1
            if c['u'] == 1: cu[c.get('ag')] += 1
    print(arm, 'cells', n, 'u=1 by ag', dict(cu), 'u=1', sum(cu.values()))

print('\n===== L11 =====')
S3 = {'EXACT', 'ROWCOUNT_ONLY', 'DIFFERENT'}
mat = collections.Counter(); binall = tot = tri = bintri = exact_tri = four_exact = 0; non3 = collections.Counter()
pair_loss = {}; pair_rec = {}
for a, b in PAIRS:
    nl = nr = den_l = den_r = 0
    for s in frame:
        for arm in ARMS:
            p1 = D[a]['pm'][(s, arm)]; p2 = D[b]['pm'][(s, arm)]
            if p1['usability'] == 1 and p2['usability'] == 1:
                tot += 1
                x = D[a]['cells'][(s, arm)].get('ag'); y = D[b]['cells'][(s, arm)].get('ag')
                if (x == 'EXACT') == (y == 'EXACT'): binall += 1
                if x in S3 and y in S3:
                    tri += 1; mat[(x, y)] += 1
                    if (x == 'EXACT') == (y == 'EXACT'): bintri += 1
                    if x == y: exact_tri += 1
                    if x == 'EXACT' and y != 'EXACT': den_l += 1; nl += (y == 'ROWCOUNT_ONLY')
                    if x != 'EXACT' and y == 'EXACT': den_r += 1; nr += (x == 'ROWCOUNT_ONLY')
                else:
                    non3[(str(x), str(y))] += 1
                if (x or 'NONE') == (y or 'NONE'): four_exact += 1
    pair_loss[f'{a}-{b}'] = round(100*nl/den_l, 1) if den_l else None
    pair_rec[f'{a}-{b}'] = round(100*nr/den_r, 1) if den_r else None
print('tot', tot, 'binall', binall, round(100*binall/tot, 2), 'tri', tri, 'bintri', bintri, round(100*bintri/tri, 2),
      'exact_tri', exact_tri, round(100*exact_tri/tot, 2), 'four_exact', four_exact, round(100*four_exact/tot, 2))
print('non3', tot-tri, dict(non3.most_common()))
print('mat', dict(mat))
print('loss', pair_loss)
print('rec', pair_rec)
out['l11'] = dict(tot=tot, binall=binall, tri=tri, bintri=bintri, exact_tri=exact_tri, four_exact=four_exact,
                  non3={f'{k[0]}|{k[1]}': v for k, v in non3.items()},
                  mat={f'{k[0]}|{k[1]}': v for k, v in mat.items()}, loss=pair_loss, rec=pair_rec)

print('\n===== L13 =====')
rn = [r for r in recs if re.search(r'\bROUND\s*\(', r['gold_sql'], re.I)]
rset = {r['sample_id'] for r in rn}; no = [r for r in recs if r['sample_id'] not in rset]
clue_re = re.compile(r'round|decimal|place|percent|%', re.I)
noc = [r for r in rn if not clue_re.search(r['question'])]
print('ROUND', len(rn), 'no clue', len(noc), round(100*len(noc)/len(rn), 1))
def digits(sql):
    res = []
    for mm in re.finditer(r'ROUND\s*\(', sql, re.I):
        depth = 0; start = mm.end()-1
        for j in range(start, len(sql)):
            if sql[j] == '(': depth += 1
            elif sql[j] == ')':
                depth -= 1
                if depth == 0:
                    inner = sql[start+1:j]
                    parts = inner.rsplit(',', 1)
                    if len(parts) == 2 and re.fullmatch(r'\s*\d+\s*', parts[1]): res.append(int(parts[1]))
                    break
    return res
mode_dist = collections.Counter(); first_dist = collections.Counter(); nodig = 0
for r in rn:
    ds = digits(r['gold_sql'])
    if not ds: nodig += 1; continue
    c = collections.Counter(ds); top = max(c.values()); cands = [k for k, v in c.items() if v == top]
    mode_dist[cands[0]] += 1; first_dist[ds[0]] += 1
print('nodig', nodig, 'mode', sorted(mode_dist.items()), 'first', sorted(first_dist.items()))
l13 = {'u': {}, 'all': {}, 'runs': {}}
for name, arr in [('ROUND', rn), ('noROUND', no)]:
    c = collections.Counter(); cu = collections.Counter(); nu = 0; n = 0
    for lab in RUNS:
        for r in arr:
            x = D[lab]['cells'][(r['sample_id'], 'B_no_constraint_aligned')]; n += 1
            a = x.get('ag') or 'NONE'; c[a] += 1
            if x['u'] == 1: nu += 1; cu[a] += 1
    l13['all'][name] = dict(n=n, pct={k: round(100*v/n, 1) for k, v in c.items()})
    l13['u'][name] = dict(n=nu, pct={k: round(100*v/nu, 1) for k, v in cu.items()})
    print(name, 'ALL', n, l13['all'][name]['pct'])
    print(name, 'U', nu, l13['u'][name]['pct'])
for lab in RUNS:
    vals = {}
    for name, arr in [('R', rn), ('N', no)]:
        c = collections.Counter()
        for r in arr:
            x = D[lab]['cells'][(r['sample_id'], 'B_no_constraint_aligned')]
            if x['u'] == 1: c[x.get('ag')] += 1
        u = sum(c.values()); vals[name] = (round(100*c['EXACT']/u, 1), round(100*c['ROWCOUNT_ONLY']/u, 1), u)
    l13['runs'][lab] = dict(REX=vals['R'][0], RROW=vals['R'][1], nR=vals['R'][2], NEX=vals['N'][0], NROW=vals['N'][1], nN=vals['N'][2], gap=round(vals['R'][0]-vals['N'][0], 1))
    print(f"{lab:8s} R {vals['R'][0]}/{vals['R'][1]} u={vals['R'][2]} | N {vals['N'][0]}/{vals['N'][1]} u={vals['N'][2]} | gap {vals['R'][0]-vals['N'][0]:+.1f}")
print('l13 clue', len(noc), 'mode', dict(mode_dist), 'first', dict(first_dist))
out['l13'] = l13
out['l13_clue'] = dict(n=len(rn), no_clue=len(noc), mode=dict(mode_dist), first=dict(first_dist))

print('\n===== L16 =====')
def isef(f): return bool(f) and not str(f).startswith('gen_rows_gt_gold')
AUTH = {}
for lab in RUNS:
    fl = D[lab]['an'].get('flags') or {}
    AUTH[lab] = {(p['sample_id'], p['arm']): {'u': p['usability'], 'y': D[lab]['cells'][(p['sample_id'], p['arm'])]['y'], 'flag': fl.get(f"{p['sample_id']}|{p['arm']}")} for p in D[lab]['preds']}
def up(c): return c['u'] == 1 and not isef(c['flag'])
loss = {r: {s for s in frame if any(not up(AUTH[r][(s, a)]) for a in ARMS)} for r in RUNS}
print('loss', {r: len(v) for r, v in loss.items()})
def condEX(s, runs):
    num = den = 0
    for rr in runs:
        for a in ARMS:
            c = AUTH[rr][(s, a)]
            if up(c): den += 1; num += c['y']
    return num/den if den else None
l16 = {}
for r in RUNS:
    others = [x for x in RUNS if x != r]
    vals = {s: condEX(s, others) for s in frame}
    lv = [vals[s] for s in loss[r] if vals[s] is not None]
    kv = [vals[s] for s in frame if s not in loss[r] and vals[s] is not None]
    obs = 100*(statistics.mean(lv) - statistics.mean(kv))
    comb = lv + kv; random.seed(1); Bn = 10000; cnt = 0
    for _ in range(Bn):
        random.shuffle(comb); aa = statistics.mean(comb[:len(lv)]); bb = statistics.mean(comb[len(lv):])
        if abs(100*(aa-bb)) >= abs(obs): cnt += 1
    def cellpool(ss):
        num = den = 0
        for s in ss:
            for o in others:
                for a in ARMS:
                    c = AUTH[o][(s, a)]
                    if up(c): den += 1; num += c['y']
        return 100*num/den if den else None
    l16[r] = dict(n_lost=len(loss[r]), lost=round(100*statistics.mean(lv), 1), kept=round(100*statistics.mean(kv), 1),
                  gap=round(obs, 1), p=round(cnt/Bn, 4), cell_gap=round(cellpool(loss[r]) - cellpool([s for s in frame if s not in loss[r]]), 1))
    print(f"{r:8s} n={len(loss[r]):3d} lost={100*statistics.mean(lv):.1f} kept={100*statistics.mean(kv):.1f} gap={obs:+.1f} p={cnt/Bn:.4f} cellgap={l16[r]['cell_gap']:+.1f}")
out['l16'] = l16

print('\n===== A9 =====')
def norm(s): return re.sub(r'\s+', ' ', s).strip().lower()
a9 = {}; tot_flips = 0
for a, b in PAIRS:
    keys = []
    for s in frame:
        for arm in ARMS:
            o1 = D[a]['pm'][(s, arm)].get('output'); o2 = D[b]['pm'][(s, arm)].get('output')
            if not isinstance(o1, dict) or not isinstance(o2, dict): continue
            s1 = (o1.get('generated_sql') or '').strip(); s2 = (o2.get('generated_sql') or '').strip()
            if s1 and s2: keys.append((s1, s2))
    raw = sum(1 for x, y in keys if x == y); nm = sum(1 for x, y in keys if norm(x) == norm(y))
    fl = sum(1 for x, y in keys if (x == y) != (norm(x) == norm(y))); tot_flips += fl
    a9[f'{a}-{b}'] = dict(n=len(keys), raw=round(100*raw/len(keys), 1), norm=round(100*nm/len(keys), 1), flips=fl)
    print(a, b, 'n', len(keys), 'raw', round(100*raw/len(keys), 1), 'norm', round(100*nm/len(keys), 1), 'flips', fl)
print('total flips', tot_flips)
out['a9'] = a9
json.dump(out, open('p5/_audit_edit_numbers.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('DONE')
