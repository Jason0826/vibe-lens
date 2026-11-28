# vibe-lens

> 给 vibe coder 的代码体检仪。**谁读**：vibe coder（人）在收口时看沙盘；agent 在收口前跑自检。
> **解决什么**：AI 写的代码没人读，项目是个黑盒——死代码在堆积、相似逻辑在重复、谁也不知道。
> 它把这两样变成图上看得见的颜色：**从没被点亮的是死码候选，挤在一起的是克隆簇**。

## 用法

```powershell
python src/vibe_lens.py --repo <任意仓库路径>        # 产物 -> out/<仓库名>/
python src/vibe_lens.py --repo <路径> --no-analyze   # 跳过 dart analyze（快）
```

对目标仓库**只读**；产物（沙盘 HTML + findings.json + graph.json）都写在 vibe-lens 自己家。

## 产出怎么读

| 文件 | 是什么 |
|---|---|
| `<仓库名>-map.html` | 全景沙盘：节点=文件（大小=行数），线=import；红=零引用孤儿，橙红=传递死码，黄=仅测试引用，**橙框=参与克隆**。右侧是死码与克隆清单 |
| `findings.json` | 全部数字与明细（孤儿/传递死码/克隆簇/analyzer 警告），供机器与后续轮次比对 |
| `graph.json` | 图的原始数据（节点/边），给未来的时间线与运行时透视用 |

## 现在能抓什么、不能抓什么（诚实条款）

```
能  文件级死码（零引用 + 传递死码 + 仅测试引用）
能  逐字相同 ≥8 行的克隆（跨文件/同文件），生成物单列不计
不能  改了名字/换顺序的"相似逻辑"（v1 换 token 级）
不能  文件内死函数的完整覆盖（借 dart analyze 的 unused_*/dead_code，间接报告）
只扫  Dart/Flutter 包；Java / TS / 运行时透视在路线图上
```

## ROADMAP

| 版本 | 内容 | 状态 |
|---|---|---|
| v0.1 | 多仓库参数化 + 夹具自检 + AGENTS.md 治理 | ✅ 本次 |
| v0.2 | token 级克隆（抓改名的复制粘贴）+ 克隆白名单 | 待做 |
| v0.3 | Java 侧扫描（koi 的 engine/jvm-host/android-host 有 203 个文件） | 待做 |
| v0.4 | 运行时透视：VM coverage 点亮真实用过的链路，没亮过的=动态死码候选 | 待做 |
| v0.5 | 时间线与热点：从 git 历史算 churn，"AI 原地打转"检测 | 待做 |
| v2 | 常驻 watch 面板（实时亮） | 远期 |

## 自检

```powershell
python test/self_check.py   # 对 testdata/fixture 逐项断言；克隆行号必须能回源验证
```

夹具里故意埋了 1 个孤儿和 1 对克隆——**它们就是尺子上的刻度**：改了夹具必须同步改 self_check 的期望值（规则 45）。工程纪律见 [AGENTS.md](AGENTS.md)。
