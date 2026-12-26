/**
 * **渲染页入口** —— 用**真实的 `@material/player`** 把一帧画到**尺寸精确等于 width × height** 的画布上。
 *
 * ⚠️ **出画必须走共享渲染器**（R10 / `AGENTS.md` §7.2「不得另写一套离屏渲染」）：
 *   本文件只做三件事：① 读 URL 参数 → ② 装配 Player → ③ 出画 + 报就绪。
 *   **没有任何自绘逻辑**（不画人偶、不画线、不画阴影）。
 *
 * ⚠️ **画布尺寸精确**：`player.setRenderSize(width, height)` 之后 `getCanvas()` 建出来的
 *   canvas 的 `width`/`height` **属性**就是 width × height（three 的 WebGL 渲染器直接拿它当绘图缓冲）
 *   → 截图的像素尺寸 = 请求的像素尺寸，**不缩放**（CSS 也不缩放）。
 *
 * ⚠️ **就绪信号**：`window.__renderReady = true` + `<body data-render-ready="1">`，
 *   且**在两帧 rAF 之后**才置位（确保这一帧真的被合成上屏）——
 *   截图工具**等这个信号**，**不许用固定 sleep 撞运气**。
 */
import { createPlayer, createViewState } from '@material/material/player';

import { loadFixture } from './fixture-loader';
import { parseHarnessParams } from './params';

declare global {
  interface Window {
    /** 就绪信号（截图工具等它）。 */
    __renderReady?: boolean;
    /** 出错信号（截图工具读它 → 直接判红，而不是截一张空图）。 */
    __renderError?: string;
  }
}

/**
 * 等两帧 `requestAnimationFrame`（确保 WebGL 的这一帧已被合成上屏）。
 *
 * @returns 完成的 promise
 */
function nextPaint(): Promise<void> {
  return new Promise((resolve) => {
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        resolve();
      });
    });
  });
}

/**
 * 主流程。
 */
async function main(): Promise<void> {
  const params = parseHarnessParams(window.location.search);
  const stage = document.getElementById('stage');
  if (stage === null) throw new Error('找不到 #stage 挂载点（harness.html）');

  const material = await loadFixture(params.fixture);
  const viewState = createViewState({
    mirror: params.mirror,
    figure: params.form,
    depthCues: params.cues,
  });
  const player = createPlayer({
    material,
    viewState,
    deviceTier: params.tier,
    view: { camera: params.camera, aspect: 'auto', framing: 'auto' },
    container: stage,
  });

  // ⚠️ **先定尺寸再取画布** → canvas 的属性尺寸 = 请求的尺寸（不缩放）。
  player.setRenderSize(params.width, params.height);
  const canvas = player.getCanvas();
  canvas.style.width = `${params.width}px`;
  canvas.style.height = `${params.height}px`;

  const fps = material.choreo.fps;
  player.renderAt(params.frame / fps);

  await nextPaint();

  window.__renderReady = true;
  document.body.dataset.renderReady = '1';
}

main().catch((error: unknown) => {
  // ⚠️ **这里就是「结束」信号**（第三十八轮 · 审计 **AK4 · P3**）：
  //   截图工具（`tool-web/scripts/visual/browser.ts`）**同时等**
  //   `data-render-ready="1"` **或** `data-render-error="1"`
  //   → 出错时**立刻**失败并打印真实错误，而不是**每帧等满 120 s**。
  //   ⚠️ **顺序要紧**：先写 `__renderError`、再置属性 → 工具一看到属性就能读到错误内容。
  window.__renderError = String(error);
  document.body.dataset.renderError = '1';
  console.error('[harness] 渲染失败', error);
});
