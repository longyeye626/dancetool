#!/usr/bin/env node
// 跨平台本地检查脚本（Windows 优先）。实施计划 §3.3 步骤 6 / §12.1。
//
// 依次执行：
//   ① 环境准备（uv sync --all-packages --locked）
//   ② 锁文件未漂移（uv lock --check + pnpm install --frozen-lockfile + git diff HEAD）
//   ③ 生成类型 / 模型（schema → TS 类型 + Pydantic 模型）
//   ④ 生成物与仓库一致（git ls-files + git diff HEAD）
//   ⑤ TS 类型检查（tsc --noEmit；TS 包）
//   ⑥ TS 类型检查（scripts/ 下的 TypeScript —— 审计 L6：它不属于任何包，此前无人检查）
//   ⑦ TS 禁 any 扫描（AGENTS.md §8「禁止 any」——tsc 管不了显式 any）
//   ⑧ TS 单测（vitest run）
//   ⑨ Python 格式（ruff format --check services scripts）
//   ⑩ Python 静态检查（ruff check services scripts）
//   ⑪ Python 单测（pytest -q）
//
// 红线：任何一步失败 → 非零退出。
// 「跳过」必须打印**原因**——不得静默通过，也不得把门禁删掉（审计 H3 / H16）。
//
// 首次 clone 后需先跑两条命令（一次即可）：
//   uv sync --all-packages      # Python 侧（含 workspace 全部成员）
//   pnpm install                # TS 侧
//
// ⚠️ `uv sync`（不带 --all-packages）**只装根项目**，会把 workspace 成员从 venv 里移除
//    —— 所以这里用 `--all-packages`，后续命令一律带 `--no-sync`（避免重复同步）。
// ⚠️ `--locked`：**绝不改写** `uv.lock`（它是受版本控制的）—— 锁文件过期即报错（审计 J7）。

import { spawnSync } from 'node:child_process';
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');

/** 生成物路径（用于「生成物是否已提交」的 diff 门禁）。 */
const GENERATED_PATHS = [
  'packages/material/src/core/material.types.ts',
  'services/pipeline/src/pipeline/generated/material_models.py',
];

/** 锁文件路径（受版本控制；漂移即报错，不得被检查过程改写）。 */
const LOCKFILE_PATHS = ['uv.lock', 'pnpm-lock.yaml'];

/**
 * 「禁 any」扫描的作用范围（审计 J2；范围对齐见审计 K1）。
 *
 * `AGENTS.md` §8 明写「禁止 `any`（必要处用 `unknown` + 类型收窄）」；
 * 而 `strict` / `noImplicitAny` **只约束隐式 any** —— 显式 `any` 标注没有任何
 * tsconfig 选项能拦（审计实测：`tsc --noEmit` 对 `function f(x: any): any` 放行）。
 * → 必须有独立的文本扫描，不能指望类型检查。
 *
 * ⚠️ **范围必须与类型检查同源**（审计 K1）：早先手写两个 root（`packages/material/src` +
 *    `tool-web/src`），比 `tsconfig` 的 `include`（含 `test/` 与 `fixtures/`）**窄** →
 *    T05 / T07 落地时**悄悄漏扫**，而那正是最容易写 `any as unknown` 的地方。
 *    → 改为**扫仓库内全部 TS / TSX 文件**（排除依赖与构建产物目录），不再手写 root。
 */
const ANY_SCAN_ROOT = '.';

/** 递归遍历时跳过的目录名（依赖 / 构建产物 / 运行时数据）。 */
const SCAN_SKIP_DIRS = new Set([
  'node_modules',
  'dist',
  '.git',
  '.venv',
  '__pycache__',
  'workspace',
  'staging',
  'coverage',
]);

/** `scripts/` 目录 —— **不属于任何 workspace 包**，故 `pnpm -r typecheck` 覆盖不到它（审计 L6）。 */
const SCRIPTS_DIR = 'scripts';

/**
 * `scripts/` 下 TypeScript 的类型检查选项（审计 L6）。
 *
 * ⚠️ **与 `tsconfig.base.json` 同源**（逐项对齐；两处差异已注明）——
 *    `scripts/` 不属于任何 workspace 包，**没有任何 tsconfig 覆盖它**；
 *    而 `node scripts/generate-types.ts` 走的是 **Node 的类型剥离** ——
 *    它**只把类型标注删掉、不做类型检查** → 生成脚本里的**类型错误**（不是语法错误）
 *    **不会被任何门禁抓到**（语法错误会当场炸，类型错误不会）。
 *
 * 与基座的差异（仅两处）：
 * 1. `--lib ES2022` —— 脚本跑在 Node 里，**不需要 DOM**（基座含 DOM 是为了浏览器包）；
 * 2. `--types node` —— Node 内置模块（`node:fs` 等）的类型来自 `@types/node`。
 *
 * ⚠️ `--ignoreConfig`：TS 7 起，「命令行指定文件」与「就近存在 tsconfig.json」不再兼容
 *    （否则报 TS5112）—— 本命令在 `@material/material` 目录下执行，那里**有** tsconfig.json。
 * ⚠️ 复用 `@material/material` 的工具链（`pnpm --filter ... exec`）：根包没有自己的 typescript，
 *    `@types/node` 也装在那个包里 → **不新增依赖、不动锁文件**。
 *
 * @type {string[]}
 */
const SCRIPTS_TSC_FLAGS = [
  '--ignoreConfig',
  '--noEmit',
  '--strict',
  '--noUncheckedIndexedAccess',
  '--noImplicitOverride',
  '--noImplicitReturns',
  '--noFallthroughCasesInSwitch',
  '--noUnusedLocals',
  '--noUnusedParameters',
  '--exactOptionalPropertyTypes',
  '--isolatedModules',
  '--verbatimModuleSyntax',
  '--moduleDetection',
  'force',
  '--target',
  'ES2022',
  '--lib',
  'ES2022',
  '--module',
  'ESNext',
  '--moduleResolution',
  'bundler',
  '--resolveJsonModule',
  '--skipLibCheck',
  '--forceConsistentCasingInFileNames',
  '--types',
  'node',
];

const GENERATE_TYPES = join(ROOT, 'scripts', 'generate-types.ts');
const GENERATE_MODELS = join(ROOT, 'scripts', 'generate-models.py');

/** @typedef {{ status: 'pass' | 'skip' | 'fail', detail: string }} StepResult */

/**
 * 在仓库根目录执行一条命令。
 *
 * Windows 下用 `shell: true` 走 cmd.exe，命令名按 PATHEXT 解析（pnpm → pnpm.cmd、
 * uv → uv.exe），避免 PowerShell 的执行策略把 `.ps1` shim 拦掉。
 *
 * @param {string} command 要执行的命令行
 * @param {{ quiet?: boolean }} [options] quiet = 只返回状态，不回显输出
 * @returns {{ ok: boolean, output: string }}
 */
function run(command, options = {}) {
  const result = spawnSync(command, {
    cwd: ROOT,
    shell: true,
    stdio: options.quiet ? 'pipe' : 'inherit',
    windowsHide: true,
    encoding: 'utf8',
  });
  if (result.error) {
    return { ok: false, output: String(result.error.message ?? result.error) };
  }
  const output = [result.stdout, result.stderr].filter(Boolean).join('');
  return { ok: result.status === 0, output };
}

/**
 * ① 环境准备：把 venv 与 lockfile 对齐（含 workspace 全部成员）。
 *
 * @returns {StepResult}
 */
function stepEnvSync() {
  // `--locked`：锁文件过期即报错，**绝不改写** uv.lock（审计 J7）。
  const result = run('uv sync --all-packages --locked', { quiet: true });
  if (!result.ok) {
    return {
      status: 'fail',
      detail:
        '`uv sync --all-packages --locked` 失败 —— 先修好 Python 环境再跑检查。\n' + result.output,
    };
  }
  return { status: 'pass', detail: 'Python 环境已与 lockfile 对齐（含 workspace 全部成员）。' };
}

/**
 * ② 锁文件未漂移。
 *
 * 锁文件是**受版本控制**的：检查过程不得改写它，提交前也不应带着未提交的漂移。
 *
 * ⚠️ 审计 J7 的原始担忧是「**检查过程本身可以改写**受版本控制的 `uv.lock`」——
 *    由 ① 步的 `--locked` 从根上堵死（uv 只会报错，绝不改写）；
 *    这里再查「锁文件与清单是否漂移」「是否已入库且工作树里未被手改」。
 * ⚠️ 与「生成物」门禁的差别：生成物是**产物**，未入库 = 门禁失败（审计 J1 的明文要求）；
 *    锁文件尚未入库只是**提交前的状态**，此时没有可比对的参照物 → 记为 **skip 并打印原因**，
 *    不静默通过，也不伪装成「通过」。
 *
 * @returns {StepResult}
 */
function stepLockfiles() {
  const uvCheck = run('uv lock --check', { quiet: true });
  if (!uvCheck.ok) {
    return {
      status: 'fail',
      detail:
        'uv.lock 与 pyproject.toml 不一致（`uv lock --check` 未通过）—— 锁文件漂移，请先更新并提交锁文件。\n' +
        uvCheck.output,
    };
  }

  const pnpmCheck = run('pnpm install --frozen-lockfile', { quiet: true });
  if (!pnpmCheck.ok) {
    return {
      status: 'fail',
      detail:
        'pnpm-lock.yaml 与 package.json 不一致（`pnpm install --frozen-lockfile` 未通过）—— 锁文件漂移，请先更新并提交锁文件。\n' +
        pnpmCheck.output,
    };
  }

  const quoted = LOCKFILE_PATHS.map((p) => `"${p}"`).join(' ');
  const tracked = run(`git ls-files --error-unmatch -- ${quoted}`, { quiet: true });
  if (!tracked.ok) {
    return {
      status: 'skip',
      detail:
        '锁文件尚未纳入版本控制（新增文件，未提交）—— 本步没有可比对的参照物；' +
        '提交后本项自动转为常开（漂移检查 ①② 已在上方执行）。',
    };
  }

  const diff = run(`git diff --exit-code HEAD -- ${quoted}`);
  if (!diff.ok) {
    return {
      status: 'fail',
      detail: '锁文件在工作树中被改动（未提交）—— 门禁必须反映真实依赖，请提交后再跑。',
    };
  }
  return { status: 'pass', detail: 'uv.lock / pnpm-lock.yaml 与清单一致，且未漂移。' };
}

/**
 * ③ 生成类型 / 模型。
 *
 * ⚠️ `node <file>.ts` 依赖 **Node 的类型剥离（type stripping）**：默认开启的版本是
 *    Node ≥ 23.6 与 Node ≥ 22.18（根 `package.json` 的 `engines.node` 已收到 `>=22.18`）。
 *    类型剥离**不支持** `enum` / `namespace` / 参数属性 —— 生成器里不要用这些语法
 *    （需要时改用 `--experimental-transform-types`，或把生成器写成 `.mjs`）。
 *
 * @returns {StepResult}
 */
function stepGenerate() {
  const missing = [];
  if (!existsSync(GENERATE_TYPES)) missing.push('scripts/generate-types.ts');
  if (!existsSync(GENERATE_MODELS)) missing.push('scripts/generate-models.py');
  if (missing.length > 0) {
    return {
      status: 'skip',
      detail: `生成脚本尚未实现（${missing.join('、')}）—— 实施计划 T04 落地；schema 定稿前没有生成物可比对。`,
    };
  }

  const types = run('node scripts/generate-types.ts');
  if (!types.ok) return { status: 'fail', detail: 'scripts/generate-types.ts 执行失败（见上方输出）。' };

  const models = run('uv run --no-sync python scripts/generate-models.py');
  if (!models.ok) return { status: 'fail', detail: 'scripts/generate-models.py 执行失败（见上方输出）。' };

  return { status: 'pass', detail: '类型与模型已重新生成。' };
}

/**
 * ④ 生成物与仓库一致。
 *
 * ⚠️ 审计 J1：`git diff`（不带 `HEAD`）比较的是**索引 ↔ 工作树** ——
 *    **未跟踪文件对它完全不可见** → 第一次生成（T04）时「跑了但忘了 git add」会**假绿**。
 *    故先查「是否已跟踪」，再与 `HEAD` 比（同时覆盖「已暂存」与「未暂存」）。
 *
 * @returns {StepResult}
 */
function stepGitDiff() {
  const present = GENERATED_PATHS.filter((p) => existsSync(join(ROOT, p)));
  if (present.length === 0) {
    return {
      status: 'skip',
      detail: '尚无生成物可比对 —— scripts/generate-types.ts 尚未实现（实施计划 T04）。',
    };
  }

  const quoted = present.map((p) => `"${p}"`).join(' ');

  const tracked = run(`git ls-files --error-unmatch -- ${quoted}`, { quiet: true });
  if (!tracked.ok) {
    return {
      status: 'fail',
      detail:
        '生成物未纳入版本控制（git 未跟踪）—— 请 `git add` 后再跑检查' +
        '（审计 J1：未跟踪文件对 `git diff` 不可见，会假绿）。',
    };
  }

  const diff = run(`git diff --exit-code HEAD -- ${quoted}`);
  if (!diff.ok) {
    return {
      status: 'fail',
      detail:
        '生成物与 HEAD 不一致 —— 重新生成后请提交：' +
        present.join('、') +
        '（生成物不得手改）。',
    };
  }
  return { status: 'pass', detail: `生成物与仓库一致（${present.join('、')}）。` };
}

/**
 * ⑤ TS 类型检查。
 *
 * @returns {StepResult}
 */
function stepTypecheck() {
  const result = run('pnpm -r typecheck');
  if (!result.ok) return { status: 'fail', detail: 'TS 类型检查未通过（见上方输出）。' };
  return { status: 'pass', detail: 'strict 模式下类型检查通过。' };
}

/**
 * 收集目录下的 TS / TSX 文件（跳过依赖、构建产物与运行时数据目录）。
 *
 * @param {string} root 相对仓库根的目录（`.` = 仓库根 = 全仓扫描）
 * @returns {string[]} 相对仓库根的文件路径
 */
function collectTsFiles(root) {
  const out = [];
  const walk = (dir) => {
    let entries;
    try {
      entries = readdirSync(dir, { withFileTypes: true });
    } catch {
      return;
    }
    for (const entry of entries) {
      const full = join(dir, entry.name);
      if (entry.isDirectory()) {
        if (!SCAN_SKIP_DIRS.has(entry.name)) walk(full);
      } else if (entry.isFile() && /\.tsx?$/.test(entry.name)) {
        out.push(relative(ROOT, full).split('\\').join('/'));
      }
    }
  };
  walk(resolve(ROOT, root));
  return out;
}

/** 正则字面量可能出现在这些字符之后（`/` 在这些位置是「开始一个正则」而非「除号」）。 */
const REGEX_PRECEDING_CHARS = new Set([
  '(', ',', '=', ':', '[', '!', '&', '|', '?', '{', '}', ';', '+', '-', '*', '%', '<', '>', '~', '^',
]);

/** 正则字面量可能出现在这些关键字之后（`return /re/` 之类）。 */
const REGEX_PRECEDING_KEYWORDS = new Set([
  'return', 'typeof', 'instanceof', 'in', 'of', 'new', 'delete', 'void', 'case', 'do', 'else',
  'yield', 'await', 'throw',
]);

/**
 * 判断一个 `/` 是「正则字面量的开头」还是「除号」。
 *
 * 启发式（与审计 K2 的建议一致）：前一个有效字符是**运算符 / 括号 / 逗号**等，
 * 或前一个有效单词是**允许表达式跟随的关键字** → 视为正则；否则视为除号。
 *
 * @param {string} lastSig 上一个有效字符（空串 = 文件开头）
 * @param {string} lastWord 上一个有效标识符（可能是关键字）
 * @returns {boolean}
 */
function canStartRegex(lastSig, lastWord) {
  if (lastSig === '') return true;
  if (REGEX_PRECEDING_KEYWORDS.has(lastWord)) return true;
  return REGEX_PRECEDING_CHARS.has(lastSig);
}

/**
 * 找单 / 双引号字符串的结束位置。
 *
 * 单引号与双引号字符串**不能跨行**（除非行尾续行反斜杠，极罕见）→
 * 遇到换行仍未闭合 = **未闭合**（返回 -1），调用方据此**按普通字符处理**，
 * 避免「一个没闭合的引号把整个文件吞成字符串」（审计 K2 探针 E：JSX 文本里的撇号）。
 *
 * @param {string} source 源码
 * @param {number} start 开引号位置
 * @param {string} quote 引号字符
 * @returns {number} 结束引号位置；未闭合返回 -1
 */
function findStringEnd(source, start, quote) {
  let i = start + 1;
  while (i < source.length) {
    const c = source[i];
    if (c === '\\') {
      i += 2;
      continue;
    }
    if (c === '\n') return -1;
    if (c === quote) return i;
    i++;
  }
  return -1;
}

/**
 * 找模板字符串（反引号）的结束位置；模板**可以跨行**。
 *
 * @param {string} source 源码
 * @param {number} start 开反引号位置
 * @returns {number} 结束反引号位置；未闭合返回 -1
 */
function findTemplateEnd(source, start) {
  let i = start + 1;
  while (i < source.length) {
    const c = source[i];
    if (c === '\\') {
      i += 2;
      continue;
    }
    if (c === '`') return i;
    i++;
  }
  return -1;
}

/**
 * 找正则字面量的结束斜杠位置（需处理字符类 `[...]` 内的斜杠与转义）。
 *
 * @param {string} source 源码
 * @param {number} start 开斜杠位置
 * @returns {number} 结束斜杠位置；本行内未闭合返回 -1（按除号处理）
 */
function findRegexEnd(source, start) {
  let i = start + 1;
  let inClass = false;
  while (i < source.length) {
    const c = source[i];
    if (c === '\\') {
      i += 2;
      continue;
    }
    if (c === '\n') return -1;
    if (c === '[') inClass = true;
    else if (c === ']') inClass = false;
    else if (c === '/' && !inClass) return i;
    i++;
  }
  return -1;
}

/**
 * 去掉注释、字符串、模板与正则字面量，只留代码骨架（**保持行号不变**）。
 *
 * 必要：中文注释里出现「any」或代码里的字符串含「any」都不该被算作违规
 * （与审计 J4 提醒的坑同类：naive grep 会在红线注释上误报）。
 *
 * 审计 K2 修掉的两个洞（第十一轮实测复现）：
 * 1. **正则字面量**没被剥掉 → `/any/` 被误报 → 现在按「前一个有效字符 / 关键字」启发式识别；
 * 2. **正则 / JSX 文本里的引号**会把扫描器带进「字符串模式」并吞掉文件剩余部分 → 漏报 →
 *    现在单 / 双引号**跨行未闭合即视为普通字符**，正则则整体消费。
 *
 * 已知限制（**不要再写「绝不会误报」这种保证** —— 第十一轮已证伪过一次）：
 * - 模板字符串里的 `${...}` 插值表达式整段被替换为空 → 插值里的 `any` 会**漏报**；
 * - JSX 文本里**成对**的引号会被当成字符串 → 其中的 `any` 会**漏报**（不成对的撇号已能正确恢复）；
 * - 启发式无法 100% 区分「除号」与「正则」 → 极端写法下可能误报或漏报。
 *
 * 📌 **T02 的门禁 ⑬（共享层红线 grep）应复用本函数** —— 同一类问题、同一份剥注释逻辑，
 *    一次修两处受益（实施计划 附录 B T02）。
 *
 * @param {string} source 源码
 * @returns {string} 去掉注释与字面量后的源码（行结构不变）
 */
function stripCommentsAndStrings(source) {
  let out = '';
  let i = 0;
  const n = source.length;
  let lastSig = ''; // 上一个有效字符
  let lastWord = ''; // 上一个有效标识符（用于关键字判断）

  /** 把被跳过的一段里的换行补回输出，保持行号不变。 */
  const keepNewlines = (from, to) => {
    for (let k = from; k < to && k < n; k++) {
      if (source[k] === '\n') out += '\n';
    }
  };

  while (i < n) {
    const c = source[i];
    const c2 = i + 1 < n ? source[i + 1] : '';

    // 行注释
    if (c === '/' && c2 === '/') {
      while (i < n && source[i] !== '\n') i++;
      continue;
    }
    // 块注释
    if (c === '/' && c2 === '*') {
      const start = i;
      i += 2;
      while (i < n && !(source[i] === '*' && source[i + 1] === '/')) i++;
      i = Math.min(i + 2, n);
      keepNewlines(start, i);
      continue;
    }
    // 标识符 / 关键字
    if (/[A-Za-z_$]/.test(c)) {
      let j = i;
      while (j < n && /[A-Za-z0-9_$]/.test(source[j])) j++;
      const word = source.slice(i, j);
      out += word;
      lastSig = word[word.length - 1];
      lastWord = word;
      i = j;
      continue;
    }
    // 数字（整字面量 / 小数）
    if (/[0-9]/.test(c)) {
      let j = i;
      while (j < n && /[0-9a-fA-FxXoObBn._]/.test(source[j])) j++;
      out += source.slice(i, j);
      lastSig = source[j - 1];
      lastWord = '';
      i = j;
      continue;
    }
    // 单 / 双引号字符串
    if (c === '"' || c === "'") {
      const end = findStringEnd(source, i, c);
      if (end < 0) {
        // 未闭合 → 按**普通字符**处理（不能把文件剩余部分全吞成字符串）
        out += c;
        lastSig = c;
        lastWord = '';
        i++;
        continue;
      }
      keepNewlines(i, end + 1);
      out += ' ';
      lastSig = '"';
      lastWord = '';
      i = end + 1;
      continue;
    }
    // 模板字符串
    if (c === '`') {
      const end = findTemplateEnd(source, i);
      if (end < 0) {
        out += c;
        lastSig = c;
        lastWord = '';
        i++;
        continue;
      }
      keepNewlines(i, end + 1);
      out += ' ';
      lastSig = '`';
      lastWord = '';
      i = end + 1;
      continue;
    }
    // 正则字面量
    if (c === '/' && canStartRegex(lastSig, lastWord)) {
      const end = findRegexEnd(source, i);
      if (end > 0) {
        keepNewlines(i, end + 1);
        out += ' ';
        lastSig = '/';
        lastWord = '';
        i = end + 1;
        continue;
      }
      // 未闭合 → 按除号处理
    }

    out += c;
    if (!/\s/.test(c)) {
      lastSig = c;
      lastWord = '';
    }
    i++;
  }
  return out;
}

/**
 * ⑥ `scripts/` 下的 TS 类型检查（审计 L6）。
 *
 * ⚠️ 审计 L6：`scripts/` **不属于任何 workspace 包** → 第 ⑤ 步的 `pnpm -r typecheck`
 *    覆盖不到它；`pnpm -r` 只在 workspace 包里跑，而根目录**没有任何 tsconfig 覆盖 `scripts/`**。
 *    → 而 `node scripts/generate-types.ts` 走的是 **Node 的类型剥离**：
 *    **只把类型标注删掉，不做类型检查** → 生成脚本里的**类型错误**（不是语法错误）
 *    **不会被任何门禁抓到**。
 *
 * → 本步补上这一层：**不新增 tsconfig 文件**，用与 `tsconfig.base.json` 同源的严格选项
 *    以命令行方式传给 `tsc`（选项见 `SCRIPTS_TSC_FLAGS`）。
 *
 * @returns {StepResult}
 */
function stepScriptsTypecheck() {
  const files = collectTsFiles(SCRIPTS_DIR);
  if (files.length === 0) {
    return {
      status: 'skip',
      detail:
        'scripts/ 下还没有 TypeScript 文件（scripts/generate-types.ts 尚未实现 —— 实施计划 T04）—— ' +
        '本步暂不生效；T04 落地后自动转为常开。',
    };
  }

  const quoted = files.map((f) => `"${join(ROOT, f)}"`).join(' ');
  const result = run(
    `pnpm --filter @material/material exec tsc ${SCRIPTS_TSC_FLAGS.join(' ')} ${quoted}`,
    { quiet: true },
  );
  if (!result.ok) {
    return {
      status: 'fail',
      detail: 'scripts/ 的 TS 类型检查未通过（见上方输出）。\n' + result.output,
    };
  }
  return { status: 'pass', detail: `scripts/ 下的 TypeScript 类型检查通过（${files.length} 个文件）。` };
}

/**
 * ⑦ TS 禁 any 扫描（AGENTS.md §8）。
 *
 * @returns {StepResult}
 */
function stepNoExplicitAny() {
  const files = collectTsFiles(ANY_SCAN_ROOT);
  if (files.length === 0) {
    return {
      status: 'skip',
      detail: '「禁 any」扫描范围内没有 TS 文件。',
    };
  }

  const hits = [];
  for (const file of files) {
    const stripped = stripCommentsAndStrings(readFileSync(join(ROOT, file), 'utf8'));
    stripped.split(/\r?\n/).forEach((line, index) => {
      if (/\bany\b/.test(line)) hits.push(`${file}:${index + 1}`);
    });
  }

  if (hits.length > 0) {
    const shown = hits.slice(0, 10).join('、');
    const more = hits.length > 10 ? ` 等共 ${hits.length} 处` : '';
    return {
      status: 'fail',
      detail: `发现显式 \`any\`（AGENTS.md §8 禁止；tsc 管不了显式 any）：${shown}${more}`,
    };
  }
  return {
    status: 'pass',
    detail: `未发现显式 \`any\`（扫描仓库内全部 ${files.length} 个 TS / TSX 文件）。`,
  };
}

/**
 * ⑧ TS 单测。
 *
 * ⚠️ 审计 J5：「测试文件数为 0」记为 **skip**（并打印原因），不记为「通过」——
 *    否则「测试被删光」不会让门禁变红。
 *    TODO（T05）：首批 TS 测试落地后，本步升级为 **fail**（并去掉 `--passWithNoTests`）。
 *
 * @returns {StepResult}
 */
function stepVitest() {
  const result = run('pnpm -r test', { quiet: true });
  if (!result.ok) return { status: 'fail', detail: 'TS 单测未通过（见上方输出）。' };
  const counts = [...result.output.matchAll(/Test Files\s+(\d+)/g)].map((m) => Number(m[1]));
  const emptyPackages = (result.output.match(/No test files found/g) ?? []).length;
  const total = counts.reduce((sum, n) => sum + n, 0);
  if (total === 0) {
    return {
      status: 'skip',
      detail:
        `当前没有任何 TS 测试文件（${emptyPackages} 个包为空）—— 阶段 ① 尚未实现 core/player 单测；` +
        'T05 首批测试落地后本步将升级为 fail。',
    };
  }
  return { status: 'pass', detail: `TS 单测通过（${total} 个测试文件）。` };
}

/**
 * ⑨ Python 格式检查。
 *
 * ⚠️ 审计 J3：目标**限定在 Python 目录**（`services` + `scripts`）。
 *    `ruff format .` 会格式化 Markdown 里的 python 代码块 —— 那意味着
 *    「实施方案.md」/「AGENTS.md」等红线文档会被格式器**静默改写**。
 *    （根 `pyproject.toml` 里另有 `extend-exclude = ["*.md"]` 兜底。）
 *
 * @returns {StepResult}
 */
function stepRuffFormat() {
  // `--force-exclude`：连**显式指定**的 .md 也不碰（否则 ruff 会格式化红线文档里的 python 块）。
  const result = run('uv run --no-sync ruff format --check --force-exclude services scripts');
  if (!result.ok) return { status: 'fail', detail: 'ruff format --check 未通过（见上方输出）。' };
  return { status: 'pass', detail: 'ruff format --check 通过（范围：services scripts）。' };
}

/**
 * ⑩ Python 静态检查。
 *
 * @returns {StepResult}
 */
function stepRuffLint() {
  const result = run('uv run --no-sync ruff check --force-exclude services scripts');
  if (!result.ok) return { status: 'fail', detail: 'ruff check 未通过（见上方输出）。' };
  return { status: 'pass', detail: 'ruff check 通过（范围：services scripts）。' };
}

/**
 * ⑪ Python 单测。
 *
 * @returns {StepResult}
 */
function stepPytest() {
  const result = run('uv run --no-sync pytest -q');
  if (!result.ok) return { status: 'fail', detail: 'pytest 未通过（见上方输出）。' };
  return { status: 'pass', detail: 'pytest 通过。' };
}

/** @type {{ id: string, title: string, run: () => StepResult }} */
const STEPS = [
  { id: 'env', title: '环境准备（uv sync --all-packages --locked）', run: stepEnvSync },
  { id: 'lock', title: '锁文件未漂移', run: stepLockfiles },
  { id: 'generate', title: '生成类型 / 模型', run: stepGenerate },
  { id: 'git-diff', title: '生成物与仓库一致', run: stepGitDiff },
  { id: 'typecheck', title: 'TS 类型检查（TS 包）', run: stepTypecheck },
  { id: 'scripts-typecheck', title: 'TS 类型检查（scripts/）', run: stepScriptsTypecheck },
  { id: 'no-any', title: 'TS 禁 any 扫描', run: stepNoExplicitAny },
  { id: 'vitest', title: 'TS 单测', run: stepVitest },
  { id: 'ruff-format', title: 'Python 格式', run: stepRuffFormat },
  { id: 'ruff-lint', title: 'Python 静态检查', run: stepRuffLint },
  { id: 'pytest', title: 'Python 单测', run: stepPytest },
];

const ICONS = { pass: '[通过]', skip: '[跳过]', fail: '[失败]' };

let failed = 0;
let skipped = 0;

console.log('=== DanceTool 本地检查 ===');
for (const step of STEPS) {
  console.log(`\n--- ${step.title} ---`);
  let result;
  try {
    result = step.run();
  } catch (error) {
    result = { status: 'fail', detail: `脚本异常：${String(error)}` };
  }
  if (result.status === 'fail') failed += 1;
  if (result.status === 'skip') skipped += 1;
  console.log(`${ICONS[result.status]} ${result.detail}`);
}

console.log(`\n=== 汇总：${STEPS.length - failed - skipped} 通过 / ${skipped} 跳过 / ${failed} 失败 ===`);
if (skipped > 0) {
  console.log('提示：跳过项均已打印原因；门禁不得静默通过，也不得删除。');
}

process.exit(failed > 0 ? 1 : 0);
