#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""三胞胎实验：同一份体检数据 × 三张脸。产物在 out/koi-faces/。"""
import sys, json, datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "out" / "koi"
OUT = ROOT / "out" / "koi-faces"

graph = json.loads((DATA / "graph.json").read_text(encoding="utf-8"))
findings = json.loads((DATA / "findings.json").read_text(encoding="utf-8"))
now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
stamp = json.dumps({"built": now, "repo": findings["repo"]}, ensure_ascii=False)

OUT.mkdir(parents=True, exist_ok=True)

for face in ("a_report", "b_map", "c_paper"):
    tpl = (Path(__file__).parent / f"face_{face}.html").read_text(encoding="utf-8")
    html = (tpl.replace("__DATA__", json.dumps(graph, ensure_ascii=False))
               .replace("__FINDINGS__", json.dumps(findings, ensure_ascii=False))
               .replace("__STAMP__", stamp))
    dest = OUT / f"{face.split('_')[0].upper()}-{face.split('_')[1]}.html"
    dest.write_text(html, encoding="utf-8")
    print(f"脸 {face} -> {dest.name}")
print(f"数据: {findings['repo']} | 三胞胎生成完毕 {now}")
