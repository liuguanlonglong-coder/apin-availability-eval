# APIN: Availability-Aware Evaluation of LLM-Based Multi-Source SQL Composition

Code and reproducibility materials for the manuscript

> **Availability-Aware Evaluation of LLM-Based Multi-Source SQL Composition:
> Protocol Sensitivity and Repeated-Run Evidence**
> (under review)

This repository is the code-and-metadata companion. The complete data archive
(frozen task frame, cached gold results, 10 main runs, 6 exploratory runs,
per-cell records, audit worksheets, analysis outputs and the manuscript source)
is deposited on Zenodo: **https://doi.org/10.5281/zenodo.25387062**. If you downloaded the Zenodo archive, it already
contains everything listed under "Repository layout" and the `runs_p5/` folder.

## What is here

| Path | Content |
|---|---|
| `p5/` | Protocol scripts (frame census, evaluation, analysis, audits, `protocol_card.py`), the frozen frame (`p5_inputs.jsonl`), audit worksheets, verification outputs and manifests |
| `p2/p2_config.json` | Frozen protocol configuration (A2) |
| `p2/*.py` | Prompt templates, parser and runner used by the frozen configuration |
| `*.py` | Core evaluator (`metrics_v2.py`) and supporting modules |
| `docs/` | Artifact map (A1–L22), E1 positioning-matrix basis, C1–C4 boundary-case register |
| `examples/` | F1 input and expected output (`protocol_card_sample.csv`, `protocol_card_sample.expected.json`) |
| `paper_source/` | Markdown sources of the manuscript, build scripts (`assemble.py`, `md2html.py`, `make_scheme_figs.py`, `make_figs.py`, `postprocess.py`) and figures |
| `manuscript/manuscript_v1.docx` | Manuscript (Liu Guanlong; for reference; not part of the formal review submission) |
| `manuscript/Supplementary_Material.docx` | Supplementary Material (for reference; not part of the formal review submission) |
| `SHA256SUMS.txt` | SHA-256 of every file in this package |

In the Zenodo archive, `runs_p5/` additionally holds the ten main run
directories (`p5_census_*`) and six exploratory run directories (`e2_*`,
`e5_*`), each with `predictions.jsonl`, `run_log.jsonl`, `run_manifest.json`,
`run_summary.json`, `exec/`, `parsed/` and `raw/`; `p5/` additionally holds all
analysis and audit JSON files.

## Quick start (no model calls)

Requirements: Python 3.11+ (developed on CPython 3.13); core verification uses
only the standard library and `sqlite3`; `numpy` is needed only for
`p5/_audit_l14_16.py`; `python-docx` and `html-for-docx` only for rebuilding
the manuscript (`requirements.txt`).

1. **Reference implementation of the reporting rule (F1)** — independent of
   the frozen data:

   ```bash
   python p5/protocol_card.py \
     --csv examples/protocol_card_sample.csv \
     --gate U --retry-budget 3 --comparator perm6 \
     --gold-convention round-in-gold
   ```

   The output must equal `examples/protocol_card_sample.expected.json`
   (n=180, (c,d,e,z)=(172,3,3,2), Δ_obs=6, I(T)=[1,11], DIR+, ρ=1).

2. **Recompute the reported ladder, bounds, decisions and ρ (D1)** from the
   extracted Zenodo archive, with the working directory set to the archive root:

   ```bash
   python p5/_final_verify.py          # writes p5/_final_verification.json
   python p5/_final_verify_comparator.py  # writes p5/_final_comparator_verification.json
   python p5/_audit_fullframe_round_counterfactual.py  # writes p5/_audit_fullframe_round_counterfactual.json
   ```

   These are read-only with respect to the frozen records and call no model.
   `p5/artifact_manifest.json` (Manifest v1) and
   `p5/artifact_manifest_v2.json` (Manifest v2 extension) give the full hashes.

3. **Rebuild the manuscript** (optional; uses the Markdown section files and
   build scripts in `paper_source/`; no model calls are needed):

   ```bash
   python paper_source/build/assemble.py
   python paper_source/build/md2html.py
   ```

   then convert `paper_source/build/manuscript_v1.html` with `html-for-docx`
   and run `paper_source/build/postprocess.py`.

## Data, licences and provenance

- **Code** (all `.py` files, build scripts): MIT License, see `LICENSE`.
- **Documentation, manuscript, derived tables and audit records**: CC BY 4.0,
  see `LICENSE-CC-BY-4.0.md`.
- **Third-party benchmark material**: task questions and gold SQL derive from
  HARE (`https://huggingface.co/datasets/Hare0417/HARE`), BIRD and Spider 1.0;
  these items remain subject to their upstream licences and are included only
  for verification. Model outputs were generated with the deployments described
  in the manuscript; no API keys are included.
- The frozen frame uses HARE `full_test.jsonl` (1,600 requests) filtered to
  230 multi-source SQLite requests and then 180 requests whose database is
  present and whose gold SQL executes (Appendix C.5 of the manuscript).
- Model outputs are observational records; regenerating them requires API
  access and is not needed to reproduce any number in the paper.

## Artifact map

| Code | File | What it is |
|---|---|---|
| A1 | `p5/p5_inputs.jsonl` | Frozen 180-task frame (SHA-256 `1d995d29…`) |
| A2 | `p2/p2_config.json` | Frozen protocol configuration (SHA-256 `617c7be1…`) |
| B1–B5 | `p5/gold_audit_review_r1.csv`, `gold_audit_review_r2.csv`, `gold_audit_adjudication.csv`, `gold_audit_worksheet.csv`, `gold_audit_disagreements_16.csv` | Pre-adjudication reviewer sheets (B1, B2; B2 is a shorthand record), item-level adjudication record (B3, the only file with final labels), merged worksheet (B4), and the 16 binary disagreements with both verdicts and adjudication notes (B5); companion `gold_audit_results.jsonl` |
| C1–C4 | see `docs/C1_C4_boundary_cases.md` | Named boundary cases (replay timing cell, 750-row capped task, gold output-shape case, timeout-flag boundary records) |
| D1 | `p5/_final_verify.py` (SHA-256 `3a271261…`) | Independent recomputation of ladder, bounds, decisions, ρ |
| D2 | `p5/_final_verify_comparator.py` (SHA-256 `a5296038…`) | Comparator-label recomputation |
| D3 | `p5/_audit_fullframe_round_counterfactual.py` (SHA-256 `e573cb3e…`) | Full-frame rounding counterfactual |
| E1 | `docs/E1_positioning_matrix_basis.md` | Positioning-matrix basis |
| F1 | `p5/protocol_card.py` (SHA-256 `198ed7c9…`) | Reference implementation of the Box 1 comparison procedure |
| L19 | `p5/_audit_l19_column_width.py` (SHA-256 `ecb08875…`) | Post-hoc read-only comparator output-width diagnostic; output `_audit_l19_column_width.json` |
| L20 | `p5/_audit_l20_comparator_width.py`; `p5/_audit_l20_gate_summary.py` | Width-unified comparator re-execution (4,507 U-available cells); outputs `_audit_l20_cells.json`, `_audit_l20_comparator_width.json`, `_audit_l20_gate_summary.json` |
| L21 | `p5/_audit_l21_gold_raw.py` | Raw-file re-derivation of the Gold audit (B1–B5); output `_audit_l21_gold_raw.json` |
| L22 | `p5/_audit_l22_oracle.py` | Permutation-oracle verification of L20's comparator; outputs `_audit_l22_oracle.json`, `_audit_l22_width7_cells.json` |

Full file hashes: `p5/artifact_manifest.json` (Manifest v1, 17 scripts and the
frozen inputs / main-run key files), `p5/artifact_manifest_v2.json` (D1–D3, F1,
L19–L22 and their outputs) and `SHA256SUMS.txt` (everything in this package).

## Portability notes

Most scripts resolve paths relative to their own location and the `p5/` folder.
A few working copies contain local absolute paths from the original environment
(`build_inputs.py`, `p5/p5_build_inputs.py`, `p5/_audit_round_identity.py`,
`p5/_audit_review_fixes.py`, all under a `D:/...` prefix) and opening the SQLite
databases also needs the BIRD/Spider database files, which are not
redistributed here. Edit those constants to your local paths to re-run the
scripts; the SHA-256 lists document the original files, so an edited script no
longer matches its listed hash. The archived outputs are not affected.

## Citation

Use `CITATION.cff` or cite the manuscript and the Zenodo deposit:

> Liu Guanlong (2026). *Availability-Aware Evaluation of LLM-Based Multi-Source
> SQL Composition: Protocol Sensitivity and Repeated-Run Evidence* (Version
> 1.0.0) [Data set / Software]. Zenodo. https://doi.org/10.5281/zenodo.25387062

## Contact

Corresponding author: Liu Guanlong, Department of Information Engineering, Linyi Vocational University of Science and Technology, Linyi, Shandong 276025, China. E-mail: liuguanlong@lyvust.edu.cn. ORCID: https://orcid.org/0009-0008-5671-0294.
