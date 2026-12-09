#!/usr/bin/env node
// @tool name: check-principles-sync
// @tool desc: 消费者侧对账：调 principles 仓的 sync-principles.mjs --check 本仓（块完好 / 没过期 / 块外无手写规则）
// @tool when: 提交前或 CI 里；确认 AGENTS 核心块与 docs/principles-full.md 没落后于 canonical
// @tool cmd: node scripts/check-principles-sync.mjs
// @tool kind: gate

/**
 * 为什么需要它：本仓的 test/steering_check.py 只能证明「块没被手改」（自洽），
 * 证明不了「块没落后于 canonical」——那需要生产者那边的原文。
 *
 * 判据：principles 仓可达时，`node sync-principles.mjs --check <本仓>` 必须退出 0。
 * 不可达时（GitHub Actions 只 checkout 本仓）打印 SKIP 并退出 0：这**不是通过**，是"这台机器上没有判据"。
 * 要让它变成硬门：设 PRINCIPLES_REQUIRED=1 —— 此时找不到生产者就红（本地/有生产者的流水线用）。
 * 换机器/换目录用 PRINCIPLES_DIR 指过去：PRINCIPLES_DIR=D:\wk\principles node scripts/check-principles-sync.mjs
 */
import { existsSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
// 工作区形状：<ws>/principles 与 <ws>/repos/vibe-lens —— 同级和上两级都试（换机器用 PRINCIPLES_DIR 覆盖）
const candidates = [process.env.PRINCIPLES_DIR, resolve(ROOT, '..', 'principles'), resolve(ROOT, '..', '..', 'principles')].filter(Boolean);
const tool = candidates.map((dir) => join(dir, 'sync-principles.mjs')).find((file) => existsSync(file));
const required = /^(1|true|yes)$/i.test(String(process.env.PRINCIPLES_REQUIRED ?? ''));

if (!tool) {
  const lines = [
    `SKIP 找不到 principles 仓：找过 ${candidates.map((dir) => join(dir, 'sync-principles.mjs')).join('、')}`,
    'SKIP 这不是通过：只是这台机器上没有生产者，无法对账 canonical。要判它，把 principles 仓放在同级并重跑。',
  ];
  for (const line of lines) (required ? console.error : console.log)(line);
  if (required) {
    console.error('FAIL PRINCIPLES_REQUIRED=1：要求对账但找不到生产者');
    process.exit(1);
  }
  process.exit(0);
}

const result = spawnSync(process.execPath, [tool, '--check', ROOT], { stdio: 'inherit' });
if (result.error) {
  console.error(`FAIL 调不起 ${tool}：${result.error.message}`);
  process.exit(1);
}
process.exit(result.status ?? 1);
