#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 TS 夹具 testdata/fixture-ts（池 4 的刻度：一把尺子换一门语言）。

它不是产品代码，只负责把"已知答案"写出来；改夹具必须同步改 test/self_check.py 的期望值。
形状覆盖七件事：
  ① 两个 npm workspace 包（名字取自 package.json，不是目录名）+ 跨包 import（@tsfix/core）
  ② 三种相对写法：'./x.ts' / './x.js'→x.ts / './dir'→dir/index.ts（TS 的 NodeNext 就是这么写的）
  ③ 入口两条路：package.json 的 main，与根 scripts 里按路径点名的 cli.ts
  ④ 死码三态各一个：孤儿 / 传递死码（.js 写法的链）/ 仅测试引用
  ⑤ 8 行逐字克隆一对（跨文件）
  ⑥ 干扰项：node_modules/ 与 dist/ 里也有 .ts，必须不被数进来
  ⑦ 生成物目录（src/generated/）参与打标（判据与 Dart 同一把尺子）
  ⑧ 包外依赖者：根 scripts/inspect.ts 依赖产品代码（进图，status=outside），
     scripts/loose.mjs 只依赖 node: 内置模块（不进图，只报数）

用法: python testdata/gen_fixture_ts.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "fixture-ts"

DUP = "".join(f"export const dup{i} = 'DUP_{i}';\n" for i in range(1, 9))   # 8 行 = 克隆窗口


def write(rel, text):
    p = ROOT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


def pkg(rel, name, extra=None):
    body = {"name": name, "private": True, "type": "module"}
    body.update(extra or {})
    write(rel, json.dumps(body, ensure_ascii=False, indent=2) + "\n")


def main():
    if ROOT.exists():
        import shutil
        shutil.rmtree(ROOT)
    # 根：workspaces + 一条按路径点名的入口（cli.ts 就是这样被"用"起来的）
    write("package.json", json.dumps({
        "name": "tsfix", "private": True, "type": "module",
        "workspaces": ["packages/*"],
        "scripts": {"demo": "node packages/app/src/cli.ts demo"},
    }, ensure_ascii=False, indent=2) + "\n")

    pkg("packages/app/package.json", "@tsfix/app", {"main": "src/index.ts"})
    pkg("packages/core/package.json", "@tsfix/core", {"main": "src/index.ts"})

    # ---- app ----
    write("packages/app/src/index.ts", (
        "import { helper } from './util.ts';\n"          # ① 带扩展名
        "import { usesDir } from './uses_dir.ts';\n"     # ③ 目录解析那条路的入口
        "import { dup1 } from './dup_a.ts';\n"           # 克隆体是活代码（否则它俩也是孤儿）
        "import { dup1 as dupB } from './dup_b.ts';\n"
        "import { contract } from './generated/gen_contract.ts';\n"
        "import { core } from '@tsfix/core';\n"          # ② 跨包（裸包名）
        "export const app = helper + usesDir + dup1 + dupB + contract + core;\n"))
    write("packages/app/src/cli.ts", (
        "import { app } from './index.ts';\n"            # 入口（scripts 点名）
        "export const cli = app;\n"))
    write("packages/app/src/util.ts", "export const helper = 1;\n")
    # 单独目录里只有 index：'./lib' 要能解析成 lib/index.ts
    write("packages/app/src/lib/index.ts", "export const libValue = 2;\n")
    write("packages/app/src/uses_dir.ts", (
        "import { libValue } from './lib';\n"            # ③ 目录 → index
        "export const usesDir = libValue;\n"))
    # 死码：孤儿 + 传递死码（用 .js 写法，验扩展名映射）+ 仅测试引用
    write("packages/app/src/orphan.ts", "export const nobodyUsesMe = 'ORPHAN';\n")
    write("packages/app/src/chain_a.ts", "import { c } from './chain_b.js';\nexport const a = c;\n")
    write("packages/app/src/chain_b.ts", "export const c = 'CHAIN';\n")
    write("packages/app/src/only_tests.ts", "export const onlyForTests = 'ONLY_TESTS';\n")
    write("packages/app/test/app.test.ts",
          "import { onlyForTests } from '../src/only_tests.ts';\nexport const t = onlyForTests;\n")
    # 克隆一对
    write("packages/app/src/dup_a.ts", DUP)
    write("packages/app/src/dup_b.ts", DUP)
    # 生成物（路径判据）：仍参与扫描，只是不进人工枢纽
    write("packages/app/src/generated/gen_contract.ts", "export const contract = 'GEN';\n")
    # 干扰项：扫进来就是错
    write("packages/app/node_modules/pinned/index.ts", "export const inNodeModules = 0;\n")
    write("packages/app/dist/index.ts", "export const inDist = 0;\n")

    # ---- 包外脚本（TS 第二刀）----
    # 根 scripts/ 不是包（根 package.json 没有 src/），但它们是**依赖者**：import 了产品代码
    # 就必须进图，否则"改一个共享模块会波及哪些脚本"答不出来（soulbridge 有 55 个这样的脚本）。
    #   inspect.ts 依赖 app 的入口（util ← index ← inspect，两跳，验传递），另外 import 一个
    #   叶子帮手 helper.ts（它自己不 import 产品代码）——叶子帮手不进图，且不许留下悬空边
    #   loose.mjs 只依赖 node: 内置模块 → 自成一体，不许进图，只报数
    write("scripts/inspect.ts",
          "import { app } from '../packages/app/src/index.ts';\n"
          "import { helper } from './helper.ts';\n"
          "export const seen = app + helper;\n")
    write("scripts/helper.ts", "export const helper = 42;\n")
    write("scripts/loose.mjs",
          "import { readFileSync } from 'node:fs';\n"
          "export const loose = readFileSync;\n")

    # ---- core ----
    write("packages/core/src/index.ts", (
        "export { x } from './x.js';\n"                  # ④ export-from 也是边
        "export type { X } from './x.js';\n"))           # ⑤ import/export type 也是边
    write("packages/core/src/x.ts", "export const x = 3;\nexport type X = number;\n")

    n = len(list(ROOT.rglob("*.ts")))
    print(f"fixture-ts 写好了：{ROOT}（.ts 共 {n} 个，含 node_modules/dist 干扰项）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
