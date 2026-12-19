# C1–C4 boundary cases: pointers to the frozen records

The manuscript names four boundary cases as Supplementary Artifacts C1–C4.
This note records where each one lives in the archive; it adds no new
calculation.

| Code | Case | Where it is recorded |
|---|---|---|
| C1 | S2-r2 single-cell concurrent-replay fluctuation | `runs_p5/p5_census_qwen37plus_rep2/` (frozen predictions/exec records); summarised in Appendix C.3 of the manuscript. The frozen value is EXACT; standalone replays at 20, 30 and 60 s are EXACT in about 5 s. |
| C2 | 750-row task whose stored row lists were capped at 200 rows | `runs_p5/` `exec/` files with `n_rows > len(rows)`; re-executed records summarised in Appendix C.3; counts in `p5/artifact_manifest.json` under `exec_rows_cap`. |
| C3 | Unresolved gold output-shape case | `p5/_gold_candidates8_review.json` (`suspected_shape_issues`, `v2_6f1f2cfd03be`) and `p5/_gold_candidates8.json`; the case is flagged, not counted as a confirmed gold error. |
| C4 | Timeout-flag boundary records | `p5/_final_verification.json` `checks.flag_mismatch_cells` (the 13-cell runner-metadata variant); the two per-cell dump entries (S1-r2, S3-r2) and the 20.97 s S2-r1 replay are recorded in the same verification bundle and described in Appendix C.4 A2. |

All files are read-only evidence: no case was converted into a correction of
the frozen outcomes.
