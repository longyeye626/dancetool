/**
 * **门禁 ⑪：镜像守门 ①（假人偶版）** —— **颜色证据 + 几何证据**双证据。
 *
 * ⚠️ **为什么必须两条证据**（审计 **AB6 · P3**）：
 *   · **颜色证据**：解剖学左（红）像素的重心 x 在镜像图里必须满足 `x_mirror ≈ width − x_normal`，
 *     且两图的红色像素**总量相等**（颜色**始终**标记解剖学左右，镜像**不换边**）。
 *   · **几何证据**：镜像图的**非颜色结构**（亮度掩码）与「非镜像图**水平翻转**」一致
 *     → 证明**确实发生了水平翻转**。
 *   → 渲染器哪天不用解剖学配色（左右同色）→ 水平翻转后的画面与原画面**逐像素相同**
 *     → **视觉基线照样是绿的** → 所以**视觉基线替代不了它**。
 *
 * ⚠️ **断言对象是「画面」（PNG 像素）**，不是渲染计划。
 *
 * ⚠️ **几何证据必须「非空洞」**：本门禁**自证**被测画面左右**不对称**
 *   （掩码与其水平翻转的差异必须够大）→ 否则「翻转前后一样」会变成恒真断言。
 *
 * ⚠️ **为什么几何证据用「侧视 + 低亮度阈值」**：
 *   · 侧视的画面**左右不对称**（人体前后轮廓不对称）→ 翻转与否**看得出来**；
 *   · 低亮度阈值（8/255）把**整个人体**都圈进来（不靠亮度分前后）→ 掩码**只反映几何**；
 *     实测：真镜像的掩码差 **0.006%**，不翻转时的差 **1.56%** → 分离度约 260 倍。
 */
import { launchBrowser, renderFrame } from './browser.ts';
import { ensureHarnessBuild } from './build.ts';
import {
  blueStats,
  compareImages,
  decodePng,
  flipHorizontal,
  luminanceMask,
  redStats,
} from './pixels.ts';
import { startHarnessServer } from './server.ts';
import type { MirrorThresholds } from './thresholds.ts';

/** 镜像守门的参数。 */
export interface MirrorGuardOptions {
  /** 阈值（由 `scripts/check.mjs` 传入）。 */
  readonly thresholds: MirrorThresholds;
  /** fixture 名。 */
  readonly fixture: string;
  /** 帧号。 */
  readonly frame: number;
  /** 人偶形态。 */
  readonly form: string;
  /** 设备档位。 */
  readonly tier: string;
  /** 画布宽（像素）。 */
  readonly width: number;
  /** 画布高（像素）。 */
  readonly height: number;
  /** **颜色证据**用的机位（正对镜头 → 解剖学左手在画面右侧）。 */
  readonly colorCamera: string;
  /** **几何证据**用的机位（侧视 → 画面左右**不对称** → 几何证据非空洞）。 */
  readonly geometryCamera: string;
}

/** 门禁的结果。 */
export interface MirrorGuardOutcome {
  /** 是否通过。 */
  readonly ok: boolean;
  /** 逐条输出（给人看的）。 */
  readonly lines: readonly string[];
}

/** 亮度掩码的阈值（低阈值 = 把**整个人体**圈进来，掩码只反映几何）。 */
const MASK_LUMA_THRESHOLD = 8;

/**
 * 跑一遍镜像守门 ①。
 *
 * @param options 参数
 * @returns 结果
 */
export async function runMirrorGuard(options: MirrorGuardOptions): Promise<MirrorGuardOutcome> {
  const lines: string[] = [];
  const failures: string[] = [];

  await ensureHarnessBuild();
  const server = await startHarnessServer();
  const browser = await launchBrowser();
  try {
    const context = await browser.newContext({ deviceScaleFactor: 1 });
    const page = await context.newPage();

    const base = {
      fixture: options.fixture,
      frame: options.frame,
      form: options.form,
      tier: options.tier,
      width: options.width,
      height: options.height,
      cues: ['painter', 'stroke_width', 'brightness', 'back_dim'],
    } as const;

    const colorNormal = decodePng(
      await renderFrame(page, server.baseUrl, {
        ...base,
        camera: options.colorCamera,
        mirror: false,
      }),
    );
    const colorMirror = decodePng(
      await renderFrame(page, server.baseUrl, {
        ...base,
        camera: options.colorCamera,
        mirror: true,
      }),
    );
    const geoNormal = decodePng(
      await renderFrame(page, server.baseUrl, {
        ...base,
        camera: options.geometryCamera,
        mirror: false,
      }),
    );
    const geoMirror = decodePng(
      await renderFrame(page, server.baseUrl, {
        ...base,
        camera: options.geometryCamera,
        mirror: true,
      }),
    );

    // ── 颜色证据 ──────────────────────────────────────────────────────────
    const redNormal = redStats(colorNormal);
    const redMirror = redStats(colorMirror);
    const blueNormal = blueStats(colorNormal);
    const expectedCentroid = options.width - redNormal.centroidX;
    const centroidError = Math.abs(redMirror.centroidX - expectedCentroid);
    const countTolerance = Math.max(
      3,
      Math.ceil(redNormal.count * options.thresholds.redCountToleranceRatio),
    );
    const countError = Math.abs(redMirror.count - redNormal.count);
    const redBlueGap = redNormal.centroidX - blueNormal.centroidX;

    if (redNormal.count === 0 || redMirror.count === 0) {
      failures.push(
        '颜色证据：**画面里没有解剖学左（红）像素**（非镜像 ' +
          redNormal.count +
          ' / 镜像 ' +
          redMirror.count +
          '）—— 颜色**始终**标记解剖学左右；左右同色时这一条立刻红',
      );
    }
    if (countError > countTolerance) {
      failures.push(
        '颜色证据：两图的红色像素总量不等（' +
          redNormal.count +
          ' vs ' +
          redMirror.count +
          '，差 ' +
          countError +
          ' > 容差 ' +
          countTolerance +
          '）—— 镜像**不得**改变颜色所标记的解剖学左右',
      );
    }
    if (centroidError > options.thresholds.centroidTolerancePx) {
      failures.push(
        '颜色证据：红色像素重心 x 不满足 x_mirror ≈ width − x_normal（' +
          redMirror.centroidX.toFixed(3) +
          ' vs ' +
          expectedCentroid.toFixed(3) +
          '，误差 ' +
          centroidError.toFixed(3) +
          ' px > ' +
          options.thresholds.centroidTolerancePx +
          '）',
      );
    }
    if (redNormal.count > 0 && redNormal.centroidX <= options.width / 2) {
      failures.push(
        '颜色证据：非镜像视图里解剖学左（红）的重心 x = ' +
          redNormal.centroidX.toFixed(3) +
          ' **不在画面右半边**（width/2 = ' +
          options.width / 2 +
          '）—— 解剖学左手必须出现在画面右侧',
      );
    }
    if (redBlueGap < options.thresholds.minRedBlueGapPx) {
      failures.push(
        '颜色证据：红色重心（' +
          redNormal.centroidX.toFixed(3) +
          '）与蓝色重心（' +
          blueNormal.centroidX.toFixed(3) +
          '）相距仅 ' +
          redBlueGap.toFixed(3) +
          ' px（必须 ≥ ' +
          options.thresholds.minRedBlueGapPx +
          '）—— 左右**不可区分**（左右同色？）',
      );
    }
    lines.push(
      '  颜色证据：红像素 ' +
        redNormal.count +
        ' / ' +
        redMirror.count +
        '（差 ' +
        countError +
        '，容差 ' +
        countTolerance +
        '）；红重心 x ' +
        redNormal.centroidX.toFixed(3) +
        ' → ' +
        redMirror.centroidX.toFixed(3) +
        '（期望 width − x_normal = ' +
        expectedCentroid.toFixed(3) +
        '，误差 ' +
        centroidError.toFixed(3) +
        ' px）；蓝重心 x ' +
        blueNormal.centroidX.toFixed(3) +
        '，红蓝间距 ' +
        redBlueGap.toFixed(3) +
        ' px',
    );

    // ── 几何证据（非颜色结构：亮度掩码；**颜色无关**）────────────────────
    const maskNormal = luminanceMask(geoNormal, MASK_LUMA_THRESHOLD);
    const maskMirror = luminanceMask(geoMirror, MASK_LUMA_THRESHOLD);
    const flippedNormal = flipHorizontal(maskNormal);
    const structure = compareImages(flippedNormal, maskMirror, 0);
    const selfFlip = compareImages(maskNormal, flippedNormal, 0);

    if (structure.diffRatio >= options.thresholds.structureMaxDiffRatio) {
      failures.push(
        '几何证据：镜像图与「非镜像图水平翻转」的亮度掩码不一致（差异 ' +
          structure.diffPixels +
          ' px / ' +
          (structure.diffRatio * 100).toFixed(4) +
          '% ≥ ' +
          (options.thresholds.structureMaxDiffRatio * 100).toFixed(3) +
          '%）—— 镜像**必须**是水平翻转',
      );
    }
    if (selfFlip.diffRatio < options.thresholds.minAsymmetryRatio) {
      failures.push(
        '几何证据**空洞**：被测画面左右**几乎对称**（掩码与其水平翻转的差异只有 ' +
          (selfFlip.diffRatio * 100).toFixed(4) +
          '% < ' +
          (options.thresholds.minAsymmetryRatio * 100).toFixed(3) +
          '%）—— 「翻转前后一样」会变成恒真断言；换一个左右不对称的机位 / fixture',
      );
    }
    lines.push(
      '  几何证据：掩码翻转比对差异 ' +
        structure.diffPixels +
        ' px（' +
        (structure.diffRatio * 100).toFixed(4) +
        '%，必须 < ' +
        (options.thresholds.structureMaxDiffRatio * 100).toFixed(3) +
        '%）；左右不对称的自我翻转差异 ' +
        (selfFlip.diffRatio * 100).toFixed(4) +
        '%（必须 ≥ ' +
        (options.thresholds.minAsymmetryRatio * 100).toFixed(3) +
        '% → 证明证据非空洞）',
    );

    await context.close();
  } finally {
    await browser.close();
    await server.close();
  }

  lines.unshift(
    '镜像守门 ①（假人偶版）：' +
      options.fixture +
      ' 第 ' +
      options.frame +
      ' 帧 · ' +
      options.width +
      '×' +
      options.height +
      ' · 颜色证据机位 ' +
      options.colorCamera +
      ' · 几何证据机位 ' +
      options.geometryCamera,
  );
  if (failures.length > 0) {
    lines.push(...failures.map((line) => '  ✗ ' + line));
  }
  return { ok: failures.length === 0, lines };
}