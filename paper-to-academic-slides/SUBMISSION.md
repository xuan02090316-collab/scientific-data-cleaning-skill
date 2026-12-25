# 论文转学术 PPT：证据约束的可编辑演示 Skill

## 好任务

科研论文以连续叙述组织论证，学术汇报则需要在有限时间内按页传递主张。直接压缩摘要或按正文顺序搬运段落，容易造成贡献主线丢失、图表错引、数值和单位失真、备注重复页面文字，以及模板溢出或导出崩版。本作品处理的是一个可复用的工作流问题：如何将实际论文、任务约束和指定模板转换为主线清楚、证据可追溯、可编辑且经过真实渲染检查的学术 PPT。

## 好作品

### 方案与关键流程

`SKILL.md` 指导 Agent 先读取实际案例，再依次完成：

1. **契约冻结**：提取 `case_id`、听众、时长、页数、模板、起始演示文件、软件要求及原始 `output_contract`。
2. **证据建账**：按 PDF 物理页提取文本与图注候选，区分本文结果、他人工作、方法、示意图和限制；记录原句、图表编号、条件和单位。
3. **页级重组**：以“问题—方法—关键证据—有边界的结论”为主线，每页设置一个主张，并将主张与证据一一关联。
4. **可编辑构建**：基于实际 PPTX 的母版、版式和占位符写入标题、正文、原始图表裁剪、来源行及真实 PowerPoint 备注。
5. **渲染与修复**：导出真实 PDF 和逐页 PNG，检查科学内容、主题保留、文本溢出、数字来源、备注、页数及预览完整性。
6. **结构化交付**：按原始输出契约写入 `result.json`，同时交付证据映射、构建清单、QA 报告和复现记录；失败或未完成时返回明确的部分结果。

### 文件与复用资源

- `SKILL.md`：触发条件、执行顺序、决策规则和完成标准。
- `scripts/input_survey.py`：输入文件、哈希、PPTX 版式/占位符及运行工具盘点。
- `scripts/contract_manager.py`：原始输出契约初始化、原子更新、字段/类型/路径和最终完成状态校验。
- `scripts/pdf_evidence.py`：分页文本、低文本页提示、图注候选、页面渲染和带坐标来源记录的图表裁剪。
- `scripts/deck_builder.py`：从审核后的 JSON 计划构建可编辑 PPTX，并生成 JSON/CSV 证据映射和清单；强制保留页证据覆盖。
- `scripts/render_deck.py`：通过 PowerPoint 或 LibreOffice 生成真实 PDF/PNG，记录版本、命令和新鲜度哈希。
- `scripts/qa_deck.py`：结构、证据原句、数字/单位、备注、派生值、裁剪来源、主题/母版/版式、页面边界及新鲜预览检查。
- `assets/`：页级计划、证据账本、结果和复现记录模板。
- `references/`：证据与叙事规则、运行与输出契约、渲染和异常处置。
- `examples/`：明确标注的合成接口示例，不是正式案例答案。
- `VALIDATION.md`：本地合成验证环境、命令、正反向结果、视觉检查和未覆盖范围。

### 输入与输出

输入为实际论文或科研材料、`task.md`、`case.json`，以及案例要求的 PPTX 模板或起始演示文件。输出以案例契约为准；默认包括可编辑 PPTX、页级证据映射、PDF、逐页 PNG、构建清单、渲染新鲜度记录、QA 报告、逐页视觉审阅、复现记录和含状态/来源/不确定性/修改记录的 `result.json`。

### 依赖与调用条件

- Python 3.10+；构建 PPTX 需要 `python-pptx`，图片尺寸与 PNG 检查需要 Pillow。若运行环境允许安装依赖，使用 `python -m pip install "python-pptx>=1.0,<2" "Pillow>=10,<14"`；已有受控环境应保留其指定版本，不擅自升级。
- PDF 处理优先使用 PyMuPDF，可选安装为 `python -m pip install "PyMuPDF>=1.24,<2"`；无 PyMuPDF 时使用 Poppler `pdftotext`/`pdftoppm` 和 Pillow 的已测试降级路径。
- 真实 Office 渲染优先使用案例指定工具；无指定工具时由 `render_deck.py` 选择 Windows PowerPoint 或 LibreOffice/`soffice`。渲染器不可用时应保留可编辑文件并返回 `partial`，不得声称已完成导出检查。
- 本地验证版本为 Python 3.13.16、`python-pptx` 1.0.2、Pillow 13.0.0、Matplotlib 3.11.2、Poppler 和 PowerPoint 16.0。其他版本需在目标环境重新运行合成测试。
- 所有脚本接受显式输入和输出路径；不需要账号、网络服务、模型 API 或作者个人文件。

典型调用如下，实际文件名以输入盘点为准：

```bash
export SKILL_ROOT=/skills/weekly-skill
python "$SKILL_ROOT/scripts/input_survey.py" --input /input --work /app/work
python "$SKILL_ROOT/scripts/contract_manager.py" init --case /input/case.json --task /input/task.md --work /app/work --output-dir /app/output
python "$SKILL_ROOT/scripts/pdf_evidence.py" extract --pdf /input/paper.pdf --out /app/work/paper
# Agent 阅读实际来源，建立证据账本并审核 /app/work/deck_plan.json。
python "$SKILL_ROOT/scripts/deck_builder.py" --plan /app/work/deck_plan.json --task-contract /app/work/task_contract.json --base /input/template.pptx --out /app/output/presentation.pptx --evidence-map /app/output/evidence_map.json --manifest /app/output/deck_manifest.json
python "$SKILL_ROOT/scripts/render_deck.py" --deck /app/output/presentation.pptx --pdf /app/output/presentation.pdf --png-dir /app/output/previews --record /app/output/render_record.json --renderer auto
python "$SKILL_ROOT/scripts/qa_deck.py" --deck /app/output/presentation.pptx --plan /app/work/deck_plan.json --task-contract /app/work/task_contract.json --evidence-map /app/output/evidence_map.json --base /input/template.pptx --source-dir /app/work/paper --task-md /input/task.md --pdf-preview /app/output/presentation.pdf --png-dir /app/output/previews --render-record /app/output/render_record.json --out /app/output/qa_report.json
# Agent 实际逐页查看 PNG，填写 visual_review.json，并原子更新 result.json 后：
python "$SKILL_ROOT/scripts/contract_manager.py" validate --case /input/case.json --result /app/output/result.json --output-dir /app/output --qa-report /app/output/qa_report.json --visual-review /app/output/visual_review.json --deck /app/output/presentation.pptx
```

### 最小合成接口示例

输入示例为 `examples/synthetic_case.json`，示意输出为 `examples/synthetic_result.json`；两者均标记 `synthetic_example: true`。示例仅展示接口、状态与文件链接形式，不包含科学结论，不代表正式案例运行结果。页级计划的占位输入格式见 `assets/deck_plan.template.json`。

### 适用范围与限制

适用于需要忠实保留论文证据的组会、文献汇报、会议报告和答辩演示。它不代替论文精读，不自动产生新的科研结论，也不应将原始图表像素当作可编辑数据图表。扫描件 OCR、复杂公式、加密 PDF、非常规模板和缺失字体可能需要人工确认；自动溢出检测是启发式筛查，不能代替逐页渲染审阅。维护时应同步更新 `SKILL.md`、脚本、模板和本说明，并通过合成正反向测试。

## 好效果

本作品的质量增益机制包括：证据账本先于页面大纲、每页主张与定位绑定、原始图表坐标裁剪、模板主题/母版/版式一致性检查、真实备注写入、数字/单位与原句回查、派生值重算，以及可编辑文件和新鲜真实预览的成对交付。效率增益来自确定性的输入盘点、输出契约、PDF 提取、PPTX 构建、统一渲染和 QA 脚本，减少 Agent 重复编写易错的 Office/XML 操作。`VALIDATION.md` 记录了两页正向链路、三页编辑、四页追加、4:3 真实渲染及多组负向测试的实际结果与未覆盖范围。

公平对照应在相同输入、模板、软件版本、页数和预算下，对不加载 Skill 与加载 Skill 的结果使用同一评分表，记录科学错误数、证据缺失页数、模板违规数、需人工修改页数和端到端耗时。本提交不包含组织方隐藏案例结果，不宣称官方分数或相对基础 Agent 的实测提升；本地验证仅用于证明脚本可运行、失败可检测和输出结构可复核。
