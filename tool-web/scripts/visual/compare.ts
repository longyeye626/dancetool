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

/** **基线说明**的文件名（它必须与基线 PNG 同在 `__snapshots__/` 里）。 */
export const BASELINE_README_NAME = 'README.md';

/**
 * **基线说明里必须出现的关键事实关键词**（第三十八轮 · 审计 **AK5 · P3**）。
 *
 * ⚠️ **为什么要有这道门禁**：规格要求基线说明写明两条事实 ——
 *   ①「第 1 层（画家序）在 WebGL 路径由深度缓冲接管 → 像素差分证伪不了这一层」；
 *   ②「`top` 档的可见地面范围与裁边事实」。
 *   而门禁 ① 原先**只收 `*.png`** → **删掉说明，门禁照样全绿**（=`登记了 ≠ 会被验`）。
 */
export const BASELINE_README_KEYWORDS: readonly string[] = ['画家序', '可见地面范围'];

/**
 * **形态互异性的分组键**（同组 = **只有形态不同**、其余参数完全相同的三张图）。
 *
 * ⚠️ **只差形态**是这条断言的前提 → 差异**只可能**来自形态 → 差异为 0 = 形态是死的。
 *
 * @param entry 覆盖轴条目
 * @returns 分组键
 */
function formGroupKey(entry: AxisEntry): string {
  return [
    entry.fixture,
    entry.camera,
    entry.tier,
    `${entry.width}x${entry.height}`,
    `f${entry.frame}`,
    entry.cues.join('+'),
  ].join('__');
}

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

    // ② **形态互异性**（第三十八轮 · 审计 **AK1 · P2**）：
    //    `both` 必须**看得见**细骨 → 它与 `silhouette` / `skeleton` 的画面**必须不同**。
    //    ⚠️ **根因不是绘制顺序，而是几何同心**（剪影粗骨 = 米制半径的圆柱 ≈ 12~13 px 宽、
    //    细骨 = 绝对 px 反算的 4 px → 两者**同轴同心** → 细骨恒被包住 → **画了也看不见**）
    //    → 口径见 `实施方案.md` §4.7「`both` 的唯一视觉口径」（剪影半透明 + 细骨不透明）。
    const formGroups = new Map<string, Map<string, Image>>();
    for (const entry of AXES) {
      const image = rendered.get(entry.id);
      if (image === undefined) continue;
      const key = formGroupKey(entry);
      const group = formGroups.get(key) ?? new Map<string, Image>();
      group.set(entry.form, image);
      formGroups.set(key, group);
    }
    let distinctnessChecked = 0;
    for (const [key, group] of formGroups.entries()) {
      const both = group.get('both');
      const silhouette = group.get('silhouette');
      const skeleton = group.get('skeleton');
      if (both === undefined || silhouette === undefined || skeleton === undefined) continue;
      distinctnessChecked += 1;
      const pairs: readonly (readonly [string, Image, Image])[] = [
        ['both vs silhouette', both, silhouette],
        ['both vs skeleton', both, skeleton],
        ['silhouette vs skeleton', silhouette, skeleton],
      ];
      for (const [label, left, right] of pairs) {
        // ⚠️ **逐像素阈值取 0** —— 「完全一致才算相同」→ 任何一像素的差别都算数。
        const result = compareImages(left, right, 0);
        if (result.diffPixels === 0) {
          failures.push(
            key +
              '：形态互异性 —— ' +
              label +
              ' 两张画面**逐像素相同**（0 px 差异）' +
              ' → 这一档形态**没有提供任何新画面**（审计 AK1：`both` 曾与 `silhouette` 逐像素相同 → 死形态）',
          );
        }
        lines.push(
          '  ' +
            (result.diffPixels === 0 ? '✗' : '✓') +
            ' 形态互异性 ' +
            key +
            ' —— ' +
            label +
            '：差异 ' +
            result.diffPixels +
            ' px（' +
            (result.diffRatio * 100).toFixed(4) +
            '%，必须 > 0）',
        );
      }
    }
    // ⚠️ **「登记了 ≠ 会被做」**：没有任何一组三形态可比 → 断言等于没写 → 判红。
    if (distinctnessChecked === 0) {
      failures.push(
        '**形态互异性断言没有被执行**：覆盖轴表里没有任何一组「同参数 × 三种形态」的条目' +
          ' → 断言形同虚设（`登记了 ≠ 会被做`）',
      );
    }

    // ③ 深度线索的层效果（**关一层 → 画面必须变 / 必须不变**）。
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

    // ④ 基线目录里**多余**的 PNG（覆盖轴表与目录必须一一对应）**+ 基线说明必须在场**。
    const known = new Set(AXES.map((entry: AxisEntry) => entry.id + '.png'));
    for (const file of readdirSync(SNAPSHOT_DIR)) {
      if (!file.endsWith('.png')) continue;
      if (known.has(file)) continue;
      failures.push('基线目录里有多余的 ' + file + '（不在覆盖轴表里）');
    }
    // ⚠️ **基线说明必须存在、且写明那两条必知事实**（第三十八轮 · 审计 **AK5 · P3**）：
    //   规格（`实施方案.md` §4.7 与 AH2 / AJ2）要求基线说明写明
    //   ①「第 1 层（画家序）在 WebGL 路径由深度缓冲接管 → 像素差分证伪不了这一层」
    //   ②「`top` 档的可见地面范围与裁边事实」
    //   → **只收 `*.png` 的门禁看不见这份说明** → 删掉说明，门禁照样全绿（=`登记了 ≠ 会被验`）。
    const readmePath = join(SNAPSHOT_DIR, BASELINE_README_NAME);
    if (!existsSync(readmePath)) {
      failures.push(
        '**基线说明缺失**：' +
          readmePath +
          ' —— 规格要求的两条必知事实（画家序层不可像素证伪 / `top` 可见地面范围）必须写在其中',
      );
    } else {
      const readme = readFileSync(readmePath, 'utf8');
      for (const keyword of BASELINE_README_KEYWORDS) {
        if (!readme.includes(keyword)) {
          failures.push(
            '基线说明里**没有**关键事实「' +
              keyword +
              '」—— 规格要求它必须写明（审计 AK5）',
          );
        }
      }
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