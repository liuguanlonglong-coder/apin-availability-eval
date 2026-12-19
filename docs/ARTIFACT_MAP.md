# Artifact map (A1–L22)

The manuscript (Appendix C.3) refers to items by code rather than local file
names. This table resolves each code to the file shipped in this package (and
in the Zenodo archive).

| Code | File(s) | Notes |
|---|---|---|
| A1 | `p5/p5_inputs.jsonl` | Frozen 180-task frame; SHA-256 `1d995d297f373f477aa2ed054ec50ed086bbfcb3bc34045e4e026670d2d0d4d1`; 2,091,969 bytes |
| A2 | `p2/p2_config.json` | Frozen protocol configuration; SHA-256 `617c7be1a36b9277a1151a2c42ddcf2b56b9810ea691db2170aa0b4c4616dad4` |
| B1 | `p5/gold_audit_review_r1.csv` | Reviewer 1 independent pre-adjudication sheet (five labels: OK / UNDER / GOLD_ERR / CMP_ONLY / OTHER); unmodified |
| B2 | `p5/gold_audit_review_r2.csv` | Reviewer 2 independent pre-adjudication sheet (two labels: OK / OTHER; Q4 = U on all 180); shorthand record: Q1–Q3 coded for 180/180, short note derived from codes; unmodified |
| B3 | `p5/gold_audit_adjudication.csv` | Item-level author adjudication of the 16 binary disagreements and the only file holding the final labels (OK 73 / UNDER 107 / GOLD_ERR 0) |
| B4 | `p5/gold_audit_worksheet.csv` | Merged worksheet (both reviewers + adjudication); machine-readable twin `gold_audit_worksheet.json`; row results `gold_audit_results.jsonl` |
| B5 | `p5/gold_audit_disagreements_16.csv` | The 16 binary disagreements (15 R1 OK / R2 OTHER, 1 R1 GOLD_ERR / R2 OK) with both verdicts, adjudicated label and adjudicator notes; derived from B1–B3 without modification |
| C1 | `runs_p5/p5_census_qwen37plus_rep2/` | S2-r2 cell, arm A, whose concurrent local replay times out while the frozen record is EXACT; standalone replays give EXACT (Section 4.4) |
| C2 | `runs_p5/p5_census_*` and `p5/_final_verification.json` | 750-row task with 28 storage-capped cells (13 with row count equal to gold, 15 different); see the `exec` files with capped row lists |
| C3 | `p5/_gold_candidates8_review.json` | Single unresolved gold output-shape case `v2_6f1f2cfd03be` (extra rank column; flagged, not adjudicated as a gold error); companion `p5/_gold_candidates8.json` |
| C4 | `p5/_final_verification.json` (`checks`), `p5/_audit_l14_16.py` | Timeout-flag boundary records: two per-cell dump entries (S1-r2, S3-r2) carrying a timeout flag the evaluation-time flags do not, and the 20.97 s S2-r1 replay cell |
| D1 | `p5/_final_verify.py` | SHA-256 `3a271261…`; output `p5/_final_verification.json` |
| D2 | `p5/_final_verify_comparator.py` | SHA-256 `a5296038…`; output `p5/_final_comparator_verification.json` |
| D3 | `p5/_audit_fullframe_round_counterfactual.py` | SHA-256 `e573cb3e…`; output `p5/_audit_fullframe_round_counterfactual.json` |
| E1 | `docs/E1_positioning_matrix_basis.md` | Positioning-matrix basis (Table 1) |
| F1 | `p5/protocol_card.py` | SHA-256 `198ed7c9…`; self-test `examples/protocol_card_sample.csv` → `examples/protocol_card_sample.expected.json` |
| L19 | `p5/_audit_l19_column_width.py` | SHA-256 `ecb08875…`; output `p5/_audit_l19_column_width.json` |
| L20 | `p5/_audit_l20_comparator_width.py`; `p5/_audit_l20_gate_summary.py` | Outputs `_audit_l20_cells.json`, `_audit_l20_comparator_width.json`, `_audit_l20_gate_summary.json` |
| L21 | `p5/_audit_l21_gold_raw.py` | Output `_audit_l21_gold_raw.json` |
| L22 | `p5/_audit_l22_oracle.py` | Outputs `_audit_l22_oracle.json`, `_audit_l22_width7_cells.json` |

The C1–C4 files are working records rather than separate reports: the
manuscript quotes the specific facts, and these files are where they were
recorded. Filenames and SHA-256 values for the core and main-run files are
listed in `p5/artifact_manifest.json`.

## Files intentionally not redistributed

- HARE, BIRD and Spider database files (`DB_raw/`), which remain at their
  official download locations under their upstream licences.
- API credentials and raw provider configuration (none were stored in the
  package).
