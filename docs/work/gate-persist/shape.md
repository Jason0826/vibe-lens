---
slug: gate-persist
author: lead
created: 2026-12-08
---

# gate-persist

## 为什么改

`_gate` 只活在内存里：`findings.json` 里没有这个键，报告、对比弹窗和下一个 agent 都看不到"这次到底跑没跑语法门"。
检查做了却没人能复核，正是原则 47 说的假安全感；也是上一条工作单复审提的应改第 7 条。

## 影响面

- `src/vibe_lens.py`：`scan()` 里调换"写 findings.json"与"跑 js_gate"的顺序，门的结果随 findings 一起落盘。
- `test/self_check.py`：新增 1 条断言（结果必须落进 findings.json）。
- `CHANGELOG.md` + `VERSION`：0.6.7 → 0.6.8（版本对账要求两处一致，自检会查）。
- 不改判据、不碰图算法；页面里嵌的 findings 仍不含 `_gate`（门检的就是那一页，加了就变成"检的和发的不一致"）。

## 验收判据

1. 先红：把落盘挪回门之前，自检必须报 `FAIL 语法门结果落进 findings.json（不是只活在内存）`（2026-12-08 16:3x 实测，贴过原始输出）。
2. 后绿：`python test/self_check.py` → 210 PASS / 0 FAIL / 退出码 0；取数时刻写进 ship.md。
3. 读 `out/<repo>/findings.json` 能看到 `_gate.status`（复算命令：`python -c "import json;print(json.load(open('out/koi/findings.json'))['_gate']['status'])"`）。

## 不可逆决定

无（同一次提交里换顺序 + 加断言；没有数据迁移，产物重扫即可）

## 对抗评审

无（不可逆决定为空，按原则 52 直接做一版看）

## 未决问题

无
