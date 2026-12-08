# review：js-gate-missing-node（第二轮）

- 评审者：review-2（**独立上下文、只读**；输入只有 shape.md、ship.md、仓库快照与命令输出，没有作者自辩）
- 评审时间：2026-12-08 15:35–15:50（Asia/Shanghai）
- 被审快照：HEAD `f9879e0`（15:38:09）。开工时是 `df35ba4`，评审期间**仓又被另一会话推了两条**
  （`135f52b`、`f9879e0`）。已核对：`src/vibe_lens.py`、`src/faces/build_faces.py`、`test/self_check.py`
  自 `46a013d` 之后**一个字节没动**（`git log -- <这三个文件>` 最新仍是 `46a013d`），所以功能面判定对
  `46a013d` 成立；只有文档面在移动（`135f52b` 把 CHANGELOG 的 js_gate 段与 ship.md 提交了）。
  结论对应 15:50 的快照。
- 本轮只判三件事：B1 是否真修好 / B2 是否补齐 / 混合提交的例外是否可接受。上轮应改项一并复核状态。

## 范围对比

**说好要改的**（shape.md:11-25）：`js_gate` 没装 node 时返回「没跑成 + 原因」而不是崩；`findings["_gate"]`
从 list 变成 `{status,fails,reason}`；自审 2 处断言跟着改；`SCHEMA_VERSION` 6→7；新增 2 条断言；
「205 → 207」；复算命令与取数时刻写进 ship.md。

**第一轮的 2 条阻断，修法要什么**（review-1）：
- B1：`src/faces/build_faces.py:52-55` 还在 `if not gate` / `'; '.join(gate)` 上做 dict 判断，恒 FAIL；
  要改成读 `status` / `fails`，并实跑一次或补一条覆盖第三调用方的自检。
- B2：没有 ship.md、没有先红输出；CHANGELOG/提交说明里没有 `js_gate` 与 `SCHEMA_VERSION 6→7`。

**实际改了**（`git diff --stat 46a013d^ 46a013d -- src/faces/build_faces.py` = 8 行；`135f52b` 补文档）：

- `src/faces/build_faces.py:52-59`（B1 修法）：读 `gate.get("fails")`，`status != "ran"` 时把 `reason`
  追加进 fails（没跑成也算不过），FAIL 即 `return 1`。
- `CHANGELOG.md` [0.6.7] 新增一段「同版顺手补的（工作单 `js-gate-missing-node`）」：`js_gate` 三态、
  `build_faces` 同步改判定、`SCHEMA_VERSION 6 → 7`、新增 2 条断言 + 一条牙齿。
- `docs/work/js-gate-missing-node/ship.md` 新建：证据表（4 行，带时刻）+ 数字复算 + 回滚 + **3 条例外**。
- `docs/state.md:172-173`：挂账 a 划掉（销账）。
- 未动：`shape.md`（仍是「205 → 207」，仍未申报 `diff_story`）、`test/self_check.py:1608-1609` 的过时注释。

**`46a013d` 这条混合提交里装了什么**（11 个文件，524+/34-）：P3 `change_audit`（另一个会话）＋ `diff_story`
文案 ＋ 本次 `js_gate` 三态 ＋ `build_faces` 修法 ＋ 本单 shape/review ＋ 四处计数文档。按例外 1 的说法是
并发 `--amend` 扫进来的——**这篇提交确实同时表达了两件事**，不可分离成立。

**第二轮补文档的提交也是混的**：`135f52b` 的说明是「docs: 设计稿补全到九篇……」，里面夹着 CHANGELOG 的
`js_gate` 段与 ship.md，说明里一个字没提（见应改 8）。

## 客观项

命令与输出（2026-12-08 15:35–15:50，本机 Windows，node 已装）：

```
# ① B1 正向：真跑一次（第二轮的硬要求）
python src/faces/build_faces.py --data out\koi --out %TEMP%\vlfaces_136b3932
  脸 a_report -> A-report.html  语法门 PASS
  脸 b_map    -> B-map.html     语法门 PASS
  脸 c_paper  -> C-paper.html   语法门 PASS
  数据: E:\git-workspace\repos\koi | 三胞胎生成完毕 2026-12-08 15:35
  exit 0        # 15:35

# ② B1 反向：把 PATH 清空（等价于没装 node），用绝对路径的 python 跑同一个脚本
PATH="" ; python.exe src/faces/build_faces.py --data out\koi --out %TEMP%\vlfaces2_xxx
  脸 a_report -> A-report.html  语法门 FAIL 没装 node（找不到 node 可执行文件）：出厂语法门没跑，不算通过
  exit 1        # 15:36；没有 traceback

# ③ 自审全绿
python test/self_check.py     -> PASS=209  FAIL=0  exit 0  末行 "SELF-CHECK PASS：全部断言通过"   # 15:39

# ④ 断言条数（静态 `^\s*check\(` 计数，与第一轮同口径）
1d5e31f(v0.6.6) 196   397ba08 203   46a013d/HEAD 206   循环里另生成 3 条 -> 运行时 199 → 209
# ②的补丁：209 − 206 = +3 的构成（按 check 名字逐条 diff，1d5e31f→HEAD 共 +10，无删除）
   js_gate 相关 2 条（没装 node :123 / 抓得住坏 JS :130）
   P3 改动体检 7 条（:1752…:1774）
   diff_story 文案 1 条（:1778，shape 至今未申报）

# ⑤ 先红「崩」那一半的可复现性（只读：exec 397ba08 的源码，不写仓）
git show 397ba08:src/vibe_lens.py  -> exec -> PATH="" -> js_gate(page.html)
  OLD js_gate THREW FileNotFoundError : [WinError 2] 系统找不到指定的文件。   # 15:41

# ⑥ `_gate` 的出口
git grep -n _gate -- src test  -> 只有 :484(VERSION 注释) :1677(定义) :2899(赋值) + 测试 4 处；模板/CLI 零命中
git diff 46a013d HEAD -- src/vibe_lens.py ... -> 空（功能面未变）
python -c "读 out/koi/findings.json"  -> schema_version=7，键里**没有 `_gate`**（该文件 14:39 写）
# 原因在 :2881 先写 findings.json、:2899 才赋 `_gate` —— 它只活在内存返回值里

python -m compileall -q src test   # 未单独跑：self_check 全绿已覆盖 import
未跑：test/mutate_check.py（105–215 秒，超本次只读范围）、koi 回归、eval/precision.py
```

### 三项判定（B1 / B2 / 例外）

- **B1 真修好了**：正向三张脸全 PASS、退出码 0（①）；反向没装 node 时**大声失败**——打印降级原因并
  `exit 1`，不是 traceback、也不是静默放过（②）。这正是第一轮要的两件事，且反向那次是我自己造的，
  不是作者转述。`if not gate` 那个对 dict 恒假的错结论已经不可能再出现。
- **B2 补齐了（内容层面）**：`CHANGELOG.md` [0.6.7] 现在明确写了 `js_gate` 三态、`build_faces` 同步改、
  `SCHEMA_VERSION 6 → 7`（HEAD 可见，`135f52b` 已入库）；`ship.md` 已入库，含 209 的复算命令与 15:39
  的取数时刻，**我复算得 209 PASS / 0 FAIL / exit 0**；「206 → 209」我也能复算（静态 203→206，循环 +3）。
- **例外可接受**：`46a013d` 确实是混合提交（P3 + 本单 + 两篇工作单），已发布不可分离，作者在 ship.md
  写清了、也写明「不假装它是独立提交」。按原则 49（记录例外，不假装通过）这算合格的处置；
  我核对了提交内容，例外陈述与事实相符。剩下的是记账与文档质量问题，够不上阻断（见应改）。

**但例外不能覆盖下面三件事**：`_gate` 仍无任何出口（应改 1）、state.md 的销账理由与 git 历史相反
（应改 2）、先红日志仍然只有描述没有原始输出（应改 6）。它们都不改变「B1 已修、B2 已补」的结论，
但会让这条工作单的收口不完整。

## 阻断

无

## 应改

1. **`_gate` 到现在还没有出口，而且比第一轮估计的更糟：它连盘都不落。** `src/vibe_lens.py:2881` 先写
   `findings.json`，`:2899` 才 `findings["_gate"] = js_gate(...)`；页面 `template.html` 里 `_gate` 零命中；
   CLI 也不打印。硬证据：`out/koi/findings.json`（`schema_version=7`，14:39 写）里根本没有 `_gate` 键。
   于是 shape.md:11 的动机「用户拿到一堆文件却没有结论」只解决了一半——不崩了，**但用户仍然看不到结论**
   （值只存在于 scan() 的内存返回值里）。两条路任选：把赋值提到写盘之前（`_gate` 真进产物，反查/对比/
   agent 都能读），或在 `main()` 打一行 `语法门 ran/missing/failed + reason`。上一轮应改 3，本轮未做，
   且现在有了「不落盘」这个更硬的证据。
2. **`docs/state.md:172-173` 的销账理由与 git 历史相反。** 原文写「**查过了：早就兜住了**（2026-12-08
   15:30 实测：…返回 `status=missing`，不抛异常）。之前那条挂账是记错了。」但 `397ba08` 的 `js_gate`
   没有 try/except（`git show 397ba08:src/vibe_lens.py` 可查），我清空 PATH 实测**抛 FileNotFoundError**
   （见客观项 ⑤）。而且 15:30 是**修复之后**的时刻，不能用来否证修复前的行为——这是原则 44 的口径误用。
   请改成事实：「v0.6.7 已修（提交 `46a013d`）；修前实测会抛 `FileNotFoundError`，复现命令见本单
   review.md 客观项 ⑤」。**这条要改，因为 state.md 是现状权威文档，写错的判断会被下一个 agent 当依据。**
3. **`test/self_check.py:1608-1609` 的过时注释还在**：「PATH 一空连 node/git 都没了，那是另一件事：
   机器上没 node 时 `js_gate` 会崩，记在 state 挂账里」——两句话现在都假（不崩了；挂账已销）。上一轮
   应改 5，未做。
4. **`ship.md:16` 的计数归因不成立。** 实数是 206 → 209（+3），构成是：本单 2 条（没装 node / 抓得住
   坏 JS）+ `diff_story` 文案 1 条（`test/self_check.py:1778`，shape 至今没申报，上一轮应改 7 未做）。
   而 ship.md 写「新增断言 2 条（**正常机 ran**、PATH 清空 missing）」——「正常机 ran」是**改写**
   `出厂语法门`（:102-104），不是新增；接着又说「抓得住坏 JS 那条是牙齿，**不新增计数口径**」——
   它实实在在进了那 +3。请把「改写 / 新增 / 上单带入」三笔分开写，并把 `diff_story` 那条补进 shape
   的影响面与验收判据（或拆出单独一版）。
5. **`CHANGELOG.md:18` 的分项仍然对不上**：写「自检 199 → 209 项（6 条…）」，实测 P3 是**7 条**（按
   `check(` 名字 diff，漏了 :1761「分类按『文件在不在盘上』判删除（产品 2 / 测试 1 / 删除 1）」）。
   上一轮应改 6 只补了 js_gate 段，分项数与 209 仍然差两条。把 P3 改 7 条、js_gate 记 2 条、`diff_story`
   记 1 条，199 + 10 = 209，账才平。
6. **先红日志仍然只有描述（例外 3）。** 我能独立复现「崩」那一半（客观项 ⑤），但「**3 条 FAIL**」这个数
   取决于当时测试文件的快照——用今天的文件对旧源码推导会多红一条（`diff_story` 文案 :1778，未实跑，
   标**参考**）。请补一段**明确标注「事后重建」**的复现记录（旧源码 + 清空 PATH + 当前三条断言的实际
   输出），并注明它不是 14:31 那次的原始日志（原则 44）。
7. **上一轮应改 1、2 未处理也未登记。** `src/vibe_lens.py:1699-1701` 仍然「退出码非 0 一律进 fails、
   `status` 仍是 `ran`」——node 自己跑崩（坏二进制、权限、内存爆）会被当成页面语法错误；`:1693`、`:1696`
   仍只接 `FileNotFoundError` / `TimeoutExpired`，`OSError` / `PermissionError` 会穿出去（同文件 :1978、
   :2222、:2244、:2267 都接了 `OSError`）。要么做掉，要么像 `state.md:172` 那样**挂账并写清复核方式**——
   不能既不改也不记。
8. **补证据的提交说明同样没提自己做了什么。** `135f52b` 的标题是「docs: 设计稿补全到九篇——候选池里
   未实现的每一件都有了不可逆决定与验收线」，里面夹进了 CHANGELOG 的 `js_gate` 段与整份 ship.md。
   这是例外 1 的同一个病（并发写、`--amend`/动手扫进去），补文档这一刀也没干净。不必回改历史，但请注意后面
   别再叠加。

## 待问

1. **变异验证仍然缺席**（上一轮待问 5，本轮没答）。`src/vibe_lens.py` 是 AGENTS 定义的 high-risk。本单改的
   `js_gate` 不在七变异覆盖面内，多半确实"无新变异项"（shape.md:19 也这么写），但需要作者一句
   「七变异与 `change_audit`/`js_gate` 无关」的确认，或补跑一次。现在这句话没有。
2. **`shape.md` 的「205 → 207」要不要就地订正？** 现在只有 ship.md 记了漂移说明，shape 里两个数字都是错的
   （应为 206 → 209），而下一段循环（ship/回顾）很可能只读 shape。不改也要在 shape 顶部加一行
   「数字以 ship.md 为准」（上一轮已按客观项不符记过一次，本轮仍未处置）。
3. **上一轮待问 1/2/3 一句答复都没有**：`SCHEMA_VERSION` 6→7 的依据（`_gate` 不进 `diff_findings` 的五类
   身份比较，bump 只让所有人旧产物白拒一次）、`timeout=60` 的出处（同文件同类上限都是具名常量，
   `TS_ANALYZE_TIMEOUT=120` / `EYE_TIMEOUT=300`）、`shutil.which` 预检要不要做。我没拿它们当阻断，
   但它们悬着，而 CHANGELOG 已经把 6→7 写给了用户。
4. **例外要不要顺手上一条纪律？** 本单两次都栽在同一处（并发写 + `--amend` 把别人的工作区扫进提交）。
   既然例外 1 已经记录在案，建议在 AGENTS 或 state.md 里落一条「一件事一条提交，提交前 `git status` 过一眼」，
   否则下一单还会重演。

## 小问题

1. **没有 node 的机器上 `self_check` 会红，不是 skip。** `test/self_check.py:102-104` 断言
   `status == "ran"`；contributor 机器上没装 node 就过不了 merge-gate。改动前同样依赖 node（那时会直接崩），
   不算退化，但现在可以顺手写成「没装就报无样本」（原则 20）。上一轮小问题 5，仍在。
2. `test/self_check.py:109`、`:127` 的 `tempfile.mkdtemp()` 不回收；套件里已有 `_dtmp()` 的写法。
3. `js_gate` 的 docstring（:1681）把 `failed` 列成三态之一，却没写它现在的唯一来源是超时（`:1696-1698`），
   而「node 自己崩」（:1699）算 `ran`——文档与实现仍不一致（与应改 7 同源）。
4. `shape.md:16` 写「`test/self_check.py:102`、`:1676`」，改前实际是 `:102`、`:1675`，差一行（上一轮小问题 3）。
5. `src/vibe_lens.py:1684` 函数内 `import re as _re, subprocess as _sp, tempfile as _tmp` 与文件顶部重复。
6. ship.md 的证据表把 `--out _tmp_faces` 写成一个相对路径；本次我改用 `%TEMP%` 才确认它不会往仓里落东西
   （实跑确认：落在临时目录，仓内 `git status` 干净）。写死一个进仓的相对目录容易教坏后来的人。

## 结论

**通过，阻断 0 条。**

- **B1 已真修好**：三张脸实跑全 PASS / exit 0；清空 PATH 再跑，如实说「没装 node…语法门没跑，不算通过」
  并 exit 1（不抛 traceback）。两个方向我都自己复算过。
- **B2 已补齐**：CHANGELOG 写明 `js_gate` 与 `SCHEMA_VERSION 6→7`（已入库）；ship.md 的 209 我复算得
  209 PASS / 0 FAIL / exit 0，206→209 的基线漂移也复算得通（静态 203→206）。
- **例外可接受**：混合提交是既成事实（内容已核），作者写明「不假装它是独立提交」，符合原则 49；
  但例外**不覆盖** `_gate` 无出口、state.md 销账理由写反、先红日志缺失这三件。
- 七条应改里，**1（`_gate` 不落盘）和 2（state.md 与 git 历史相反）请在本单收口前处理**——前者是需求只落地
  一半，后者会让下一个 agent 拿错的判断当依据；其余是记账与卫生问题。

复审只需：应改 1、2 的处置 + 应改 4、5 的账对齐 + 待问 2（shape 数字）一句话。

### 上轮结论（历史）

以下为第一轮（review-1，2026-12-08 14:35 快照 `de90165`）的阻断与结论原文，保留备查。

> **B1 `src/faces/build_faces.py:52-55` 被这次签名变更打破，且是静默错结论。**
> `gate = vibe_lens.js_gate(dest)` 现在拿到 dict；`:53` 对 dict 做 `'; '.join(gate)` 得到的是键名
> （`status; fails; reason`），`if not gate` 永远为假 → 即使三张脸语法全对，也打印
> `FAIL status; fails; reason` 并 `return 1`。产物照写、退出码恒 1、报错内容无意义。
> 修法：改成读 `gate["status"]` / `gate["fails"]`，FAIL 时把 `reason` 打出来；并补一条覆盖第三调用方的
> 自检（或实跑一次 `python src/faces/build_faces.py`）。影响面判断错在 shape.md:17「不读它的地方
> （确认过）：src/template.html、eval/*.py」——漏了直接调用方（`git grep js_gate` 只有两处：
> `src/vibe_lens.py:2899`、`src/faces/build_faces.py:52`）。旁证：`docs/state.md:273` 把 build_faces
> 登记为工具，契约是「产物过语法门后落到 out/」。
>
> **B2 验收判据 1 与 3 的证据不存在，且改动已 amend 进提交。**
> `docs/work/js-gate-missing-node/` 只有 shape.md（14:25，1625 字节）：没有 ship.md（判据 3 要求复算命令
> 与取数时刻），没有先红输出（判据 1 要求贴出）。而改动 14:30:38 已 `--amend` 进 HEAD `de90165`，
> 提交说明仍写「自检 199 → 205 项（6 条…）」，正文既没有 `js_gate` 也没有 `SCHEMA_VERSION` 6→7。
> 按仓库「写测试的红先于绿」第 1 条（贴不出 FAIL 输出的测试不许合入）与 loop「交之前 `check --claim`
> 必须到 DONE」，这条不补不能算交付。条件：补 ship.md（含 `python test/self_check.py` 的复算命令、
> 14:31 时刻、209/0/exit 0、先红输出），并在提交说明/CHANGELOG 补一条形状变更。

> **结论**
>
> **打回（阻断 2 条）。** 方向是对的：三态 `_gate`、`missing` 与 `failed` 分开、`timeout` 上限、
> 「抓得住坏 JS」断言都该留。问题在两条硬伤：
>
> - B1：改了返回形状但漏了第三个调用方 `src/faces/build_faces.py:52`，会让候选脸构建**恒失败并输出
>   键名**——这正是"测试全绿但下游坏了"的那类错，必须修并补一条覆盖。
> - B2：shape 的验收判据 1/3 没有证据（无 ship.md、无先红输出），且改动已 amend 进已提交的 v0.6.7，
>   提交说明与 CHANGELOG 都没有这次形状变更（6→7），数字（205/206/207/209）三处互相矛盾。
>
> 复审只需：self_check 输出 + 一次 `python src/faces/build_faces.py` 实跑 + 文档/计数对账 + 待问 1–3
> 的一句话答复。清完 B1/B2、处理应改 1–6 后可再判。
