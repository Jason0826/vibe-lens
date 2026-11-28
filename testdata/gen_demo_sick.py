#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成"病号仓" demo-sick：一个虚构的多模块 Dart 项目，故意埋满真实项目的烂摊子——
死码链 / 连环克隆 / 巨无霸文件。用于三胞胎演示与精确率肉眼评估。
用法: python testdata/gen_demo_sick.py   （确定性输出，可重复生成）
"""
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "demo-sick"

MODULES = {
    "core":    ["bootstrap", "store", "config", "logger", "utils", "events"],
    "network": ["api_client", "quark_client", "pan_client", "retry", "cache"],
    "playback":["player", "controller", "subtitle", "quality"],
    "pages":   ["home_page", "detail_page", "play_page", "settings_page"],
    "widgets": ["media_card", "action_bar", "loading"],
}
EDGES = [  # (源, 目标) 相对 lib/
    ("main", "core/bootstrap"), ("main", "pages/home_page"),
    ("pages/home_page", "pages/detail_page"), ("pages/home_page", "pages/settings_page"),
    ("pages/detail_page", "pages/play_page"),
    ("pages/home_page", "widgets/media_card"), ("pages/home_page", "network/api_client"), ("pages/home_page", "core/store"),
    ("pages/detail_page", "widgets/media_card"), ("pages/detail_page", "network/api_client"), ("pages/detail_page", "playback/quality"),
    ("pages/play_page", "playback/player"), ("pages/play_page", "playback/controller"), ("pages/play_page", "network/api_client"), ("pages/play_page", "widgets/loading"),
    ("pages/settings_page", "core/config"), ("pages/settings_page", "widgets/action_bar"),
    ("network/api_client", "core/logger"), ("network/api_client", "network/retry"), ("network/api_client", "network/cache"),
    ("network/quark_client", "network/retry"), ("network/quark_client", "core/logger"), ("network/quark_client", "core/utils"),
    ("network/pan_client", "network/retry"), ("network/pan_client", "core/logger"),
    ("network/retry", "core/logger"), ("network/retry", "core/events"),
    ("network/cache", "core/store"),
    ("playback/player", "core/logger"), ("playback/player", "playback/subtitle"),
    ("playback/controller", "playback/player"), ("playback/controller", "core/store"),
    ("playback/subtitle", "core/utils"), ("playback/quality", "core/config"),
    ("widgets/media_card", "widgets/loading"),
    ("widgets/action_bar", "widgets/loading"),
    ("core/bootstrap", "core/config"), ("core/bootstrap", "core/store"), ("core/bootstrap", "core/logger"),
    ("core/store", "core/logger"), ("core/store", "core/events"),
    ("core/config", "core/logger"),
]
CLONE_A = '''  var total = 0;
  for (final item in items) {
    total += item.size;
  }
  if (total > quota) {
    total = quota;
  }
  final label = 'batch-$tag';
  final upper = label.toUpperCase();
  final doubled = total * 2;
  print('$upper length=${label.length} doubled=$doubled');
  return 'ok:$tag:$total';'''

def imports(src, target):
    """同 lib 内相对导入：子目录文件要 ../，lib 根的 main.dart 不要前缀。"""
    prefix = "../" if "/" in src else ""
    return f"import '{prefix}{target}.dart';"

def write(relpath, content):
    p = OUT / relpath
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")

# ---- 普通模块文件 ----
count = 0
for mod, files in MODULES.items():
    for name in files:
        imps = [imports(f"{mod}/{name}", t) for (s, t) in EDGES if s == f"{mod}/{name}"]
        body = [f"/// {name}（演示用虚构代码）。",
                f"class {name.capitalize()} {{",
                f"  final String id = '{mod}/{name}';", "",
                "  /// 干一点普通的活：拼字符串、数数、返回结果。",
                "  String doWork(String tag, int n) {",
                "    final buf = StringBuffer('$tag#$n: ');",
                "    for (var i = 0; i < n; i++) {",
                "      buf.write(i % 7 == 0 ? '·' : '.');",
                "    }",
                "    return buf.toString();",
                "  }",
                "}"]
        write(f"lib/{mod}/{name}.dart", "\n".join(imps) + "\n\n" + "\n".join(body) + "\n")
        count += 1

# ---- main ----
main_imps = [imports("main", t) for (s, t) in EDGES if s == "main"]
write("lib/main.dart", "\n".join(main_imps) +
      "\n\nvoid main() {\n  Bootstrap().doWork('main', 3);\n  HomePage().doWork('home', 5);\n  print('demo app');\n}\n")
count += 1

# ---- 克隆①：跨文件（quark_client ↔ pan_client，12 行）----
clone_lines = "\n".join(CLONE_A.splitlines())
for mod, name, tag in (("network", "quark_client", "quark"), ("network", "pan_client", "pan")):
    p = OUT / f"lib/{mod}/{name}.dart"
    p.write_text(p.read_text(encoding="utf-8") +
                 f"\n/// 【克隆现场】与 pan_client/quark_client 逐字相同（演示）。\n"
                 f"int copyBatch(String tag, List<dynamic> items, int quota) {{\n"
                 f"  final items = <dynamic>[];\n" if False else
                 p.read_text(encoding="utf-8") +
                 f"\n/// 【克隆现场】与另一个 client 逐字相同（演示）。\n"
                 f"String copyBatch(String tag, List<String> items, int quota) {{\n{clone_lines}\n}}\n")
    count += 0

# ---- 克隆②：同文件抄三遍（retry.dart 内部）----
p = OUT / "lib/network/retry.dart"
trip = "\n".join(f"/// 【克隆现场】三胞胎之一（演示）。\n"
                 f"String retryVariant{i}(String tag, List<String> items, int quota) {{\n{clone_lines}\n}}\n"
                 for i in range(1, 4))
p.write_text(p.read_text(encoding="utf-8") + "\n" + trip + "\n")

# ---- 克隆③：跨文件（play_page ↔ detail_page，10 行加载骨架）----
skeleton = """  String? errorText;
  bool loading = true;

  void beginLoad() {
    errorText = null;
    loading = true;
    if (ready) return;
    ready = true;
    print('load start: $title');
  }"""
for mod, name in (("pages", "play_page"), ("pages", "detail_page")):
    p = OUT / f"lib/{mod}/{name}.dart"
    p.write_text(p.read_text(encoding="utf-8").replace("class " + name.capitalize() + " {",
        "bool ready = false;\n  final String title = '" + name + "';\n\n  class " + name.capitalize() + " {")
        + "\n/// 【克隆现场】加载骨架逐字相同（演示）。\nclass LoadSkeleton {\n  final " + name.capitalize() + " owner;\n  LoadSkeleton(this.owner);\n" + skeleton + "\n}\n")

# ---- 巨无霸（utils.dart 塞 24 个生成函数 ≈200 行）----
p = OUT / "lib/core/utils.dart"
pad = "\n".join(f"/// 生成函数 {i}：演示巨无霸文件。\n"
                f"int helper{i:02d}(int x) {{\n  var acc = x;\n  for (var i = 0; i < 10; i++) {{\n    acc += i * {i+1};\n  }}\n  return acc % 97;\n}}\n"
                for i in range(24))
p.write_text(p.read_text(encoding="utf-8") + "\n" + pad)

# ---- 死码链：legacy/uploader（零引用）→ legacy/crypto_util（只被 uploader 引用）----
write("lib/legacy/crypto_util.dart",
      "/// 【死码现场】只被 uploader 引用，而 uploader 自己没人引用。\nString xorCrypt(String s) => s;\n")
write("lib/legacy/uploader.dart",
      "import 'crypto_util.dart';\n\n/// 【死码现场】没有任何文件引用它——传说中被迭代掉的旧上传器。\nString upload(String s) => xorCrypt(s);\n")

# ---- pubspec ----
write("pubspec.yaml", "name: demo_sick\ndescription: \"病号仓：故意带死码链/连环克隆/巨无霸，给三胞胎当评价基准。\"\nenvironment:\n  sdk: \">=3.0.0 <4.0.0\"\n")

n_files = len(list((OUT / "lib").rglob("*.dart")))
print(f"病号仓就绪: {OUT}  lib 文件 {n_files} 个（确定性生成，可重复跑）")
