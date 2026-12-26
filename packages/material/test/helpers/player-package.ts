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
 *
 * ⚠️ **本数组的顺序 = 规范 19 名，**不得调整**（审计 **AE5 · P3**）：
 *   曾有一条「本数组与基包顺序在第 12 ~ 18 位不一致 → 应在 T09 出画前更正」的登记 ——
 *   **那是误报**（实测：六份「19 名顺序」逐字一致，`.bin` 与 `joint_names` **完全对齐**）。
 *   `POSE` 是**映射**（`Record`），**键的插入顺序与二进制布局无关** ——
 *   把 `JOINTS` 改成 `POSE` 的键顺序**反而会制造出真正的错位**，且**不报错**。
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

/**
 * 造一份**主体成员不在舞台中心**的运行时素材包（full 轨整体平移）。
 *
 * ⚠️ **为什么需要它**（T09）：`follow` 档跟随**主体成员**的走位 → 主体在原点时
 *   `follow` 与 `front` 的机位**完全一样** → 「六种机位两两不同」这条判据**测不出来**。
 *   → 把 full 轨整体平移 → `follow` 的机位随之平移 → 与 `front` **确实不同**。
 *
 * ⚠️ **只平移 full 轨**（root 轨的走位不在本测试的判定范围内）。
 *
 * @param offsetX 水平平移（米）
 * @param offsetZ 纵深平移（米）
 * @returns 运行时素材包
 */
export function makeOffsetPlayerMaterial(offsetX: number, offsetZ: number): MaterialPackage {
  const pkg = makeBasePackage() as unknown as Record<string, unknown>;
  const motion = makePlayerMotion();
  const center = motion['motion/center.bin'];
  if (center === undefined) throw new Error('基包的 center 轨数据缺失');
  motion['motion/center.bin'] = translateFullTrack(center, offsetX, offsetZ);
  return readMaterial(pkg, motion);
}

/**
 * 把一条 full 轨**整体平移**（每个关节的 x / z 加同一个偏移）。
 *
 * @param buffer 原始二进制
 * @param dx 水平偏移（米）
 * @param dz 纵深偏移（米）
 * @returns 平移后的二进制
 */
function translateFullTrack(buffer: ArrayBuffer, dx: number, dz: number): ArrayBuffer {
  const source = new Float32Array(buffer);
  const target = new Float32Array(source.length);
  target.set(source);
  for (let frame = 0; frame * FULL_STRIDE < source.length; frame += 1) {
    for (let joint = 0; joint < JOINTS.length; joint += 1) {
      const base = frame * FULL_STRIDE + joint * XYZ_STRIDE;
      target[base] = (source[base] ?? 0) + dx;
      target[base + 2] = (source[base + 2] ?? 0) + dz;
    }
  }
  return target.buffer;
}

/**
 * 造一份**「后入场」**的运行时素材包（full 轨的 `start_index > 0`）。
 *
 * ⚠️ **为什么要专门造一份**（审计 AD2 · P2）：`start_index > 0` 的成员在 `[0, start_index)`
 *   这些帧上**还没入场** → 渲染器**不许**画它（本体与地面投影都不许）。
 *   而基包的 `start_index = 0` → 测不出这条。
 *
 * ⚠️ **轨长必须同步**（`AGENTS.md` §3.3）：轨长 = `frame_count − start_index`，
 *   且**必须等于** `.bin` 的实际帧数 → 不一致 = 数据损坏 → **读包路径直接抛错**。
 *   → 这里把 center 轨的二进制**裁短**到 `FRAMES − startIndex` 帧（root 轨不动）。
 *
 * @param startIndex 起始帧（缺省 5）
 * @returns 运行时素材包
 */
export function makeLateEntryMaterial(startIndex: number = 5): MaterialPackage {
  const pkg = makeBasePackage() as unknown as Record<string, unknown>;
  const tracks = (pkg['choreo'] as { tracks: Record<string, unknown>[] }).tracks;
  const center = tracks[0];
  if (center !== undefined) center['start_index'] = startIndex;
  const motion = makePlayerMotion();
  motion['motion/center.bin'] = makeRotatingFullTrack(FRAMES - startIndex);
  return readMaterial(pkg, motion);
}
