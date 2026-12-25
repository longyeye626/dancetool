/**
 * **player 单测的素材包** —— 一个「绕 Y 轴逐帧转身」的假人偶 + 一条**低置信度**关节。
 *
 * ⚠️ **不新增 fixture 文件**（审计 R3 的规矩）：反例**就地改字段**。
 * ⚠️ **确定性**：转身角是帧号的线性函数 → 同一帧永远同一个姿态（可逐位比对）。
 */
import { readMaterial } from '../../src/core/model';
import type { Material as MaterialPackage } from '../../src/core/model';
import { CONF_OFFSET, FACING_OFFSET, FULL_STRIDE, ROOT_STRIDE, XYZ_STRIDE } from '../../src/core/stride';
import { makeBasePackage } from './base-package';

/** 参考姿态（局部坐标，米）—— 关节名 → 偏移。 */
export const POSE: Record<string, readonly [number, number, number]> = {
  hips: [0, 0, 0],
  spine: [0, 0.15, 0],
  chest: [0, 0.3, 0],
  neck: [0, 0.42, 0],
  head: [0, 0.55, 0],
  l_shoulder: [0.08, 0.38, 0],
  r_shoulder: [-0.08, 0.38, 0],
  l_elbow: [0.12, 0.25, 0],
  r_elbow: [-0.12, 0.25, 0],
  l_wrist: [0.15, 0.12, 0],
  r_wrist: [-0.15, 0.12, 0],
  l_hip: [0.07, -0.02, 0],
  r_hip: [-0.07, -0.02, 0],
  l_knee: [0.07, -0.35, 0],
  r_knee: [-0.07, -0.35, 0],
  l_ankle: [0.07, -0.68, 0],
  r_ankle: [-0.07, -0.68, 0],
  l_toe: [0.07, -0.75, 0.05],
  r_toe: [-0.07, -0.75, 0.05],
};

/**
 * 关节名顺序（**规范 19 名**，与 `skeleton.joint_names` 一致 —— 二进制里的下标顺序）。
 *
 * ⚠️ **必须用规范顺序**：`.bin` 里关节 i 的坐标就是 `joint_names[i]` 的坐标
 *   → 顺序错了 → 坐标**整体错位**（而且不报错）。
 */
export const JOINTS: readonly string[] = [
  'hips',
  'spine',
  'chest',
  'neck',
  'head',
  'l_shoulder',
  'l_elbow',
  'l_wrist',
  'r_shoulder',
  'r_elbow',
  'r_wrist',
  'l_hip',
  'l_knee',
  'l_ankle',
  'l_toe',
  'r_hip',
  'r_knee',
  'r_ankle',
  'r_toe',
];

/** 低置信度关节（用来验「少关节绘制」）。 */
export const LOW_CONFIDENCE_JOINT = 'l_wrist';

/** 帧数。 */
export const FRAMES = 60;

/** 帧率。 */
export const FPS = 30;

/**
 * 造一个 full 轨的运动数据：身体绕 Y 轴逐帧转身 + 一条低置信度关节。
 *
 * @param frameCount 帧数
 * @returns 二进制数据
 */
export function makeRotatingFullTrack(frameCount: number): ArrayBuffer {
  const buffer = new ArrayBuffer(frameCount * FULL_STRIDE * 4);
  const values = new Float32Array(buffer);
  for (let frame = 0; frame < frameCount; frame += 1) {
    const facing = frame * 0.05;
    const cos = Math.cos(facing);
    const sin = Math.sin(facing);
    for (let joint = 0; joint < JOINTS.length; joint += 1) {
      const name = JOINTS[joint];
      if (name === undefined) continue;
      const local = POSE[name];
      if (local === undefined) continue;
      const [x, y, z] = local;
      const base = frame * FULL_STRIDE + joint * XYZ_STRIDE;
      values[base] = x * cos + z * sin;
      values[base + 1] = y;
      values[base + 2] = -x * sin + z * cos;
      values[frame * FULL_STRIDE + CONF_OFFSET + joint] = name === LOW_CONFIDENCE_JOINT ? 0.1 : 1;
    }
    values[frame * FULL_STRIDE + FACING_OFFSET] = facing;
  }
  return buffer;
}

/**
 * 造一份与基包配套的运动数据。
 *
 * @returns 运动数据
 */
export function makePlayerMotion(): Record<string, ArrayBuffer> {
  const root = new ArrayBuffer(FRAMES * ROOT_STRIDE * 4);
  const rootValues = new Float32Array(root);
  for (let frame = 0; frame < FRAMES; frame += 1) {
    rootValues[frame * ROOT_STRIDE] = -0.6 + frame * 0.001;
    rootValues[frame * ROOT_STRIDE + 1] = 0.2;
    rootValues[frame * ROOT_STRIDE + 2] = 0;
  }
  return { 'motion/center.bin': makeRotatingFullTrack(FRAMES), 'motion/left.root.bin': root };
}

/**
 * 造一份运行时素材包（player 单测用）。
 *
 * @param mutate 可选：就地改包（用来验「改包里的 parents → 装配跟着变」）
 * @returns 运行时素材包
 */
export function makePlayerMaterial(mutate?: (pkg: Record<string, unknown>) => void): MaterialPackage {
  const pkg = makeBasePackage() as unknown as Record<string, unknown>;
  if (mutate !== undefined) mutate(pkg);
  return readMaterial(pkg, makePlayerMotion());
}
