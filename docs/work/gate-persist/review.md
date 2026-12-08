# review：gate-persist

- 评审者：review-3（**独立上下文、只读**；输入只有 `docs/work/gate-persist/shape.md`、仓库快照和命令输出，没有作者自辩）
- 评审时间：2026-12-08 16:38–17:00（Asia/Shanghai）
- 被审快照：HEAD `f9879e0` + 未提交的 6 个文件。**评审期间工作区在变**：
  - 16:38 我取到的 diff 是「3 个文件 + 新增工作单」，`src/vibe_lens.py` 只动了 2 处（`VERSION`、`scan()` 尾部换顺序）。
  - **16:41:18 起**另一会话在 `src/vibe_lens.py`、`test/self_check.py` 里写 MCP 实现（`mcp` 出现 0 → 42 次，
    `src` diff 由 6 行涨到 158 行，`test` 由 9 行涨到 83 行；`--mcp` 在 HEAD 里**一次都没出现**）。
  - 所以下面的「范围」判定对应 16:38–16:40 的快照；16:49 之后的重扫数字只用来证明工作区不是干净提交面。

## 范围对比

**说好要改的**（`shape.md:14-19`）：`src/vibe_lens.py` 换「写 findings.json」与「跑 js_gate」的顺序；
`test/self_check.py` 加 1 条断言；`CHANGELOG.md` + `VERSION` 0.6.7 → 0.6.8；不改判据、不碰图算法；
页面里嵌的 findings 仍不含 `_gate`。

**实际改了**（16:38 `git status --porcelain` + `git diff`）：

在范围内：

- `src/vibe_lens.py`：两处，且只有两处——`VERSION`（:24）与 `scan()` 尾部（:2897-2901，写页面 → 跑门 → 落盘）。
  判据、图算法、`SCHEMA_VERSION`、`src/template.html` 一个都没动（判据/图算法根本没变化，`SCHEMA_VERSION`
  仍是 7：本次只换落盘时机，findings 的形状没变，不该升版本）。
- `test/self_check.py`：两处——把 fixture 产物目录留住（:33-34）、加 1 条断言（:107-111）。
- `CHANGELOG.md`：只加 [0.6.8] 一节（:6-15）。

范围外（**不是「顺手改别的」到判据上，但确实不是本单的改动**）：

- `docs/state.md:172-175`：把 js_gate 缺 node 那条挂账销账并写「订正」——这是上一张单 `js-gate-missing-node` 的尾巴。
- `docs/work/js-gate-missing-node/review.md`（+190/-136）：`review-2` 的第二轮评审（文档里自述 15:35–15:50），
  与本单无关。
- `docs/work/js-gate-missing-node/session.json`：`state` active → done，同上一张单的 loop 记账。
- `src/vibe_lens.py`、`test/self_check.py` 里 **16:41 之后**长出来的 MCP 实现（另一会话，未收工）。

**不计入的**：`docs/design/*.md` 已在 `f9879e0` 之前的三条 docs 提交里（`git status` 无未跟踪项），
本次 diff 里没有它们，按背景说明不算进范围——已核实。

结论：**不是只有那 3 个文件**。本单自身没越界（代码只碰了该碰的两处），但工作区里同时躺着上一张单的
3 个文档尾巴和另一会话未收工的 MCP 改动。

## 客观项

### 1. 先红是否可复现：**可复现，断言写对了**

断言在 `test/self_check.py:107-111`：它**从磁盘**读 `_fixture_out/findings.json`，判 `_gate.status == "ran"`；
而落盘在 `src/vibe_lens.py:2901`，门的调用在 `:2900`、页面写在 `:2897`。也就是说：落盘只要早于门一步，
磁盘上那份就不可能带 `_gate`（`_gate` 是 2900 才赋进 `findings` 的）。

实测复算（16:40，不读作者自述，直接拿 HEAD 的 `scan()` 跑夹具）：

```
命令：git show HEAD:src/vibe_lens.py → exec 成模块 → scan(testdata/fixture, 临时目录)
OLD HEAD  mem  _gate : {"status": "ran", "fails": [], "reason": null}
OLD HEAD  disk _gate : False
新断言结果           : FAIL | detail: <缺 _gate 键>
```

内存里 `_gate` 是 `ran`、磁盘上没有这个键——正好说明这条断言**不是**拿内存对象糊过去的（`self_check.py:104`
那条老断言在改与不改两种情况下都会过，这条才会咬住）。detail 也恰好是 CHANGELOG 里写的 `<缺 _gate 键>`。

另外核过：全仓只有 `src/vibe_lens.py:2901` 一处写 findings.json（其余命中都是 help 文本），
所以「先红/后绿」不会被第二处写盘悄悄救回去。

### 2. 顺序：**对，检的就是发的那一页**

`src/vibe_lens.py:2897` 写页面 → `:2900` `js_gate(那一页的路径)` → `:2901` 落 findings.json。
页面里的 `__FINDINGS__` 在 `:2889` 序列化，早于 `_gate` 赋值，所以嵌进去的 findings 不含 `_gate`。

实测（16:56，当前源码跑夹具）：

```
VERSION        : 0.6.8
page has _gate : False
disk _gate     : {"status": "ran", "fails": [], "reason": null}
mem == disk    : True
findings.json mtime >= 页面 mtime : True
```

附带风险排查：`js_gate`（`:1677-1702`）三条返回路径（missing / failed / ran）都不抛，所以「门抛错 →
findings.json 整份没落盘」这个新坑实际不存在；剩下唯一的抛点是 `Path.read_text` 读刚写出的页面，风险可忽略。

### 3. 版本对账：**两处都是 0.6.8，自检真的在查**

- `src/vibe_lens.py:24` `VERSION = "0.6.8"`；`CHANGELOG.md:6` `## [0.6.8] — 2026-12-08`。
- 自检 `test/self_check.py:982-993`：先断 semver，再把 CHANGELOG **顶部第一个** `## x.y.z` 的正则结果与
  `VERSION` 比相等——两处各写一遍会当场红，这是真检查，不是摆设（HEAD 上以 0.6.7 跑过同一条，PASS）。
- 一个措辞问题：仓里**没有** `VERSION` 文件（`Test-Path VERSION` = False），`shape.md:18` 的 "`VERSION`" 指代码常量。

### 4. 数字（210 PASS）：**成立**

- HEAD 基线重建（16:52，把 HEAD 的 `src` + `test/self_check.py` 一起 exec 跑）：**209 PASS / 0 FAIL / 退出码 0**
  （脚本自己打印 `SELF-CHECK PASS：全部断言通过`，无 `SystemExit`）。
- 本单加 1 条断言，且该条在作者树上实测 PASS（见下）→ **210 PASS / 0 FAIL / 退出码 0**，与 `shape.md:24` 一致。
- 需要记一笔排除：我 16:39 量到 211 PASS / **7 FAIL**，那 7 条全是 MCP 断言（另一会话 16:3x 加进来的 8 条，
  7 红 1 绿；HEAD 的 `self_check.py` 里 `mcp` 出现 0 次）。所以 211 = 210 + 1（它们那条绿），218 = 210 + 8。
  **与作者树无关**，已排除，不能拿来判本单。

## 阻断

无。

## 应改

1. **【提交前必做 · 范围】** 这 3 个文件不要跟本单同一个提交：`docs/state.md:172-175`、
   `docs/work/js-gate-missing-node/review.md`、`docs/work/js-gate-missing-node/session.json`。它们是上一张单
   `js-gate-missing-node` 的文档尾巴（review-2 15:35–15:50 的第二轮 + session 收尾），混进来这次提交就不是
   gate-persist 了，范围也无法复核。
2. **【提交前必做 · 范围】** 另一会话 16:41:18 起在 `src/vibe_lens.py`（MCP 段，+140 行）、
   `test/self_check.py:1788-1860`（8 条 MCP 断言，+74 行）里写 MCP 实现，`--mcp` 在 HEAD 不存在。
   16:49 实测自检 **217 PASS / 1 FAIL**（`调用返回机器可读的摘要` 那条红）。现在提交 = 把别人的半成品和一条红一起带走。
3. `ship.md` 不存在，但 `shape.md:24` 把「取数时刻写进 ship.md」写成验收判据，上一张单也有 ship.md。
   补一份：至少写下 210 PASS 的取数时刻与复算命令（本审 16:52 复核过：HEAD 209 → 本单 210）。
   顺带把先红的原始输出（`<缺 _gate 键>` + 复算命令）贴进去——`shape.md:23` 说「贴过原始输出」，但仓里找不到那份输出。
4. `docs/state.md:3` 与 `docs/state.md:186` 还写着 v0.6.7（`:186` 是 `--version` 的输出示例）。版本已到 0.6.8，
   这两行落后于代码（原则 27）。要么本单顺手改成 0.6.8，要么在 ship.md 明写「state 的版本行留到下次核对」——
   不能两边都默认对方会改。**注意**：该文件 172-175 已被另一会话改过，动手前先对一次，别互相覆盖。

## 待问

1. 16:41 起改 `src/vibe_lens.py` / `test/self_check.py` 的 MCP 会话归谁？和本单是不是同一次提交？
   16:49 那条红现在还在（`调用返回机器可读的摘要`）。
2. 上一张单 `js-gate-missing-node` 的 `review.md` / `session.json` / `state.md` 为什么没跟 `135f52b` / `46a013d`
   一起提交？是有意压到最后一次提交，还是漏了？
3. `shape.md:19` 保留「页面里嵌的 findings 仍不含 `_gate`」是合理的（门检的就是那一页，加了就成了检的和发的
   不一致；且 v0.6.7 之前页面本来也没有 `_gate`）。但请作者明确回一句：报告能看到门、**产品页看不到**，
   这个取舍是有意的吗？别留成默认值。

## 小问题

1. `test/self_check.py:109-111` 标题说「结果落进 findings.json」，判据却是 `status == "ran"`：在没装 node 的机器上
   这条也会红，但红的原因是「门没跑成」而不是「没落盘」。建议拆两条——先 `"_gate" in _saved_findings`，
   再判 `status in {"ran","missing"}`（missing 时把 `reason` 打出来）。先红照样成立（旧代码磁盘上根本没这个键），
   还不会把「没装 node」误报成「没落盘」。
2. `shape.md:18` 写 "`CHANGELOG.md` + `VERSION`"，容易读成仓里有个 `VERSION` 文件（没有）。照 `CHANGELOG.md:2`
   的写法写成「`src/vibe_lens.py` 的 `VERSION`」更准。
3. `AGENTS.md:13` 的 dev profile 还写「209 项断言」，本单后应为 210。属既有滞后；这次别顺手改（会越界），
   记一笔给下一次同步。
4. `CHANGELOG.md:13` 写「并当场把它弄红证明咬得住」，但原始输出没进仓：下一位审查要重跑一遍才敢信
   （本审重跑了，结论一致）。见应改 3。

## 结论

**gate-persist 自身那三处改动：可以放行。** 五问逐条对上了——它自己没越界（代码只碰 `VERSION` 与 `scan()`
尾部）；先红**可复现**（拿 HEAD 的 `scan()` 跑夹具，磁盘无 `_gate`、断言 FAIL、detail 恰为 `<缺 _gate 键>`，
不是内存自证）；顺序**正确**（写页面 → 检这一页 → 落盘，页面实测不含 `_gate`，内存与磁盘一致）；
版本两处都是 0.6.8 且自检真的在查；数字 **210 PASS 成立**（HEAD 209 + 1 条实测 PASS，16:52 复核）。

**但现在这个工作区，不能作为一个提交放行。** 里面混着上一张单的 3 个文档尾巴、另一会话 16:41 起未收工的
MCP 实现（含 1 条红），`docs/state.md` 的 0.6.7 版本行也没跟 0.6.8 同步。把这些摘干净、补上 ship.md，
本单就能提交。

阻断 0 条；应改 4 条（前两条是提交面）；待问 3 条；小问题 4 条。
