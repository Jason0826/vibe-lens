---
slug: shape-view
author: lead
created: 2026-12-10
---

# shape-view — 形状视图 v0.1

## 为什么改

用户原话：项目文件结构看不到、增删看不到、每个文件结构是否合适、函数该不该在这。
现在工具只有 import 图，回答不了"长什么样"。
设计稿：`docs/design/shape-view.md`（首稿被独立评审打回，已按意见改小、改名）。

## 影响面

- `src/vibe_lens.py`：轻量解析（Dart/TS/Python 函数边界）+ `build_shape()` + 四个榜（长文件 / 长函数 / 参数多 / 目录大）；
  `SCHEMA_VERSION` 7 → 8；`findings.shape` 新键；终端一段摘要。
- **不新增** `--structure-rules`、不做违规/阈值/认领（留给 v0.2）。
- `src/template.html`：新增「形状」面板（可折叠）+ `#selftest-shape` 钩子；改模板要过三张截图验收。
- 测试：自检 +6 条；变异 +1 条（函数行数改成常数 1，断言 4 必须红）。
- 既有面不动：`findings.structure`（环数据）、`diff_story`、MCP 稳定键。

## 验收判据

- 自检 6 条全绿（见设计稿 §验收线）；变异新增 1 条必须红；`node scripts/principles.mjs check` 11/11。
- koi 实跑：`shape.top.long_files` 有具体数字且与 `nodes[].lines` 对得上；截图可见树与函数卡。
- 单点：行数只有一个来源（`nodes[].lines`），页面/终端/JSON 三处不许出现第二个数。

## 不可逆决定

1. 新面叫 `findings.shape`（`structure` 已被环占用）；schema 7→8，跨版本 `--diff` 直接抛错（既有行为）。
2. 行数沿用 `nodes[].lines`；不新造"非空非注释行"口径。
3. v0.1 只报体量、不判违规；`confidence:"low"` 不进榜，且要有断言证明它不可被滥用（夹具 low=0、改坏解析器后 low 上升）。

## 对抗评审

已做（2026-12-10，独立评审者 `grill-structure`，新上下文只读）。结论：阻断 5 项，全部已修——
改名 shape、行数口径统一、跨版本行为如实写、违规与认领推迟、目录口径固定。
其"最小切片"建议被采纳：v0.1 只出 Top-N，不做违规。

## 未决问题

- 变量生命周期（v0.2）只做"声明→末次使用跨度"是否够？
- 生成物要不要在榜里单列（现在是"照算 + 标 generated"）？
