# Local model-based comparative evaluation

## Scope

Three author-created synthetic cases were used only for local development. They are not official cases, hidden tests, whiteboards, or prepared answers. Case A covered high-precision conversion, missing categories, duplicate conflicts, QC, and descriptive statistics. Case B covered unit encoding/whitespace repair, explicit keep_last deduplication, QC, and a bar chart. Case C covered all-missing statistics and a structurally broken table.

For each case, a fresh baseline Agent without the Skill and a fresh Skill Agent received identical inputs and output requirements. Neither could inspect the other's output. Their artifacts were copied to anonymized red/blue directories, with the color mapping varied across cases. Independent model reviewers inspected the actual artifacts and recomputed results without being told which condition used the Skill.

## Development rounds

The first Skill version scored 36.5, 38.5, and 37.5 out of 40. Reviewers found stale unit values in cell-level audit records, unfinished progress status, missing executable code, summary-only verification reports, and QC/missing states that required cross-table lookup. The second version corrected these defects and averaged 39.33/40 against 38.33/40 for the fixed baseline.

The third version preserves the final values payload, evidence pointers, and finalization hashes. Its verifier independently reconstructs duplicate retention, missing counts, and QC decisions from raw inputs. It also delivers repeat-verification reports with the final artifacts.

## Third-round blind scores

| Case | Baseline Agent | Revised Skill | Skill minus baseline |
|---|---:|---:|---:|
| A | 37.5/40 | 39.5/40 | +2.0 |
| B | 38.0/40 | 39.5/40 | +1.5 |
| C | 39.0/40 | 39.5/40 | +0.5 |
| Mean | 38.17/40 | 39.50/40 | +1.33 |

Both conditions produced correct core numerical results. The observed gain is limited to raw snapshots, field/cell audit completeness, machine-readable result evidence, executable code, and independent verification. It is not a claim of superior statistical correctness.

Primary verification passed 129, 115, and 83 checks in cases A, B, and C. After the blind review, repeat reports were copied from the work directory into the final outputs and the complete cases were regenerated with the final scripts; repeat verification passed 163, 151, and 117 checks. All 12 script hashes in the three final outputs match the current submission scripts. The Skill workflow now explicitly saves `repeat_verification.json` in the deliverable output. Null output fields may also carry evidence pointers to the corresponding null JSON values.

## Same-protocol end-to-end timing

Fresh baseline and Skill Agents recorded start time before reading any material and end time after all processing and verification. Skill time includes reading the Skill, writing the specification, executing clean/finalize/verify, and repeat verification. Baseline time includes reading, authoring code, execution, and its own verification.

| Case | Baseline seconds | Skill seconds | Skill change |
|---|---:|---:|---:|
| A | 252.562 | 201.102 | 20.4% faster |
| B | 170.453 | 213.984 | 25.5% slower |
| C | 184.428 | 174.660 | 5.3% faster |
| Arithmetic mean | 202.481 | 196.582 | 2.9% faster |
| Median | 184.428 | 201.102 | 9.0% slower |

Two of three Skill runs were faster, but one was substantially slower. With three paired measurements and opposite mean/median directions, this is preliminary, direction-inconsistent efficiency evidence, not a demonstrated stable speedup.

## Automated tests and maintenance

Fourteen regression tests pass, covering true zero, no imputation, unit semantics, high precision, duplicate raw values, descriptive statistics, output-contract types and evidence, null evidence, failed tables, empty/all-missing data, JSON input, corrupt UTF-8, SQLite read-only/row/time guards, 2,000-row processing, and repeatability.

The package includes an MIT license, changelog, Python compatibility statement, and public GitHub work link. The tested runtime is Python 3.13.16 on Windows; core scripts use the standard library and target the Linux `/app` runtime.

## Version 2.2.0 after official Attempt 181666

Version 2.1.0 scored 72/100 officially. Version 2.2.0 adds 24 passing regression tests for reproducible defects not covered by the earlier synthetic cases. It also introduces a shared-budget one-command pipeline and preserved repeat artifacts.

A new cold-start case D required JSON-native high precision, unit-converted duplicate keys, ND handling, and a JSON number mean. The fresh Skill Agent completed it in 165.156 seconds; the fresh baseline Agent took 315.890 seconds. After final regeneration, primary verification passed 91 checks and repeat verification 127 checks. The repeat manifest contains 21 verified files. Independent final review scored the case 39.5/40 and found no reproducible blocker. This single pair does not establish a stable efficiency gain or an official score improvement.

## Remaining limitations

The local cases are author-created and small in number. Official fixed cases, official DeepSeek Harness behavior, broad external adoption, very large datasets, and all possible encoding/permission failures remain unmeasured. The efficiency sample is insufficient for a stable gain claim. These are evidence boundaries rather than defects that can be truthfully closed by adding prose.
