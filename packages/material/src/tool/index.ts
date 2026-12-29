/**
 * `@material/tool` —— **工具端专属**的编辑层（关节手柄 / 运动数据编辑）。
 *
 * ⚠️ **红线**（`AGENTS.md` §4）：工具端专有分支一律放这里，**不得**进入 core / player
 *   （「JointHandle / MarkerHandle 一律放 `@material/tool`」是明文禁令）。
 * ⚠️ **门禁 ⑬ 的扫描范围 = 共享层全量**（core + player + **tool** · 审计 **BM2**）
 *   → 本目录**同样**不许有 fetch / localStorage / `Math.random()` / `performance.now()`
 *   / 写死的色值与线宽。
 * ⚠️ **运行期依赖 ⊆ `{three, ajv, ajv-formats}`**（门禁 ⑯ 的可达图**含本目录**）。
 *
 * **本目录的四个模块**：
 * · `buffer-track.ts` —— 缓冲支撑的轨道视图（让 core 的原语作用在**一份拷贝**上）；
 * · `motion-ops.ts` —— 左右对调 / 批量翻转 / 8 点覆盖 / 关节修正（**纯函数**）；
 * · `joint-handle.ts` —— 关节手柄 overlay（命中测试 / 拖拽回调）；
 * · `formation-edit.ts` —— **队形编辑**（T25：关键点模型 / 拖拽落库 / 8 点整数档）。
 */
export {
  BufferFullTrack,
  BufferRootTrack,
  type BufferTrack,
} from './buffer-track.js';
export {
  FACING_SECTOR_ANGLES_RAD,
  describeFacing,
  facingSectorLabel,
  flipFacingInTrack,
  overrideFacingPointInTrack,
  setJointPositionInTrack,
  setRootInTrack,
  swapLeftRightInTrack,
  type MotionEditInput,
  type MotionEditResult,
} from './motion-ops.js';
export {
  createJointHandleHost,
  createJointHandleOverlay,
  type JointHandleOverlay,
  type JointHandleOverlayOptions,
  type JointHandleScreenPosition,
} from './joint-handle.js';
export {
  FORMATION_KEY_POINT_FRAME_STEP,
  applyFormationFacingEdit,
  applyFormationRootEdit,
  buildFormationRootTrack,
  formationFacingPointAngle,
  formationFacingPointIndex,
  formationFramesFromKeyPoints,
  recordFormationFacingOverride,
  upsertFormationKeyPoint,
} from './formation-edit.js';
