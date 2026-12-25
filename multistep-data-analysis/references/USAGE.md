# 使用与方法说明

## 适用条件与边界

适用于具有实际文件或 SQLite 输入的科研数据分析，尤其是需要清洗、统计、SQL、作图和可复核报告的任务。Agent 必须能读取 `/input`、写入 `/app/work` 和 `/app/output`，并能运行 Python 3。核心预检、审计和结果校验只使用 Python 标准库。示例绘图需要 Matplotlib；进阶推断统计可使用案例环境实际提供的 NumPy/SciPy/pandas，但必须先核实导入与版本。没有所需库时保存中间结果并说明限制，不伪造检验。

本 Skill 不替代任务特定的数据字典、领域判断或人工确认，不自动决定哨兵缺失值、不自动合并冲突记录，也不保证观察性数据具有因果解释。

## 标准调用

设 `SKILL_DIR` 为加载后的 Skill 目录，逐条执行：

```bash
# 先读 case、任务和数据字典；有显式模式时添加 --schema-config /app/work/schema_config.json
python "$SKILL_DIR/scripts/preflight.py" --input /input --work /app/work
python "$SKILL_DIR/scripts/init_result.py" --case /input/case.json --output /app/output
# 创建 analysis_plan.md 和审计台账，再运行案例特定的最终分析脚本。
python "$SKILL_DIR/scripts/validate_result.py" --case /input/case.json \
  --output /app/output --report /app/work/final_validation.json --write-manifest
```

预检成功返回 0；输入为空或文件剖析失败时仍写出诊断，但返回非零。结果校验返回 0 仅表示结构和证据路径合格，不表示统计结论正确或任务一定为 `success`。任何校验错误都必须修正后重跑。初始化器拒绝覆盖已有 `result.json`，正式重跑应使用新的工作/输出目录或先保留旧版本。

## 显式表格模式

`.txt` 默认按说明文本读取；`.csv`、`.tsv`、`.tab`、`.data` 默认按分隔表读取。自动表头检测会保护数值型首行，但只产生警告性假设。数据字典声明无表头时，必须提供字段名，例如：

```json
{
  "files": {
    "measurements.data": {
      "kind": "delimited",
      "header": "absent",
      "columns": ["sample_id", "group", "value"],
      "delimiter": ",",
      "expected_rows": 12,
      "missing_tokens": ["", "NA"]
    }
  }
}
```

将文件保存为 `/app/work/schema_config.json` 并传给 `--schema-config`。键是相对于 `/input` 的 POSIX 路径。`header` 可为 `present`、`absent` 或 `auto`；只有无表头时使用 `columns`。`expected_rows` 只能来自任务或字典，不是预填答案；不一致时预检失败。若纯文本被误命名为表格，可用 `kind: "text"` 覆盖。未消除自动表头警告前不得开展正式分析。

## 输入与输出

预检输入为一个目录，递归处理其中非符号链接文件；输出包括：

- `/app/work/raw_snapshot/`：原始文件副本；
- `/app/work/preflight.json`：case 元数据、输出契约、源文件 SHA-256、CSV/JSON/SQLite 模式、环境和逐文件状态。

正式分析输出以案例 `output_contract` 为准，通常包括 `result.json`、清洗表、统计 JSON/CSV、SQL、绘图代码与 PNG、报告、审计记录和 `manifest.json`。`result.json` 必须保留 `case_id` 和契约全部字段，并含 `status`、`sources`、`uncertainty`、`change_records`。产物路径优先使用 `/app/output` 内的相对路径；校验器会拒绝指向输出目录之外的路径。

`analysis_utils.py` 可被案例脚本导入。`AuditLog` 记录步骤、规则、输入输出数量、警告和产物哈希，恢复时以 `resume=True` 续写；`profile_records` 计算缺失、精确重复与数值摘要；`exact_duplicate_rows` 区分类型化数据中的 NULL、空字符串、数字和数字字符串；`iqr_flags` 仅标记异常而不删除；`group_descriptives` 计算 n、均值、样本标准差、中位数和范围；`holm_adjust` 对同一比较族校正 p 值。所有函数都应使用任务认可的缺失标记和列名。

SQLite 查询使用：

```bash
python "$SKILL_DIR/scripts/sqlite_query.py" --database /input/data.db \
  --sql /app/work/query_001.sql --output /app/output/query_001
```

每次只执行一个查询，输出目录必须为空或不存在。`query.sql`、`rows.csv` 和 `query_result.json` 保留 SQL、行数、数据库哈希及错误；查询失败返回 2，不能以失败目录冒充成功结果。

## 失败与恢复

| 情况 | 处置 |
|---|---|
| 材料缺失 | 列出实际检索路径和缺失名称，保留契约字段，状态为 `partial` 或 `failed` |
| 编码/类型错误 | 保留原值与行号，说明尝试的编码或转换，不用替换字符静默通过 |
| 空表 | 明确区分零行输入与过滤后零行，停止无意义的统计并保留模式 |
| 列缺失 | 报告期望列、实际列和受影响分析，不按相似列名擅自替换 |
| 键冲突/连接失败 | 保存冲突键或未匹配键，说明连接粒度和行数变化 |
| 除零/小样本 | 将对应统计量置为 null 并说明原因，不填 0 |
| SQLite 连接/权限/SQL 失败 | 使用只读连接，保存 SQL、数据库哈希和原始错误，继续其他可独立部分 |
| 绘图失败 | 保存绘图数据和代码，说明缺少预览，不声称已生成图 |
| 统计前提不满足 | 改用设计与数据支持的方法，或限制结论并给出诊断 |
| 时间不足 | 保留最近有效检查点和所有契约字段，状态设为 `partial`，列出未完成项 |

恢复时从 `/app/work` 的最近有效检查点继续，不重复覆盖原始快照。重跑后更新受影响产物及其哈希。

## 最小合成示例

示例仅演示接口，不是组织方正式案例或参考答案：

```bash
python "$SKILL_DIR/examples/run_example.py" --output /app/work/example-output
python "$SKILL_DIR/scripts/validate_result.py" \
  --case "$SKILL_DIR/examples/case.json" --output /app/work/example-output \
  --report /app/work/example-validation.json
```

`examples/measurements.csv` 是人工构造数据，含一个精确重复、一个缺失值和一个极端值。示例脚本只删除明确演示的精确重复，保留缺失并仅标记异常。`examples/EXPECTED_OUTPUT.md` 给出示意结构；实际数字以运行产物为准。

## 版本、安装与维护

作品版本为 `1.0.0`。核心脚本要求 Python 3.10+，仅使用标准库；合成示例绘图要求 Matplotlib 3.7+，本次在 Python 3.13.16、Matplotlib 3.11.2 上验证。正式评测无需安装核心依赖，将完整 Skill 放在组织方指定目录即可。独立使用绘图功能时可运行 `python -m pip install "matplotlib>=3.7,<4"`；NumPy、SciPy、pandas 仅作任务特定的可选分析依赖，版本必须记录于实际运行证据，不由本 Skill 静默安装。

维护时应保持 `SKILL.md`、示例和实际脚本同步；修改清洗、统计或契约逻辑后，必须重跑正常示例、无表头、缺字段、内联 SQL、空输入和 SQLite 失败测试。已知边界包括：自动表头只是启发式、旧式 `.xls` 需环境提供相应读取工具、通用函数不能替代实验设计判断。问题记录应包含输入模式、最小失败样例、实际版本和修复后的回归结果。

## 提交前自查

确认 Skill 只含 UTF-8 文本资源，无符号链接、凭证或正式案例答案；检查所有引用路径。用合成示例跑通后，再测试空输入、缺列或缺字段等失败情况。正式运行时核对每个契约字段、报告数字与统计文件、图形数据与清洗表、源哈希与快照，以及行数守恒。公开 GitHub 链接是可选附加项，未提供有效链接时不得填写占位地址。
