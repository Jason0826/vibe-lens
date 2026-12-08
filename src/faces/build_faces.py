#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# @tool name: vl-build-faces
# @tool desc: 用同一份体检数据渲染三张候选脸，产物过语法门后落到 out/
# @tool when: 想对比三种版式，或候选脸要出厂换防时
# @tool cmd: python src/faces/build_faces.py [--data ...] [--out ...]
# @tool kind: build
"""三胞胎实验：同一份体检数据 × 三张脸。产物在 out/koi-faces/。

2026-12-08（P2 自审发现的真问题）：这个脚本以前是**模块级代码**——import 它就等于跑一遍、
还会往 out/ 写文件。自扫时它被报成"没人引用"，根因不是没人用，是它没有入口声明。
现在收进 main() + `if __name__ == "__main__"`：既是入口（探测器认得），import 也不再产生副作用。
"""
import sys
import json
import datetime
import argparse
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    spec = importlib.util.spec_from_file_location("vibe_lens", ROOT / "src" / "vibe_lens.py")
    vibe_lens = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vibe_lens)

    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "out" / "koi"), help="graph.json/findings.json 所在目录")
    ap.add_argument("--out", default=str(ROOT / "out" / "koi-faces"))
    args = ap.parse_args(argv)
    data_dir, out = Path(args.data), Path(args.out)

    graph = json.loads((data_dir / "graph.json").read_text(encoding="utf-8"))
    findings = json.loads((data_dir / "findings.json").read_text(encoding="utf-8"))
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    stamp = json.dumps({"built": now, "repo": findings["repo"]}, ensure_ascii=False)

    out.mkdir(parents=True, exist_ok=True)
    for f in sorted(Path(__file__).parent.glob("face_*.html")):
        face = f.stem[len("face_"):]
        tpl = f.read_text(encoding="utf-8")
        html = (tpl.replace("__DATA__", json.dumps(graph, ensure_ascii=False))
                   .replace("__FINDINGS__", json.dumps(findings, ensure_ascii=False))
                   .replace("__STAMP__", stamp))
        parts = face.split("_")
        dest = out / f"{parts[0].upper()}-{parts[1]}.html"
        dest.write_text(html, encoding="utf-8")
        gate = vibe_lens.js_gate(dest)
        # js_gate 返回 {status,fails,reason}：没跑成（missing/failed）也算不过——不能把"没跑"当通过
        fails = list(gate.get("fails") or [])
        if gate.get("status") != "ran":
            fails.append(gate.get("reason") or f"语法门没跑成（{gate.get('status')}）")
        print(f"脸 {face} -> {dest.name}  语法门 {'PASS' if not fails else 'FAIL ' + '; '.join(fails)}")
        if fails:
            return 1
    print(f"数据: {findings['repo']} | 三胞胎生成完毕 {now}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
