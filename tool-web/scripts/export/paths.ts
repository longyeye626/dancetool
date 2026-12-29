/**
 * **导出脚本的路径**（**唯一**一份 · 与视觉脚本的 `paths.ts` 同款口径）。
 *
 * ⚠️ **浏览器路径与启动参数复用视觉脚本那一份**（`../visual/paths.ts`）
 * → 导出与视觉回归**用同一个浏览器与同一套参数** → 画面一致。
 */
import { join, resolve } from 'node:path';

import { REPO_ROOT, TOOL_WEB_DIR } from '../visual/paths.ts';

/** 导出页的构建产物目录（**不入库** · 在 `workspace/` 下）。 */
export const EXPORT_BUILD_DIR = join(REPO_ROOT, 'workspace', 'export');

/** 导出脚本自己的目录。 */
export const EXPORT_SCRIPTS_DIR = join(TOOL_WEB_DIR, 'scripts', 'export');

/** 导出页的入口（**源**文件）。 */
export const EXPORT_PAGE_ENTRY = join(TOOL_WEB_DIR, 'export.html');

/** 导出页的源码目录（参与构建缓存的哈希）。 */
export const EXPORT_SRC_DIR = join(TOOL_WEB_DIR, 'src', 'export');

/** 工作区根（`--workspace` 传进来的那个）。 */
export function workspaceRootOf(value: string): string {
  return resolve(value);
}