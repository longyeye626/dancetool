#!/usr/bin/env node
// 跨平台本地检查脚本（Windows 优先）。实施计划 §3.3 步骤 6 / §12.1。
//
// 依次执行（**步骤顺序见 `STEPS`；门禁道数与状态见 `GATE_REGISTRY`** ——
// ⚠️ **不写死步骤编号 / 门禁道数**（审计 G4 / H9 / Z5 / AF3）：写死必然再旧一次：
//   · 环境准备（uv sync --all-packages --locked）
//   · 锁文件未漂移（uv lock --check + pnpm install --frozen-lockfile + git diff HEAD）
//   · 生成类型 / 模型（schema → TS 类型 + Pydantic 模型）
//   · 生成物与仓库一致（git ls-files + git diff HEAD）
//   · TS 类型检查（tsc --noEmit；TS 包）
//   · TS 类型检查（scripts/ 下的 TypeScript —— 审计 L6：它不属于任何包，此前无人检查）
//   · TS 禁 any 扫描（AGENTS.md §8「禁止 any」——tsc 管不了显式 any）
//   · TS 单测（vitest run）
//   · Python 格式（ruff format --check services scripts）
//   · Python 静态检查（ruff check services scripts）
//   · Python 单测（pytest -q）
//   · CI 门禁 ① fixture 视觉回归（**常开**：T10 起真的比对 `__snapshots__/` 的基线）
//   · 门禁 ⑪ 镜像守门 ①（假人偶版 · 颜色 + 几何双证据；**常开**：T10 起）
//   · CI 门禁 ② 跨宿主 parity（条件启用：阶段 ⑨ 产品端就位后转常开）
//   · CI 门禁 ③ 线上渲染器校验（条件启用：阶段 ⑨ + 线上发布后转常开）
//   · CI 门禁 ⑤ 文档示例可校验（常开：T03 已于 2026-12-17 定稿 → 每次都跑）
//   · 门禁 ⑬ 共享层红线 grep（AGENTS.md §4 —— 常开）
//   · 门禁 ⑭ 共享层导入边界（player / 产品端的运行期依赖白名单 —— 常开）
//   · 门禁 ⑮ 包 exports 映射完整性（静态核对 —— 常开）
//   · 门禁 ⑯ 共享层运行期依赖清单（package.json 的 dependencies ⊆ 登记集合 —— 常开）
//   · 门禁清单完整性自检（**实读计划 §12.1** —— 常开）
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
import { existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import Ajv2020 from 'ajv/dist/2020.js';
import addFormats from 'ajv-formats';

// ⚠️ **Edge 路径的唯一出处**（第三十八轮 · 审计 **AK2 · P2**）：
//   以前这里**自带第二份常量**（与 tool-web/scripts/visual/paths.ts 各一份）→ 改一处、另一处即失效。
//   → 现在**只从 paths.ts 取**（Node 的类型剥离让 .mjs 可以直接 import .ts）。
import { EDGE_PATH_ENV, edgeTriedPaths, findEdge } from '../tool-web/scripts/visual/paths.ts';

// ⚠️ **阈值是唯一的一份**（2026-12-27 · T18-B2）：原先它是本文件里的内联常量
//   → 别的调用方（门禁 ⑫ 的**真实素材层**集成测试）读不到 → 只能抄一份 → 必然漂移。
//   → 现在它是独立模块 `scripts/gate-thresholds.mjs`（**规格出处 = 计划 §4.7**）。
import { VISUAL_THRESHOLDS } from './gate-thresholds.mjs';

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
 * CI 门禁登记表（`实施方案.md` §9.2.2 的 CI 门禁 ① ~ ⑤ + `后台工具实施计划.md` §12.1 的门禁清单）。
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
    title: 'fixture 视觉回归（覆盖轴表的渲染截图与基线比对）',
    state: '常开',
    steps: ['gate-visual-regression'],
    note:
      'T10 起**常开**：4 个 fixture + 渲染器 + 视觉基线都已入库 → 每次提交前真的比对。' +
      '⚠️ **阈值**：差异像素占比 < 0.5%、平均色差 < 0.1%（**唯一出处 = `scripts/gate-thresholds.mjs`**；' +
      '规格出处 = 计划 §4.7）。⚠️ **覆盖轴**：fixture × 关键帧 × 形态 × 机位 × deviceTier × 视口 × 层开关' +
      '（**基线只收非镜像图**；镜像由门禁 ⑪ 单独守）；逐条见计划 §4.7 的覆盖轴表。' +
      '⚠️ **浏览器**：本机 Edge（`channel: msedge` 等价物 = `executablePath`）+ **软件渲染**' +
      '（`--use-angle=swiftshader --enable-unsafe-swiftshader --disable-gpu` 等，' +
      '**生成与比对必须同一套参数**，否则像素不一致 → 基线永远红）。' +
      '⚠️ **删掉 `__snapshots__/` 必须判红**（不得退回 skip）；' +
      '⚠️ **依赖分支（第三十八轮 · 审计 AK2 · P2）**：' +
      '**真·环境缺依赖**（未装 playwright-core / 工具入口不在）→ **显式 skip 并打印原因**；' +
      '**浏览器不可用**（Edge 不在候选路径上 / 启动失败）→ **判红**（基线已入库却无比对 = AF2 的自相矛盾状态）；' +
      '**Edge 路径的唯一出处** = `tool-web/scripts/visual/paths.ts`（候选路径列表 + 环境变量覆盖）。',
  },
  {
    no: '②',
    id: 'cross-host-parity',
    title: '跨宿主 parity（工具页 vs 产品页，同 fixture 截图比对）',
    state: '常开',
    steps: ['gate-parity'],
    note:
      '阶段 ⑨ 产品端落地后**转常开**：工具端渲染页与产品端页面用**同一 fixture、同一帧、同一组参数**' +
      '出的画**逐像素比对**（阈值读 `scripts/gate-thresholds.mjs` 唯一一份）+ **反例用例**' +
      '（把一端镜像 → 必须明显不同 → 证明比对有牙）。',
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
    title: '镜像守门 ① 假人偶版（颜色证据 + 几何证据）',
    state: '常开',
    steps: ['gate-mirror-guard-fake'],
    note:
      'T10 起**常开**：断言对象是「**渲染画面**（PNG 像素）」，不是渲染计划（审计 AB6 · P3）。' +
      '⚠️ **双证据**：颜色（解剖学左的红重心 x_mirror ≈ width − x_normal，且红色像素总量相等）' +
      '+ 几何（镜像图与「非镜像图水平翻转」的**非颜色结构**一致 → 确实翻转了）。' +
      '⚠️ **几何证据必须非空洞**：门禁**自证**被测画面左右不对称（侧视机位）→ 否则「翻转前后一样」是恒真断言。' +
      '⚠️ **视觉回归替代不了它**：左右不用解剖学配色时，水平翻转后的画面与原画面逐像素相同 → 基线照样是绿的。',
  },
  {
    no: '⑫',
    id: 'mirror-guard-real',
    title: '镜像守门 ② 叠加比对版（源与渲染帧的左右结构对照，不允许水平翻转）',
    state: '常开',
    steps: ['gate-mirror-guard-real'],
    note:
      'T18-B2 起**常开**：**层 1**（默认）= ① 判据自检（合成图对 → 判据必须给出相反结论）' +
      '+ ② 端到端接线自检（**组好的包**（`pipeline.assemble` 的产物）→ **共享渲染器**（`@material/player`）' +
      '出画 → 与**参照栅格**（来自关节数据，**不是**渲染画面）比对 → 再把渲染帧**水平翻转** → 判据**必须**改判「镜像」）。' +
      '⚠️ **层 1 证明的是「这套机制有牙」，不是「手性已被真实视频验证过」**。' +
      '⚠️ **层 2（真实素材层）**：真片抽帧 + 真推理 + 共享层渲染 + 叠加比对 → 需要**真实源视频** + ' +
      '**MediaPipe 权重** → 默认**不跑**（集成测试需显式设置 `DANCETOOL_RUN_MIRROR_GUARD_TESTS=1`；' +
      '跳过时**打印原因**）。⚠️ **⑥-c（俯视队形图叠加）依赖 `drawFormation`（T25 未实现）→ 未就位**。',
  },
  {
    no: '⑬',
    id: 'shared-layer-redlines',
    title:
      '共享层红线 grep（fetch / localStorage / Math.random / performance.now / Date.now / 硬编码色值 / 硬编码线宽 / 宿主判定）' +
      ' + 工具端 UI 的「时钟 / 累加」禁令（扫描范围 = tool-web/src · 依据段 = AGENTS.md §9）',
    state: '常开',
    steps: ['gate-redlines'],
    note:
      '必须**先剥注释再匹配**，否则会误报共享层自己的红线注释（审计 J4）—— 复用 stripCommentsAndStrings().' +
      '⚠️ **色值 / 线宽的扫描范围 = 共享层全量**（core + player + tool；审计 AD4 · P2 ——' +
      '调色板搬进 core 之后，只扫 player 会让红线的**唯一数据源**失去守门）；' +
      '豁免走**显式登记表**（默认不豁免；豁免范围限定到声明块内，登记在 scripts/check.mjs 的 COLOR_EXEMPTIONS）。' +
      '⚠️ **宿主判定禁令**（审计 **BM9 · P2** —— `AGENTS.md` §4「判断当前是工具端还是产品端」' +
      '此前**无守门**）：三类形态（宿主标志位 / 宿主环境 / 标识符层面的判定 / 宿主取值分支）' +
      '+ 工具端专属分支（JointHandle 之类）；**读宿主的通道三个子路径都不许有**，' +
      '**工具端专属分支只在 core / player 判**（`@material/tool` 本身就是工具端专用代码 → 那儿合法）；' +
      '**自带反例用例**（含负控制）→ 判据被改弱当场红。' +
      '⚠️ **工具端 UI 的扫描范围 = `tool-web/src`**（宿主侧 · **只扫「时钟」与「累加」两族** —— ' +
      '`tool-web` **本身就是宿主** → `fetch` / 持久化 / 写死色值 / 宿主判定那几族**对它合法**）；' +
      '**依据段 = `AGENTS.md` §9「常见陷阱 Checklist → 渲染」的前两条**（动画状态由 `t` 推导 · 时钟由宿主注入）' +
      '→ **红线文本零改动**（`AGENTS.md` 受保护）→ 扩的是**门禁登记**；' +
      '豁免走**登记制**（`HOST_UI_EXEMPTIONS` · 缺字段 / 空理由 / 找不到标记 → 判红）；' +
      '**自带反例用例**（含负控制）→ 判据被改弱当场红（审计 §0.84 前置清单第 1 条 · P2）。',
  },
  {
    no: '⑭',
    id: 'shared-layer-import-boundary',
    title: '共享层导入边界（player / 产品端的运行期依赖白名单；朝向原语必须有无 ajv 的家）',
    state: '常开',
    steps: ['gate-import-boundary'],
    note:
      '审计 X6 / Y2 / **AF1 · P2**：X6 拆出了「无 ajv 的子路径」，但**产品端读包仍要 import core** → ajv 照样进移动端；' +
      '本门禁静态核对四件事：① core/model 的**可达模块集**不含 ajv / schema JSON（**跨子路径追** —— 审计 Z3）；' +
      '② player / 产品端的**运行期依赖 ⊆ 白名单**（{three} + @material/material/core/model；' +
      '**相对路径也走可达图** → 工具端代码进不来）；' +
      '③ 朝向原语（T06）**不得只**住在带 ajv 的入口上；' +
      '④ **反例用例自带**（塞工具端 import / 塞第三方包 → 必须判红）。',
  },
  {
    no: '⑯',
    id: 'shared-layer-dependencies',
    title: '共享层运行期依赖清单（package.json 的 dependencies ⊆ 登记集合）',
    state: '常开',
    steps: ['gate-dependencies'],
    note:
      '审计 **AF1 · P2**：此前**没有任何门禁读 `dependencies`**（⑮ 只读 `exports`）→' +
      '「共享层只允许依赖 three + @material/core」这条红线在门禁层**没有牙**。' +
      '本门禁核对：① 共享层包的 `dependencies` ⊆ 登记集合 {three, ajv, ajv-formats}（AGENTS.md §4 的白名单口径）；' +
      '⚠️ **可达图覆盖三个子路径**（审计 **BM2**）：`src/tool` 也进可达图 → 它 import 的第三方包**同样被守**。' +
      '② 共享层源码里**实际 import 的**外部包 ⊆ 已声明的 `dependencies`（漏声明 → 运行时才炸）。',
  },
  {
    no: '⑳',
    id: 'doc-section-numbers',
    title: '审计报告段号占用自检（AUDIT.md 的编号不许重名）',
    state: '常开',
    steps: ['gate-audit-section-numbers'],
    note:
      '审计 **BM5 · P3**：段号是**人工分配**的 → 两轮审计撞号 → 读者按编号找结论会**找到错的那一条**（**不报错**）。' +
      '本门禁**实读** `AUDIT.md` 的**二级标题** → 按**完整标识**分组核对（`0.70` 与 `0.70.1` **不算撞号**）。',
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
 * 门禁清单的**期望值**（与 `后台工具实施计划.md` §12.1 的清单**逐条对应**）。
 *
 * ⚠️ 它是**硬编码**的：门禁登记表少一道 / 多一道 → 完整性自检失败。
 *    目的只有一个 —— **门禁不得被删掉**（审计 H3 / H16）。
 *    真要增删门禁，必须**同时**改这里与计划 §12.1（并写明理由）。
 * ⚠️ **这里不写「几道」**（审计 AF3）：道数由本数组的长度决定，写死必然再旧一次。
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
  'shared-layer-dependencies',
  'doc-section-numbers',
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
 * 共享层的**子路径**（core + player）—— **依赖门禁**的可达图入口用它。
 *
 * ⚠️ **它不是「红线扫描范围」**：红线扫描的范围见 `API_SCAN_DIRS` / `COLOR_SCAN_DIRS`
 *    （**共享层全量** · 含 `src/tool` · 审计 BM2）。
 */
const SHARED_LAYER_DIRS = ['packages/material/src/core', 'packages/material/src/player'];

/**
 * **API 禁止项**的扫描范围 = **共享层全量**（core + player + **tool**）—— 审计 **BM2** · P2。
 *
 * ⚠️ **为什么必须含 `src/tool`**：`AGENTS.md` §4 的标题就是「共享层禁止事项
 *    （`@material/core` / `@material/player` / **`@material/tool`**）」→ **清单的适用范围 = 三个子路径**；
 *    `fetch` / `localStorage` / `Math.random` / `performance.now` / 读时钟这一组
 *    **对 tool 同样成立**（工具端 UI 的颜色与数据**都由宿主注入**）。
 * → 门禁 ⑬ 的**两组扫描**（API 禁止项 + 色值 / 线宽）现在**范围一致**。
 */
const API_SCAN_DIRS = [...SHARED_LAYER_DIRS, 'packages/material/src/tool'];

/**
 * 共享层的**工具端子路径**（`@material/tool`）—— 「工具端专属」规则的**适用范围**判定用。
 */
const TOOL_SUBDIR = 'packages/material/src/tool/';

/**
 * 共享层禁止项（`AGENTS.md` §4 的清单；计划 §12.1 第 13 条的落地）。
 *
 * ⚠️ 每条都**先剥注释与字符串**再匹配 —— 否则共享层自己的红线注释会被当成违规
 *    （审计 J4：naive grep 必然在红线注释上误报）。
 *
 * ⚠️ **`scope`（审计 `**BM9` · P2 · 2026-12-28**）** —— 「共享层按宿主分叉」与
 *    「`@material/tool` 自身的工具端专用代码」**不是一回事** → 规则分**两档**：
 *   · `'all'`（缺省）—— **三个子路径都适用**（core + player + tool）；
 *   · `'shared-only'` —— **只对 core / player 适用**；`src/tool` **不适用**
 *     （`@material/tool` **本身就是工具端专用代码** → 它里面出现工具端专属分支**合法**）。
 *   → 判据的落点：**共享层不许「按宿主分叉」**（core / player 里不许有）；
 *     而**读宿主的通道**（宿主标志位 / 宿主环境）**三个子路径都不许有**
 *     （连 `src/tool` 也不许问「我是不是工具端」—— 它**就是**工具端）。
 *
 * ⚠️ **`mode`（审计 `**BM9`**）** —— 判据里带**字符串字面量**的规则（宿主取值分支）
 *    必须在**保留字符串**的模式下扫（`mode: 'strings'`）；其余规则在**剥掉字符串**的
 *    模式下扫（写在字符串里的 `'fetch'` 是**数据**，不是调用）。
 *
 * ⚠️ **`group: 'host'`** = 属「宿主判定」这一族 → 可被 `SHARED_LAYER_HOST_EXEMPTIONS` 豁免。
 */
const SHARED_LAYER_FORBIDDEN = [
  // ⚠️ **属性访问形态同族**（审计 **BP1 · P2**）：`globalThis.fetch` / `globalThis['fetch']`
  //   —— 共享层**连引用**都不许有（数据由宿主注入）→ 归一后 `.fetch` 一律判红。
  { re: /(?:\bfetch\s*\(|\.\s*fetch\b)/, label: 'fetch(...)', rule: '数据由宿主注入' },
  { re: /\bXMLHttpRequest\b/, label: 'XMLHttpRequest', rule: '禁止 XHR' },
  { re: /\bWebSocket\b/, label: 'WebSocket', rule: '禁止 WebSocket' },
  { re: /\blocalStorage\b/, label: 'localStorage', rule: '禁止任何持久化' },
  { re: /\bsessionStorage\b/, label: 'sessionStorage', rule: '禁止任何持久化' },
  { re: /\bindexedDB\b/, label: 'indexedDB', rule: '禁止任何持久化' },
  { re: /\bdocument\s*\.\s*cookie\b/, label: 'document.cookie', rule: '禁止 Cookie' },
  { re: /\bMath\s*\.\s*random\b/, label: 'Math.random()', rule: '禁止 Math.random()' },
  { re: /\bperformance\s*\.\s*now\b/, label: 'performance.now()', rule: '时钟由宿主注入' },
  { re: /\bDate\s*\.\s*now\b/, label: 'Date.now()', rule: '禁止读系统时间' },
  // ⚠️ **构造器下标形态同族**（审计 **BP1 · P2**）：`new globalThis['Date']()`
  //   —— 与 `new Date()` 同族 → 归一后 `new globalThis.Date()` 一律判红。
  {
    re: /\bnew\s+(?:[A-Za-z_$][\w$]*\s*\.\s*)*Date\s*\(\s*\)/,
    label: 'new Date()（无参）',
    rule: '禁止读系统时间',
  },

  // —— 「判断当前是工具端还是产品端」（审计 **BM9 · P2**）——
  {
    re: /\b__[A-Z0-9_]*(?:TOOL|PRODUCT|HOST|EDITOR|PLAYER|WEB)[A-Z0-9_]*\b/,
    label: '宿主标志位（__IS_TOOL__ / __IS_PRODUCT__ 之类）',
    rule: '共享层不许判断当前是工具端还是产品端（AGENTS.md §4 / R10）',
    group: 'host',
  },
  {
    re: /\b(?:HOST|RUNTIME|APP|IMPL|ENV)_(?:KIND|TYPE|MODE)\w*/,
    label: '宿主种类标志位（HOST_KIND / RUNTIME_MODE 之类）',
    rule: '共享层不许判断当前是工具端还是产品端（AGENTS.md §4 / R10）',
    group: 'host',
  },
  {
    re: /\bimport\s*\.\s*meta\s*\.\s*env\b/,
    label: 'import.meta.env（构建期宿主环境）',
    rule: '共享层不许读宿主环境（构建期分叉 = 静默分叉）',
    group: 'host',
  },
  {
    re: /\bprocess\s*\.\s*env\b/,
    label: 'process.env（宿主环境变量）',
    rule: '共享层不许读宿主环境（构建期分叉 = 静默分叉）',
    group: 'host',
  },
  {
    re: /\b(?:is|has)(?:Tool|Product)(?:Host|Mode)?\b/,
    label: '宿主判定标识符（isTool / isProduct 之类）',
    rule: '共享层不许判断当前是工具端还是产品端（AGENTS.md §4 / R10）',
    scope: 'shared-only',
    group: 'host',
  },
  {
    re: /\b(?:host|runtime|impl)(?:Kind|Type|Mode)\b/,
    label: '宿主种类标识符（hostKind / runtimeKind 之类）',
    rule: '共享层不许判断当前是工具端还是产品端（AGENTS.md §4 / R10）',
    scope: 'shared-only',
    group: 'host',
  },
  {
    re: /\b(?:joint|marker)handle\w*/i,
    label: '工具端专属 handle（JointHandle / MarkerHandle 之类）',
    rule: '只有工具端才用的分支一律放 @material/tool（AGENTS.md §4）',
    scope: 'shared-only',
    group: 'host',
  },
  {
    re: /\btoolOnly\w*/i,
    label: '工具端专属分支标记（toolOnly 之类）',
    rule: '只有工具端才用的分支一律放 @material/tool（AGENTS.md §4）',
    scope: 'shared-only',
    group: 'host',
  },
  {
    re: /\b(?:host|env|runtime|impl|app|target|origin|surface|channel)\w*\s*(?:===|!==|==|!=)\s*['"](?:tool|product|editor|web|player)['"]/i,
    label: '宿主取值分支（host === "tool" 之类）',
    rule: '共享层不许按宿主取值走不同路径（AGENTS.md §4 / R10）',
    scope: 'shared-only',
    mode: 'strings',
    group: 'host',
  },
  // ⚠️ **反向形态的边界写法**（审计 §0.89.8 登记的漏报 · 本棒整改）：
  //   原判据写成 \b['"]… —— **\b 紧贴引号时要求「前一个字符是词字符」**
  //   （引号本身不是词字符 → \b 只在「标识符紧挨引号」时成立）
  //   → 「const s = 'tool' === host;」（引号前是空格）**命中不到** → **反向形态整族漏报**。
  //   → 改成**否定后顾** (?<![\w$])（语义 = 「前一个字符不是词字符」）→ 正反两族同口径。
  //   → 末尾额外允许**点号属性前缀**（(?:\w+\.)*）：下标形态归一后是 flags.env
  //   → 与正向形态 flags.env === 'tool' 对称（同族不许只堵一半）。
  {
    re: /(?<![\w$])['"](?:tool|product|editor|web|player)['"]\s*(?:===|!==|==|!=)\s*(?:\w+\.)*\b(?:host|env|runtime|impl|app|target|origin|surface|channel)\w*/i,
    label: '宿主取值分支（"tool" === host 之类）',
    rule: '共享层不许按宿主取值走不同路径（AGENTS.md §4 / R10）',
    scope: 'shared-only',
    mode: 'strings',
    group: 'host',
  },
];

/**
 * 判断某条禁止项规则**是否适用于**这个文件。
 *
 * ⚠️ **口径**（审计 **BM9 · P2 · 2026-12-28**）：
 *   · `scope: 'all'`（缺省）—— **三个子路径都适用**（含 `src/tool`）：
 *     「读宿主的通道」（宿主标志位 / 宿主环境）在**任何一个**共享层子路径里都不许有
 *     —— 连 `src/tool` 也不许问「我是不是工具端」（它**就是**工具端）；
 *   · `scope: 'shared-only'` —— **只对 core / player 适用**：
 *     `@material/tool` **本身就是工具端专用代码** → 它里面出现「工具端专属分支 /
 *     工具端专属 handle / 宿主判定标识符」**合法**（那不是「共享层按宿主分叉」）。
 *
 * @param {{ scope?: string }} rule 规则
 * @param {string} file 相对仓库根的文件路径
 * @returns {boolean} 是否适用
 */
function ruleAppliesToFile(rule, file) {
  if (rule.scope === 'shared-only') return !file.startsWith(TOOL_SUBDIR);
  return true;
}

/**
 * 源码的**词法类别**（逐字符一个）—— 通用归一只许作用于代码区（审计 **BQ1 · P2**）。
 */
const SRC_CODE = 0; // 代码
const SRC_STRING = 1; // 单 / 双引号字符串字面量
const SRC_TEMPLATE = 2; // 模板字面量
const SRC_REGEX = 3; // 正则字面量
const SRC_COMMENT = 4; // 行 / 块注释

/** 字符串键下标的形态（`['name']` / `["name"]`，键名为标识符）。 */
const BRACKET_ACCESS_RE = /\[\s*(['"])([A-Za-z_$][\w$]*)\1\s*\]/g;

/**
 * 把**字符串键下标**归一成**点号写法**（`obj['name']` → `obj.name`）。
 *
 * ⚠️ **为什么要有它**（审计 **BO2 · P3**）：下标写法里的 `'name'` **是字符串字面量**
 *   → 「先剥注释与字符串再匹配」时**被抹掉** → `state['position'] += 1` 与
 *   `state.position += 1` **同族却判红口径不同**（**漏报** · 且**不报错**）。
 *   → 归一后交给**同一族判据** → **一处口径**。
 * ⚠️ **通用，不是只填时钟那一个洞**：任何**字符串字面量键**的下标访问都归一
 *   （`['position']` / `['rotation']` / `['frameIndex']` / `['now']` …）
 *   → 判据不再**按写法分叉**。
 * ⚠️ **共享层与工具端 UI 用的是同一条归一**（审计 **BP1 · P2** · 2026-12-29 **订正**）：
 *   先前这里写着「**共享层不许用这个归一**」（理由：共享层的规则含**裸标识符**形态
 *   （`\blocalStorage\b` / `\bMath\s*\.\s*random\b` …）→ 归一把 `obj['localStorage']`
 *   变成 `obj.localStorage` → **撞上规则** → **假红**）——
 *   ⚠️ **该理由与事实相反**：归一后的 `.localStorage` 里 `localStorage` **依然是裸标识符**
 *   → 规则**照样命中** → 那不是**假红**，而是**本该判红的下标形态终于被抓住**；
 *   且现有 **27 个共享层文件**实测**零假红**（审计方与实施方各自实测 · 见 `AUDIT.md` §0.87.3.3）。
 *   → 两族（共享层 / 工具端 UI）**同一条归一**、**同一族判据**。
 * ⚠️ **行结构不变**（归一只换字符、不动换行）→ 报出的行号仍准。
 *
 * ⚠️ **只作用于代码区**（审计 **BQ1 · P2** · 2026-12-29）：归一若跑在「剥字符串」之前
 *   且**不辨词法** → 它会**改写字符串字面量的内部**
 *   （`"obj['host'] === 'tool'"` → `"obj.host === 'tool'"`）
 *   → `mode: 'strings'` 的宿主取值分支判据**对一行纯数据字符串判红**（假红 · **不报错**）。
 * → 这里先做**词法扫描**（与 `stripCommentsAndStrings()` 同一份判定）→ **只改写代码区**的
 *   下标访问；**字符串字面量内部原样保留**。
 *
 * @param {string} source 源码原文
 * @returns {{ text: string, kinds: number[] }} 归一后的源码 + **逐字符的词法类别**
 *   （`kinds` 与 `text` **逐位对齐**；归一合成的 `.name` 片段标为 `SRC_CODE`）
 */
function normalizeBracketAccess(source) {
  const kinds = new Uint8Array(source.length);
  stripCommentsAndStrings(source, { collectKinds: kinds });
  const outKinds = [];
  let out = '';
  /** 原样拷贝一段源码（词法类别逐字符跟随）。 */
  const copySource = (from, to) => {
    if (to <= from) return;
    out += source.slice(from, to);
    for (let k = from; k < to; k++) outKinds.push(kinds[k]);
  };
  /** 追加一段合成文本（词法类别 = 代码）。 */
  const pushCode = (text) => {
    out += text;
    for (let k = 0; k < text.length; k++) outKinds.push(SRC_CODE);
  };
  let last = 0;
  BRACKET_ACCESS_RE.lastIndex = 0;
  let match;
  while ((match = BRACKET_ACCESS_RE.exec(source)) !== null) {
    const start = match.index;
    const end = start + match[0].length;
    // ⚠️ **只有代码区才归一** —— 字符串字面量 / 模板 / 正则 / 注释里的下标写法**原样保留**。
    if (kinds[start] === SRC_CODE) {
      copySource(last, start);
      pushCode('.' + match[2]);
      last = end;
    }
    if (match[0].length === 0) BRACKET_ACCESS_RE.lastIndex = end + 1;
  }
  copySource(last, source.length);
  return { text: out, kinds: outKinds };
}

/**
 * 造出「**保留字符串字面量**」的扫描文本（宿主取值分支那一族需要看得见 `'tool'` 这个字面量）。
 *
 * ⚠️ **与原文逐位对齐**（注释 / 正则位置填空格、换行保留）→ 命中位置可直接回查**词法类别**。
 *
 * @param {string} text 归一后的源码
 * @param {number[]} kinds 逐字符的词法类别（与 text 对齐）
 * @returns {string} 保留字符串 / 模板的文本
 */
function buildStringsText(text, kinds) {
  let out = '';
  for (let i = 0; i < text.length; i++) {
    const kind = kinds[i];
    const ch = text[i];
    if (kind === SRC_COMMENT || kind === SRC_REGEX) {
      out += ch === '\n' ? '\n' : ' ';
      continue;
    }
    out += ch;
  }
  return out;
}

/**
 * 判断一段区间是否**整段落在字符串 / 模板里**（= **纯数据**，不是代码）。
 *
 * ⚠️ **为什么需要它**（审计 **BQ1 · P2**）：`mode: 'strings'` 的判据要**看得见**字符串字面量
 *   （`'tool'` 是判据的一部分）→ 但**纯数据字符串**里的同形文本**必须放行**
 *   （`const doc = "host === 'tool'";` 是**数据**，不是宿主分支）。
 * → 命中若**整段**在字符串 / 模板里 → 放行；只要**有一段是代码** → 判红。
 *
 * @param {number[]} kinds 逐字符的词法类别
 * @param {number} start 区间起点（含）
 * @param {number} end 区间终点（不含）
 * @returns {boolean} 是否整段都是数据
 */
function isDataOnlyRegion(kinds, start, end) {
  if (end <= start) return false;
  for (let i = start; i < end; i++) {
    const kind = kinds[i];
    if (kind !== SRC_STRING && kind !== SRC_TEMPLATE) return false;
  }
  return true;
}

/**
 * 在一段源码里找**共享层禁止项**的命中。
 *
 * ⚠️ **判据不能绑死在磁盘文件上**（审计 **AF1 · P2** 的同款要求）→ 反例用例
 *    可以直接喂**合成源码**（不落盘）→ 规则被改弱时门禁当场变红。
 *
 * @param {string} raw 源码原文
 * @param {string} file 相对仓库根的文件路径（判定规则的适用范围）
 * @param {{ startLine?: number, wholeText?: boolean }} [options]
 *   `startLine` = 源码第一行的**绝对行号**（1 起）· `wholeText` = **整段匹配**（模板插值沿用）
 * @returns {{ line: number, label: string, rule: string, group?: string }[]} 命中
 */
function findForbiddenHits(raw, file, options = {}) {
  const startLine = options.startLine ?? 1;
  const wholeText = options.wholeText === true;
  // ⚠️ **归一只作用于代码区**（审计 **BQ1 · P2**）→ 归一后**逐字符**的词法类别仍与文本对齐。
  const normalized = normalizeBracketAccess(raw);
  // mode:'code' —— **剥掉**字符串 / 模板 / 正则 / 注释（写在字符串里的 API 名是**数据**，不是调用）。
  const code = stripCommentsAndStrings(normalized.text);
  // mode:'strings' —— **保留**字符串字面量（宿主取值分支的判据需要看得见 `'tool'` 这个字面量）
  //   → 但**纯数据字符串**里的同形文本**必须放行**（审计 **BQ1 · P2**）→ 命中整段落在字符串里 → 不算命中。
  const stringsText = buildStringsText(normalized.text, normalized.kinds);
  const hits = [];
  for (const rule of SHARED_LAYER_FORBIDDEN) {
    if (!ruleAppliesToFile(rule, file)) continue;
    if (rule.mode === 'strings') {
      const flags = rule.re.flags.includes('g') ? rule.re.flags : rule.re.flags + 'g';
      const re = new RegExp(rule.re.source, flags);
      let match;
      while ((match = re.exec(stringsText)) !== null) {
        const absStart = match.index;
        // ⚠️ **纯数据字符串放行**（审计 **BQ1 · P2**）—— 只有「整段都在字符串 / 模板里」才算数据。
        if (isDataOnlyRegion(normalized.kinds, absStart, absStart + match[0].length)) continue;
        hits.push({
          line: startLine + lineNumberAt(stringsText, absStart) - 1,
          label: rule.label,
          rule: rule.rule,
          group: rule.group,
        });
        if (match[0].length === 0) re.lastIndex += 1;
      }
      continue;
    }
    if (wholeText) {
      // 模板插值沿用**整段匹配**（历史口径）：命中行号 = 源码第一行。
      if (rule.re.test(code)) {
        hits.push({ line: startLine, label: rule.label, rule: rule.rule, group: rule.group });
      }
      continue;
    }
    const lines = code.split(/\r?\n/);
    lines.forEach((line, index) => {
      if (!rule.re.test(line)) return;
      hits.push({
        line: startLine + index,
        label: rule.label,
        rule: rule.rule,
        group: rule.group,
      });
    });
  }
  return hits;
}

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
 * ⚠️ **与 API 禁止项的扫描范围一致**（审计 **BM2** · P2 · 2026-12-28）：
 *   原先那句「`fetch` / `localStorage` 那组只扫 core + player」**与 `AGENTS.md` §4 不符**
 *   —— §4 的标题与清单都覆盖 `@material/tool` → **两组扫描现在范围相同**。
 */
const COLOR_SCAN_DIRS = API_SCAN_DIRS;

/**
 * **硬编码色值 / 线宽的显式豁免登记表**（审计 AD4 · P2 · 落点方案 1「共享层全量 + 登记制豁免」）。
 *
 * ⚠️ **默认不豁免**：没有登记在这个表里的文件，**一律**按红线判红。
 *   每条豁免必须写清**四件事**（缺一条 → **登记表不合法 → 门禁 ⑬ 判红**；审计 **AE1 / AE3**）：
 *   · `file` —— **哪个文件**；
 *   · `reason` —— **为什么**（登记在案，可被审计复验；**不得为空**）；
 *   · `scopeStart` —— **豁免范围的起点标记**（**必须独占一行**的注释）；
 *   · `scopeEnd` —— **豁免范围的终点标记**（**必须独占一行**的注释）。
 *
 * ⚠️ **范围必须「明写」**（审计 **AE2 · P2**）：旧实现靠「声明块之后第一行 `};`」**猜**终点 →
 *   收尾写法一变（`} as const;` / `} satisfies X;`）→ 找不到收尾 → **整文件豁免**，门禁照样全绿；
 *   一行注释里提到 marker → 起点**向前扩大**。→ 现在起止**由登记表明写**，
 *   标记行**必须独占一行**（散文里提到它不算），且**找不到标记 = 判红**（fail-closed，不得退化成文件末尾）。
 */
const COLOR_EXEMPTIONS = [
  {
    file: 'packages/material/src/core/presentation.ts',
    reason:
      '**主题调色板的定义处** —— R8 禁的是「把渲染参数写进素材包」，不是「主题没有具体颜色」；' +
      '颜色只此一份（渲染器与导出流程共用同一份），豁免范围限定在 THEME_COLORS 声明块内。',
    scopeStart: '// >>> THEME_COLORS',
    scopeEnd: '// <<< THEME_COLORS',
  },
];

/**
 * **「宿主判定」类禁止项的显式豁免登记表**（审计 **BM9 · P2 · 2026-12-28**）。
 *
 * ⚠️ **为什么要有它**：红线不是「绝对不许写某段代码」，而是「**不许出现某种行为**」。
 *    共享层若真的需要**宿主注入的能力**（而不是**判断宿主**），正确写法是**依赖注入**
 *    （宿主把能力传进来）—— 那**不触发**本表任何规则；万一出现**确实无法表达**的例外，
 *    就**登记在案**（带理由 + 起止标记），而不是把禁令改成「不许有」。
 * ⚠️ **默认不豁免**：没登记在这个表里的文件**一律**判红。
 * ⚠️ **字段口径与 `COLOR_EXEMPTIONS` 同款**：`file` / `reason` / `scopeStart` / `scopeEnd`
 *    —— 缺字段 / 空理由 / 找不到标记 → **门禁 ⑬ 判红**（fail-closed）。
 *
 * 📌 **当前为空**（共享层里**没有**任何宿主判定代码 —— 这是 2026-12-28 的实测事实，
 *    不是「还没来得及写」）。
 */
const SHARED_LAYER_HOST_EXEMPTIONS = [];

/* -------------------------------------------------------------------------- */
/* 工具端 UI（宿主侧）的「时钟 / 累加」禁令                                     */
/* -------------------------------------------------------------------------- */

/**
 * **工具端 UI 的扫描范围** = `tool-web/src`（**宿主侧** · 工具前端）。
 *
 * ⚠️ **依据段 = `AGENTS.md` §9「常见陷阱 Checklist → 渲染」的前两条**：
 *   · 「动画状态全部由 `t` 推导，没有 `position += velocity` 这类累加」；
 *   · 「没有读 `performance.now()` 参与动画；**时钟由宿主注入**」。
 *
 * ⚠️ **为什么只扩这两族**：`tool-web` **本身就是宿主** → `fetch` / 持久化 / 写死色值 /
 *   「判断当前是工具端还是产品端」这几族**对它合法**（`src/api/client.ts` 的 `fetch`、
 *   `src/app/app.css` 的色值都是正常的）→ **不许**把共享层那几族搬过来。
 *
 * ⚠️ **红线文本零改动**：`AGENTS.md` §4 的清单**不扩**（受保护路径）→ 扩的是**门禁登记**
 *   （本节 + `GATE_REGISTRY` 里 `shared-layer-redlines` 那条的 `title` / `note`）。
 */
const HOST_UI_SCAN_DIRS = ['tool-web/src'];

/**
 * **累加式状态推进**的**判据口径**（**一句话**）：
 * 「**对动画状态槽位的累积推进**」= `+=` / `-=` / `*=` 的**左端（累加目标）带着状态名**，
 * **或**「同一个标识符自己累加自己」（`x = x + v`）。
 *
 * ⚠️ **判据分两档 + 一条形态判据**（**可解释 · 可复述** —— 写进计划 §12.1 第 ⑬ 条）：
 * · **强状态名**（`position` / `rotation` / `heading` / `yaw` / `currentTime` / `playhead` / `frameIndex`）
 *   —— 累加目标**按【词边界】切词段**后，**强状态名的词段序列**是**标识符词段序列**的
 *   **连续子序列** → **判红**；
 *   （**词边界 · 不是子串** —— 审计 **BO1 · P3**：原先的**子串**口径让
 *   `composition` / `positioning` / `yawning` / `reposition` 这些**普通单词**误报；
 *   现在 `positionRef`（词段 `position` + `ref`）/ `currentTimeMs`（`current` + `time` + `ms`）
 *   / `state.position.x` **仍然全中**。）
 * · **弱状态名**（`pos` / `angle`）—— **只在成员属性位**（`state.angle` / `obj.pos`）判红；
 *   **裸标识符形态放行**（`pos += 1` 纯循环计数器 · `angle += v` 纯求和 → 帧内局部量，
 *   **不是**跨帧保留的状态槽位 → 判红就是**假红**）。
 * · **自赋值形态**（审计 **BO3 · P3**）—— `x = x + v` / `state.position = state.position + 1`
 *   —— **左端与右端是同一条链** → **判红**（**不看名字**）。
 *   ⚠️ **口径差异（如实登记）**：`A += B` **看名字**（循环计数器 / 求和是惯用写法 → 放行），
 *     `A = A ± B` **不看名字**（这种写法在本仓**零合法用法** → 是「把累加写成赋值」的伪装形态）。
 *
 * 📌 **判红 / 放行对照**：
 * · **判红**：`position += v` · `state.position.x += 1` · `positionRef.current += v` ·
 *   `position`⏎`+= v`（跨行）· `state.angle += v` · `mesh.rotation.y += 0.1` ·
 *   `state['position'] += 1`（**字符串键下标** · 审计 BO2）· `x = x + v`（**自赋值** · 审计 BO3）；
 * · **放行**：`pos += 1`（纯循环计数器）· `angle += v`（纯求和）· `x += 1`（普通计数器）·
 *   `sum += value`（普通求和）· `composition += 1` / `positioning += 1` / `yawning += 1`
 *   （**普通单词** · 词边界口径 · 审计 BO1）。
 */
const HOST_UI_STRONG_STATE_NAMES = [
  'position',
  'rotation',
  'heading',
  'yaw',
  'currentTime',
  'playhead',
  'frameIndex',
];

/** **弱状态名**（裸标识符形态放行 —— 见上方口径说明）。 */
const HOST_UI_WEAK_STATE_NAMES = ['pos', 'angle'];

/**
 * **强状态名**的**词段序列**（预切 —— 判红时只做「连续子序列」比对）。
 *
 * ⚠️ 切词段的规则见 `splitIdentifierWords()`（camelCase / snake_case / 缩写 / 数字边界）。
 */
const HOST_UI_STRONG_STATE_WORDS = HOST_UI_STRONG_STATE_NAMES.map((name) => ({
  name,
  words: splitIdentifierWords(name),
}));

/**
 * **弱状态名**的**词段序列**（预切 —— 只在成员属性位**整段相等**时判红）。
 */
const HOST_UI_WEAK_STATE_WORDS = HOST_UI_WEAK_STATE_NAMES.map((name) => ({
  name,
  words: splitIdentifierWords(name),
}));

/**
 * **工具端 UI 的禁止项**（只两族：**时钟** + **累加**）。
 *
 * ⚠️ **先剥注释与字符串再匹配**（复用 `stripCommentsAndStrings()`）—— 否则
 *   注释 / 字符串 / 模板里的 `performance.now()` 会**误报**（审计 J4 的同款要求）。
 * ⚠️ **`new Date()` 无参判红、有参放行**：无参 = **读当前时刻**（宿主自取时钟）；
 *   有参 = **解析给定时刻**（例如解析包里的 `created_at`）→ 合法。
 */
const HOST_UI_FORBIDDEN = [
  {
    // ⚠️ **下标写法同族**（审计 **BN3 · P3**）：`Date['now']()` 与 `Date.now()` 是**同一族**
    //   （宿主自取时钟）→ 判红口径必须**一样**（否则换个写法就绕过去了）。
    re: /\bperformance\s*(?:\.\s*now|\[\s*['"]now['"]\s*\])\s*\(/,
    label: 'performance.now()',
    rule: '宿主自取时钟（AGENTS.md §9 · 时钟由宿主注入）',
  },
  {
    re: /\bDate\s*(?:\.\s*now|\[\s*['"]now['"]\s*\])\s*\(/,
    label: 'Date.now()',
    rule: '宿主自取时钟（AGENTS.md §9 · 时钟由宿主注入）',
  },
  {
    re: /\bnew\s+Date\s*\(\s*\)/,
    label: 'new Date()（无参）',
    rule: '读当前时刻（AGENTS.md §9 · 时钟由宿主注入）',
  },
  {
    // 累加族 = **函数式判据**（不看名字清单的逐行正则）—— 见 findAccumulationHits()
    match: (code) => findAccumulationHits(code),
    label: '累加式状态推进',
    rule: '动画状态必须由 t 推导，不许累加（AGENTS.md §9 · 第一条 checklist）',
  },
];

/**
 * **工具端 UI 禁令的显式豁免登记表**（当前**为空**）。
 *
 * ⚠️ **字段口径与 `COLOR_EXEMPTIONS` / `SHARED_LAYER_HOST_EXEMPTIONS` 同款**：
 *   `file` / `reason` / `scopeStart` / `scopeEnd` —— 缺字段 / 空理由 / 找不到标记
 *   → **门禁 ⑬ 判红**（fail-closed，审计 AE1 / AE2 / AE3 的同款口径）。
 * 📌 **当前为空**：`tool-web/src/**` 里**没有**任何违反这两族的代码（这是实测事实，
 *   不是「还没来得及写」）。
 */
const HOST_UI_EXEMPTIONS = [];

/**
 * 把标识符切成**词段**（camelCase / snake_case / 缩写 / 数字边界）。
 *
 * ⚠️ **为什么切词段**（审计 **BO1 · P3**）：原先的判据是**子串**匹配
 *   （`lower.includes(name)`）→ `composition` / `positioning` / `yawning` / `reposition`
 *   这些**普通单词**恰好含 `position` → **假红**（审计实测 5 处误报 · **不报错**）。
 *   → 现在按**词边界**切：命中 = **强状态名的词段序列**是**标识符词段序列**的
 *     **连续子序列**（**顺序 + 连续**都要对得上）。
 *   ⚠️ **切法**：`positionRef` → `position` + `ref` · `currentTimeMs` → `current` + `time` + `ms`
 *   · `XMLParser` → `xml` + `parser` · `frame2Index` → `frame` + `2` + `index`。
 *
 * @param {string} identifier 标识符（可含 `_` / `$` / 数字等）
 * @returns {string[]} 词段（小写 · 顺序与出现顺序一致）
 */
function splitIdentifierWords(identifier) {
  const words = [];
  for (const part of identifier.split(/[^A-Za-z0-9]+/)) {
    if (part === '') continue;
    const chunks = part.match(/[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|[0-9]+/g) ?? [];
    for (const chunk of chunks) words.push(chunk.toLowerCase());
  }
  return words;
}

/**
 * 判断**词段序列**里是否**连续**含有某个词段序列（顺序也要对得上）。
 *
 * @param {string[]} words 标识符的词段序列
 * @param {string[]} needle 状态名的词段序列
 * @returns {boolean} 是否连续命中
 */
function containsWordSequence(words, needle) {
  if (needle.length === 0 || words.length < needle.length) return false;
  for (let start = 0; start + needle.length <= words.length; start += 1) {
    let matched = true;
    for (let offset = 0; offset < needle.length; offset += 1) {
      if (words[start + offset] !== needle[offset]) {
        matched = false;
        break;
      }
    }
    if (matched) return true;
  }
  return false;
}

/**
 * 在词段序列里找**强状态名**（词段序列**连续命中**）。
 *
 * @param {string[]} words 标识符链的词段序列
 * @returns {string | null} 命中的强状态名（没命中 = `null`）
 */
function findStrongStateName(words) {
  for (const entry of HOST_UI_STRONG_STATE_WORDS) {
    if (containsWordSequence(words, entry.words)) return entry.name;
  }
  return null;
}

/**
 * 在**成员表达式**里找**弱状态名**（段名**整段相等**才判红 · **含根段**）。
 *
 * ⚠️ **为什么弱名要更严**：弱名（`pos` / `angle`）是**常见短词** → 词段命中会误报
 *   （`obj.posX` / `obj.myPos`）→ 只认**整段相等**（与旧口径一致）。
 *
 * ⚠️ **根段参与判定**（审计 **BP2 · P2** · 2026-12-29 订正）：基线口径是
 *   「**成员表达式**（`parts.length >= 2`）里**任意一段**整段相等 → 判红」，
 *   **根段（`parts[0]`）也在内** → `pos.x += 1` / `angle.x += 1` **判红**。
 *   本批一度把遍历起点改成 `index = 1` → **根段不再参与** → 基线判红的写法变绿
 *   （**既有能力静默退化** · 且**不报错**）→ 现在**恢复**。
 *   ⚠️ **裸标识符仍放行**（审计 **BN2 · P3**）：`pos += 1` / `angle += v` 是
 *   **帧内局部量**（纯循环计数器 / 纯求和）→ **不是**跨帧保留的状态槽位 → 判红就是**假红**
 *   → 所以**只在成员表达式里**判（`parts.length < 2` → 直接放行）。
 *
 * @param {string[]} parts 标识符链的各段（已去空白）
 * @returns {string | null} 命中的弱状态名（没命中 = `null`）
 */
function findWeakStateNameInMember(parts) {
  // ⚠️ **裸标识符放行**（审计 BN2）—— 弱名**只在成员表达式里**判红。
  if (parts.length < 2) return null;
  for (let index = 0; index < parts.length; index += 1) {
    const partWords = splitIdentifierWords(parts[index]);
    for (const entry of HOST_UI_WEAK_STATE_WORDS) {
      if (partWords.length !== entry.words.length) continue;
      let same = true;
      for (let offset = 0; offset < entry.words.length; offset += 1) {
        if (partWords[offset] !== entry.words[offset]) {
          same = false;
          break;
        }
      }
      if (same) return entry.name;
    }
  }
  return null;
}

/**
 * **累加式状态推进**的匹配器（**整段文本**匹配 —— 不是逐行）。
 *
 * ⚠️ **为什么不再逐行**（审计 **BN1 · P2**）：逐行匹配对三种写法**全部漏报** ——
 *   ① **成员表达式**（`state.position.x += 1`）→ 行内虽有 `position`，但 `+=` 不在它旁边；
 *   ② **跨行**（`position`⏎`+= v`）→ 两行各命中一半；
 *   ③ **`.current` ref**（`positionRef.current += v`）→ `position` 后面跟的是 `Ref`（词边界不成立）。
 *   → 守门在 **T22 最可能出现的写法上没牙** → 现在改成「**整段文本 + 偏移量 → 行号**」。
 *
 * 📌 **判红 / 放行的口径**（与上方 `HOST_UI_STRONG_STATE_NAMES` 的注释同款）：
 * · **强状态名**：**词边界**（词段序列**连续**命中）→ 判红（审计 **BO1** 修掉了子串误报）；
 * · **弱状态名**（`pos` / `angle`）：**只在成员属性位**判红；**裸标识符放行**；
 * · **自赋值形态**（审计 **BO3**）：`A = A ± B`（**同一条链**）→ 判红（**不看名字**）。
 *
 * ⚠️ **已知边界**（如实登记，不假装没有）：
 *   · `arr[0] += 1`（下标形态）**不判红**（判据只认标识符与属性链）；
 *   · `++` / `--` **不判红**（本族只覆盖 `+=` / `-=` / `*=`）；
 *   · 别名转写（`const p = state.position; p += 1`）**不判红**（静态判据做不到数据流分析）；
 *   · **`Object.assign(state.position, { x: 1 })` 与 `state.position ??= 0` 不判红**
 *     （审计 **BO3** 登记的**已知留白** —— 两者都是「状态写入」而非「累加」；
 *     静态判据分不出「写入新值」与「在旧值上累加」→ **登记在案，不假装覆盖**）。
 *
 * @param {string} code 已剥注释与字符串的源码
 * @returns {{ index: number, label: string, rule: string }[]} 命中（index = 字符偏移）
 */
function findAccumulationHits(code) {
  const hits = [];
  const chainRe = /([A-Za-z_$][\w$]*(?:\s*\.\s*[A-Za-z_$][\w$]*)*)\s*(?:\+=|-\=|\*=)/g;
  let match;
  while ((match = chainRe.exec(code)) !== null) {
    const parts = match[1].split('.').map((part) => part.trim());
    const words = [];
    for (const part of parts) words.push(...splitIdentifierWords(part));
    // 强状态名：**词边界**（词段序列连续命中）→ 判红
    let hitName = findStrongStateName(words);
    // 弱状态名：**只在成员属性位**判红（裸标识符 = 帧内局部量 → 放行）
    if (hitName === null) hitName = findWeakStateNameInMember(parts);
    if (hitName === null) continue;
    hits.push({
      index: match.index,
      label: `累加式状态推进（${hitName} += …）`,
      rule: '动画状态必须由 t 推导，不许累加（AGENTS.md §9 · 第一条 checklist）',
    });
  }
  // ⚠️ **自赋值形态**（审计 **BO3 · P3**）：`x = x + v` / `state.position = state.position + 1`
  //   —— **左端与右端是同一条链** → 判红（**不看名字**）。
  //   ⚠️ **为什么与 `A += B` 口径不同**：`+=` 是**惯用**的计数器 / 求和写法（**看名字**），
  //     `A = A ± B` 在本仓**零合法用法** → 是「把累加写成赋值」的伪装形态（**不看名字**）。
  const selfRe =
    /([A-Za-z_$][\w$]*(?:\s*\.\s*[A-Za-z_$][\w$]*)*)\s*=(?![=])\s*([A-Za-z_$][\w$]*(?:\s*\.\s*[A-Za-z_$][\w$]*)*)\s*([+-])(?![=])/g;
  while ((match = selfRe.exec(code)) !== null) {
    const left = match[1].replace(/\s+/g, '');
    const right = match[2].replace(/\s+/g, '');
    if (left !== right) continue;
    hits.push({
      index: match.index,
      label: `累加式状态推进（自赋值 ${left} = ${left} ± b）`,
      rule: '动画状态必须由 t 推导，不许累加（AGENTS.md §9 · 第一条 checklist）',
    });
  }
  return hits;
}

/**
 * 在**已剥注释与字符串**的源码里找工具端 UI 禁令的命中（**整段文本**）。
 *
 * @param {string} code 已剥注释与字符串的源码
 * @returns {{ index: number, label: string, rule: string }[]} 命中（index = 字符偏移）
 */
function matchHostUiRules(code) {
  const hits = [];
  for (const rule of HOST_UI_FORBIDDEN) {
    if (rule.match !== undefined) {
      hits.push(...rule.match(code));
      continue;
    }
    const re = new RegExp(rule.re.source, 'g');
    let match;
    while ((match = re.exec(code)) !== null) {
      hits.push({ index: match.index, label: rule.label, rule: rule.rule });
      if (match[0].length === 0) re.lastIndex += 1;
    }
  }
  return hits;
}

/**
 * 把**字符偏移**换算成**行号**（1 起）。
 *
 * @param {string} code 源码（行结构与原文一致 —— `stripCommentsAndStrings` 保证这一点）
 * @param {number} index 字符偏移
 * @returns {number} 行号（1 起）
 */
function lineNumberAt(code, index) {
  let line = 1;
  const limit = Math.min(index, code.length);
  for (let i = 0; i < limit; i += 1) {
    if (code[i] === '\n') line += 1;
  }
  return line;
}

/**
 * 在一段源码里找**工具端 UI 禁止项**的命中。
 *
 * ⚠️ **判据不能绑死在磁盘文件上**（审计 AF1 的同款要求）→ 反例探针可以直接喂**合成源码**。
 *
 * @param {string} raw 源码原文
 * @returns {{ line: number, label: string, rule: string }[]} 命中
 */
function findHostUiForbiddenHits(raw) {
  const code = stripCommentsAndStrings(normalizeBracketAccess(raw).text);
  return matchHostUiRules(code).map((hit) => ({
    line: lineNumberAt(code, hit.index),
    label: hit.label,
    rule: hit.rule,
  }));
}

/**
 * **工具端 UI 禁令的反例探针**（审计 §0.84 前置清单第 1 条）。
 *
 * ⚠️ 它们**每次跑门禁都会执行** → 判据被改弱（哪怕只删掉一条分支）→ **门禁当场变红**
 *   （不靠「读文档说通过」）。
 * ⚠️ 探针**不落盘**（喂**合成源码**）→ 不污染工具端源码。
 * 📌 **负控制同样重要**：`new Date(createdAt)`（解析给定时刻）· `x += 1`（普通计数器）·
 *   注释 / 字符串里的 `performance.now()` **都不许**被误报。
 */
const HOST_UI_PROBES = [
  {
    label: '① 宿主自取时钟（performance.now()）',
    source: 'const t0 = performance.now();\n',
    expectBlocked: true,
    expectLabel: 'performance.now()',
  },
  {
    label: '① 宿主自取时钟（Date.now()）',
    source: 'const t0 = Date.now();\n',
    expectBlocked: true,
    expectLabel: 'Date.now()',
  },
  {
    label: '① 宿主自取时钟（Date[\'now\']() —— 下标写法 · 审计 BN3）',
    source: "const t0 = Date['now']();\n",
    expectBlocked: true,
    expectLabel: 'Date.now()',
  },
  {
    label: '① 宿主自取时钟（performance[\'now\']() —— 下标写法 · 审计 BN3）',
    source: "const t0 = performance['now']();\n",
    expectBlocked: true,
    expectLabel: 'performance.now()',
  },
  {
    label: '① 读当前时刻（new Date() 无参）',
    source: 'const now = new Date();\n',
    expectBlocked: true,
    expectLabel: 'new Date()（无参）',
  },
  {
    label: '② 累加式动画（position += velocity * dt）',
    source: 'position += velocity * dt;\n',
    expectBlocked: true,
    expectLabel: '累加式状态推进（position += …）',
  },
  {
    label: '② 累加式动画（成员表达式 state.position.x += 1 · 审计 BN1）',
    source: 'state.position.x += 1;\n',
    expectBlocked: true,
    expectLabel: '累加式状态推进（position += …）',
  },
  {
    label: '② 累加式动画（跨行 position ⏎ += v · 审计 BN1）',
    source: 'position\n  += v;\n',
    expectBlocked: true,
    expectLabel: '累加式状态推进（position += …）',
  },
  {
    label: '② 累加式动画（.current ref positionRef.current += v · 审计 BN1）',
    source: 'positionRef.current += v;\n',
    expectBlocked: true,
    expectLabel: '累加式状态推进（position += …）',
  },
  {
    label: '② 累加式动画（成员属性位 state.angle += v —— 弱状态名在属性位判红）',
    source: 'state.angle += v;\n',
    expectBlocked: true,
    expectLabel: '累加式状态推进（angle += …）',
  },
  {
    label: '② 累加式动画（弱状态名在**根段** pos.x += 1 —— 审计 BP2）',
    source: 'pos.x += 1;\n',
    expectBlocked: true,
    expectLabel: '累加式状态推进（pos += …）',
  },
  {
    label: '② 累加式动画（弱状态名在**根段** angle.x += 1 —— 审计 BP2）',
    source: 'angle.x += 1;\n',
    expectBlocked: true,
    expectLabel: '累加式状态推进（angle += …）',
  },
  {
    label: '② 累加式动画（弱状态名在成员位 state.pos += v）',
    source: 'state.pos += v;\n',
    expectBlocked: true,
    expectLabel: '累加式状态推进（pos += …）',
  },
  {
    label: '负控制：new Date(createdAt)（解析给定时刻 —— 合法）',
    source: 'const parsed = new Date(createdAt);\n',
    expectBlocked: false,
  },
  {
    label: '负控制：普通计数器累加（x += 1）',
    source: 'x += 1;\n',
    expectBlocked: false,
  },
  {
    label: '负控制：纯循环计数器（pos += 1 · 审计 BN2 —— 弱状态名裸写放行）',
    source: 'pos += 1;\n',
    expectBlocked: false,
  },
  {
    label: '负控制：纯求和（angle += v · 审计 BN2 —— 弱状态名裸写放行）',
    source: 'angle += v;\n',
    expectBlocked: false,
  },
  {
    label: '负控制：普通求和（sum += value）',
    source: 'sum += value;\n',
    expectBlocked: false,
  },
  {
    label: '负控制：注释里的 performance.now()',
    source: '// 不用 performance.now()\n',
    expectBlocked: false,
  },
  {
    label: '负控制：字符串里的 performance.now()',
    source: "const tip = 'performance.now()';\n",
    expectBlocked: false,
  },
  {
    label: '② 累加式动画（词边界 · positionRef += v —— 审计 BO1）',
    source: 'positionRef += v;\n',
    expectBlocked: true,
    expectLabel: '累加式状态推进（position += …）',
  },
  {
    label: '② 累加式动画（词边界 · currentTimeMs += dt —— 审计 BO1）',
    source: 'currentTimeMs += dt;\n',
    expectBlocked: true,
    expectLabel: '累加式状态推进（currentTime += …）',
  },
  {
    label: '② 累加式动画（字符串键下标 state[\'position\'] += 1 —— 审计 BO2）',
    source: "state['position'] += 1;\n",
    expectBlocked: true,
    expectLabel: '累加式状态推进（position += …）',
  },
  {
    label: '② 累加式动画（字符串键下标 · 非 position 族 session[\'rotation\'] += 0.1 —— 审计 BO2 的通用性）',
    source: "session['rotation'] += 0.1;\n",
    expectBlocked: true,
    expectLabel: '累加式状态推进（rotation += …）',
  },
  {
    label: '② 累加式动画（自赋值 x = x + v —— 审计 BO3）',
    source: 'x = x + v;\n',
    expectBlocked: true,
    expectLabel: '累加式状态推进（自赋值 x = x ± b）',
  },
  {
    label: '② 累加式动画（自赋值 · 成员链 state.position = state.position + 1 —— 审计 BO3）',
    source: 'state.position = state.position + 1;\n',
    expectBlocked: true,
    expectLabel: '累加式状态推进（自赋值 state.position = state.position ± b）',
  },
  {
    label: '负控制：普通单词 composition += 1（词边界放行 —— 审计 BO1）',
    source: 'composition += 1;\n',
    expectBlocked: false,
  },
  {
    label: '负控制：普通单词 positioning += 1（词边界放行 —— 审计 BO1）',
    source: 'positioning += 1;\n',
    expectBlocked: false,
  },
  {
    label: '负控制：普通单词 yawning += 1（词边界放行 —— 审计 BO1）',
    source: 'yawning += 1;\n',
    expectBlocked: false,
  },
  {
    label: '负控制：普通单词 reposition += 1（词边界放行 —— 审计 BO1）',
    source: 'reposition += 1;\n',
    expectBlocked: false,
  },
  {
    label: '负控制：字符串里的累加写法（"state[\'position\'] += 1" —— 审计 BO2 的归一不许造假红）',
    source: 'const tip = "state[\'position\'] += 1";\n',
    expectBlocked: false,
  },
  {
    label: '负控制：Object.assign(state.position, { x: 1 })（**已知留白** —— 审计 BO3 登记）',
    source: 'Object.assign(state.position, { x: 1 });\n',
    expectBlocked: false,
  },
  {
    label: '负控制：state.position ??= 0（**已知留白** —— 审计 BO3 登记）',
    source: 'state.position ??= 0;\n',
    expectBlocked: false,
  },
  {
    label: '负控制：字符串里的下标形态时钟写法（"Date[\'now\']()" —— 审计 BQ1：归一不许改写字符串内部）',
    source: "const tip = \"Date['now']()\";\n",
    expectBlocked: false,
  },
];

/**
 * **共享层禁止项（API 族 / 色值族）的反例探针**（审计 **BP1 · P2** · 2026-12-29）。
 *
 * ⚠️ **为什么必须自带**：共享层的禁止项此前**只有文件级扫描** → 判据被改弱
 *   （例如把归一改回**只认时钟**）→ **没有任何反例会红** → 守门**静默失效**。
 *   → 现在**每族两种形态**（**裸形态** / **下标形态**）各带一条反例：
 *   判据一旦改弱 → **门禁当场变红**（不靠「读文档说通过」）。
 * ⚠️ **两类形态同族**（审计 **BP1**）：`obj['localStorage']` 与 `localStorage`、
 *   `globalThis['fetch']` 与 `globalThis.fetch`、`obj['Math']['random']()` 与
 *   `Math.random()` —— **同一个红线项** → **必须同一判红口径**。
 * 📌 **负控制同样重要**：**数据键**下标（`root['schema_version']`）**不是**红线项
 *   → 通用归一**不许**把它变成假红（否则整条门禁会被噪声淹没 → 门禁被忽略）。
 */
const SHARED_LAYER_API_PROBES = [
  {
    label: 'fetch 裸形态（fetch("/x")）',
    file: 'packages/material/src/core/runtime.ts',
    source: "const r = fetch('/x');\n",
    expectBlocked: true,
    expectLabel: 'fetch(...)',
  },
  {
    label: 'fetch 下标形态（globalThis[\'fetch\']("/x") —— 审计 BP1）',
    file: 'packages/material/src/core/runtime.ts',
    source: "const r = globalThis['fetch']('/x');\n",
    expectBlocked: true,
    expectLabel: 'fetch(...)',
  },
  {
    label: 'fetch 下标形态 · 仅取引用（globalThis[\'fetch\'] —— 审计 BP1）',
    file: 'packages/material/src/core/runtime.ts',
    source: "const r = globalThis['fetch'];\n",
    expectBlocked: true,
    expectLabel: 'fetch(...)',
  },
  {
    label: 'localStorage 裸形态（localStorage.setItem）',
    file: 'packages/material/src/core/runtime.ts',
    source: "localStorage.setItem('k', 'v');\n",
    expectBlocked: true,
    expectLabel: 'localStorage',
  },
  {
    label: 'localStorage 下标形态（obj[\'localStorage\'] —— 审计 BP1）',
    file: 'packages/material/src/core/runtime.ts',
    source: "const store = obj['localStorage'];\n",
    expectBlocked: true,
    expectLabel: 'localStorage',
  },
  {
    label: 'sessionStorage 裸形态',
    file: 'packages/material/src/core/runtime.ts',
    source: "sessionStorage.getItem('k');\n",
    expectBlocked: true,
    expectLabel: 'sessionStorage',
  },
  {
    label: 'sessionStorage 下标形态（obj[\'sessionStorage\'] —— 审计 BP1）',
    file: 'packages/material/src/core/runtime.ts',
    source: "const store = obj['sessionStorage'];\n",
    expectBlocked: true,
    expectLabel: 'sessionStorage',
  },
  {
    label: 'indexedDB 裸形态',
    file: 'packages/material/src/core/runtime.ts',
    source: "const db = indexedDB.open('x');\n",
    expectBlocked: true,
    expectLabel: 'indexedDB',
  },
  {
    label: 'indexedDB 下标形态（obj[\'indexedDB\'] —— 审计 BP1）',
    file: 'packages/material/src/core/runtime.ts',
    source: "const db = obj['indexedDB'];\n",
    expectBlocked: true,
    expectLabel: 'indexedDB',
  },
  {
    label: 'document.cookie 裸形态',
    file: 'packages/material/src/core/runtime.ts',
    source: "document.cookie = 'a=b';\n",
    expectBlocked: true,
    expectLabel: 'document.cookie',
  },
  {
    label: 'document.cookie 下标形态（document[\'cookie\'] —— 审计 BP1）',
    file: 'packages/material/src/core/runtime.ts',
    source: "document['cookie'] = 'a=b';\n",
    expectBlocked: true,
    expectLabel: 'document.cookie',
  },
  {
    label: 'Math.random() 裸形态',
    file: 'packages/material/src/core/runtime.ts',
    source: 'const v = Math.random();\n',
    expectBlocked: true,
    expectLabel: 'Math.random()',
  },
  {
    label: 'Math.random() 下标形态（obj[\'Math\'][\'random\']() —— 审计 BP1）',
    file: 'packages/material/src/core/runtime.ts',
    source: "const v = obj['Math']['random']();\n",
    expectBlocked: true,
    expectLabel: 'Math.random()',
  },
  {
    label: 'performance.now() 裸形态',
    file: 'packages/material/src/core/runtime.ts',
    source: 'const t = performance.now();\n',
    expectBlocked: true,
    expectLabel: 'performance.now()',
  },
  {
    label: 'performance.now() 下标形态（obj[\'performance\'][\'now\']() —— 审计 BP1）',
    file: 'packages/material/src/core/runtime.ts',
    source: "const t = obj['performance']['now']();\n",
    expectBlocked: true,
    expectLabel: 'performance.now()',
  },
  {
    label: 'Date.now() 裸形态',
    file: 'packages/material/src/core/runtime.ts',
    source: 'const t = Date.now();\n',
    expectBlocked: true,
    expectLabel: 'Date.now()',
  },
  {
    label: 'Date.now() 下标形态（obj[\'Date\'][\'now\']() —— 审计 BP1）',
    file: 'packages/material/src/core/runtime.ts',
    source: "const t = obj['Date']['now']();\n",
    expectBlocked: true,
    expectLabel: 'Date.now()',
  },
  {
    label: 'new Date()（无参）裸形态',
    file: 'packages/material/src/core/runtime.ts',
    source: 'const d = new Date();\n',
    expectBlocked: true,
    expectLabel: 'new Date()（无参）',
  },
  {
    label: 'new Date()（无参）下标形态（new globalThis[\'Date\']() —— 审计 BP1）',
    file: 'packages/material/src/core/runtime.ts',
    source: "const d = new globalThis['Date']();\n",
    expectBlocked: true,
    expectLabel: 'new Date()（无参）',
  },
  {
    label: 'XMLHttpRequest 裸形态',
    file: 'packages/material/src/core/runtime.ts',
    source: 'const x = new XMLHttpRequest();\n',
    expectBlocked: true,
    expectLabel: 'XMLHttpRequest',
  },
  {
    label: 'XMLHttpRequest 下标形态（obj[\'XMLHttpRequest\'] —— 审计 BP1）',
    file: 'packages/material/src/core/runtime.ts',
    source: "const x = new obj['XMLHttpRequest']();\n",
    expectBlocked: true,
    expectLabel: 'XMLHttpRequest',
  },
  {
    label: 'WebSocket 裸形态',
    file: 'packages/material/src/core/runtime.ts',
    source: "const w = new WebSocket('wss://x');\n",
    expectBlocked: true,
    expectLabel: 'WebSocket',
  },
  {
    label: 'WebSocket 下标形态（obj[\'WebSocket\'] —— 审计 BP1）',
    file: 'packages/material/src/core/runtime.ts',
    source: "const w = new obj['WebSocket']('wss://x');\n",
    expectBlocked: true,
    expectLabel: 'WebSocket',
  },
  {
    label: '写死色值 裸形态（const c = \'#ff00ff\'）',
    file: 'packages/material/src/core/presentation.ts',
    source: "const c = '#ff00ff';\n",
    expectBlocked: true,
    expectLabel: '十六进制色值',
    scan: 'color',
  },
  {
    label: '写死色值 下标形态（obj[\'#ff00ff\'] —— 审计 BP1）',
    file: 'packages/material/src/core/presentation.ts',
    source: "const c = obj['#ff00ff'];\n",
    expectBlocked: true,
    expectLabel: '十六进制色值',
    scan: 'color',
  },
  {
    label: '负控制：数据键下标（root[\'schema_version\'] —— 不是红线项 · 通用归一不许造假红）',
    file: 'packages/material/src/core/runtime.ts',
    source: "const v = root['schema_version'];\n",
    expectBlocked: false,
  },
  {
    label: '负控制：字符串里的 fetch（数据，不是调用）',
    file: 'packages/material/src/core/runtime.ts',
    source: "const tip = 'fetch';\n",
    expectBlocked: false,
  },
  {
    label: '负控制：普通数据键下标（obj[\'version_type\']）',
    file: 'packages/material/src/core/runtime.ts',
    source: "const v = obj['version_type'];\n",
    expectBlocked: false,
  },
  {
    label: '负控制：纯数据字符串里的下标形态（"obj[\'localStorage\']" —— 审计 BQ1：归一不许改写字符串内部）',
    file: 'packages/material/src/core/runtime.ts',
    source: "const doc = \"obj['localStorage']\";\n",
    expectBlocked: false,
  },
  {
    label: '负控制：纯数据字符串里的下标形态（"[\'localStorage\']" —— 审计 BQ1）',
    file: 'packages/material/src/core/runtime.ts',
    source: "const doc = \"['localStorage']\";\n",
    expectBlocked: false,
  },
  {
    label: '负控制：纯数据字符串里的 fetch（"globalThis[\'fetch\']" —— 审计 BQ1）',
    file: 'packages/material/src/core/runtime.ts',
    source: "const doc = \"globalThis['fetch']\";\n",
    expectBlocked: false,
  },
];

/**
 * 在**保留字符串**的源码里找**硬编码色值 / 线宽**的命中（**逐行**）。
 *
 * ⚠️ **反例探针与真实文件走同一条判据**（审计 **BP1 · P2**）→ 判据被改弱 → 门禁当场变红。
 *
 * @param {string} codeWithStrings 已剥注释、**保留字符串**的源码
 * @returns {{ line: number, label: string, rule: string }[]} 命中（line = 1 起）
 */
function findSharedLayerColorHits(codeWithStrings) {
  const hits = [];
  codeWithStrings.split(/\r?\n/).forEach((line, index) => {
    for (const rule of HARDCODED_COLOR_RULES) {
      if (rule.re.test(line)) {
        hits.push({
          line: index + 1,
          label: rule.label,
          rule: '颜色必须来自 resolvePresentation，R8',
        });
      }
    }
    for (const rule of HARDCODED_LINE_WIDTH_RULES) {
      if (rule.re.test(line)) {
        hits.push({
          line: index + 1,
          label: rule.label,
          rule: '线宽必须来自 resolvePresentation，AGENTS.md §4',
        });
      }
    }
  });
  return hits;
}

/**
 * 校验一张豁免登记表（审计 **AE1 / AE3**）—— **缺字段 / 空理由 → 判红**。
 *
 * ⚠️ 旧实现里 `scopeMarker` 缺省 = **整文件豁免**（一行改动就让门禁变松，且 diff 上看不出异常）；
 *   `reason` 更是**完全不被校验**（「必须带理由」只是注释里的说法）。
 * → 现在两条都在**登记表加载时**判红。
 *
 * @param {Array<{ file?: string, reason?: string, scopeStart?: string, scopeEnd?: string }>} registry 登记表
 * @param {string} label 登记表的**名字**（出现在错误信息里）
 * @returns {string[]} 不合法项（空数组 = 合法）
 */
function validateExemptionRegistry(registry, label) {
  const problems = [];
  for (const [index, exemption] of registry.entries()) {
    const where = `${label}[${index}]`;
    if (typeof exemption.file !== 'string' || exemption.file.trim() === '') {
      problems.push(`${where} 缺 \`file\``);
      continue;
    }
    if (typeof exemption.reason !== 'string' || exemption.reason.trim() === '') {
      problems.push(`${where}（${exemption.file}）的 \`reason\` 为空 —— 「必须带理由」不是注释里的说法（审计 AE3）`);
    }
    for (const key of ['scopeStart', 'scopeEnd']) {
      if (typeof exemption[key] !== 'string' || exemption[key].trim() === '') {
        problems.push(
          `${where}（${exemption.file}）缺 \`${key}\` —— 豁免范围必须由登记表明写，不得靠猜（审计 AE1 / AE2）`,
        );
      }
    }
  }
  return problems;
}

/**
 * 把一张豁免登记表解析成**行号范围**（每个文件一条）。
 *
 * ⚠️ **fail-closed**（审计 **AE2 · P2**）：登记的文件不存在 / 找不到起止标记 → **判红**
 *    （不得退化成「整文件豁免」= 红线被无声绕开）。
 *
 * @param {Array<{ file: string, scopeStart: string, scopeEnd: string }>} registry 登记表
 * @param {string} label 登记表的**名字**（出现在错误信息里）
 * @returns {{ ok: true, scopes: Map<string, { start: number, end: number }> } | { ok: false, detail: string }}
 */
function buildExemptionScopes(registry, label) {
  const scopes = new Map();
  for (const exemption of registry) {
    const target = join(ROOT, exemption.file);
    if (!existsSync(target)) {
      return {
        ok: false,
        detail:
          `豁免登记的文件不存在：${exemption.file} —— 登记表与事实不符${label}` +
          '（删文件却留着登记 → 门禁照样绿）。',
      };
    }
    const lines = readFileSync(target, 'utf8').split(/\r?\n/);
    const scope = resolveExemptionScope(lines, exemption);
    if (!scope.ok) {
      return {
        ok: false,
        detail:
          `豁免范围写坏了：${exemption.file} —— ${scope.error}。` +
          '**豁免写坏了 ≠ 豁免放宽了**：必须判红（审计 AE2）。',
      };
    }
    scopes.set(exemption.file, scope);
  }
  return { ok: true, scopes };
}

/**
 * 解析一条豁免的**范围**（起止行号，**闭区间**，1 起）。
 *
 * ⚠️ **fail-closed**（审计 **AE2 · P2**）：找不到起点 / 终点 → **判红**，
 *   **不得**退化成「到文件末尾」（那 = 整文件豁免 = 红线被无声绕开）。
 * ⚠️ 起点 / 终点**必须独占一行**（逐行 trim 后**全等**）→ 散文里提到标记**不算**
 *   （旧实现按「第一行含这段文字」找起点 → 一行注释就能把范围**向前扩大**）。
 *
 * @param {string[]} lines 源码行
 * @param {{ scopeStart: string, scopeEnd: string }} exemption 豁免条目
 * @returns {{ ok: true, start: number, end: number } | { ok: false, error: string }}
 */
function resolveExemptionScope(lines, exemption) {
  const startIndex = lines.findIndex((line) => line.trim() === exemption.scopeStart);
  if (startIndex < 0) {
    return {
      ok: false,
      error: `找不到起点标记 \`${exemption.scopeStart}\`（它必须**独占一行**）`,
    };
  }
  let endIndex = -1;
  for (let i = startIndex + 1; i < lines.length; i += 1) {
    if (lines[i].trim() === exemption.scopeEnd) {
      endIndex = i;
      break;
    }
  }
  if (endIndex < 0) {
    return {
      ok: false,
      error:
        `找不到终点标记 \`${exemption.scopeEnd}\` —— **不得**默认「到文件末尾」` +
        '（那是整文件豁免 = 红线被无声绕开；审计 AE2）',
    };
  }
  // 范围 = 两个标记**之间**的行（标记行本身是注释，不含色值）。
  return { ok: true, start: startIndex + 1, end: endIndex - 1 };
}

/**
 * 判断某一行是否落在**豁免范围**内。
 *
 * ⚠️ **范围由登记表明写**（审计 AE2 · P2）—— 不是「整个文件」，也不是「猜出来的声明块」：
 *   审计 AD4 的反例正是「在 core 的调色板文件里、但**不在**调色板声明块内加一个色值」→
 *   那种写法**必须**变红（否则豁免就成了一整条后门）。
 *
 * @param {{ start: number, end: number }} scope 豁免范围（行号，1 起，闭区间）
 * @param {number} lineNumber 行号（1 起）
 * @returns {boolean} 是否豁免
 */
function isExemptLine(scope, lineNumber) {
  const index = lineNumber - 1;
  return index >= scope.start && index <= scope.end;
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

/** 审计报告（**段号自检**要实读它 · 审计 BM5）。 */
const AUDIT_DOC_PATH = join(ROOT, 'AUDIT.md');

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

/**
 * **产品端（\`web/\`）准许 import 的共享层子路径**（审计 **AG1 · P2** 的整改落点）。
 *
 * ⚠️ **为什么产品端要单列一份**（审计 **AG1** · P2 · 2026-12-26）：
 *   \`AGENTS.md\` §4 的依赖白名单约束的是**共享层**（core / player / tool）；
 *   而**产品端是应用** —— 按 **R10**（共享渲染器由工具与产品共用同一份代码）它**本来就该**
 *   import \`@material/material/player\`。原先两侧共用同一份白名单 → 产品端**无法 import 共享渲染器**
 *   （审计的实测探针：包名与相对路径两种写法**都红**）→ 阶段 ⑨ 落地第一天就撞红，
 *   而两条合法的活路都被堵死（要么复制一份渲染器 → **R10 直接破**）。
 * → 现在**按侧分白名单**（审计 AG1 的原话：「产品端准许 \`@material/material/player\` +
 *   \`@material/material/core/model\`」）。
 */
const PRODUCT_ALLOWED_SHARED_SPECIFIERS = [
  '@material/material/core/model',
  '@material/material/player',
];

/**
 * **产品端（应用）准许的第三方运行期依赖**。
 *
 * ⚠️ **产品端是「应用」不是「共享层」**：\`AGENTS.md\` §4 的「只允许依赖 three + @material/core」
 *   约束的是**共享层**（core / player / tool）；产品端与工具端一样**可以有自己的 UI 框架**
 *   （\`实施方案.md\` §6：产品端 = **Vite + React + three.js** · 移动优先）。
 * → 这里**逐个登记**产品端**实际用到的**三个包（**不多一个**）→ 换个第三方库（gsap / zustand …）**照样判红**。
 */
const PRODUCT_ALLOWED_PACKAGES = ['three', 'react', 'react-dom'];

/**
 * **产品端的**运行期源码目录**（门禁 ⑭ ② 扫的就是这里）。
 *
 * ⚠️ **为什么不是整个 \`web/\`**：\`web/test/**\` 是**测试**（不进产品端 bundle · 依赖 vitest）、
 *   \`web/vite.config.ts\` 是**构建期配置**（依赖 vite / 插件）—— 两者都**不是运行期依赖**
 *   （工具端同理：\`tool-web/\` 整包都不在本门的扫描范围里）。
 * → 扫 \`web/src/**\` = **产品端 bundle 里真会跑的那部分代码**。
 */
const PRODUCT_RUNTIME_DIRS = ['web/src'];

/**
 * 判断一个文件是不是**产品端自己的**运行期源码。
 *
 * @param file 相对仓库根的文件路径
 * @returns 是不是产品端文件
 */
function isProductRuntimeFile(file) {
  return PRODUCT_RUNTIME_DIRS.some((dir) => file.startsWith(dir.replace(/\/$/, '') + '/'));
}

/** 不得出现在无 ajv 子路径 / player 里的运行期依赖（ajv 那一族）。 */
const AJV_PACKAGE_NAMES = ['ajv', 'ajv-formats'];

/**
 * **准许的静态资源**（**不是**运行期依赖 —— 只是一种「样式/资源」的引入）。
 *
 * ⚠️ **为什么要有这一条**：产品端的应用入口要 import 自己的样式表
 *   （`web/src/main.tsx` → `./app/app.css`）→ 它既不是第三方包，也不是共享层代码
 *   → 不放行的话门禁 ⑭ 会对**产品端自己的样式**判红（假红，且必然发生）。
 * → 只放行**样式表**（不放行脚本 / JSON —— 那两个仍然是运行期依赖）。
 */
const ALLOWED_ASSET_EXTENSIONS = ['.css'];

/**
 * 判断一个相对依赖是不是「准许的静态资源」。
 *
 * @param resolved 解析后的仓库内路径
 * @param roots 准许的目录前缀（**本侧自己的目录**）
 * @returns 是否准许
 */
function isAllowedAsset(resolved, roots) {
  if (!Array.isArray(roots) || roots.length === 0) return false;
  if (!ALLOWED_ASSET_EXTENSIONS.some((ext) => resolved.endsWith(ext))) return false;
  return roots.some((root) => resolved.startsWith(root));
}

/**
 * 共享层（player / 产品端）**准许的第三方运行期依赖**（审计 **AF1 · P2**）。
 *
 * ⚠️ **旧实现没有白名单**：门禁 ⑭ ② 只查「ajv」+「core 子路径」两件事 →
 *   `import gsap from 'gsap'` / `import React from 'react'` / `import { createStore } from 'zustand'`
 *   **全部放行**，门禁**照样全绿** → `AGENTS.md` §4 的「只允许依赖 three + @material/core」在门禁层**没有牙**。
 * → 现在是**白名单**判据：运行期依赖 ⊆ `{three}` + `@material/material/core/model`。
 */
const SHARED_LAYER_ALLOWED_PACKAGES = ['three'];

/**
 * 共享层包（其 `dependencies` 受**登记集合**约束 —— 门禁 ⑯）。
 */
const SHARED_LAYER_PACKAGE_DIR = 'packages/material';

/**
 * 共享层运行期依赖的**登记集合**（`AGENTS.md` §4 的白名单口径：`{three, ajv, ajv-formats}`）。
 */
const SHARED_LAYER_REGISTERED_DEPENDENCIES = ['three', 'ajv', 'ajv-formats'];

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
 * @param {{ collectKinds?: Uint8Array }} [options]
 *   `collectKinds` = 把**每个字符的词法类别**回填到这个数组里（与 source **逐位对齐**）——
 *   通用归一只许作用于代码区（审计 **BQ1 · P2**）→ 必须先知道每个字符属于哪一类区域。
 * @returns {string} 处理后的源码（行结构不变）
 */
function stripCommentsAndStrings(source, options = {}) {
  const keepStrings = options.keepStrings === true;
  const templates = options.collectTemplates ?? null;
  // ⚠️ **词法类别回填**（审计 **BQ1 · P2**）：通用归一只许作用于**代码区** → 必须知道
  //    每个字符属于哪一类区域（代码 / 字符串 / 模板 / 正则 / 注释）。
  const kinds = options.collectKinds ?? null;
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

  /**
   * 标出 [from, to) 区间的**词法类别**（审计 **BQ1 · P2**）。
   *
   * @param {number} from 起点（含）
   * @param {number} to 终点（不含）
   * @param {number} kind 类别常量（SRC_*）
   */
  const markKind = (from, to, kind) => {
    if (kinds === null) return;
    for (let k = from; k < to && k < n; k++) kinds[k] = kind;
  };

  while (i < n) {
    const c = source[i];
    const c2 = i + 1 < n ? source[i + 1] : '';

    // 行注释
    if (c === '/' && c2 === '/') {
      const start = i;
      while (i < n && source[i] !== '\n') i++;
      markKind(start, i, SRC_COMMENT);
      continue;
    }
    // 块注释
    if (c === '/' && c2 === '*') {
      const start = i;
      i += 2;
      while (i < n && !(source[i] === '*' && source[i + 1] === '/')) i++;
      i = Math.min(i + 2, n);
      markKind(start, i, SRC_COMMENT);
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
      markKind(i, end + 1, SRC_STRING);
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
      markKind(i, end + 1, SRC_TEMPLATE);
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
        markKind(i, end + 1, SRC_REGEX);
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
    // ⚠️ **参数直接给脚本**：写成 `test --flag`（**不要**写成 `test -- --flag`）——
    //    多一个 `--` 会被 vitest 当成**文件名过滤器** → 缓存参数**没生效** → 热缓存 → 假绿。
    //    ⚠️ **不再引用任何「pnpm / cmd.exe 怎么转发 `--`」的归因**（审计 **Z8 · P3**：
    //    那条归因**在本机复现不出来**，已被作废）—— 承重的是「**每次运行都清空缓存目录**」这件事本身。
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


/** 视觉门禁的工具入口（**缺了 = 真·依赖未就位**）。 */
const VISUAL_TOOL_ENTRY = join(ROOT, 'tool-web', 'scripts', 'visual', 'main.ts');

/**
 * 视觉门禁的**真·环境缺依赖**（可 **skip**，但必须打印原因）。
 *
 * ⚠️ **只认「环境缺依赖」**（审计 **AK2 · P2**）：
 *   · `playwright-core` 没装 → **skip**（跑一次 `pnpm install` 就好）；
 *   · 视觉工具入口不在 → **skip**（源码不完整）。
 *   ⚠️ **浏览器不可用**不在这里 → 见 {@link visualBrowserIssue}（那是**判红**）。
 *
 * @returns {string | undefined} 缺依赖的原因；依赖齐备则 `undefined`
 */
function visualDependencyIssue() {
  if (!existsSync(join(ROOT, 'node_modules', 'playwright-core'))) {
    return (
      '**依赖未就位**：根 devDependency `playwright-core` 未安装（跑一次 `pnpm install`）—— ' +
      '视觉回归用它驱动本机 Edge 出画。'
    );
  }
  if (!existsSync(VISUAL_TOOL_ENTRY)) {
    return (
      '**依赖未就位**：视觉工具入口不存在（' +
      VISUAL_TOOL_ENTRY +
      '）—— 门禁 ① / ⑪ 都要跑它。'
    );
  }
  return undefined;
}

/**
 * 视觉门禁的**浏览器不可用**（**判红**，**不是** skip —— 审计 **AF2 / AK2 · P2**）。
 *
 * ⚠️ **为什么不是 skip**：基线**已经入库** → 「有基线、无比对」= **自相矛盾状态**
 *   （AF2 的裁决）→ 这**不再是环境问题**，而是**门禁失效** → 必须判红。
 *   ⚠️ **为什么不是「依赖未就位」**：Edge 自更新会换路径、64 位机路径不同 →
 *   把「路径不对」当成「环境没装好」= **永久退化**（审计实测：链子照样绿）。
 *
 * @returns {string | undefined} 不可用的原因；可用则 `undefined`
 */
function visualBrowserIssue() {
  if (findEdge() !== undefined) return undefined;
  return (
    '**浏览器不可用**（已试：' +
    edgeTriedPaths().join('、') +
    '；可用环境变量 ' +
    EDGE_PATH_ENV +
    ' 指定本机 Edge 的可执行文件）—— ' +
    '基线**已入库**却**无法比对** = AF2 的「自相矛盾状态」→ **判红**（不是 skip）。'
  );
}

/**
 * 跑视觉工具的一个子命令（**阈值由本文件写入临时文件后传过去**）。
 *
 * ⚠️ **用参数数组 + `shell: false`**：Windows 的命令行会把 JSON 里的双引号吃掉
 *   → 阈值走**文件**传递，参数里只有路径。
 *
 * @param {string} command 子命令（`compare` / `mirror-guard` / `mirror-guard-real`）
 * @param {string[]} [extraArgs] 额外参数（路径等）
 * @returns {{ ok: boolean, output: string }}
 */
function runVisualTool(command, extraArgs = []) {
  const dir = join(ROOT, 'workspace', 'visual');
  mkdirSync(dir, { recursive: true });
  const thresholdFile = join(dir, 'thresholds.json');
  writeFileSync(thresholdFile, JSON.stringify(VISUAL_THRESHOLDS, null, 2), 'utf8');
  const result = spawnSync(
    process.execPath,
    [
      'tool-web/scripts/visual/main.ts',
      command,
      '--thresholds-file=' + thresholdFile,
      ...extraArgs,
    ],
    { cwd: ROOT, shell: false, stdio: 'pipe', windowsHide: true, encoding: 'utf8' },
  );
  if (result.error) {
    return { ok: false, output: String(result.error.message ?? result.error) };
  }
  const output = [result.stdout, result.stderr].filter(Boolean).join('');
  if (output !== '') console.log(output.trimEnd());
  return { ok: result.status === 0, output };
}

/**
 * CI 门禁 ① fixture 视觉回归（方案 §9.2.2 / 计划 §4.7）。
 *
 * ⚠️ **常开**（T10 起）：它是 `AGENTS.md` §3.4 规则 4「渲染结果不得改变」的**唯一守门人**。
 * ⚠️ **基线目录缺失 = 判红**（不是 skip）：基线入库了 → 它就不该消失；
 *   「删掉 `__snapshots__/` 必须判红」是既有判据（审计第三十五 / 三十六轮）。
 *
 * @returns {StepResult}
 */
function stepVisualRegression() {
  const issue = visualDependencyIssue();
  if (issue !== undefined) {
    return { status: 'skip', detail: issue };
  }
  // ⚠️ **浏览器不可用 = 判红**（审计 AK2 · P2）：基线已入库却无比对 = 自相矛盾状态。
  const browserIssue = visualBrowserIssue();
  if (browserIssue !== undefined) {
    return { status: 'fail', detail: browserIssue };
  }
  const result = runVisualTool('compare');
  if (!result.ok) {
    return {
      status: 'fail',
      detail:
        '**视觉回归比对失败**（见上方逐条差异）—— 阈值：差异像素占比 < 0.5%、平均色差 < 0.1%' +
        '（计划 §4.7）。基线与当前画面的差异**必须人工看过**（`AGENTS.md` §3.4 规则 4：' +
        '渲染器升级只能新增能力，不得改变已有版本的渲染结果）。',
    };
  }
  return {
    status: 'pass',
    detail:
      '视觉回归比对通过（渲染当前画面 → 与 `packages/material/fixtures/__snapshots__/` 的基线逐张比对；' +
      '阈值：差异像素占比 < 0.5%、平均色差 < 0.1%；覆盖轴与阈值见计划 §4.7）。',
  };
}

/**
 * 门禁 ⑪ 镜像守门 ①（假人偶版；计划 §4.7 / 方案 §5.5.1 ⑥ ①）。
 *
 * ⚠️ **颜色证据 + 几何证据**双证据：视觉回归**发现不了镜像**（一张镜像的基线照样是绿的）
 *   → 颜色不用解剖学配色时，水平翻转后的画面与原画面逐像素相同 → 基线照样绿。
 *
 * @returns {StepResult}
 */
function stepMirrorGuardFake() {
  const issue = visualDependencyIssue();
  if (issue !== undefined) {
    return { status: 'skip', detail: issue };
  }
  // ⚠️ **与门禁 ① 同口径**（审计 AK2 · P2）：浏览器不可用 → 断言跑不了 → **判红**。
  const browserIssue = visualBrowserIssue();
  if (browserIssue !== undefined) {
    return { status: 'fail', detail: browserIssue };
  }
  const result = runVisualTool('mirror-guard');
  if (!result.ok) {
    return {
      status: 'fail',
      detail:
        '**镜像守门 ① 失败**（见上方两条证据的数字）—— 判据：' +
        '颜色证据（解剖学左的重心 x_mirror ≈ width − x_normal 且红色像素总量相等）' +
        '+ 几何证据（镜像图与「非镜像图水平翻转」的非颜色结构一致）。',
    };
  }
  return {
    status: 'pass',
    detail: '镜像守门 ① 通过（颜色证据 + 几何证据双证据；见上方数字）。',
  };
}

/**
 * 门禁 ⑫ 镜像守门 ②（叠加比对版；计划 §4.7 / 方案 §5.5.1 ⑥-b）。
 *
 * ⚠️ **两层必须分开说**：
 *   · **层 1（默认 · 永远跑）** = **机制验证**：判据自检 + 端到端接线自检
 *     （组好的包 → **共享渲染器**出画 → 与**参照栅格**比对 → 翻转即判红）。
 *     ⚠️ **层 1 不等于「已用真实视频验证过手性」** → 措辞必须如实。
 *   · **层 2（真实素材层）** = 真片叠加 → 需要**真实源视频** + **MediaPipe 权重**
 *     → 默认**不跑**（`DANCETOOL_RUN_MIRROR_GUARD_TESTS=1` 才启用）→ **跳过原因必须打印**。
 *
 * @returns {StepResult}
 */
function stepMirrorGuardReal() {
  const issue = visualDependencyIssue();
  if (issue !== undefined) {
    return { status: 'skip', detail: issue };
  }
  // ⚠️ **与门禁 ① / ⑪ 同口径**（审计 AK2 · P2）：浏览器不可用 → 断言跑不了 → **判红**。
  const browserIssue = visualBrowserIssue();
  if (browserIssue !== undefined) {
    return { status: 'fail', detail: browserIssue };
  }

  // 数据侧：组一个**确定性**的包（`pipeline.assemble` 的产物）+ **参照栅格**。
  const fixtureDir = join(ROOT, 'workspace', 'mirror-guard');
  const built = run(
    'uv run --no-sync python services/pipeline/tests/mirror_guard_fixture.py --out "' +
      fixtureDir +
      '"',
    { quiet: true },
  );
  if (!built.ok) {
    return {
      status: 'fail',
      detail:
        '**镜像守门 ② 的夹具组装失败**（`pipeline/assemble` 的产物或参照栅格没出来）→ ' +
        '判据无从跑起 → **判红**（不是 skip）。',
    };
  }
  let meta;
  try {
    const lastLine = built.output.trim().split(/\r?\n/).pop() ?? '';
    meta = JSON.parse(lastLine);
  } catch {
    meta = undefined;
  }
  if (
    meta === undefined ||
    typeof meta.fixtures_dir !== 'string' ||
    typeof meta.material_id !== 'string' ||
    typeof meta.oracle !== 'string'
  ) {
    return {
      status: 'fail',
      detail: '**镜像守门 ② 的夹具脚本没有输出可解析的元数据** → 判红（不许猜路径）。',
    };
  }

  const result = runVisualTool('mirror-guard-real', [
    '--fixtures-dir=' + meta.fixtures_dir,
    '--fixture=' + meta.material_id,
    '--profile=' + meta.oracle,
    '--guard-frame=' + String(meta.guard_frame),
  ]);
  const layer2 =
    process.env.DANCETOOL_RUN_MIRROR_GUARD_TESTS === '1'
      ? '层 2（真实素材层）：**已启用**（`DANCETOOL_RUN_MIRROR_GUARD_TESTS=1`）→ 见 pytest 集成测试的输出。'
      : '层 2（真实素材层）：**未启用** → 需显式设置 `DANCETOOL_RUN_MIRROR_GUARD_TESTS=1` ' +
        '+ MediaPipe 权重 + 真实源视频 → **真实素材的手性仍未验证**（跳过原因已打印）。';
  if (!result.ok) {
    return {
      status: 'fail',
      detail:
        '**镜像守门 ② 失败**（见上方数字）—— 判据：源与渲染帧的**水平质量曲线**相关分，' +
        '「水平翻转」明显更吻合即判红（不允许水平翻转；允许 ±1 帧时移）。' + layer2,
    };
  }
  return {
    status: 'pass',
    detail:
      '镜像守门 ②（层 1）通过：判据自检 + 端到端接线自检（组好的包 → 共享渲染器 → 叠加比对 → ' +
      '翻转即判红）；⚠️ **层 1 是机制验证，不是「已用真实视频验证过手性」**。' + layer2,
  };
}

/**
 * CI 门禁 ② 跨宿主 parity（方案 §9.2.2 / `AGENTS.md` §10）。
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
        '**依赖未就位**：产品端尚未实现（`web/package.json` 不存在）—— 跨宿主 parity 需要工具端与产品端' +
        '各截一张**同一 fixture** 的图做像素级比对（`AGENTS.md` §10）。',
    };
  }
  // ⚠️ **缺依赖 = skip**（真·环境问题）；**浏览器不可用 = 判红**（AF2 的自相矛盾状态）。
  const issue = visualDependencyIssue();
  if (issue !== undefined) {
    return { status: 'skip', detail: issue };
  }
  const browserIssue = visualBrowserIssue();
  if (browserIssue !== undefined) {
    return { status: 'fail', detail: browserIssue };
  }
  const result = runVisualTool('parity');
  if (!result.ok) {
    return {
      status: 'fail',
      detail:
        '**跨宿主 parity 不通过**（见上方逐条差异）—— 工具端的渲染页与产品端的页面' +
        '用**同一个 fixture、同一帧、同一组参数**出的画**必须一致**（`AGENTS.md` §4 / R10：' +
        '工具所见 = 用户所见）；阈值：差异像素占比 < 0.5%、平均色差 < 0.1%（唯一出处 = `scripts/gate-thresholds.mjs`）。',
    };
  }
  return {
    status: 'pass',
    detail:
      '跨宿主 parity 通过（工具端渲染页 vs 产品端页面 · 同一 fixture 同一帧 · 像素级比对；' +
      '阈值：差异像素占比 < 0.5%、平均色差 < 0.1%）。',
  };
}

/**
 * CI 门禁 ③ 线上渲染器校验（方案 §9.2.2 / `AGENTS.md` §3.4 规则 5）。
 *
 * @returns {StepResult}
 */
function stepOnlineRenderer() {
  const productReady = existsSync(join(ROOT, 'web', 'package.json'));
  const cdn = (process.env.CDN_BASE_URL ?? '').trim();
  if (!productReady || !cdn) {
    const missing = [];
    if (!productReady) missing.push('产品端 `web/` 未实现');
    if (!cdn) missing.push('`CDN_BASE_URL` 未配置');
    return {
      status: 'skip',
      detail:
        `**依赖未就位**（${missing.join('；')}）—— 本门禁用**线上版本**的渲染器跑新素材，` +
        '确认老素材仍能读（`AGENTS.md` §3.4 规则 5）。',
    };
  }
  // ⚠️ **第二分支必须 fail**（审计 AF2 · P2）：依赖已就位却仍 skip → 门禁永远不会红。
  return {
    status: 'fail',
    detail:
      '**自相矛盾状态**：产品端与 `CDN_BASE_URL` 均已就位，但线上渲染器校验尚未实现' +
      '（阶段 ⑨ + 发布流程 T28 / T30 落地后）—— 门禁必须判红（审计 AF2 · P2），不得 skip。',
  };
}

/**
 * CI 门禁 ⑤ 文档示例可校验（方案 §9.2.2 / 审计 D15）。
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
 * **「宿主判定」禁令的反例用例**（审计 **BM9 · P2 · 2026-12-28**）——
 * 规则必须**真的挡住**下面几种写法。
 *
 * ⚠️ 它们**每次跑门禁都会执行** → 判据被改弱（哪怕只删掉一条分支）→ **门禁当场变红**。
 * ⚠️ 探针**不落盘**（喂**合成源码**）→ 不污染共享层，也不影响类型检查与单测。
 * ⚠️ 每条反例都标了 `expectLabel` → **必须由它自己那条规则抓住**
 *    （否则「被别的规则顺手抓住」会掩盖「这一条规则被改弱了」）。
 *
 * 📌 **三类形态**（审计 **BM9** 点名的）：① **宿主标志位 / 宿主环境读取**
 *    （`__IS_TOOL__` / `import.meta.env` / `process.env`）·
 *    ② **标识符层面的判定**（`isTool` / `hostKind` / `runtimeKind`）·
 *    ③ **宿主分支**（按宿主取值走不同路径 · `host === 'tool'`）。
 * 📌 **负控制**同样重要：红线**注释**、**字符串**里的 `isTool`、
 *    `@material/tool` 子路径里的 `JointHandle`（**合法**）、`isTooling`（普通标识符）
 *    **都不许**被误报。
 */
const HOST_DISCRIMINATION_PROBES = [
  {
    label: '① 宿主标志位读取（globalThis.__IS_TOOL__）',
    file: 'packages/material/src/core/model.ts',
    source: 'const __isTool = (globalThis as { __IS_TOOL__?: boolean }).__IS_TOOL__ === true;\n',
    expectBlocked: true,
    expectLabel: '宿主标志位（__IS_TOOL__ / __IS_PRODUCT__ 之类）',
  },
  {
    label: '① 宿主环境读取（import.meta.env）',
    file: 'packages/material/src/player/player.ts',
    source: 'const mode = import.meta.env.MODE;\n',
    expectBlocked: true,
    expectLabel: 'import.meta.env（构建期宿主环境）',
  },
  {
    label: '① 宿主环境读取（process.env）',
    file: 'packages/material/src/core/runtime.ts',
    source: 'const mode = process.env.DANCETOOL_MODE;\n',
    expectBlocked: true,
    expectLabel: 'process.env（宿主环境变量）',
  },
  {
    label: '② 标识符层面的宿主判定（isTool）',
    file: 'packages/material/src/core/model.ts',
    source: 'if (isTool) {\n  renderToolOnly();\n}\n',
    expectBlocked: true,
    expectLabel: '宿主判定标识符（isTool / isProduct 之类）',
  },
  {
    label: '② 标识符层面的宿主判定（hostKind）',
    file: 'packages/material/src/player/scene.ts',
    source: 'const kind = hostKind;\n',
    expectBlocked: true,
    expectLabel: '宿主种类标识符（hostKind / runtimeKind 之类）',
  },
  {
    label: '③ 宿主分支（按宿主取值走不同路径）',
    file: 'packages/material/src/player/player.ts',
    source: "const label = host === 'tool' ? 'tool' : 'product';\n",
    expectBlocked: true,
    expectLabel: '宿主取值分支（host === "tool" 之类）',
  },
  {
    label: '工具端专属 handle 出现在 core（JointHandle）',
    file: 'packages/material/src/core/model.ts',
    source: 'export type Handle = JointHandle;\n',
    expectBlocked: true,
    expectLabel: '工具端专属 handle（JointHandle / MarkerHandle 之类）',
  },
  {
    label: '负控制：红线注释里提到宿主判定',
    file: 'packages/material/src/core/model.ts',
    source: '// 共享层不许判断当前是工具端还是产品端\n',
    expectBlocked: false,
  },
  {
    label: '负控制：字符串里的 isTool',
    file: 'packages/material/src/core/model.ts',
    source: "const label = 'isTool';\n",
    expectBlocked: false,
  },
  {
    label: '负控制：@material/tool 子路径里的 JointHandle（合法）',
    file: 'packages/material/src/tool/index.ts',
    source: 'export interface JointHandle {\n  id: string;\n}\n',
    expectBlocked: false,
  },
  {
    label: '负控制：普通标识符 isTooling',
    file: 'packages/material/src/core/model.ts',
    source: 'const isTooling = true;\n',
    expectBlocked: false,
  },
  {
    label: '① 宿主标志位读取 · **下标形态**（globalThis[\'__IS_TOOL__\'] —— 审计 BP1）',
    file: 'packages/material/src/core/model.ts',
    source: "const __isTool = (globalThis as { __IS_TOOL__?: boolean })['__IS_TOOL__'] === true;\n",
    expectBlocked: true,
    expectLabel: '宿主标志位（__IS_TOOL__ / __IS_PRODUCT__ 之类）',
  },
  {
    label: '② 标识符层面的宿主判定 · **下标形态**（obj[\'isTool\'] —— 审计 BP1）',
    file: 'packages/material/src/core/model.ts',
    source: "if (obj['isTool']) {\n  renderToolOnly();\n}\n",
    expectBlocked: true,
    expectLabel: '宿主判定标识符（isTool / isProduct 之类）',
  },
  {
    label: '② 宿主种类标识符 · **下标形态**（obj[\'hostKind\'] —— 审计 BP1）',
    file: 'packages/material/src/player/scene.ts',
    source: "const kind = obj['hostKind'];\n",
    expectBlocked: true,
    expectLabel: '宿主种类标识符（hostKind / runtimeKind 之类）',
  },
  {
    label: '③ 宿主分支 · **下标形态**（obj[\'host\'] === \'tool\' —— 审计 BP1）',
    file: 'packages/material/src/player/player.ts',
    source: "const label = obj['host'] === 'tool' ? 'tool' : 'product';\n",
    expectBlocked: true,
    expectLabel: '宿主取值分支（host === "tool" 之类）',
  },
  {
    label: '③ 宿主取值分支 · **纯数据字符串**（"obj[\'host\'] === \'tool\'" —— 审计 BQ1）',
    file: 'packages/material/src/core/model.ts',
    source: "const doc = \"obj['host'] === 'tool'\";\n",
    expectBlocked: false,
  },
  {
    label: '③ 宿主取值分支 · **纯数据字符串**（"host === \'tool\'" —— 审计 BQ1）',
    file: 'packages/material/src/core/model.ts',
    source: "const doc = \"host === 'tool'\";\n",
    expectBlocked: false,
  },
  {
    label: '③ 宿主取值分支 · **下标形态真代码**（flags[\'env\'] === \'tool\' —— 审计 BQ1：归一只作用于代码区）',
    file: 'packages/material/src/player/player.ts',
    source: "const label = flags['env'] === 'tool' ? 'tool' : 'product';\n",
    expectBlocked: true,
    expectLabel: '宿主取值分支（host === "tool" 之类）',
  },
  {
    label: '② 宿主判定标识符 · **纯数据字符串**（"obj[\'isTool\']" —— 审计 BQ1）',
    file: 'packages/material/src/core/model.ts',
    source: "const doc = \"obj['isTool']\";\n",
    expectBlocked: false,
  },
  {
    label: '③ 宿主取值分支 · **反向形态**（字符串在前：tool === host —— 审计 §0.89.8 登记的反向漏报）',
    file: 'packages/material/src/player/player.ts',
    source: "const label = 'tool' === host ? 'tool' : 'product';\n",
    expectBlocked: true,
    expectLabel: '宿主取值分支（"tool" === host 之类）',
  },
  {
    label: '③ 宿主取值分支 · **反向形态 + 下标**（字符串在前 + flags[env] —— 审计 §0.89.8）',
    file: 'packages/material/src/player/player.ts',
    source: "const label = 'tool' === flags['env'] ? 'tool' : 'product';\n",
    expectBlocked: true,
    expectLabel: '宿主取值分支（"tool" === host 之类）',
  },
  {
    label: '③ 宿主取值分支 · **反向形态纯数据字符串**（纯数据里写着 tool === host —— 审计 BQ1 口径）',
    file: 'packages/material/src/core/model.ts',
    source: "const doc = \"'tool' === host\";\n",
    expectBlocked: false,
  },
  {
    label: '负控制：普通标识符与字符串比较（tool === kind —— 不许误报）',
    file: 'packages/material/src/core/model.ts',
    source: "const same = 'tool' === kind;\n",
    expectBlocked: false,
  },
];

/**
 * 校验三张**反例表自身**（审计 **BQ2 · P3**）。
 *
 * ⚠️ **为什么必须断言**（审计 **BQ2 · P3**）：旧实现只把三张表的 **条数打印**进 detail →
 *   **整表清空** → 门禁 ⑬ **仍然全绿** → 守门被**无声拆掉**（且**不报错**）。
 * → 现在每张表都必须：**非空** + **至少一条正例**（`expectBlocked: true`）
 *   + **至少一条负控制**（`expectBlocked: false`）。
 * ⚠️ **不写死绝对条数**（红线「不写死计数」· 审计 G4 / H9）→ 只断言**结构性质**；
 *   用例**增删**不判红（增删是常态）→ 守住的是「有没有反例」，不是「有多少条」。
 *
 * @param {Array<{ name: string, probes: Array<{ expectBlocked?: boolean }> }>} tables 反例表清单
 * @returns {string[]} 不合格项（空数组 = 合格）
 */
function validateProbeTables(tables) {
  const problems = [];
  for (const { name, probes } of tables) {
    if (!Array.isArray(probes) || probes.length === 0) {
      problems.push(`${name} 是空表`);
      continue;
    }
    if (!probes.some((probe) => probe.expectBlocked === true)) {
      problems.push(`${name} 里没有一条 expectBlocked:true 的正例`);
    }
    if (!probes.some((probe) => probe.expectBlocked === false)) {
      problems.push(`${name} 里没有一条 expectBlocked:false 的负控制`);
    }
  }
  return problems;
}

/**
 * 门禁 ⑬ 共享层红线 grep（`AGENTS.md` §4）。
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
  // ⚠️ **反例表自身必须先验**（审计 **BQ2 · P3**）：条数只被打印、不被断言 →
  //   整表清空 → 门禁 ⑬ **仍然全绿** → 守门被无声拆掉。
  const probeTableProblems = validateProbeTables([
    { name: 'SHARED_LAYER_API_PROBES（共享层禁止项反例表）', probes: SHARED_LAYER_API_PROBES },
    { name: 'HOST_UI_PROBES（工具端 UI 反例表）', probes: HOST_UI_PROBES },
    { name: 'HOST_DISCRIMINATION_PROBES（宿主判定反例表）', probes: HOST_DISCRIMINATION_PROBES },
  ]);
  if (probeTableProblems.length > 0) {
    return {
      status: 'fail',
      detail:
        '**反例表自身不合法**（门禁 ⑬ 的守门被拆掉了）：' + probeTableProblems.join('；') + ' —— ' +
        '每张反例表必须**非空** + **至少一条正例**（expectBlocked:true）+ **至少一条负控制**（expectBlocked:false）' +
        '（审计 **BQ2 · P3**：条数只被打印、不被断言 → 整表清空门禁照样全绿）。',
    };
  }
  // ⚠️ **豁免登记表先校验**（审计 AE1 / AE3）：缺字段 / 空理由 → **判红**。
  //    （旧实现：`scopeMarker` 缺省 = 整文件豁免；`reason` 完全不被校验。）
  //    两张表（色值 / 宿主判定）**同一套口径**（审计 BM9）。
  const registryProblems = [
    ...validateExemptionRegistry(COLOR_EXEMPTIONS, 'COLOR_EXEMPTIONS'),
    ...validateExemptionRegistry(SHARED_LAYER_HOST_EXEMPTIONS, 'SHARED_LAYER_HOST_EXEMPTIONS'),
    ...validateExemptionRegistry(HOST_UI_EXEMPTIONS, 'HOST_UI_EXEMPTIONS'),
  ];
  if (registryProblems.length > 0) {
    return {
      status: 'fail',
      detail:
        `豁免登记表不合法：${registryProblems.join('；')} —— ` +
        '**豁免写坏了 ≠ 豁免放宽了**：登记表缺字段必须判红，不得解释成「整文件豁免」（审计 AE1 / AE2 / AE3）。',
    };
  }
  // ⚠️ **豁免范围必须能解析**（审计 AE2 · P2）：找不到标记 → **判红**（fail-closed），
  //    不得退化成「到文件末尾」→ 那等于整文件豁免 → 红线被无声绕开而门禁照样全绿。
  const colorScopes = buildExemptionScopes(COLOR_EXEMPTIONS, 'COLOR_EXEMPTIONS');
  if (!colorScopes.ok) {
    return { status: 'fail', detail: colorScopes.detail };
  }
  const hostScopes = buildExemptionScopes(SHARED_LAYER_HOST_EXEMPTIONS, 'SHARED_LAYER_HOST_EXEMPTIONS');
  if (!hostScopes.ok) {
    return { status: 'fail', detail: hostScopes.detail };
  }
  // ⚠️ **工具端 UI 的豁免表**（第三张）—— 同样的 fail-closed 口径（缺字段 / 空理由 → 判红）。
  const hostUiScopes = buildExemptionScopes(HOST_UI_EXEMPTIONS, 'HOST_UI_EXEMPTIONS');
  if (!hostUiScopes.ok) {
    return { status: 'fail', detail: hostUiScopes.detail };
  }
  const exemptionScopes = colorScopes.scopes;
  const hostExemptionScopes = hostScopes.scopes;
  const hostUiExemptionScopes = hostUiScopes.scopes;

  const files = API_SCAN_DIRS.flatMap((dir) => collectTsFiles(dir));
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
    // ⚠️ **色值 / 线宽的豁免**（审计 AD4 / AE1 / AE2 · P2）：**默认不豁免**，只认登记表里的条目，
    //    且**范围由登记表明写**（起止标记块）→ 文件里**别处**出现色值**照样变红**。
    const exemptionScope = exemptionScopes.get(file);
    // ⚠️ **宿主判定类规则的豁免**（审计 BM9 · P2）：**另一张表**（SHARED_LAYER_HOST_EXEMPTIONS）
    //    → 色值豁免**不许**放行宿主判定，宿主判定豁免也**不许**放行色值。
    const hostExemptionScope = hostExemptionScopes.get(file);
    // ⚠️ **API 禁止项 + 宿主判定**（审计 BM9）：判据按**文件路径**决定适用范围
    //    （`src/tool` 里「工具端专属」合法 · 「读宿主」仍不合法）→ 集中在
    //    `findForbiddenHits()` 里判（反例用例与真实文件**走同一条判据**）。
    for (const hit of findForbiddenHits(raw, file)) {
      if (hit.group === 'host') {
        if (hostExemptionScope !== undefined && isExemptLine(hostExemptionScope, hit.line)) continue;
      }
      addHit(file, hit.line, { label: hit.label }, hit.rule);
    }
    if (colorFiles.includes(file)) {
      codeWithStrings.split(/\r?\n/).forEach((line, index) => {
        const lineNumber = index + 1;
        const exempt = exemptionScope !== undefined && isExemptLine(exemptionScope, lineNumber);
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
        // ⚠️ **模板插值走同一条判据**（审计 **BQ1 · P2**）：归一只作用于**代码区** +
        //   **纯数据字符串放行** → 与真实文件**同一口径**。
        const exprWithStrings = stripCommentsAndStrings(normalizeBracketAccess(expr.text).text, {
          keepStrings: true,
        });
        for (const hit of findForbiddenHits(expr.text, file, { startLine: line, wholeText: true })) {
          if (hit.group === 'host') {
            if (hostExemptionScope !== undefined && isExemptLine(hostExemptionScope, hit.line)) continue;
          }
          addHit(file, hit.line, { label: hit.label }, `模板插值：${hit.rule}`);
        }
        if (colorFiles.includes(file)) {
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

  // ── 工具端 UI（宿主侧）：**时钟** + **累加式动画**（依据段 = `AGENTS.md` §9）──
  // ⚠️ **为什么单独一族**：`tool-web` **本身就是宿主** → `fetch` / 持久化 / 写死色值 /
  //   宿主判定那几族**对它合法** → **只扫时钟与累加这两族**。
  const hostUiFiles = HOST_UI_SCAN_DIRS.filter((dir) => existsSync(join(ROOT, dir))).flatMap((dir) =>
    collectTsFiles(dir),
  );
  const hostUiHitMap = new Map();
  /**
   * 记一条工具端 UI 的命中（同键只留第一条 —— 审计 O2 的同款去重口径）。
   *
   * @param {string} file 相对仓库根的文件路径
   * @param {number} line 行号（1 起）
   * @param {{ label: string }} rule 命中的规则
   * @param {string} context 上下文说明
   */
  const addHostUiHit = (file, line, rule, context) => {
    const key = `${file}:${line}:${rule.label}`;
    if (!hostUiHitMap.has(key)) hostUiHitMap.set(key, `${file}:${line} ${rule.label}（${context}）`);
  };
  for (const file of hostUiFiles) {
    const raw = readFileSync(join(ROOT, file), 'utf8');
    const scope = hostUiExemptionScopes.get(file);
    for (const hit of findHostUiForbiddenHits(raw)) {
      if (scope !== undefined && isExemptLine(scope, hit.line)) continue;
      addHostUiHit(file, hit.line, { label: hit.label }, hit.rule);
    }
    // ⚠️ **模板插值单独再扫一遍**（审计 N4 的同款理由：模板整段被替换为空 → 插值里的违规看不见；
    //    **漏报方向比误报方向危险** —— 本项目的老教训）。
    const templates = [];
    stripCommentsAndStrings(raw, { collectTemplates: templates });
    for (const template of templates) {
      const templateStartLine = raw.slice(0, template.index).split('\n').length;
      for (const expr of extractTemplateInterpolations(template.text)) {
        const line = templateStartLine + template.text.slice(0, expr.offset).split('\n').length - 1;
        const exprCode = stripCommentsAndStrings(normalizeBracketAccess(expr.text).text);
        for (const hit of matchHostUiRules(exprCode)) {
          if (scope !== undefined && isExemptLine(scope, line)) continue;
          addHostUiHit(file, line, { label: hit.label }, `模板插值：${hit.rule}`);
        }
      }
    }
  }
  const hostUiHitList = [...hostUiHitMap.values()];
  if (hostUiHitList.length > 0) {
    const shown = hostUiHitList.slice(0, 10).join('、');
    const more = hostUiHitList.length > 10 ? ` 等共 ${hostUiHitList.length} 处` : '';
    return {
      status: 'fail',
      detail:
        `工具端 UI 出现「时钟 / 累加」禁令（依据段 = AGENTS.md §9）：${shown}${more} —— ` +
        '动画状态必须由 t 推导、时钟由宿主注入；确实无法表达时走**登记制豁免**（HOST_UI_EXEMPTIONS）。',
    };
  }

  // ⚠️ **反例用例自带**（审计 **BM9 · P2**）：宿主判定禁令的判据必须**真的挡住**下面几种写法
  //    → 判据被改弱（哪怕只删掉一条分支）→ **门禁当场变红**（不靠「读文档说通过」）。
  const probeFailures = [];
  for (const probe of HOST_DISCRIMINATION_PROBES) {
    const probeHits = findForbiddenHits(probe.source, probe.file);
    const blocked = probeHits.length > 0;
    if (blocked !== probe.expectBlocked) {
      probeFailures.push(
        `${probe.label} 期望${probe.expectBlocked ? '判红' : '放行'}，实际${blocked ? '判红' : '放行'}`,
      );
      continue;
    }
    if (probe.expectLabel === undefined) continue;
    const labels = probeHits.map((hit) => hit.label);
    if (!labels.includes(probe.expectLabel)) {
      probeFailures.push(
        `${probe.label} 期望由「${probe.expectLabel}」抓住，实际命中：${labels.join('、') || '（无）'}`,
      );
    }
  }
  if (probeFailures.length > 0) {
    return {
      status: 'fail',
      detail:
        '**反例用例失败**（门禁 ⑬ 的宿主判定判据被改弱了）：' + probeFailures.join('；') + ' —— ' +
        '共享层不许「判断当前是工具端还是产品端」，也不许「只有工具端才用的分支」留在 core / player' +
        '（AGENTS.md §4 / R10）；这些写法必须挡住（审计 **BM9 · P2**）。',
    };
  }

  // ⚠️ **反例用例自带**（审计 **BP1 · P2**）：共享层禁止项的判据必须**真的挡住**
  //    「**裸形态**」与「**下标形态**」两族写法 —— 判据被改弱（例如把通用归一改回
  //    **只认时钟**）→ **门禁当场变红**（不靠「读文档说通过」）。
  const sharedApiProbeFailures = [];
  for (const probe of SHARED_LAYER_API_PROBES) {
    const probeHits =
      probe.scan === 'color'
        ? findSharedLayerColorHits(stripCommentsAndStrings(probe.source, { keepStrings: true }))
        : findForbiddenHits(probe.source, probe.file);
    const blocked = probeHits.length > 0;
    if (blocked !== probe.expectBlocked) {
      sharedApiProbeFailures.push(
        `${probe.label} 期望${probe.expectBlocked ? '判红' : '放行'}，实际${blocked ? '判红' : '放行'}`,
      );
      continue;
    }
    if (probe.expectLabel === undefined) continue;
    const labels = probeHits.map((hit) => hit.label);
    if (!labels.includes(probe.expectLabel)) {
      sharedApiProbeFailures.push(
        `${probe.label} 期望由「${probe.expectLabel}」抓住，实际命中：${labels.join('、') || '（无）'}`,
      );
    }
  }
  if (sharedApiProbeFailures.length > 0) {
    return {
      status: 'fail',
      detail:
        '**反例用例失败**（门禁 ⑬ 的共享层禁止项判据被改弱了）：' + sharedApiProbeFailures.join('；') + ' —— ' +
        '共享层不许出现 fetch / 持久化 / Math.random / 时钟自取 / 写死色值（AGENTS.md §4 / R8）；' +
        '**裸形态与下标形态同族**（审计 **BP1 · P2**）→ 换个写法就绕过去 = 守门失效。',
    };
  }

  // ⚠️ **反例用例自带**（审计 §0.84 前置清单第 1 条）：工具端 UI 的判据必须**真的挡住**
  //    「读时钟」与「累加式动画」→ 判据被改弱（哪怕只删掉一条分支）→ **门禁当场变红**。
  const hostUiProbeFailures = [];
  for (const probe of HOST_UI_PROBES) {
    const probeHits = findHostUiForbiddenHits(probe.source);
    const blocked = probeHits.length > 0;
    if (blocked !== probe.expectBlocked) {
      hostUiProbeFailures.push(
        `${probe.label} 期望${probe.expectBlocked ? '判红' : '放行'}，实际${blocked ? '判红' : '放行'}`,
      );
      continue;
    }
    if (probe.expectLabel === undefined) continue;
    const labels = probeHits.map((hit) => hit.label);
    if (!labels.includes(probe.expectLabel)) {
      hostUiProbeFailures.push(
        `${probe.label} 期望由「${probe.expectLabel}」抓住，实际命中：${labels.join('、') || '（无）'}`,
      );
    }
  }
  if (hostUiProbeFailures.length > 0) {
    return {
      status: 'fail',
      detail:
        '**反例用例失败**（门禁 ⑬ 的工具端 UI 判据被改弱了）：' + hostUiProbeFailures.join('；') + ' —— ' +
        '工具端 UI 不许自取时钟（performance.now / Date.now / new Date()）、不许累加式推进动画状态' +
        '（依据段 = AGENTS.md §9 · 常见陷阱 Checklist → 渲染的前两条）。',
    };
  }

  const hostRuleCount = SHARED_LAYER_FORBIDDEN.filter((rule) => rule.group === 'host').length;
  const allExemptions = [...COLOR_EXEMPTIONS, ...SHARED_LAYER_HOST_EXEMPTIONS];
  return {
    status: 'pass',
    detail:
      `共享层未出现红线禁止项（API 禁止项扫描 ${files.length} 个文件：${API_SCAN_DIRS.join('、')}；` +
      `色值 / 线宽扫描 ${colorFiles.length} 个文件：${COLOR_SCAN_DIRS.join('、')}；` +
      `宿主判定禁令 ${hostRuleCount} 条（自带反例用例 ${HOST_DISCRIMINATION_PROBES.length} 条 · 审计 BM9）；` +
      `共享层禁止项自带反例用例 ${SHARED_LAYER_API_PROBES.length} 条（**裸形态 + 下标形态**同族 · 审计 BP1）；` +
      `显式豁免 ${COLOR_EXEMPTIONS.length} 条（色值）+ ${SHARED_LAYER_HOST_EXEMPTIONS.length} 条（宿主判定）` +
      `（范围由登记表明写）：` +
      `${allExemptions.map((item) => item.file).join('、') || '（无）'}）。` +
      `工具端 UI（宿主侧）未出现「时钟 / 累加」禁令（扫描 ${hostUiFiles.length} 个文件：${HOST_UI_SCAN_DIRS.join('、')}；` +
      `依据段 = AGENTS.md §9「常见陷阱 Checklist → 渲染」前两条；` +
      `自带反例用例 ${HOST_UI_PROBES.length} 条；显式豁免 ${HOST_UI_EXEMPTIONS.length} 条）。`,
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
  return collectModuleDependenciesFromSource(readFileSync(join(ROOT, file), 'utf8'));
}

/**
 * 从**源码文本**收集运行期依赖（相对模块 / 裸包名 / JSON 文件 / 原始说明符）。
 *
 * ⚠️ **为什么拆出「源码」版本**（审计 AF1 · P2）：门禁要能对**合成源码**跑判据
 *   （反例用例：塞工具端 import / 塞第三方包 → 必须判红）→ 判据不能绑死在磁盘文件上。
 *
 * @param {string} raw 源码文本
 * @returns {{ relative: string[], packages: string[], jsonFiles: string[], specifiers: string[] }}
 */
function collectModuleDependenciesFromSource(raw) {
  // ⚠️ **剥注释、保留字符串**（模块说明符就在字符串里）。
  const code = stripCommentsAndStrings(raw, { keepStrings: true });
  const relativeDeps = [];
  const packages = [];
  const jsonFiles = [];
  // ⚠️ **原始说明符**（含子路径）：裸包名会把 `@material/material/core/validate` 压成
  //   `@material/material` → 子路径信息丢失 → 无法按 exports 映射**跨子路径追依赖**（审计 Z3）。
  const specifiers = [];

  /**
   * 记一条依赖。
   *
   * @param {string} specifier 模块说明符
   */
  const record = (specifier) => {
    if (specifier === '') return;
    specifiers.push(specifier);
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
  return { relative: relativeDeps, packages, jsonFiles, specifiers };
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
 * ⚠️ **跨包 / 跨子路径追依赖**（审计 **Z3 · P3**）：旧实现只追**相对路径**，
 *   裸包说明符只**记名字**不**继续遍历** → `@material/material/core/model` 里写一行
 *   `import '@material/material/core/validate'`（带 ajv 的校验层）→
 *   「core/model 的可达集不含 ajv」这条保证**当场失真**，而门禁**照样全绿**。
 * → 现在：**workspace 内部的裸包说明符**按该包的 `exports` 映射解析成文件并**继续遍历**。
 *
 * @param {string} entryFile 入口文件（相对仓库根）
 * @param {{ name: string, dir: string, manifest: Record<string, unknown> }[]} [workspacePackages]
 *   workspace 包清单（跨包解析用；缺省 = 不追裸包说明符）
 * @returns {{ files: string[], packages: { name: string, from: string }[], jsonFiles: { file: string, from: string }[] }}
 */
function collectReachableModules(entryFile, workspacePackages = []) {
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
    // ⚠️ **跨包 / 跨子路径追依赖**（审计 Z3）：裸包说明符若指向 workspace 内部的包 →
    //   按它的 `exports` 映射解析成文件 → **继续遍历**（否则可达集的保证可被一行 import 绕过）。
    for (const specifier of deps.specifiers) {
      if (specifier.startsWith('.')) continue;
      const resolved = resolveWorkspaceSpecifier(specifier, workspacePackages);
      if (resolved === null) continue;
      if (!queue.includes(resolved)) queue.push(resolved);
    }
    for (const json of deps.jsonFiles) {
      jsonFiles.push({ file: json, from: current });
    }
  }
  return { files, packages, jsonFiles };
}

/**
 * 列出 **workspace 包**（从 workspace 配置推导 —— **不手写包名**，审计 K1 的教训）。
 *
 * @returns {{ name: string, dir: string, manifest: Record<string, unknown> }[]}
 */
function loadWorkspacePackages() {
  const list = run('pnpm ls -r --depth -1 --json', { quiet: true });
  if (!list.ok) return [];
  let packages;
  try {
    packages = JSON.parse(list.output);
  } catch {
    return [];
  }
  const out = [];
  for (const pkg of packages) {
    if (typeof pkg?.name !== 'string' || typeof pkg?.path !== 'string') continue;
    // 根包自己的脚本是**聚合入口** → 必须跳过。
    if (resolve(pkg.path) === ROOT) continue;
    let manifest;
    try {
      manifest = JSON.parse(readFileSync(join(pkg.path, 'package.json'), 'utf8'));
    } catch {
      continue;
    }
    out.push({
      name: pkg.name,
      dir: relative(ROOT, pkg.path).split('\\').join('/'),
      manifest,
    });
  }
  return out;
}

/**
 * 把一个**workspace 内部**的裸包说明符解析成仓库内的文件（走该包的 `exports` 映射）。
 *
 * ⚠️ **只认 `exports`** —— 那是包的**公开面**；没登记的子路径**解析不到**（= 消费者也 import 不到）。
 *
 * @param {string} specifier 模块说明符（如 `@material/material/core/model`）
 * @param {{ name: string, dir: string, manifest: Record<string, unknown> }[]} workspacePackages
 * @returns {string | null} 相对仓库根的文件路径（解析不到 = null）
 */
function resolveWorkspaceSpecifier(specifier, workspacePackages) {
  for (const pkg of workspacePackages) {
    if (specifier !== pkg.name && !specifier.startsWith(pkg.name + '/')) continue;
    const exportsMap = pkg.manifest.exports ?? {};
    const subpath = specifier === pkg.name ? '.' : '.' + specifier.slice(pkg.name.length);
    const target = exportsMap[subpath];
    if (target === undefined) return null;
    const file = typeof target === 'string' ? target : target.default ?? target.types;
    if (typeof file !== 'string') return null;
    return join(pkg.dir, file).split('\\').join('/');
  }
  return null;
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
 * 取一个模块说明符的**包名**（`@scope/name/sub` → `@scope/name`；`three/x` → `three`）。
 *
 * @param {string} specifier 模块说明符
 * @returns {string} 包名
 */
function packageNameOf(specifier) {
  const parts = specifier.split('/');
  if (specifier.startsWith('@')) return parts.slice(0, 2).join('/');
  return parts[0] ?? specifier;
}

/**
 * 判断一条**运行期依赖**是否越界（`AGENTS.md` §4）。
 *
 * ⚠️ **白名单判据**（审计 AF1 · P2）—— 三类说明符分别判：
 *   ① **相对路径** → 解析成文件 → 必须落在「player / 产品端目录 ∪ 无 ajv 的 core 家」内
 *      （**工具端代码（`@material/tool`）因此进不来**）；
 *   ② **workspace 内部的裸包说明符** → 只准 `@material/material/core/model`；
 *   ③ **第三方包** → 只准 `three`。
 *
 * @param {string} file 引入方（相对仓库根）
 * @param {string} specifier 原始说明符
 * @param {string} packageName 说明符的包名（第三方判定用）
 * @param {{ allowedFiles: Set<string>, workspacePackageNames: Set<string>, allowedPackages: string[], allowedSpecifiers: string[] }} context
 * @returns {string | null} 违规说明（null = 合规）
 */
function judgeRuntimeDependency(file, specifier, packageName, context) {
  if (specifier.startsWith('.')) {
    const resolved = resolveRelativeModule(file, specifier);
    if (resolved === null) return null; // 解析不到（路径拼错）—— 由类型检查负责
    if (context.allowedFiles.has(resolved)) return null;
    // ⚠️ **静态资源**（样式表）**不是**「运行期依赖」：产品端要 import 自己的 CSS
    //   （`web/src/main.tsx` → `./app/app.css`）→ 它既不是第三方包，也不是共享层代码。
    //   → 只放行**本侧目录内**的样式文件（共享层不许带样式）。
    if (isAllowedAsset(resolved, context.assetRoots)) return null;
    return (
      `${file} 相对路径依赖 ${specifier} → ${resolved} —— 越界：` +
      '不在「本侧目录 ∪ 共享层（player / 无 ajv 的 core 家）」内（工具端专有代码不得进共享层，AGENTS.md §4）'
    );
  }
  if (context.workspacePackageNames.has(packageName)) {
    if (context.allowedSpecifiers.includes(specifier)) return null;
    return (
      `${file} import 了 ${specifier} —— 这一侧只准 import ` +
      `${context.allowedSpecifiers.join(' / ')}（AGENTS.md §4 / R10）`
    );
  }
  if (context.allowedPackages.includes(packageName)) return null;
  return (
    `${file} import 了第三方包 ${packageName} —— 这一侧的运行期依赖白名单 = ` +
    `{${context.allowedPackages.join(', ')}}（AGENTS.md §4：共享层只允许依赖 three + @material/core）`
  );
}

/**
 * 判断一个文件的**全部运行期依赖**是否越界。
 *
 * @param {string} file 相对仓库根的文件路径
 * @param {Parameters<typeof judgeRuntimeDependency>[3]} context 判定上下文
 * @param {string} [source] 源码文本（缺省 = 从磁盘读；反例用例用合成源码）
 * @returns {string[]} 违规说明（空数组 = 合规）
 */
function judgeImports(file, context, source) {
  const deps =
    source === undefined
      ? collectModuleDependencies(file)
      : collectModuleDependenciesFromSource(source);
  const violations = [];
  for (const specifier of deps.relative) {
    const violation = judgeRuntimeDependency(file, specifier, '', context);
    if (violation !== null) violations.push(violation);
  }
  for (const specifier of deps.specifiers) {
    if (specifier.startsWith('.')) continue;
    const packageName = packageNameOf(specifier);
    const violation = judgeRuntimeDependency(file, specifier, packageName, context);
    if (violation !== null) violations.push(violation);
  }
  return violations;
}

/**
 * **反例用例**（审计 **AF1 · P2**）—— 白名单判据必须**真的挡住**下面几种写法。
 *
 * ⚠️ 它们**每次跑门禁都会执行** → 判据被改弱（哪怕只删掉一个分支）→ **门禁当场变红**。
 * ⚠️ 探针文件路径取 player 目录下的一个**虚拟**文件（不落盘）→ 相对路径按**路径**解析。
 */
const IMPORT_BOUNDARY_PROBES = [
  { label: '工具端子路径（裸包名）', specifier: '@material/material/tool', expectBlocked: true },
  { label: '工具端相对路径', specifier: '../tool/index.js', expectBlocked: true },
  { label: '第三方包 gsap', specifier: 'gsap', expectBlocked: true },
  { label: '第三方包 zustand', specifier: 'zustand', expectBlocked: true },
  { label: 'UI 框架 react', specifier: 'react', expectBlocked: true },
  { label: '白名单内的 three', specifier: 'three', expectBlocked: false },
  { label: '准许的 core 子路径', specifier: '@material/material/core/model', expectBlocked: false },
];

/** 反例用例的**虚拟文件**路径（在 player 目录下 → 相对路径按 player 的目录解析）。 */
const IMPORT_BOUNDARY_PROBE_FILE = 'packages/material/src/player/zz-import-probe.ts';

/**
 * **产品端侧**的反例用例（审计 **AG1 · P2** 的整改配套）。
 *
 * ⚠️ **为什么产品端要单列一张表**：产品端的白名单与共享层**不同**（AG1）→
 *   共享层那张表**不能**拿来判产品端（`react` 在共享层必须红、在产品端必须绿）。
 * → 产品端这张表**自带反例**：换个第三方库（gsap）、伸手进工具端代码 → **必须判红**；
 *   而共享渲染器 / 读包路径 / 自己的 UI 框架 → **必须放行**。
 */
const PRODUCT_IMPORT_BOUNDARY_PROBES = [
  { label: '工具端子路径（裸包名）', specifier: '@material/material/tool', expectBlocked: true },
  { label: '工具端相对路径', specifier: '../../../packages/material/src/tool/index.js', expectBlocked: true },
  { label: '第三方包 gsap', specifier: 'gsap', expectBlocked: true },
  { label: '第三方包 zustand', specifier: 'zustand', expectBlocked: true },
  { label: '共享渲染器', specifier: '@material/material/player', expectBlocked: false },
  { label: '读包路径', specifier: '@material/material/core/model', expectBlocked: false },
  { label: '产品端自己的 UI 框架', specifier: 'react', expectBlocked: false },
];

/** 产品端侧反例用例的**虚拟文件**路径（在 `web/src/` 下 → 相对路径按**路径**解析）。 */
const PRODUCT_IMPORT_BOUNDARY_PROBE_FILE = 'web/src/zz-import-probe.ts';

/**
 * 门禁 ⑭ 共享层导入边界（审计 X6 / Y2 / **AF1 · P2**）。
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
  // ⚠️ **反例表自身必须先验**（审计 **BR1 · P3**）：这张表的**条数只被打印、不被断言**
  //   → 整表清空 → 门禁 ⑭ **仍然全绿** → 「共享层不得 import 第三方包」的守门被**无声拆掉**。
  const importProbeTableProblems = validateProbeTables([
    { name: 'IMPORT_BOUNDARY_PROBES（导入边界反例表）', probes: IMPORT_BOUNDARY_PROBES },
    { name: 'PRODUCT_IMPORT_BOUNDARY_PROBES（产品端侧导入边界反例表）', probes: PRODUCT_IMPORT_BOUNDARY_PROBES },
  ]);
  if (importProbeTableProblems.length > 0) {
    return {
      status: 'fail',
      detail:
        '**导入边界反例表自身不合法**（门禁 ⑭ 的守门被拆掉了）：' + importProbeTableProblems.join('；') + ' —— ' +
        '这张表必须**非空** + **至少一条正例**（expectBlocked:true）+ **至少一条负控制**（expectBlocked:false）' +
        '（审计 **BR1 · P3**：整表清空 → 门禁 ⑭ 照样全绿 → 共享层 import 第三方包不会被发现）。',
    };
  }
  // ⚠️ **跨包 / 跨子路径追依赖**（审计 Z3 · P3）：裸包说明符指向 workspace 内部时，
  //   按该包的 exports 映射解析成文件并**继续遍历** → 「可达集不含 ajv」不再能被一行 import 绕过。
  const workspacePackages = loadWorkspacePackages();
  // ① 无 ajv 入口的可达集。
  const graph = collectReachableModules(CORE_MODEL_ENTRY, workspacePackages);
  /** 「无 ajv 的 core 家」= core/model 的可达集（player / 产品端只准落在这里或自己的目录）。 */
  const homeGraph = graph;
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
  // ② player / 产品端的**运行期依赖白名单**（审计 **AF1 · P2**）。
  //    ⚠️ **相对路径也走可达图**（不能只看裸包名）→ 工具端代码（`@material/tool`）进不来。
  const workspacePackageNames = new Set(workspacePackages.map((pkg) => pkg.name));
  const homeFiles = new Set(homeGraph.files);
  const playerFiles = collectTsFiles('packages/material/src/player');
  const webFiles = PRODUCT_RUNTIME_DIRS.filter((dir) => existsSync(join(ROOT, dir))).flatMap((dir) =>
    collectTsFiles(dir),
  );
  const scanned = [];
  const violations = [];
  // ⚠️ **两侧的白名单不同**（审计 **AG1 · P2**）：共享层（player）只准 three + core/model；
  //   产品端是**应用** → 准许共享渲染器（`@material/material/player`）+ 自己的 UI 框架。
  const sides = [
    {
      label: 'player',
      files: playerFiles,
    },
    {
      label: '产品端',
      files: webFiles,
    },
  ];
  // ⚠️ **谁家的文件，按谁家的白名单判**（审计 **AG1 · P2** 的判定分支）。
  //   · 共享层（player + core 的无 ajv 家）：只准 three + `@material/material/core/model`；
  //   · 产品端（**应用**）：准许共享渲染器（`@material/material/player`）+ 自己的 UI 框架。
  // ⚠️ **为什么必须按文件归属判**：产品端的可达图会**走进共享层源码**
  //   （`@material/material/player` 的 exports 映射指向源码）→
  //   若拿产品端的白名单去判共享层文件 → 共享层的 `./transport.js` 这类**内部相对路径**
  //   会被判成越界（**假红**，且必然发生）；
  //   反过来若拿共享层的白名单判产品端文件 → 产品端自己的 UI 框架（react）会被判红（**也假红**）。
  const sharedContext = {
    allowedFiles: new Set([...playerFiles, ...homeFiles]),
    workspacePackageNames,
    allowedPackages: SHARED_LAYER_ALLOWED_PACKAGES,
    allowedSpecifiers: PLAYER_ALLOWED_CORE_SPECIFIERS,
    assetRoots: [],
  };
  const productContext = {
    // ⚠️ **含共享层源码**：产品端**本来就该**用共享渲染器（R10）→ 相对路径引它不算越界。
    allowedFiles: new Set([...webFiles, ...playerFiles, ...homeFiles]),
    workspacePackageNames,
    allowedPackages: PRODUCT_ALLOWED_PACKAGES,
    allowedSpecifiers: PRODUCT_ALLOWED_SHARED_SPECIFIERS,
    assetRoots: PRODUCT_RUNTIME_DIRS.map((dir) => dir.replace(/\/$/, '') + '/'),
  };
  const judged = new Set();
  for (const side of sides) {
    if (side.files.length === 0) continue;
    for (const entry of side.files) {
      const graph = collectReachableModules(entry, workspacePackages);
      for (const file of graph.files) {
        if (judged.has(file)) continue;
        judged.add(file);
        scanned.push(file);
        const context = isProductRuntimeFile(file) ? productContext : sharedContext;
        for (const violation of judgeImports(file, context)) violations.push(violation);
      }
    }
  }
  if (violations.length > 0) {
    return {
      status: 'fail',
      detail:
        '共享层 / 产品端的**运行期依赖越过白名单**：' + violations.join('、') + ' —— ' +
        '白名单：共享层 = {' + SHARED_LAYER_ALLOWED_PACKAGES.join(', ') + '} + ' +
        PLAYER_ALLOWED_CORE_SPECIFIERS.join(' / ') +
        '；产品端 = {' + PRODUCT_ALLOWED_PACKAGES.join(', ') + '} + ' +
        PRODUCT_ALLOWED_SHARED_SPECIFIERS.join(' / ') +
        '（AGENTS.md §4；审计 AF1 / AG1）。',
    };
  }

  // ②' **反例用例自带**（审计 AF1 · P2）：白名单判据必须**真的挡住**那几种写法。
  const probeContext = {
    allowedFiles: new Set([...playerFiles, ...homeFiles]),
    workspacePackageNames,
    allowedPackages: SHARED_LAYER_ALLOWED_PACKAGES,
    allowedSpecifiers: PLAYER_ALLOWED_CORE_SPECIFIERS,
    assetRoots: [],
  };
  const probeFailures = [];
  for (const probe of IMPORT_BOUNDARY_PROBES) {
    const source = `import '${probe.specifier}';\n`;
    const blocked = judgeImports(IMPORT_BOUNDARY_PROBE_FILE, probeContext, source).length > 0;
    if (blocked !== probe.expectBlocked) {
      probeFailures.push(
        `${probe.label}（${probe.specifier}）期望${probe.expectBlocked ? '判红' : '放行'}，实际${blocked ? '判红' : '放行'}`,
      );
    }
  }
  if (probeFailures.length > 0) {
    return {
      status: 'fail',
      detail:
        '**反例用例失败**（门禁 ⑭ 的白名单判据被改弱了）：' + probeFailures.join('；') + ' —— ' +
        '这些写法必须挡住（审计 AF1 · P2）：共享层不得 import 工具端代码，也不得 import 任意第三方包。',
    };
  }

  // ②'' **产品端侧**的反例用例（审计 **AG1 · P2** 的整改配套）。
  //   ⚠️ **产品端的白名单与共享层不同** → 共享层那张表**不能**拿来判产品端
  //   （`react` 在共享层必须红、在产品端必须绿）→ 单列一张表，逐条跑。
  const productProbeContext = {
    allowedFiles: new Set([...webFiles, ...playerFiles, ...homeFiles]),
    workspacePackageNames,
    allowedPackages: PRODUCT_ALLOWED_PACKAGES,
    allowedSpecifiers: PRODUCT_ALLOWED_SHARED_SPECIFIERS,
    assetRoots: PRODUCT_RUNTIME_DIRS.map((dir) => dir.replace(/\/$/, '') + '/'),
  };
  const productProbeFailures = [];
  for (const probe of PRODUCT_IMPORT_BOUNDARY_PROBES) {
    const source = `import '${probe.specifier}';\n`;
    const blocked = judgeImports(PRODUCT_IMPORT_BOUNDARY_PROBE_FILE, productProbeContext, source).length > 0;
    if (blocked !== probe.expectBlocked) {
      productProbeFailures.push(
        `${probe.label}（${probe.specifier}）期望${probe.expectBlocked ? '判红' : '放行'}，实际${blocked ? '判红' : '放行'}`,
      );
    }
  }
  if (productProbeFailures.length > 0) {
    return {
      status: 'fail',
      detail:
        '**产品端侧的反例用例失败**（门禁 ⑭ 的产品端白名单判据被改弱了）：' +
        productProbeFailures.join('；') + ' —— ' +
        '产品端**必须**挡住：工具端专属代码与未登记的第三方包（审计 AG1 · P2）。',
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
      '导入边界合规：' + CORE_MODEL_ENTRY + ' 的可达集（' + graph.files.length + ' 个模块）不含 ajv / schema JSON' +
      '（**跨子路径追依赖**）；player / 产品端扫了 ' + scanned.length + ' 个文件，运行期依赖 ⊆ {' +
      SHARED_LAYER_ALLOWED_PACKAGES.join(', ') + '} + ' + PLAYER_ALLOWED_CORE_SPECIFIERS.join(' / ') +
      '（**相对路径也走可达图** → 工具端代码进不来；**反例用例自带**且全过）；朝向原语都有无 ajv 的家（' +
      webNote + '）。',
  };
}

/**
 * 门禁 ⑮ 包 `exports` 映射完整性（静态核对 —— 与缓存无关 · **全部 workspace 包**）。
 *
 * ⚠️ **为什么要有它**（审计 Y8）：X7 的消费者守门在 vitest 的**热 fs 模块缓存**下会被掩盖
 *   （exports 映射改坏 → 本地照样绿）→ 本地失去预警，坏映射随提交进仓。
 *   → 这里**静态**核对 `exports` 的每个目标文件**存在** —— **与任何缓存无关**。
 *
 * ⚠️ **必须覆盖全部 workspace 包**（审计 **Z4 · P3**）：旧实现把包根**写死**成
 *   `packages/material` → 新增的包（`web/` 产品端落地后就是）**完全不在守门范围**。
 *   → 现在按 workspace 配置**推导**包清单。
 *
 * ⚠️ **反向核对**（审计 Z4）：「漏一个子路径 = 一个洞」→ 包内每个 `src` 子目录下的
 *   `index.ts` 都必须**登记**在 `exports` 映射里；且 **exports 不得指向别的包**的目标。
 *
 * @returns {StepResult}
 */
function stepExportsMap() {
  const workspacePackages = loadWorkspacePackages();
  if (workspacePackages.length === 0) {
    return {
      status: 'fail',
      detail: '列不出 workspace 包（`pnpm ls -r --depth -1 --json` 失败）—— 无法核对 exports 映射（审计 Z4）。',
    };
  }
  const missing = [];
  const foreign = [];
  const unregistered = [];
  const notes = [];
  let checked = 0;
  let subpathCount = 0;
  for (const pkg of workspacePackages) {
    const exportsMap = pkg.manifest.exports;
    if (exportsMap === undefined || exportsMap === null) {
      // **应用包**（没有 exports 映射）—— 不是门禁对象，但要**可见**（别让人以为它被漏检）。
      notes.push(pkg.name + '（应用包，无 exports 映射）');
      continue;
    }
    const subpaths = Object.keys(exportsMap);
    if (subpaths.length === 0) {
      missing.push(pkg.name + ' 的 exports 映射为空');
      continue;
    }
    subpathCount += subpaths.length;
    const targets = new Set();
    for (const [subpath, target] of Object.entries(exportsMap)) {
      const conditions = typeof target === 'string' ? { default: target } : target;
      for (const [condition, file] of Object.entries(conditions)) {
        if (typeof file !== 'string' || !file.startsWith('.')) continue;
        checked += 1;
        const full = join(ROOT, pkg.dir, file);
        if (!existsSync(full)) {
          missing.push(pkg.name + ' ' + subpath + '（' + condition + '）→ ' + file);
          continue;
        }
        // ⚠️ **exports 不得指向别的包**（审计 Z4）：否则「按包名导入」会拉到**另一个包**的文件。
        const rel = relative(ROOT, full).split('\\').join('/');
        if (!rel.startsWith(pkg.dir + '/')) {
          foreign.push(pkg.name + ' ' + subpath + '（' + condition + '）→ ' + file + '（指向包外）');
          continue;
        }
        targets.add(rel);
      }
    }
    // ⚠️ **反向核对**：每个 `src/**/index.ts` 都必须登记在 exports 里（漏一个子路径 = 一个洞）。
    for (const entry of collectTsFiles(join(pkg.dir, 'src'))) {
      if (!entry.endsWith('/index.ts')) continue;
      if (!targets.has(entry)) {
        unregistered.push(pkg.name + ' 的 ' + entry + ' 未登记在 exports 映射里');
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
  if (foreign.length > 0) {
    return {
      status: 'fail',
      detail:
        'exports 映射指向**别的包**的目标：' + foreign.join('、') + ' —— ' +
        '按包名导入会拉到另一个包的文件（审计 Z4）。',
    };
  }
  if (unregistered.length > 0) {
    return {
      status: 'fail',
      detail:
        '**反向核对失败**：' + unregistered.join('、') + ' —— 每个入口文件都必须登记在 exports 映射里' +
        '（漏一个子路径 = 一个洞；审计 Z4）。',
    };
  }
  return {
    status: 'pass',
    detail:
      `exports 映射完整（${workspacePackages.length} 个 workspace 包，${subpathCount} 条子路径，核对 ` +
      `${checked} 个目标文件，全部存在且都在本包内；反向核对：每个 src/**/index.ts 均已登记` +
      (notes.length > 0 ? '；' + notes.join('、') : '') + '）。',
  };
}

/**
 * ⑲' 门禁 ⑯ 共享层运行期依赖清单（`package.json` 的 `dependencies` ⊆ 登记集合）。
 *
 * ⚠️ **此前没有任何门禁读 `dependencies`**（审计 **AF1 · P2**）：⑮ 只读 `exports`
 *   → 「共享层只允许依赖 three + @material/core」这条红线在门禁层**没有牙**。
 *
 * ⚠️ **两条判据**：
 *   ① 声明的 `dependencies` ⊆ **登记集合**（AGENTS.md §4 的白名单口径）；
 *   ② 源码里**实际 import 的**外部包 ⊆ **已声明的** `dependencies`
 *      （漏声明 → 本地门禁绿、运行时才炸）。
 *
 * @returns {StepResult}
 */
function stepSharedLayerDependencies() {
  const manifestPath = join(ROOT, SHARED_LAYER_PACKAGE_DIR, 'package.json');
  let manifest;
  try {
    manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
  } catch (error) {
    return {
      status: 'fail',
      detail: '读取 ' + manifestPath + ' 失败 —— 无法核对运行期依赖清单：' + String(error),
    };
  }
  const dependencies = manifest.dependencies ?? {};
  const declared = Object.keys(dependencies);
  const extra = declared.filter((name) => !SHARED_LAYER_REGISTERED_DEPENDENCIES.includes(name));
  if (extra.length > 0) {
    return {
      status: 'fail',
      detail:
        `共享层包的 \`dependencies\` 越出登记集合：${extra.join('、')} —— ` +
        `登记集合 = {${SHARED_LAYER_REGISTERED_DEPENDENCIES.join(', ')}}（AGENTS.md §4 的白名单口径）；` +
        '新增运行期依赖必须**先改红线口径**（AGENTS.md §11 的顺序），不得直接往 manifest 里加。',
    };
  }

  const workspacePackages = loadWorkspacePackages();
  const workspacePackageNames = new Set(workspacePackages.map((pkg) => pkg.name));
  // ⚠️ **三个子路径都要进可达图**（审计 **BM2** · AG2 的另一半）：
  //   `src/tool` 原先**不在**扫描范围内 → 它 import 的第三方包**无人守**。
  const entries = [
    CORE_INDEX_ENTRY,
    'packages/material/src/player/index.ts',
    'packages/material/src/tool/index.ts',
  ];
  const imported = new Set();
  for (const entry of entries) {
    if (!existsSync(join(ROOT, entry))) continue;
    const graph = collectReachableModules(entry, workspacePackages);
    for (const item of graph.packages) {
      if (workspacePackageNames.has(item.name)) continue;
      imported.add(item.name);
    }
  }
  const undeclared = [...imported].filter((name) => !declared.includes(name));
  if (undeclared.length > 0) {
    return {
      status: 'fail',
      detail:
        `共享层源码 import 了**未声明**的依赖：${undeclared.join('、')} —— ` +
        '依赖清单与源码不一致 → 运行时才炸（门禁必须反映真实依赖）。',
    };
  }
  return {
    status: 'pass',
    detail:
      `共享层运行期依赖清单合规：声明 ${declared.length} 个（${declared.join('、') || '（无）'}）⊆ 登记集合 ` +
      `{${SHARED_LAYER_REGISTERED_DEPENDENCIES.join(', ')}}；源码实际 import 的外部包 ${imported.size} 个` +
      `（${[...imported].join('、') || '（无）'}）全部已声明。`,
  };
}

/**
 * 取一道门禁**落在哪个任务**（从 note 里读 `T<数字>`；取**最后一个**匹配 —— note 里常先提前置任务）。
 *
 * @param {{ note?: string }} gate 门禁条目
 * @returns {string} 任务号（读不到 = `（未注明）`）
 */
function landingTaskOf(gate) {
  const all = [...(gate.note ?? '').matchAll(/T\d+/g)];
  const last = all[all.length - 1];
  return last === undefined ? '（未注明）' : last[0];
}

/**
 * **待落地 / 没有实现步骤的门禁**的清单（**必须出现在门禁输出里** —— 审计 **AF10 · P3**）。
 *
 * ⚠️ 旧实现：`steps: []` 的门禁（镜像守门 ⑪ / ⑫）在门禁输出里**完全不可见**
 *   → 读门禁输出的人会以为「镜像守门」不存在。
 *
 * @returns {string} 一行文本
 */
function formatPendingGates() {
  const pending = GATE_REGISTRY.filter((gate) => gate.steps.length === 0 || gate.state === '待落地');
  if (pending.length === 0) return '（无）';
  return pending
    .map((gate) => `${gate.no} ${gate.id}（${gate.title}）→ 落在 ${landingTaskOf(gate)}`)
    .join('；');
}

/**
 * 门禁清单完整性自检（实读计划 §12.1）。
 *
 * ⚠️ **门禁不得被删掉**（审计 H3 / H16：「跳过必须打印原因，不得静默通过，**也不得把门禁删掉**」——
 *    删掉正是方案 §9.2.2 警告的「所有人都会想『把门禁放宽一点』」）。
 * → 这步把「门禁清单」本身变成**可执行的门禁**：
 *    ① 登记表必须与 §12.1 的清单**逐条一致**（少一道 / 多一道即失败）；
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
        '门禁登记表与计划 §12.1 的门禁清单不一致 —— ' +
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
  // ⚠️ **待落地 / 没有实现步骤的门禁必须「在输出里可见」**（审计 **AF10 · P3**）：
  //    `steps: []` 的门禁（镜像守门 ⑪ / ⑫）原先在门禁输出里**完全不可见** → 读者以为它们不存在。
  //    → 两条判据：① 每道这样的门禁必须写清**落在哪个任务**（否则它没法被跟踪）；
  //      ② 下面这行清单**必须包含每一道**（清单生成逻辑被改坏 → 当场判红）。
  const pendingGates = GATE_REGISTRY.filter((gate) => gate.steps.length === 0 || gate.state === '待落地');
  const pendingProblems = [];
  for (const gate of pendingGates) {
    if (gate.steps.length === 0 && gate.state !== '待落地' && gate.state !== '条件启用') {
      pendingProblems.push(`${gate.id} 没有实现步骤，却不是「待落地 / 条件启用」—— 状态与事实不符`);
      continue;
    }
    if (!/T\d+/.test(gate.note ?? '')) {
      pendingProblems.push(`${gate.id} 的 note 里没写清**落在哪个任务** → 它在门禁输出里不可见（审计 AF10）`);
    }
  }
  const pendingNotice = formatPendingGates();
  for (const gate of pendingGates) {
    if (!pendingNotice.includes(gate.id)) {
      pendingProblems.push(`待落地清单里没有 ${gate.id} → 「无步骤的门禁必须可见」这条判据被绕过了（审计 AF10）`);
    }
  }
  if (pendingProblems.length > 0) {
    return {
      status: 'fail',
      detail: '待落地门禁的可见性判据不成立：' + pendingProblems.join('；') + '。',
    };
  }

  return {
    status: 'pass',
    detail:
      `门禁登记表完整：${GATE_REGISTRY.length} 道` +
      `（常开 ${counts['常开']} / 条件启用 ${counts['条件启用']} / 待落地 ${counts['待落地']}），` +
      `**已实读** \`后台工具实施计划.md\` §12.1（清单 ${plan.listed} 条 + 机器可读计数行）—— 一致；` +
      `待落地 / 无实现步骤的门禁（**必须可见**）：${pendingNotice}。`,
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
/**
 * 从一个标题里抽出它的**段号标识**（抽不出 → `null`）。
 *
 * 📌 **三族**（与 `AUDIT.md` 实际的编号写法一致）：
 *   · `§0.82` / `0.70.1` / `4.0T` —— 「轮次号 + 子编号」族；
 *   · `7BB` / `6X` —— 「单字母族」（台账 / 实施记录）；
 *   · `附录 ZAH` / `附录 W.1` —— 「附录族」。
 *
 * ⚠️ **按「完整标识」分组**（审计 BM5）：`0.70` 与 `0.70.1`、`附录 W` 与 `附录 W.1`
 *   是**不同的标识** → **不算撞号**（否则这道门禁会误报历史内容）。
 *
 * @param {string} heading 标题正文（**不含** `## ` 前缀）
 * @returns {string | null} 标识（没有编号 → `null`）
 */
function auditSectionIdentifier(heading) {
  const match =
    /^(?:§\s*)?((?:\d+\.\d+(?:\.\d+)*[A-Z]*)|(?:\d[A-Z]+)|(?:附录\s+[A-Z]+\d*(?:\.\d+)*))/.exec(
      heading,
    );
  if (match === null) return null;
  return match[1].replace(/\s+/g, '');
}

/**
 * **审计报告的段号 / 编号占用自检**（审计 **BM5** · P3 · 门禁 ⑳）。
 *
 * ⚠️ **为什么要有这道门禁**：`AUDIT.md` 的段号（`§0.x` / `7xx` / `附录 XX`）是**人工分配**的
 *   → 两轮审计撞号 → 读者按编号找结论会**找到错的那一条**（**不报错**）。
 *   → 本门禁**实读** `AUDIT.md` 的**二级标题** → **标识不许重名**。
 *
 * ⚠️ **只认二级标题**（`## `）：三级标题是**子标题**（`### 0.70.1`）→ 由父标题的标识统领。
 *
 * @returns {StepResult}
 */
function stepAuditSectionNumbers() {
  let raw;
  try {
    raw = readFileSync(AUDIT_DOC_PATH, 'utf8');
  } catch (error) {
    return {
      status: 'fail',
      detail: '读不到 ' + AUDIT_DOC_PATH + ' —— 无法核对段号占用：' + String(error),
    };
  }
  const lines = raw.split(/\r?\n/);
  const seen = new Map();
  for (let index = 0; index < lines.length; index += 1) {
    const match = /^##\s+(.*)$/.exec(lines[index]);
    if (match === null) continue;
    const identifier = auditSectionIdentifier(match[1]);
    if (identifier === null) continue;
    const previous = seen.get(identifier);
    if (previous !== undefined) {
      return {
        status: 'fail',
        detail:
          `AUDIT.md 的段号「${identifier}」重名（第 ${previous} 行与第 ${index + 1} 行）—— ` +
          '**编号不许重名**（审计 BM5）：读者按编号找结论会**找到错的那一条**，且**不报错**。',
      };
    }
    seen.set(identifier, index + 1);
  }
  return {
    status: 'pass',
    detail:
      `AUDIT.md 的段号占用无重名（核对 ${seen.size} 个带编号的二级标题；按**完整标识**分组）。`,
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
  { id: 'gate-mirror-guard-fake', title: '门禁 ⑪ 镜像守门 ①（假人偶版 · 颜色 + 几何双证据）', run: stepMirrorGuardFake },
  { id: 'gate-mirror-guard-real', title: '门禁 ⑫ 镜像守门 ②（叠加比对版 · 判据自检 + 端到端接线自检）', run: stepMirrorGuardReal },
  { id: 'gate-parity', title: 'CI 门禁 ② 跨宿主 parity', run: stepCrossHostParity },
  { id: 'gate-online-renderer', title: 'CI 门禁 ③ 线上渲染器校验', run: stepOnlineRenderer },
  { id: 'gate-doc-example', title: 'CI 门禁 ⑤ 文档示例可校验', run: stepDocExampleSchema },
  { id: 'gate-redlines', title: '门禁 ⑬ 共享层红线 grep', run: stepSharedLayerRedLines },
  { id: 'gate-import-boundary', title: '门禁 ⑭ 共享层导入边界（运行期依赖白名单）', run: stepImportBoundary },
  { id: 'gate-exports-map', title: '门禁 ⑮ 包 exports 映射完整性', run: stepExportsMap },
  { id: 'gate-dependencies', title: '门禁 ⑯ 共享层运行期依赖清单', run: stepSharedLayerDependencies },
  { id: 'gate-registry', title: '门禁清单完整性自检（实读计划 §12.1）', run: stepGateRegistry },
  {
    id: 'gate-audit-section-numbers',
    title: '门禁 ⑳ 审计报告段号占用自检（AUDIT.md 的编号不许重名）',
    run: stepAuditSectionNumbers,
  },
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
// ⚠️ **待落地 / 没有实现步骤的门禁必须可见**（审计 AF10 · P3）——
//    它们不在门禁步骤的输出里（没有步骤就没有输出行）→ 单独打印一行，否则读者会以为它们不存在。
console.log('\n=== 待落地 / 无实现步骤的门禁（必须在输出里可见）===');
console.log(formatPendingGates());

process.exit(failed > 0 ? 1 : 0);
