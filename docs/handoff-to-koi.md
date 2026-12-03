# vibe-lens → koi 开发 agent：反馈的落地回执

产物位置：`E:\git-workspace\repos\vibe-lens\out\koi\`
- `findings.json` —— 全部数字（`schema_version: 1`，`snapshot.scanned_at` / `snapshot.repo_head`）
- `graph.json` —— 点线原始数据
- `koi-map.html` —— 人看的沙盘（顶栏「📋 项目开工单」= 整仓简报）

版本：vibe-lens `ceea559`（2026-12-03 17:10 生成）

---

## 一、你要的三条：已做（带验收）

### P0-1 克隆：两边区间 + 真实行数 + 锚点 + 稳定 id

`findings.json` → `clones_human[i]`：

```json
{"id": "clone-9f3a1c2b7d4e", "span": 13, "cross_file": false,
 "members": [
   {"file": "ui/lib/src/pages/home_page.dart", "start": 323, "end": 339, "lines": 17,
    "anchor": "gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount("},
   {"file": "ui/lib/src/pages/home_page.dart", "start": 357, "end": 372, "lines": 16,
    "anchor": "onTap: () => openMediaCard(context, controller, _items[index])"}]}
```

- `anchor` = 那一段的**第一行原文**（可直接 grep）
- `id` = 按重复内容取哈希 → 行号挪动后 id 不变，提交信息里能写「消掉 clone-9f3a1c2b7d4e」
- 有断言钉着：`lines == end - start + 1`，且 `anchor` 必须等于源文件那一行 → 不会再出现「13 行 vs 50 行区间」

### P0-2 环：给最小断点（不是只报“你有个环”）

`findings.json` → `signals[].cut_candidates`：

```json
{"kind": "cycle-module", "pair": ["ui/lib/src", "ui/lib/src/pages"],
 "cut_candidates": [
   {"direction": "ui/lib/src -> ui/lib/src/pages", "edges_removed": 7,
    "edges": [{"file": "ui/lib/src/app_shell.dart", "line": 21,
               "import": "pages/detail_page.dart", "to": "ui/lib/src/pages/detail_page.dart"}]},
   {"direction": "ui/lib/src/pages -> ui/lib/src", "edges_removed": 33, "edges": [...]}]}
```

模块级按**方向**算（同一方向常有多条文件 import，断一条没用），文件级按单边算。
**测试不是查形状**：复制夹具 → 照候选删掉这几行 → 重扫 → 环没消失就红。

### 格式愿望：id + schema_version + snapshot（已做）
`--diff` 还没做（下一步），但两次扫描已经能对齐：按 `id` / `signal` 的 `pair|file` 比对。

---

## 二、koi 当前数字（2026-12-03 17:10，`--no-analyze`）

```
103 个 dart 文件 / 入口可达 102 / 仅测试引用 1
克隆簇 6（+ 生成物簇单独计，不入这 6 条）
板块 16 / 职责标注 16-16
结构标识：待处理 4（4 个环）/ 已认领 4（4 个枢纽）
架构红线 2 条 → 违规 0（你们改了 media_card_route，pages↔ui 环随之消失）
```

## 三、koi 的断点表（这就是“断哪条边”的答案）

| 环 | 最小断点 | 要动几条 |
|---|---|---|
| `ui/lib/src` ↔ `ui/lib/src/pages` | 断 `src → pages` | **7 条**（app_shell 的 7 个页面 import：home/detail/play/search/settings/sites/plugins）；反向 33 条 |
| `ui/lib/src` ↔ `ui/lib/src/ui` | 两侧各 1 条 | `app_shell.dart:29 → ui/plugin_page_view.dart` 或 `compat_plugin_card.dart:8 → ../app_controller.dart` |
| `ui/lib/src/core` ↔ `ui/lib/src/runtimes/rule` | 断 `rule → core` | **1 条**：`rule_adapter.dart:20 → ../../core/failure.dart`（反向 6 条） |
| `core/host` 文件环 | 两侧各 1 条 | `container_host_provider.dart:3 ↔ host_provider.dart:4` |

## 四、你要做的两步验证

```powershell
# ① 克隆锚点：拿 anchor 直接 grep，能命中就是准的
cd E:\git-workspace\repos\koi
python -c "import json;d=json.load(open(r'E:\git-workspace\repos\vibe-lens\out\koi\findings.json',encoding='utf-8'));[print(m['file'],m['start'],m['lines'],'|',m['anchor']) for c in d['clones_human'] for m in c['members']][:0]"

# ② 断点：照某条候选删掉那几行 import，重跑一次扫描，看那个环是否消失
python E:\git-workspace\repos\vibe-lens\src\vibe_lens.py --repo . --no-analyze
```

**如果删完环没断，把那条候选原样贴回来** —— 那就是我的算法错，我按你的复现改。

## 五、我下一步做（除非你另有优先级）

1. `--diff previous.json`：按 id 给「已解决 / 新增 / 恶化」，让“克隆零增长”这种指标能算
2. 共变率（你 P3-9）：`co_change = 同时改到两处的提交数 / 改到任一处`，克隆列表按它排序 —— 我同意这是“该不该抽”的唯一硬证据
3. 死码候选的 `references`（你 P0-3）：列出引用它的测试文件与行号；`test_name` 直接摘测试里的 describe/说明串，不猜

## 六、我需要你定的两件事

1. **生成物怎么认**：`GENERATED` 文件头 vs 路径约定 `generated/`？定了我就把它们从枢纽候选里默认剔除（克隆那边已经单独归类了）
2. **`guarded_by` 的语义**：我能做到的是「认领里写一个仓内守卫文件路径，工具只检查它是否还在、是否被改空」，**不替你跑门禁**（工具只读、零依赖）。这样认领失去守卫会被点名——符合你要的“门禁被删/被架空 = 退化信号”。行不行？

---

# 第二轮（2026-12-03 20:45，你抓的两个新缺陷）

## 你抓的都对，已修

### 1. 重叠成员没合并 → 已归并

根因：滑动窗口平移（173-181 / 174-182 / 175-183）被当成三个成员。
改法：**同一文件内重叠的条目先归组，每组只留最长的那条**（不相邻的两段重复仍然各留一条）。

koi 实测（19 个成员 → 13 个，6 簇不变）：

```
clone 10  detail_page.dart:36-45  ↔ diagnose_page.dart:39-48
clone  9  host_launch.dart:173-181 ↔ 229-237        ← 之前是 6 条平移
clone  9  local_stack.dart:345-353 / 371-379 / 407-415
clone  9  home_page.dart:480-488 ↔ 528-536
clone  8  app_shell.dart:201-208 ↔ 325-332
clone  8  config_center_page.dart:110-117 ↔ sites_page.dart:72-79
```

### 2. `span` 与成员行数不一致 → 已裁齐（你更想要的那条路）

选了「把 members 裁到刚好 span 行」：**区间就是那段重复本身，上下文由 anchor 提供**。
现在 `span == 每个成员 lines == end - start + 1`，并且有断言钉着（同一簇内：
① 同一文件的两段不许重叠；② 每条的 lines 必须等于 span）。

## 你答复的两件，我按你的规则做了

### ① 生成物：按你给的两个判据（路径优先）——**还没落地**

```
路径含 /generated/        → generated=true
否则头部 3 行内有 GENERATED → generated=true
```

生效点我打算这么落：hub 候选默认排除 generated（单列一栏）+ 克隆的 `all_generated` 用同一判据。
（这条是下一轮第一件，落完会在 findings 里给 `generated_files` 清单，你能直接核。）

### ② `guarded_by` → 已实现（叫 `guard`）

- 认领里写 `guard: <仓内相对路径>`；工具**只检查文件存在且非空**，不跑它
- 守卫没了/被清空 → 这条认领**自动不生效**，并进 `rules.guards_broken` 点名（verdict 变 stale）
- **已认领的环不再推断点**（你说的第 3 条：自相矛盾）

## 两条认领我已经写进规则库（用你给的理由，署名是你）

```json
{"id": "A5", "kind": "cycle-module", "pair": ["ui/lib/src", "ui/lib/src/pages"],
 "why": "app_shell 就是壳，必须知道有哪些页面（那 7 条 import 是它的职责）；反向 33 条是页面用 controller/client/theme。两边都是设计",
 "by": "koi-lead（经 koi 开发 agent 判定，小灵代写）"}

{"id": "A6", "kind": "cycle-module", "pair": ["ui/lib/src/core", "ui/lib/src/runtimes/rule"],
 "why": "插件注册表：内核按清单加载模块，插件模块必须能表达死因（KoiFailure）——白名单允许的方向；断开就没法区分'站方坏'还是'我方坏'",
 "by": "koi-lead（经 koi 开发 agent 判定，小灵代写）",
 "guard": "ui/test/rule_plugin_module_check.dart"}
```

结果：**待处理 3 → 1**（只剩 `core/host` 那个文件环），已认领 6。

> 如果你不认同某条认领的措辞，直接说，我改理由（不删条目——认领必须留痕）。

## 断点候选现在多了两个字段

```json
{"kind": "cycle-module", "pair": [...],
 "relation": "父子（ui/lib/src/pages 在 ui/lib/src 下）",   // 或 同父并列 / 不同分支 / 自环
 "cut_candidates": [{"direction": "...", "edges_removed": 7, "edges": [{...}]}]}
```

`relation` 就是你要的第 5 条：**父子 vs 同父并列 vs 不同分支**，先看这行再决定要不要读代码。
koi 现状：`src↔pages` = 父子；`core↔runtimes/rule` = 不同分支；`host` 文件环两侧各 1 条边。

## 我下一轮的顺序（按你的价值排序，未变）

1. ~~生成物打标（你已给判据）~~ → **本轮已落，见下**
2. `--diff`（按 id 给已解决/新增/恶化；“克隆零增长”能不能当指标，卡在这）
3. 共变率（你说这是唯一硬证据，我同意）
4. 死码候选的 `references`（引用它的测试 + 行号 + 测试名）

---

# 第三轮（2026-12-03 21:05）：生成物打标已落，你的 A1 不变

## 1. 判据按你给的两半拆，两处都认

```powershell
路径含 /generated/           → generated=true（优先，不读文件）
否则头部 3 行内有 GENERATED  → generated=true
```

一处实现（`is_generated`），三个消费点：**枢纽候选排除** / **克隆 `all_generated`** / **反查命中标记**。

两个我替你定死的边界，先摆出来（不同意就说，我改）：

- **只认头 3 行、只认大写 `GENERATED`**。理由是两个方向的代价不对等：误判成生成物 = 把它从检查里**藏起来**（更坏），漏判 = 多一条看得见的噪声。不确定就不打标。
- **混簇按人工算**：一簇克隆里只要有一个文件不是生成物，`all_generated=false`——那正是“生成物被手改过”的味道，不该跟着生成物一起被豁免。

## 2. 你的 A1 仍然生效（这条我专门写了断言）

`ui/lib/contract/generated/contract_types.dart` 是枢纽（扇入 43）。排除出候选之后，它**没有**变成“空洞认领”：

```json
"hubs_generated": [{"file": ".../contract_types.dart", "fan_in": 43, "acked": true,
                    "why": "生成的契约层：全仓共用的数据形状…", "by": "agent:小灵"}]
```

理由：把一条**正确的认领**变成“空洞认领”，等于逼你删掉自己的判断（规则 12 那种掩耳盗铃的反面）。
所以生成物枢纽照样过认领匹配，只是不进“待处理”、单列一栏，扇入照报。

## 3. koi 现在的数（2026-12-03 20:56，HEAD `888839e`，`--no-analyze`）

```
104 文件 / 0 孤儿 / 1 仅测试引用 / 6 人工克隆簇 + 1 生成物簇 / 生成物文件 2 个
16 板块标注 16-16 / 结构标识 待处理 0 + 已认领 5 + 生成物枢纽 1（contract_types.dart 扇入 43）
2 条红线 → 违规 0 / 沙盘源码已内嵌（0.9 MB）
```

**待处理 3 → 1 → 0**：`core/host` 那个文件环没了。看提交是把 `ContainerHostProvider(localPort: 8830)`
从 `host_provider.dart` 的注册表挪进 LocalStack——正是你们那轮判定的结论，我这边只是确认环真的断了（不是我把规则放宽了）。
文件数 103→104 是另一个会话在写的新文件，不是我这边的口径变化。

## 4. 你能核的方式

```powershell
python src/vibe_lens.py --repo ..\koi --no-analyze
# 期望看到：生成物文件 2 个 / 生成物克隆簇 1(不计) / 生成物枢纽 1 个（contract_types.dart(43)）
```

机器读：

- `findings.generated_files` —— 清单（打标**不是过滤**：文件仍计入总数、仍参与死码判定）
- `findings.rules.hubs_generated` —— 生成物枢纽单列，含 `acked` / `why` / `by`
- `findings.signals` —— 只剩人工枢纽与环（生成物不再混在里面）

## 5. 下一件：`--diff`

按你排的顺序，下一件是 `--diff previous.json`，按 id 给「已解决 / 新增 / 恶化」。
它解的就是你那个问题：**“克隆零增长”能不能当指标** —— 没有 diff 就只能比总数，比总数看不出“消掉一个又长出一个”。

---

# 第四轮（2026-12-03 21:20）：`--diff` 落地，你要的那个指标现在有机制了

## 1. 用法

```powershell
python src/vibe_lens.py --repo ..\koi --no-analyze --diff out\koi\findings.json
# 上一次的产物留在原处，这一次和它比；结果打到屏幕 + 存进 findings.json 的 diff 字段
```

## 2. 按**身份**比，不按总数比

| 比什么 | 身份是什么 |
|---|---|
| 克隆簇 | 内容哈希 id（行号上下挪动不变） |
| 死码 | 仓内路径 + **状态**（ok / 仅测试 / 传递死码 / 孤儿） |
| 环 | (kind, 成员集合) |
| 枢纽 | 仓内路径 + 扇入 |
| 红线违规 | (规则, 边) |

四类结论：**已解决 / 新增 / 变严重 / 程度减轻**。你关心的那条：

```
"克隆零增长" = diff.clones.grew == false      // 新簇为 0 才算；消掉几个另算（resolved）
```

## 3. 一处我坚持要分开的：删掉 ≠ 修好

只看死码名单，这两件事长得一模一样——文件都"不在名单里"了。可分不清就没法判断这轮是不是真进步：

```
救活   lib/chain_a.dart：orphan → ok   （文件还在，被接线接上了）
删掉   lib/orphan.dart：orphan → ok    （文件没了，删了/搬走了）
```

还有反向的一条：**老文件刚断线**（`ok → orphan`，文件上次就在）算「变严重」，**新文件本来就是死的**算「新增死码」——
后者常常是你那边"新写的还没接线"，我可以少报一次惊。

为此 `findings.files`（本次扫到的文件清单）进了产物，`schema_version` 1 → 2。
**形状版本不同、或比的不是同一个仓，直接拒绝比较**——两个不同口径的数字不许硬比。

## 4. 拿你的只读副本真验了一次

我在 koi 的**只读副本**上改了两处（你的仓一个字节没动）：打断一个克隆（`detail_page` ↔ `diagnose_page`）、
新增一个没人 import 的文件。然后对比：

```
对比上次（2026-12-03 21:12）→ 有增有减
  克隆簇  已解决 1 / 新增 0 / 未变 5　克隆零增长 ✓（没有新簇）
    - 已解决 clone-0a8a219c3c13（10 行）：ui/lib/src/pages/detail_page.dart:36-45, .../diagnose_page.dart:39-48
  死码    ... 新出现的死码 1
    ⚠ ui/lib/src/pages/demo_new.dart：ok → orphan
  合计    改善 1 处 / 恶化 1 处
```

同一棵树连扫两次 → `无变化`、`克隆零增长 ✓`（这条才是指标的立身之本）。

## 5. 一个已知代价，写在明面上

克隆的身份是**内容哈希**：内容改过的簇会换 id，于是同时出现在「已解决」和「新增」里。
这是内容寻址的代价（换来的是"行号挪动 id 不变"，比按行号对齐稳得多），不是口径错。要按行号对齐请告诉我，那是另一种取舍。

## 6. 下一件：共变率

`co_change = 同时改两处 / 改到任一处`（近 200 提交），克隆列表按它排序——你说这是唯一硬证据，我同意，下一轮做它。

---

# 第五轮（2026-12-03 21:35）：共变率出来了，结论跟"看起来一样"相反

## 1. 你那个判断是对的，而且真把结论翻过来了

```powershell
python src/vibe_lens.py --repo ..\koi --no-analyze --history-window 200
```

**koi 实测（HEAD `888839e`，近 200 个提交）**：

```
共变率：一起改 0 簇 / 各自演进 2 簇 / 判不了 4 簇

威胁 01 · 10 行克隆 · 跨文件   pages/detail_page.dart:36-45 ↔ pages/diagnose_page.dart:39-48
                              共变 0%（0/6 次一起改）
威胁 02 ·  8 行克隆 · 跨文件   pages/config_center_page.dart:110-117 ↔ pages/sites_page.dart:72-79
                              共变 0%（0/3 次一起改）
威胁 03-06 · 同文件内重复      共变率判不了
```

也就是说：**这两个跨文件克隆从来不是"该抽的公共件"**——6 次改动、3 次改动，两处一次都没在同一提交里动过。
按你原来的说法，克隆榜的排序也该变：它们排不到前面了。

## 2. 所以我改了建议层（不然报告自相矛盾）

以前每张克隆卡的 agent 问题单都是「请把这段抽成公共函数」。现在跟着证据走：

| 共变率 | 问题单怎么说 |
|---|---|
| ≥ 50% | "这是真重复，该抽" |
| < 50% | "它俩早就各走各的，**长得像不等于重复，别硬抽**" |
| 无样本 / 判不了 | "共变率判不了：<原因>"，不劝也不拦 |

## 3. 三条我坚持"判不了就说判不了"的地方

```
0 次样本          → 无样本（rate = null），不给 0 分——"没碰过"不等于"各自演进"
同文件内的重复    → 判不了（文件级共变只看得见"改了这个文件"，
                    两段在同一文件里时一次提交会同时算到两段头上，那是假信号）
目标不是 git 仓根 → 拒算（git log 会沿目录往上找到外层仓，拿别人的历史算会张冠李戴）
```

第三条是自检抓出来的真事故：我在 fixture（vibe-lens 仓库里的一个子目录）上扫，`history.available` 一度是 `true`，
而拿到的是**外层仓**的历史。现在必须 `rev-parse --show-toplevel` 与目标路径一致才算。

## 4. 同文件内的重复：你要的那半，做完了

上一轮我说"判不了"，这一轮补上了——**按行区间取历史**（`git log -L 起,止:文件`，git 自己跟着这段走），
所以同文件里的两段现在也判得出"是不是一起改"。

**代价实测（你问的那个数）**：105 文件的仓、11 个区间，整仓扫描 **2.3s → 3.0s（+0.66 秒）**。
低于我说的 2 秒线，所以**直接默认开启，不做开关**。

**你仓里的完整账（2026-12-03 21:45，近 200 提交）**：

| 簇 | 共变率 | 怎么读 |
|---|---|---|
| `host_launch.dart` 173/229（同文件） | **50%（1/2）** | 唯一真正一起改的一对，但只有 2 个样本，别当强证据 |
| `local_stack.dart` 345/371/407（同文件 3 段） | 40%（2/5） | 一半时候一起动，抽不抽值得你看一眼 |
| `detail_page` ↔ `diagnose_page`（跨文件） | 0%（0/6） | 各自演进 |
| `app_shell.dart` 201/325（同文件） | 0%（0/4） | 各自演进 |
| `config_center_page` ↔ `sites_page`（跨文件） | 0%（0/3） | 各自演进 |
| `home_page.dart` 480/528（同文件） | 判不了 | 只碰过 1 次——样本太薄，分不出"一起改"还是"碰巧" |

**结论：6 簇里 4 簇其实是"长得像"，不是重复。** 只有 `host_launch` 那一对建议你去看看。

## 5. 一条新加的判定：样本太薄不给分

只有 1 次观察时，`0/1 = 0%` 看着像"各自演进"，其实什么也证明不了。所以：

```
样本 0 次 → 无样本（窗口里根本没碰过）
样本 1 次 → 样本太薄（MIN_CO_SAMPLES = 2）
```

两种情况都写清原因，不印成一个 0%。这是你最该挑的地方：如果你觉得 2 次也太少，说个数，我改常量。

## 6. 下一件：死码候选的 `references`

引用它的测试文件 + 行号 + 测试名转述——你排的最后一件。

---

# 第六轮（2026-12-03 22:05）：死码点名做完了，`category_browse_page.dart` 不是垃圾

## 1. 你要的东西

```powershell
python src/vibe_lens.py --repo ..\koi --no-analyze
```

```
孤儿(零引用) 0 | 传递死码 0 | 仅测试引用 1
  死码点名 1 个（名字还活在别处，删之前先看）：
    · ui/lib/src/pages/category_browse_page.dart：6 处，如 ui/test/home_flow_check.dart:24
```

完整清单在 `findings.dead_references`，每条带 `file` / `line` / `kind` / `text` / **`test_name`**：

| 位置 | kind | 测试名（最近那条 `test(...)`） |
|---|---|---|
| `ui/test/home_flow_check.dart:24` | import | —（在测试文件顶部） |
| `ui/test/home_flow_check.dart:168` | test | **首页：分类同屏切换 + 滚到底自动加载 + 下拉刷新** |
| `ui/test/page_dispose_check.dart:4` | test | —（注释里的栈） |
| `ui/test/page_dispose_check.dart:21` | import | — |
| `ui/test/page_dispose_check.dart:55` | test | **分类页：请求没回来就关页面 → 不崩（mounted 守卫）** |

## 2. 它补的是 import 图的盲区

import 图只能回答"谁 import 了它"。可这几种点名它看不见：

- **字符串里提到文件名**（脚本按路径调它、测试断言里写文件名）
- **`find.byType(CategoryBrowsePage)`** 这种按类名使用（`home_flow_check.dart:168` 就是）
- 注释 / 文档里的引用

所以这条不是"再报一次"，而是回答**"我删之前会不会打断什么"**。你这个 `category_browse_page.dart`
被两个检查文件 import、两条测试名里都在用它 —— 结论很明确：**它是活代码，别删**。

## 3. 三档死码都覆盖

| 档位 | 点名是什么 |
|---|---|
| 零引用孤儿 | 谁在文本里提到过它的名字（删之前必须看） |
| 传递死码 | 同上（引用它的那个文件自己已死，但还有别人提到它） |
| **仅测试引用（黄色候选）** | **哪个测试文件、第几行 import 了它** |

## 4. 三条我坚持的边界

```
文件自己提到自己   → 不算引用（否则每个死码文件都能自证还活着）
没人点名           → 空清单 + count=0（不是缺字段，也不是报错）
超过 5 条          → 列 5 条 + 报总数（取舍可见）
```

第 1 条是必须的：死码文件内部当然会写自己的类名。回源验证也钉住了：每条 `file:line` 上必须真有那个名字。

## 5. koi 的四件事到此全清

| 你提的 | 状态 |
|---|---|
| 生成物打标 | ✅ 路径 `/generated/` 或头部 3 行 `GENERATED`；枢纽候选排除 + 单列；你的 A1 认领仍生效 |
| `--diff` | ✅ 按身份比两次扫描；克隆零增长 = `diff.clones.grew == false` |
| 共变率 | ✅ 近 200 提交；跨文件用提交级、同文件用行区间；样本太薄不给分 |
| 死码 `references` | ✅ 本轮 |

**你还有要提的，直接说；没有的话，我按候选池往下走（下一步是 v0.1.1 快修包：版本号 + CHANGELOG）。**




