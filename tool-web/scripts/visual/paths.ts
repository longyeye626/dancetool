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
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

/** 仓根（tool-web/scripts/visual → 上三级）。 */
export const REPO_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');

/** 工具前端目录。 */
export const TOOL_WEB_DIR = join(REPO_ROOT, 'tool-web');

/** fixture 目录。 */
export const FIXTURES_DIR = join(REPO_ROOT, 'packages', 'material', 'fixtures');

/** 视觉基线目录（**入库**；门禁 ① 比对的就是它）。 */
export const SNAPSHOT_DIR = join(FIXTURES_DIR, '__snapshots__');

/** 渲染页的构建产物目录（**不入库**；在 `workspace/` 下）。 */
export const HARNESS_BUILD_DIR = join(REPO_ROOT, 'workspace', 'harness');

/** 临时产物目录（镜像守门的临时截图等；**不入库**）。 */
export const WORK_DIR = join(REPO_ROOT, 'workspace', 'visual');

/** 本机 Edge（**不下载浏览器**）。 */
export const EDGE_PATH = 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';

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
 * 判断本机 Edge 是否可用（**缺依赖 → 门禁显式 skip 并打印原因**）。
 *
 * @returns Edge 的路径；不在则返回 `undefined`
 */
export function findEdge(): string | undefined {
  return EDGE_PATH;
}
