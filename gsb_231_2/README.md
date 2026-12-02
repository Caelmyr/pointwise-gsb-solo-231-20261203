# GSB solo 231_2 — 圆柱镜明信片 1 mm 粗点印样订正包

订单：在 MirrorDesk 内置 **Original postcard artwork**（`mirrordesk/samples/01-target.png`）上，
沿用通常的设计视点、纸幅（244.5×206.5 mm）与圆柱镜（r=30），打印点距 **1 mm**；
只处理原稿零基坐标 **y64 / y65 / y66 三行、x44–51 含两头**（24 个原点）。

## 结论（已由 `solver/validate_artifact.py` 从交付文件独立复验通过）

- 24 个原点经项目自有光学链（设计相机 → 圆柱反射 → 纸面相）落到 **245×207** 的实际 1 mm 纸格上，
  共涉 **17 个实体格**；其中 4 个格（`(76,106)`、`(78,105)`、`(80,104)`、`(82,103)`）
  各有一个 y64 原纸点与一个 y65 原蓝点共格。
- 采用**白口优先**解：4 个冲突格一律印原纸色 RGB `(247,235,194)`；其余 13 格按原码印纸/蓝
  （蓝 `(23,77,118)`）。每个实体格只有一种实色，冲突格只用原纸色或原蓝。
- 三条最低条件：
  - y64 白口保下 x44–51 全部 8 个原纸点，最长连续 **8 ≥ 5**；
  - y65 蓝边保下 x44/46/48/50 共 **4 ≥ 4**（x45/47/49/51 四个共格蓝点让给同格纸色，记为失掉）；
  - y66 内侧横画 x44–51 **8/8 全蓝**，8 个格 8-邻接连通整段。
- 共保下 **20** 个原位、失掉 **4** 个原位：`(45,65)、(47,65)、(49,65)、(51,65)`，
  逐格原因见 `留样报告.md` 第 8 节与 `record/retention-record.json` 的 `lost_origins`。
- 相对当前 app 生成的 1 mm 印样，实际仅改 3 格颜色：`(78,105)`、`(80,104)`、`(82,103)` 蓝→纸
  （`(76,106)` 当前已是纸色）；其余像素与原 Metric print sheet 一致。

## 独立原照实证（`04-independent-return.png`，已知机位/纸位）

使用前端内置练习位（`static/survey.js`：眼位 `[9,-143,109]`、`live_sheet dx=2.5 dy=-3`，
与我用结构对齐独立拟合的偏移一致）反演：

- 24 个落点全部在探测器支持区内；支持掩码唯一黑块（728 px，x184–211/y142–167）在 A 与红圆之间，
  **不覆盖本单任何落点**——无“罩住待补”。
- 16 个 y65/y66 蓝原点在回照中均读到照明后蓝码 `[20,66,102]`，对蓝原码每通道最大差恰为 16；
  6 个 y64（x44–49）读到压暗纸色 `[213,203,167]`，由两原码锚定的统一增益 ×0.861 还原后正中纸码。
- y64 的 x50/x51 映射点压在白口/蓝边交界的相邻蓝像素（`boundary_edge_sample_on_adjacent_ink`）：
  04 原照 y151 行自身的纸色连续段为 x154–161、y152 起全蓝，属换机位+移纸后的边界像素化采样，
  不是实际不符。名义原照 `03`（设计机位零移）对照读数纸 `[233,222,183]`（Δ≤14）、
  蓝 `[22,73,111]`（Δ≤7），直接落在 ±16 内。
- app 原生 `reflection-receipt` 全图口径在 tol=16 下仍 `eligible=false`（全图照明级与覆盖门槛），
  其摘要存于 `evidence/app_receipt_tol16_summary.json`；本单的签收依据是逐原点实证而非全图相合。

## 文件

| 路径 | 内容 |
|---|---|
| `留样报告.md` | 中文完整留样/签收说明（落点、冲突、16 种枚举与 Pareto 取舍、保/失原位、原照实证） |
| `proof/print-proof-pitch1.png` | **可实打印样**：245×207 格 PNG（含 app 标准套准十字，与 “Make the metric print sheet” 下载件同构） |
| `proof/print-proof-pitch1-clean.png` | 无套准标记的纯格印样（核对/出图用） |
| `proof/print-proof-pitch1.pdf` | 实际尺寸 PDF，MediaBox 693.071×585.354 pt = 244.5×206.5 mm，内嵌 245×207 图，100% 打印 |
| `record/retention-record.json` | 机器可读完整留样：参数、24 落点、17 格、4 冲突对、16 枚举、采用决策、kept/lost、双原照读数、app 纸站采样 |
| `record/retention-origins.csv` | 逐原点表（落点 mm/格、采用色、kept/lost、04 照面坐标/原色/中位色/增益还原色/判定） |
| `evidence/` | 前后预览对比、决策格图、回照标注、app receipt 图与摘要、当前 1 mm 印样等 |
| `solver/solve_order.py` | 可重跑求解+出样脚本（仅用本仓 `mirrordesk` 与 Pillow/numpy/scipy） |
| `solver/validate_artifact.py` | 从交付文件独立复验全部门槛与记录一致性（`python3 solver/validate_artifact.py`） |
| `solver/seed_studio.py` | 把内置教学工作室与两条已保存 findings（pitch1 press-sheet、练习位 reflection-receipt）写入 `studio-data/` |
| `studio-data/` | 可被 MirrorDesk 使用的 `MIRRORDESK_DATA`（含 demo 工作区与结果，见 `GSB231_2_SEEDED.json`） |
| `MANIFEST.json` | 交付文件 sha256 清单 |

## 复现

```bash
# 1) 重新求解并生成全部交付物（写回本目录）
python3 /workspace/gsb_231_2/solver/solve_order.py
# 2) 从交付 PNG/PDF 独立验收
python3 /workspace/gsb_231_2/solver/validate_artifact.py
# 3) （可选） seeded studio：用本目录作为数据根启动 MirrorDesk
MIRRORDESK_DATA=/workspace/gsb_231_2/studio-data \
MIRRORDESK_BIND=127.0.0.1 MIRRORDESK_PORT=20634 \
  python3 -m mirrordesk.web   # 在 /workspace 下运行，或 PYTHONPATH=/workspace
```

打印时 PDF 选“实际大小/100%”；每格对应约 1 mm（x 0.99796 / y 0.99758 mm，app `print_pitch_mm=1`
按 `ceil(幅宽/点距)` 取 245×207 格的既有实际格距）。
