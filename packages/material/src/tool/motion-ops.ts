/**
 * **运动数据编辑**（实施计划 **T24** · `@material/tool`）—— 左右对调 / 批量翻转 / 8 点覆盖 / 关节修正。
 *
 * ⚠️ **四条纪律**（本模块的公共口径）：
 *   ① **纯函数**：输入的缓冲**一个字节都不动** → 每次都**返回一份新的** `Float32Array`；
 *   ② **复用 core 的原语**：`swapLeftRight` / `flipFacing` / `recordFacingOverride`
 *      **不许**在本目录另写一份（两份实现迟早分叉 → 同一处左右对调做出两种结果，且**不报错**）；
 *   ③ **stride 一律从 core 取**（`core/stride.ts`）—— **不许**手抄 19 / 77 / 3；
 *   ④ **朝向覆盖登记走 core**（审计 **F7**）→ 记录进包内 `annotations.facing_overrides`。
 *
 * ⚠️ **帧号 = 全局帧号**（`AGENTS.md` §3.3）：区间端点与落盘登记**同一套基准**
 *   （`tracks[].start_index`）→ 拿段内局部下标当帧号 → 登记落在**错误的时间窗**（假红 / 假绿）。
 *
 * 红线（`AGENTS.md` §4）：本文件不读时钟、不发网络、不持久化。
 */
import {
  FACING_8_LABELS,
  TrackAccessError,
  flipFacing as flipFacingRange,
  getFacingDiscrete,
  recordFacingOverride,
  snapFacingToSectorCenter,
  strideOf,
  swapLeftRight as swapLeftRightOn,
  type Facing8,
  type TrackView,
  type Vec3,
} from '@material/material/core/model';

import { BufferFullTrack, BufferRootTrack } from './buffer-track.js';

/**
 * 一次运动数据编辑的**输入**。
 */
export interface MotionEditInput {
  /**
   * 运行时轨道视图（**core 支撑**）—— **登记口**在这里。
   *
   * ⚠️ 朝向类编辑会在这条轨上**登记一条覆盖记录**（写进包内 `annotations.facing_overrides`）
   * → 登记职责在 core（审计 **F7**）→ 界面**不许**自己往包里拼。
   */
  readonly track: TrackView;
  /** 轨数据（**原缓冲**）—— 本模块**只读**它 → 改动落在返回的新缓冲上。 */
  readonly values: Float32Array;
}

/**
 * 一次运动数据编辑的**结果**。
 */
export interface MotionEditResult {
  /** 编辑后的**新**轨数据（**原缓冲一个字节都没动**）。 */
  readonly values: Float32Array;
}

/**
 * 8 个扇区**中心**的朝向角（**弧度**；下标 = 方位序号，**0 → 1 点**）。
 *
 * ⚠️ **为什么是「扇区中心」而不是「扇区边界」**（审计 **AA1 · P2**）：`facing` 落盘是 **float32**，
 *   而**扇区边界角**（±22.5° / ±67.5° …）经 float32 量化后会**落到边界的另一侧**
 *   → 同一帧的 8 点标签**差一整个扇区（45°）**，且**全程不报错**。
 *   → 写入侧一律**吸附到扇区中心**。
 *
 * ⚠️ **实现**：由 core 的 `snapFacingToSectorCenter` 算出（**不另写一份扇区定义**）。
 */
export const FACING_SECTOR_ANGLES_RAD: readonly number[] = Array.from(
  { length: FACING_8_LABELS.length },
  (_unused, index) => snapFacingToSectorCenter((-index * 45 * Math.PI) / 180),
);

/**
 * 方位序号 → 8 点方位文案（**下标 0 → 1 点**）。
 *
 * @param index 方位序号（0 ~ 7）
 * @returns 8 点方位文案
 */
export function facingSectorLabel(index: number): Facing8 {
  const label = FACING_8_LABELS[index];
  if (label === undefined) throw new RangeError(`8 点方位序号越界：${index}`);
  return label;
}

/**
 * 读某帧的 8 点方位（**复用 core 的 `getFacingDiscrete`**）。
 *
 * @param track 轨道视图
 * @param frame 全局帧号
 * @returns 8 点方位文案
 */
export function describeFacing(track: TrackView, frame: number): Facing8 {
  return getFacingDiscrete(track, frame);
}

/**
 * 拷一份轨数据（**原缓冲不动**）并核对长度。
 *
 * ⚠️ **长度核对**：轨长 = `choreo.frame_count − tracks[].start_index`，且必须等于 `.bin` 的实际帧数
 *   （`AGENTS.md` §3.3）→ 长度不符 = **数据损坏** → 当场拒（不补帧、不兜底）。
 *
 * @param input 编辑输入
 * @returns 轨数据的拷贝
 * @throws {TrackAccessError} 长度与轨长不符时
 */
function copyBuffer(input: MotionEditInput): Float32Array {
  const stride = strideOf(input.track.kind);
  const expected = input.track.frameCount * stride;
  if (input.values.length !== expected) {
    throw new TrackAccessError(
      `成员 ${input.track.memberId} 的轨数据有 ${input.values.length} 个 float，` +
        `与轨长不符（应为 ${expected} = ${input.track.frameCount} 帧 × ${stride}）→ 数据损坏`,
    );
  }
  return new Float32Array(input.values);
}

/**
 * **左右对调**（交换 `l_` / `r_` 的**整个槽位** + `facing += π`）。
 *
 * ⚠️ **复用 core 的 `swapLeftRight`**（审计 **G3**：**不登记**覆盖记录 —— 交换后肩向量取反、
 *   `facing` 同步 `+π` → 两者仍自洽 → 登记只会让断言白白跳过一个**本该被检查**的区间）。
 * ⚠️ **只对 full 轨有意义**（root 轨没有关节）。
 *
 * @param input 编辑输入
 * @param startFrame 区间起始**全局帧号**（闭）
 * @param endFrame 区间结束**全局帧号**（开）
 * @returns 编辑后的**新**轨数据
 * @throws {TrackAccessError} 轨是 root 轨 / 区间越界时
 */
export function swapLeftRightInTrack(
  input: MotionEditInput,
  startFrame: number,
  endFrame: number,
): MotionEditResult {
  if (input.track.kind !== 'full') {
    throw new TrackAccessError(
      `成员 ${input.track.memberId} 是 root 轨（没有关节）→ 无从左右对调`,
    );
  }
  const copy = copyBuffer(input);
  const view = new BufferFullTrack(input.track, copy);
  swapLeftRightOn(view, startFrame, endFrame);
  return { values: copy };
}

/**
 * **批量翻转**（区间内每帧 `facing += π`；**关节坐标不动**）。
 *
 * ⚠️ **复用 core 的 `flipFacing`** → 它会**自动登记**一条 `manual_flip` 覆盖记录
 *   （登记职责在 core · 审计 **F7**）。
 *
 * @param input 编辑输入
 * @param startFrame 区间起始**全局帧号**（闭）
 * @param endFrame 区间结束**全局帧号**（开）
 * @returns 编辑后的**新**轨数据
 */
export function flipFacingInTrack(
  input: MotionEditInput,
  startFrame: number,
  endFrame: number,
): MotionEditResult {
  const copy = copyBuffer(input);
  const view =
    input.track.kind === 'full'
      ? new BufferFullTrack(input.track, copy)
      : new BufferRootTrack(input.track, copy);
  flipFacingRange(view, startFrame, endFrame);
  return { values: copy };
}

/**
 * **8 点离散方位覆盖**（区间内每帧 `facing` 设为目标扇区的**中心角**）。
 *
 * ⚠️ **写入侧必须吸附到扇区中心**（审计 **AA1 · P2**，见 {@link FACING_SECTOR_ANGLES_RAD}）。
 * ⚠️ **一次区间级登记**（`manual_point`）—— **不逐帧登记**（逐帧会留下海量噪声记录）。
 * ⚠️ core **没有**「8 点离散覆盖」的单独原语 → 实现为「**逐帧 `setFacing` + 一次区间级登记**」
 *   （与 `后台工具实施计划.md` §8.2 的口径一致）。
 *
 * @param input 编辑输入
 * @param startFrame 区间起始**全局帧号**（闭）
 * @param endFrame 区间结束**全局帧号**（开）
 * @param targetAngle 目标方位角（**弧度**；会被吸附到所在扇区的中心）
 * @returns 编辑后的**新**轨数据
 */
export function overrideFacingPointInTrack(
  input: MotionEditInput,
  startFrame: number,
  endFrame: number,
  targetAngle: number,
): MotionEditResult {
  const copy = copyBuffer(input);
  const view =
    input.track.kind === 'full'
      ? new BufferFullTrack(input.track, copy)
      : new BufferRootTrack(input.track, copy);
  const center = snapFacingToSectorCenter(targetAngle);
  for (let frame = startFrame; frame < endFrame; frame += 1) {
    view.setFacing(frame, center);
  }
  // ⚠️ **登记走 core**（审计 F7）→ 记录进包内 `annotations.facing_overrides`。
  recordFacingOverride(view, startFrame, endFrame, 'manual_point');
  return { values: copy };
}

/**
 * **关节位置修正**（只改**目标帧**的**目标关节**）。
 *
 * ⚠️ **最小原语**：只动一个关节的一个位置 → **不产生**第二份需要同步的数据。
 *   拖**髋部**（走位）请用 {@link setRootInTrack}（平移该帧全部关节）。
 *
 * @param input 编辑输入
 * @param frame 目标帧（**全局帧号**）
 * @param joint 目标关节号（0 ~ 18）
 * @param position 目标世界坐标（**米**）
 * @returns 编辑后的**新**轨数据
 * @throws {TrackAccessError} 轨是 root 轨 / 帧号或关节号越界时
 */
export function setJointPositionInTrack(
  input: MotionEditInput,
  frame: number,
  joint: number,
  position: Vec3,
): MotionEditResult {
  if (input.track.kind !== 'full') {
    throw new TrackAccessError(
      `成员 ${input.track.memberId} 是 root 轨（没有关节）→ 无从修正关节位置`,
    );
  }
  const copy = copyBuffer(input);
  const view = new BufferFullTrack(input.track, copy);
  view.setPosition(frame, joint, position);
  return { values: copy };
}

/**
 * **走位修正**（拖髋部 = 改走位）：**平移该帧全部关节的水平分量**（Y 不变）。
 *
 * ⚠️ **为什么不是「只改髋部」**（`后台工具实施计划.md` §8.1）：只改 `hips` 会让
 * 「身体还在老位置、只有髋部被搬过去」→ 渲染出来是**错的人**，且**不报错**。
 *
 * @param input 编辑输入
 * @param frame 目标帧（**全局帧号**）
 * @param x 新的走位横坐标（**米**，世界坐标）
 * @param z 新的走位纵坐标（**米**，世界坐标）
 * @returns 编辑后的**新**轨数据
 */
export function setRootInTrack(
  input: MotionEditInput,
  frame: number,
  x: number,
  z: number,
): MotionEditResult {
  const copy = copyBuffer(input);
  const view =
    input.track.kind === 'full'
      ? new BufferFullTrack(input.track, copy)
      : new BufferRootTrack(input.track, copy);
  view.setRoot(frame, x, z);
  return { values: copy };
}
