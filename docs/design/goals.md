# 目标验收（goals）

> **状态：已实现（v0.6.16）**。`--goals` + `goals/<仓库名>.json` → `out/<仓库名>/goals.json`；
> 断言在 `test/goals_check.py`（23 条）。这一篇保留"为什么这么定"。

## 一句话

判"当初说的事做到没有"：目标是立项时写下的那句话，判据是绑在它上面的可复算证据。
不做会怎样：codebase 会一路"门禁全绿"地长下去，而立项时那句"全部站点可播"没人再提——
体检仪只量身体，不量承诺。

## 不可逆决定

1. **和 findings 是两把尺子，永远不合成一个分**。findings 回答"代码烂没烂"（本工具自己算），
   goals 回答"承诺兑现没有"（本工具不算，只判证据）。`goals.json` 独立产物、独立 schema；
   **不许**算出"健康分/达成率"之类的合成分——统一分数只会诱导刷分（规则 49/50）。
2. **三态，不是二态**：`pass` / `fail` / `unmeasured`。证据缺失、坏 JSON、取不到指标、
   **证据早于 HEAD 提交**、**分母变了**，一律 `unmeasured`——判不了不等于通过，也不等于失败。
3. **默认不执行命令**。`command` 类判据要显式 `--goals-run` 才跑；不跑就报 `not_run`。
   理由：本工具对外承诺"不替你跑测试/不联网"，这个口子必须由人来开。
4. **验收单住 `goals/<仓库名>.json`，不写进被测仓**（与标注库/规则库同一条边界）；
   验收单带 `repo` 字段，**对不上直接抛**——拷来的承诺不许静默套到别的仓。
5. **分母漂移 = 判不了，且工具不改分母**。目标的分母变了就是目标变更，要走人的正式修订；
   工具能做的只是把"声明 193 / 证据 293"两个数一起摆出来。

## 数据形状

验收单（人写，唯一声明处；一条判断一个 id）：

```json
{
  "schema_version": 1,
  "repo": "koi",
  "frozen_at": "2026-12-09（补记版：按 brief 倒推，不是真预注册）",
  "goals": [
    {"id": "S1a", "goal": "可播 ≥175/193", "kind": "artifact",
     "evidence": "docs/evidence/m3/s1-acceptance.json",
     "metric": {"path": "$.playable", "op": ">=", "value": 175,
                "denominator": 193, "denominator_path": "$.totalSites"},
     "blocker": "external:netdisk-cookie"},
    {"id": "S2", "goal": "契约唯一定义", "kind": "command", "cmd": "node gates/run-gates.mjs"},
    {"id": "M5", "goal": "能过日子", "kind": "manual", "question": "上手实测三数是多少？"}
  ]
}
```

三种 `kind`：`artifact`（只读一份证据 JSON）、`command`（登记过的命令，看退出码）、
`manual`（人的判断，机器只负责把问题原样交回去）。

产物 `goals.json` = `snapshot`（commit + 取数时刻）+ `totals`（三态计数）+ `items`
（每条带 `issues[]`：`missing_evidence` / `bad_evidence` / `metric_missing` / `stale_evidence` /
`denominator_drift` / `not_run` / `timeout` / `missing_command` / `nonzero_exit` / `needs_human`）。

## 边界 / 不做什么

- **不调用模型**：判定必须可复算（与建议层的三条硬约束同源）。
- **不替人定目标**：验收单由人（或 agent 代写、人签字）维护；工具只判，不改。
- **不自动改分母/阈值**：那是一次目标变更，不是一次修复。
- **不合成达成率**：三态各报各的（规则 51 的口径：只报计数 + 明细）。
- **不做长期趋势分**：`goals.json` 是快照；要比趋势，拿两份快照按 id 对账（工具不合并统计量）。

## 两次对账（同一份验收单，两个时间点）

`--goals-diff 旧goals.json`：按 **id** 比两份快照，回答"这个项目在变好还是变差"。

四个规矩：

1. **每个 id 恰好进一个桶**（`worsened` 恶化 / `unverifiable` 失去结论 / `still_bad` 仍然失败 /
   `fixed` 修复 / `still_unmeasured` 仍然判不了 / `stable_pass` 一直通过），
   并且**总数 = 各桶之和 + 目标变更**——差一个就是丢样本（规则 51 的对账）。
2. **"有结论 → 没结论"算退化，不算没变化**（`unverifiable`）。证据过期 / 分母漂移把一条从 pass
   变成判不了，是最容易被当成"没事"的那种退步。
3. **目标本身变了单列**：新增/移除的 id 进 `goal_changes`，不混进"修复/恶化"——
   改承诺不是进展，要走人的正式修订。
4. **口径不同不许比**：schema 版本不同、或不属于同一个仓的两份产物直接抛。

产物：`goals.json` 里多一个 `diff`（含 `same_commit`：同一棵树重扫时直接说"同一棵树重扫"，
不假装有变化）。

## 验收线

- 机器查：`test/goals_check.py` **33 条**——验收单形状（坏 JSON / 口径 / 错仓 / 重复 id /
  kind / 比较符 / manual 缺问题**必须抛**）· 证据三态（缺失 / 坏 JSON / 取不到指标 / 过阈值 /
  不够阈值）· **分母漂移判不了** · **证据早于 HEAD 判不了** · 非 git 仓照判 · 命令四态
  （默认 not_run / 退出 0 / 退出非 0 / 超时 / 缺命令）· **同一条命令只跑一次** ·
  人工判原样交回 · 验收单落在被测仓内部必须抛 · **两次对账 10 条**（六个桶各归其位 /
  "通过→判不了"算失去结论 / 新增移除单列 / 总数=各桶之和 / 同 commit 标记 / 口径不同与不同仓拒比）。
- 查不了：验收单写得对不对（目标是否真是当初那句、阈值是否拍脑袋）→ 「人工 review」。
- **工序坦白**：这批断言没有做到"实现前先红"——是边写边跑，当场见到两处红（分母漂移那条没被触发、
  `manual` 被当成 `command` 拒掉），修好后转绿。按本仓「红先于绿」的口径这不算完全合规；
  下次动判据前先补一次变异，把它变成有牙的证据。
- **变异已补（v0.6.16）**：`test/mutate_check.py` 的 `GOALS_MUTATIONS` 把"判承诺"这把尺子的四处判据分别弄坏——
  G1 关掉"过期/分母漂移→判不了"的闸门 / G2 不查证据新鲜度 / G3 错仓也照收 / G4 命令默认就执行；
  四处都必须让 `goals_check` **红得有名有姓**（不是崩掉）。变异打空（源码里找不到那段）也算阻断。

## 已知未做

- 模板/沙盘右侧还没有 goals 面板（这版只出 `goals.json` + 终端摘要）；
- `--set-goal` 之类的小编辑入口没做（手写 JSON，带 `frozen_at` 与署名）；
- 与 `--diff` 的"目标漂移"对账没做（两份 goals.json 比：哪条从 pass 掉到 fail）。
