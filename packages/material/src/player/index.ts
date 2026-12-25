/**
 * `@material/player` —— 共享渲染层（Transport / ViewState / 场景 / 人偶 / 呈现解析 / Overlay）。
 *
 * 红线（`AGENTS.md` §4 / R9）：`renderAt(t)` 必须是**纯函数**；
 * 共享层不自己取时钟（宿主调 `transport.tick(dt)` / `advanceTo(t)`）。
 *
 * 当前状态：阶段 ① —— **T08 已落地**（Transport / ViewState / 场景装配 / 人偶剪影 /
 * `resolvePresentation` / `resolveFraming` / Overlay 挂载机制）。
 * ⚠️ **T09 的活**（本棒**只留接缝**，不得当成半成品）：`renderAt` 的**出画**、
 * **相机 6 模式**的摆位、**深度线索多层**的施加、**镜像语义**的施加。
 *
 * ⚠️ **T08 起的 import 边界**（审计 X6 / Y2 · **门禁 ⑭ 静态核对，不是注释**）：
 *   本层**只准** import `@material/material/core/model`（**无 ajv**：类型 + stride + errors + track
 *   + **读包路径 `readMaterial`** + **呈现调色板**）。
 *   **不准** import：
 *   · `@material/material/core` —— 那个入口含**解析器** → 含 ajv 与 schema JSON；
 *   · `@material/material/core/validate` —— 那是**校验器**子路径，**同样**含 ajv
 *     （「独立子路径」只是**不拖累别人**，它自己**照样**把 ajv 拖进 bundle —— 这一条曾被写错过，
 *     现已按门禁 ⑭ 的口径改正）。
 *   · `@material/material/tool` —— **工具端专属**（JointHandle / MarkerHandle 属 T24）。
 *   → ajv ≈ +40 KB gzip 进移动端 bundle（`AGENTS.md` §7.3「移动端体验 > 桌面端功能」）。
 *   → **校验属于导入 / 入库边界**（工具端 `parseMaterial`），不属于运行期读取路径。
 *
 * ⚠️ **朝向原语**（`facingIndex` / `getFacingDiscrete` / `FACING_8_LABELS` 等，T06）
 *   **必须**落在**无 ajv 的子路径**里（`core/model`），**不准**进 `core/index.ts` ——
 *   否则 player 为了读 `facingIndex` 必须 import `core` → ajv 进移动端 bundle → X6 的收益当场归零。
 *   （口径由门禁 ⑭ 守着；见 `后台工具实施计划.md` §4.4 与附录 B 的 T06 条目。）
 */

// ── 时间轴（宿主注入时钟）──
export {
  createTransport,
  frameAt,
  type InterpolationMode,
  type Transport,
  type TransportEvent,
} from './transport.js';

// ── 全局观看状态 ──
export {
  createViewState,
  DEFAULT_CONFIDENCE_THRESHOLD,
  type BackgroundMode,
  type FigureForm,
  type ViewState,
  type ViewStatePatch,
} from './view-state.js';

// ── 呈现与构图解析 ──
export {
  resolveFraming,
  resolveFramingMode,
  resolvePresentation,
  type DepthCue,
  type FramingConfig,
  type FramingMode,
  type ResolvedAspect,
  type ResolvedPresentation,
} from './presentation.js';

// ── 场景与人偶 ──
export { createFigure, type FigureAssembly, type FigureMaterials } from './figure.js';
export { createSceneAssembly, type SceneAssembly } from './scene.js';

// ── Overlay（**只定义接口与挂载机制**；工具端专属实现属 T24）──
export {
  createOverlayHost,
  projectToScreen,
  unprojectFromScreen,
  type Overlay,
  type OverlayContext,
  type OverlayHost,
  type OverlayLayer,
} from './overlay.js';

// ── Player ──
export {
  createPlayer,
  type Player,
  type PlayerEvents,
  type PlayerOptions,
  type ViewConfig,
} from './player.js';

// ── 错误 ──
export { PlayerError, type PlayerErrorCode } from './errors.js';

// ── 档位 / 主题类型（**从无 ajv 的 core 子路径转出**；值本身在 core 的调色板里）──
export type { DeviceTier, ThemeColors, ThemeName } from '@material/material/core/model';
