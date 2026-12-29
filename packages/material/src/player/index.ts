/**
 * `@material/player` —— 共享渲染层（Transport / ViewState / 场景 / 人偶 / 呈现解析 / Overlay）。
 *
 * 红线（`AGENTS.md` §4 / R9）：`renderAt(t)` 必须是**纯函数**；
 * 共享层不自己取时钟（宿主调 `transport.tick(dt)` / `advanceTo(t)`）。
 *
 * 当前状态：阶段 ① —— **T09 已落地**（T08 的装配层 + `renderAt` 的**出画** /
 * **相机 6 模式**的摆位 / **深度线索四层**的逐层施加 / **镜像语义**的施加 /
 * **无 WebGL 的投影路径**）。
 * ⚠️ **T10 的活**（**不在本棒**）：视觉基线（`__snapshots__`）/ 门禁 ① 视觉回归 / 镜像守门 ①。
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
export {
  createFigure,
  resolveFigureForm,
  resolveFigureVisibility,
  type FigureAssembly,
  type FigureDrawItem,
  type FigureFormVisibility,
  type FigureItemKind,
  type FigureMaterials,
  type FigureVisibility,
} from './figure.js';
export { createSceneAssembly, type SceneAssembly } from './scene.js';

// ── 相机档位（T09 · 六种机位的摆位）──
export {
  CAMERA_FOV_DEG,
  CAMERA_MODES,
  framedDistanceM,
  resolveCameraPose,
  resolvePrimaryTrack,
  type CameraMode,
  type CameraPose,
} from './camera.js';

// ── 姿态采样（T09 · 可见性判定的唯一实现）──
export {
  resolveOmittedFlags,
  samplePose,
  sideOf,
  type JointSide,
  type PoseSample,
} from './pose.js';

// ── 渲染计划（T09 · **纯计算**的出画描述；无 WebGL 也能拿到）──
export {
  buildRenderPlan,
  type PlanViewport,
  type PlannedDraw,
  type PlannedItem,
  type PlannedItemKind,
  type PlannedJoint,
  type PlannedMember,
  type RenderPlan,
  type RenderPlanInput,
} from './render-plan.js';

// ── 俯视队形图（T25 · **唯一的绘制实现** · 三个消费者共用）──
// ⚠️ **越界判定的唯一实现必须从本入口导出**（审计 **BY4 · P3**）：
//   `isWithinStage` / `FormationDrawReport` **只**在 `formation-view.ts` 里 export 时
//   → 消费方（导出处理器 T27 / 产品端）**拿不到唯一实现** → 极可能**另写一份**边界判断
//   → **两份口径分叉**（几层各说各话、都不报错）。
export {
  DEFAULT_FORMATION_STAGE_BOUNDS,
  FORMATION_STAGE_X_RANGE_M,
  FORMATION_STAGE_Z_RANGE_M,
  drawFormation,
  formationFacingDirection,
  isWithinStage,
  formationFacingLabel,
  projectStageToFormation,
  resolveFormationPresentation,
  sampleFormationTrack,
  type FormationCanvasContext,
  type FormationDrawReport,
  type FormationEvent,
  type FormationKeyPoint,
  type FormationMember,
  type FormationPresentation,
  type FormationProjection,
  type FormationRootTrack,
  type FormationStageAxis,
  type FormationStageBounds,
  type FormationViewOptions,
} from './formation-view.js';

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
