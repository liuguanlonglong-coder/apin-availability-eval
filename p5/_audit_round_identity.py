# -*- coding: utf-8 -*-
"""Strip ROUND(...,n) from gold SQL (local SQLite, zero model calls) and compare with gold
output for the R1/R2 disagreement rows (12 'identity' + 3 'partial' cases).
Reads frozen gold SQL from the audit worksheet only; writes _audit_round_identity.json.
"""
import csv, json, os, re, sqlite3, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = r'D:/临科/论文投稿/DB_raw/bird'


def strip_round(sql):
    out = sql
    while True:
        m = re.search(r'ROUND\s*\(', out, flags=re.I)
        if not m:
            break
        i = m.end() - 1  # at '('
        depth, j = 0, i
        instr = False
        while j < len(out):
            c = out[j]
            if c == "'":
                instr = not instr
            elif not instr:
                if c == '(':
                    depth += 1
                elif c == ')':
                    depth -= 1
                    if depth == 0:
                        break
            j += 1
        inner = out[m.end():j]
        # split top-level comma
        d2, k, last = 0, 0, None
        while k < len(inner):
            if inner[k] == '(':
                d2 += 1
            elif inner[k] == ')':
                d2 -= 1
            elif inner[k] == ',' and d2 == 0:
                last = k
            k += 1
        expr = inner[:last].strip() if last is not None else inner.strip()
        out = out[:m.start()] + expr + out[j + 1:]
    return out


def db_path(dbname):
    p1 = os.path.join(DB, dbname + '.sqlite')
    p2 = os.path.join(r'D:/临科/论文投稿/DB_raw/spider_data/database', dbname, dbname + '.sqlite')
    if os.path.getsize(p1) > 0:
        return p1
    return p2


def run(dbname, sql):
    con = sqlite3.connect(db_path(dbname))
    try:
        cur = con.execute(sql)
        rows = cur.fetchall()
    finally:
        con.close()
    return rows


def norm(rows):
    return [[round(float(v), 10) if isinstance(v, float) else v for v in r] for r in rows]


def main():
    ids = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                      '_r1r2_disagree_ids.json'), encoding='utf-8'))
    r1 = {r['sample_id']: r for r in csv.DictReader(open(
        os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gold_audit_review_r1.csv'),
        encoding='utf-8-sig'))}
    res = []
    for sid in ids:
        r = r1[sid]
        g = r['gold_sql'].strip().rstrip(';')
        s = strip_round(g)
        rec = {'sample_id': sid, 'database_id': r['database_id'], 'group': r['group'],
               'subgroup': r['subgroup'], 'stripped': s}
        try:
            a = run(r['database_id'], g)
            b = run(r['database_id'], s)
            rec['n_rows_gold'] = len(a)
            rec['n_rows_stripped'] = len(b)
            rec['identical_values'] = (norm(a) == norm(b))
            rec['identical_raw'] = (a == b)
            diff = []
            for x, y in zip(norm(a), norm(b)):
                if x != y:
                    diff.append({'gold': x, 'stripped': y})
            rec['n_diff_rows'] = len(diff)
            rec['diff_examples'] = diff[:5]
            rec['gold_preview'] = norm(a)[:3]
            rec['stripped_preview'] = norm(b)[:3]
        except Exception as e:
            rec['error'] = repr(e)
        res.append(rec)
        print(sid, r['database_id'], 'rows', rec.get('n_rows_gold'), rec.get('n_rows_stripped'),
              'identical', rec.get('identical_values'), 'diff', rec.get('n_diff_rows'),
              rec.get('error', ''))
    json.dump(res, open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     '_audit_round_identity.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
