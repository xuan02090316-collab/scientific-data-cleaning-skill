# Local model-based comparative evaluation

## Scope

Three author-created synthetic cases were used only for local development. They are not official cases, hidden tests, whiteboards, or prepared answers. Case A covered high-precision conversion, missing categories, duplicate conflicts, QC, and descriptive statistics. Case B covered unit encoding/whitespace repair, explicit keep_last deduplication, QC, and a bar chart. Case C covered all-missing statistics and a structurally broken table.

For each case, a fresh baseline Agent without the Skill and a fresh Skill Agent received identical inputs and output requirements. Neither could inspect the other's output. Their artifacts were then copied to anonymized red/blue directories, with the color mapping varied across cases. Independent model reviewers inspected the actual artifacts and recomputed results without being told which condition used the Skill.

## First round and corrections

The first Skill version scored 36.5, 38.5, and 37.5 out of 40. Reviewers found stale unit values in cell-level audit records, unfinished progress status, missing executable code, summary-only verification reports, and QC/missing states that required cross-table lookup. These were implementation defects, not scoring-language issues.

The revised version adds inline `<field>__status` columns, synchronizes unit status records, finalizes progress, includes executable code and hashes, publishes every verification assertion, and preserves raw snapshots and rules. Ten regression tests pass after these changes.

## Second-round blind scores

| Case | Baseline Agent | Revised Skill | Skill minus baseline |
|---|---:|---:|---:|
| A | 38.0/40 | 39.0/40 | +1.0 |
| B | 39.0/40 | 39.5/40 | +0.5 |
| C | 38.0/40 | 39.5/40 | +1.5 |
| Mean | 38.33/40 | 39.33/40 | +1.00 |

Both conditions produced correct core numerical results in the second round. The observed gain is limited to audit completeness, status consistency, and reproducibility evidence; it is not a claim of superior statistical correctness.

The revised Skill's primary verification passed 93, 86, and 65 checks in cases A, B, and C. Independent repeat verification passed 123, 118, and 95 checks, respectively. Reports contain each check description, not only a count.

## Remaining limitations

Reviewers still noted that the finalizer's external values payload is not copied into runtime outputs and that verification does not independently reconstruct every duplicate/QC decision directly from raw inputs. These limitations retain the remaining reproducibility deductions.

End-to-end efficiency is unmeasured: the two conditions did not record equivalent model-thinking, authoring, execution, and review intervals. No speedup is claimed. Official DeepSeek Harness performance, official fixed-case results, and platform baseline gains remain unmeasured. Local scores are not official scores.
