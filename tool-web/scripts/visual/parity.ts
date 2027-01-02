/**
 * **门禁 ②：跨宿主 parity**（工具端渲染页 vs 产品端页面 · 同一 fixture 同一帧 · 像素级比对）。
 *
 * ⚠️ **它守的是什么**：`AGENTS.md` §4「共享层由工具与产品共用同一份代码」（R10）
 *   → 「工具所见 = 用户所见」是**产品价值的前提**。
 *   而**两份实现必然漂移**（产品端自己画一遍人偶 → 画面慢慢不一样 → 用户学到的东西是错的）
 *   → 这道门禁是**唯一**能抓住它的守门人。
 *
 * ⚠️ **两端读的是同一批字节**：fixture 目录（`packages/material/fixtures/`）→
 *   工具端从 `/fixtures/<名字>` 取，产品端从 `/materials/<名字>` 取 → **同一份包**。
 *   → 两张图只可能因「渲染路径不同」而不同。
 *
 * ⚠️ **不许用固定 sleep**：等两端各自的**就绪信号**（`body[data-render-ready="1"]`）。
 *
 * ⚠️ **阈值由调用方传入**（唯一出处 = `scripts/gate-thresholds.mjs`）→ 本模块**不自带默认值**。
 */
import type { Page } from 'playwright-core';

import { launchBrowser, renderFrame } from './browser.ts';
import { ensureHarnessBuild, ensureProductBuild } from './build.ts';
import { compareImages, decodePng, luminanceMask, type Image } from './pixels.ts';
import { startHarnessServer, startProductServer } from './server.ts';
import type { VisualThresholds } from './thresholds.ts';

/** 一个 parity 用例（**两侧用同一组参数**）。 */
export interface ParityCase {
  /** 用例 id（给人看的）。 */
  readonly id: string;
  /** fixture 名（两端读同一份包）。 */
  readonly fixture: string;
  /** 帧号（帧）。 */
  readonly frame: number;
  /** 人偶形态。 */
  readonly form: 'silhouette' | 'skeleton' | 'both';
  /** 机位。 */
  readonly camera: string;
  /** 设备档位。 */
  readonly tier: string;
  /** 画布宽（像素）。 */
  readonly width: number;
  /** 画布高（像素）。 */
  readonly height: number;
  /** 深度线索的层（空数组 = 一层都不开）。 */
  readonly cues: readonly string[];
  /** 是否镜像。 */
  readonly mirror: boolean;
}

/**
 * **parity 的用例表**。
 *
 * ⚠️ **刻意覆盖不同维度**：形态（3 种）× 机位（4 种）× 档位（3 种）× 视口（2 种）× 层开关
 *   —— 少覆盖一个维度，就等于给那个维度开一个**没人守的口子**。
 */
export const PARITY_CASES: readonly ParityCase[] = [
  {
    id: 'v1-minimal__front__both__mid__960x540__f0',
    fixture: 'v1-minimal',
    frame: 0,
    form: 'both',
    camera: 'front',
    tier: 'mid',
    width: 960,
    height: 540,
    cues: ['painter', 'stroke_width', 'brightness', 'back_dim'],
    mirror: false,
  },
  {
    id: 'v1-minimal__side__skeleton__mid__960x540__f15',
    fixture: 'v1-minimal',
    frame: 15,
    form: 'skeleton',
    camera: 'side',
    tier: 'mid',
    width: 960,
    height: 540,
    cues: ['painter', 'stroke_width', 'brightness', 'back_dim'],
    mirror: false,
  },
  {
    id: 'v1-full__front__both__high__640x360__f15',
    fixture: 'v1-full',
    frame: 15,
    form: 'both',
    camera: 'front',
    tier: 'high',
    width: 640,
    height: 360,
    cues: ['painter', 'stroke_width', 'brightness', 'back_dim'],
    mirror: false,
  },
  {
    id: 'v1-full__back__both__mid__960x540__f0',
    fixture: 'v1-full',
    frame: 0,
    form: 'both',
    camera: 'back',
    tier: 'mid',
    width: 960,
    height: 540,
    cues: ['painter', 'stroke_width', 'brightness', 'back_dim'],
    mirror: false,
  },
  {
    id: 'v1-minimal__front__silhouette__low__960x540__f0__no-brightness',
    fixture: 'v1-minimal',
    frame: 0,
    form: 'silhouette',
    camera: 'front',
    tier: 'low',
    width: 960,
    height: 540,
    cues: ['painter', 'stroke_width', 'back_dim'],
    mirror: false,
  },
];

/**
 * **反例用例的判据**：镜像版与不镜像版的差异像素 **≥ 前景墨量的这个比例**。
 *
 * ⚠️ **为什么用「前景墨量」而不是「整幅画面的百分比」**：人偶只占画面的一小块
 *   （实测 v1-minimal 第 15 帧侧视：人偶墨量约 4 千 px / 整幅 51.8 万 px ≈ **0.8%**）→
 *   「整幅的 1%」这个门槛**比人偶本身还大** → 判据会**永远不成立**（假红，且与事实无关）。
 * → 真正要证明的是「**镜像真的把画面挪动了**」→ 判据 = 挪动的像素量相对**人偶自身大小**的比例。
 */
export const MIN_MIRROR_MOVE_RATIO = 0.05;

/**
 * 数一幅画里的**前景墨量**（亮度超阈值的像素数）。
 *
 * @param image 位图
 * @returns 前景像素数
 */
function foregroundCount(image: Image): number {
  const mask = luminanceMask(image, 32);
  let count = 0;
  for (let index = 0; index < mask.data.length; index += 4) {
    if ((mask.data[index] ?? 0) > 0) count += 1;
  }
  return count;
}

/**
 * 在**产品端页面**出画一帧。
 *
 * ⚠️ **参数名与工具端刻意不同**（工具端 `fixture` / 产品端 `material`）：
 *   两端的 URL 口径各自独立 → 「某一端把参数接错了」会表现为**像素不同**（被门禁抓住），
 *   而不是「两边一起错、结果一致」（抓不住）。
 *
 * @param page 页面
 * @param baseUrl 产品端静态服务的基址
 * @param subject 用例
 * @param override 覆盖的参数（反例用：把镜像打开）
 * @returns PNG 字节
 */
async function renderProductFrame(
  page: Page,
  baseUrl: string,
  subject: ParityCase,
  override?: { readonly mirror?: boolean },
): Promise<Buffer> {
  // ⚠️ **视口要比画布大一点**：画布在页面里**居中**（`max-width` 的容器）→ 视口小了会被裁掉。
  await page.setViewportSize({ width: subject.width + 80, height: subject.height + 80 });
  const mirror = override?.mirror ?? subject.mirror;
  const query = new URLSearchParams({
    material: subject.fixture,
    base: '/materials',
    frame: String(subject.frame),
    form: subject.form,
    camera: subject.camera,
    tier: subject.tier,
    width: String(subject.width),
    height: String(subject.height),
    cues: subject.cues.length === 0 ? 'none' : subject.cues.join(','),
    mirror: mirror ? '1' : '0',
    parity: '1',
  });
  await page.goto(`${baseUrl}/index.html?${query.toString()}`, { waitUntil: 'load' });
  // ⚠️ **同时等「就绪」或「出错」** → 出错时立刻失败并打印真实错误（不靠固定 sleep）。
  await page.waitForSelector('body[data-render-ready="1"], body[data-render-error="1"]', {
    timeout: 120000,
  });
  const failure = await page.evaluate(
    () => (window as unknown as { __renderError?: string }).__renderError ?? null,
  );
  if (failure !== null) {
    throw new Error(`产品端页面报错：${failure}`);
  }
  return await page.locator('canvas').screenshot({ type: 'png' });
}

/** parity 的结果。 */
export interface ParityOutcome {
  /** 是否通过。 */
  readonly ok: boolean;
  /** 逐条输出（给人看的）。 */
  readonly lines: readonly string[];
}

/**
 * 跑一遍跨宿主 parity。
 *
 * @param thresholds 阈值（唯一出处 = `scripts/gate-thresholds.mjs`）
 * @returns 结果
 */
export async function runCrossHostParity(thresholds: VisualThresholds): Promise<ParityOutcome> {
  const lines: string[] = [];
  await ensureHarnessBuild();
  await ensureProductBuild();
  const toolServer = await startHarnessServer();
  const productServer = await startProductServer();
  const browser = await launchBrowser();
  const failures: string[] = [];
  try {
    const context = await browser.newContext({ deviceScaleFactor: 1 });
    const toolPage = await context.newPage();
    const productPage = await context.newPage();

    for (const subject of PARITY_CASES) {
      const toolPng = await renderFrame(toolPage, toolServer.baseUrl, subject);
      const productPng = await renderProductFrame(productPage, productServer.baseUrl, subject);
      const result = compareImages(decodePng(toolPng), decodePng(productPng), thresholds.pixelThreshold);
      const ok =
        result.diffRatio < thresholds.maxDiffRatio &&
        result.avgColorDeltaRatio < thresholds.maxAvgColorDeltaRatio;
      if (!ok) {
        failures.push(
          subject.id +
            '：工具端 vs 产品端差异 ' +
            result.diffPixels +
            '/' +
            result.totalPixels +
            '（' +
            (result.diffRatio * 100).toFixed(4) +
            '%）、平均色差 ' +
            (result.avgColorDeltaRatio * 100).toFixed(5) +
            '%',
        );
      }
      lines.push(
        '  ' +
          (ok ? '✓' : '✗') +
          ' ' +
          subject.id +
          ' —— 差异 ' +
          result.diffPixels +
          ' px（' +
          (result.diffRatio * 100).toFixed(4) +
          '%）、平均色差 ' +
          (result.avgColorDeltaRatio * 100).toFixed(5) +
          '%',
      );
    }

    // ⚠️ **反例用例**（两条）：证明「比对有牙」，也证明「镜像开关两端一样」。
    //   ① **镜像两端一致**：工具端镜像帧 vs 产品端镜像帧 → 必须一致
    //      （否则「产品端把 mirror 参数接错了」→ 画面左右相反 → **用户学反**）；
    //   ② **比对能发现差异**：工具端不镜像帧 vs 产品端镜像帧 → 差异必须**挪动了人偶**
    //      （差异像素 ≥ 人偶墨量的 5%）→ 否则「两边永远一样」可能是**恒真**的
    //      （比对逻辑坏了也照样绿 · 登记了 ≠ 会被验）。
    const control = PARITY_CASES[1] ?? PARITY_CASES[0];
    if (control !== undefined) {
      const toolNormal = decodePng(
        await renderFrame(toolPage, toolServer.baseUrl, control),
      );
      const toolMirror = decodePng(
        await renderFrame(toolPage, toolServer.baseUrl, { ...control, mirror: !control.mirror }),
      );
      const productMirror = decodePng(
        await renderProductFrame(productPage, productServer.baseUrl, control, {
          mirror: !control.mirror,
        }),
      );

      // ① 镜像两端一致。
      const same = compareImages(toolMirror, productMirror, thresholds.pixelThreshold);
      const sameOk =
        same.diffRatio < thresholds.maxDiffRatio &&
        same.avgColorDeltaRatio < thresholds.maxAvgColorDeltaRatio;
      if (!sameOk) {
        failures.push(
          '**镜像两端不一致**：工具端镜像帧与产品端镜像帧差异 ' +
            same.diffPixels +
            ' px（' +
            (same.diffRatio * 100).toFixed(4) +
            '%）→ 产品端的 mirror 参数没接对 → **画面左右相反** → 判红',
        );
      }
      lines.push(
        '  ' +
          (sameOk ? '✓' : '✗') +
          ' 反例 ①（镜像两端一致）—— 差异 ' +
          same.diffPixels +
          ' px（' +
          (same.diffRatio * 100).toFixed(4) +
          '%）',
      );

      // ② 比对能发现差异（差异像素 ≥ 人偶墨量的 5%）。
      const moved = compareImages(toolNormal, productMirror, 0);
      const ink = foregroundCount(toolNormal);
      const minMoved = Math.max(1, Math.round(ink * MIN_MIRROR_MOVE_RATIO));
      if (moved.diffPixels < minMoved) {
        failures.push(
          '**反例用例不成立**：把产品端那一帧镜像后，与工具端的图只差 ' +
            moved.diffPixels +
            ' px（人偶墨量 ' +
            ink +
            ' px → 门槛 ' +
            minMoved +
            ' px）→ 这道门禁**抓不住**「两端画得不一样」→ 判红（不许拿恒真断言当守门人）',
        );
      }
      lines.push(
        '  ' +
          (moved.diffPixels >= minMoved ? '✓' : '✗') +
          ' 反例 ②（比对有牙）—— 镜像后差异 ' +
          moved.diffPixels +
          ' px（人偶墨量 ' +
          ink +
          ' px → 门槛 ' +
          minMoved +
          ' px = 墨量的 ' +
          (MIN_MIRROR_MOVE_RATIO * 100).toFixed(0) +
          '%）',
      );
    }

    await context.close();
  } finally {
    await browser.close();
    await productServer.close();
    await toolServer.close();
  }

  lines.push(
    'parity 用例 ' +
      PARITY_CASES.length +
      ' 组 + 反例 1 组；阈值：差异像素占比 < ' +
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
