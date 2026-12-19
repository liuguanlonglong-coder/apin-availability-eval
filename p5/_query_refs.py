# -*- coding: utf-8 -*-
"""Query Crossref for candidate references and print top matches (metadata only)."""
import json, sys, time, urllib.parse, urllib.request, io

QUERIES = [
 "Can LLM already serve as a database interface big bench large-scale database grounded text-to-SQL",
 "Spider a large-scale human-labeled dataset for complex and cross-domain semantic parsing and text-to-SQL task",
 "DIN-SQL decomposed in-context learning of text-to-SQL with self-correction",
 "MAC-SQL a multi-agent collaborative framework for text-to-SQL",
 "Text-to-SQL empowered by large language models a benchmark evaluation",
 "FLEX expert-level false-less execution metric for reliable text-to-SQL benchmark",
 "Dr.Spider a diagnostic evaluation benchmark towards text-to-SQL robustness",
 "Spider 2.0 evaluating language models on real-world enterprise text-to-SQL workflows",
 "BIRD-Interact re-imagining text-to-SQL evaluation dynamic interactions",
 "A survey of text-to-SQL in the era of LLMs where are we and where are we going",
 "Large language model enhanced text-to-SQL generation a survey",
 "Semantic evaluation for text-to-SQL with distilled test suites",
 "RESDSQL decoupling schema linking and skeleton parsing for text-to-SQL",
 "CHASE-SQL multi-path reasoning and preference optimized candidate selection in text-to-SQL",
 "A survey on evaluation of large language models Chang",
 "An empirical study of the non-determinism of ChatGPT in code generation",
 "Larger and more instructable language models become less reliable",
 "The evaluation of generative AI should include repetition to assess stability",
 "Quantifying language models' sensitivity to spurious features in prompt design",
 "Improving reproducibility in machine learning research a report from the NeurIPS 2019 reproducibility program",
 "Leakage and the reproducibility crisis in machine-learning-based science",
 "Holistic evaluation of language models Liang",
 "With little power comes great responsibility statistical power analysis NLP",
 "Accounting for variance in machine learning benchmarks",
 "Nonparametric bounds on treatment effects Manski",
 "Counterfactually comparing abstaining classifiers",
 "Confidence intervals for partially identified parameters Imbens Manski",
 "Partial identification in econometrics Tamer",
 "A general qualitative definition of robustness Hampel",
 "Making sense of sensitivity extending omitted variable bias",
 "Learning from noisy labels with deep neural networks a survey",
 "Text-to-SQL error correction with language models",
 "On the robustness of language models for text-to-SQL",
 "Evaluating the robustness of text-to-SQL models",
 "Test-suite semantic evaluation text-to-SQL",
 "A comprehensive survey on text-to-SQL",
 "A survey on large language model based autonomous agents",
 "LLM-based multi-agent systems survey",
 "A survey on evaluation of large language models methods",
 "Benchmarking large language models a survey",
 "Data quality in machine learning datasets survey",
 "A survey on data quality assessment",
 "Uncertainty quantification in large language models",
 "Conformal prediction a unified review",
 "Sensitivity analysis for missing data",
 "Missing data sensitivity analysis pattern mixture",
 "Evaluating machine learning models with missing outcomes bounds",
 "Selective prediction with abstention survey",
 "A survey of abstention learning",
 "Question ambiguity in text-to-SQL",
 "Ambiguity in natural language to SQL",
 "Schema linking for text-to-SQL survey",
 "Text-to-SQL for enterprise databases",
 "Multi-database text-to-SQL query generation",
 "Federated database natural language interface",
 "Cross-database text-to-SQL",
 "Data integration with large language models",
 "Table retrieval large language models survey",
 "Reproducibility in machine learning a survey",
 "Evaluation metrics for text-to-SQL a survey",
 "Execution accuracy text-to-SQL robustness evaluation",
 "Prompt sensitivity large language models",
 "Statistical significance testing natural language processing",
 "Split-half reliability evaluation",
 "Inter-annotator agreement computational linguistics",
 "Crowdsourcing annotation quality survey",
 "Benchmarking LLM agents evaluation survey",
 "Evaluation of LLMs in the wild",
 "Model evaluation reporting checklist",
 "Machine learning reproducibility checklist",
]

out = []
for q in QUERIES:
    url = ("https://api.crossref.org/works?query.bibliographic=" + urllib.parse.quote(q)
           + "&rows=3&select=DOI,title,container-title,issued,author,volume,issue,page,type,publisher")
    try:
        r = urllib.request.urlopen(url, timeout=40).read()
        d = json.loads(r)["message"]["items"]
    except Exception as e:
        print("ERR", q, e); continue
    rec = {"query": q, "matches": []}
    for it in d:
        rec["matches"].append({
            "title": (it.get("title") or [""])[0],
            "container": (it.get("container-title") or [""])[0],
            "year": (it.get("issued", {}).get("date-parts") or [[None]])[0][0],
            "type": it.get("type"),
            "volume": it.get("volume"), "issue": it.get("issue"), "page": it.get("page"),
            "doi": it.get("DOI"),
            "authors": [ (a.get("family","") + " " + a.get("given","")).strip() for a in it.get("author",[])][:6],
            "publisher": it.get("publisher"),
        })
    out.append(rec)
    time.sleep(0.3)

json.dump(out, open(sys.argv[1] if len(sys.argv)>1 else "p5/_refs_raw.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

buf = []
for rec in out:
    buf.append("== " + rec["query"])
    for m in rec["matches"]:
        au = ", ".join(m["authors"])
        buf.append("  - [%s] %s | %s | %s %s(%s) p%s | %s | %s" % (
            m["type"], m["title"], m["container"], m["year"], m["volume"] or "", m["issue"] or "",
            m["page"] or "", m["doi"], au[:90]))
open("p5/_refs_raw.txt","w",encoding="utf-8").write("\n".join(buf))
print("done", len(out))
