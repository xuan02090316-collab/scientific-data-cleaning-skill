# 示意输出（人工合成接口示例，非正式案例结果）

运行 `run_example.py` 后，`result.json` 应具有下列结构。下列文字仅说明字段和状态；数值、哈希和文件清单必须由实际运行生成，不得复制到正式案例。

```json
{
  "case_id": "synthetic-interface-example-not-official",
  "status": "success",
  "cleaned_table": "cleaned.csv",
  "statistics": "statistics.json",
  "figure": "groups.png",
  "report": "report.md",
  "main_result": "由实际合成数据计算的分组描述摘要",
  "sources": [
    {"path": "examples/measurements.csv", "sha256": "运行时计算"}
  ],
  "uncertainty": [
    "合成示例仅验证接口，不支持科研推断"
  ],
  "change_records": [
    {"stage": "deduplicate", "rule": "完整行精确重复时保留首行"}
  ]
}
```

预期产物为 `cleaned.csv`、`duplicates.csv`、`outliers.csv`、`statistics.json`、`groups.png`、`plot.py`、`report.md`、`audit.json`、`result.json`。可复跑的完整分析入口是 Skill 中的 `examples/run_example.py`。若绘图库不可用，应生成其他可独立完成的产物、将状态改为 `partial`，并明确缺少图形预览。
