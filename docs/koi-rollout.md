# 给 koi：这轮 vibe-lens 能替你做什么（2026-12-08）

> 谁读：koi 的开发 agent / koi-lead。看完就能跑，不需要先读 vibe-lens 的源码。
> 这轮的目标：**看得更真（评测）· 看得更全（眼线）· 看得见趋势（热点/对比）· 能从"看见"走到"治好"（修复单）**。

## 一条命令，三份产物

```powershell
cd E:\git-workspace\repos\vibe-lens
python src/vibe_lens.py --repo ..\koi            # 默认不联网；7 只眼线能跑就跑，没装就报缺
```

产物（全在 vibe-lens 家，不写 koi）：

| 文件 | 给谁 | 里面是什么 |
|---|---|---|
| `out/koi/findings.json` | 机器 | 全部数字（`schema_version` + 稳定键），`hotspots` / `timeline` / `coverage` 都在这里 |
| `out/koi/tickets.json` / `tickets.md` | agent / 人 | **修复单**：一张五段（id / 在哪 / 为什么 / 怎么算完） |
| `out/koi/koi-map.html` | 人 | 沙盘：体检摘要 → 威胁清单 → 死码/克隆/结构 → 眼线 → 能力清单 |
| `out/koi/graph.json` | 机器 | 点线原始数据；节点带 `runtime` 三态（如果你给了 coverage） |

## 这轮新增的五件

1. **改动体检**（`--diff 上次的findings.json`）：碰了哪些枢纽 / 新长死码 / 越没越红线 / 测试动没动。
2. **修复单**（自动落 `tickets.md`）：死码"接上或删"、克隆按共变率分"该抽/别硬抽"、环给**最小断点**、
   枢纽"认领或拆分"、红线"改方向"。**它只是处方**，判定仍只在 findings.json。
3. **token 级克隆**（`findings.clones_token`）：改了名字的复制粘贴；**默认只报数不劝修**；
   想豁免就写 `labels/token-clone-ignore.json`（每条要 file/anchor/why/by/at，缺署名直接报错）。
4. **时间线与热点**（`findings.hotspots`）：`local_engine.dart` 改过 55 次、`local_stack.dart` 20 次、
   `home_page.dart` 10 次——都是"改得多且挂着结论"的文件，先看这三个。
5. **运行时透视**（`--coverage lcov.info`）：你跑完测试把 coverage 给它，它点亮"跑过"的行；
   **静态死码 ∩ 跑过 = 动态入口**（单列，修复单会写"别直接删"）。它自己不跑测试。

## 现在 koi 的数字（2026-12-08 18:0x，HEAD 请以 `findings.snapshot.repo_head` 为准）

- **146 源文件**；孤儿 0 / 传递死码 0 / **仅脚本引用 1**（`engine_command.dart`）/ 仅测试 0
- 人工克隆簇 **6**（一起改 2 / 各走各的 4）；token 克隆 **38 簇**（只报数）
- 结构待处理 **3**（1 文件环 + 2 枢纽：`failure.dart` 15、`ports/source_runtime.dart` 11）；
  结构性环 15 条单列（口径：父子/组装根接线，不计待处理）
- 修复单 **10 张**：1 仅脚本 + 6 克隆 + 1 文件环 + 2 枢纽
- 热点 **3 处**（见上）
- 精确率（人工标注）：死码 1/1、克隆 5/6、环 0/1、枢纽 2/2（**真 8/10**）；
  那条环是 `media_card_route ↔ media_page ↔ search_page ↔ search_route`——我们判它是导航环、不是真缠绕，
  你们不同意就把它认领掉（`--set-rule "ack-cycle: … = 理由"`），报告会立刻转 pass。

## 怎么把结果接给 agent（不给它截图）

```powershell
python src/vibe_lens.py --mcp     # MCP over stdio：vibe_lens_health / trace / diff 三个只读工具
```

工具参数只有 `repo`（+ trace 的 `keyword`、diff 的 `prev`）；返回值是 JSON 摘要。
stdout 只出协议消息，扫描日志走 stderr。

**标注标准**（开发时就写好，让精确率一直绿）：[docs/labeling-standard.md](labeling-standard.md)
——三态判据（true/false/unclear）逐 kind 写死、稳定键格式、什么时候补标、可直接贴进 agent 配置的 prompt。

**要给 koi 的话，只发这一页**：[docs/koi-agent-brief.md](koi-agent-brief.md)
——A 段贴 koi 的 AGENTS.md、B 段初始化标注文件、C 段贴 koi 的 CI；其余是判据与边界。

## 给 koi 的三条使用建议

1. **先看 `tickets.md` 的排序**：它按严重度（红线 > 死码 > 重复 > 环 > 枢纽）；每张单的 `done` 就是验收线，
   改完重扫一次，`--diff` 会说"消掉 / 新增"。
2. **枢纽别急着拆**：`failure.dart`、`source_runtime.dart` 是设计上的公共入口——认领（写理由+署名）比拆更对；
   认领后 `signals` 里 `acked=true`，健康摘要的"结构"那格会跟着变。
3. **动态入口先看再删**：若哪天你们给了 coverage，`engine_command.dart` 这类"只被脚本引用"的文件若被测试跑过，
   修复单会改口写"别直接删"——那是动态入口的证据，不是误报。

## 边界（也和 koi 有关）

- 对 koi **只读**：不写你们的文件，不跑你们的测试，不联网（`--eyes-net` 才问 npm registry）。
- 结论的每个数字都带取数时刻与复算命令；koi 一直在改，**别把某一天的数当承诺**（README §诚实条款同款）。
