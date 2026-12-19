# E1 — Positioning-matrix basis (Table 1)

This note reconstructs the coding basis of the conceptual matrix in Table 1 of
the manuscript from the authors' working notes; it does not quote source
passages verbatim. It is an orientation record, not a systematic review: marks are the
authors' reading of the cited sources (✓ = central, ◐ = partial/secondary,
— = not found in the sources examined), and "—" does not assert absence in
unexamined work.

Definition of dimensions: **A** availability by stage and budget; **B**
contrasts under unequal availability; **C** run-to-run and configuration
variance; **D** comparator sensitivity; **E** gold / label convention; **F**
reporting card and disclosed artefact.

| Line of work | A | B | C | D | E | F | Basis of the mark |
|---|:---:|:---:|:---:|:---:|:---:|:---:|---|
| Benchmark lineage: Spider, BIRD | — | — | — | ◐ | — | — | Benchmarks fix execution-result comparison; no availability-stage or reporting-card treatment. |
| Pipeline methods: DIN-SQL, CHASE-SQL, DAIL-SQL, RESDSQL, CodeS | ◐ | — | ◐ | — | — | — | Pipelines expose stage-by-stage generation/execution behaviour; repeat/configuration variance not treated as a comparison object. |
| Multi-database schema linking: LinkAlign | ◐ | — | — | — | — | — | Schema-linking stage affects whether a query becomes executable. |
| Survey: Liu et al. | — | — | — | ◐ | — | — | Surveys note evaluation/comparison choices, no availability-stage formalisation. |
| Open-domain ambiguous & cross-database: TACO | — | — | — | — | ◐ | — | Ambiguity is treated as a label/interpretation issue. |
| Result comparison: Zhong et al., FLEX, Pourreza & Rafiei | — | — | — | ✓ | ◐ | — | Comparator/execution-equivalence literature; gold convention only partially. |
| Ambiguity & perturbation benchmarks: Bhaskar et al., Dr.Spider | — | — | — | — | ◐ | — | Perturbation/ambiguity changes the expected answer or gold. |
| Agent-evaluation survey: Mohammadi et al. | — | — | ◐ | ◐ | — | — | Surveys evaluation practice including variance and measurement choices. |
| Prompt sensitivity: Sclar et al., POSIX | — | — | ✓ | — | — | — | Prompt/format changes produce run-to-run or configuration variation. |
| Repeated calls & reliability: Ouyang et al., Zhou et al., Zhu et al. | — | — | ✓ | — | — | — | Direct evidence on repeated-call instability and reporting of repetition. |
| Power & benchmark variance: Card et al., Bouthillier et al. | — | — | ✓ | — | — | — | Variance/power of benchmark comparisons across runs and configurations. |
| Partial identification: Manski, Imbens & Manski, Tamer | — | ✓ | — | — | — | — | Bounds/partial identification under missing outcomes; no availability gate or reporting card. |
| Abstention & conformal: Choe et al., SelectiveNet, Fontana et al. | — | ✓ / ◐ | — | — | — | — | Selective prediction/abstention and conformal methods bound or abstain on uncertain cases (see Section 2.6 for the distinction from passive availability truncation). |
| Reproducibility & leakage: Pineau et al., Kapoor & Narayanan, Semmelrock et al. | — | — | ◐ | — | — | ✓ | Checklists/disclosure and leakage concerns; reporting-card-like disclosures, no joint availability/contrast protocol. |
| Robustness & label noise: Pi et al., Song et al. | — | — | — | — | ◐ | — | Label-noise and robustness treatments of labels, not question–gold precision conventions. |
| Sensitivity & robustness notions: Hampel, Cinelli & Hazlett | — | ◐ | — | — | — | — | General sensitivity analysis; not tied to availability reclassification or a reporting card. |
| **This paper** | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Availability ladder, full-frame completion contrast, repeated-run and comparator sensitivity, question–Gold audit, six-field card and disclosed artifacts. |

The accompanying Zenodo/GitHub package contains the manuscript, the audit
worksheets and the scripts that produce every quantity in the table's paper.
