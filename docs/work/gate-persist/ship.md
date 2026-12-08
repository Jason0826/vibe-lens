# ship — gate-persist

## 交付证据

| 事项 | 命令 | 结果 | 时刻 |
|---|---|---|---|
| 先红（把落盘挪回门之前） | `python test/self_check.py` | 1 条 FAIL：`语法门结果落进 findings.json（不是只活在内存）  (<缺 _gate 键>)` | 2026-12-08 16:34 |
| 后绿（正确顺序） | `python test/self_check.py` | 210 PASS / 0 FAIL，退出码 0 | 2026-12-08 16:35 |
| 版本对账 | 同上（自检内置） | `VERSION` = `CHANGELOG` 顶部 = 0.6.8 | 2026-12-08 16:35 |
| 独立复现先红 | 用 `git show HEAD:src/vibe_lens.py` 的 `scan()` 跑夹具 | 内存有 `_gate`、磁盘没有该键 → 断言 FAIL | 2026-12-08 16:39（review-3 实测） |

## 数字与复算

- **210**：`python test/self_check.py` 的 PASS 行数（复算命令即上行；取数时刻 2026-12-08 16:35）。
  基线 209（v0.6.7）+ 本单 1 条。
- 复算落盘：`python -c "import json;print(json.load(open('out/koi/findings.json'))['_gate']['status'])"`（重扫后应为 `ran`）。

## 回滚

`git checkout -- src/vibe_lens.py test/self_check.py CHANGELOG.md`，并把 `VERSION` 退回 0.6.7；
没有数据迁移，产物重扫即可。

## 例外记录（原则 49）

1. **提交方式**：代码改动已提交为 `193dc42`（v0.6.8，只含本单的三个文件 + 工作单）。
   提交时用选择性暂存（`-U0` 补丁只取本单的 hunk），因为另一会话的 MCP 改动当时未提交、
   且与本单改动在同一段代码里相邻；它的改动留在工作区，由它自己提交。
2. **`docs/state.md` 版本头**：`:3` 与 `:186` 已改成 0.6.8 / 210 项，随第二条提交落盘
   （第一次编辑在暂存/恢复过程中被覆盖，已重做）。
3. **范围外的未跟踪文件**：`docs/design/*.md`、上一张单的 `review.md`/`session.json` 属其他工作，不计入本单。

## 交接

- 代码与断言已完成、自检绿（在我的改动在场时 210/210）。
- 提交时机：等 `src/vibe_lens.py` 上没有其他在途改动（`git status` 只剩本单四个文件）再一起提交。
- 提交说明建议：`v0.6.8：语法门结果落盘（_gate 进 findings.json）+ 一条可控的断言`。
