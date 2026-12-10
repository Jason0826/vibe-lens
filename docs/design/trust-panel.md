# 信任面板（可观测性 v1）

> 状态：已实现（v0.6.18）。页面顶部折叠带 + `findings.trust` + 终端四行摘要。
> 断言在自检「信任面板 6 项」。视觉稿：`src/faces/trust-band-mock.html`（顶部带）、
> `src/faces/trust-rail-mock.html`（右栏卡，未采用——右栏已经很挤）。

## 一句话

体检报了一堆数字，用户真正要问的是"**我能不能信这次体检**"。
面板不等于再报一遍数字：它把"查了什么、没查什么、凭什么信、下一步"压到一屏。

## 不可逆决定

### 为什么是这四段

1. **必须有一段专门讲"没查什么"**。安全感不是"没有问题"，是"知道哪里没看"。
   只报查出几件事、不报没查几件事，等于给人一张缺角的化验单。
2. **证据必须带取数时刻 + 复算命令**。同一命令不同时刻结果不同（别人也在改代码）；
   没有时刻的"通过"不可复核。命令原文印在面板上，不让人去翻 README。
3. **下一步只取修复单**（前 3 张），不另写建议。建议是模型活，本工具只产判定与处方（规则 31）。
4. **折叠成一行**。面板默认不抢地图；展开是你主动要"看底牌"。

## 数据形状（`findings.trust`）

```json
{"schema_version": 1, "headline": "能看见一部分，另有 8 处判不了",
 "checked": {"source_files": 156, "modules": 25, "labels": {"labeled": 13, "total": 25},
             "eyes_ran": 1, "eyes_total": 4, "coverage": false, "gate": "ran"},
 "unknown": [{"kind": "eye-blocked", "text": "逻辑味道：装了 semgrep，但没给规则配置…"}],
 "evidence": {"scanned_at": "2026-12-10T11:38:51", "repo_head": "027efff…",
              "target_writes": 0, "files_fingerprinted": 1481,
              "recompute": ["python src/vibe_lens.py --repo koi --no-analyze"]},
 "next": [{"id": "dead|…", "kind": "script_only", "where": "…", "why": "…"}]}
```

`unknown[].kind` 是给机器分流的：`eyes`（显式关了）· `eye-missing` · `eye-blocked`（缺配置/要联网）·
`coverage` · `labels` · `structural` · `token` · `goals`。加新缺口必须落进这里，不许只写在页面文案里。

## 边界 / 不做什么

- **不评分、不给"信任度百分比"**：一个 87% 的信任分只会诱导刷分（规则 49）。
- **不替你补证据**：没装工具就说没装；面板不会假装"没有发现问题"。
- **不重复判定**：四段全部由既有字段派生（capabilities / coverage / labels / rules / goals / tickets），
  面板不新增任何一条判定。

## 验收线

- 机器查：自检 6 项——四段齐全 / **缺口要具体点名**（`--no-analyze` 与 no-coverage 两种）/
  证据带 `scanned_at` 与 `target_writes` / next 等于修复单前 3 张 / 页面有钩子与 `#selftest-trust` /
  页面里真有 `trust`。
- 截图：折叠一行、展开四栏（`#selftest-trust`）。
- 查不了：四段是否足够让人"敢动手" → 人工 review。
