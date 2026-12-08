---
slug: js-gate-missing-node
author: lead
created: 2026-12-08
---

# js-gate-missing-node

## 为什么改

`js_gate` 直接 `subprocess.run(["node", "--check", ...])`：机器上没装 node 时抛 `FileNotFoundError`，整次扫描在**写完产物之后**崩掉，用户拿到一堆文件却没有结论。
按原则 11（失败可区分于"没有"）与 14（要么降级并说清降级成什么，要么抛出）：这里应该返回「没跑成 + 原因」，而不是崩。

## 影响面

- `findings["_gate"]` 从 `list` 变成 `dict{status,fails,reason}`：自审 2 处断言要改（`test/self_check.py:102`、`:1676`）。
- 不读它的地方（确认过）：`src/template.html`、`eval/*.py`（`_gate` 零命中）。
- `SCHEMA_VERSION` 6 → 7：旧产物与新产物比会拒比，重扫一次即可（本仓一直在重扫，属预期）。
- 不碰图算法、克隆算法、判据核心，所以不需要跑变异的新变异项。

## 验收判据

1. **先红**：新增断言 `没装 node 时语法门说「没跑成」而不是崩`；在旧实现上跑 `python test/self_check.py`，必须看到它 FAIL（实测异常或形状不符），贴出输出。
2. 改完 `python test/self_check.py` 全绿，断言数 205 → 207（新增 2 条：正常机 status=ran / PATH 清空 status=missing）。
3. 复算命令与取数时刻写进 ship.md（原则 44）。

## 不可逆决定

无。（没有数据迁移、没有对外接口、没有第三方依赖变化；旧产物拒比靠重扫恢复）

## 对抗评审

无（不可逆决定为空，按原则 52 直接做一版看）

## 未决问题

无
