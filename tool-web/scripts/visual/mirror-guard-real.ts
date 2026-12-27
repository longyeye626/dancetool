/**
 * **门禁 ⑫：镜像守门 ②（叠加比对版）** —— 判据的**自检** + **端到端接线自检**。
 *
 * ⚠️ **这一门守的是什么**：渲染出来的画面**与源**的左右结构**对不对得上**
 *   （方案 §5.5.1 ⑥-b：允许 **±1 帧**时移、**不允许水平翻转**）。
 *   → 判据在 `overlay.ts`（纯函数，可单测）。
 *
 * ⚠️ **两层的口径必须分开说（本文件跑的是「层 1」）**：
 *   · **层 1（默认门禁常开 · 本文件）** —— **机制验证**：
 *     ① **判据自检**：合成图对（不翻转 / 翻转）→ 判据必须给出相反的结论；
 *     ② **端到端接线自检**：**组好的包**（`pipeline.assemble` 的产物）→
 *        **共享渲染器**出画 → 与**参照栅格**（来自关节数据，**不是**渲染画面）比对；
 *        再把渲染帧**水平翻转** → 判据**必须**改判成「镜像」。
 *     ⚠️ **层 1 证明的是「这套机制有牙」，不是「手性已被真实视频验证过」**——
 *        真实素材那一层是**层 2**（`DANCETOOL_RUN_MIRROR_GUARD_TESTS=1` 的集成测试）。
 *   · **层 2（真实素材层）** —— 真片抽帧 + 真推理 + 共享层渲染 + 叠加比对；
 *     需要**真实源视频**与 **MediaPipe 权重** → 本仓**两者皆无** → 默认**不跑**。
 *
 * ⚠️ **渲染侧一律走共享渲染器**（`AGENTS.md` §7.2 / R10）：本文件**不自绘**任何东西，
 *   画面来自渲染页（`tool-web/harness` → `@material/player`）。
 */
import { readFileSync } from 'node:fs';

import { launchBrowser, renderFrame } from './browser.ts';
import { ensureHarnessBuild } from './build.ts';
import {
  judgeOverlay,
  profileFromPairs,
  type MassProfile,
  type OverlayThresholds,
  type OverlayVerdict,
  type ProfileSample,
} from './overlay.ts';
import { decodePng, flipHorizontal, type Image } from './pixels.ts';
import { startHarnessServer } from './server.ts';

/** 参照栅格 / 源轮廓的文件格式（`oracle.json` 与层 2 的源轮廓**同一套**）。 */
export interface ProfileFile {
  /** 逐帧的轮廓。 */
  readonly frames: readonly {
    /** 帧号。 */
    readonly frame: number;
    /** 水平质量曲线（`[横坐标, 质量]`）。 */
    readonly samples: readonly (readonly [number, number])[];
  }[];
}

/** 门禁 ⑫ 的参数。 */
export interface MirrorGuardRealOptions {
  /** 阈值（由 `scripts/check.mjs` 传入）。 */
  readonly thresholds: OverlayThresholds;
  /** 静态服务的 **fixtures 根**（= 组好的包所在的目录）。 */
  readonly fixturesDir: string;
  /** fixture 名（= 素材 id）。 */
  readonly fixture: string;
  /** 参照栅格 / 源轮廓的文件路径。 */
  readonly profilePath: string;
  /** 守门帧（源那一帧）。 */
  readonly guardFrame: number;
  /** 机位。 */
  readonly camera: string;
  /** 人偶形态。 */
  readonly form: string;
  /** 设备档位。 */
  readonly tier: string;
  /** 画布宽（像素）。 */
  readonly width: number;
  /** 画布高（像素）。 */
  readonly height: number;
}

/** 门禁 ⑫ 的结果。 */
export interface MirrorGuardRealOutcome {
  /** 是否通过。 */
  readonly ok: boolean;
  /** 逐条输出（给人看的）。 */
  readonly lines: readonly string[];
}

/**
 * 造一张**合成**画面（判据自检用；**不是**产品画面）。
 *
 * @param width 宽
 * @param height 高
 * @param bars 竖条（`[左边界, 右边界, 亮度]`）
 * @returns 画面
 */
function syntheticImage(
  width: number,
  height: number,
  bars: readonly (readonly [number, number, number])[],
): Image {
  const data = Buffer.alloc(width * height * 4);
  for (const [left, right, luma] of bars) {
    for (let y = 8; y < height - 8; y += 1) {
      for (let x = left; x < right; x += 1) {
        const index = (y * width + x) * 4;
        data[index] = luma;
        data[index + 1] = luma;
        data[index + 2] = luma;
        data[index + 3] = 255;
      }
    }
  }
  return { width, height, data };
}

/**
 * 画面 → 质量曲线（与 `overlay.ts` 的 `profileFromImage` 同一口径）。
 *
 * @param image 画面
 * @param thresholds 阈值
 * @returns 质量曲线
 */
function profileOf(image: Image, thresholds: OverlayThresholds): MassProfile {
  const columns: number[] = new Array<number>(image.width).fill(0);
  for (let y = 0; y < image.height; y += 1) {
    for (let x = 0; x < image.width; x += 1) {
      const index = (y * image.width + x) * 4;
      const r = image.data[index] ?? 0;
      const g = image.data[index + 1] ?? 0;
      const b = image.data[index + 2] ?? 0;
      const luma = 0.2126 * r + 0.7152 * g + 0.0722 * b;
      if (luma >= thresholds.lumaThreshold) columns[x] = (columns[x] ?? 0) + 1;
    }
  }
  let first = -1;
  let last = -1;
  for (let x = 0; x < image.width; x += 1) {
    if ((columns[x] ?? 0) > 0) {
      if (first < 0) first = x;
      last = x;
    }
  }
  const samples: ProfileSample[] = [];
  if (first < 0) return { samples };
  for (let x = first; x <= last; x += 1) samples.push({ x, mass: columns[x] ?? 0 });
  return { samples };
}

/**
 * **判据自检**：合成图对 → 判据必须给出**相反**的结论。
 *
 * ⚠️ **为什么必须自检**：判据若恒真（例如阈值宽到什么都判「不镜像」），
 *   门禁就是**恒绿** → 「登记了 ≠ 会被验」。
 *
 * @param thresholds 阈值
 * @returns 失败原因列表（空 = 通过）
 */
export function selfCheckCriterion(thresholds: OverlayThresholds): string[] {
  const failures: string[] = [];
  const width = 64;
  const height = 64;
  // 源：左边一条**亮**条（重）+ 右边一条**暗**条（轻）→ 左右**明显不对称**。
  // ⚠️ **两条竖条的宽度必须不同** → 形状**左右不对称** → 翻转后形状**不是**同一条
  //    （否则「翻转前后一样」= 恒真断言 → 判据自检会**自己**被骗过）。
  const source = syntheticImage(width, height, [
    [6, 16, 220],
    [44, 50, 90],
  ]);
  const sourceProfile = profileOf(source, thresholds);
  const shifted = syntheticImage(width, height, [
    [8, 18, 220],
    [46, 52, 90],
  ]);
  const sameSide = judgeOverlay(sourceProfile, [shifted], thresholds);
  if (sameSide.mirrored) {
    failures.push(
      '判据自检：**不翻转**的一对被判成「镜像」→ 判据恒真（相关分 ' +
        sameSide.identityScore.toFixed(4) +
        ' / ' +
        sameSide.flippedScore.toFixed(4) +
        '）',
    );
  }
  const flipped = judgeOverlay(sourceProfile, [flipHorizontal(shifted)], thresholds);
  if (!flipped.mirrored) {
    failures.push(
      '判据自检：**水平翻转**的一对**没有**被判成「镜像」→ 判据**没有牙**（相关分 ' +
        flipped.identityScore.toFixed(4) +
        ' / ' +
        flipped.flippedScore.toFixed(4) +
        '）',
    );
  }
  return failures;
}

/**
 * 读参照栅格 / 源轮廓文件（**格式由 Python 侧写**，见 `mirror_guard_fixture.py`）。
 *
 * @param path 文件路径
 * @returns 逐帧的轮廓
 */
export function readProfileFile(path: string): Map<number, MassProfile> {
  const parsed: unknown = JSON.parse(readFileSync(path, 'utf8'));
  if (typeof parsed !== 'object' || parsed === null) throw new Error('轮廓文件不是一个对象');
  const frames = (parsed as ProfileFile).frames;
  if (!Array.isArray(frames)) throw new Error('轮廓文件里没有 frames 数组');
  const out = new Map<number, MassProfile>();
  for (const entry of frames) {
    out.set(entry.frame, profileFromPairs(entry.samples));
  }
  return out;
}

/**
 * 跑一遍门禁 ⑫（层 1）。
 *
 * @param options 参数
 * @returns 结果
 */
export async function runMirrorGuardReal(
  options: MirrorGuardRealOptions,
): Promise<MirrorGuardRealOutcome> {
  const lines: string[] = [];
  const failures: string[] = [];

  // ── ① 判据自检 ────────────────────────────────────────────────────────
  const selfFailures = selfCheckCriterion(options.thresholds);
  failures.push(...selfFailures);
  lines.push(
    selfFailures.length === 0
      ? '  判据自检：合成图对（不翻转 / 水平翻转）→ 判据给出**相反**的结论 ✅'
      : '  判据自检：**失败**（见下方 ✗）',
  );

  // ── ② 端到端：组好的包 → 共享渲染器 → 叠加比对 ──────────────────────────
  const profiles = readProfileFile(options.profilePath);
  const source = profiles.get(options.guardFrame);
  if (source === undefined) {
    throw new Error(
      `参照轮廓里没有守门帧（第 ${options.guardFrame} 帧）：${options.profilePath}`,
    );
  }

  await ensureHarnessBuild();
  const server = await startHarnessServer({ fixturesDir: options.fixturesDir });
  const browser = await launchBrowser();
  const renders: Image[] = [];
  let flippedGuard: Image | undefined;
  try {
    const context = await browser.newContext({ deviceScaleFactor: 1 });
    const page = await context.newPage();
    const base = {
      fixture: options.fixture,
      form: options.form,
      tier: options.tier,
      width: options.width,
      height: options.height,
      camera: options.camera,
      cues: ['painter', 'stroke_width', 'brightness', 'back_dim'],
    } as const;
    // ±1 帧时移（方案 §5.5.1 ⑥-b）：守门帧 −1 / 守门帧 / 守门帧 + 1。
    for (const frame of [options.guardFrame - 1, options.guardFrame, options.guardFrame + 1]) {
      if (frame < 0) continue;
      const buffer = await renderFrame(page, server.baseUrl, { ...base, frame, mirror: false });
      renders.push(decodePng(buffer));
    }
    const guardRender = renders[1] ?? renders[0];
    if (guardRender !== undefined) flippedGuard = flipHorizontal(guardRender);
    await context.close();
  } finally {
    await browser.close();
    await server.close();
  }

  const verdict: OverlayVerdict = judgeOverlay(source, renders, options.thresholds);
  lines.push(
    '  端到端（组好的包 → 共享渲染器 → 叠加比对）：不翻转相关分 ' +
      verdict.identityScore.toFixed(4) +
      ' · 水平翻转相关分 ' +
      verdict.flippedScore.toFixed(4) +
      ' · 差 ' +
      verdict.gap.toFixed(4) +
      ' · 命中时移 ' +
      verdict.bestShift +
      ' 帧',
  );
  if (verdict.mirrored) {
    failures.push(
      '**判成镜像**：水平翻转后的渲染帧与源**更吻合**（相关分 ' +
        verdict.flippedScore.toFixed(4) +
        ' > ' +
        verdict.identityScore.toFixed(4) +
        '）→ 渲染出来的左右与源**反了**',
    );
  }
  if (!verdict.decisive) {
    failures.push(
      '**判据分不开**：两条相关分之差只有 ' +
        verdict.gap.toFixed(4) +
        '（必须 ≥ ' +
        options.thresholds.minGap.toFixed(3) +
        '）→ 被测对象左右**本来就对称** → 这条判据**没有牙** → 换一个不对称的对象',
    );
  }

  // ── ③ 「翻转即判红」自检（端到端的**牙**）──────────────────────────────
  if (flippedGuard !== undefined) {
    const flippedVerdict = judgeOverlay(source, [flippedGuard], options.thresholds);
    lines.push(
      '  翻转自检：把渲染帧**水平翻转**后 → 不翻转相关分 ' +
        flippedVerdict.identityScore.toFixed(4) +
        ' · 翻转相关分 ' +
        flippedVerdict.flippedScore.toFixed(4) +
        ' · 差 ' +
        flippedVerdict.gap.toFixed(4),
    );
    if (!flippedVerdict.mirrored) {
      failures.push(
        '**翻转自检失败**：把渲染帧水平翻转后，判据**没有**判成「镜像」' +
          '（相关分 ' +
          flippedVerdict.identityScore.toFixed(4) +
          ' / ' +
          flippedVerdict.flippedScore.toFixed(4) +
          '）→ 这套机制**没有牙**',
      );
    }
  }

  lines.unshift(
    '镜像守门 ②（层 1 · 机制验证 · **不是**「已用真实视频验证过手性」）：' +
      options.fixture +
      ' 第 ' +
      options.guardFrame +
      ' 帧 · ' +
      options.width +
      '×' +
      options.height +
      ' · 机位 ' +
      options.camera,
  );
  if (failures.length > 0) lines.push(...failures.map((line) => '  ✗ ' + line));
  return { ok: failures.length === 0, lines };
}
