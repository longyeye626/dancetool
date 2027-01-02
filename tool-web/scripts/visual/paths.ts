/**
 * **视觉回归工具的路径与浏览器参数**（**唯一**一份）。
 *
 * ⚠️ **浏览器启动参数是「确定性」的载体**（审计要求）：
 *   基线**生成**与门禁**比对**必须用**同一套**启动参数（含**软件渲染**）
 *   → 否则同一台机器上两次跑出的像素会不同 → **基线永远红**。
 *   → 参数写死在这里，**生成与比对都从这里取**（不许各写一份）。
 *
 * ⚠️ **不下载浏览器**：本机已装 Edge → 用 `executablePath` 指向它
 *   （`playwright install` 会拉几百 MB，本机装不了也不该做）。
 */
import { existsSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

/** 仓根（tool-web/scripts/visual → 上三级）。 */
export const REPO_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');

/** 工具前端目录。 */
export const TOOL_WEB_DIR = join(REPO_ROOT, 'tool-web');

/**
 * **产品端目录**（消费端 · 阶段 ⑨）。
 *
 * ⚠️ **门禁 ②（跨宿主 parity）要同时出两端的画面**：
 *   工具端 = 渲染页（`tool-web/harness.html`）；产品端 = `web/` 的应用页面。
 *   → 两者的路径常量**都放在这里**（唯一一份），免得各写各的。
 */
export const WEB_DIR = join(REPO_ROOT, 'web');

/**
 * **产品端的构建产物目录**（**不入库**；在 `workspace/` 下）。
 *
 * ⚠️ 与 {@link HARNESS_BUILD_DIR} 一样**不入库** —— 它是构建产物，不是源码。
 */
export const WEB_BUILD_DIR = join(REPO_ROOT, 'workspace', 'web-build');

/** fixture 目录。 */
export const FIXTURES_DIR = join(REPO_ROOT, 'packages', 'material', 'fixtures');

/** 视觉基线目录（**入库**；门禁 ① 比对的就是它）。 */
export const SNAPSHOT_DIR = join(FIXTURES_DIR, '__snapshots__');

/** 渲染页的构建产物目录（**不入库**；在 `workspace/` 下）。 */
export const HARNESS_BUILD_DIR = join(REPO_ROOT, 'workspace', 'harness');

/** 临时产物目录（镜像守门的临时截图等；**不入库**）。 */
export const WORK_DIR = join(REPO_ROOT, 'workspace', 'visual');

/**
 * **本机浏览器的候选路径**（按优先级；**唯一出处** —— 门禁脚本**不再自带第二份常量**）。
 *
 * ⚠️ **为什么是「列表」而不是「一条写死的路径」**（第三十八轮 · 审计 **AK2 · P2**）：
 *   64 位机的常见路径是 `C:\Program Files\Microsoft\Edge\…`、Edge 自更新会换路径、
 *   Beta / Dev 通道又是另一条 → **一条写死的路径** = 「换机器即永久退化」。
 */
export const EDGE_CANDIDATE_PATHS: readonly string[] = [
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
  'C:\\Program Files (x86)\\Microsoft\\Edge Beta\\Application\\msedge.exe',
  'C:\\Program Files (x86)\\Microsoft\\Edge Dev\\Application\\msedge.exe',
];

/**
 * **环境变量覆盖**（换机器 / 验证「浏览器不可用 → 判红」时用）。
 *
 * ⚠️ **显式指定了、但文件不存在 → 直接判「不可用」**（**不**回落去试候选路径）
 *   → 否则「把路径指向不存在处」这个变异**根本触发不了**。
 */
export const EDGE_PATH_ENV = 'DANCETOOL_EDGE_PATH';

/**
 * **Edge 的启动参数**（**生成与比对必须完全一致**）。
 *
 * - `--use-angle=swiftshader` + `--enable-unsafe-swiftshader`：**软件渲染**（不依赖本机显卡）
 *   → 同一台机器上的两次运行像素一致；
 * - `--force-device-scale-factor=1`：**DPR = 1**（截图的像素尺寸 = CSS 尺寸）；
 * - `--hide-scrollbars` / `--disable-lcd-text`：去掉滚动条与次像素抗锯齿的随机性。
 */
export const BROWSER_ARGS: readonly string[] = [
  '--use-angle=swiftshader',
  '--enable-unsafe-swiftshader',
  '--disable-gpu',
  '--force-device-scale-factor=1',
  '--hide-scrollbars',
  '--disable-lcd-text',
];

/**
 * 找本机可用的浏览器（**真的探测**，不是返回常量）。
 *
 * ⚠️ **口径**（第三十八轮 · 审计 **AK2 · P2**）：
 *   「找不到浏览器」= **基线已入库却无比对** = AF2 的**自相矛盾状态** → **判红**（不是 skip）。
 *
 * @returns 可执行文件路径；找不到则 `undefined`
 */
export function findEdge(): string | undefined {
  const override = process.env[EDGE_PATH_ENV];
  if (override !== undefined && override.trim() !== '') {
    return existsSync(override) ? override : undefined;
  }
  for (const candidate of EDGE_CANDIDATE_PATHS) {
    if (existsSync(candidate)) return candidate;
  }
  return undefined;
}

/**
 * **已试过的路径**（失败时打印「都试过哪些」—— 不让「找不到」变成一句空话）。
 *
 * @returns 路径清单
 */
export function edgeTriedPaths(): readonly string[] {
  const override = process.env[EDGE_PATH_ENV];
  if (override !== undefined && override.trim() !== '') return [override];
  return EDGE_CANDIDATE_PATHS;
}
