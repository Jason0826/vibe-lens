#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""注入实验（候选池 P0 的第一半）：在真仓副本里埋已知问题，看扫描报不报。

为什么要有它：用户问"没有 evaluation 怎么让人信"。夹具证明的是"尺子能量出我埋的刻度"，
但夹具是玩具仓；这里把同样的已知问题埋进**真仓**（koi 的副本），看它在一个真实结构里
还报不报得出来。答案是我们自己埋的，所以赖不掉。

口径：
  · 只复制源码（跳过 .git / build / node_modules / out），所以共变率必然算不了——与召回无关
  · 每条注入都记「该出现在哪个字段」，逐条断言，缺一条就红（退出码 1）
  · 不碰原仓：副本在临时目录里，用完删

用法：python eval/inject_recall.py [--repo <真仓>] [--keep]
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VIBE = ROOT / "src" / "vibe_lens.py"

W = str  # Path 简写

def write(p: Path, text: str):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")

def clone_repo(src: Path, dst: Path):
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(".git", "build", "node_modules", "out"))

def inject(work: Path):
    """返回 [(说明, 断言函数)]：每个注入都带一条"该被报出来"的检查。"""
    lib = work / "ui" / "lib" / "src"
    checks = []

    # ① 孤儿 ×3：谁都不 import 它们
    orphans = []
    for i in range(1, 4):
        rel = f"ui/lib/src/engine/zz_inject_orphan_{i}.dart"
        write(work / rel, f"// injected orphan {i}\nString zzOrphan{i}() => 'X{i}';\n")
        orphans.append(rel)
        checks.append((f"孤儿 {rel}", lambda f, r=rel: r in f.get("orphans", [])))

    # ② 传递死码 ×2：A 引用 B、A 没人引用 → A 孤儿，B 是"被死掉的 A 引用"
    a = "ui/lib/src/engine/zz_chain_a.dart"
    b = "ui/lib/src/engine/zz_chain_b.dart"
    write(work / a, "import 'zz_chain_b.dart';\nString zzChainA() => zzChainB();\n")
    write(work / b, "String zzChainB() => 'CB';\n")
    checks.append((f"传递死码 {b}（被 {a} 引用）",
                   lambda f, r=b, src=a: any(d.get("file") == r and src in (d.get("referenced_by") or [])
                                             for d in f.get("transitive_dead", []))))

    # ③ 文件环 ×1：两个文件互相 import（都是孤儿，但环与可达性无关）
    x = "ui/lib/src/engine/zz_cycle_x.dart"
    y = "ui/lib/src/engine/zz_cycle_y.dart"
    write(work / x, "import 'zz_cycle_y.dart';\nString zzCycleX() => zzCycleY();\n")
    write(work / y, "import 'zz_cycle_x.dart';\nString zzCycleY() => zzCycleX();\n")
    checks.append((f"文件环 {x} ↔ {y}",
                   lambda f, p=(x, y): any(set(p) <= set(g) for g in (f.get("structure") or {}).get("cycles_file", []))))

    # ④ 逐字克隆 ×1 簇：两段 9 行完全相同（>= 克隆窗口 8 行）
    body = "".join(f"String zzClone{i}() => 'ZC{i}';\n" for i in range(1, 10))
    c1 = "ui/lib/src/engine/zz_clone_a.dart"
    c2 = "ui/lib/src/engine/zz_clone_b.dart"
    write(work / c1, body)
    write(work / c2, body)
    checks.append((f"克隆簇 {c1} ↔ {c2}",
                   lambda f, p=(c1, c2): any(set(p) <= {m["file"] for m in c.get("members", [])}
                                            for c in f.get("clones_human", []))))

    # ⑤ 生成物诱饵：路径带 /generated/ 且被 11 个文件 import（扇入 11 ≥ 枢纽阈值 10）
    #    该被"打标 + 从人工枢纽里排除 + 单列进 hubs_generated"，而不是当成人工枢纽报出来
    gen = "ui/lib/src/generated/zz_injected_contract.dart"
    write(work / gen, "// GENERATED — do not edit\nexport const zzInjectedContract = 'GEN';\n")
    for i in range(11):
        write(work / f"ui/lib/src/engine/zz_user_{i}.dart",
              f"import '../generated/zz_injected_contract.dart';\n"
              f"String zzUser{i}() => zzInjectedContract;\n")
    checks.append((f"生成物 {gen} 被打标",
                   lambda f, r=gen: r in (f.get("generated_files") or [])))
    checks.append((f"生成物 {gen} 被单列进 hubs_generated（不进人工枢纽）",
                   lambda f, r=gen: any(h.get("file") == r for h in (f.get("rules") or {}).get("hubs_generated", []))
                   and not any(s.get("kind") == "hub" and s.get("file") == r for s in (f.get("signals") or []))))
    return checks

def main() -> int:
    ap = argparse.ArgumentParser(description="注入实验：真仓副本里埋已知问题，量召回")
    ap.add_argument("--repo", default=r"E:\git-workspace\repos\koi", help="真仓路径（只读，会复制一份）")
    ap.add_argument("--keep", action="store_true", help="保留副本目录（排查用）")
    args = ap.parse_args()
    src = Path(args.repo).resolve()
    if not src.is_dir():
        print(f"目标仓不存在：{src}")
        return 2

    tmp = Path(tempfile.mkdtemp(prefix="vibe_eval_"))
    work = tmp / src.name
    out = tmp / "out"
    clone_repo(src, work)
    checks = inject(work)

    r = subprocess.run([sys.executable, str(VIBE), "--repo", str(work), "--no-analyze",
                        "--out", str(out), "--labels", str(tmp / "l.json"), "--rules", str(tmp / "r.json")],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print("扫描失败（这本身就是一次 FAIL）：")
        print((r.stdout or "")[-2000:])
        print((r.stderr or "")[-2000:])
        return 1
    f = json.loads((out / "findings.json").read_text(encoding="utf-8"))

    print(f"注入实验 · 真仓副本 {src.name}（{f['totals']['source_files']} 源文件，原始 {len(checks)} 项注入）")
    ok = 0
    for label, fn in checks:
        hit = fn(f)
        ok += 1 if hit else 0
        print(f"{'PASS' if hit else 'FAIL'}  {label}")
    print(f"召回 {ok}/{len(checks)}")
    if not args.keep:
        shutil.rmtree(tmp, ignore_errors=True)
    else:
        print(f"副本保留在：{tmp}")
    return 0 if ok == len(checks) else 1

if __name__ == "__main__":
    sys.exit(main())
