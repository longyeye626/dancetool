/**
 * **浏览器驱动** —— 用**本机已装的 Edge**（不下载浏览器）出画。
 *
 * ⚠️ **启动参数来自 `paths.ts`（唯一一份）**：基线**生成**与门禁**比对**必须用同一套
 *   （含**软件渲染**）→ 否则两次跑出的像素不同 → 基线永远红。
 *
 * ⚠️ **不许用固定 sleep**：等 `<body data-render-ready="1">` 这个**确定的就绪信号**。
 */
import { chromium, type Browser, type Page } from 'playwright-core';

import { BROWSER_ARGS, EDGE_PATH_ENV, edgeTriedPaths, findEdge } from './paths.ts';

/** 一次出画请求。 */
export interface RenderRequest {
  /** fixture 名。 */
  readonly fixture: string;
  /** 帧号。 */
  readonly frame: number;
  /** 人偶形态。 */
  readonly form: string;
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
 * 启动浏览器（**headless + 软件渲染**）。
 *
 * @returns 浏览器句柄
 */
export async function launchBrowser(): Promise<Browser> {
  // ⚠️ **浏览器不可用 = 判红**（审计 AK2 · P2 / AF2）：基线已入库却无比对 = 自相矛盾状态。
  const executablePath = findEdge();
  if (executablePath === undefined) {
    throw new Error(
      '**找不到可用的本机浏览器**（已试：' +
        edgeTriedPaths().join('、') +
        '）—— 视觉回归需要浏览器出画（本项目**不下载浏览器**，也不用 playwright install）；' +
        '可用环境变量 ' +
        EDGE_PATH_ENV +
        ' 指定本机 Edge 的可执行文件。',
    );
  }
  return chromium.launch({
    executablePath,
    headless: true,
    args: [...BROWSER_ARGS],
  });
}

/**
 * 出画一帧（**等就绪信号**，不靠 sleep）。
 *
 * @param page 页面
 * @param baseUrl 静态服务的基址
 * @param request 出画请求
 * @returns PNG 字节
 */
export async function renderFrame(
  page: Page,
  baseUrl: string,
  request: RenderRequest,
): Promise<Buffer> {
  await page.setViewportSize({ width: request.width, height: request.height });
  const query = new URLSearchParams({
    fixture: request.fixture,
    frame: String(request.frame),
    form: request.form,
    camera: request.camera,
    tier: request.tier,
    width: String(request.width),
    height: String(request.height),
    cues: request.cues.length === 0 ? 'none' : request.cues.join(','),
    mirror: request.mirror ? '1' : '0',
  });
  await page.goto(`${baseUrl}/harness.html?${query.toString()}`, { waitUntil: 'load' });
  // ⚠️ **同时等「就绪」或「出错」**（第三十八轮 · 审计 **AK4 · P3**）：
  //   只等 ready → 渲染页出错时**每帧等满 120 s**（26 帧 ≈ 52 分钟才判红），
  //   而且失败信息是「等待选择器超时」而不是**真实错误**。
  //   → 出错时渲染页会置 `data-render-error="1"` → 这里**立刻**失败并打印真实错误。
  await page.waitForSelector('body[data-render-ready="1"], body[data-render-error="1"]', {
    timeout: 120000,
  });
  const failure = await page.evaluate(
    () => (window as unknown as { __renderError?: string }).__renderError ?? null,
  );
  if (failure !== null) {
    throw new Error(`渲染页报错：${failure}`);
  }
  const canvas = page.locator('canvas');
  return await canvas.screenshot({ type: 'png' });
}
