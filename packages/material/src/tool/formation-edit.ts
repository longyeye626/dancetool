/**
 * **队形编辑**（实施计划 **T25** · `@material/tool`）—— 拖拽编辑的**关键点模型**。
 *
 * ⚠️ **为什么住在 `@material/tool`**（`AGENTS.md` §4）：队形图的**编辑**是工具端专属
 *   → 放进 core / player 会把「只有工具端才用的分支」带进共享层（明令禁止）。
 *   → **绘制**在 `@material/player`（`drawFormation`）· **编辑**在这里。
 *
 * ⚠️ **复用既有原语，不另写一份**：
 *   · 走位修正 → `setRootInTrack`（平移该帧全部关节的水平分量 · T24）；
 *   · 朝向覆盖 → `overrideFacingPointInTrack`（**吸附到扇区中心** + **一次区间级登记**）；
 *   · 8 点档位角 → `FACING_SECTOR_ANGLES_RAD`（T24 已有的那一份）；
 *   · 扇区归属 → core 的 `facingIndex`（**不许**在本目录手抄角度表）；
 *   · 折线插值 → player 的 `sampleFormationTrack`（**一份实现**）。
 *
 * ⚠️ **帧号 = 全局帧号**（`AGENTS.md` §3.3）。
 *
 * 红线（`AGENTS.md` §4）：本文件不读时钟、不发网络、不持久化。
 */
import { facingIndex, recordFacingOverride, type TrackView } from '@material/material/core/model';
import {
  sampleFormationTrack,
  type FormationKeyPoint,
  type FormationRootTrack,
} from '@material/material/player';

import {
  FACING_SECTOR_ANGLES_RAD,
  overrideFacingPointInTrack,
  setRootInTrack,
  type MotionEditInput,
  type MotionEditResult,
} from './motion-ops.js';

/** 关键点被吸附到的**帧号**（拖拽时的最小步长，单位 = 帧）。 */
export const FORMATION_KEY_POINT_FRAME_STEP = 1;

/**
 * 朝向角 → **8 点方位序号**（**下标 0 → 1 点**）。
 *
 * ⚠️ **复用 core 的 `facingIndex`**（唯一实现路径 · 审计 G5）→ 不在本目录手抄角度表。
 *
 * @param facing 朝向角（**弧度**）
 * @returns 方位序号（0 ~ 7）
 */
export function formationFacingPointIndex(facing: number): number {
  return facingIndex(facing);
}

/**
 * **8 点方位序号** → 该档位的**扇区中心角**（**弧度**）。
 *
 * ⚠️ **写落盘前必须吸附到扇区中心**（审计 **AA1**）：`facing` 落盘是 float32
 *   → 扇区边界角量化后会**翻到另一个扇区**（差一整个 45°，且**不报错**）。
 *
 * @param index 方位序号（0 ~ 7；0 → 1 点）
 * @returns 扇区中心角（**弧度**）
 * @throws {RangeError} 序号越界时
 */
export function formationFacingPointAngle(index: number): number {
  const angle = FACING_SECTOR_ANGLES_RAD[index];
  if (angle === undefined) throw new RangeError(`8 点方位序号越界：${index}`);
  return angle;
}

/**
 * **插入 / 替换**一个关键点（**按时间升序**保持有序）。
 *
 * ⚠️ **同一个时刻只留一个点**（替换，不追加）→ 拖同一个点两次不会堆出两个点。
 *
 * @param points 现有关键点（**按时间升序**）
 * @param point 要插入 / 替换的关键点
 * @returns 新的关键点列表（**新数组**；原数组不动）
 */
export function upsertFormationKeyPoint(
  points: readonly FormationKeyPoint[],
  point: FormationKeyPoint,
): FormationKeyPoint[] {
  const next = points.filter((item) => item.time !== point.time);
  next.push(point);
  next.sort((a, b) => a.time - b.time);
  return next;
}

/**
 * 把**关键点**摊成**逐帧**的走位与朝向（**折线** · 计划 §9.4）。
 *
 * ⚠️ **折线、不是曲线**：队长变化是**折线**（人走出来的形状）
 *   → 关键点之间**线性插值**（不是样条 / 不是贝塞尔）。
 * ⚠️ **插值只有一份实现**：走 player 的 `sampleFormationTrack`（**折线**）。
 *
 * @param points 关键点（**按时间升序**）
 * @param startFrame 起始**全局帧号**（闭）
 * @param endFrame 结束**全局帧号**（**开**）
 * @param fps 帧率（`choreo.fps`）
 * @returns 逐帧的走位与朝向
 */
export function formationFramesFromKeyPoints(
  points: readonly FormationKeyPoint[],
  startFrame: number,
  endFrame: number,
  fps: number,
): Array<{ frame: number; x: number; z: number; facing: number }> {
  const track: FormationRootTrack = { memberId: 'formation', points };
  const frames: Array<{ frame: number; x: number; z: number; facing: number }> = [];
  for (let frame = startFrame; frame < endFrame; frame += 1) {
    const sample = sampleFormationTrack(track, frame / fps);
    if (sample === null) continue;
    frames.push({ frame, x: sample.x, z: sample.z, facing: sample.facing });
  }
  return frames;
}

/**
 * **走位修正**（拖成员位置点）—— 复用 T24 的 `setRootInTrack`。
 *
 * ⚠️ **`kind == "full"` 的成员**：`setRootInTrack` 会**平移该帧全部关节的水平分量**
 *   （= 「`hips` 的水平投影」那一条路）→ 不会出现「身体还在老位置、只有髋部被搬过去」。
 *
 * @param input 编辑输入（轨道 + 原缓冲）
 * @param frame 目标帧（**全局帧号**）
 * @param x 新的走位横坐标（**米**）
 * @param z 新的走位纵深坐标（**米**）
 * @returns 编辑后的**新**轨数据（原缓冲不动）
 */
export function applyFormationRootEdit(
  input: MotionEditInput,
  frame: number,
  x: number,
  z: number,
): MotionEditResult {
  return setRootInTrack(input, frame, x, z);
}

/**
 * **朝向着陆成 8 点整数档**（拖朝向箭头）—— 复用 T24 的 `overrideFacingPointInTrack`。
 *
 * ⚠️ **落成 8 点整数档**（计划 §9.4：「更省事」）：编辑时**不逐度调**
 *   → 一次拖拽 = 一个确定的方位 → 用户**看得懂**、也**不会**拖出 43.7° 这种没人能复现的角度。
 * ⚠️ **登记走 core**（审计 **F7**）→ 记录进包内 `annotations.facing_overrides`。
 *
 * @param input 编辑输入（轨道 + 原缓冲）
 * @param startFrame 区间起始**全局帧号**（闭）
 * @param endFrame 区间结束**全局帧号**（**开**）
 * @param pointIndex 8 点方位序号（0 ~ 7；0 → 1 点）
 * @returns 编辑后的**新**轨数据（原缓冲不动）
 */
export function applyFormationFacingEdit(
  input: MotionEditInput,
  startFrame: number,
  endFrame: number,
  pointIndex: number,
): MotionEditResult {
  return overrideFacingPointInTrack(
    input,
    startFrame,
    endFrame,
    formationFacingPointAngle(pointIndex),
  );
}

/**
 * **登记队形朝向拖拽的那一段覆盖**（**走 core 的登记口** · 审计 **BX1 · P2**）。
 *
 * ⚠️ **为什么必须登记**：数据改了、登记没改 → 不变式 ⑧「按记录跳过」跳不掉那些帧
 *   → **假红**（数据本身是对的，登记是旧的）→ 登记与数据**必须同一个请求**
 *   （审计 **BU3** 同款口径）。
 * ⚠️ **登记由 core 算**（`recordFacingOverride` → **帧→秒的换算只发生在 core 的一处**）
 *   → 前端**不许**自己拼登记（审计 **F7**）。
 * ⚠️ **登记区间 = 实际写入的那些帧**（**逐段连续**，不外扩）
 *   → 多覆盖一帧 = 不变式 ⑧ 白白跳过一个**本该被检查**的帧 → **假绿**。
 *
 * @param track 目标轨（**运行时轨道视图** · 登记口在它身上）
 * @param frames 这次**实际写入**的帧号（**全局帧号**）
 */
export function recordFormationFacingOverride(track: TrackView, frames: readonly number[]): void {
  if (frames.length === 0) return;
  const sorted = [...frames].sort((left, right) => left - right);
  // ⚠️ **该轨覆盖的全局帧区间**（`AGENTS.md` §3.3）：`[startIndex, startIndex + 轨长)`。
  const first = track.startIndex;
  const last = track.startIndex + track.frameCount;
  let runStart: number | null = null;
  let previous: number | null = null;
  const flush = (): void => {
    if (runStart === null || previous === null) return;
    const start = Math.max(runStart, first);
    const end = Math.min(previous + 1, last);
    if (start < end) recordFacingOverride(track, start, end, 'manual_point');
  };
  for (const frame of sorted) {
    if (previous !== null && frame === previous) continue;
    if (runStart === null) {
      runStart = frame;
      previous = frame;
      continue;
    }
    if (previous !== null && frame === previous + 1) {
      previous = frame;
      continue;
    }
    flush();
    runStart = frame;
    previous = frame;
  }
  flush();
}

/**
 * 造一条**走位轨**（给 `drawFormation` 用）。
 *
 * @param memberId 成员 id
 * @param points 关键点（**按时间升序**）
 * @returns 走位轨
 */
export function buildFormationRootTrack(
  memberId: string,
  points: readonly FormationKeyPoint[],
): FormationRootTrack {
  return { memberId, points };
}
