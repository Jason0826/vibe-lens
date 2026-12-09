# 标注标准（给被扫描仓的开发 agent）

> 谁读：koi（或任何被 vibe-lens 扫的仓）的开发 agent 与 lead。
> 什么时候读：**开工前读一遍，改完代码补标时照着做**；合并前的 `precision` 检查会按这份标准判你写得对不对。
> 一句话：**标注不是数字，是判断**——每条要能回答「谁说的、凭什么、什么时候」。工具只负责存、显示、点名陈旧，
> 写错写对是人的事（规则 53）。

## 一、两种标注，别混在一起

| 标注 | 存在哪 | 写什么 | 怎么写 |
|---|---|---|---|
| **板块职责**（地图上"这块是干嘛的"） | vibe-lens 仓的 `labels/<仓库名>.json`（或 `--labels` 指到别处） | 一句话职责 + 署名 + 时间 | `--set-label "板块=一句话职责" --label-by "agent:名字"` |
| **发现判定**（这条发现是真问题吗） | `eval/labels/<仓库名>.json` | `verdict` + `why` + `by` + `at` | 手写 JSON（工具只校验，不生成判断） |

两种都遵循同一个原则：**判断要留理由与署名**；没有 `by`/`at` 的条目视为待补，不进决策。

## 二、发现判定的稳定键（写错键 = 标了也没用）

| 类型 | 键格式 | 例子 |
|---|---|---|
| 死码 | `dead|<仓内路径>` | `dead|lib/foo.dart` |
| 克隆簇 | `clone|<内容 id>` | `clone|clone-394e2fb48d19` |
| 板块环 | `cycle|cycle-module|<A>↔<B>`（成员排序） | `cycle|cycle-module|ui/lib/src↔ui/lib/src/pages` |
| 文件环 | `cycle|cycle-file|<A>|<B>` | `cycle|cycle-file|lib/a.dart|lib/b.dart` |
| 枢纽 | `hub|<仓内路径>` | `hub|lib/src/plugin_loader.dart` |
| 红线 | `redline|<规则>|<from>-><to>` | `redline|deny:pages->core|pages/x.dart->core/y.dart` |

键可以直接从 `python eval/precision.py --repo <仓>` 的「未标注」与「陈旧标注」两行里抄——**别手拼**。

## 三、三个判定词，各自的通过线

```json
{"verdict": "true",     // 这条发现是真的（该修、该认领、或至少该承认）
 "why": "凭什么这么判——要指向文件/行/调用关系，不是"我觉得"",
 "by": "agent:koi-dev（或 koi-lead）",
 "at": "2026-12-09T14:20+08:00"}
```

- **true**：按产品的主张成立。主张写在 `findings` 里、precision 输出里也有（"产品代码里没人引用它"等）。
- **false**：主张不成立，并说清**为什么不成立**。常见三种：
  - 工具看不见的引用：反射 / 字符串路径 / 路由表 / 注解注册（写清在哪一行）；
  - 同形不同义：门面参数表、迁移里的历史 DDL、兼容层两份格式（不是"该抽"）；
  - 规则过宽：红线写大了，应该加 `except` 或改规则（改规则要留理由）。
- **unclear**：证据不足（样本太薄 / 判据本身有歧义）。**判不了就写判不了**，不许猜 true 来刷绿。

逐 kind 的通过线：

| kind | true 的判据 | false 的典型 |
|---|---|---|
| dead | 产品代码里确实没人引用（只剩脚本/测试，或真没人）；该删或该接上 | 有动态入口（反射/路由/字符串）在用它；那是判据盲区，写清位置 |
| clone | 逐字近乎相同，**且** 要么共变 ≥50%（该抽），要么你确认该保留但需要统一 | 门面参数表、迁移 DDL、生成契约旁路副本——同形不同义 |
| cycle | 两组设计模块真的互相依赖，拆得动 | 导航/路由、父子板块、组装根接线造成的形状（结构性环本就单列） |
| hub | 设计上的公共入口（契约层/基础设施），该被很多人依赖 | 偶然耦合：只因为某个脚本/测试什么都 import 它，扇入虚高 |
| redline | 真越界（依赖方向违反你立的规矩） | 规则写得太宽/太窄，应改规则并留新理由 |

## 四、开发时就写：什么时候补标

1. **改完代码、重扫之后**：`precision` 的「未标注」条数应该归零；「陈旧标注」要逐条回收（发现没了，标注也该退休）。
2. **同一个改动里**：改代码的提交里带上标注改动（判断和代码同一次落地，别攒到最后）。
3. **合并前**：CI 里跑 `precision`，退出码 0 才算过（下面有 workflow 片段）。
4. **改口径之后**：如果 vibe-lens 升级了判据（比如新的 `script_only` 档），受影响的条目重标一遍，`why` 里写清"旧口径为什么不再适用"。

## 五、照着跑的工作流

```powershell
# 1) 扫（只读；产物在 vibe-lens 家）
python <vibe-lens>/src/vibe_lens.py --repo . --no-analyze --out <临时目录>

# 2) 看标注差在哪（两行最关键）
python <vibe-lens>/eval/precision.py --repo koi --labels docs/vibe-lens --out <临时目录>
#   「未标注」= 新发现，要补
#   「陈旧标注」= 发现已消失，要回收（把条目挪进 label_history，别直接删掉历史）

# 3) 读代码 → 写 JSON → 再跑一次，直到退出码 0
```

标注文件放在**你自己仓里**（例如 koi 的 `docs/vibe-lens/koi.json`；`--labels` 收的是**目录**，文件名必须是 `<repo>.json`），用 `--labels` 指过去——
这样"标注和代码同一个 PR"，不依赖 vibe-lens 仓有没有更新。

## 六、文件格式与校验（写错会当场抛）

```json
{
  "repo": "koi",
  "labeled_at": "2026-12-09T14:20+08:00",
  "findings": {
    "dead|lib/a.dart": {"verdict": "true", "why": "…", "by": "agent:koi-dev", "at": "2026-12-09T14:20+08:00"}
  },
  "label_history": [
    {"key": "clone|clone-old", "why": "当时为什么标真", "by": "…", "at": "…", "dropped": "…", "reason": "发现被新 id 替代"}
  ]
}
```

校验规则（`eval/precision.py` 会抛）：`repo` 必须与扫描仓同名；`verdict` 只能是 `true/false/unclear`；
缺 `why` / `by` / `at` 直接报错；坏 JSON 直接报错。**不要为了变绿而标 true**——precision 分 kind 报，
不报总分，凑数没有用。

## 七、给 koi 的现成 prompt（贴进你们的 AGENTS / CLAUDE）

```text
本仓用 vibe-lens 做体检，产物在 <vibe-lens>/out/koi/。你的规矩：

1. 每次改完代码：跑 `python <vibe-lens>/src/vibe_lens.py --repo . --no-analyze --out <tmp>`，
   再跑 `python <vibe-lens>/eval/precision.py --repo koi --labels docs/vibe-lens --out <tmp>`。
2. 「未标注」的键：读到对应代码再判——true / false / unclear，写 why（指向文件:行）、by（你的名字）、at（当时时间）。
3. 「陈旧标注」：发现没了就回收进 label_history，写明哪天、为什么（别直接删历史）。
4. 判不了就写 unclear，不许猜 true；标完重跑，退出码 0 才算完成。
5. 标注文件和代码放同一个 PR。
```

## 八、koi 里的反例（照着这些校准，比读规则快）

- 「环」10 条里多数是导航/父子板块造成的形状 → `false`（附上 `relation` 与 cut_candidates 的依据）。
- 克隆里"门面参数表 / 迁移里的历史 DDL" → `false`（同形不同义）；真重复但共变 <50% → `true` 但 why 里写"别硬抽"。
- 生成契约的类型定义是**生成物**（路径 `/generated/` 或头部 `GENERATED`）→ 它出现在枢纽里是 `true`，但 why 写"生成契约层"。
- 只被脚本 import 的库文件（`script_only`）→ 如果那个脚本就是产品入口，判 `true` 并说明"入口在 tool/ 下"。

## 九、工具不替你负责的那一段

机器能查：键是否存在、三态是否合法、署名/时间有没有、陈旧条目点名、按 kind 算覆盖率。
**查不了**：`why` 写得对不对、判 true/false 是否公允。那一段标「人工 review」，由 lead 或另一个 agent 复核
（不共用作者上下文，规则 50）。
