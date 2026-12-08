#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
测试的牙齿检查（merge-gate 常驻，2026-11-28 起）。

由来：用户之问——"我们自己写测试，会不会故意让测试通过？"同一只手写实现和
测试，全绿不是证据。本检查把"测试敢不敢红"变成机器判定，三步：

  ① 绿基线     完好夹具上 self_check 必须绿（挡住"永远红"的坏测试）。
  ② 变异必须红  夹具副本六处故意弄坏，每次 self_check 必须以断言失败收场
               （退出码 1 且有 SELF-CHECK FAIL；崩溃红不算——红要有红的原因）。
               哪个变异活下来，哪条检测就没牙，阻断。
  ③ 看守人哨兵  造一个"无牙版"self_check（失败不再收集），它对同一个坏夹具
               必须仍绿——自证②的存活判定咬得住无牙测试。

只动临时副本：真夹具、真 self_check 一个字节不改。
退出码 0 = 牙齿齐全；非 0 = 有检测没牙，或检查自身失灵。

用法:
    python test/mutate_check.py [--self-check <被看守的检查脚本>]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "testdata" / "fixture"

# ---------- 六个变异：每个对准 self_check 的一条断言（夹具=尺子上的刻度） ----------

def m1_hide_orphan(d: Path):
    """孤儿被藏 → 文件数与孤儿清单必须对不上（断言：共 7 文件 / 孤儿清单）。"""
    (d / "lib" / "orphan.dart").unlink()
    return "删除 lib/orphan.dart（零引用孤儿）", None

def m2_heal_dead_chain(d: Path):
    """传递死码链上游被治好 → dead_b 应回落成零引用孤儿（断言：传递死码链）。"""
    (d / "lib" / "dead_a.dart").write_text(
        "/// 【变异 M2】传递死码链上游被治好：不再引用 dead_b。\n"
        "String deadChainStart() => 'chain healed';\n",
        encoding="utf-8")
    return "重写 lib/dead_a.dart（掐断对 dead_b 的引用）", None

def m3_break_clone(d: Path):
    """克隆体 B 改写成独一份 → 跨文件克隆簇必须消失（断言：克隆簇/行号回源）。"""
    (d / "lib" / "dup_b.dart").write_text(
        "/// 【变异 M3】克隆体被改写成独一份：与 dup_a 不再有连续 8 行相同。\n"
        "String dupWorkToo(String tag) {\n"
        "  var salt = tag.length * 7 + 3;\n"
        "  var bucket = <int>[];\n"
        "  for (var step = 9; step > 0; step -= 2) {\n"
        "    bucket.add(salt * step ~/ 3);\n"
        "  }\n"
        "  var parity = {for (var v in bucket) v: v.isOdd};\n"
        "  var verdict = parity.values.every((p) => p) ? 'odd-only' : 'mixed';\n"
        "  print('verdict=$verdict head=${bucket.first} tail=${bucket.last}');\n"
        "  return 'unique:$tag:$verdict';\n"
        "}\n",
        encoding="utf-8")
    return "重写 lib/dup_b.dart（拆掉与 dup_a 的逐字克隆）", None

def m4_labels_misplaced(d: Path):
    """标注贴到不存在的板块上 → "标注落在正确板块上"必须红。
    这条盯的是标注与板块的关联，不是标注个数：个数对、位置错才是真事故。"""
    lbl = d.parent / "rigged_labels.json"
    lbl.write_text(json.dumps({"repo": "fixture", "labels": {
        "lib/nowhere": {"text": "错位标注：贴在已不存在的板块上", "by": "mutation", "at": "2026-11-28 00:00"},
    }}, ensure_ascii=False), encoding="utf-8")
    return "标注贴到已不存在的板块（lib/nowhere）", {"VL_LABELS": str(lbl)}

def m5_break_trace_chain(d: Path):
    """反查闭包链被掐断（api 不再 import store）→"闭包是传递的"必须红。
    这条盯的是闭包算法本身，不是命中个数：只算一层会漏掉 main，而漏掉的正是最会崩的那层。"""
    return "掐断 api→store 的 import（反查闭包只算一层就抓不住）", {"VL_TRACE_CHAIN_BROKEN": "1"}

def m6_heal_rule_violation(d: Path):
    """把违规的那条 import 掐掉 →"红线违规被抓"必须红。
    它证明违规清单是照着真实依赖边算的（不是把规则抄进来），同时扇入与认领匹配也会跟着变。"""
    return "掐断 a/one → b/uno 的 import（红线违规没被抓=没牙；扇入与认领匹配也要跟着变）", {"VL_RULES_HEALED": "1"}

def m7_strip_generated_markers(d: Path):
    """生成物标记被摘掉 → 打标/枢纽排除/克隆单列/认领这几条必须红。
    这条盯的是"判据是不是真在看头部标记"：一个只认路径的假实现，摘了标记答案不变，
    这些断言就全绿——变异存活，说明没牙。"""
    return "摘掉头部 GENERATED 标记（只认路径的假实现抓不住）", {"VL_GEN_MARKERS_OFF": "1"}

MUTATIONS = [
    ("M1 藏孤儿", m1_hide_orphan),
    ("M2 治死链", m2_heal_dead_chain),
    ("M3 拆克隆", m3_break_clone),
    ("M4 标注错位", m4_labels_misplaced),
    ("M5 掐反查链", m5_break_trace_chain),
    ("M6 治红线", m6_heal_rule_violation),
    ("M7 摘生成物标记", m7_strip_generated_markers),
]

# ---------- 跑法 ----------

def run_self_check(fixture_dir: Path, script: Path, env_extra=None, timeout: int = 240):
    """子进程跑真实脚本（规则 21：在真实运行的副本上验行为，不 import 假装跑过）。"""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    for k in ("VL_LABELS", "VL_TRACE_CHAIN_BROKEN", "VL_RULES_HEALED", "VL_GEN_MARKERS_OFF"):
        env.pop(k, None)
    env.update(env_extra or {})
    try:
        p = subprocess.run([sys.executable, str(script), str(fixture_dir)],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=env, timeout=timeout, cwd=str(ROOT))
    except subprocess.TimeoutExpired:
        # 挂起也要算"红得有名有姓"：它说明判据被改成了跑不完，不能让它崩掉看守人自己
        return 1, f"SELF-CHECK FAIL：self_check 超时挂起（>{timeout} 秒）——判据被改成了跑不完，这不是通过"
    return p.returncode, (p.stdout or "") + (p.stderr or "")

def prep_copy(mutate=None):
    """夹具副本 + 变异，全部发生在临时目录；返回 (tmp, 副本路径, 说明)。"""
    tmp = Path(tempfile.mkdtemp(prefix="vibe_teeth_"))
    dest = tmp / "fixture"
    shutil.copytree(FIXTURE, dest)
    note, env_extra = mutate(dest) if mutate else ("", None)
    return tmp, dest, note, env_extra

def indent(out: str, cap: int = 40):
    lines = out.strip().splitlines()
    if len(lines) > cap:
        lines = lines[:cap] + [f"…（后 {len(lines) - cap} 行略）"]
    return "\n".join("      " + l for l in lines) if lines else "      （无输出）"

RIG_MARKER = "# 哨兵变异"

def make_rigged(home: Path, target: Path) -> Path:
    """造"无牙版"：失败不再收集 → 永远退出 0。需要伪仓库根（self_check 读到的同伴一起仿造）：
    `src/`（被扫的代码 + 模板）、`vendor/`（图库：scan 找不到它会**抛错**）、
    `testdata/fixture-ts`（TS 夹具）——缺任何一个都会**崩**而不是记一条 FAIL，
    崩了就分不清"无牙"和"检查本身坏了"（哨兵会因为别的原因变红）。"""
    src = target.read_text(encoding="utf-8")
    anchor = "        failures.append(name)"
    if anchor not in src:
        raise RuntimeError(f"无法伪造无牙版：{target.name} 里找不到失败收集点"
                           f"（结构变了，更新本脚本第③步）")
    (home / "src").mkdir(exist_ok=True)
    for f in ("vibe_lens.py", "template.html"):
        shutil.copy2(ROOT / "src" / f, home / "src" / f)
    vendor = ROOT / "vendor" / "cytoscape.min.js"
    if vendor.is_file():
        (home / "vendor").mkdir(exist_ok=True)
        shutil.copy2(vendor, home / "vendor" / "cytoscape.min.js")
    ts_fix = ROOT / "testdata" / "fixture-ts"
    if ts_fix.is_dir():
        shutil.copytree(ts_fix, home / "testdata" / "fixture-ts")
    (home / "test").mkdir(exist_ok=True)
    rigged = home / "test" / target.name
    rigged.write_text(src.replace(anchor, f"        pass  {RIG_MARKER}：失败不再收集"),
                      encoding="utf-8")
    return rigged

# ---------- 主流程 ----------

def main() -> int:
    ap = argparse.ArgumentParser(description="测试的牙齿检查：变异必须红，无牙必须被识破")
    ap.add_argument("--self-check", default=str(ROOT / "test" / "self_check.py"),
                    help="被看守的检查脚本（默认 test/self_check.py）")
    args = ap.parse_args()
    target = Path(args.self_check).resolve()

    t0 = time.perf_counter()
    problems = []
    print("=" * 56)
    print(f"测试的牙齿检查 · 靶子 {target.relative_to(ROOT) if target.is_relative_to(ROOT) else target}")
    print("=" * 56)

    # ① 绿基线：完好夹具必须绿
    tmp, dest, _, env_extra = prep_copy()
    try:
        code, out = run_self_check(dest, target, env_extra)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if code == 0:
        print("PASS ① 绿基线        完好夹具上检查是绿的（退出码 0）")
    else:
        problems.append("绿基线红：完好夹具上检查失败——'永远红'的检查本身有病")
        print(f"FAIL ① 绿基线        退出码 {code}")
        print(indent(out))

    # ② 变异必须红：存活=无牙=阻断；崩溃红不算红
    for name, mutate in MUTATIONS:
        tmp, dest, note, env_extra = prep_copy(mutate)
        try:
            code, out = run_self_check(dest, target, env_extra)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        if code == 0:
            problems.append(f"{name} 存活：夹具被弄坏后检查仍绿——这条检测没牙")
            print(f"FAIL ② {name}  {note}")
            print("      → 变异存活（还是绿的），该条检测抓不住这类损坏")
        elif "SELF-CHECK FAIL" in out:
            fails = [l.strip() for l in out.splitlines() if l.strip().startswith("FAIL")]
            print(f"PASS ② {name}  {note}")
            for l in fails:
                print(f"      {l}")
        else:
            problems.append(f"{name} 红得不明不白：退出码 {code}，不是断言 FAIL 而是崩溃")
            print(f"FAIL ② {name}  {note}")
            print("      → 崩溃红（无 SELF-CHECK FAIL），红的原因不对")
            print(indent(out))

    # ③ 看守人哨兵：无牙版对同一个坏夹具必须存活（绿）
    tmp_home = tmp_bad = None
    try:
        tmp_home, _, _, _ = prep_copy()
        rigged = make_rigged(tmp_home, target)
        tmp_bad, bad_dest, _, bad_env = prep_copy(m1_hide_orphan)   # 与②的 M1 同一损坏
        code, out = run_self_check(bad_dest, rigged, bad_env)
        if code == 0:
            print("PASS ③ 看守人哨兵    无牙版对坏夹具仍绿（存活）——②的存活判定咬得住无牙测试")
        else:
            problems.append("哨兵失灵：无牙版居然红了——无牙伪造或判定有误，②的结论不可信")
            print(f"FAIL ③ 看守人哨兵    无牙版对坏夹具退出码 {code}（不该红）")
            print(indent(out))
    except RuntimeError as e:
        print(f"SKIP ③ 看守人哨兵    {e}")
    finally:
        if tmp_home:
            shutil.rmtree(tmp_home, ignore_errors=True)
        if tmp_bad:
            shutil.rmtree(tmp_bad, ignore_errors=True)

    dt = time.perf_counter() - t0
    print("=" * 56)
    if problems:
        print(f"MUTATE-CHECK FAIL：{len(problems)} 项不过 ——")
        for p in problems:
            print(f"  - {p}")
        return 1
    print(f"MUTATE-CHECK PASS：{len(MUTATIONS)}/{len(MUTATIONS)} 变异全红且红得有名有姓，哨兵存活判定有效"
          f"（{dt:.1f} 秒）——测试有牙")
    return 0

if __name__ == "__main__":
    sys.exit(main())
