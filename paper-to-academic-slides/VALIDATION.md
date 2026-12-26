# 本地合成验证记录

## 范围与诚实性

本记录验证 Skill 的文本结构、脚本可执行性、失败检测和简单端到端链路。除特别注明的 V1 官方汇总结果外，所有用于测试的数值均为明确标注的合成数据，不是正式案例结果，不代表相对基础 Agent 的增益，也不是 V2 官方评分。验证使用的 PPTX/PDF/PNG 位于提交包之外；提交包只含文本。

## V2 修订依据与新增验证

V1 的正式 Attempt 181643 最终得分为 68/100，`harbor_errors: 0`，`outcome: partial`。逐案例日志未获访问权限，因此不将低分归因于某个未证实的技术原因。V2 采用完成度优先的修订：三阶段流水线、提前首次 deck/渲染检查点、自动部分结果更新、自动视觉审阅哈希及最多两轮实质修复。

V2 新增合成链路已实际执行：`prepare` 一次完成输入盘点、契约/早期结果初始化和 PDF 提取；`execute` 连续生成两页可编辑 deck、真实 PowerPoint PDF/两张 PNG、QA 0/0 和带当前哈希且 `performed=false` 的视觉骨架；实际查看两页后，`finalize --status complete` 返回 `valid: true`。首次执行还复现并修正了多 PDF 父目录传递错误；缺少裁剪图片时构建停止并保留部分结果。另一次独立 `prepare` 测试自动写入 8 个实际输入文件及其 SHA-256，避免 `sources` 漏填。恢复测试还覆盖了：视觉记录未完成后首次 complete 终审失败、补齐后直接重试成功；仅有早期结果时 partial 终审通过且不添加不存在的视觉链接；新 deck 渲染失败时撤销旧 PDF/PNG/QA/视觉链接；无效 PDF 记录 `pdf_extraction` 错误和来源哈希，替换为有效 PDF 后重跑 `prepare` 成功；QA 因畸形来源 JSON 崩溃后不保留旧 QA 链接，partial 终审仍通过；陈旧 `source_pages.json` 哈希会触发重新提取。V2 尚未运行官方隐藏案例，不宣称得分提升。

## 环境

- Windows；Python 3.13.16。
- `python-pptx` 1.0.2；Pillow 13.0.0；Matplotlib 3.11.2。
- 本机无 PyMuPDF，实际覆盖 Poppler `pdftotext`/`pdftoppm` 降级路径。
- Microsoft PowerPoint 16.0，通过 COM 执行真实 PPTX→PDF/PNG 导出。

## 已执行测试

| 测试 | 观察结果 |
|---|---|
| 静态结构 | Python AST、JSON、UTF-8、两项 YAML frontmatter 字段、文件数量/大小和无符号链接检查通过。 |
| 输入盘点 | 读取实际 case/task、文件哈希和 11 个默认模板版式；缺失输入返回非零；畸形 JSON 记录明确警告。 |
| PDF 降级 | 两页分页文本提取、低文本页字段、图注候选、按 `1-2` 页范围渲染和坐标裁剪成功；裁剪 sidecar 保留源哈希、页码、bbox 和图片哈希。 |
| 两页正向链路 | 证据计划→可编辑 PPTX→真实备注→PowerPoint PDF/两张 PNG→QA；最终为 0 错误、0 警告。 |
| 结果契约 | 初始化 6 个案例字段，原子更新后字段/类型、精确 `case_id`、实际输出路径、QA 和两页视觉审阅均通过最终验证。 |
| 起始 deck 单页编辑 | 三页起始 deck 仅编辑第二页，保留第一/三页；输出三页的证据页号精确为 `[1,2,3]`，每页均有来源行，输入哈希不变。 |
| 起始 deck 追加 | 保留三页并追加一页；输出四页的证据页号精确为 `[1,2,3,4]`。 |
| 4:3 无占位符版式 | 10×7.5 英寸页面使用比例化可编辑标题/正文；真实 PowerPoint 导出为保持原比例的 1600×1200 PNG，QA 为 0 错误、0 警告。 |
| 基础科学负例 | 伪造原句和无来源 `999 ms` 均被拒绝。 |
| 科学符号与单位负例 | `-12.5 ms`、`12.5 s`、备注伪造 `999 ms`、将同页样本数 `42` 错配为 `42 ms` 均被拒绝。 |
| 派生值 | `(12.5 - 10) / 10 * 100` 重算为 `25.0`；原句规范化对小数点和负号敏感；算术正确但含伪造操作数 `11` 的派生声明被拒绝。 |
| 科学计数法与单位 | `1e3` 与 `1e4` 可区分，`1e-3 s` 规范化为 `0.001 s`；`mL/L`、`ms/seconds` 可区分，未识别的数字+字母单位会触发人工核查警告。 |
| 无备注保留页 | 三页起始 deck 原本无备注，仅编辑第二页并为保留页补充真实备注；三页真实渲染后 QA 为 0 错误、0 警告。 |
| 非对称占位符 | 版式正文的 left/top/width 精确保留；继承自 layout 的几何被正确补全，未替换为通用栏宽。 |
| 来源负例 | 可见 `PDF p. 999`、`Fig. 999` 与证据映射不一致，以及无来源文件/页码/bbox 的科研图片，均被拒绝。 |
| 页数与时长 | 一页计划违反精确两页合同、60 秒计划违反 30 秒上限，均在保存前被拒绝；保留页漏填 `time_seconds` 也被拒绝，编辑和追加正向构建通过。 |
| 保留页缺失 | 三页起始 deck 只编辑第二页而未提供第一/三页证据时，构建器拒绝生成并指出缺失页 `[1,3]`。 |
| 契约负例 | 错误 `case_id` 与缺少 `sources` 字段均被最终验证拒绝。 |
| 输入覆盖防护 | `--out` 与 `--base` 相同时返回非零，输入模板哈希不变。 |
| 过期预览与视觉记录 | 同一计划重新生成 deck 后沿用旧 render record，QA 因 deck 哈希不一致而拒绝；最终 complete 验证也会拒绝未绑定当前 deck 哈希的旧视觉审阅。 |
| 真实视觉检查 | 查看两页正向渲染和 4:3 页面；未发现裁切、重叠或缺字。正向合成图的图注/坐标文字偏小，已记录为正式使用时应收紧裁剪或增大图区的限制。 |

典型命令形式如下，实际验证使用对应的本地合成路径：

```bash
python scripts/pipeline.py prepare --input <input> --work <work> --output-dir <output>
python scripts/pdf_evidence.py crop --pdf <synthetic.pdf> --page 2 --bbox 40 40 572 752 --out <work/assets/figure.png>
python scripts/pipeline.py execute --input <input> --work <work> --output-dir <output> --base <template.pptx> --renderer auto
# 实际逐页查看 PNG 并填写 visual_review.json 后：
python scripts/pipeline.py finalize --input <input> --output-dir <output> --status complete
```

## 触发与边界试验

- 应触发：“基于这篇 PDF 和给定 PPTX 模板制作 8 页组会汇报，并保留逐页证据与备注。”
- 应触发并进入降级/异常路径：“扫描版论文和 4:3 起始 deck 需要适配，部分公式只能裁剪。”
- 不应触发：“只润色这篇论文的英文摘要，不制作演示文件。”

## 未覆盖范围

未在本地测试 LibreOffice 渲染、PyMuPDF 路径、扫描件 OCR、复杂公式、加密 PDF、多母版品牌模板或三个官方隐藏案例；未测量 DeepSeek Harness 的端到端耗时与 64 请求内完成情况，也未进行基础 Agent 对照。科学 QA 是证据一致性筛查，不能替代对因果方向、归因、图表语义和视觉可读性的逐页判断。正式运行必须保留这些限制，并在目标环境重新执行相应测试。
