"""Generate a zero-cost, read-only Gold-audit worksheet covering all 180 tasks.

131 tasks whose gold SQL contains ROUND -> full audit group (must audit all).
49 tasks without ROUND -> stratified-by-database stratum (all 49 included).

输出:
  p5/gold_audit_worksheet.csv    (180 行, 评审可填列)
  p5/gold_audit_worksheet.json   (结构化副本 + 统计)
"""
import csv, json, os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLUE = re.compile(r"round|decimal|place|percent|%", re.I)


def round_exprs(sql):
    out = []
    low = sql.lower()
    for m in re.finditer(r"round\s*\(", low):
        i = m.start() + len("round")
        depth = 0
        for j in range(i, len(sql)):
            if sql[j] == "(":
                depth += 1
            elif sql[j] == ")":
                depth -= 1
                if depth == 0:
                    out.append(sql[m.start():j + 1])
                    break
    return out


def main():
    recs = [json.loads(l) for l in open(os.path.join(ROOT, "p5", "p5_inputs.jsonl"), encoding="utf-8")]
    gold = json.load(open(os.path.join(ROOT, "p5", "gold_cache_p5.json"), encoding="utf-8"))
    rows = []
    stats = {"total": 0, "round_tasks": 0, "round_no_clue": 0, "round_clue": 0,
             "noround_tasks": 0, "noround_with_clue_word": 0, "by_db": {}}
    for r in recs:
        sid = r["sample_id"]
        sql = r.get("gold_sql") or ""
        q = r.get("question") or ""
        rx = round_exprs(sql)
        has_round = len(rx) > 0 or "round(" in sql.lower()
        clue = bool(CLUE.search(q))
        if has_round:
            group = "ROUND"
            sub = "no_clue" if not clue else "clue"
            stats["round_tasks"] += 1
            stats["round_no_clue" if not clue else "round_clue"] += 1
        else:
            group = "NO_ROUND"
            sub = "with_clue_word" if clue else "no_clue_word"
            stats["noround_tasks"] += 1
            if clue:
                stats["noround_with_clue_word"] += 1
        db = r.get("database_id")
        stats["by_db"][db] = stats["by_db"].get(db, 0) + 1
        rows.append({
            "sample_id": sid, "database_id": db, "group": group, "subgroup": sub,
            "question_clue": int(clue), "round_expr_count": len(rx),
            "round_exprs": " || ".join(rx),
            "gold_rows": len(gold.get(sid) or []),
            "question": q, "gold_sql": sql,
            # 每名评审先回答 4 个问题（Y/N/NA + 依据写 notes），再给互斥判定
            "r1_q1_intent": "", "r1_q2_round_basis": "", "r1_q3_no_round_ok": "",
            "r1_q4_cmp_artifact": "", "reviewer1_verdict": "",
            "r2_q1_intent": "", "r2_q2_round_basis": "", "r2_q3_no_round_ok": "",
            "r2_q4_cmp_artifact": "", "reviewer2_verdict": "",
            "adjudication": "", "notes": "",
        })
    stats["total"] = len(rows)
    out_dir = os.path.join(ROOT, "p5")
    with open(os.path.join(out_dir, "gold_audit_worksheet.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(out_dir, "gold_audit_worksheet.json"), "w", encoding="utf-8") as f:
        json.dump({"stats": stats, "rows": rows}, f, ensure_ascii=False, indent=1)

    # Blinded single-reviewer forms (no arm/model-output columns; identical content)
    base_cols = ["sample_id", "database_id", "group", "subgroup", "question_clue",
                 "round_expr_count", "round_exprs", "gold_rows", "question", "gold_sql"]
    for tag in ("r1", "r2"):
        cols = base_cols + [f"q1_intent", f"q2_round_basis", f"q3_no_round_ok",
                            f"q4_cmp_artifact", "verdict", "notes"]
        with open(os.path.join(out_dir, f"gold_audit_review_{tag}.csv"), "w",
                  encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            for r in rows:
                w.writerow({c: r.get(c, "") for c in base_cols})
    adj_cols = ["sample_id", "database_id", "group", "subgroup", "question", "gold_sql",
                "reviewer1_verdict", "reviewer2_verdict", "r1_notes", "r2_notes",
                "adjudication", "adjudicator_notes"]
    with open(os.path.join(out_dir, "gold_audit_adjudication.csv"), "w",
              encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=adj_cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: (r.get(c, "") if c in ("sample_id","database_id","group","subgroup","question","gold_sql") else "") for c in adj_cols})
    print(json.dumps(stats, ensure_ascii=False, indent=1))
    # show a few no-clue ROUND tasks with expressions for eyeballing
    for r in [x for x in rows if x["group"] == "ROUND" and x["subgroup"] == "no_clue"][:5]:
        print("-", r["sample_id"], r["database_id"], r["round_exprs"], "|", r["question"][:90].replace("\n", " "))


if __name__ == "__main__":
    main()
