/**
 * **门禁 ①：fixture 视觉回归**（渲染当前画面 → 与 `__snapshots__/` 的基线比对）。
 *
 * ⚠️ **阈值由调用方（`scripts/check.mjs`）传入** —— 阈值**只此一份**（写在门禁脚本里），
 *   本模块**不自带默认值** → 免得「两处阈值漂移」（项目的老毛病：清单与实现对不上）。
 *
 * ⚠️ **差异必须判红 + 打印差异**：**绝不**自动接受差异、**绝不**降低阈值。
 */
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

import { AXES, cueEffect, findAxis, type AxisEntry } from './axes.ts';
import { launchBrowser, renderFrame } from './browser.ts';
import { ensureHarnessBuild } from './build.ts';
import { compareImages, decodePng, type Image } from './pixels.ts';
import { SNAPSHOT_DIR } from './paths.ts';
import { startHarnessServer } from './server.ts';
import { toRequest } from './snapshot.ts';
import type { VisualThresholds } from './thresholds.ts';

/** 门禁的阈值（**由 `scripts/check.mjs` 传入**；类型定义见 `thresholds.ts`）。 */
export type CompareThresholds = VisualThresholds;

/** 一层的效果**最小差异占比**（关掉这一层后，画面至少要差这么多）。 */
export const MIN_VISIBLE_DIFF_RATIO = 0.001;

/** 比对的结果。 */
export interface CompareOutcome {
  /** 是否通过。 */
  readonly ok: boolean;
  /** 逐条输出（给人看的）。 */
  readonly lines: readonly string[];
}

/**
 * 跑一遍视觉回归。
 *
 * @param thresholds 阈值
 * @returns 结果
 */
export async function runVisualRegression(
  thresholds: CompareThresholds,
): Promise<CompareOutcome> {
  const lines: string[] = [];
  if (!existsSync(SNAPSHOT_DIR)) {
    return {
      ok: false,
      lines: [
        '**基线目录缺失**：' +
          SNAPSHOT_DIR +
          ' —— 视觉基线是「AGENTS.md §3.4 规则 4（渲染结果不得改变）」的唯一守门人；' +
          '**缺基线必须判红**，不得退回 skip（审计 AF2 · P2）。',
      ],
    };
  }

  await ensureHarnessBuild();
  const server = await startHarnessServer();
  const browser = await launchBrowser();
  const failures: string[] = [];
  try {
    const context = await browser.newContext({ deviceScaleFactor: 1 });
    const page = await context.newPage();

    // ① 逐条渲染 + 与基线比对。
    const rendered = new Map<string, Image>();
    for (const entry of AXES) {
      const png = await renderFrame(page, server.baseUrl, toRequest(entry));
      const current = decodePng(png);
      rendered.set(entry.id, current);

      const file = join(SNAPSHOT_DIR, entry.id + '.png');
      if (!existsSync(file)) {
        failures.push(entry.id + '：**基线文件缺失**（' + file + '）');
        lines.push('  ✗ ' + entry.id + ' —— 基线文件缺失');
        continue;
      }
      const baseline = decodePng(readFileSync(file));
      const result = compareImages(baseline, current, thresholds.pixelThreshold);
      const ok =
        result.diffRatio < thresholds.maxDiffRatio &&
        result.avgColorDeltaRatio < thresholds.maxAvgColorDeltaRatio;
      if (!ok) {
        // ⚠️ **逐条报告被突破的那一条**（不把没被突破的也写成「> 阈值」—— 那样是假账）。
        const broken: string[] = [];
        if (result.diffRatio >= thresholds.maxDiffRatio) {
          broken.push(
            '差异像素 ' +
              result.diffPixels +
              '/' +
              result.totalPixels +
              '（' +
              (result.diffRatio * 100).toFixed(4) +
              '% ≥ ' +
              (thresholds.maxDiffRatio * 100).toFixed(3) +
              '%）',
          );
        }
        if (result.avgColorDeltaRatio >= thresholds.maxAvgColorDeltaRatio) {
          broken.push(
            '平均色差 ' +
              (result.avgColorDeltaRatio * 100).toFixed(5) +
              '% ≥ ' +
              (thresholds.maxAvgColorDeltaRatio * 100).toFixed(3) +
              '%',
          );
        }
        failures.push(entry.id + '：' + broken.join('、'));
      }
      lines.push(
        '  ' +
          (ok ? '✓' : '✗') +
          ' ' +
          entry.id +
          ' —— 差异 ' +
          result.diffPixels +
          ' px（' +
          (result.diffRatio * 100).toFixed(4) +
          '%）、平均色差 ' +
          (result.avgColorDeltaRatio * 100).toFixed(5) +
          '%',
      );
    }

    // ② 深度线索的层效果（**关一层 → 画面必须变 / 必须不变**）。
    for (const entry of AXES) {
      if (entry.referenceId === undefined) continue;
      const reference = rendered.get(entry.referenceId);
      const current = rendered.get(entry.id);
      if (reference === undefined || current === undefined) continue;
      const cue = (['painter', 'stroke_width', 'brightness', 'back_dim'] as const).find(
        (item) => !entry.cues.includes(item),
      );
      if (cue === undefined) continue;
      const effect = cueEffect(cue);
      const result = compareImages(reference, current, 0);
      if (effect === 'none') {
        // ⚠️ **第 1 层（画家序）在 WebGL 路径由深度缓冲接管** → 像素**必须完全一致**（AH2）。
        if (result.diffPixels !== 0) {
          failures.push(
            entry.id +
              '：关掉「' +
              cue +
              '」层后画面**变了**（' +
              result.diffPixels +
              ' px）—— 画家序层在 WebGL 路径**不得**产生像素差异（AH2）',
          );
        }
        lines.push(
          '  ' +
            (result.diffPixels === 0 ? '✓' : '✗') +
            ' 层效果 ' +
            cue +
            '：像素差异 ' +
            result.diffPixels +
            ' px（必须为 0）',
        );
        continue;
      }
      if (result.diffRatio < MIN_VISIBLE_DIFF_RATIO) {
        failures.push(
          entry.id +
            '：关掉「' +
            cue +
            '」层后画面**几乎没变**（差异 ' +
            result.diffPixels +
            ' px / ' +
            (result.diffRatio * 100).toFixed(4) +
            '%）—— 这一层**没有像素级效果**',
        );
      }
      lines.push(
        '  ' +
          (result.diffRatio >= MIN_VISIBLE_DIFF_RATIO ? '✓' : '✗') +
          ' 层效果 ' +
          cue +
          '：差异 ' +
          result.diffPixels +
          ' px（' +
          (result.diffRatio * 100).toFixed(4) +
          '%，必须 ≥ ' +
          (MIN_VISIBLE_DIFF_RATIO * 100).toFixed(3) +
          '%）',
      );
    }

    // ③ 基线目录里**多余**的 PNG（覆盖轴表与目录必须一一对应）。
    const known = new Set(AXES.map((entry: AxisEntry) => entry.id + '.png'));
    for (const file of readdirSync(SNAPSHOT_DIR)) {
      if (!file.endsWith('.png')) continue;
      if (known.has(file)) continue;
      failures.push('基线目录里有多余的 ' + file + '（不在覆盖轴表里）');
    }

    await context.close();
  } finally {
    await browser.close();
    await server.close();
  }

  lines.push(
    '覆盖轴 ' +
      AXES.length +
      ' 项；阈值：差异像素占比 < ' +
      (thresholds.maxDiffRatio * 100).toFixed(3) +
      '%、平均色差 < ' +
      (thresholds.maxAvgColorDeltaRatio * 100).toFixed(3) +
      '%',
  );
  if (failures.length > 0) {
    lines.push(...failures.map((line) => '  ✗ ' + line));
  }
  return { ok: failures.length === 0, lines };
}

/**
 * 供外部检查某个条目是否存在（测试用）。
 *
 * @param id 条目 id
 * @returns 条目
 */
export function axisById(id: string): AxisEntry | undefined {
  return findAxis(id);
}