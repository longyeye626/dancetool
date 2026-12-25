/**
 * 测试用的**基包**与运动数据 —— **不新增任何 fixture 文件**（审计 R3 / S2：反例**就地改字段**）。
 *
 * ⚠️ 基包必须**通过 schema 校验**（`packages/material/fixtures/` 的四个 fixture 属 T07），
 * 否则「反例抛错」可能是因为基包本身就不合法 → 测试就成了一句废话。
 */
import type { Skeleton, V1 } from '../../src/core/index';
import { FACING_OFFSET, FLOAT32_BYTES, FULL_STRIDE, JOINT_COUNT, ROOT_STRIDE, XYZ_STRIDE } from '../../src/core/stride';

/** 19 个语义关节（R5，顺序固定 —— 与 schema 的 `prefixItems` 逐项一致）。 */
export const JOINT_NAMES: Skeleton['joint_names'] = [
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

/** 每个关节的角色（19 个必须全部给出 —— schema 的 `required` 兜住）。 */
export const JOINT_ROLES: Skeleton['joint_roles'] = {
  hips: 'torso',
  spine: 'torso',
  chest: 'torso',
  neck: 'torso',
  head: 'head',
  l_shoulder: 'arm',
  l_elbow: 'arm',
  l_wrist: 'hand',
  r_shoulder: 'arm',
  r_elbow: 'arm',
  r_wrist: 'hand',
  l_hip: 'leg',
  l_knee: 'leg',
  l_ankle: 'leg',
  l_toe: 'foot',
  r_hip: 'leg',
  r_knee: 'leg',
  r_ankle: 'leg',
  r_toe: 'foot',
};

/** 每个关节的父关节（`hips` 是根；其余的父关节下标必须**小于**自身）。 */
export const JOINT_PARENTS: Skeleton['joint_parents'] = {
  hips: null,
  spine: 'hips',
  chest: 'spine',
  neck: 'chest',
  head: 'neck',
  l_shoulder: 'chest',
  l_elbow: 'l_shoulder',
  l_wrist: 'l_elbow',
  r_shoulder: 'chest',
  r_elbow: 'r_shoulder',
  r_wrist: 'r_elbow',
  l_hip: 'hips',
  l_knee: 'l_hip',
  l_ankle: 'l_knee',
  l_toe: 'l_ankle',
  r_hip: 'hips',
  r_knee: 'r_hip',
  r_ankle: 'r_knee',
  r_toe: 'r_ankle',
};

/** 基包的帧数。 */
export const BASE_FRAME_COUNT = 60;
/** 基包的帧率。 */
export const BASE_FPS = 30;
/** 基包成员的轨道数据路径。 */
export const CENTER_DATA = 'motion/center.bin';
export const LEFT_DATA = 'motion/left.root.bin';

/**
 * 造一份**合法**的 v1 包。
 *
 * ⚠️ 每次调用都返回**全新的对象**（测试就地改字段，互不污染）。
 *
 * @returns 通过 schema 校验的基包
 */
export function makeBasePackage(): V1 {
  return {
    schema_version: 1,
    id: 'test_song__music_show__edit01',
    song: {
      title: 'Test Song',
      artist: 'Test Artist',
      version_type: 'music_show',
      official_url: 'https://example.com/song/test',
    },
    source: {
      kind: 'editorial',
      url: 'https://example.com/source/test',
      license: 'owned',
      reviewer: '作者本人',
      reviewed_at: '2026-12-01',
      captured_at: '2026-12-01',
    },
    beats: {
      bpm: 120,
      offset: 0,
      beats: [0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5],
      downbeats: [0, 2],
      eight_counts: [{ index: 1, start: 0, end: 4, beat_start: 0, beat_end: 7, label: '1' }],
    },
    choreo: {
      fps: BASE_FPS,
      frame_count: BASE_FRAME_COUNT,
      duration: BASE_FRAME_COUNT / BASE_FPS,
      tracks: [
        {
          member_id: 'center',
          kind: 'full',
          skeleton: {
            format: 'bin_f32_v1',
            layout: 'xyz_conf_facing',
            // ⚠️ **每次调用都新建一份**（审计 Z7：`joint_names` 曾是**共享常量引用** → 就地改它会
          //   **污染同一文件里的后续用例** → 大量假红且指不到被测字段）。
          joint_names: [...JOINT_NAMES],
            // ⚠️ **每次调用都新建一份**（`joint_roles` / `joint_parents` 是可变记录）——
            //   否则测试就地改字段会**污染其它用例**（反例必须彼此隔离）。
            joint_roles: { ...JOINT_ROLES },
            joint_parents: { ...JOINT_PARENTS },
          },
          data: CENTER_DATA,
          start_index: 0,
        },
        {
          member_id: 'left',
          kind: 'root',
          data: LEFT_DATA,
          start_index: 0,
        },
      ],
      members: [
        { member_id: 'center', name: '成员A', role: 'center' },
        { member_id: 'left', name: '成员B', role: 'left' },
      ],
    },
    annotations: {
      facing_overrides: [{ member_id: 'center', start: 1, end: 2, reason: 'manual_flip' }],
    },
  };
}

/**
 * 造 full 轨的运动数据（内容确定，便于断言）。
 *
 * ⚠️ 坐标按 `AGENTS.md` §3.1 的**右手系**写：`+X` = 角色**左手**方向、`+Z` = 角色正前方。
 * 关节 j 的坐标 = `(frame × 0.01 + j × 0.1, j × 0.05, 0.5)`；`facing = frame × 0.01`。
 *
 * @param frameCount 帧数
 * @returns 该轨的二进制数据（`ArrayBuffer`）
 */
export function makeFullTrackBuffer(frameCount: number): ArrayBuffer {
  const buffer = new ArrayBuffer(frameCount * FULL_STRIDE * FLOAT32_BYTES);
  const values = new Float32Array(buffer);
  for (let frame = 0; frame < frameCount; frame += 1) {
    for (let joint = 0; joint < JOINT_COUNT; joint += 1) {
      const base = frame * FULL_STRIDE + joint * XYZ_STRIDE;
      values[base] = frame * 0.01 + joint * 0.1;
      values[base + 1] = joint * 0.05;
      values[base + 2] = 0.5;
    }
    values[frame * FULL_STRIDE + FACING_OFFSET] = frame * 0.01;
  }
  return buffer;
}

/**
 * 造 root 轨的运动数据（x, z, facing）。
 *
 * @param frameCount 帧数
 * @returns 该轨的二进制数据（`ArrayBuffer`）
 */
export function makeRootTrackBuffer(frameCount: number): ArrayBuffer {
  const buffer = new ArrayBuffer(frameCount * ROOT_STRIDE * FLOAT32_BYTES);
  const values = new Float32Array(buffer);
  for (let frame = 0; frame < frameCount; frame += 1) {
    const base = frame * ROOT_STRIDE;
    values[base] = frame * 0.02;
    values[base + 1] = -frame * 0.01;
    values[base + 2] = frame * 0.01;
  }
  return buffer;
}

/**
 * 造一份与基包**配套**的运动数据。
 *
 * @param frameCount 帧数（默认与基包一致）
 * @returns 运动数据（键 = 包内相对路径）
 */
export function makeBaseMotion(frameCount: number = BASE_FRAME_COUNT): Record<string, ArrayBuffer> {
  return {
    [CENTER_DATA]: makeFullTrackBuffer(frameCount),
    [LEFT_DATA]: makeRootTrackBuffer(frameCount),
  };
}