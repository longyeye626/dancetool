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
//   ⑫ CI 门禁 ① fixture 视觉回归（条件启用：T07 ~ T10 落地后转常开）
//   ⑬ CI 门禁 ② 跨宿主 parity（条件启用：阶段 ⑨ 产品端就位后转常开）
//   ⑭ CI 门禁 ③ 线上渲染器校验（条件启用：阶段 ⑨ + 线上发布后转常开）
//   ⑮ CI 门禁 ⑤ 文档示例可校验（常开：T03 已于 2026-12-17 定稿 → 每次都跑）
//   ⑯ 门禁 ⑬ 共享层红线 grep（AGENTS.md §4 —— 常开）
//   ⑰ 门禁 ⑭ 共享层导入边界（player / 产品端不得 import 带 ajv 的入口 —— 常开）
//   ⑱ 门禁 ⑮ 包 exports 映射完整性（静态核对 —— 常开）
//   ⑲ 门禁清单完整性自检（§12.1 的 15 道一道不少 —— 常开；**实读计划**）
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
import { existsSync, readFileSync, readdirSync, rmSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import Ajv2020 from 'ajv/dist/2020.js';
import addFormats from 'ajv-formats';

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
 * ⚠️ **本数组是基座 `tsconfig.base.json` 的手抄副本**（命令行方式跑 tsc 没有 tsconfig 可继承）——
 *    往基座加一条严格项而忘了改这里 → **同一仓库两套强度**（审计 K1 同族：清单与实现对不上）。
 *    → `findTscFlagDrift()` 会在「基座加了、这里没加」时**当场变红**（审计 M3）。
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
  // 审计 M6：Node 的类型剥离**不支持** `enum` / `namespace` / 参数属性 →
  // 类型检查必须**精确对齐**这条限制（否则辅助脚本里的 enum 会在某天被 node 跑到时才炸）。
  '--erasableSyntaxOnly',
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

/**
 * CI 门禁登记表（`实施方案.md` §9.2.2 的五道 + `后台工具实施计划.md` §12.1 的 13 道）。
 *
 * ⚠️ **门禁先于代码定义**（方案 §9.2.2）：这张表是门禁的「契约」——
 *    它在 schema 与渲染器之前落地，先把「要守什么、什么时候能守、为什么现在不能守」写死。
 *
 * `state` 的三种取值：
 * · `常开`     = 已有实现，**永远**会跑（失败即红）；
 * · `条件启用` = 已有实现，但**依赖尚未就位的东西**（产品端 / 线上版本 / schema 定稿）
 *               → 必须**显式 skip 并打印原因**（审计 H3 / H16），不得静默通过；
 * · `待落地`   = 实现随对应任务落地（`note` 里写清落在哪个任务）。
 */
const GATE_REGISTRY = [
  {
    no: '§12.1-1',
    id: 'generated-sync',
    title: '生成类型 / 模型 → 生成物与仓库一致',
    state: '常开',
    steps: ['generate', 'git-diff'],
    note: '未跟踪的生成物 = 失败（审计 J1：`git diff` 对未跟踪文件不可见 → 假绿）。',
  },
  {
    no: '§12.1-2',
    id: 'ts-typecheck',
    title: 'tsc --noEmit（TS 包 + scripts/）',
    state: '常开',
    steps: ['typecheck', 'scripts-typecheck'],
    note: 'scripts/ 不属于任何 workspace 包，而 Node 的类型剥离**不做类型检查**（审计 L6）。',
  },
  {
    no: '§12.1-3',
    id: 'ts-tests',
    title: 'vitest run（TS 单测）',
    state: '常开',
    steps: ['vitest'],
    note:
      'T05 首批测试已落地 → 测试文件数为 0 **记 fail**（审计 J5：测试被删光必须让门禁变红）；' +
      '**逐包**执行 + 逐包统计（审计 X4：跨包求和会让「只清空一个包」仍然假绿）；' +
      '**基线比对**（审计 Y1 / Y3：登记在 scripts/gate-baseline.json —— 「谁必须被测」+「每包预期多少测试」；' +
      '少一个包 / 少一个测试文件 / 少一个用例 → 红）+ **一次性缓存目录**（审计 Y8：不依赖热 fs 模块缓存）。',
  },
  {
    no: '§12.1-4',
    id: 'python-quality',
    title: 'ruff format --check && ruff check',
    state: '常开',
    steps: ['ruff-format', 'ruff-lint'],
    note: '范围限定 services + scripts —— `ruff format .` 会静默改写红线文档里的 python 块（审计 J3）。',
  },
  {
    no: '§12.1-5',
    id: 'python-tests',
    title: 'pytest -q',
    state: '常开',
    steps: ['pytest'],
    note: 'Python 侧的单元测试入口（services/pipeline、services/tool-api）。',
  },
  {
    no: '①',
    id: 'visual-regression',
    title: 'fixture 视觉回归（四个 fixture 的渲染截图与基线比对）',
    state: '待落地',
    steps: ['gate-visual-regression'],
    note: '需要 4 个 fixture（T07）+ 渲染器（T08 / T09）+ 视觉基线（T10）；比对用 pixelmatch。',
  },
  {
    no: '②',
    id: 'cross-host-parity',
    title: '跨宿主 parity（工具页 vs 产品页，同 fixture 截图比对）',
    state: '条件启用',
    steps: ['gate-parity'],
    note: '需要产品端已上线（阶段 ⑨）→ 此前必须显式 skip 并打印原因（审计 H3 / H16）。',
  },
  {
    no: '③',
    id: 'online-renderer',
    title: '线上渲染器校验（用线上版本跑新素材，老素材仍能读）',
    state: '条件启用',
    steps: ['gate-online-renderer'],
    note: '需要线上版本已发布（阶段 ⑨ + 发布流程 T28 / T30）。',
  },
  {
    no: '④',
    id: 'types-and-tests',
    title: '类型 + 单测（TS strict / 禁 any；Python 标注齐全）',
    state: '常开',
    steps: ['typecheck', 'scripts-typecheck', 'no-any', 'vitest', 'ruff-format', 'ruff-lint', 'pytest'],
    note: '= §12.1 的 2 ~ 5 条加「禁 any」扫描的汇总（方案 §9.2.2 的门禁 ④）。',
  },
  {
    no: '⑤',
    id: 'doc-example-schema',
    title: '文档示例可校验（实施方案 §3.2 的示例 package.json 过 schema）',
    state: '常开',
    steps: ['gate-doc-example'],
    note:
      'schema 已于 2026-12-17 定稿（T03：顶层 oneOf 版本骨架就位）→ **每次都跑**；' +
      '文档示例通不过 schema 即失败（审计 X8：状态标签曾停留在「条件启用」）。',
  },
  {
    no: '⑪',
    id: 'mirror-guard-fake',
    title: '镜像守门 ① 假人偶版（解剖学左手必须在画面右侧）',
    state: '待落地',
    steps: [],
    note: '落在 T10 —— 断言对象是「渲染画面」，需要 player 与 renderAt（审计 H14 的依赖顺序）。',
  },
  {
    no: '⑫',
    id: 'mirror-guard-real',
    title: '镜像守门 ② 真实视频叠加版（与源视频帧左右叠加，不允许水平翻转）',
    state: '待落地',
    steps: [],
    note: '落在 T18 —— 需要姿态抽取**且**需要 assemble.py 组装出的 package（审计 H15）。',
  },
  {
    no: '⑬',
    id: 'shared-layer-redlines',
    title:
      '共享层红线 grep（fetch / localStorage / Math.random / performance.now / Date.now / 硬编码色值 / 硬编码线宽）',
    state: '常开',
    steps: ['gate-redlines'],
    note:
      '必须**先剥注释再匹配**，否则会误报共享层自己的红线注释（审计 J4）—— 复用 stripCommentsAndStrings().' +
      '⚠️ **色值 / 线宽的扫描范围 = 共享层全量**（core + player + tool；审计 AD4 · P2 ——' +
      '调色板搬进 core 之后，只扫 player 会让红线的**唯一数据源**失去守门）；' +
      '豁免走**显式登记表**（默认不豁免；豁免范围限定到声明块内，登记在 scripts/check.mjs 的 COLOR_EXEMPTIONS）。',
  },
  {
    no: '⑭',
    id: 'shared-layer-import-boundary',
    title: '共享层导入边界（player / 产品端不得 import 带 ajv 的入口；朝向原语必须有无 ajv 的家）',
    state: '常开',
    steps: ['gate-import-boundary'],
    note:
      '审计 X6 / Y2：X6 拆出了「无 ajv 的子路径」，但**产品端读包仍要 import core** → ajv 照样进移动端；' +
      '本门禁静态核对三件事：① core/model 的**可达模块集**不含 ajv / schema JSON；' +
      '② player / 产品端只准 import @material/material/core/model；' +
      '③ 朝向原语（T06）**不得只**住在带 ajv 的入口上。',
  },
  {
    no: '⑮',
    id: 'package-exports-map',
    title: '包 exports 映射完整性（静态核对每个目标文件存在 —— 与缓存无关）',
    state: '常开',
    steps: ['gate-exports-map'],
    note:
      '审计 Y8：X7 的消费者守门在 vitest 的**热 fs 模块缓存**下会被掩盖（exports 改坏仍绿）→ ' +
      '本门禁**静态**核对 exports 的每个目标文件存在（与任何缓存无关），本地不再失去预警。',
  },
];

/**
 * 门禁清单的**期望值**（`后台工具实施计划.md` §12.1 的 13 道）。
 *
 * ⚠️ 它是**硬编码**的：门禁登记表少一道 / 多一道 → 完整性自检失败。
 *    目的只有一个 —— **门禁不得被删掉**（审计 H3 / H16）。
 *    真要增删门禁，必须**同时**改这里与计划 §12.1（并写明理由）。
 */
const EXPECTED_GATE_IDS = [
  'generated-sync',
  'ts-typecheck',
  'ts-tests',
  'python-quality',
  'python-tests',
  'visual-regression',
  'cross-host-parity',
  'online-renderer',
  'types-and-tests',
  'doc-example-schema',
  'mirror-guard-fake',
  'mirror-guard-real',
  'shared-layer-redlines',
  'shared-layer-import-boundary',
  'package-exports-map',
];

/**
 * 门禁 `state` 的**合法取值**（审计 N2：登记表里的 `state` 是「门禁清单真相源」的一部分，
 * 非法取值不能静默通过 —— 计数自相矛盾却不报错 = 声明与事实不符而无人察觉）。
 */
const VALID_GATE_STATES = ['常开', '条件启用', '待落地'];

/**
 * 基座里被 `--strict` **隐含**的开关 —— 命令行写了 `--strict` 就不必重复写它们。
 */
const STRICT_IMPLIED_OPTIONS = [
  'noImplicitAny',
  'strictNullChecks',
  'strictFunctionTypes',
  'strictBindCallApply',
  'strictPropertyInitialization',
  'noImplicitThis',
  'alwaysStrict',
  'useUnknownInCatchVariables',
];

/**
 * 比对 `SCRIPTS_TSC_FLAGS` 与基座 `tsconfig.base.json` 的**严格项**是否一致（审计 M3）。
 *
 * ⚠️ 背景：`SCRIPTS_TSC_FLAGS` 是基座的**手抄副本**（命令行方式跑 tsc，没有 tsconfig 可继承）→
 *    往基座加一条严格项而忘了改这里 → **同一仓库两套强度**
 *    （与审计 K1「手写的扫描 root 比 tsconfig 的 include 窄」同族：清单与实现对不上）。
 * → 这条自检让「**基座加了、脚本没加**」**当场变红**，而不是等某个 TS 错误以别的面目出现。
 *
 * @returns {string[]} 不一致的项（空数组 = 一致）
 */
function findTscFlagDrift() {
  const raw = readFileSync(join(ROOT, 'tsconfig.base.json'), 'utf8');
  let base;
  try {
    // ⚠️ 审计 O1：`tsconfig.base.json` 是 **JSONC**（允许 `//` 与 `/* */` 注释）——
    //    直接 `JSON.parse` 会在**基座里加一行注释**时当场炸掉，而报错只说「Unexpected token」，
    //    **指不到病根**（基座是合法的 tsconfig，只是带注释）。→ 先剥注释再解析。
    base = JSON.parse(stripJsonComments(raw));
  } catch (error) {
    return [`tsconfig.base.json 解析失败（已去掉 JSONC 注释后仍不是合法 JSON）：${String(error)}`];
  }
  const options = base.compilerOptions ?? {};
  const flags = new Set(SCRIPTS_TSC_FLAGS);
  const drift = [];
  for (const [name, value] of Object.entries(options)) {
    if (typeof value !== 'boolean') continue; // 非布尔项（target / lib / module …）不在本检查范围
    const flag = `--${name}`;
    if (value === true) {
      if (flags.has(flag)) continue;
      if (STRICT_IMPLIED_OPTIONS.includes(name) && flags.has('--strict')) continue;
      drift.push(`${name}（基座 = true，命令行缺 ${flag}）`);
    } else if (flags.has(flag)) {
      drift.push(`${name}（基座 = false，命令行却带了 ${flag}）`);
    }
  }
  return drift;
}

/**
 * 去掉 JSONC（带注释的 JSON）里的注释，只留 JSON 本体。
 *
 * ⚠️ 审计 O1：`tsconfig.base.json` 是 **JSONC** —— `JSON.parse` 直接读会在**基座里加一行注释**时
 *    当场炸掉，而报错指不到病根。→ 先剥注释（字符串里的 `//` 不算注释）。
 *
 * @param {string} text JSONC 原文
 * @returns {string} 去掉注释后的 JSON 文本
 */
function stripJsonComments(text) {
  let out = '';
  let inString = false;
  let escaped = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (inString) {
      out += ch;
      if (escaped) escaped = false;
      else if (ch === '\\') escaped = true;
      else if (ch === '"') inString = false;
      continue;
    }
    if (ch === '"') {
      inString = true;
      out += ch;
      continue;
    }
    if (ch === '/' && text[i + 1] === '/') {
      while (i < text.length && text[i] !== '\n') i++;
      out += '\n';
      continue;
    }
    if (ch === '/' && text[i + 1] === '*') {
      i += 2;
      while (i < text.length && !(text[i] === '*' && text[i + 1] === '/')) {
        if (text[i] === '\n') out += '\n';
        i++;
      }
      i++;
      continue;
    }
    out += ch;
  }
  return out;
}

/**
 * 共享层红线扫描的范围。
 *
 * ⚠️ **只含 `@material/core` 与 `@material/player`** —— `AGENTS.md` §4 的标题写明
 *    「共享层禁止事项（`@material/core` / `@material/player`）」；`@material/tool` 只在工具端运行
 *    （§4 的「只有工具端才用的分支」放这里），不在这条扫描范围内。
 */
const SHARED_LAYER_DIRS = ['packages/material/src/core', 'packages/material/src/player'];

/**
 * 共享层禁止项（`AGENTS.md` §4 的清单；计划 §12.1 第 13 条的落地）。
 *
 * ⚠️ 每条都**先剥注释与字符串**再匹配 —— 否则共享层自己的红线注释会被当成违规
 *    （审计 J4：naive grep 必然在红线注释上误报）。
 */
const SHARED_LAYER_FORBIDDEN = [
  { re: /\bfetch\s*\(/, label: 'fetch(...)', rule: '数据由宿主注入' },
  { re: /\bXMLHttpRequest\b/, label: 'XMLHttpRequest', rule: '禁止 XHR' },
  { re: /\bWebSocket\b/, label: 'WebSocket', rule: '禁止 WebSocket' },
  { re: /\blocalStorage\b/, label: 'localStorage', rule: '禁止任何持久化' },
  { re: /\bsessionStorage\b/, label: 'sessionStorage', rule: '禁止任何持久化' },
  { re: /\bindexedDB\b/, label: 'indexedDB', rule: '禁止任何持久化' },
  { re: /\bdocument\s*\.\s*cookie\b/, label: 'document.cookie', rule: '禁止 Cookie' },
  { re: /\bMath\s*\.\s*random\b/, label: 'Math.random()', rule: '禁止 Math.random()' },
  { re: /\bperformance\s*\.\s*now\b/, label: 'performance.now()', rule: '时钟由宿主注入' },
  { re: /\bDate\s*\.\s*now\b/, label: 'Date.now()', rule: '禁止读系统时间' },
  { re: /\bnew\s+Date\s*\(\s*\)/, label: 'new Date()（无参）', rule: '禁止读系统时间' },
];

/**
 * 硬编码色值（只扫 `@material/player`）—— 颜色必须来自 `resolvePresentation`（R8 / 计划 §4.5）。
 *
 * ⚠️ 已知边界：私有字段名恰好是 3 / 4 / 6 / 8 位十六进制字母数字（如 `#deadbeef`）会误报 ——
 *    遇到时改字段名即可；这是**有意的严格性**，不是 bug。
 */
const HARDCODED_COLOR_RULES = [
  { re: /(?<![\w$])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})(?![\w$])/, label: '十六进制色值' },
  { re: /\b0x[0-9a-fA-F]{6}\b/, label: '0xRRGGBB 色值' },
  { re: /\brgba?\s*\(/, label: 'rgb() / rgba()' },
  { re: /\bhsla?\s*\(/, label: 'hsl() / hsla()' },
];

/**
 * **写死的线宽**（`AGENTS.md` §4「不得写死色值 / 线宽」）—— 必须来自 `resolvePresentation`。
 *
 * ⚠️ **只认「属性 = 数字」**：`linewidth: 4` / `lineWidth = 3` 这类**写死的 px 值**才违规；
 *   `linewidth: STROKE_WIDTHS_PX[tier]`（**来自调色板**）**不**违规。
 */
const HARDCODED_LINE_WIDTH_RULES = [
  { re: /\bline_?width\s*[:=]\s*\d+(?:\.\d+)?\b/i, label: '写死的线宽（px）' },
];

/**
 * **硬编码色值 / 线宽的扫描范围**（审计 AD4 · P2）。
 *
 * ⚠️ **为什么不再只扫 `player/`**：调色板搬进 `core/presentation.ts` 之后，
 *   共享层里**唯一**存在具体色值的地方（`THEME_COLORS` 的 18 处十六进制色值）
 *   **落在了扫描范围之外** → 「颜色必须来自 `resolvePresentation`」（R8 / `AGENTS.md` §4）
 *   这条红线，它的**唯一数据源**不再被任何门禁守着 →
 *   明天在 core 里加一行 `export const ACCENT = '#ff00ff'` 就能**无声地绕开**红线
 *   （门禁 ⑬ 绿、门禁 ⑭ 绿 —— 从 core/model 导出常量完全合规）。
 * → 扫描范围改为**共享层全量**（core + player + **tool**）；
 *   唯一允许含色值的地方是**登记在案**的调色板文件（见 `COLOR_EXEMPTIONS`）。
 *
 * ⚠️ **与 API 禁止项的扫描范围不同**：`fetch` / `localStorage` 那组只扫 core + player ——
 *   `@material/tool` 是**工具端编辑器**（它本来就要跟本地 API 说话），
 *   而 `AGENTS.md` §4 的标题也只写了 `@material/core` / `@material/player`。
 */
const COLOR_SCAN_DIRS = [...SHARED_LAYER_DIRS, 'packages/material/src/tool'];

/**
 * **硬编码色值 / 线宽的显式豁免登记表**（审计 AD4 · P2 · 落点方案 1「共享层全量 + 登记制豁免」）。
 *
 * ⚠️ **默认不豁免**：没有登记在这个表里的文件，**一律**按红线判红。
 *   每条豁免必须写清三件事：
 *   · `file` —— **哪个文件**；
 *   · `reason` —— **为什么**（登记在案，可被审计复验）；
 *   · `scopeMarker` —— **豁免的范围**（限定到某个声明块内）→
 *     文件里**别处**出现色值**仍然变红**（这正是审计 AD4 举的那个反例）。
 */
const COLOR_EXEMPTIONS = [
  {
    file: 'packages/material/src/core/presentation.ts',
    reason:
      '**主题调色板的定义处** —— R8 禁的是「把渲染参数写进素材包」，不是「主题没有具体颜色」；' +
      '颜色只此一份（渲染器与导出流程共用同一份），豁免范围限定在 THEME_COLORS 声明块内。',
    scopeMarker: 'export const THEME_COLORS',
  },
];

/**
 * 判断某一行是否落在**豁免范围**内。
 *
 * ⚠️ **范围由声明块界定**（不是「整个文件」）—— 审计 AD4 的反例正是
 *   「在 core 的调色板文件里、但**不在**调色板声明块内加一个色值」→
 *   那种写法**必须**变红（否则豁免就成了一整条后门）。
 *
 * @param {string[]} lines 源码行（行结构与原文一致）
 * @param {{ scopeMarker?: string }} exemption 豁免条目
 * @param {number} lineNumber 行号（1 起）
 * @returns {boolean} 是否豁免
 */
function isExemptLine(lines, exemption, lineNumber) {
  if (exemption.scopeMarker === undefined) return true;
  const start = lines.findIndex((line) => line.includes(exemption.scopeMarker));
  if (start < 0) return false;
  let end = lines.length - 1;
  for (let i = start + 1; i < lines.length; i += 1) {
    if (lines[i].trim().startsWith('};')) {
      end = i;
      break;
    }
  }
  const index = lineNumber - 1;
  return index >= start && index <= end;
}

const GENERATE_TYPES = join(ROOT, 'scripts', 'generate-types.ts');
const GENERATE_MODELS = join(ROOT, 'scripts', 'generate-models.py');

/**
 * 门禁基线登记（审计 Y1 / Y3）——「**谁必须被测**」与「**每包预期多少测试**」的唯一真相源。
 *
 * ⚠️ **为什么要有它**（审计 Y1 / Y3）：
 *   · Y1：门禁原先**静默跳过**「没有 `test` 脚本的包」→ 删一行 json 就能让那个包的测试
 *     （连同 X7 的消费者守门）一起消失，而门禁**照样全绿**；
 *   · Y3：逐包判据原先只要求「≥ 1 个测试文件」→ **删掉一半**照样绿。
 *   → 判据必须是「**谁必须被测**」+「**每包预期多少**」，且这份登记**在仓内、门禁可读**。
 */
const TEST_BASELINE_PATH = join(ROOT, 'scripts', 'gate-baseline.json');

/**
 * 实施计划文档 —— 门禁 ⑲ 的自检要**真读它**（审计 Y4）。
 *
 * ⚠️ 原先那句「与计划 §12.1 一致」是**硬编码的字面量** → 自检不读计划 → 改了计划它照旧说「一致」。
 */
const PLAN_DOC_PATH = join(ROOT, '后台工具实施计划.md');

/** 无 ajv 的 core 入口（产品端 / player 唯一准许 import 的那个）。 */
const CORE_MODEL_ENTRY = 'packages/material/src/core/model.ts';
/** 含 ajv 的 core 入口（导入 / 入库边界）。 */
const CORE_INDEX_ENTRY = 'packages/material/src/core/index.ts';

/**
 * player / 产品端**准许** import 的 core 子路径（其余一律含 ajv —— 审计 X6 / Y2）。
 *
 * ⚠️ `@material/material/core/validate` **不在**白名单里 —— 「独立子路径」只是**不拖累别人**，
 *   它自己**照样**把 ajv 拖进 bundle（这一条曾被写错过，现按门禁 ⑭ 的口径改正）。
 */
const PLAYER_ALLOWED_CORE_SPECIFIERS = ['@material/material/core/model'];

/** 不得出现在无 ajv 子路径 / player 里的运行期依赖（ajv 那一族）。 */
const AJV_PACKAGE_NAMES = ['ajv', 'ajv-formats'];

/**
 * 朝向原语 —— **必须**能从**无 ajv 的子路径**（`core/model`）导入（审计 Y2 · 派活前写死的口径）。
 *
 * ⚠️ 若它们**只**住在带 ajv 的入口（`core/index.ts`）→ player 为了读 `facingIndex`
 *   必须 import `core` → ajv 进移动端 bundle → **X6 的收益当场归零**。
 */
const FACING_PRIMITIVES = [
  'facingIndex',
  'facingToPoints',
  'FACING_8_LABELS',
  'getFacingDiscrete',
  'flipFacing',
  'recordFacingOverride',
  'swapLeftRight',
];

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
      status: 'fail',
      detail:
        `生成脚本缺失（${missing.join('、')}）—— 本步**不得**静默跳过` +
        '（审计 M7：脚本被删 / 改名会让这一步静默失效，而门禁照样全绿）。',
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
  const missing = GENERATED_PATHS.filter((p) => !existsSync(join(ROOT, p)));
  if (missing.length > 0) {
    return {
      status: 'fail',
      detail:
        `生成物缺失（${missing.join('、')}）—— 本步**不得**静默跳过` +
        '（审计 M7：产物被删会让这一步「无物可比」而全绿）；请跑一次生成并提交产物。',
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
 * @param {{ keepStrings?: boolean }} [options] `keepStrings` = **保留字符串字面量**
 *   （只去掉注释）—— 硬编码色值就写在字符串里（`'#ff0000'`），剥掉字符串就看不见它了；
 *   而 API 禁止项（`fetch` / `localStorage` …）写在字符串里**不算**违规 → 默认仍是剥掉字符串。
 * @param {{ collectTemplates?: Array<{ index: number, text: string }> }} [options]
 *   `collectTemplates` = 把遇到的**模板字面量**（含位置）收集到这个数组里 ——
 *   门禁 ⑬ 要单独扫模板插值（审计 N4：模板整段被替换为空 → 插值里的违规看不见）。
 * @returns {string} 处理后的源码（行结构不变）
 */
function stripCommentsAndStrings(source, options = {}) {
  const keepStrings = options.keepStrings === true;
  const templates = options.collectTemplates ?? null;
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
      // ⚠️ 保留字符串时**不能再补一遍换行** —— 原文里已经带着换行，补一遍会让行号**整体偏移**
      //    （多行字符串之后的每一行都会数错 → 命中指向错误的行）。
      if (!keepStrings) keepNewlines(i, end + 1);
      out += keepStrings ? source.slice(i, end + 1) : ' ';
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
      if (!keepStrings) keepNewlines(i, end + 1);
      out += keepStrings ? source.slice(i, end + 1) : ' ';
      if (templates) templates.push({ index: i, text: source.slice(i, end + 1) });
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
 * 找出模板字符串里 `${...}` 插值表达式的源码。
 *
 * ⚠️ 审计 N4：`stripCommentsAndStrings()` 把模板**整段**替换为空 → 插值里的
 *    `fetch(...)` / `localStorage` **看不见**（这是 K2 早就登记过的已知限制，
 *    本轮第一次被量化到一道**真实门禁**上）。
 *    → 门禁 ⑬ 对**模板插值**单独再扫一遍（**漏报方向比误报方向危险**）。
 *
 * @param {string} template 模板字面量的原文（含首尾反引号）
 * @returns {{ text: string, offset: number }[]} 每个插值表达式的源码（不含 `${` 与 `}`）
 *   及其在模板原文里的起始偏移（用于算**行号** —— 审计 O3）
 */
function extractTemplateInterpolations(template) {
  const out = [];
  for (let i = 0; i < template.length; i++) {
    if (template[i] === '\\') {
      i++;
      continue;
    }
    if (template[i] !== '$' || template[i + 1] !== '{') continue;
    let depth = 0;
    for (let j = i + 1; j < template.length; j++) {
      const ch = template[j];
      if (ch === '\\') {
        j++;
        continue;
      }
      if (ch === '"' || ch === "'" || ch === '`') {
        // 跳过字符串字面量（其中的括号不算配对）
        const quote = ch;
        j++;
        while (j < template.length && template[j] !== quote) {
          if (template[j] === '\\') j++;
          j++;
        }
        continue;
      }
      if (ch === '{') depth += 1;
      else if (ch === '}') {
        depth -= 1;
        if (depth === 0) {
          out.push({ text: template.slice(i + 2, j), offset: i + 2 });
          i = j;
          break;
        }
      }
    }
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
  // 漂移自检**先于**「没有 TS 文件 → skip」：它与文件存在与否无关，
  // 不能因为 `scripts/` 还是空的就悄悄不查（否则又是 M7 那种「静默降级」）。
  const drift = findTscFlagDrift();
  if (drift.length > 0) {
    return {
      status: 'fail',
      detail:
        `SCRIPTS_TSC_FLAGS 与基座 tsconfig.base.json 的严格项不一致 —— ${drift.join('；')}。` +
        '（命令行方式跑 tsc 时没有 tsconfig 可继承，基座与命令行**必须手工保持一致**；审计 M3）',
    };
  }

  // 审计 M5：本步的**范围只含 `.ts`** —— `scripts/` 下不该有 `.tsx`
  // （Node 的类型剥离只跑 `.ts`；`.tsx` 落在这一步的检查范围外，但**仍被「禁 any」扫描覆盖**）。
  const allFiles = collectTsFiles(SCRIPTS_DIR);
  const tsxFiles = allFiles.filter((file) => file.endsWith('.tsx'));
  if (tsxFiles.length > 0) {
    return {
      status: 'fail',
      detail:
        `scripts/ 下出现 .tsx（${tsxFiles.join('、')}）—— Node 的类型剥离**只跑 .ts**，` +
        '这一类文件在工具端跑不起来；请改成 .ts（或移到 packages/* 里）。',
    };
  }
  const files = allFiles.filter((file) => file.endsWith('.ts'));
  if (files.length === 0) {
    return {
      status: 'fail',
      detail:
        'scripts/ 下没有 TypeScript 文件 —— 本步**不得**静默跳过' +
        '（审计 M7：生成脚本被删 / 改名会让这一步静默失效，而门禁照样全绿）。',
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
 * ⑧ TS 单测（门禁 ③）。
 *
 * ⚠️ 判据是「**谁必须被测**」+「**每包预期多少测试**」，**不是**「谁碰巧有 `test` 脚本」
 *   （审计 Y1 / Y3）：
 *   · **基线登记**（`scripts/gate-baseline.json`，仓内、门禁可读）列出**必须带测试的包**
 *     与**每包的预期测试文件数 / 用例数**；
 *   · 登记了的包**没有 `test` 脚本** → **门禁红**（审计 Y1：删一行 json 就能让那个包的测试
 *     —— 连同 X7 的消费者守门 —— 一起消失，而门禁**照样全绿**）；
 *   · **实际测试文件数 / 用例数与基线不符** → **门禁红**（审计 Y3：「删掉一半」也必须红）；
 *   · workspace 里出现**未登记**的包 → **门禁红**（新包默认不会被测 —— 审计 J5 / M7 同族）。
 *
 * ⚠️ **一次性缓存目录**（审计 Y8）：vitest 的 fs 模块缓存会让「坏掉的 exports 映射」在本地
 *   **假绿**（热缓存命中旧模块）→ 这里给每个包用**每次运行都清空**的缓存目录 → 守门永远冷启动。
 *
 * @returns {StepResult}
 */
function stepVitest() {
  // ① 基线登记（审计 Y1 / Y3）—— 读不到 / 解析不了 → **红**，不得静默通过。
  let baseline;
  try {
    baseline = JSON.parse(readFileSync(TEST_BASELINE_PATH, 'utf8'));
  } catch (error) {
    return {
      status: 'fail',
      detail:
        '读不到门禁基线登记 ' + TEST_BASELINE_PATH + ' —— ' + String(error) + '；' +
        '**「谁必须被测」的判据必须有一份仓内可读的登记**（审计 Y1 / Y3），不得静默通过。',
    };
  }
  const entries = Array.isArray(baseline?.packages) ? baseline.packages : null;
  if (entries === null) {
    return {
      status: 'fail',
      detail: TEST_BASELINE_PATH + ' 的格式不对（需要 `packages` 数组）—— 门禁基线必须可读。',
    };
  }
  const baselineByName = new Map();
  for (const entry of entries) {
    if (typeof entry?.name !== 'string') continue;
    if (typeof entry?.testFiles !== 'number' || typeof entry?.testCases !== 'number') {
      return {
        status: 'fail',
        detail: '门禁基线里 ' + entry.name + ' 缺 `testFiles` / `testCases` —— 登记必须可核对。',
      };
    }
    baselineByName.set(entry.name, entry);
  }

  // ② workspace 包清单（从 workspace 配置推导 —— **不手写包名**，审计 K1 的教训）。
  const list = run('pnpm ls -r --depth -1 --json', { quiet: true });
  if (!list.ok) {
    return {
      status: 'fail',
      detail: '`pnpm ls -r --depth -1 --json` 失败 —— 无法确定要跑哪些包的测试。\n' + list.output,
    };
  }
  let packages;
  try {
    packages = JSON.parse(list.output);
  } catch {
    return {
      status: 'fail',
      detail: '`pnpm ls -r --depth -1 --json` 的输出不是合法 JSON。\n' + list.output,
    };
  }
  const workspacePackages = new Map();
  for (const pkg of packages) {
    if (typeof pkg?.name !== 'string' || typeof pkg?.path !== 'string') continue;
    // 根包自己的 `test` 脚本是**聚合入口**（`pnpm -r test`）→ 必须跳过，否则自递归。
    if (resolve(pkg.path) === ROOT) continue;
    let manifest;
    try {
      manifest = JSON.parse(readFileSync(join(pkg.path, 'package.json'), 'utf8'));
    } catch {
      return { status: 'fail', detail: `读取 ${pkg.name} 的 package.json 失败 —— 无法判断它有没有测试。` };
    }
    workspacePackages.set(pkg.name, { path: pkg.path, manifest });
  }

  // ③ **每个 workspace 包都必须登记**（审计 Y1 / M7 同族：新包默认不会被测）。
  const unregistered = [...workspacePackages.keys()].filter((name) => !baselineByName.has(name));
  if (unregistered.length > 0) {
    return {
      status: 'fail',
      detail:
        '以下 workspace 包**没有登记**在 ' + TEST_BASELINE_PATH + '：' + unregistered.join('、') + ' —— ' +
        '新包默认不会被测（审计 J5 / M7：「登记了」≠「会被做」≠「会被验」）；请把它登记进去。',
    };
  }

  // ④ 登记了的包：必须在、且**必须有 `test` 脚本**（审计 Y1）。
  for (const [name, entry] of baselineByName) {
    const found = workspacePackages.get(name);
    if (found === undefined) {
      return {
        status: 'fail',
        detail: '门禁基线登记的包 ' + name + ' 在 workspace 里**不存在** —— 登记与事实不符。',
      };
    }
    if (found.manifest.scripts?.test === undefined) {
      return {
        status: 'fail',
        detail:
          '包 ' + name + ' **没有 `test` 脚本** —— 该包的测试（连同 X7 的消费者守门）已经整体消失，' +
          '而门禁仍会全绿（审计 Y1：删一行 json 就能关掉一整个包的守门）。',
      };
    }
    if (typeof entry.path === 'string') {
      const actualPath = relative(ROOT, found.path).split('\\').join('/');
      if (actualPath !== entry.path) {
        return {
          status: 'fail',
          detail:
            '门禁基线登记的 ' + name + ' 的路径是 ' + entry.path + '，实际在 ' + actualPath +
            ' —— 登记与事实不符（包被搬过家，登记没跟着改）。',
        };
      }
    }
  }

  // ⑤ 逐包跑 + **比对基线**（审计 X4 / Y3）+ **一次性缓存目录**（审计 Y8）。
  //    ⚠️ **为什么必须冷缓存**：vitest 的 fs 模块缓存会让「坏掉的 exports 映射」在本地**假绿**
  //      （热缓存命中旧模块）→ 本地失去预警，坏映射随提交进仓（审计 Y8 的原始复现）。
  //    → 两道保险：① 每个包用**本次运行专属**的缓存目录；② 顺手删掉该包的**默认** fs 模块缓存目录
  //      （`node_modules/.vitest-cache`）—— 就算将来 pnpm 不再转发那个参数，也不会命中热缓存。
  const cacheRoot = join(ROOT, 'workspace', '.vitest-fs-cache');
  rmSync(cacheRoot, { recursive: true, force: true });
  const counts = [];
  for (const [name, entry] of baselineByName) {
    const found = workspacePackages.get(name);
    const packageDir = found === undefined ? ROOT : found.path;
    rmSync(join(packageDir, 'node_modules', '.vitest-cache'), { recursive: true, force: true });
    const cacheDir = join(cacheRoot, name.replace(/[^\w.-]/g, '_')).split('\\').join('/');
    // ⚠️ **不要写成 `test -- --flag`**：pnpm 在 cmd.exe 下会把第二个 `--` 也传给脚本
    //    （实测 vitest 收到 `vitest run -- --fsModuleCachePath=…` → 参数被当成**文件名过滤器** →
    //    缓存参数**没生效** → 热缓存 → 假绿）。写成 `test --flag` 才是「参数直接给脚本」。
    const result = run('pnpm --filter ' + name + ' test --fsModuleCachePath=' + cacheDir, { quiet: true });
    if (!result.ok) {
      return {
        status: 'fail',
        detail:
          '包 ' + name + ' 的 TS 单测未通过（退出码非 0）—— 可能是**测试被删光**（vitest 无测试文件即退出非 0）' +
          '或有用例失败。\n' + result.output,
      };
    }
    const fileMatch = /Test Files\s+(\d+) passed/.exec(result.output);
    const caseMatch = /Tests\s+(\d+) passed/.exec(result.output);
    if (fileMatch === null || caseMatch === null) {
      return {
        status: 'fail',
        detail: '无法从 ' + name + ' 的 vitest 输出里解析测试文件数 / 用例数 —— 门禁无法核对基线。\n' + result.output,
      };
    }
    const files = Number(fileMatch[1]);
    const cases = Number(caseMatch[1]);
    if (files !== entry.testFiles || cases !== entry.testCases) {
      return {
        status: 'fail',
        detail:
          '包 ' + name + ' 的测试规模与**基线不符**：实际 ' + files + ' 个测试文件 / ' + cases + ' 个用例，' +
          '基线是 ' + entry.testFiles + ' 个测试文件 / ' + entry.testCases + ' 个用例 —— ' +
          '**少了 = 测试被删**（审计 Y3：删一半也必须红）；**多了 = 基线过期**（请更新 ' +
          TEST_BASELINE_PATH + '）。',
      };
    }
    counts.push({ name, files, cases });
  }
  const totalFiles = counts.reduce((sum, item) => sum + item.files, 0);
  const totalCases = counts.reduce((sum, item) => sum + item.cases, 0);
  return {
    status: 'pass',
    detail:
      'TS 单测通过（' + counts.length + ' 个包，共 ' + totalFiles + ' 个测试文件 / ' + totalCases + ' 个用例，' +
      '与基线一致）：' + counts.map((item) => item.name + ' ' + item.files + ' 文件 / ' + item.cases + ' 用例').join('、') + '。',
  };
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

/**
 * ⑫ CI 门禁 ① fixture 视觉回归（方案 §9.2.2）。
 *
 * ⚠️ **条件启用**：需要 4 个 fixture（T07）+ 渲染器（T08 / T09）+ 视觉基线（T10）。
 *    在那之前**显式 skip 并打印原因** —— 不得静默通过，**也不得把这条门禁删掉**
 *    （审计 H3 / H16）：它是 `AGENTS.md` §3.4 规则 4「渲染结果不得改变」的**唯一守门人**。
 *
 * @returns {StepResult}
 */
function stepVisualRegression() {
  const snapshotDir = join(ROOT, 'packages/material/fixtures/__snapshots__');
  if (!existsSync(snapshotDir)) {
    return {
      status: 'skip',
      detail:
        'fixture 与视觉基线尚未落地（`packages/material/fixtures/__snapshots__/` 不存在）—— ' +
        '门禁 ① 暂不生效；**不得删掉本门禁**（AGENTS.md §3.4 规则 4 的唯一守门人）。',
    };
  }
  return {
    status: 'skip',
    detail:
      '视觉回归比对尚未实现（T10：Playwright 打开渲染页截首 / 中 / 末帧 → pixelmatch 比对；' +
      '阈值：平均色差 < 0.1% 且最大差异像素占比 < 0.5%，计划 §4.7）。',
  };
}

/**
 * ⑬ CI 门禁 ② 跨宿主 parity（方案 §9.2.2 / `AGENTS.md` §10）。
 *
 * ⚠️ **条件启用**：它需要**产品端已上线**（阶段 ⑨）→ 阶段 ① ~ ⑧ **跑不了**
 *    → 必须**显式 skip 并打印原因**，不得静默通过，也不得删门禁（审计 H3 / H16）。
 *
 * @returns {StepResult}
 */
function stepCrossHostParity() {
  if (!existsSync(join(ROOT, 'web', 'package.json'))) {
    return {
      status: 'skip',
      detail:
        '产品端尚未实现（`web/package.json` 不存在）—— 跨宿主 parity 需要工具端与产品端' +
        '各截一张**同一 fixture** 的图做像素级比对（`AGENTS.md` §10）。',
    };
  }
  return {
    status: 'skip',
    detail: 'parity 比对尚未实现（需要两端的渲染页与截图流程）。',
  };
}

/**
 * ⑭ CI 门禁 ③ 线上渲染器校验（方案 §9.2.2 / `AGENTS.md` §3.4 规则 5）。
 *
 * @returns {StepResult}
 */
function stepOnlineRenderer() {
  const productReady = existsSync(join(ROOT, 'web', 'package.json'));
  const cdn = (process.env.CDN_BASE_URL ?? '').trim();
  if (!productReady || !cdn) {
    return {
      status: 'skip',
      detail:
        `线上渲染器未就位（产品端 \`web/\` ${productReady ? '已存在' : '未实现'}；` +
        `CDN_BASE_URL ${cdn ? '已配置' : '未配置'}）—— 本门禁用**线上版本**的渲染器跑新素材，` +
        '确认老素材仍能读（`AGENTS.md` §3.4 规则 5）。',
    };
  }
  return {
    status: 'skip',
    detail: '线上渲染器校验尚未实现（阶段 ⑨ + 发布流程 T28 / T30 落地后）。',
  };
}

/**
 * ⑮ CI 门禁 ⑤ 文档示例可校验（方案 §9.2.2 / 审计 D15）。
 *
 * 守的是「**方案里的示例**与**唯一真相源**不分叉」—— 上一版没有这道门禁，
 * 于是文档里的示例通不过 schema（顶层 `additionalProperties: false` + 示例多了 `stage_rotation`）
 * 却**没人发现**（审计 D15）。
 *
 * ⚠️ **条件启用**：schema 还是**旧草案**时（顶层还没有 §13.3-A 的 A-1 `oneOf` 版本骨架）
 *    → **skip 并打印原因**；T03 定稿后**自动转常开**（判据是内容，不是手改的开关）。
 *
 * @returns {StepResult}
 */
function stepDocExampleSchema() {
  let schema;
  try {
    schema = JSON.parse(readFileSync(join(ROOT, 'schema/material.schema.json'), 'utf8'));
  } catch (error) {
    return { status: 'fail', detail: `schema/material.schema.json 解析失败：${String(error)}` };
  }

  if (!schema.oneOf) {
    return {
      status: 'skip',
      detail:
        'schema/material.schema.json 仍是**旧草案**（顶层没有 §13.3-A 的 A-1 `oneOf` 版本骨架）—— ' +
        '本步暂不生效。',
    };
  }

  let example;
  try {
    example = extractDocPackageExample();
  } catch (error) {
    return {
      status: 'fail',
      detail:
        '从实施方案.md §3.2 抽不出示例 package.json —— 门禁 ⑤ 无从校验（**不许静默跳过**）：' +
        String(error),
    };
  }

  let validate;
  try {
    // ajv 2020-12（schema 的 `$schema` 声明的就是 draft 2020-12）；`ajv-formats` 打开
    // `format` 断言 → 示例里的 URL 必须是**语法合法**的 URI，不能是占位串（审计 E14 / A-14）。
    // ⚠️ `strictRequired: false`：ajv 的这一条 lint 会对「在 `not` / `anyOf` 里用 `required`
    //    判断字段存在」这种**合法**写法报错（旧草案 schema 自己就中招）——
    //    它是 schema 的写法 lint，不是「示例不符合契约」，不该让门禁变红。
    //    其余 strict 检查（未知关键字、类型冲突等）保持开启。
    const ajv = new Ajv2020({ allErrors: true, strict: true, strictRequired: false });
    addFormats(ajv);
    validate = ajv.compile(schema);
  } catch (error) {
    return { status: 'fail', detail: `schema 编译失败：${String(error)}` };
  }

  if (!validate(example)) {
    const errors = validate.errors ?? [];
    const shown = errors
      .slice(0, 10)
      .map((e) => `${e.instancePath || '(根)'} ${e.message}`)
      .join('；');
    const more = errors.length > 10 ? ` 等共 ${errors.length} 条` : '';
    return {
      status: 'fail',
      detail:
        '实施方案.md §3.2 的示例 package.json **通不过 schema** —— 方案与唯一真相源分叉了' +
        `（审计 D15）：${shown}${more}`,
    };
  }
  return { status: 'pass', detail: '实施方案.md §3.2 的示例 package.json 通过 schema 校验。' };
}

/**
 * 从 `实施方案.md` §3.2 抽出示例 package.json。
 *
 * ⚠️ **示例的真相源是文档**：门禁 ⑤ 要守的正是「文档里的示例与 schema 不分叉」；
 *    所以这里**从文档里抽**，而不是在脚本里另存一份（另存一份 = 两份真相源 = 又一次分叉）。
 *
 * @returns {unknown} 示例对象
 */
function extractDocPackageExample() {
  const lines = readFileSync(join(ROOT, '实施方案.md'), 'utf8').split(/\r?\n/);
  let inSection = false;
  let start = -1;
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (/^###\s*3\.2\b/.test(line)) {
      inSection = true;
      continue;
    }
    if (inSection && /^###\s/.test(line)) break;
    if (!inSection) continue;
    if (/^ {4}\{/.test(line)) {
      start = i;
      break;
    }
  }
  if (start < 0) {
    throw new Error('实施方案.md §3.2 里没有找到示例 package.json 的起始行');
  }

  // 括号配对（跳过字符串里的括号）—— 不能按「缩进行」切块：示例内部有空行，
  // 而且 §3.2 里后面还有别的缩进代码块（`stage_rotation` 的说明）。
  let depth = 0;
  let inString = false;
  let escaped = false;
  let end = -1;
  for (let i = start; i < lines.length && end < 0; i++) {
    const line = lines[i];
    for (let c = 0; c < line.length; c++) {
      const ch = line[c];
      if (inString) {
        if (escaped) escaped = false;
        else if (ch === '\\') escaped = true;
        else if (ch === '"') inString = false;
        continue;
      }
      if (ch === '"') {
        inString = true;
        continue;
      }
      if (ch === '{') depth += 1;
      else if (ch === '}') {
        depth -= 1;
        if (depth === 0) {
          end = i;
          break;
        }
      }
    }
  }
  if (end < 0) {
    throw new Error('实施方案.md §3.2 的示例 package.json 括号不配对');
  }
  return JSON.parse(lines.slice(start, end + 1).join('\n').trim());
}

/**
 * ⑯ 门禁 ⑬ 共享层红线 grep（`AGENTS.md` §4）。
 *
 * ⚠️ **先剥注释与字符串再匹配** —— 否则共享层自己的红线注释会被当成违规（审计 J4：
 *    naive grep 必然在红线注释上误报）。这里复用 `stripCommentsAndStrings()`
 *    （与「禁 any」扫描同一份剥注释逻辑 —— 一次修两处受益，审计 K2）。
 *
 * ⚠️ **模板插值单独再扫一遍**（审计 N4）：剥字符串会把模板**整段**替换为空 →
 *    `` `${fetch('/x')}` `` 这类写法**看不见**（K2 早就登记过的已知限制，本轮第一次
 *    被量化到一道真实门禁上）。→ 这里把模板里的 `${...}` 插值表达式**单独取出来**再扫一遍
 *    （**漏报方向比误报方向危险** —— 本项目的老教训）。
 *
 * @returns {StepResult}
 */
function stepSharedLayerRedLines() {
  const files = SHARED_LAYER_DIRS.flatMap((dir) => collectTsFiles(dir));
  // ⚠️ **色值 / 线宽的扫描范围是共享层全量**（审计 AD4 · P2）—— 含 `@material/tool`。
  const colorFiles = COLOR_SCAN_DIRS.filter((dir) => existsSync(join(ROOT, dir))).flatMap((dir) =>
    collectTsFiles(dir),
  );
  if (files.length === 0) {
    return {
      status: 'skip',
      detail: '共享层还没有 TypeScript 文件（src/core、src/player 尚未实现）—— 门禁 ⑬ 暂不生效。',
    };
  }

  // 命中集合：按「文件 + 行号 + 规则」**去重** —— 同一处违规只算一条（审计 O2：
  // 模板插值里的色值会被「保留字符串」的主扫描与插值扫描**各报一次** → 计数虚高）。
  const hits = new Map();
  /**
   * 记一条命中（同键只留第一条）。
   *
   * @param {string} file 相对仓库根的文件路径
   * @param {number} line 行号（1 起）
   * @param {{ label: string }} rule 命中的规则
   * @param {string} context 上下文说明
   */
  const addHit = (file, line, rule, context) => {
    const key = `${file}:${line}:${rule.label}`;
    if (!hits.has(key)) hits.set(key, `${file}:${line} ${rule.label}（${context}）`);
  };
  for (const file of files) {
    const raw = readFileSync(join(ROOT, file), 'utf8');
    const templates = [];
    // API 禁止项：写在**字符串**里不算违规（`'fetch'` 是数据，不是调用）→ 剥掉字符串。
    const code = stripCommentsAndStrings(raw, { collectTemplates: templates });
    // 硬编码色值：色值**就写在字符串里**（`'#ff0000'`）→ 只能剥注释、必须保留字符串。
    const codeWithStrings = stripCommentsAndStrings(raw, { keepStrings: true });
    const rawLines = raw.split(/\r?\n/);
    // ⚠️ **色值 / 线宽的豁免**（审计 AD4 · P2）：**默认不豁免**，只认登记表里的条目。
    const exemption = COLOR_EXEMPTIONS.find((item) => item.file === file);
    code.split(/\r?\n/).forEach((line, index) => {
      for (const rule of SHARED_LAYER_FORBIDDEN) {
        if (rule.re.test(line)) addHit(file, index + 1, rule, rule.rule);
      }
    });
    if (colorFiles.includes(file)) {
      codeWithStrings.split(/\r?\n/).forEach((line, index) => {
        const lineNumber = index + 1;
        const exempt = exemption !== undefined && isExemptLine(rawLines, exemption, lineNumber);
        if (!exempt) {
          for (const rule of HARDCODED_COLOR_RULES) {
            if (rule.re.test(line)) addHit(file, lineNumber, rule, '颜色必须来自 resolvePresentation，R8');
          }
          for (const rule of HARDCODED_LINE_WIDTH_RULES) {
            if (rule.re.test(line)) {
              addHit(file, lineNumber, rule, '线宽必须来自 resolvePresentation，AGENTS.md §4');
            }
          }
        }
      });
    }

    // 模板插值单独再扫一遍（审计 N4）：模板**整段**被替换为空 → 插值里的违规看不见。
    for (const template of templates) {
      const templateStartLine = raw.slice(0, template.index).split('\n').length;
      for (const expr of extractTemplateInterpolations(template.text)) {
        // ⚠️ 审计 O3：行号取**插值自己所在的那一行**，不是模板起始行
        //    （多行模板时，模板起始行会把人指到错误的地方）。
        const line = templateStartLine + template.text.slice(0, expr.offset).split('\n').length - 1;
        const exprCode = stripCommentsAndStrings(expr.text);
        for (const rule of SHARED_LAYER_FORBIDDEN) {
          if (rule.re.test(exprCode)) addHit(file, line, rule, `模板插值：${rule.rule}`);
        }
        if (colorFiles.includes(file)) {
          const exprWithStrings = stripCommentsAndStrings(expr.text, { keepStrings: true });
          // ⚠️ 模板插值里的色值**一律不豁免**（审计 AD4 · P2）：豁免只覆盖调色板声明块内的字面量。
          for (const rule of HARDCODED_COLOR_RULES) {
            if (rule.re.test(exprWithStrings)) {
              addHit(file, line, rule, '模板插值：颜色必须来自 resolvePresentation，R8');
            }
          }
          for (const rule of HARDCODED_LINE_WIDTH_RULES) {
            if (rule.re.test(exprWithStrings)) {
              addHit(file, line, rule, '模板插值：线宽必须来自 resolvePresentation，AGENTS.md §4');
            }
          }
        }
      }
    }
  }

  const hitList = [...hits.values()];
  if (hitList.length > 0) {
    const shown = hitList.slice(0, 10).join('、');
    const more = hitList.length > 10 ? ` 等共 ${hitList.length} 处` : '';
    return {
      status: 'fail',
      detail: `共享层出现红线禁止项（AGENTS.md §4）：${shown}${more}`,
    };
  }
  return {
    status: 'pass',
    detail:
      `共享层未出现红线禁止项（API 禁止项扫描 ${files.length} 个文件：${SHARED_LAYER_DIRS.join('、')}；` +
      `色值 / 线宽扫描 ${colorFiles.length} 个文件：${COLOR_SCAN_DIRS.join('、')}；` +
      `显式豁免 ${COLOR_EXEMPTIONS.length} 条：${COLOR_EXEMPTIONS.map((item) => item.file).join('、') || '（无）'}）。`,
  };
}

/**
 * 收集一个 TS 文件的**运行期**依赖（相对模块 / 裸包名 / JSON 文件）。
 *
 * ⚠️ **只算运行期依赖**：`import type { … } from 'ajv'` 是**类型**导入 →
 *   编译后被**整条擦除** → 不会把 ajv 拖进 bundle（`verbatimModuleSyntax` 下同款）。
 *   → 把它算成运行期依赖会**误报**（门禁宁严勿松，但**误报**同样是错）。
 *
 * @param {string} file 相对仓库根的文件路径
 * @returns {{ relative: string[], packages: string[], jsonFiles: string[] }}
 */
function collectModuleDependencies(file) {
  const raw = readFileSync(join(ROOT, file), 'utf8');
  // ⚠️ **剥注释、保留字符串**（模块说明符就在字符串里）。
  const code = stripCommentsAndStrings(raw, { keepStrings: true });
  const relativeDeps = [];
  const packages = [];
  const jsonFiles = [];

  /**
   * 记一条依赖。
   *
   * @param {string} specifier 模块说明符
   */
  const record = (specifier) => {
    if (specifier === '') return;
    if (specifier.startsWith('.')) {
      relativeDeps.push(specifier);
      return;
    }
    if (specifier.endsWith('.json')) {
      jsonFiles.push(specifier);
      return;
    }
    const parts = specifier.split('/');
    const pkgName = specifier.startsWith('@')
      ? parts.slice(0, 2).join('/')
      : (parts[0] ?? specifier);
    if (!packages.includes(pkgName)) packages.push(pkgName);
  };

  // `import … from 'x'` / `export … from 'x'`（含 `import type` / `export type`）
  const fromRe = /\b(import|export)\s+([^;]*?)\s+from\s*['"]([^'"]+)['"]/g;
  let match = fromRe.exec(code);
  while (match !== null) {
    const clause = match[2] ?? '';
    const specifier = match[3] ?? '';
    if (!isTypeOnlyClause(clause)) record(specifier);
    match = fromRe.exec(code);
  }
  // 副作用导入：`import 'x'`
  const sideEffectRe = /\bimport\s*['"]([^'"]+)['"]/g;
  match = sideEffectRe.exec(code);
  while (match !== null) {
    record(match[1] ?? '');
    match = sideEffectRe.exec(code);
  }
  // 动态导入：`import('x')`
  const dynamicRe = /\bimport\s*\(\s*['"]([^'"]+)['"]\s*\)/g;
  match = dynamicRe.exec(code);
  while (match !== null) {
    record(match[1] ?? '');
    match = dynamicRe.exec(code);
  }
  // ⚠️ **CommonJS 风格的 `require('x')`**（审计 Z2 · P2）：本仓是**纯 ESM**，这种写法**没有合法用途**；
  //   但它在 Node ESM 里**合法**（且 `@types/node` 让它在 TS 里**类型检查通过**）→
  //   它能**绕过**「import 图」的门禁 → 「`core/model` 的可达集不含 ajv」这条保证**可以被一行代码绕过**，
  //   而门禁**照样绿**。→ 这里把它**记成运行期依赖**（与 `import 'x'` 同等对待）。
  const requireRe = /\brequire\s*\(\s*['"]([^'"]+)['"]\s*\)/g;
  match = requireRe.exec(code);
  while (match !== null) {
    record(match[1] ?? '');
    match = requireRe.exec(code);
  }
  // ⚠️ `createRequire(import.meta.url)('x')` —— 同一族的写法。
  const createRequireRe = /\bcreateRequire\s*\([^)]*\)\s*\(\s*['"]([^'"]+)['"]\s*\)/g;
  match = createRequireRe.exec(code);
  while (match !== null) {
    record(match[1] ?? '');
    match = createRequireRe.exec(code);
  }
  return { relative: relativeDeps, packages, jsonFiles };
}

/**
 * 找出一个文件里的 **CommonJS 风格的加载**（`require` / `createRequire`）。
 *
 * ⚠️ **为什么禁**（审计 Z2 · P2）：本仓是**纯 ESM** → 这两种写法**没有合法用途**；
 *   而它们能绕过「import 图」的门禁（`require('ajv')` / `createRequire(import.meta.url)('ajv')`
 *   在 Node ESM 里**合法**，且 `@types/node` 让它在 TS 里**类型检查通过**）→
 *   「`core/model` 的可达集不含 ajv」这条保证**可以被一行代码绕过**，而门禁**照样绿**。
 * ⚠️ **匹配的是「`require` 后紧跟 `(`」**（`\brequire\s*\(`）——
 *   本仓自己的 `requireObject(...)` / `requireNumber(...)` 这类**函数名**不会误命中。
 *
 * @param {string} file 相对仓库根的文件路径
 * @returns {string[]} 命中的写法（原文片段）
 */
function findCommonJsLoaders(file) {
  const raw = readFileSync(join(ROOT, file), 'utf8');
  // ⚠️ **剥注释、保留字符串**（`require` 的参数就在字符串里）。
  const code = stripCommentsAndStrings(raw, { keepStrings: true });
  const hits = [];
  const patterns = [/\brequire\s*\(/g, /\bcreateRequire\b/g];
  for (const pattern of patterns) {
    let match = pattern.exec(code);
    while (match !== null) {
      hits.push(match[0].trim());
      match = pattern.exec(code);
    }
  }
  return hits;
}

/**
 * 判断一条 import / export 子句是不是**纯类型**的。
 *
 * @param {string} clause 子句文本（如 `type { A }` / `{ type A, B }` / `*`）
 * @returns {boolean} 是否纯类型
 */
function isTypeOnlyClause(clause) {
  const trimmed = clause.trim();
  if (trimmed.startsWith('type ')) return true;
  if (trimmed.startsWith('{')) {
    const close = trimmed.lastIndexOf('}');
    const inner = trimmed.slice(1, close < 0 ? trimmed.length : close);
    const bindings = inner
      .split(',')
      .map((item) => item.trim())
      .filter((item) => item !== '');
    if (bindings.length === 0) return false;
    return bindings.every((item) => item.startsWith('type '));
  }
  return false;
}

/**
 * 解析相对模块说明符 → 仓库内的文件（TS 约定：源码写 `.js`，实际文件是 `.ts`）。
 *
 * @param {string} fromFile 引入方（相对仓库根）
 * @param {string} specifier 相对说明符
 * @returns {string | null} 相对仓库根的文件路径（解析不到 = null）
 */
function resolveRelativeModule(fromFile, specifier) {
  const base = resolve(ROOT, dirname(fromFile), specifier);
  const candidates = [
    base.replace(/\.js$/, '.ts'),
    base.replace(/\.js$/, '.tsx'),
    join(base, 'index.ts'),
    base,
  ];
  for (const candidate of candidates) {
    if (existsSync(candidate)) return relative(ROOT, candidate).split('\\').join('/');
  }
  return null;
}

/**
 * 从入口出发，收集**可达**的模块与它们的外部依赖。
 *
 * @param {string} entryFile 入口文件（相对仓库根）
 * @returns {{ files: string[], packages: { name: string, from: string }[], jsonFiles: { file: string, from: string }[] }}
 */
function collectReachableModules(entryFile) {
  const files = [];
  const packages = [];
  const jsonFiles = [];
  const queue = [entryFile];
  while (queue.length > 0) {
    const current = queue.shift();
    if (current === undefined) break;
    if (files.includes(current)) continue;
    files.push(current);
    const deps = collectModuleDependencies(current);
    for (const specifier of deps.relative) {
      const resolved = resolveRelativeModule(current, specifier);
      if (resolved === null) continue; // 解析不到（路径拼错）—— 由类型检查 / 其它门禁负责
      if (!queue.includes(resolved)) queue.push(resolved);
    }
    for (const pkg of deps.packages) {
      packages.push({ name: pkg, from: current });
    }
    for (const json of deps.jsonFiles) {
      jsonFiles.push({ file: json, from: current });
    }
  }
  return { files, packages, jsonFiles };
}

/**
 * 静态计算一个模块**导出**的名字集合（不做类型解析）。
 *
 * @param {string} file 模块文件（相对仓库根）
 * @param {Set<string>} [visited] 已访问（防环）
 * @returns {Set<string>} 导出名
 */
function collectExportNames(file, visited = new Set()) {
  if (visited.has(file)) return new Set();
  visited.add(file);
  const raw = readFileSync(join(ROOT, file), 'utf8');
  const code = stripCommentsAndStrings(raw, { keepStrings: true });
  const names = new Set();

  // `export function foo` / `export const foo` / `export class foo` / `export interface foo` / `export type foo`
  const declRe =
    /\bexport\s+(?:declare\s+)?(?:async\s+)?(?:function|const|let|var|class|interface|type|enum)\s+([A-Za-z_$][\w$]*)/g;
  let match = declRe.exec(code);
  while (match !== null) {
    names.add(match[1]);
    match = declRe.exec(code);
  }

  // `export { a, b as c }`（本地 / 带 from）
  const listRe = /\bexport\s*(?:type\s*)?\{([^}]*)\}(?:\s*from\s*['"]([^'"]+)['"])?/g;
  match = listRe.exec(code);
  while (match !== null) {
    for (const part of (match[1] ?? '').split(',')) {
      const trimmed = part.trim();
      if (trimmed === '') continue;
      const pieces = trimmed.split(/\s+as\s+/);
      const name = (pieces[1] ?? pieces[0] ?? '').trim().replace(/^type\s+/, '');
      if (name !== '') names.add(name);
    }
    match = listRe.exec(code);
  }

  // `export * from './x'` → 并入 x 的导出名
  const starRe = /\bexport\s*\*\s*from\s*['"]([^'"]+)['"]/g;
  match = starRe.exec(code);
  while (match !== null) {
    const specifier = match[1] ?? '';
    if (specifier.startsWith('.')) {
      const resolved = resolveRelativeModule(file, specifier);
      if (resolved !== null) {
        for (const name of collectExportNames(resolved, visited)) {
          if (name !== 'default') names.add(name);
        }
      }
    }
    match = starRe.exec(code);
  }
  return names;
}
/**
 * ⑰ 门禁 ⑭ 共享层导入边界（审计 X6 / Y2）。
 *
 * ⚠️ **三道子判据**：
 *   ① **无 ajv 的入口必须真的无 ajv**：`core/model.ts` 的**可达模块集**里不得出现
 *      `ajv` / `ajv-formats` / 任何 JSON（schema JSON）—— 这是「产品端不拖 ajv」的**结构**保证；
 *   ② **player / 产品端不得 import 带 ajv 的入口**：白名单只有 `@material/material/core/model`；
 *      `@material/material/core`（含解析器）与 `@material/material/core/validate`（校验器）**都不准**；
 *   ③ **朝向原语必须有无 ajv 的家**（审计 Y2 的派活前口径）：它们**不得只**住在带 ajv 的入口上。
 *
 * @returns {StepResult}
 */
function stepImportBoundary() {
  // ① 无 ajv 入口的可达集。
  const graph = collectReachableModules(CORE_MODEL_ENTRY);
  // ⚠️ **硬规则**（审计 Z2 · P2）：可达模块里**禁止出现 `require` / `createRequire`** ——
  //   本仓是纯 ESM，这两种写法**没有合法用途**，而它们能绕过「import 图」这条门禁。
  //   （只补 `require('x')` 的**依赖识别**还不够：`createRequire(...)` 的结果可以存在变量里
  //   → 静态扫描看不见调用 → 只能靠这条**禁止令**。）
  const loaderViolations = [];
  for (const file of graph.files) {
    const hits = findCommonJsLoaders(file);
    if (hits.length > 0) loaderViolations.push(file + '（' + hits.join('、') + '）');
  }
  if (loaderViolations.length > 0) {
    return {
      status: 'fail',
      detail:
        CORE_MODEL_ENTRY + ' 的可达模块里出现了 **CommonJS 风格的加载**：' +
        loaderViolations.join('、') + ' —— 本仓是纯 ESM，这两种写法没有合法用途；' +
        '而它们能绕过「import 图」的门禁（`require(\'ajv\')` 在 Node ESM 里合法且类型检查通过）→ ' +
        '「可达集不含 ajv」这条保证会被一行代码绕过，而门禁照样绿（审计 Z2）。',
    };
  }
  const ajvHits = graph.packages.filter((item) => AJV_PACKAGE_NAMES.includes(item.name));
  const jsonHits = graph.jsonFiles;
  if (ajvHits.length > 0 || jsonHits.length > 0) {
    const details = [
      ...ajvHits.map((item) => item.name + '（来自 ' + item.from + '）'),
      ...jsonHits.map((item) => 'JSON ' + item.file + '（来自 ' + item.from + '）'),
    ];
    return {
      status: 'fail',
      detail:
        CORE_MODEL_ENTRY + ' 的可达模块里出现了 ajv / schema JSON：' + details.join('、') + ' —— ' +
        '「无 ajv 的入口」当场失真（审计 X6 / Y2）：产品端与 player 一 import 它，ajv 就进移动端 bundle。',
    };
  }

  // ② player / 产品端的 import 白名单。
  const scanned = [];
  const violations = [];
  const playerFiles = collectTsFiles('packages/material/src/player');
  const webFiles = existsSync(join(ROOT, 'web')) ? collectTsFiles('web') : [];
  for (const file of [...playerFiles, ...webFiles]) {
    scanned.push(file);
    const deps = collectModuleDependencies(file);
    for (const pkg of deps.packages) {
      if (AJV_PACKAGE_NAMES.includes(pkg)) {
        violations.push(file + ' 直接 import 了 ' + pkg);
      }
    }
    const raw = readFileSync(join(ROOT, file), 'utf8');
    const code = stripCommentsAndStrings(raw, { keepStrings: true });
    const specifierRe = /['"](@material\/material\/core[^'"]*)['"]/g;
    let match = specifierRe.exec(code);
    while (match !== null) {
      const specifier = match[1] ?? '';
      if (!PLAYER_ALLOWED_CORE_SPECIFIERS.includes(specifier)) {
        violations.push(file + ' import 了 ' + specifier);
      }
      match = specifierRe.exec(code);
    }
  }
  if (violations.length > 0) {
    return {
      status: 'fail',
      detail:
        '共享层 / 产品端 import 了**带 ajv 的入口**：' + violations.join('、') + ' —— ' +
        '只准 import ' + PLAYER_ALLOWED_CORE_SPECIFIERS.join(' / ') + '（审计 X6 / Y2）。',
    };
  }

  // ③ 朝向原语必须有无 ajv 的家。
  const modelExports = collectExportNames(CORE_MODEL_ENTRY);
  const indexExports = collectExportNames(CORE_INDEX_ENTRY);
  const facingViolations = [];
  for (const name of FACING_PRIMITIVES) {
    const inModel = modelExports.has(name);
    const inIndex = indexExports.has(name);
    if (inModel) continue; // 已有无 ajv 的家 ✓
    if (!inIndex) continue; // 还没实现（T06 未开工）✓
    facingViolations.push(name);
  }
  if (facingViolations.length > 0) {
    return {
      status: 'fail',
      detail:
        '朝向原语只住在**带 ajv 的入口**（' + CORE_INDEX_ENTRY + '）上：' + facingViolations.join('、') + ' —— ' +
        'player 为了读它们必须 import core → ajv 进移动端 bundle → X6 的收益当场归零；' +
        '它们必须住在**无 ajv 的子路径**（core/model）里（审计 Y2 · 计划 §4.4 / 附录 B 的 T06 条目）。',
    };
  }

  const webNote =
    webFiles.length > 0
      ? '产品端 web/ 扫了 ' + webFiles.length + ' 个文件'
      : '产品端 web/ 尚不存在（阶段 ⑨）→ 该侧暂无源码可扫';
  return {
    status: 'pass',
    detail:
      '导入边界合规：' + CORE_MODEL_ENTRY + ' 的可达集（' + graph.files.length + ' 个模块）不含 ajv / schema JSON；' +
      'player / 产品端扫了 ' + scanned.length + ' 个文件，只 import ' +
      PLAYER_ALLOWED_CORE_SPECIFIERS.join(' / ') + '；朝向原语都有无 ajv 的家（' + webNote + '）。',
  };
}

/**
 * ⑱ 门禁 ⑮ 包 `exports` 映射完整性（静态核对 —— 与缓存无关）。
 *
 * ⚠️ **为什么要有它**（审计 Y8）：X7 的消费者守门在 vitest 的**热 fs 模块缓存**下会被掩盖
 *   （exports 映射改坏 → 本地照样绿）→ 本地失去预警，坏映射随提交进仓。
 *   → 这里**静态**核对 `exports` 的每个目标文件**存在** —— **与任何缓存无关**。
 *
 * @returns {StepResult}
 */
function stepExportsMap() {
  const pkgRoot = 'packages/material';
  const manifestPath = join(ROOT, pkgRoot, 'package.json');
  let manifest;
  try {
    manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
  } catch (error) {
    return {
      status: 'fail',
      detail: '读取 ' + manifestPath + ' 失败 —— 无法核对 exports 映射：' + String(error),
    };
  }
  const exportsMap = manifest.exports ?? {};
  const subpaths = Object.keys(exportsMap);
  if (subpaths.length === 0) {
    return { status: 'fail', detail: 'packages/material/package.json 没有 exports 映射 —— 消费者无法按包名导入。' };
  }
  const missing = [];
  let checked = 0;
  for (const [subpath, target] of Object.entries(exportsMap)) {
    const targets = typeof target === 'string' ? { default: target } : target;
    for (const [condition, file] of Object.entries(targets)) {
      if (typeof file !== 'string' || !file.startsWith('.')) continue;
      checked += 1;
      if (!existsSync(join(ROOT, pkgRoot, file))) {
        missing.push(subpath + '（' + condition + '）→ ' + file);
      }
    }
  }
  if (missing.length > 0) {
    return {
      status: 'fail',
      detail:
        'exports 映射指向**不存在的文件**：' + missing.join('、') + ' —— ' +
        '消费者按包名导入会直接失败（审计 Y8：本地门禁必须在**不依赖缓存**的条件下抓住它）。',
    };
  }
  return {
    status: 'pass',
    detail:
      'exports 映射完整（' + subpaths.length + ' 条子路径，核对 ' + checked +
      ' 个目标文件，全部存在）：' + subpaths.join('、') + '。',
  };
}

/**
 * ⑰ 门禁清单完整性自检。
 *
 * ⚠️ **门禁不得被删掉**（审计 H3 / H16：「跳过必须打印原因，不得静默通过，**也不得把门禁删掉**」——
 *    删掉正是方案 §9.2.2 警告的「所有人都会想『把门禁放宽一点』」）。
 * → 这步把「门禁清单」本身变成**可执行的门禁**：
 *    ① 登记表必须与 §12.1 的 13 道**完全一致**（少一道 / 多一道即失败）；
 *    ② 标为「常开」的门禁必须有**真实的实现步骤**（否则只是纸面门禁）；
 *    ③ 每道门禁都必须写清「什么时候转常开 / 为什么现在 skip」（否则 skip 就是无声的）。
 *
 * @returns {StepResult}
 */
function stepGateRegistry() {
  const ids = GATE_REGISTRY.map((gate) => gate.id);
  const missing = EXPECTED_GATE_IDS.filter((id) => !ids.includes(id));
  const unknown = ids.filter((id) => !EXPECTED_GATE_IDS.includes(id));
  if (missing.length > 0 || unknown.length > 0) {
    return {
      status: 'fail',
      detail:
        '门禁登记表与计划 §12.1 的 13 道门禁不一致 —— ' +
        `缺：${missing.join('、') || '（无）'}；多：${unknown.join('、') || '（无）'}。` +
        '**门禁不得被删掉**（审计 H3 / H16）。',
    };
  }

  const stepIds = new Set(STEPS.map((step) => step.id));
  const paperGates = GATE_REGISTRY.filter(
    (gate) => gate.state === '常开' && !gate.steps.some((id) => stepIds.has(id)),
  );
  if (paperGates.length > 0) {
    return {
      status: 'fail',
      detail:
        `标为「常开」却没有实现步骤的门禁：${paperGates.map((gate) => gate.id).join('、')} —— ` +
        '「常开」意味着**永远会跑**，纸面门禁等于没有门禁。',
    };
  }

  const silentGates = GATE_REGISTRY.filter((gate) => !gate.note || gate.note.trim() === '');
  if (silentGates.length > 0) {
    return {
      status: 'fail',
      detail:
        '门禁没有写清「什么时候转常开 / 为什么现在 skip」：' +
        `${silentGates.map((gate) => gate.id).join('、')}。`,
    };
  }

  // 审计 N2：`state` 必须是三个枚举值之一 —— 非法值曾经**静默通过**
  //（`counts[gate.state] += 1` 会在 undefined 上加出 NaN，打印时那一项**根本不出现**，
  //  于是「6 + 3 + 3 = 12 ≠ 13」这种自相矛盾也能「通过」）。
  const badState = GATE_REGISTRY.filter((gate) => !VALID_GATE_STATES.includes(gate.state));
  if (badState.length > 0) {
    return {
      status: 'fail',
      detail:
        `门禁的 state 取值非法：${badState.map((gate) => `${gate.id}=${gate.state}`).join('、')} —— ` +
        `只允许 ${VALID_GATE_STATES.join(' / ')}。`,
    };
  }

  const counts = { 常开: 0, 条件启用: 0, 待落地: 0 };
  for (const gate of GATE_REGISTRY) counts[gate.state] += 1;
  // 兜底：三项计数之和必须等于门禁总数（声明与事实不符 → 失败）
  const counted = counts['常开'] + counts['条件启用'] + counts['待落地'];
  if (counted !== GATE_REGISTRY.length) {
    return {
      status: 'fail',
      detail:
        `门禁状态计数自相矛盾：${counted} ≠ ${GATE_REGISTRY.length} —— ` +
        '登记表里有非法 state（计数只认三个合法取值）。',
    };
  }

  // ⑲ **实读计划 §12.1**（审计 Y4）—— 原先那句「与计划 §12.1 一致」是**硬编码的字面量**，
  //    自检**不读计划** → 改了计划不改登记表，它**照旧**说「一致」。
  //    → 现在真的去读计划：清单条目数 + **机器可读**的分类计数行都要对得上；
  //      **读不到 / 解析失败 → 红**（不得静默通过）。
  const plan = readPlanGateSection();
  if (!plan.ok) {
    return { status: 'fail', detail: plan.detail };
  }
  if (plan.listed !== GATE_REGISTRY.length) {
    return {
      status: 'fail',
      detail:
        `计划 §12.1 的门禁清单有 ${plan.listed} 条，登记表有 ${GATE_REGISTRY.length} 道 —— ` +
        '**门禁清单必须与计划一致**（审计 H3 / H16：门禁不得被删掉；Y4：这条必须**实读**计划）。',
    };
  }
  const planCounts = plan.counts;
  const mismatch = [];
  if (planCounts['常开'] !== counts['常开']) mismatch.push(`常开 ${planCounts['常开']} ≠ ${counts['常开']}`);
  if (planCounts['条件启用'] !== counts['条件启用']) {
    mismatch.push(`条件启用 ${planCounts['条件启用']} ≠ ${counts['条件启用']}`);
  }
  if (planCounts['待落地'] !== counts['待落地']) mismatch.push(`待落地 ${planCounts['待落地']} ≠ ${counts['待落地']}`);
  if (planCounts['合计'] !== GATE_REGISTRY.length) {
    mismatch.push(`合计 ${planCounts['合计']} ≠ ${GATE_REGISTRY.length}`);
  }
  if (mismatch.length > 0) {
    return {
      status: 'fail',
      detail:
        '计划 §12.1 的**机器可读计数行**与登记表对不上：' + mismatch.join('、') + ' —— ' +
        '**「与计划 §12.1 一致」这句话必须是真的**（审计 Y4）。',
    };
  }
  return {
    status: 'pass',
    detail:
      `门禁登记表完整：${GATE_REGISTRY.length} 道` +
      `（常开 ${counts['常开']} / 条件启用 ${counts['条件启用']} / 待落地 ${counts['待落地']}），` +
      `**已实读** \`后台工具实施计划.md\` §12.1（清单 ${plan.listed} 条 + 机器可读计数行）—— 一致。`,
  };
}

/**
 * **实读** \`后台工具实施计划.md\` 的 §12.1，取出门禁清单条目数与**机器可读**的分类计数。
 *
 * ⚠️ **读不到 / 解析失败 → 必须红**（审计 Y4）—— 不得静默通过、不得回退到「假设一致」。
 *
 * @returns {{ ok: boolean, detail?: string, listed?: number, counts?: Record<string, number> }}
 */
function readPlanGateSection() {
  let raw;
  try {
    raw = readFileSync(PLAN_DOC_PATH, 'utf8');
  } catch (error) {
    return {
      ok: false,
      detail:
        '读不到 ' + PLAN_DOC_PATH + ' —— ' + String(error) + '；门禁自检**必须实读计划**（审计 Y4），不得静默通过。',
    };
  }
  const heading = '### 12.1';
  const start = raw.indexOf(heading);
  if (start < 0) {
    return { ok: false, detail: '计划里找不到 §12.1 —— 门禁自检无法核对清单（审计 Y4）。' };
  }
  const rest = raw.slice(start + heading.length);
  const endMatch = /\n#{2,3} /.exec(rest);
  const section = endMatch === null ? rest : rest.slice(0, endMatch.index);
  const textBlock = /~~~text\r?\n([\s\S]*?)\r?\n~~~/.exec(section);
  if (textBlock === null) {
    return { ok: false, detail: '计划 §12.1 里找不到 ~~~text 门禁清单块 —— 无法核对（审计 Y4）。' };
  }
  const listed = (textBlock[1].match(/^\s*\d+\.\s/gm) ?? []).length;
  const countMatch =
    /门禁分类计数[^\n]*?常开\s*(\d+)\s*\/\s*条件启用\s*(\d+)\s*\/\s*待落地\s*(\d+)\s*\/\s*合计\s*(\d+)/.exec(
      section,
    );
  if (countMatch === null) {
    return {
      ok: false,
      detail:
        '计划 §12.1 里找不到「门禁分类计数（机器可读）」那一行 —— 门禁自检**必须实读计划**（审计 Y4），不得静默通过。',
    };
  }
  return {
    ok: true,
    listed,
    counts: {
      常开: Number(countMatch[1]),
      条件启用: Number(countMatch[2]),
      待落地: Number(countMatch[3]),
      合计: Number(countMatch[4]),
    },
  };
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
  { id: 'gate-visual-regression', title: 'CI 门禁 ① fixture 视觉回归', run: stepVisualRegression },
  { id: 'gate-parity', title: 'CI 门禁 ② 跨宿主 parity', run: stepCrossHostParity },
  { id: 'gate-online-renderer', title: 'CI 门禁 ③ 线上渲染器校验', run: stepOnlineRenderer },
  { id: 'gate-doc-example', title: 'CI 门禁 ⑤ 文档示例可校验', run: stepDocExampleSchema },
  { id: 'gate-redlines', title: '门禁 ⑬ 共享层红线 grep', run: stepSharedLayerRedLines },
  { id: 'gate-import-boundary', title: '门禁 ⑭ 共享层导入边界（ajv-free 入口）', run: stepImportBoundary },
  { id: 'gate-exports-map', title: '门禁 ⑮ 包 exports 映射完整性', run: stepExportsMap },
  { id: 'gate-registry', title: '门禁清单完整性自检（实读计划 §12.1）', run: stepGateRegistry },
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
