#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
vibe-lens 自检（quick-test）：对已知夹具跑扫描器，逐项断言期望值。
这里专治"报告数字造假"一类 bug——尤其验证：报告的 file:line 必须能在
源文件对应行找到 sample 文本（2026-11-28 行号偏移事故的回归测试），
以及传递死码链必须被抓到（dead_a→dead_b，零引用检查的天盲区）。
"""
import importlib.util
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("vibe_lens", ROOT / "src" / "vibe_lens.py")
vibe_lens = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vibe_lens)

# 夹具可参数化（默认仍是金夹具）：mutate_check 用它对"弄坏的副本"跑同一套断言
FIXTURE = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "testdata" / "fixture"
LINE_COMMENT = __import__("re").compile(r"//.*$")

failures = []
def check(name, cond, detail=""):
    print(f"{'PASS' if cond else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        failures.append(name)

f = vibe_lens.scan(FIXTURE, Path(tempfile.mkdtemp()) / "fixture", analyze=False)
t = f["totals"]

check("夹具共 7 个 dart 文件（5 + 死码链 2）", t["dart_files"] == 7, str(t))
check("main 可达 4（main/live/dup_a/dup_b）", t["reachable_from_main"] == 4, str(t))
check("孤儿 = dead_a + orphan（零引用）",
      f["orphans"] == ["lib/dead_a.dart", "lib/orphan.dart"], str(f["orphans"]))
check("传递死码 = dead_b（被死掉的 dead_a 引用）",
      [d["file"] for d in f["transitive_dead"]] == ["lib/dead_b.dart"]
      and f["transitive_dead"][0]["referenced_by"] == ["lib/dead_a.dart"],
      str(f["transitive_dead"]))
check("仅测试引用 0", t["test_only"] == 0, str(t))

cross = [c for c in f["clones_human"] if c["cross_file"]]
check("跨文件克隆簇 ≥1（dup_a ↔ dup_b）", len(cross) >= 1, str(len(cross)))

# 行号真实性：报告的 start 行反查源文件，归一化后必须等于 sample[0]
import re
def norm(s):
    return re.sub(r"\s+", " ", LINE_COMMENT.sub("", s).strip())

line_truth, checked = True, 0
for c in cross:
    for m in c["members"]:
        path = FIXTURE / m["file"]
        raw = path.read_text(encoding="utf-8").splitlines()
        got = norm(raw[m["start"] - 1]) if 0 < m["start"] <= len(raw) else ""
        checked += 1
        if got != m["sample"][0]:
            line_truth = False
            print(f"      行号错位: {m['file']}:{m['start']} 期望「{m['sample'][0]}」实际「{got}」")
check(f"克隆行号全部可回源验证（{checked} 处）", line_truth and checked > 0)

check("出厂语法门（产品沙盘 JS 可编译）", f.get("_gate") == [], str(f.get("_gate")))

# 只读边界（边界 6 / 规则 10）：产物目录落在目标仓内必须被拒——
# 体检仪不咬病人；把它变成机器判据，不靠"我记得只读"的自觉。
import shutil
tmp = Path(tempfile.mkdtemp())
shutil.copytree(FIXTURE, tmp / "fixture")
inside = (tmp / "fixture") / "_out_guard"
try:
    vibe_lens.scan(tmp / "fixture", inside, analyze=False)
    guard_ok = False
    print("      scan 没有拒绝目标仓内的产物目录（会往病人身上写东西）")
except ValueError:
    guard_ok = True
finally:
    shutil.rmtree(tmp, ignore_errors=True)
check("目标仓内禁止写产物（越界即拒绝）", guard_ok)

# ---- 语义标注（板块"各管什么"）：标注库在 vibe-lens 自己这边，目标仓只读 ----
# 断言重点不是"有个数字"，而是标注落在正确板块上、陈旧标注被点名、写标注不碰目标仓。
LBL_TEXT = "夹具主逻辑与入口"
STALE = "lib/gone"
lbl_env = os.environ.get("VL_LABELS")
if lbl_env:
    # 看守用（mutate_check M4）：外部塞进来的标注库可能是错位的，本检查不许改写它
    lbl_file = Path(lbl_env)
else:
    lbl_file = Path(tempfile.mkdtemp()) / "labels" / "fixture.json"
    vibe_lens.set_labels(lbl_file, FIXTURE, {f["modules"][0]["module"]: LBL_TEXT}, by="test")
    vibe_lens.set_labels(lbl_file, FIXTURE, {STALE: "陈旧标注：这个板块已不存在"}, by="test")
f2 = vibe_lens.scan(FIXTURE, Path(tempfile.mkdtemp()) / "fixture", analyze=False, labels_path=lbl_file)
by_mod = {m["module"]: m for m in f2["modules"]}
mod0 = f["modules"][0]["module"]
check("标注落在正确板块上（不是只数个数）",
      (by_mod.get(mod0) or {}).get("label") == LBL_TEXT, str(by_mod.get(mod0)))
check("标注覆盖 1/N + 未标注清单齐全",
      f2["labels"]["labeled"] == 1 and len(f2["labels"]["unlabeled"]) == len(f2["modules"]) - 1,
      str(f2["labels"]))
check("陈旧标注被点名（板块已不存在）", f2["labels"]["orphan_labels"] == [STALE], str(f2["labels"]))
check("标注写入不碰目标仓（只读边界不因标注松口）",
      f2["scan_stats"]["read_only_verified"] is True, str(f2["scan_stats"]))

# 缺标注文件 = "没标注"；坏 JSON = "读坏"——两种事不许混（规则 11）
bad = Path(tempfile.mkdtemp()) / "bad.json"
bad.write_text("{这不是 json", encoding="utf-8")
try:
    vibe_lens.load_labels(bad)
    bad_ok = False
except ValueError:
    bad_ok = True
check("坏标注文件必须抛错，不当成没标注", bad_ok)

print("=" * 40)
if failures:
    print(f"SELF-CHECK FAIL：{len(failures)} 项不过 -> {failures}")
    sys.exit(1)
print("SELF-CHECK PASS：全部断言通过")
