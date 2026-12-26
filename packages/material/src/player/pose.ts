/**
 * **姿态采样** —— 一条 full 轨在某一时刻的「世界坐标 + 置信度 + 朝向」快照。
 *
 * ⚠️ **为什么要有这一层**（审计 **AE9 · P3**）：可见性判定（「这个关节被少关节绘制省略了吗」）
 *   此前**有两份**（`applyForm()` 用上一帧的标记、`update()` 现算）→ 中间态，且**不报错**。
 *   → 现在**只有一份实现**（`resolveOmittedFlags`），两处都调它 → 不可能分叉。
 *
 * ⚠️ **插值只读 `transport.interpolation`**（审计 AD6 · P3 · §7I.3 判据 ⑨）：
 *   `ResolvedPresentation` **不再**有 `interpolation` 字段 → 运行期**没有第二个真相源**。
 *   → 本模块把插值档位当作**入参**收进来，绝不自己读时钟、也不自己猜。
 *
 * ⚠️ **采样是纯读取**：不改轨道、不写任何状态 → 同一个 (轨道, 帧, 插值) 永远得到同一份快照。
 */
import { normalizeFacing } from '@material/material/core/model';
import type { FullTrackView, Vec3 } from '@material/material/core/model';

import type { ResolvedPresentation } from './presentation.js';
import type { InterpolationMode } from './transport.js';

/**
 * 关节的**左右侧**。
 *
 * ⚠️ **按关节名的 `l_` / `r_` 前缀判定**（`AGENTS.md` §6 的命名约定）——
 *   包内的 `joint_roles` 只区分**角色**（头 / 躯干 / 臂 / 手 / 腿 / 脚），**不分左右**。
 *   → 颜色**始终**标记解剖学左右：镜像只是画面左右对调，**颜色不换边**。
 */
export type JointSide = 'left' | 'right' | 'center';

/**
 * 取关节的左右侧。
 *
 * @param name 关节名
 * @returns `'left'` / `'right'` / `'center'`
 */
export function sideOf(name: string): JointSide {
  if (name.startsWith('l_')) return 'left';
  if (name.startsWith('r_')) return 'right';
  return 'center';
}

/**
 * 一条 full 轨在某一时刻的**姿态快照**（纯读取）。
 */
export interface PoseSample {
  /** 逐关节的世界坐标（米）；未入场时为空数组。 */
  readonly positions: readonly Vec3[];
  /** 逐关节的置信度（0 ~ 1）；未入场时为空数组。 */
  readonly confidences: readonly number[];
  /** 朝向角（**弧度**；已归一化到 `(-π, π]`）。 */
  readonly facing: number;
  /** 该成员在采样时刻**是否入场**（轨长覆盖不到 = 还没入场）。 */
  readonly present: boolean;
  /** 采样所用的**整数帧号**（线性插值时 = 下界帧）。 */
  readonly frame: number;
}

/**
 * 采样一条 full 轨在某一时刻的姿态。
 *
 * ⚠️ **插值口径**（`AGENTS.md` §9「定格到帧，扒舞需要精确」）：
 *   · `'none'`（默认）→ **定格到帧**（`fraction` 被忽略）；
 *   · `'linear'` → 在**下界帧**与**上界帧**之间线性插值（位置与朝向插值，
 *     **置信度取两者的较小值** —— 保守：低置信度不会被插值"洗白"）。
 *
 * @param track 该成员的 full 轨
 * @param frame 下界帧号（**全局**帧号）
 * @param fraction 帧内小数部分（0 ~ 1）
 * @param interpolation 插值档位（**只读 `transport.interpolation`**）
 * @returns 姿态快照
 */
export function samplePose(
  track: FullTrackView,
  frame: number,
  fraction: number,
  interpolation: InterpolationMode,
): PoseSample {
  const base = readFrame(track, frame);
  if (!base.present) {
    // ⚠️ **未入场 → 朝向也没有**（读轨会抛越界错 → 这里**不碰**轨道）。
    return { positions: [], confidences: [], facing: 0, present: false, frame };
  }
  const useLinear = interpolation === 'linear' && fraction > 0;
  if (!useLinear) {
    return { ...base, facing: normalizeFacing(base.facing) };
  }
  const next = readFrame(track, frame + 1);
  if (!next.present) {
    return { ...base, facing: normalizeFacing(base.facing) };
  }
  const alpha = fraction > 1 ? 1 : fraction < 0 ? 0 : fraction;
  const positions: Vec3[] = [];
  for (let i = 0; i < base.positions.length; i += 1) {
    const a = base.positions[i];
    const b = next.positions[i];
    if (a === undefined || b === undefined) continue;
    positions.push({
      x: a.x + (b.x - a.x) * alpha,
      y: a.y + (b.y - a.y) * alpha,
      z: a.z + (b.z - a.z) * alpha,
    });
  }
  const confidences: number[] = [];
  for (let i = 0; i < base.confidences.length; i += 1) {
    const a = base.confidences[i] ?? 0;
    const b = next.confidences[i] ?? a;
    confidences.push(Math.min(a, b));
  }
  return {
    positions,
    confidences,
    facing: normalizeFacing(base.facing + (next.facing - base.facing) * alpha),
    present: true,
    frame,
  };
}

/**
 * 读一个整数帧的姿态（越界 → 未入场）。
 *
 * @param track 该成员的 full 轨
 * @param frame 全局帧号
 * @returns 姿态快照
 */
function readFrame(track: FullTrackView, frame: number): PoseSample {
  const inTrack = frame >= track.startIndex && frame < track.startIndex + track.frameCount;
  if (!inTrack) {
    return { positions: [], confidences: [], facing: 0, present: false, frame };
  }
  const positions: Vec3[] = [];
  const confidences: number[] = [];
  for (let i = 0; i < track.jointCount; i += 1) {
    positions.push(track.getPosition(frame, i));
    confidences.push(track.getConfidence(frame, i));
  }
  return { positions, confidences, facing: track.getFacing(frame), present: true, frame };
}

/**
 * **「被少关节绘制省略」的逐关节标记** —— **唯一实现**（审计 AE9 · P3）。
 *
 * ⚠️ `applyForm()` 与 `update()` **都调它** → 两处不可能分叉。
 *
 * @param track 该成员的 full 轨（取 `joint_roles` 找头）
 * @param sample 姿态快照
 * @param presentation 当前呈现参数
 * @returns 逐关节的省略标记 + 头的省略标记
 */
export function resolveOmittedFlags(
  track: FullTrackView,
  sample: PoseSample,
  presentation: ResolvedPresentation,
): { readonly joints: readonly boolean[]; readonly head: boolean } {
  const names = track.skeleton.joint_names;
  const roles = track.skeleton.joint_roles;
  const joints: boolean[] = [];
  let head = false;
  for (let i = 0; i < names.length; i += 1) {
    const confidence = sample.confidences[i] ?? 1;
    const omitted = presentation.omitLowConfidenceJoints && confidence < presentation.confidenceThreshold;
    joints.push(omitted);
    const name = names[i];
    if (name !== undefined && roles[name] === 'head') head = omitted;
  }
  return { joints, head };
}
