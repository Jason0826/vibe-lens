#!/usr/bin/env node
// @tool name: principles
// @tool desc: 把现行 47 条工程原则落成可跑的门：init / check / mutate / map / status
// @tool when: 新项目开工（init）；提交前（check）；改检查后证明有牙（mutate）；想知道某条规则靠什么执行（map）
// @tool cmd: node scripts/principles.mjs check
// @tool kind: gate
/**
 * principles 工具化入口。
 *
 * 设计目的：原则的寿命比单个会话长。把"能机器判的"落到脚本里，每个新项目一开工就挂上；
 * 判不了的在 map 里显式登记为「人工 review」，不再整块复制进 AGENTS.md 占每轮上下文。
 *
 * 编号是冻结的：删/并的号不复用，`rules.retired` 记退役号，覆盖检查只跑现行号。
 * 这里的 count / maxNumber / retired 必须与 canonical 文末退役表一致；selftest 会锁住两者（不一致就红）。
 *
 * 用法（在项目根目录；或 --repo <dir>）：
 *   node scripts/principles.mjs init <dir> [--name <名>]   新项目骨架：AGENTS 三行 + 配置 + 状态文档 + CI
 *   node scripts/principles.mjs check [--json]             跑所有内置检查，任一项红 = 退出码 1
 *   node scripts/principles.mjs mutate [--only 名] [--keep] 跑配置里的变异，存活 = 检查没牙 = 退出码 1
 *   node scripts/principles.mjs map [--write <file>]       规则 → 执行方式（检查/人工）覆盖表
 *   node scripts/principles.mjs status                     只打印交接文档的一节（有界，替代整读）
 *   node scripts/principles.mjs rules                      现行条数 / 编号上限 / 退役号（JSON；供 selftest 与工具对账）
 *
 * 退出码：0 全绿；1 有红；2 用法/配置错误。
 */
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync, copyFileSync, cpSync } from 'node:fs';
import { dirname, extname, join, relative, resolve, sep } from 'node:path';
import { tmpdir } from 'node:os';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';

const SELF = process.argv[1];
const CONFIG_DIR = '.principles';
const CONFIG_FILE = join(CONFIG_DIR, 'config.json');
const SELF_VERSION = 1;
// ---------------------------------------------------------------- 默认配置

/** 现行条数与最大号：编号冻结，删/并的号退役（见 canonical 文末退役表）。 */
const RULES_MAX_NUMBER = 56;
const RULES_RETIRED = { 9: 8, 14: 12, 24: 23, 32: 0, 33: 11, 34: 17, 35: 26, 37: 26, 46: 55 };
const DEFAULT_RULES_COUNT = RULES_MAX_NUMBER - Object.keys(RULES_RETIRED).length;

const DEFAULTS = {
  schemaVersion: 1,
  encoding: {
    extensions: ['.md', '.json', '.mjs', '.js', '.py', '.ts', '.dart', '.java', '.sh', '.ps1', '.yaml', '.yml', '.txt', '.toml'],
    skipDirs: ['.git', 'node_modules', 'build', 'out', 'dist', '.dart_tool', '__pycache__', 'vendor', 'coverage'],
    skipPaths: [], // 按仓内相对路径排除（如 ['verify/fixtures/media/**']，二进制素材）
    allowBom: ['*.ps1'],
  },
  blocks: { scan: ['AGENTS.md', 'docs/state.md'] },
  links: { files: ['AGENTS.md', 'README.md'] },
  freshness: {
    // 现状文档的"最后核对"必须与版本源一致（原则 27）
    entries: [{ doc: 'docs/state.md', versionSource: 'VERSION', versionPattern: 'v?([0-9]+\\.[0-9]+\\.[0-9]+)', docPattern: '最后核对[^\\n]*?v([0-9]+\\.[0-9]+\\.[0-9]+)' }],
  },
  context: { agentsBytes: 8192 },
  singleDefinition: [], // [{symbol:'NAME', dirs:['src'], pattern:'^NAME\\s*=', max:1}]
  workItems: {
    dir: 'docs/work',
    shape: ['为什么改', '影响面', '验收判据', '不可逆决定', '对抗评审', '未决问题'],
    review: ['范围对比', '阻断', '应改', '待问', '小问题', '结论'],
    ship: ['交付证据', '数字与复算', '回滚'],
  },
  checks: { dir: 'scripts/checks' },
  devProfile: { required: ['quick-test', 'merge-gate', 'high-risk'] },
  mutate: {
    skipDirs: ['.git', 'node_modules', 'build', 'out', 'dist', '.dart_tool', '__pycache__', 'vendor', 'coverage'],
    commandTimeoutMs: 600000,
    mutations: [],
  },
  rules: { count: DEFAULT_RULES_COUNT, maxNumber: RULES_MAX_NUMBER, retired: RULES_RETIRED, manual: [], manualReason: '' },
  // 规则 44 的守卫：文档里的数字要带来源 / 复算命令 / 取数时刻；台账里的指标只许有一个值
  numbers: {
    files: ['AGENTS.md'],
    strict: ['AGENTS.md'],
    units: ['条', '项', '个', '字节', 'KB', 'MB', '行', '次', '秒', '分钟', '倍', '篇', '处', '%'],
    markers: ['来源', '复算', '取数', '来自', '数据源', '@数字', '采样'],
    exempt: [],
    claims: [],
  },
  status: { file: 'docs/state.md', heading: '接手须知', maxBytes: 8192 },
};

// 内置检查覆盖了哪些规则（map 的依据；每条都要能说出"怎么算过"）
const BUILTIN = {
  encoding: { rules: [30], pass: '非 UTF-8 / BOM / NUL / 替换字符 → FAIL' },
  blocks: { rules: [6], pass: '生成块哈希与声明不符（被手改）→ FAIL' },
  links: { rules: [28], pass: '仓内相对链接指向不存在的文件 → FAIL' },
  freshness: { rules: [27], pass: '状态文档版本 ≠ 版本源 → FAIL' },
  budget: { rules: [], pass: 'AGENTS 手写面超预算 → FAIL' },
  singleDefinition: { rules: [6], pass: '同一符号在配置范围内定义 >1 处 → FAIL' },
  workItems: { rules: [50, 52, 53, 54], pass: '工作单缺段 / 缺署名 / 评审者 = 作者 → FAIL' },
  registry: { rules: [26], pass: '检查脚本缺 @check rule/pass 头 → FAIL' },
  devProfile: { rules: [48], pass: 'quick-test / merge-gate / high-risk 缺失或占位 → FAIL' },
  coverage: { rules: [38], pass: '现行规则里有既没检查、又没登记人工的 → FAIL' },
  mutation: { rules: [47], pass: '变异存活（实现改坏检查还绿）→ FAIL' },
  numbers: { rules: [44], pass: '数字缺来源/取数时刻，或台账指标的值与文档不符 → FAIL' },
};
const BUILTIN_RULES = new Set(Object.values(BUILTIN).flatMap((v) => v.rules));

// ---------------------------------------------------------------- 小工具

function fail(msg) { console.error(`FAIL  ${msg}`); process.exit(1); }
function usage(msg) { console.error(msg); process.exit(2); }

function deepMerge(base, over) {
  if (Array.isArray(over)) return over;
  if (over && typeof over === 'object' && !Array.isArray(over)) {
    const out = { ...base };
    for (const [k, v] of Object.entries(over)) out[k] = deepMerge(base?.[k] ?? {}, v);
    return out;
  }
  return over === undefined ? base : over;
}

function readConfig(repo, configPath) {
  const file = configPath ? resolve(configPath) : join(repo, CONFIG_FILE);
  if (!existsSync(file)) fail(`没有 ${configPath || CONFIG_FILE}（新项目先跑：node ${relative(process.cwd(), SELF) || SELF} init <dir>）`);
  let raw;
  try { raw = JSON.parse(readFileSync(file, 'utf8')); } catch (e) { fail(`${file} 不是合法 JSON：${e.message}`); }
  return deepMerge(DEFAULTS, raw);
}

function lf(s) { return s.replace(/\r\n/g, '\n'); }
function sha(s) { return createHash('sha256').update(s, 'utf8').digest('hex'); }
function bytes(s) { return Buffer.byteLength(s, 'utf8'); }

function walk(dir, skipDirs, out = []) {
  let entries;
  try { entries = readdirSync(dir, { withFileTypes: true }); } catch { return out; }
  for (const e of entries) {
    const abs = join(dir, e.name);
    if (e.isDirectory()) {
      if (skipDirs.includes(e.name)) continue;
      walk(abs, skipDirs, out);
    } else if (e.isFile()) out.push(abs);
  }
  return out;
}

function globMatch(name, pattern) {
  const re = new RegExp(`^${pattern.replace(/[.+^${}()|[\]\\]/g, '\\$&').replace(/\*\*/g, '\u0000').replace(/\*/g, '[^/]*').replace(/\?/g, '.').replace(/\u0000/g, '.*')}$`);
  return re.test(name);
}

function fmt(ok, id, detail) {
  return `${ok ? 'ok  ' : 'FAIL'}  ${id}${detail ? `：${detail}` : ''}`;
}

// ---------------------------------------------------------------- 检查实现

function checkEncoding(repo, cfg) {
  const bad = [];
  for (const file of walk(repo, cfg.encoding.skipDirs)) {
    const ext = extname(file).toLowerCase();
    if (!cfg.encoding.extensions.includes(ext)) continue;
    const rel = relative(repo, file).split(sep).join('/');
    if ((cfg.encoding.skipPaths ?? []).some((p) => globMatch(rel, p))) continue;
    if (cfg.encoding.allowBom.some((p) => globMatch(rel.split('/').pop(), p))) continue;
    const buf = readFileSync(file);
    if (buf.length >= 3 && buf[0] === 0xef && buf[1] === 0xbb && buf[2] === 0xbf) { bad.push(`${rel}（BOM）`); continue; }
    if (buf.includes(0)) { bad.push(`${rel}（NUL）`); continue; }
    try { new TextDecoder('utf-8', { fatal: true }).decode(buf); } catch { bad.push(`${rel}（非法 UTF-8）`); continue; }
    if (lf(buf.toString('utf8')).includes('\ufffd')) bad.push(`${rel}（含替换字符 U+FFFD）`);
  }
  return { ok: bad.length === 0, detail: bad.slice(0, 8).join('；') + (bad.length > 8 ? ` …共 ${bad.length} 处` : '') };
}

function checkBlocks(repo, cfg) {
  const re = /<!-- BEGIN: (\S+) \([^\n]*\) sha256=([0-9a-f]{64}) -->\n([\s\S]*?)\n<!-- END: \1 -->/g;
  const bad = [];
  let seen = 0;
  for (const rel of cfg.blocks.scan) {
    const file = join(repo, rel);
    if (!existsSync(file)) continue;
    const text = lf(readFileSync(file, 'utf8'));
    for (const m of text.matchAll(re)) {
      seen++;
      const actual = sha(m[3].trim());
      if (actual !== m[2]) bad.push(`${rel}：块 ${m[1]} 哈希不符（声明 ${m[2].slice(0, 8)} / 实际 ${actual.slice(0, 8)}）`);
    }
  }
  return { ok: bad.length === 0, detail: bad.join('；') || `扫了 ${seen} 个生成块` };
}

function checkLinks(repo, cfg) {
  const bad = [];
  const re = /\[[^\]]*\]\(([^)\s]+)\)/g;
  for (const rel of cfg.links.files) {
    const file = join(repo, rel);
    if (!existsSync(file)) continue;
    for (const m of lf(readFileSync(file, 'utf8')).matchAll(re)) {
      const target = m[1];
      if (/^(?:https?:|mailto:|#)/.test(target)) continue;
      if (!existsSync(resolve(dirname(file), target.split('#')[0]))) bad.push(`${rel} → ${target}`);
    }
  }
  return { ok: bad.length === 0, detail: bad.slice(0, 8).join('；') };
}

function checkFreshness(repo, cfg) {
  const bad = [];
  for (const e of cfg.freshness.entries) {
    const docFile = join(repo, e.doc);
    if (!existsSync(docFile)) { bad.push(`${e.doc} 不存在`); continue; }
    const srcFile = join(repo, e.versionSource);
    if (!existsSync(srcFile)) { bad.push(`${e.versionSource} 不存在`); continue; }
    const v = new RegExp(e.versionPattern, 'm').exec(readFileSync(srcFile, 'utf8'));
    const d = new RegExp(e.docPattern, 'm').exec(readFileSync(docFile, 'utf8'));
    if (!v) { bad.push(`${e.versionSource} 里找不到版本号`); continue; }
    if (!d) { bad.push(`${e.doc} 里找不到「最后核对 … vX.Y.Z」`); continue; }
    if (v[1] !== d[1]) bad.push(`${e.doc} 写 v${d[1]}，代码是 v${v[1]}`);
  }
  return { ok: bad.length === 0, detail: bad.join('；') };
}

function checkSingleDefinition(repo, cfg) {
  const bad = [];
  for (const def of cfg.singleDefinition) {
    const re = new RegExp(def.pattern, 'gm');
    const hits = [];
    for (const dir of def.dirs) {
      for (const file of walk(join(repo, dir), cfg.encoding.skipDirs)) {
        if (def.extensions && !def.extensions.includes(extname(file))) continue;
        const text = readFileSync(file, 'utf8');
        const n = [...text.matchAll(re)].length;
        if (n) hits.push(`${relative(repo, file).split(sep).join('/')} ×${n}`);
      }
    }
    const total = hits.reduce((a, h) => a + Number(h.split('×')[1]), 0);
    if (total > (def.max ?? 1)) bad.push(`${def.symbol} 出现 ${total} 处：${hits.join('，')}`);
  }
  return { ok: bad.length === 0, detail: bad.join('；') };
}

function sections(text) {
  return [...text.matchAll(/^#{1,6}\s+(.+)$/gm)].map((m) => m[1].trim());
}

function frontmatter(text) {
  const m = /^---\n([\s\S]*?)\n---/.exec(lf(text));
  if (!m) return null;
  const out = {};
  for (const line of m[1].split('\n')) {
    const kv = /^([A-Za-z_][\w-]*):\s*(.+)$/.exec(line.trim());
    if (kv) out[kv[1]] = kv[2].trim();
  }
  return out;
}

function checkWorkItems(repo, cfg) {
  const dir = join(repo, cfg.workItems.dir);
  if (!existsSync(dir)) return { ok: true, detail: `没有 ${cfg.workItems.dir}（未启用工作单）` };
  const bad = [];
  const slugs = readdirSync(dir, { withFileTypes: true }).filter((e) => e.isDirectory()).map((e) => e.name);
  for (const slug of slugs) {
    const base = join(dir, slug);
    const shape = join(base, 'shape.md');
    if (existsSync(shape)) {
      const text = lf(readFileSync(shape, 'utf8'));
      const fm = frontmatter(text);
      if (!fm || !fm.slug || !fm.author || !fm.created) bad.push(`${slug}/shape.md 缺 frontmatter slug/author/created`);
      const hs = sections(text);
      const missing = cfg.workItems.shape.filter((s) => !hs.some((h) => h.startsWith(s)));
      if (missing.length) bad.push(`${slug}/shape.md 缺段：${missing.join('、')}`);
    }
    const review = join(base, 'review.md');
    if (existsSync(review)) {
      const text = lf(readFileSync(review, 'utf8'));
      const hs = sections(text);
      const missing = cfg.workItems.review.filter((s) => !hs.some((h) => h.startsWith(s)));
      if (missing.length) bad.push(`${slug}/review.md 缺段：${missing.join('、')}`);
      const reviewer = /评审者[:：]\s*([^\s（(]+)/.exec(text);
      const shapeText = existsSync(shape) ? lf(readFileSync(shape, 'utf8')) : '';
      const author = frontmatter(shapeText)?.author;
      if (!reviewer) bad.push(`${slug}/review.md 没写评审者`);
      else if (author && reviewer[1] === author) bad.push(`${slug}/review.md 评审者与作者同为 ${author}（原则 50：不共用上下文）`);
    }
    const ship = join(base, 'ship.md');
    if (existsSync(ship)) {
      const hs = sections(lf(readFileSync(ship, 'utf8')));
      const missing = cfg.workItems.ship.filter((s) => !hs.some((h) => h.startsWith(s)));
      if (missing.length) bad.push(`${slug}/ship.md 缺段：${missing.join('、')}`);
    }
  }
  return { ok: bad.length === 0, detail: bad.slice(0, 8).join('；') || `${slugs.length} 张工作单` };
}

function checkRegistry(repo, cfg) {
  const dir = join(repo, cfg.checks.dir);
  if (!existsSync(dir)) return { ok: true, detail: `没有 ${cfg.checks.dir}（未登记项目检查）` };
  const bad = [];
  let n = 0;
  for (const file of walk(dir, [])) {
    if (!['.mjs', '.js', '.py', '.ps1'].includes(extname(file))) continue;
    n++;
    const head = lf(readFileSync(file, 'utf8')).split('\n').slice(0, 60).join('\n');
    if (!/@check\s+rule:\s*\d+/.test(head)) bad.push(`${relative(repo, file)} 缺 @check rule`);
    if (!/@check\s+pass:\s*\S/.test(head)) bad.push(`${relative(repo, file)} 缺 @check pass（通过线）`);
  }
  return { ok: bad.length === 0, detail: bad.join('；') || `${n} 个检查` };
}

function manualRules(cfg) { return new Set((cfg.rules.manual ?? []).map(Number)); }

/** 现行规则号：1..maxNumber 去掉退役号（编号冻结，号不连续）。 */
function activeRules(cfg) {
  const max = Number(cfg.rules.maxNumber ?? cfg.rules.count);
  const retired = new Set(Object.keys(cfg.rules.retired ?? {}).map(Number));
  const list = [];
  for (let r = 1; r <= max; r++) if (!retired.has(r)) list.push(r);
  return list;
}

const escapeRe = (s) => String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/** 去掉代码围栏与行内代码：那里的数字是要跑的命令，不是断言。 */
function stripCodeLines(text) {
  const out = [];
  let fenced = false;
  for (const line of lf(text).split('\n')) {
    if (/^\s*(```|~~~)/.test(line)) { fenced = !fenced; out.push(''); continue; }
    if (fenced) { out.push(''); continue; }
    out.push(line.replace(/`[^`]*`/g, ' '));
  }
  return out;
}

/** 规则 44 的守卫：strict 文件里的数字要带来源/取数时刻；台账指标只许一个值。 */
function checkNumbers(repo, cfg) {
  const nc = cfg.numbers ?? {};
  const units = nc.units ?? [];
  if (!units.length) return { ok: true, detail: '没有配置 units（跳过）' };
  const files = [...new Set([...(nc.files ?? []), ...(nc.strict ?? [])])];
  const strict = new Set(nc.strict ?? []);
  const markers = nc.markers ?? [];
  const exempt = (nc.exempt ?? []).map((p) => new RegExp(p));
  const claimRe = new RegExp(`([\\p{Script=Han}]{2,8})[\\s*_]{0,3}(?:共|有|是|为|达|约)?[\\s*_]{0,3}[:：]?[\\s*_]{0,3}(\\d[\\d,]*(?:\\.\\d+)?)[\\s*_]{0,3}(${units.map(escapeRe).join('|')})`, 'gu');
  const bad = [];
  let scanned = 0;
  let claims = 0;
  for (const rel of files) {
    const file = join(repo, rel);
    if (!existsSync(file)) continue;
    scanned++;
    const text = lf(readFileSync(file, 'utf8')).replace(/<!-- BEGIN: \S+ \([^\n]*\) sha256=[0-9a-f]{64} -->\n[\s\S]*?\n<!-- END: \S+ -->/g, '');
    const lines = stripCodeLines(text);
    lines.forEach((line, i) => {
      if (exempt.some((re) => re.test(line))) return;
      const hits = [...line.matchAll(claimRe)];
      if (!hits.length) return;
      claims += hits.length;
      if (!strict.has(rel)) return;
      const ctx = `${lines[i - 1] ?? ''}\n${line}\n${lines[i + 1] ?? ''}`;
      if (markers.some((k) => ctx.includes(k))) return;
      bad.push(`${rel}:${i + 1} 数字「${hits[0][0].trim()}」缺来源/取数时刻`);
    });
  }
  for (const c of nc.claims ?? []) {
    const missing = ['metric', 'value', 'source', 'takenAt'].filter((k) => c[k] === undefined || c[k] === null || c[k] === '');
    if (missing.length) { bad.push(`台账条目「${c.metric ?? '?'}」缺 ${missing.join('/')}（规则 44：来源 + 取数时刻，能给复算命令就给）`); continue; }
    if (!/^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2})?$/.test(String(c.takenAt))) bad.push(`台账「${c.metric}」的取数时刻格式不对：${c.takenAt}（要 2026-12-09 或 2026-12-09T16:40）`);
    const metricRe = new RegExp(`${escapeRe(c.metric)}[^0-9\\n]{0,8}?(\\d[\\d,]*(?:\\.\\d+)?)`, 'gu');
    for (const rel of c.files ?? files) {
      const file = join(repo, rel);
      if (!existsSync(file)) continue;
      stripCodeLines(lf(readFileSync(file, 'utf8'))).forEach((line, i) => {
        for (const m of line.matchAll(metricRe)) {
          const v = Number(String(m[1]).replace(/,/g, ''));
          if (v !== Number(c.value)) bad.push(`${rel}:${i + 1} 「${c.metric}」写 ${v}，台账是 ${c.value}（来源 ${c.source}）`);
        }
      });
    }
  }
  const detail = bad.length ? `${bad.slice(0, 5).join('；')}${bad.length > 5 ? ` …共 ${bad.length} 处` : ''}` : `扫了 ${scanned} 个文件 / ${claims} 处数字断言 / 台账 ${(nc.claims ?? []).length} 条`;
  return { ok: bad.length === 0, detail };
}

function checkCoverage(repo, cfg) {
  const covered = new Set(BUILTIN_RULES);
  for (const r of manualRules(cfg)) covered.add(r);
  // 项目检查头里声明的规则也算
  const dir = join(repo, cfg.checks.dir);
  if (existsSync(dir)) {
    for (const file of walk(dir, [])) {
      const head = lf(readFileSync(file, 'utf8')).split('\n').slice(0, 60).join('\n');
      for (const m of head.matchAll(/@check\s+rule:\s*(\d+)/g)) covered.add(Number(m[1]));
    }
  }
  const missing = [];
  const active = activeRules(cfg);
  for (const r of active) if (!covered.has(r)) missing.push(r);
  const noReason = manualRules(cfg).size > 0 && !String(cfg.rules.manualReason ?? '').trim();
  const bad = [];
  if (missing.length) bad.push(`没有处置的规则：${missing.join(',')}`);
  if (noReason) bad.push('rules.manual 非空但 manualReason 为空（规则 37：标人工也要说清为什么）');
  return { ok: bad.length === 0, detail: bad.join('；') || `${covered.size}/${active.length} 条有处置（机器 ${BUILTIN_RULES.size} / 人工 ${manualRules(cfg).size}；退役 ${Object.keys(cfg.rules.retired ?? {}).length}）` };
}

function checkDevProfile(repo, cfg) {
  const file = join(repo, 'AGENTS.md');
  if (!existsSync(file)) return { ok: false, detail: '没有 AGENTS.md' };
  const text = lf(readFileSync(file, 'utf8'));
  const bad = [];
  for (const key of cfg.devProfile.required) {
    const line = text.split('\n').find((l) => new RegExp(`^-\\s*${key}\\s*:`).test(l));
    if (!line) bad.push(`缺 "- ${key}:"`);
    else if (/TODO|<\s*填|待填/.test(line)) bad.push(`"${key}" 还是占位`);
  }
  return { ok: bad.length === 0, detail: bad.join('；') };
}

function checkBudget(repo, cfg) {
  const file = join(repo, 'AGENTS.md');
  if (!existsSync(file)) return { ok: false, detail: '没有 AGENTS.md' };
  let text = lf(readFileSync(file, 'utf8'));
  const re = /<!-- BEGIN: \S+ \([^\n]*\) sha256=[0-9a-f]{64} -->\n[\s\S]*?\n<!-- END: \S+ -->\n?/g;
  const outside = text.replace(re, '');
  const n = bytes(outside);
  return { ok: n <= cfg.context.agentsBytes, detail: `${n} 字节（预算 ${cfg.context.agentsBytes}）` };
}

// ---------------------------------------------------------------- 命令

function runCheck(repo, cfg, { json = false } = {}) {
  const checks = [
    ['encoding', checkEncoding(repo, cfg)],
    ['blocks', checkBlocks(repo, cfg)],
    ['links', checkLinks(repo, cfg)],
    ['freshness', checkFreshness(repo, cfg)],
    ['budget', checkBudget(repo, cfg)],
    ['singleDefinition', checkSingleDefinition(repo, cfg)],
    ['workItems', checkWorkItems(repo, cfg)],
    ['registry', checkRegistry(repo, cfg)],
    ['devProfile', checkDevProfile(repo, cfg)],
    ['numbers', checkNumbers(repo, cfg)],
    ['coverage', checkCoverage(repo, cfg)],
  ];
  const results = checks.map(([id, r]) => ({ id, ok: r.ok, detail: r.detail, rules: BUILTIN[id].rules, pass: BUILTIN[id].pass }));
  if (json) {
    process.stdout.write(`${JSON.stringify({ ok: results.every((r) => r.ok), results }, null, 1)}\n`);
  } else {
    for (const r of results) process.stdout.write(`${fmt(r.ok, r.id, r.detail)}\n`);
    process.stdout.write(`\nprinciples check：${results.filter((r) => r.ok).length}/${results.length} 绿${results.every((r) => r.ok) ? '' : '（有红）'}\n`);
  }
  return results.every((r) => r.ok) ? 0 : 1;
}

function countsByRule(repo, cfg) {
  const map = new Map();
  for (const [id, v] of Object.entries(BUILTIN)) for (const r of v.rules) map.set(r, { id, pass: v.pass });
  for (const r of cfg.rules.manual ?? []) {
    const reason = String(cfg.rules.manualReason ?? '').trim();
    const pass = !reason ? '（未写原因）' : /^人工/.test(reason) ? reason : `人工 review：${reason}`;
    map.set(Number(r), { id: 'manual', pass });
  }
  const dir = join(repo, cfg.checks.dir);
  if (existsSync(dir)) {
    for (const file of walk(dir, [])) {
      const head = lf(readFileSync(file, 'utf8')).split('\n').slice(0, 60).join('\n');
      const rule = /@check\s+rule:\s*(\d+)/.exec(head);
      const pass = /@check\s+pass:\s*(.+)/.exec(head);
      if (rule) map.set(Number(rule[1]), { id: `check:${relative(repo, file)}`, pass: pass ? pass[1].trim() : '（未写通过线）' });
    }
  }
  return map;
}

function runMap(repo, cfg, { write } = {}) {
  const map = countsByRule(repo, cfg);
  const active = activeRules(cfg);
  const rows = [];
  for (const r of active) {
    const e = map.get(r);
    rows.push({ rule: r, how: e ? (e.id === 'manual' ? '人工' : '机器') : '未处置', id: e?.id ?? '—', pass: e?.pass ?? '—' });
  }
  const missing = rows.filter((r) => r.rule <= 0 || r.how === '未处置');
  const retiredNote = `退役号（不复用）：${Object.entries(cfg.rules.retired ?? {}).map(([n, into]) => (Number(into) ? `${n}→${into}` : `${n} 删除`)).join('、') || '无'}`;
  if (write) {
    const md = [`# 规则 → 执行方式（由 \`principles map --write\` 生成）`, '', retiredNote, '', '| # | 执行 | 判据 / 通过线 |', '|---:|---|---|',
      ...rows.map((r) => `| ${r.rule} | ${r.how}${r.id !== '—' ? `（\`${r.id}\`）` : ''} | ${r.pass} |`)].join('\n') + '\n';
    writeFileSync(join(repo, write), md, 'utf8');
    process.stdout.write(`写入 ${write}（${rows.length} 条现行规则）\n`);
  } else {
    for (const r of rows) process.stdout.write(`${String(r.rule).padStart(2)}  ${r.how.padEnd(3)}  ${r.id}${r.id !== '—' ? '  ' : ''}${r.pass}\n`);
  }
  if (missing.length) {
    process.stdout.write(`\nprinciples map：${missing.length} 条未处置（${missing.map((m) => m.rule).join(',')}）——机器判不了的也要在 rules.manual 里登记原因\n`);
    return 1;
  }
  process.stdout.write(`\nprinciples map：${active.length} 条全部有处置（机器 ${rows.filter((r) => r.how === '机器').length} / 人工 ${rows.filter((r) => r.how === '人工').length}）；${retiredNote}\n`);
  return 0;
}

function copyTree(src, dst, skipDirs) {
  cpSync(src, dst, {
    recursive: true,
    filter: (s) => {
      const name = s.split(/[\\/]/).pop();
      if (skipDirs.includes(name)) return false;
      return true;
    },
  });
}

function runMutate(repo, cfg, { only, keep } = {}) {
  const list = (cfg.mutate.mutations ?? []).filter((m) => !only || m.name === only);
  if (!list.length) fail('配置里没有 mutations（mutate 没对象就没意义）');
  let failed = 0;
  for (const m of list) {
    const tmp = mkdtempSync(join(tmpdir(), 'principles-mut-'));
    const work = join(tmp, 'repo');
    copyTree(repo, work, cfg.mutate.skipDirs);
    const file = join(work, m.file);
    if (!existsSync(file)) { process.stdout.write(`FAIL  ${m.name}：找不到 ${m.file}\n`); failed++; continue; }
    const text = readFileSync(file, 'utf8');
    if (!text.includes(m.find)) { process.stdout.write(`FAIL  ${m.name}：${m.file} 里找不到变异点\n`); failed++; continue; }
    writeFileSync(file, text.replace(m.find, m.replace), 'utf8');
    const r = spawnSync(m.command, { cwd: work, shell: true, encoding: 'utf8', timeout: cfg.mutate.commandTimeoutMs });
    const killed = r.status !== 0;
    process.stdout.write(`${killed ? 'ok  ' : 'FAIL'}  ${m.name}：${killed ? '变异被杀（检查有牙）' : '变异存活（检查没牙）'}${r.error ? `（${r.error.message}）` : ''}\n`);
    if (!killed) failed++;
    if (keep) process.stdout.write(`     保留现场：${work}\n`); else rmSync(tmp, { recursive: true, force: true });
  }
  process.stdout.write(`\nprinciples mutate：${list.length - failed}/${list.length} 个变异被杀\n`);
  return failed ? 1 : 0;
}

function runStatus(repo, cfg) {
  const file = join(repo, cfg.status.file);
  if (!existsSync(file)) fail(`没有 ${cfg.status.file}`);
  const text = lf(readFileSync(file, 'utf8'));
  const lines = text.split('\n');
  const idx = lines.findIndex((l) => l.startsWith('## ') && l.includes(cfg.status.heading));
  let out = lines.slice(0, 12).join('\n');
  if (idx >= 0) {
    const next = lines.findIndex((l, i) => i > idx && l.startsWith('## '));
    out += `\n\n${lines.slice(idx, next > 0 ? next : lines.length).join('\n')}`;
  } else {
    out += `\n\n（找不到「${cfg.status.heading}」节）`;
  }
  if (bytes(out) > cfg.status.maxBytes) out = out.slice(0, cfg.status.maxBytes) + '\n…（截断；余下读原文件对应小节）';
  process.stdout.write(`${out}\n`);
  return 0;
}

function scaffold(repo, name, force) {
  mkdirSync(repo, { recursive: true });
  if (existsSync(join(repo, CONFIG_FILE)) && !force) fail(`${repo} 已有 ${CONFIG_FILE}（要覆盖加 --force）`);
  mkdirSync(join(repo, CONFIG_DIR), { recursive: true });
  mkdirSync(join(repo, 'docs', 'work'), { recursive: true });
  mkdirSync(join(repo, 'scripts'), { recursive: true });
  mkdirSync(join(repo, '.github', 'workflows'), { recursive: true });

  const manual = activeRules({ rules: { count: DEFAULT_RULES_COUNT, maxNumber: RULES_MAX_NUMBER, retired: RULES_RETIRED } })
    .filter((r) => !BUILTIN_RULES.has(r));
  const cfg = deepMerge(DEFAULTS, {
    rules: { manual, manualReason: '人工 review：无机器判据，按 principles 原文审（可在 map 里逐条细化）' },
  });
  // 条数 / 最大号 / 退役号不写进项目配置：它们由脚本内置（canonical 的退役表由 selftest 锁住），
  // 写进配置就多一份会漂的口径。
  const { count: _c, maxNumber: _m, retired: _r, ...rulesOwn } = cfg.rules;
  cfg.rules = rulesOwn;
  writeFileSync(join(repo, CONFIG_FILE), `${JSON.stringify(cfg, null, 1)}\n`, 'utf8');
  writeFileSync(join(repo, 'VERSION'), '0.1.0\n', 'utf8');

  const today = new Date().toISOString().slice(0, 10);
  writeFileSync(join(repo, 'AGENTS.md'),
`# AGENTS.md — ${name}

> 大原则在 principles 仓（判不了的在 \`.principles/config.json\` 的 rules.manual 里登记）。
> 这里只放能跑的命令和本仓的雷区；写长了就是漂移的开始（手写面预算见 \`context.agentsBytes\`，超了 check 会红）。

- quick-test: TODO
- merge-gate: \`node scripts/principles.mjs check\` + TODO
- high-risk: TODO
- do-not-edit: TODO
- 本文件：按规则 56 维护（只放命令 / 雷区 / 指针）；解释按规则 55

规则 → 检查的对照：\`node scripts/principles.mjs map\`；交接：\`node scripts/principles.mjs status\`。

`, 'utf8');
  // 两个产物由 sync 渲染：核心块进 AGENTS，全文进 docs/principles-full.md
  const placeholder = `\n<!-- BEGIN: principles-core (generated) sha256=${'0'.repeat(64)} -->\nplaceholder\n<!-- END: principles-core -->\n`;
  writeFileSync(join(repo, 'AGENTS.md'), readFileSync(join(repo, 'AGENTS.md'), 'utf8') + placeholder, 'utf8');
  const syncTool = join(dirname(SELF), 'sync-principles.mjs');
  if (!existsSync(syncTool)) fail(`找不到 ${syncTool}；init 要在 principles 仓跑`);
  const r = spawnSync(process.execPath, [syncTool, '--write', repo], { encoding: 'utf8' });
  if (r.status !== 0) fail(`渲染失败：${r.stderr || r.stdout}`);

  writeFileSync(join(repo, 'docs', 'state.md'),
`# state.md — ${name} 接手须知

> 最后核对：${today} · v0.1.0

## 接手须知

1. 先跑 \`node scripts/principles.mjs status\`（只打印这一节）。
2. 再跑 \`node scripts/principles.mjs check\`；红的就是没做完的。
3. 手上这条建议先做：TODO

## 下一件

TODO

## 判据与命令

\`\`\`bash
node scripts/principles.mjs check     # 编码/生成块/链接/文档版本/工作单/规则覆盖
node scripts/principles.mjs mutate    # 变异：实现改坏后检查必须红
node scripts/principles.mjs map       # 规则 → 执行方式
\`\`\`
`, 'utf8');

  writeFileSync(join(repo, 'docs', 'work', 'README.md'),
`# docs/work/<slug>/

一段工作一个目录：\`shape.md\`（为什么改/影响面/验收判据/不可逆决定/对抗评审/未决问题）、
\`review.md\`（换上下文的判定者：范围对比/阻断/应改/待问/小问题/结论）、
\`ship.md\`（交付证据/数字与复算/回滚）。\n`, 'utf8');

  writeFileSync(join(repo, '.github', 'workflows', 'principles.yml'),
`name: principles

on:
  push:
  pull_request:

jobs:
  gate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version: 20
      - name: check
        run: node scripts/principles.mjs check
`, 'utf8');

  copyFileSync(SELF, join(repo, 'scripts', 'principles.mjs'));
  process.stdout.write(`init 完成：${repo}\n
下一步（三件，缺一件 check 就会红）：
  1. 填 AGENTS.md 的 quick-test / merge-gate / high-risk（把 TODO 换成真命令）
  2. 填 docs/state.md 的「下一件」
  3. 跑 node scripts/principles.mjs check；红了按行修
想加变异（证明检查有牙）：在 .principles/config.json 的 mutate.mutations 里写 {name,file,find,replace,command}
`);
}

// ---------------------------------------------------------------- 入口

const [cmd, ...rest] = process.argv.slice(2);
const opts = { repo: process.cwd(), json: false, write: null, only: null, keep: false, force: false, name: null, dir: null, config: null };
for (let i = 0; i < rest.length; i++) {
  const a = rest[i];
  if (a === '--repo') opts.repo = resolve(rest[++i]);
  else if (a === '--json') opts.json = true;
  else if (a === '--write') opts.write = rest[++i];
  else if (a === '--only') opts.only = rest[++i];
  else if (a === '--keep') opts.keep = true;
  else if (a === '--force') opts.force = true;
  else if (a === '--name') opts.name = rest[++i];
  else if (a === '--config') opts.config = rest[++i];
  else if (!a.startsWith('--')) opts.dir = opts.dir ? opts.dir : a;
  else usage(`未知参数 ${a}`);
}

if (!cmd) usage('用法：init <dir> | check | mutate | map | status（详见文件头）');

if (cmd === 'init') {
  if (!opts.dir) usage('init 需要目录：node principles.mjs init <dir> [--name 名]');
  const dir = resolve(opts.dir);
  scaffold(dir, opts.name || dir.split(/[\\/]/).pop(), opts.force);
  process.exit(0);
}

const repo = resolve(opts.repo);
if (!existsSync(repo) || !statSync(repo).isDirectory()) fail(`不是目录：${repo}`);
const cfg = readConfig(repo, opts.config);
let code = 0;
if (cmd === 'check') code = runCheck(repo, cfg, { json: opts.json });
else if (cmd === 'map') code = runMap(repo, cfg, { write: opts.write });
else if (cmd === 'mutate') code = runMutate(repo, cfg, { only: opts.only, keep: opts.keep });
else if (cmd === 'status') code = runStatus(repo, cfg);
else if (cmd === 'rules') {
  const active = activeRules(cfg);
  process.stdout.write(`${JSON.stringify({ count: active.length, maxNumber: Number(cfg.rules.maxNumber ?? cfg.rules.count), active, retired: cfg.rules.retired ?? {} }, null, 1)}\n`);
  code = 0;
}
else usage(`未知命令 ${cmd}（init / check / mutate / map / status / rules）`);
process.exit(code);
