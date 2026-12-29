/**
 * **导出桥**（导出页 ↔ 驱动脚本之间的那座桥）—— **类型**。
 *
 * ⚠️ **为什么单独一个模块**：导出页（浏览器里）与驱动脚本（Node 里）**都要**用这个形状
 * → 放一处 → **不会分叉**；而驱动脚本**不许** import 导出页的入口
 * （那会把页面代码在 Node 里跑一遍）。
 */

/** **导出页**暴露给驱动脚本的那座桥（`window.__export`）。 */
export interface ExportBridge {
  /** **就绪信号**（驱动脚本等它 → **不许**用固定 sleep 撞运气）。 */
  ready: boolean;
  /** 帧数（`choreo.frame_count`）。 */
  frameCount: number;
  /** 帧率（`choreo.fps`）。 */
  fps: number;
  /** 渲染并读回一帧（**base64 的 RGBA**）。 */
  renderFrame(t: number): Promise<string>;
  /** 队形图（**PNG 的 data URL**）。 */
  formationDataUrl(time: number): string;
  /** 封面（**JPEG 的 data URL**）。 */
  coverDataUrl(frame: number): string;
  /** **封面帧号**（§11.4 的挑选结果；**没有候选时为 `null`**）。 */
  coverFrame(): number | null;
}

declare global {
  interface Window {
    /** **导出桥**（驱动脚本用）。 */
    __export?: ExportBridge;
  }
}