/**
 * **生成视觉基线**（把覆盖轴表里的每一项渲染成 PNG 写进 `__snapshots__/`）。
 *
 * ⚠️ **基线只收非镜像图**（审计 AJ1）：镜像由**镜像守门 ①**单独守
 *   —— 镜像图进基线 = 基线会把镜像当成「正常」。
 *
 * 用法：`node tool-web/scripts/visual/main.ts snapshot`
 */
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

import { AXES, type AxisEntry } from './axes.ts';
import { launchBrowser, renderFrame } from './browser.ts';
import { ensureHarnessBuild } from './build.ts';
import { SNAPSHOT_DIR } from './paths.ts';
import { startHarnessServer } from './server.ts';

/**
 * 覆盖轴条目 → 出画请求。
 *
 * @param entry 条目
 * @returns 请求
 */
export function toRequest(entry: AxisEntry): {
  fixture: string;
  frame: number;
  form: string;
  camera: string;
  tier: string;
  width: number;
  height: number;
  cues: readonly string[];
  mirror: boolean;
} {
  return {
    fixture: entry.fixture,
    frame: entry.frame,
    form: entry.form,
    camera: entry.camera,
    tier: entry.tier,
    width: entry.width,
    height: entry.height,
    cues: entry.cues,
    mirror: false,
  };
}

/**
 * 生成全部基线。
 *
 * @returns 生成的文件数
 */
export async function generateSnapshots(): Promise<number> {
  await ensureHarnessBuild();
  mkdirSync(SNAPSHOT_DIR, { recursive: true });
  const server = await startHarnessServer();
  const browser = await launchBrowser();
  try {
    const context = await browser.newContext({ deviceScaleFactor: 1 });
    const page = await context.newPage();
    let count = 0;
    for (const entry of AXES) {
      const png = await renderFrame(page, server.baseUrl, toRequest(entry));
      writeFileSync(join(SNAPSHOT_DIR, `${entry.id}.png`), png);
      count += 1;
      console.log(`  ✓ ${entry.id}.png（${png.length} 字节）`);
    }
    await context.close();
    return count;
  } finally {
    await browser.close();
    await server.close();
  }
}
