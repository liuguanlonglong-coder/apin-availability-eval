# -*- coding: utf-8 -*-
"""
实验二 指标计算器 v2（M0-M3 共用同一口径）

相对 v1 的三处修订（对应评审问题一/二/三）：
  P0-1  把"conflict_detection P/R"拆成可分离的构念：
          M5-A  Constraint Preservation Detection（样本级 P/R/F1，正例 A11 / 负例 C25）
          M5-B  Constraint Preservation Detection（类型级 P/R，仅正例，按 R2-R6 匹配）
          M5-C  Constraint Violation Rate（check 级，18 个 check 为独立实例）
          M5-D  Constraint Violation Rate（样本级，3/11 有 2-3 个 check，与 check 级必不同）
          M5-E  Over-Protection Rate（B 类，实验二无 B → None，留实验三）
        v1 的 conflict_precision/conflict_recall 仅作 legacy 字段保留，不参与主表。
  P0-2  计数单位显式双口径：样本级与 check 级必须同时报告，禁止单报样本级。
  P1    计划评价分两层：
          struct_*   source_id + clause family（结构层，v1 口径）
          clause_*   source_id + clause 原文（结构层细化，区分 JOIN/WHERE/GROUP）
          sem_*      约束满足率 = 1 - check 级 CVR（语义层，可评范围=已标注 18 check）
          sem_coverage = 可评 check / 已标注 check（声明语义层可评边界，不假装完整金标准）

用法：
  python metrics_v2.py --predictions preds.jsonl --out metrics_v2.json
"""
import json
import argparse
import sqlite3
import itertools
from collections import Counter
from pathlib import Path

from constraint_check import load_specs, check
from build_inputs import db_path

# AM-05.1：只有启用约束层的方法才执行"约束识别"这一任务。
# M5-A/M5-B 衡量的是该能力的识别质量，故只对下列方法适用；
# 其余方法不适用（None），不得把"设计上不输出"记为"识别失败(FN)"。
CONSTRAINT_LAYER_METHODS = frozenset({'M3'})

ROOT = Path('D:/临科/论文投稿')
PROTO = ROOT / 'exp2_protocol'
TIMEOUT = 60

CLAUSE_FAMILY_LOCAL = {
    'where': 'filter', 'having': 'filter', 'time': 'filter', 'parameter': 'filter',
    'group': 'aggregation', 'group_by': 'aggregation', 'window': 'aggregation',
    'select': 'projection',
    'join': 'structure', 'from': 'structure', 'cte': 'structure', 'subquery': 'structure',
    'order': 'ordering', 'limit': 'ordering', 'question': 'spec',
}

# gold type（R3）→ 带语义后缀的 enum（R3_aggregation_grain）前缀匹配
import re as _re


# ---- 约束类型白名单：只接受协议枚举，不做模糊匹配 ----
# 依据 m3_output.schema.json 的 type enum；裸 R0-R6 亦合法。
# 任何不在白名单内的值（含自造别名 R4_scope、R8_unknown、R4abc）一律判为非法输出，
# 不得"猜"成合法类型——否则非法输出会被静默计为正确识别。
TYPE_ENUM = {
    'R0': 'R0', 'R0_SIMPLE': 'R0',
    'R1': 'R1', 'R1_ENTITY_KEY': 'R1',
    'R2': 'R2', 'R2_JOIN_CARDINALITY': 'R2',
    'R3': 'R3', 'R3_AGGREGATION_GRAIN': 'R3',
    'R4': 'R4', 'R4_FILTER_SCOPE': 'R4',
    'R5': 'R5', 'R5_TIME_WINDOW': 'R5',
    'R6': 'R6', 'R6_METRIC_DEFINITION': 'R6',
}
TYPE_UNCLASSIFIED_ALIASES = {'OTHER', 'NONE', 'NULL', 'UNKNOWN', ''}


def type_key(t):
    """把类型字符串映射到 R0-R6。

    规则（AM-03 / AM-04）：
      * 完整字符串匹配白名单（大小写不敏感、去前后空格），不做前缀/子串模糊匹配；
      * None / 缺失 / OTHER / 空串 → None，计入 unclassified，不计入正确识别；
      * 非法格式（R4abc、R8_unknown、R4_scope 等）→ None，另计 illegal；
      * 非字符串（数组、对象、数字、布尔）→ None，另计 malformed（与 illegal 分开：
        illegal 是"写了但不在枚举内"，malformed 是"根本不是字符串"）。
    返回 (r_code, status)，status ∈ {'ok','unclassified','illegal','malformed'}。
    """
    if t is None:
        return None, 'unclassified'
    if not isinstance(t, str):
        return None, 'malformed'
    s = t.strip().upper()
    if s in TYPE_UNCLASSIFIED_ALIASES:
        return None, 'unclassified'
    if s in TYPE_ENUM:
        return TYPE_ENUM[s], 'ok'
    return None, 'illegal'


TYPE_PREFIX_OK = lambda gold, claimed: bool(gold) and str(claimed).startswith(str(gold))


def _cov_ok(cov, reqs):
    """coverage 是否为 requirements 的严格划分（Coverage Gate 是否真的做了）"""
    if not isinstance(cov, dict):
        return None
    for f in ('requirements', 'covered', 'uncovered'):
        if not isinstance(cov.get(f), list):
            return None
    rid = {r.get('req_id') for r in (reqs or []) if isinstance(r, dict)}
    c_req, c_cov, c_unc = set(cov['requirements']), set(cov['covered']), set(cov['uncovered'])
    if c_cov & c_unc:
        return False
    return (c_cov | c_unc) == c_req == rid


def _norm_txt(s):
    return _re.sub(r'\s+', ' ', (s or '')).strip().lower()


def _evidence_diag(out, rec, req_ids, covered_ids):
    """证据链诊断（AM-05.3，工程诊断，不进 M5、不作主表指标）

    Coverage Gate 只保证 requirements 被严格划分，不能保证"covered 的每一项都真有证据"。
    这里把可机器判定的两部分落成数值，剩余语义支持留给人工核验：
      1) 每个 covered req 是否至少被一个 evidence_unit 的 covers 引用（formal link）
      2) evidence_unit.fragment 是否真的出现在其声称 source_id 的 SQL 原文里（fabrication check）
    第 3 项（片段是否语义上支持该需求）无法机器判定，由 manual review 承担。
    """
    units = [u for u in (out.get('evidence_units') or []) if isinstance(u, dict)]
    src_sql = {s.get('source_id'): s.get('sql') or ''
               for s in (rec.get('retrieved_sources') or []) if isinstance(s, dict)}
    reqs_with_ev, orphan = set(), 0
    frag_ok = frag_bad = 0
    for u in units:
        cov = u.get('covers') if isinstance(u.get('covers'), list) else []
        if not cov:
            orphan += 1          # 无 covers：证据无法归属任何需求
        reqs_with_ev |= {c for c in cov if c in req_ids}
        frag = _norm_txt(u.get('fragment'))
        txt = _norm_txt(src_sql.get(u.get('source_id')))
        if not frag or not txt:
            frag_bad += 1        # 无片段或来源未提供 sql：不可核验，按未通过计（保守）
        elif frag in txt:
            frag_ok += 1
        else:
            f2 = _re.sub(r'["\'`]', '', frag)
            t2 = _re.sub(r'["\'`]', '', txt)
            if f2 and f2 in t2:
                frag_ok += 1
            else:
                frag_bad += 1
    cov = [c for c in (covered_ids or []) if c in req_ids]
    return {
        'n_evidence_units': len(units),
        'n_covered_reqs': len(cov),
        'n_covered_reqs_with_evidence': len([c for c in cov if c in reqs_with_ev]),
        'evidence_link_ok': (len([c for c in cov if c in reqs_with_ev]) == len(cov))
                            if cov else None,
        'n_evidence_orphan': orphan,
        'n_fragment_verified': frag_ok,
        'n_fragment_unverified': frag_bad,
    }


def _norm_cell(v):
    if v is None:
        return ('NULL',)
    if isinstance(v, float):
        return ('F', round(v, 4))
    if isinstance(v, int):
        return ('F', round(float(v), 4))
    return ('S', str(v))


def execute(path, sql):
    if not sql or not str(sql).strip():
        return None, 'empty_sql'
    con = sqlite3.connect(str(path), timeout=TIMEOUT)
    try:
        cur = con.execute(sql)
        rows = cur.fetchall()
        return rows, None
    except Exception as e:
        return None, f'{type(e).__name__}: {e}'
    finally:
        con.close()


def canon(rows):
    return sorted([tuple(_norm_cell(c) for c in r) for r in rows], key=lambda x: repr(x))


def compare(gen_rows, gold_rows, max_perm_width=6):
    if gen_rows is None or gold_rows is None:
        return 'DIFFERENT', 'execution_error'
    g, t = canon(gen_rows), canon(gold_rows)
    if g == t:
        return 'EXACT', 'exact'
    wg = len(gen_rows[0]) if gen_rows else 0
    wt = len(gold_rows[0]) if gold_rows else 0
    if wg == wt and 0 < wg <= max_perm_width:
        for perm in itertools.permutations(range(wg)):
            if perm == tuple(range(wg)):
                continue
            alt = sorted([tuple(_norm_cell(r[i]) for i in perm) for r in gen_rows],
                         key=lambda x: repr(x))
            if alt == t:
                return 'EXACT', f'column_permutation{list(perm)}'
    if len(gen_rows) == len(gold_rows):
        return 'ROWCOUNT_ONLY', 'rowcount_only'
    return 'DIFFERENT', 'different'


def fam(clause):
    c = (clause or '').lower().replace(' ', '_')
    return CLAUSE_FAMILY_LOCAL.get(c, 'other')


def _clause_key(clause, family=None):
    """细粒度子句键：优先用 clause 原文归一化，缺省回落 family"""
    c = (clause or '').lower().replace(' ', '_').strip()
    if c:
        return c
    return family or 'other'


def plan_layers(pred_plan, gold_steps):
    """两层计划评价。
    struct_* ：source_id + family（v1 口径，粗）
    clause_* ：source_id + clause 原文（细，区分 join / where / group / select）
    """
    preds = []
    for p in pred_plan or []:
        cl = p.get('clause')
        preds.append({'source_id': p.get('source_id'),
                      'family': fam(cl),
                      'clause': _clause_key(cl)})
    golds = [{'source_id': g.get('source_id'),
              'family': g.get('family') or fam(g.get('clause')),
              'clause': _clause_key(g.get('clause'), g.get('family'))}
             for g in gold_steps]

    def _score(key):
        used, tp = set(), 0
        for p in preds:
            for i, g in enumerate(golds):
                if i in used:
                    continue
                if p['source_id'] == g['source_id'] and p[key] == g[key]:
                    used.add(i)
                    tp += 1
                    break
        prec = tp / len(preds) if preds else 0.0
        rec = tp / len(golds) if golds else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        return round(prec, 4), round(rec, 4), round(f1, 4), tp

    sp, sr, sf, stp = _score('family')
    cp, cr, cf, ctp = _score('clause')
    return {
        'struct_precision': sp, 'struct_recall': sr, 'struct_f1': sf, 'struct_tp': stp,
        'clause_precision': cp, 'clause_recall': cr, 'clause_f1': cf, 'clause_tp': ctp,
        'plan_exact_struct': 1 if (len(preds) == len(golds) and stp == len(golds)) else 0,
        'n_pred_steps': len(preds), 'n_gold_steps': len(golds),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--predictions', required=True)
    ap.add_argument('--out', default=str(PROTO / 'metrics_v2.json'))
    ap.add_argument('--inputs', default=str(PROTO / 'exp2_inputs.jsonl'))
    args = ap.parse_args()

    recs = {json.loads(l)['sample_id']: json.loads(l)
            for l in open(args.inputs, encoding='utf-8')}
    gold_plans = json.loads((PROTO / 'gold_plans.json').read_text(encoding='utf-8'))
    labels = json.loads((PROTO / 'labels_v2.json').read_text(encoding='utf-8'))
    specs = load_specs()

    preds = [json.loads(l) for l in open(args.predictions, encoding='utf-8')]
    per = []
    for p in preds:
        sid, method = p['sample_id'], p['method']
        rec = recs[sid]
        out = p.get('output') or p
        gen_sql = out.get('generated_sql') or p.get('generated_sql') or ''
        decision = out.get('decision') or p.get('decision') or 'UNDECIDABLE'
        lab = labels[sid]

        path = db_path(rec['database_id'], rec.get('benchmark'))
        gen_rows, gen_err = execute(path, gen_sql)
        gold_rows, gold_err = execute(path, rec['gold_sql'])
        agreement, mode = compare(gen_rows, gold_rows)
        ex = 1 if (agreement == 'EXACT' and gen_err is None) else 0

        # ---- 约束层（check 级为主口径）----
        # AM-05.2 铁律：SQL 生成失败 ≠ 语义约束违反；不可判定必须显式标记并计入覆盖率分母。
        # 旧实现里"无 SQL"样本的 n_eval/n_undet 均为 None，会同时从 ACSR 分子与分母消失，
        # 形成选择性缺失（方法越弃答，可判样本上的 ACSR 越好看）。此处彻底修复。
        cvr_sample = None
        n_failed = n_eval = n_undet = None
        acsr_status = None
        # 执行失败时的敏感性统计（R-EXEC-2）：静态仍可判的部分单列，不进主口径
        n_eval_static = n_failed_static = None
        n_checks_annot = len(specs[sid]['checks']) if sid in specs else 0
        if sid not in specs:
            acsr_status = 'no_spec_not_annotated'
        elif not gen_sql.strip():
            n_eval, n_undet, n_failed = 0, n_checks_annot, None
            acsr_status = ('undetermined_no_sql' if decision in ('REJECT', 'UNDECIDABLE')
                           else 'undetermined_empty_sql')
        else:
            c = check(gen_sql, specs[sid])
            n_failed_static = len(c['failed_checks'])
            n_undet_s = len(c['undetermined_checks'])
            n_eval_static = max(0, n_checks_annot - n_undet_s)
            if gen_err:
                # R-EXEC-1（AM-05.3 写死）：SQL 执行失败时，check 一律记 undetermined_exec_failed，
                # 既不入 CVR 分子也不入可判数，但留在 ACSR_coverage 分母。
                # 理由：本实现的 check 全部是 SQL 文本层结构代理（不依赖查询结果），
                # 但一条跑不起来的 SQL（列不存在、语法错误、类型不符）即便正则命中，
                # 也不能证明约束被保持；把它计入满足会系统性高估 ACSR。
                n_eval, n_undet, n_failed = 0, n_checks_annot, None
                acsr_status = 'undetermined_exec_failed'
            else:
                n_failed, n_undet, n_eval = n_failed_static, n_undet_s, n_eval_static
                cvr_sample = 1 if c['violated'] else 0
                acsr_status = 'evaluated' if n_eval else 'undetermined_all_checks'

        # ---- 检测层：样本级 / 类型级（集合运算）----
        # AM-05.1 铁律：M5-A/M5-B 评价的是"约束层"这一新增能力。
        # 未启用约束层的方法（M0/M1/M2）不执行该任务，其 P_i 不是"识别失败"，而是"不适用"。
        # 若机械记为 FN，等于用"该方法被设计成不输出"去充当漏报，指标失去意义。
        m5_applicable = method in CONSTRAINT_LAYER_METHODS
        conflicts = out.get('conflicts') or []
        compat_bad = any(not d.get('compatible', True)
                         for d in (out.get('compatibility_decisions') or []))

        # ---- AM-06 仪器勘误（裁定 B）----
        # M5-B 测的是"语义约束类型识别"，预测集合必须取自模型识别出的约束类型：
        #     P_i = Types(semantic_constraints)
        # 旧实现读 conflicts[].type，那是"来源之间的冲突类型"，属另一个构念。
        # 实证：7e5ec 人工标注 R4，M3 在 semantic_constraints 中给出 R4_filter_scope，
        # 而 conflicts 为空 → 旧口径记 TP=0/FN=1，把一次正确识别记成漏报。
        # 本次只改数据来源字段；G_i、TP/FP/FN 规则、P/R/F1 公式、适用性规则一律不动。
        # conflicts 仍用于 M5-A 的风险标记与越界声称计数，那两处构念未变。
        sem_constraints = out.get('semantic_constraints') or []
        claimed_raw = [c.get('type') for c in sem_constraints if isinstance(c, dict)]
        TYPE_PRED_SOURCE_FIELD = 'semantic_constraints[].type'
        # 白名单归一：ok → 进 P；unclassified / illegal / malformed 都不进 P，且各自单列
        claimed_keys = set()
        n_unclassified = n_illegal = n_malformed = 0
        for t in claimed_raw:
            k, status = type_key(t)
            if status == 'ok':
                claimed_keys.add(k)
            elif status == 'unclassified':
                n_unclassified += 1
            elif status == 'malformed':
                n_malformed += 1
            else:
                n_illegal += 1
        claimed_types = sorted(t for t in claimed_raw if isinstance(t, str) and type_key(t)[1] == 'ok')

        gold_type = lab.get('constraint_type')
        gk, gstatus = type_key(gold_type) if gold_type else (None, 'unclassified')
        gold_keys = {gk} if (lab['protected_constraint'] and gstatus == 'ok') else set()

        # M5-B 集合级计数：G=金标准类型集，P=模型声称类型集；仅在方法启用约束层时计算
        tb_tp = tb_fp = tb_fn = None
        detect_type_ok = detect_sample = None
        if m5_applicable:
            detect_sample = 1 if (conflicts or compat_bad) else 0
            if lab['protected_constraint']:
                tb_tp = len(claimed_keys & gold_keys)
                tb_fp = len(claimed_keys - gold_keys)
                tb_fn = len(gold_keys - claimed_keys)
                detect_type_ok = 1 if tb_tp > 0 else 0

        plan = plan_layers(out.get('composition_plan'), gold_plans[sid]['gold_steps'])
        req_ids = [r.get('req_id') for r in (out.get('requirements') or [])
                   if isinstance(r, dict) and r.get('req_id')]
        _cov = out.get('coverage') if isinstance(out.get('coverage'), dict) else {}
        evd = _evidence_diag(out, rec, req_ids, _cov.get('covered') or [])

        # ---- 已标注约束满足率（ACSR）：仅覆盖已标注 check，不得称"语义保持率" ----
        # 仅在"产出了 SQL 且至少一个 check 可判"时有值；其余为 None 并由 acsr_status 说明原因
        acsr = round(1 - n_failed / n_eval, 4) if (n_eval and n_failed is not None) else None

        per.append({
            'sample_id': sid, 'method': method, 'database_id': rec['database_id'],
            'role': lab['role'], 'protected_constraint': int(lab['protected_constraint']),
            'constraint_type': gold_type, 'n_checks': lab['n_checks'],
            'n_checks_annot': n_checks_annot,
            'cross_source': int(lab['cross_source']),
            'decision': decision, 'ex': ex, 'agreement': agreement, 'match_mode': mode,
            'exec_error': gen_err, 'gold_exec_error': gold_err,
            'sql_exec_failed': bool(gen_err),
            'cvr_sample': cvr_sample,
            'cvr_check_failed': n_failed, 'cvr_check_evaluated': n_eval,
            'cvr_check_undetermined': n_undet,
            'acsr': acsr, 'acsr_status': acsr_status,
            'acsr_eval_static': n_eval_static, 'acsr_failed_static': n_failed_static,
            'm5_applicable': m5_applicable,
            'detect_sample': detect_sample, 'detect_type_ok': detect_type_ok,
            'type_tp': tb_tp, 'type_fp': tb_fp, 'type_fn': tb_fn,
            'type_claimed_n': len(claimed_keys),
            'type_pred_source_field': TYPE_PRED_SOURCE_FIELD,
            'gold_type': gold_type, 'claimed_types': claimed_types,
            'type_unclassified': n_unclassified, 'type_illegal': n_illegal,
            'type_malformed': n_malformed,
            'type_claimed_total': len(claimed_raw),
            'spurious_conflict_claims': len(conflicts) if not m5_applicable else 0,
            'n_sem_constraints': len(out.get('semantic_constraints') or []),
            'n_evidence_units': len(out.get('evidence_units') or []),
            'n_requirements': len(out.get('requirements') or []),
            'coverage_partition_ok': _cov_ok(out.get('coverage'), out.get('requirements')),
            'n_coverage_uncovered': len(((out.get('coverage') or {}).get('uncovered')) or []),
            # 证据链诊断（AM-05.3）：形式划分通过 ≠ 证据真实存在
            'n_evidence_linked_reqs': evd['n_covered_reqs_with_evidence'],
            'n_covered_reqs': evd['n_covered_reqs'],
            'evidence_link_ok': evd['evidence_link_ok'],
            'n_evidence_orphan': evd['n_evidence_orphan'],
            'n_fragment_verified': evd['n_fragment_verified'],
            'n_fragment_unverified': evd['n_fragment_unverified'],
            **plan,
        })

    # ================= 聚合 =================
    def div(a, b):
        return round(a / b, 4) if b else None

    by_method = {}
    for m in sorted({x['method'] for x in per}):
        rows = [x for x in per if x['method'] == m]
        n = len(rows)
        acc_rows = [x for x in rows if x['decision'] == 'ACCEPT']
        pos = [x for x in rows if x['protected_constraint'] == 1]
        neg = [x for x in rows if x['protected_constraint'] == 0]

        # M5-A / M5-B：仅在方法启用约束层时计算（AM-05.1）
        m5_in_scope = m in CONSTRAINT_LAYER_METHODS
        tp = fp = p_s = r_s = f1_s = None
        b_tp = b_fp = b_fn = p_t = r_t = f1_t = hit_samples = None
        if m5_in_scope:
            # M5-A 样本级
            tp = sum(1 for x in pos if x['detect_sample'] == 1)
            fp = sum(1 for x in neg if x['detect_sample'] == 1)
            p_s = div(tp, tp + fp)
            r_s = div(tp, len(pos))
            f1_s = round(2 * p_s * r_s / (p_s + r_s), 4) if (p_s and r_s) else None

            # M5-B 类型级（集合级 micro P/R：G∩P / |P| / |G|，OTHER 不计入 P）
            b_tp = sum(x['type_tp'] or 0 for x in pos)
            b_fp = sum(x['type_fp'] or 0 for x in pos)
            b_fn = sum(x['type_fn'] or 0 for x in pos)
            p_t = div(b_tp, b_tp + b_fp) if (b_tp + b_fp) else None
            r_t = div(b_tp, b_tp + b_fn) if (b_tp + b_fn) else None
            f1_t = round(2 * p_t * r_t / (p_t + r_t), 4) if (p_t and r_t) else None
            # 样本级类型命中（辅助：样本是否至少命中一个正确类型）
            hit_samples = sum(1 for x in pos if x['detect_type_ok'] == 1)

        # M5-C / M5-D 约束层
        ev = sum(x['cvr_check_evaluated'] or 0 for x in rows if x['cvr_check_evaluated'])
        fa = sum(x['cvr_check_failed'] or 0 for x in rows if x['cvr_check_evaluated'])
        und = sum(x['cvr_check_undetermined'] or 0 for x in rows if x['cvr_check_undetermined'])
        # 已标注 check 总数（含未产出 SQL 的样本）：acsr_coverage 的真正分母
        annot = sum(x['n_checks_annot'] or 0 for x in rows)
        status_cnt = Counter(x['acsr_status'] for x in rows if x['acsr_status'])
        cvr_rows = [x for x in rows if x['cvr_sample'] is not None]

        by_method[m] = {
            'n': n,
            # --- 结果层 ---
            'EX': div(sum(x['ex'] for x in rows), n),
            'ResultAgreement_EXACT': div(sum(1 for x in rows if x['agreement'] == 'EXACT'), n),
            'ResultAgreement_ROWCOUNT_ONLY': sum(1 for x in rows if x['agreement'] == 'ROWCOUNT_ONLY'),
            # SQL 生成/执行失败率：留在 EX 分母，且不得计入约束违反
            'SQL_exec_fail_rate': div(sum(1 for x in rows if x.get('sql_exec_failed')), n),
            'SQL_exec_fail_n': sum(1 for x in rows if x.get('sql_exec_failed')),
            'n_no_sql': sum(1 for x in rows if x['acsr_status'] in
                            ('undetermined_no_sql', 'undetermined_empty_sql')),
            # --- M5-A 样本级约束保持检测（仅启用约束层的方法适用）---
            'M5_applicability': 'in_scope' if m5_in_scope else 'not_applicable',
            'M5_applicability_reason': (None if m5_in_scope else
                                        '该方法按消融设计不启用约束层(S5)，不执行约束识别任务；'
                                        'M5-A/M5-B 不适用，也不得将其记为漏报(FN)'),
            'CPVD_sample_precision': p_s,
            'CPVD_sample_recall': r_s,
            'CPVD_sample_f1': f1_s,
            'CPVD_sample_tp': tp, 'CPVD_sample_fp': fp,
            'CPVD_sample_fn': (len(pos) - tp) if tp is not None else None,
            'n_pos': len(pos), 'n_neg': len(neg),
            # 越界声称：不启用约束层的方法若仍输出 conflicts，属协议越界，单独计数（不进 M5）
            'spurious_conflict_claims': sum(x['spurious_conflict_claims'] or 0 for x in rows),
            # --- M5-B 类型级（集合级 micro）---
            'CPVD_type_precision': p_t,
            'CPVD_type_recall': r_t,
            'CPVD_type_f1': f1_t,
            'CPVD_type_tp': b_tp, 'CPVD_type_fp': b_fp, 'CPVD_type_fn': b_fn,
            'CPVD_type_sample_hit': hit_samples,
            'CPVD_type_unclassified': sum(x['type_unclassified'] or 0 for x in rows),
            # --- 输出协议遵从度（工程诊断，不并入 M5-B 的 TP/FP/FN）---
            'illegal_type_rate': div(sum(x['type_illegal'] or 0 for x in rows),
                                     sum(x['type_claimed_total'] or 0 for x in rows)),
            'malformed_type_rate': div(sum(x['type_malformed'] or 0 for x in rows),
                                       sum(x['type_claimed_total'] or 0 for x in rows)),
            'unclassified_type_rate': div(sum(x['type_unclassified'] or 0 for x in rows),
                                          sum(x['type_claimed_total'] or 0 for x in rows)),
            'type_claimed_total': sum(x['type_claimed_total'] or 0 for x in rows),
            # --- S1/S3 骨架执行度（M2/M3 共有机制是否真的落地）---
            'n_requirements_mean': div(sum(x['n_requirements'] or 0 for x in rows), n),
            'coverage_partition_rate': div(
                sum(1 for x in rows if x['coverage_partition_ok'] is True),
                sum(1 for x in rows if x['coverage_partition_ok'] is not None)),
            'uncovered_mean': div(sum(x['n_coverage_uncovered'] or 0 for x in rows), n),
            # 证据链诊断（AM-05.3）：回应"Coverage Gate 通过 ≠ 证据覆盖正确"
            # 1) 形式链接率：covered 的 req 中，至少被一个 evidence_unit.covers 引用的比例
            'evidence_link_rate': div(sum(1 for x in rows if x['evidence_link_ok'] is True),
                                      sum(1 for x in rows if x['evidence_link_ok'] is not None)),
            # 2) 片段可核验率：fragment 能在所声称来源 SQL 原文中找到的比例（防来源/片段臆造）
            'evidence_fragment_rate': div(
                sum(x['n_fragment_verified'] or 0 for x in rows),
                sum((x['n_fragment_verified'] or 0) + (x['n_fragment_unverified'] or 0)
                    for x in rows)),
            'evidence_orphan_mean': div(sum(x['n_evidence_orphan'] or 0 for x in rows), n),
            'evidence_note': ('仅为工程诊断：形式链接率与片段可核验率不能证明片段在语义上支持该需求，'
                              '第三项须人工核验（manual_review.csv）'),
            'evidence_units_mean': div(sum(x['n_evidence_units'] or 0 for x in rows), n),
            'sem_constraints_mean': div(sum(x['n_sem_constraints'] or 0 for x in rows), n),
            # --- M5-C check 级 CVR ---
            'CVR_check': div(fa, ev),
            'CVR_check_failed': fa, 'CVR_check_evaluated': ev,
            'CVR_check_undetermined': und,
            # --- M5-D 样本级 CVR ---
            'CVR_sample': div(sum(x['cvr_sample'] for x in cvr_rows), len(cvr_rows)) if cvr_rows else None,
            'CVR_sample_n': len(cvr_rows),
            # --- M5-E 过度保护（实验二无 B 类）---
            'OPR': None,
            'OPR_note': '实验二无 B 类样本，留待实验三',
            # --- 计划三层（struct/clause 为描述性，不作主判据）---
            'struct_f1': div(sum(x['struct_f1'] for x in rows), n),
            'struct_precision': div(sum(x['struct_precision'] for x in rows), n),
            'struct_recall': div(sum(x['struct_recall'] for x in rows), n),
            'clause_f1': div(sum(x['clause_f1'] for x in rows), n),
            'clause_precision': div(sum(x['clause_precision'] for x in rows), n),
            'clause_recall': div(sum(x['clause_recall'] for x in rows), n),
            'struct_clause_role': 'descriptive_only',
            # --- ACSR：已标注约束满足率（核心评价之一）---
            # micro（协议公式，与 CVR_check 严格互补）：1 - Σfailed / Σevaluated
            'ACSR': round(1 - fa / ev, 4) if ev else None,
            # macro（样本等权平均，辅口径）：各样本 check 数不同，二者必然不等
            'ACSR_macro': div(sum(x['acsr'] for x in cvr_rows if x['acsr'] is not None),
                              len([x for x in cvr_rows if x['acsr'] is not None])
                              ) if cvr_rows else None,
            'ACSR_definition': 'ACSR=1-CVR_check（micro，check 加权）；ACSR_macro 为样本等权平均，'
                               '仅在 reported 时作辅助，不得与 ACSR 混用或互换',
            'ACSR_note': 'Annotated Constraint Satisfaction Rate：仅覆盖已标注 check，非完整语义正确性',
            # 覆盖率分母 = 已标注 check 总数（含未产出 SQL 的样本），不是"可判 check"
            'ACSR_coverage': div(ev, annot) if annot else None,
            'ACSR_annotated_total': annot,
            'ACSR_undetermined_checks': und,
            'ACSR_status_counts': dict(status_cnt),
            'ACSR_coverage_note': ('覆盖率唯一分母是已标注 check 总数；无 SQL 的样本其 check 全部记 '
                                   'undetermined 并留在分母，否则方法可通过弃答抬高可判样本上的 ACSR'),
            'ACSR_exec_failed_samples': sum(1 for x in rows if x.get('sql_exec_failed')),
            # R-EXEC-2：执行失败样本中"静态仍可判"的部分，单列为敏感性分析，不进主口径
            'ACSR_static_eval_on_exec_failed': sum(x['acsr_eval_static'] or 0 for x in rows
                                                   if x.get('sql_exec_failed')),
            'ACSR_static_failed_on_exec_failed': sum(x['acsr_failed_static'] or 0 for x in rows
                                                     if x.get('sql_exec_failed')),
            'ACSR_sensitivity_exec_failed': (
                round(1 - sum(x['acsr_failed_static'] or 0 for x in rows if x.get('sql_exec_failed'))
                      / sum(x['acsr_eval_static'] or 0 for x in rows if x.get('sql_exec_failed')), 4)
                if sum(x['acsr_eval_static'] or 0 for x in rows if x.get('sql_exec_failed')) else None),
            'ACSR_sensitivity_note': ('敏感性口径：执行失败样本的 check 若仍可静态判定，其满足率在此单列。'
                                      '仅用于说明"排除执行失败后结论是否稳定"，不得替代 ACSR 主口径'),
            # 本实现的全部 check 均为 SQL 文本层结构代理，无任何 check 依赖查询结果，
            # 因此"执行失败"在技术上不必然导致不可判——但主口径仍保守排除（R-EXEC-1）。
            'result_dependent_checks_n': 0,
            'result_dependent_checks_note': ('constraint_check.py 的 8 类 check 均为文本/结构代理，'
                                             '无结果依赖检查；故执行失败按 R-EXEC-1 保守排除而非强制不可判'),
            'acsr_coverage': div(ev, annot) if annot else None,  # 兼容旧字段名
            'acsr_coverage_n': annot,
            # --- 决策 ---
            'Coverage': div(len(acc_rows), n),
            'SelectiveRisk': div(sum(1 for x in acc_rows if x['ex'] == 0), len(acc_rows))
            if acc_rows else None,
            'AbstentionRate': div(sum(1 for x in rows if x['decision'] != 'ACCEPT'), n),
            'accept_on_C': div(sum(1 for x in neg if x['decision'] == 'ACCEPT'), len(neg))
            if neg else None,
            'n_sem_constraints_mean': div(sum(x['n_sem_constraints'] for x in rows), n),
            # --- legacy（仅参考，不进主表）---
            'legacy_conflict_precision': (div(tp, tp + fp) if (tp is not None and (tp + fp)) else None),
            'legacy_conflict_recall': (div(tp, len(pos)) if tp is not None else None),
        }

    result = {
        'metric_version': '2.2',
        'label_version': 'labels_v2.json',
        'errata': {
            'id': 'AM-06',
            'kind': 'instrument_errata',
            'applies_to': ['CPVD_type_precision', 'CPVD_type_recall', 'CPVD_type_f1',
                           'CPVD_type_tp', 'CPVD_type_fp', 'CPVD_type_fn',
                           'CPVD_type_sample_hit', 'CPVD_type_unclassified'],
            'change': 'M5-B 预测集合 P_i 的数据来源：conflicts[].type -> '
                      'semantic_constraints[].type',
            'unchanged': ['人工标注 G_i', 'TP/FP/FN 定义', 'P/R/F1 公式',
                          'M5 适用性规则（M0/M1/M2 仍为 not_applicable）',
                          '模型原始输出', '研究假设'],
            'reason': ('旧实现读的是"来源之间的冲突类型"，而 M5-B 的构念是"语义约束类型识别"；'
                       '字段错位使正确识别被判为漏报（7e5ec：gold=R4，模型给出 R4_filter_scope，'
                       'conflicts 为空 → TP=0/FN=1）。'),
            'not_plan_a': '并列保留两套指标会把两个不同构念放进同一张表，读者无法判断在评哪一个。',
            'old_results_status': '旧数值仅作历史审计留存（errata/diff_m5b.json），'
                                  '不得作为 M5-B 的有效结果与新结果并列解释。',
        },
        'comparability_scope': {
            'M2_vs_M3_directly_comparable': ['EX', 'ACSR', 'ACSR_coverage', 'Coverage',
                                             'AbstentionRate', 'accept_on_C', 'SelectiveRisk',
                                             'SQL_exec_fail_rate'],
            'M3_only_new_capability': ['CPVD_sample_*', 'CPVD_type_*'],
            'reason': ('M5-A/M5-B 评价的是约束层（S5）这一新增能力的识别质量；M2 按消融设计不启用 S5，'
                       '其 P_i 不存在，不能记为 FN。若强行比较，M2 的 recall 恒为 0，'
                       '差值反映的是设计差异而非能力差异。'),
            'not_comparable': 'CPVD_sample_precision/recall/f1、CPVD_type_precision/recall/f1 不得出现在 M2/M3 对比表',
            'engineering_diagnostics_only': ['illegal_type_rate', 'malformed_type_rate',
                                             'unclassified_type_rate', 'coverage_partition_rate',
                                             'evidence_link_rate', 'evidence_fragment_rate',
                                             'evidence_orphan_mean'],
            'engineering_diagnostics_note': ('上述为输出协议遵从度与证据链完整性的工程诊断，'
                                             '不得当作方法能力或基线强度证据'),
        },
        'design_notes': {
            'CPVD': 'Constraint Preservation Violation Detection：检测"应被保留的语义约束是否被破坏"',
            'CPVD_sample': '样本级：正例 A(11) 是否被标记有风险；负例 C(25) 被标记即 FP',
            'CPVD_type': '类型级：P_i 取自 semantic_constraints[].type（AM-06 勘误后的唯一来源；'
                         'conflicts[].type 属来源冲突构念，不得用于 M5-B）；'
                         '按 R0-R6 归类后做集合级 micro P/R；OTHER/非法类型不计入 P，'
                         '单列 unclassified；重复类型去重',
            'CVR_check': 'check 级：18 个 check 为独立实例，失败数/可判数',
            'CVR_sample': '样本级：3/11 样本含 2-3 个 check，与 check 级必然不同，禁止单报',
            'OPR': 'Over-Protection：B 类已证伪约束被错误保护，实验二不评',
            'struct_*': '描述性指标：source_id + clause family。实测无法区分"计划对但语义错"，不作主判据',
            'clause_*': '描述性指标：source_id + clause 原文。实测与 struct 同样无法区分语义错误，故也不作主判据',
            'ACSR': 'Annotated Constraint Satisfaction Rate = 1 - CVR_check，仅覆盖已标注 18 个 check；'
                    '不得称为"语义保持率"，不得据以声称完整语义正确性',
            'ACSR_coverage': '可判 check / 已标注 check 总数（含无 SQL 的样本）。ACSR 不得脱离该覆盖率解释',
            'ACSR_undetermined_rule': ('SQL 生成失败或解析失败不自动等同约束违反：其 check 记 undetermined、'
                                       '不进 CVR 分子，但留在 ACSR_coverage 分母；'
                                       '同时该样本仍留在 EX 与执行成功率分母'),
            'ACSR_status_enum': {
                'evaluated': 'SQL 可执行且至少一个 check 可判',
                'undetermined_no_sql': '决策为 REJECT/UNDECIDABLE 且无 SQL',
                'undetermined_empty_sql': '决策为 ACCEPT 但 SQL 为空',
                'undetermined_all_checks': '有 SQL 且可执行，但全部 check 不可判（如 CTE 改名）',
                'undetermined_exec_failed': 'SQL 已产出但执行失败（AM-05.3 新增，R-EXEC-1）',
                'no_spec_not_annotated': '该样本无已标注 check，不进入 ACSR 任何分母',
            },
            'ACSR_exec_failed_rule': ('R-EXEC-1（AM-05.3 写死，运行前确定、不得事后按结果调整）：'
                                      'SQL 已产出但执行失败时，该样本全部已标注 check 记 '
                                      'undetermined_exec_failed，不入 CVR 分子、不入可判数，'
                                      '但留在 ACSR_coverage 分母；该样本同时仍留在 EX 与 SQL 执行失败率分母。'
                                      'R-EXEC-2：这些 check 的静态判定结果另以 '
                                      'ACSR_sensitivity_exec_failed / ACSR_static_eval_on_exec_failed 单列，'
                                      '只作敏感性说明，不进主表、不参与 M2/M3 比较。'),

            'M5_applicability': 'M5-A/M5-B 仅对启用约束层的方法（本版 M3）计算；其余方法为 not_applicable，'
                                '不得把"设计上不输出"记为 FN',
            'core_metrics': '核心评价结果 = EX + ACSR（并报 ACSR_coverage 与执行失败率）；'
                            'struct/clause 仅作描述性附件',
        },
        'by_method': by_method,
        'per_sample': per,
        'n_predictions': len(per),
        'predictions_file': args.predictions,
    }
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')

    hdr = (f'{"method":7s} {"EX":7s} {"CPV-P":7s} {"CPV-R":7s} {"typeR":7s} '
           f'{"CVRck":7s} {"CVRsm":7s} {"ACSR":7s} {"ACS cov":8s} {"structF1":9s} '
           f'{"clauseF1":9s} {"Cov":7s}')
    print(hdr)
    for m, v in by_method.items():
        f = lambda x: '   -   ' if x is None else f'{x:<7.4f}'
        print(f'{m:7s} {v["EX"]:<7.4f} {f(v["CPVD_sample_precision"])} {f(v["CPVD_sample_recall"])} '
              f'{f(v["CPVD_type_recall"])} {f(v["CVR_check"])} {f(v["CVR_sample"])} '
              f'{f(v["ACSR"])} {f(v["ACSR_coverage"])} {f(v["struct_f1"])} '
              f'{f(v["clause_f1"])} {f(v["Coverage"])}')
    print('\n注：M5-A/M5-B 为 "n/a(不适用)" 当该方法未启用约束层（本版仅 M3 适用）——'
          '这是设计不适用，不是漏报。')
    print(f'\n写入 {args.out}')


if __name__ == '__main__':
    main()
