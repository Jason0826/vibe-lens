#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
vibe-lens 自检（quick-test）：对已知夹具跑扫描器，逐项断言期望值。
这里专治"报告数字造假"一类 bug——尤其验证：报告的 file:line 必须能在
源文件对应行找到 sample 文本（2026-11-28 行号偏移事故的回归测试）。
"""
import importlib.util
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("vibe_lens", ROOT / "src" / "vibe_lens.py")
vibe_lens = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vibe_lens)

FIXTURE = ROOT / "testdata" / "fixture"
LINE_COMMENT = __import__("re").compile(r"//.*$")

failures = []
def check(name, cond, detail=""):
    print(f"{'PASS' if cond else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        failures.append(name)

f = vibe_lens.scan(FIXTURE, Path(tempfile.mkdtemp()) / "fixture", analyze=False)
t = f["totals"]

check("夹具共 5 个 dart 文件", t["dart_files"] == 5, str(t))
check("main 可达 4（main/live/dup_a/dup_b）", t["reachable_from_main"] == 4, str(t))
check("孤儿恰好是 lib/orphan.dart", f["orphans"] == ["lib/orphan.dart"], str(f["orphans"]))
check("传递死码 0", t["transitive_dead"] == 0, str(t))
check("仅测试引用 0", t["test_only"] == 0, str(t))

cross = [c for c in f["clones_human"] if c["cross_file"]]
check("跨文件克隆簇 ≥1（dup_a ↔ dup_b）", len(cross) >= 1, str(len(cross)))

# 行号真实性：报告的 start 行反查源文件，归一化后必须等于 sample[0]
def norm(s):
    return __import__("re").sub(r"\s+", " ", LINE_COMMENT.sub("", s).strip())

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

print("=" * 40)
if failures:
    print(f"SELF-CHECK FAIL：{len(failures)} 项不过 -> {failures}")
    sys.exit(1)
print("SELF-CHECK PASS：全部断言通过")
