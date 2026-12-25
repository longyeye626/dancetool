/**
 * **fixture 单测**（T07）—— 4 个 fixture 的「格式契约」守门。
 *
 * ⚠️ **判据分型**（审计 S2）：本文件里**没有**「抛了就算」的断言 ——
 *   每条反例都断言**错误类型 + 字段路径**；
 *   每条正向断言都写成**能被证伪**的形式（例如「被覆盖的帧**确实违反**不变式 ⑧」
 *   —— 否则「按记录跳过」就是空转，断言恒真）。
 *
 * ⚠️ **探针只写各 fixture 自己字段表里有的字段**（`fixtures/README.md` §7 的警告）：
 *   探针替规格补字段 = **恒真断言** → 本文件的反例**只删/改该 fixture 字段表里有的字段**。
 *
 * ⚠️ **不变式 ⑧ 的跳过区间是半开的**（`[start × fps, end × fps)`）：
 *   按闭区间实现会**多跳一帧** → 覆盖率悄悄变低且**不报错** → 本文件**显式断言**
 *   区间外的相邻帧（29 / 45）**必须被检查**。
 */
import { createHash } from 'node:crypto';
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import { HardCheckError, SchemaValidationError } from '../src/core/errors';
import { parseMaterial } from '../src/core/index';
import type { Skeleton } from '../src/core/material.types';
import { readMaterial } from '../src/core/read';
import { facingIndex } from '../src/core/model';
import { FULL_STRIDE, ROOT_STRIDE } from '../src/core/stride';
import {
  HEAD_TOP_COMPENSATION,
  SCALE,
  dcos,
  dsin,
  generateFixtures,
} from '../fixtures/make-fixtures';

/** fixtures 目录（测试文件在 `test/`，fixture 在同级 `fixtures/`）。 */
const FIXTURES_DIR = resolve(dirname(fileURLToPath(import.meta.url)), '..', 'fixtures');

/** 四个 fixture 名。 */
const FIXTURE_NAMES = ['v1-minimal', 'v1-full', 'v1-no-formation', 'v1-empty'] as const;

/** fixture 名（联合类型）。 */
type FixtureName = (typeof FIXTURE_NAMES)[number];

/** 关节名（19 个，顺序固定）。 */
type JointName = Skeleton['joint_names'][number];

/** `fixture-meta.json` 里的一条轨记录。 */
interface MetaTrack {
  readonly member_id: string;
  readonly kind: 'full' | 'root';
  readonly data: string;
  readonly start_index: number;
  readonly frames: number;
  readonly stride: number;
  readonly bytes: number;
  readonly scale?: number;
}

/** `fixture-meta.json` 的内容。 */
interface Meta {
  readonly fixture: string;
  readonly generator: string;
  readonly fps: number;
  readonly frame_count: number;
  readonly tracks: readonly MetaTrack[];
}

/** 一个 fixture 的加载结果。 */
interface LoadedFixture {
  readonly pkg: Record<string, unknown>;
  readonly meta: Meta;
  readonly motion: Record<string, ArrayBuffer>;
}

/**
 * 加载一个 fixture（`package.json` + `fixture-meta.json` + `motion/*.bin`）。
 *
 * @param name fixture 名
 * @returns 加载结果
 */
function loadFixture(name: FixtureName): LoadedFixture {
  const directory = join(FIXTURES_DIR, name);
  const pkg = JSON.parse(readFileSync(join(directory, 'package.json'), 'utf8')) as Record<
    string,
    unknown
  >;
  const meta = JSON.parse(readFileSync(join(directory, 'fixture-meta.json'), 'utf8')) as Meta;
  const motion: Record<string, ArrayBuffer> = {};
  for (const track of meta.tracks) {
    const bytes = readFileSync(join(directory, track.data));
    // ⚠️ **必须拷进独立的 ArrayBuffer** —— Node 的 Buffer 可能是**池化**的
    //   （byteOffset ≠ 0、byteLength 小于 buffer.byteLength）→ 直接交出去会让解析器读错。
    const buffer = new ArrayBuffer(bytes.byteLength);
    new Uint8Array(buffer).set(bytes);
    motion[track.data] = buffer;
  }
  return { pkg, meta, motion };
}

/**
 * 取关节下标（**由关节名查**，不硬编码下标）。
 *
 * @param skeleton 骨架元信息
 * @param name 关节名
 * @returns 关节下标
 */
function jointIndex(skeleton: Skeleton, name: JointName): number {
  const index = skeleton.joint_names.indexOf(name);
  if (index < 0) throw new Error(`关节 ${name} 不在骨架里`);
  return index;
}

/**
 * 捕获错误（**不抛**）—— 反例要断言「错误类型 + 字段路径」，不是「抛了就算」。
 *
 * @param run 待执行的调用
 * @returns 捕获到的错误（没抛则 `undefined`）
 */
function captureError(run: () => unknown): unknown {
  try {
    run();
  } catch (error) {
    return error;
  }
  return undefined;
}

/**
 * 不变式 ⑧：`normalize(cross(l_shoulder − r_shoulder, up)) == (sin(facing), 0, cos(facing))`。
 *
 * @param track full 轨视图
 * @param frame 全局帧号
 * @param skeleton 骨架元信息
 * @returns 是否成立
 */
function invariantEightHolds(
  track: import('../src/core/track').FullTrackView,
  frame: number,
  skeleton: Skeleton,
): boolean {
  const left = track.getPosition(frame, jointIndex(skeleton, 'l_shoulder'));
  const right = track.getPosition(frame, jointIndex(skeleton, 'r_shoulder'));
  const dx = left.x - right.x;
  const dz = left.z - right.z;
  // cross((dx, dy, dz), (0, 1, 0)) = (-dz, 0, dx) —— **y 分量恒为 0**（与 up 平行分量抵消）。
  const cx = -dz;
  const cy = 0;
  const cz = dx;
  const length = Math.hypot(cx, cy, cz);
  if (length === 0) return false;
  const facing = track.getFacing(frame);
  return (
    Math.abs(cx / length - Math.sin(facing)) < 1e-6 &&
    Math.abs(cy / length) < 1e-6 &&
    Math.abs(cz / length - Math.cos(facing)) < 1e-6
  );
}

/**
 * 某成员的**覆盖帧区间**（秒 → 帧，**半开** `[start, end)`）。
 *
 * @param overrides 覆盖记录
 * @param memberId 成员 id
 * @param fps 帧率（秒⁻¹）
 * @returns 帧区间列表
 */
function coveredFrames(
  overrides: readonly { member_id: string; start: number; end: number }[],
  memberId: string,
  fps: number,
): { start: number; end: number }[] {
  return overrides
    .filter((record) => record.member_id === memberId)
    .map((record) => ({
      start: Math.round(record.start * fps),
      end: Math.round(record.end * fps),
    }));
}

/**
 * 取**四个 fixture 目录**的「内容指纹」（相对路径 → sha256）。
 *
 * ⚠️ **只取四个 fixture 目录** —— `fixtures/` 下还有 `README.md`（规格）与
 *   `make-fixtures.ts`（生成器本身），它们**不是生成物** → 混进来会让比较永远不等。
 *
 * @param root fixture 根目录
 * @returns 指纹表
 */
function snapshotFixtures(root: string): Record<string, string> {
  const result: Record<string, string> = {};
  for (const name of FIXTURE_NAMES) {
    for (const [key, hash] of Object.entries(snapshotDirectory(join(root, name)))) {
      result[`${name}/${key}`] = hash;
    }
  }
  return result;
}

/**
 * 取一个目录的「内容指纹」（相对路径 → sha256）。
 *
 * @param root 目录
 * @returns 指纹表
 */
function snapshotDirectory(root: string): Record<string, string> {
  const result: Record<string, string> = {};
  const walk = (directory: string): void => {
    const entries = readdirSync(directory, { withFileTypes: true }).sort((a, b) =>
      a.name < b.name ? -1 : a.name > b.name ? 1 : 0,
    );
    for (const entry of entries) {
      const path = join(directory, entry.name);
      if (entry.isDirectory()) {
        walk(path);
        continue;
      }
      const key = path.slice(root.length + 1).split('\\').join('/');
      result[key] = createHash('sha256').update(readFileSync(path)).digest('hex');
    }
  };
  walk(root);
  return result;
}

/* -------------------------------------------------------------------------- */

describe('fixture · 导入边界（parseMaterial = ajv 整包 + 12 条硬校验 + 轨长校验）', () => {
  it('v1-minimal：只有必填字段也能过（缺所有可选字段不崩）', () => {
    const { pkg, motion } = loadFixture('v1-minimal');
    const material = parseMaterial(pkg, motion);

    expect(material.id).toBe('fixture_minimal__fancam__edit01');
    expect(material.schemaVersion).toBe(1);
    expect(material.choreo.frame_count).toBe(3);
    expect(material.tracks).toHaveLength(1);
    expect(material.tracks[0]?.kind).toBe('full');
    expect(material.warnings).toHaveLength(0);
    // ⚠️ **可选字段确实缺省**（不是「有值但被忽略」）。
    expect(material.pkg['stage_rotation']).toBeUndefined();
    expect(material.choreo.duration).toBeUndefined();
    expect(material.choreo.members).toBeUndefined();
    expect(material.choreo.formation_events).toBeUndefined();
    expect(material.derived).toBeUndefined();
  });

  it('v1-full：全字段路径能过（3 条轨 + 8 拍网格 + 标注 + derived）', () => {
    const { pkg, motion } = loadFixture('v1-full');
    const material = parseMaterial(pkg, motion);

    expect(material.id).toBe('fixture_full__music_show__edit01');
    expect(material.stageRotation).toBe(0);
    expect(material.choreo.frame_count).toBe(120);
    expect(material.duration).toBe(4);
    expect(material.tracks.map((track) => track.kind)).toEqual(['full', 'root', 'root']);
    expect(material.choreo.members).toHaveLength(3);
    expect(material.choreo.formation_events).toHaveLength(2);
    expect(material.annotations?.sections).toHaveLength(1);
    expect(material.annotations?.point_part).toBeDefined();
    expect(material.annotations?.cues?.length).toBeGreaterThanOrEqual(1);
    expect(material.annotations?.facing_overrides).toHaveLength(1);
    expect(material.derived?.landscape_video).toBe('derived/landscape.mp4');
    expect(material.derived?.portrait_video).toBe('derived/portrait.mp4');
    expect(material.derived?.formation_image).toBe('derived/formation.png');
    expect(material.derived?.cover).toBe('derived/cover.jpg');
    expect(material.warnings).toHaveLength(0);
  });

  it('v1-no-formation：有骨架、无队形也能过（无 root 轨、无 formation_events）', () => {
    const { pkg, motion } = loadFixture('v1-no-formation');
    const material = parseMaterial(pkg, motion);

    expect(material.id).toBe('fixture_no_formation__live__edit01');
    expect(material.choreo.frame_count).toBe(60);
    expect(material.tracks).toHaveLength(1);
    expect(material.tracks[0]?.kind).toBe('full');
    // ⚠️ `members` **保留**（只记身份，不记位置）。
    expect(material.choreo.members).toHaveLength(1);
    expect(material.choreo.formation_events).toBeUndefined();
    expect(material.stageRotation).toBe(0);
    expect(material.pkg['stage_rotation']).toBeUndefined();
  });

  it('v1-empty：0 成员 / 0 帧也能过（tracks: [] 合法）', () => {
    const { pkg, motion } = loadFixture('v1-empty');
    const material = parseMaterial(pkg, motion);

    expect(material.id).toBe('fixture_empty__other__edit01');
    expect(material.schemaVersion).toBe(1);
    expect(material.choreo.frame_count).toBe(0);
    expect(material.tracks).toHaveLength(0);
    expect(material.duration).toBe(0);
    expect(material.warnings).toHaveLength(0);
    // ⚠️ **没有 motion/ 目录**（0 帧 = 0 字节 = 没有二进制）。
    expect(existsSync(join(FIXTURES_DIR, 'v1-empty', 'motion'))).toBe(false);
  });
});

describe('fixture · 两条读包路径不分叉（readMaterial ≡ parseMaterial）', () => {
  it.each([...FIXTURE_NAMES])('%s：两条路径的产物逐字段一致', (name) => {
    const { pkg, motion } = loadFixture(name);
    const parsed = parseMaterial(pkg, motion);
    const read = readMaterial(pkg, motion);

    expect(read.pkg).toEqual(parsed.pkg);
    expect(read.schemaVersion).toBe(parsed.schemaVersion);
    expect(read.id).toBe(parsed.id);
    expect(read.stageRotation).toBe(parsed.stageRotation);
    expect(read.song).toEqual(parsed.song);
    expect(read.source).toEqual(parsed.source);
    expect(read.beats).toEqual(parsed.beats);
    expect(read.duration).toBe(parsed.duration);
    expect(read.warnings).toEqual(parsed.warnings);
    expect(read.annotations).toEqual(parsed.annotations);
    expect(read.derived).toEqual(parsed.derived);
    expect(read.tracks).toHaveLength(parsed.tracks.length);
    for (let index = 0; index < parsed.tracks.length; index += 1) {
      const a = parsed.tracks[index];
      const b = read.tracks[index];
      expect(b?.memberId).toBe(a?.memberId);
      expect(b?.kind).toBe(a?.kind);
      expect(b?.startIndex).toBe(a?.startIndex);
      expect(b?.frameCount).toBe(a?.frameCount);
      expect(b?.data).toBe(a?.data);
    }
  });
});

describe('fixture · 反例（就地改字段 → 被拒且报出字段路径）', () => {
  it('v1-minimal：删掉必填的 beats.beats → 报出 /beats/beats', () => {
    const { pkg, motion } = loadFixture('v1-minimal');
    const beats = pkg['beats'] as Record<string, unknown>;
    delete beats['beats'];

    const error = captureError(() => parseMaterial(pkg, motion));
    expect(error).toBeInstanceOf(SchemaValidationError);
    const issues = (error as SchemaValidationError).issues.map((issue) => issue.path);
    expect(issues).toContain('/beats/beats');
  });

  it('v1-full：删掉必填的 choreo.frame_count → 报出 /choreo/frame_count', () => {
    const { pkg, motion } = loadFixture('v1-full');
    const choreo = pkg['choreo'] as Record<string, unknown>;
    delete choreo['frame_count'];

    const error = captureError(() => parseMaterial(pkg, motion));
    expect(error).toBeInstanceOf(SchemaValidationError);
    const issues = (error as SchemaValidationError).issues.map((issue) => issue.path);
    expect(issues).toContain('/choreo/frame_count');
  });

  it('v1-no-formation：删掉必填的 choreo.tracks → 报出 /choreo/tracks', () => {
    const { pkg, motion } = loadFixture('v1-no-formation');
    const choreo = pkg['choreo'] as Record<string, unknown>;
    delete choreo['tracks'];

    const error = captureError(() => parseMaterial(pkg, motion));
    expect(error).toBeInstanceOf(SchemaValidationError);
    const issues = (error as SchemaValidationError).issues.map((issue) => issue.path);
    expect(issues).toContain('/choreo/tracks');
  });

  it('v1-empty：删掉必填的 beats → 报出 /beats', () => {
    const { pkg, motion } = loadFixture('v1-empty');
    delete pkg['beats'];

    const error = captureError(() => parseMaterial(pkg, motion));
    expect(error).toBeInstanceOf(SchemaValidationError);
    const issues = (error as SchemaValidationError).issues.map((issue) => issue.path);
    expect(issues).toContain('/beats');
  });

  it('v1-full：把 choreo.duration 改错 → 硬校验 ⑧ 报出 choreo.duration', () => {
    const { pkg, motion } = loadFixture('v1-full');
    const choreo = pkg['choreo'] as Record<string, unknown>;
    choreo['duration'] = 999;

    const error = captureError(() => parseMaterial(pkg, motion));
    expect(error).toBeInstanceOf(HardCheckError);
    expect((error as HardCheckError).path).toBe('choreo.duration');
    expect((error as HardCheckError).check).toContain('⑧');
  });
});

describe('fixture · 不变式 ⑧（身体朝向 = facing）', () => {
  it('v1-minimal：每一帧都成立（无覆盖记录）', () => {
    const { pkg, motion } = loadFixture('v1-minimal');
    const material = parseMaterial(pkg, motion);
    const track = material.tracks[0];
    if (track === undefined || track.kind !== 'full') throw new Error('缺少 full 轨');

    for (let frame = 0; frame < track.frameCount; frame += 1) {
      expect(invariantEightHolds(track, frame, track.skeleton)).toBe(true);
    }
  });

  it('v1-no-formation：每一帧都成立（无覆盖记录）', () => {
    const { pkg, motion } = loadFixture('v1-no-formation');
    const material = parseMaterial(pkg, motion);
    const track = material.tracks[0];
    if (track === undefined || track.kind !== 'full') throw new Error('缺少 full 轨');

    for (let frame = 0; frame < track.frameCount; frame += 1) {
      expect(invariantEightHolds(track, frame, track.skeleton)).toBe(true);
    }
  });

  it('v1-full：未被覆盖的每一帧都成立（跳过区间 = 第 30 ~ 44 帧）', () => {
    const { pkg, motion } = loadFixture('v1-full');
    const material = parseMaterial(pkg, motion);
    const center = material.tracks.find((track) => track.memberId === 'center');
    if (center === undefined || center.kind !== 'full') throw new Error('缺少 center 轨');

    const covered = coveredFrames(
      material.annotations?.facing_overrides ?? [],
      'center',
      material.choreo.fps,
    );
    expect(covered).toEqual([{ start: 30, end: 45 }]);

    let checked = 0;
    for (let frame = 0; frame < material.choreo.frame_count; frame += 1) {
      const skipped = covered.some((range) => range.start <= frame && frame < range.end);
      if (skipped) continue;
      checked += 1;
      expect(invariantEightHolds(center, frame, center.skeleton)).toBe(true);
    }
    // 120 帧 − 15 帧（30 ~ 44）= 105 帧**真的被检查了**。
    expect(checked).toBe(105);
  });

  it('v1-full：被覆盖的帧**确实违反**不变式 ⑧（否则「跳过」是空转）', () => {
    const { pkg, motion } = loadFixture('v1-full');
    const material = parseMaterial(pkg, motion);
    const center = material.tracks.find((track) => track.memberId === 'center');
    if (center === undefined || center.kind !== 'full') throw new Error('缺少 center 轨');

    for (let frame = 30; frame < 45; frame += 1) {
      expect(invariantEightHolds(center, frame, center.skeleton)).toBe(false);
      // 覆盖区间内 `facing` = π（5 点）→ 覆盖记录说的是真话。
      expect(center.getFacing(frame)).toBeCloseTo(Math.PI, 5);
    }
  });

  it('v1-full：覆盖区间是**半开**的（帧 45 必须被检查，帧 29 也必须被检查）', () => {
    const { pkg, motion } = loadFixture('v1-full');
    const material = parseMaterial(pkg, motion);
    const center = material.tracks.find((track) => track.memberId === 'center');
    if (center === undefined || center.kind !== 'full') throw new Error('缺少 center 轨');

    // 帧 45 **不**在覆盖区间内（`end` 是开区间）→ 必须满足不变式 ⑧。
    expect(invariantEightHolds(center, 45, center.skeleton)).toBe(true);
    expect(center.getFacing(45)).toBe(0);
    // 帧 29 同理（在区间之前）。
    expect(invariantEightHolds(center, 29, center.skeleton)).toBe(true);
    expect(center.getFacing(29)).toBe(0);
    // ⚠️ 按**闭区间**实现会多跳帧 45 → 上面两条断言当场变红。
  });

  it('v1-full：覆盖记录四字段齐全，且指向真实成员', () => {
    const { pkg, motion } = loadFixture('v1-full');
    const material = parseMaterial(pkg, motion);
    const records = material.annotations?.facing_overrides ?? [];

    expect(records).toHaveLength(1);
    const record = records[0];
    if (record === undefined) throw new Error('缺少覆盖记录');
    expect(Object.keys(record).sort()).toEqual(['end', 'member_id', 'reason', 'start']);
    expect(record.member_id).toBe('center');
    expect(record.start).toBe(1);
    expect(record.end).toBe(1.5);
    expect(record.start).toBeLessThanOrEqual(record.end);
    expect(['manual_flip', 'manual_point', 'temporal_disambig']).toContain(record.reason);
    expect(material.tracks.some((track) => track.memberId === record.member_id)).toBe(true);
  });
});

describe('fixture · 接地（脚着地假设）', () => {
  it.each([...FIXTURE_NAMES])('%s：每帧最低脚 y ≥ −1e-3，且最低脚恒在 y = 0', (name) => {
    const { pkg, motion } = loadFixture(name);
    const material = parseMaterial(pkg, motion);

    for (const track of material.tracks) {
      if (track.kind !== 'full') continue;
      const skeleton = track.skeleton;
      const footJoints = ['l_ankle', 'r_ankle', 'l_toe', 'r_toe'].map((name) =>
        jointIndex(skeleton, name as JointName),
      );
      for (let frame = 0; frame < track.frameCount; frame += 1) {
        const lowest = Math.min(
          ...footJoints.map((joint) => track.getPosition(frame, joint).y),
        );
        // 契约（fixtures/README.md §5.1）：每帧 min ≥ −ε（ε = 1e-3 m）→ 「脚陷地下」当场被抓住。
        expect(lowest).toBeGreaterThanOrEqual(-1e-3);
        // ⚠️ **脚着地假设**：最低脚**恒**在 y ≈ 0（不只是「至少一帧」）。
        //   只查「至少一帧 ≈ 0」的话，**某几帧整体浮空**照样放行 → 那正是
        //   `AGENTS.md` §3.1 点名的「整体浮空 5 ~ 12 cm」坏数据（**不报错**）。
        //   → 这里逐帧查（容差取同一个 ε 的量级）。
        expect(lowest).toBeCloseTo(0, 3);
      }
      // 「至少有一帧 ≈ 0」也单独断言（契约原文的那一句）。
      const lowestOverall = Math.min(
        ...Array.from({ length: track.frameCount }, (_unused, frame) =>
          Math.min(...footJoints.map((joint) => track.getPosition(frame, joint).y)),
        ),
      );
      expect(lowestOverall).toBeCloseTo(0, 6);
    }
  });
});

describe('fixture · 右手系（手性）', () => {
  it.each([...FIXTURE_NAMES])('%s：l_* 在 +X、r_* 在 −X；双肩严格关于 YZ 平面对称', (name) => {
    const { pkg, motion } = loadFixture(name);
    const material = parseMaterial(pkg, motion);

    for (const track of material.tracks) {
      if (track.kind !== 'full') continue;
      const skeleton = track.skeleton;
      for (let frame = 0; frame < track.frameCount; frame += 1) {
        for (let joint = 0; joint < skeleton.joint_names.length; joint += 1) {
          const jointName = skeleton.joint_names[joint];
          if (jointName === undefined) throw new Error('关节下标越界');
          const x = track.getPosition(frame, joint).x;
          if (jointName.startsWith('l_')) expect(x).toBeGreaterThan(0);
          if (jointName.startsWith('r_')) expect(x).toBeLessThan(0);
        }
        // ⚠️ **严格对称**（同 y 同 z）—— 否则 `facing = 0` 与不变式 ⑧ 对不上且**不报错**。
        const left = track.getPosition(frame, jointIndex(skeleton, 'l_shoulder'));
        const right = track.getPosition(frame, jointIndex(skeleton, 'r_shoulder'));
        expect(left.y).toBe(right.y);
        expect(left.z).toBe(right.z);
      }
    }
  });
});

describe('fixture · scale 与身高归一化', () => {
  it.each([...FIXTURE_NAMES])('%s：full 轨的 scale 是整段常量 1.0（root 轨没有 scale）', (name) => {
    const { pkg, motion, meta } = loadFixture(name);
    const material = parseMaterial(pkg, motion);

    expect(meta.fixture).toBe(name);
    for (const track of material.tracks) {
      const entry = meta.tracks.find((item) => item.member_id === track.memberId);
      if (entry === undefined) throw new Error(`元数据缺少成员 ${track.memberId}`);
      if (track.kind === 'full') {
        // ⚠️ **直接比对元数据里的值**（不「测试与实现各算一次」—— 审计 F4）。
        expect(entry.scale).toBe(SCALE);
        // 头顶高 = 头关节 y + 0.15 补偿（鼻尖 landmark 口径）= 1.70 m。
        const headY = track.getPosition(0, jointIndex(track.skeleton, 'head')).y;
        expect(headY + HEAD_TOP_COMPENSATION).toBeCloseTo(1.7, 6);
      } else {
        expect(entry.scale).toBeUndefined();
      }
    }
  });
});

describe('fixture · facing 不落扇区边界（审计 AA1）', () => {
  it.each([...FIXTURE_NAMES])('%s：每个 facing 值离扇区边界至少 1e-3 弧度', (name) => {
    const { pkg, motion } = loadFixture(name);
    const material = parseMaterial(pkg, motion);

    for (const track of material.tracks) {
      for (let frame = 0; frame < track.frameCount; frame += 1) {
        const facing = track.getFacing(frame);
        // ⚠️ **落盘后的 float32 值**也要成立 —— 边界角经 float32 量化后会翻到相邻扇区。
        const index = facingIndex(facing);
        expect(facingIndex(facing - 1e-3)).toBe(index);
        expect(facingIndex(facing + 1e-3)).toBe(index);
      }
    }
  });
});

describe('fixture · 元数据与实际产物一致', () => {
  it.each([...FIXTURE_NAMES])('%s：meta 与包、实际二进制三方一致', (name) => {
    const { pkg, motion, meta } = loadFixture(name);
    const material = parseMaterial(pkg, motion);

    expect(meta.generator).toBe('make-fixtures.ts@1');
    expect(meta.fps).toBe(material.choreo.fps);
    expect(meta.frame_count).toBe(material.choreo.frame_count);
    expect(meta.tracks).toHaveLength(material.tracks.length);
    for (const entry of meta.tracks) {
      // 轨长 = frame_count − start_index（`AGENTS.md` §3.3）。
      expect(entry.frames).toBe(material.choreo.frame_count - entry.start_index);
      // 字节数 = frames × stride × 4。
      expect(entry.bytes).toBe(entry.frames * entry.stride * 4);
      // stride 与轨类型匹配（77 / 3 —— 常量取自 `core/stride.ts`）。
      expect(entry.stride).toBe(entry.kind === 'full' ? FULL_STRIDE : ROOT_STRIDE);
      // 实际文件长度与元数据一致（不一致 = 数据损坏 → 解析期报错）。
      expect(statSync(join(FIXTURES_DIR, name, entry.data)).size).toBe(entry.bytes);
      expect(motion[entry.data]?.byteLength).toBe(entry.bytes);
    }
  });
});

describe('fixture · 确定性', () => {
  it('生成器连跑两次 → 产物逐字节一致', () => {
    const root = mkdtempSync(join(tmpdir(), 'dancetool-fixtures-'));
    try {
      generateFixtures(root);
      const first = snapshotDirectory(root);
      generateFixtures(root);
      const second = snapshotDirectory(root);
      expect(Object.keys(second).sort()).toEqual(Object.keys(first).sort());
      expect(second).toEqual(first);
    } finally {
      rmSync(root, { recursive: true, force: true });
    }
  });

  it('生成器的产出与仓库里已入库的产物**逐字节一致**', () => {
    const root = mkdtempSync(join(tmpdir(), 'dancetool-fixtures-'));
    try {
      generateFixtures(root);
      expect(snapshotFixtures(root)).toEqual(snapshotFixtures(FIXTURES_DIR));
    } finally {
      rmSync(root, { recursive: true, force: true });
    }
  });

  it('确定性原语 dsin / dcos 与 Math.sin / Math.cos 的偏差 < 1e-12', () => {
    for (let index = 0; index < 32; index += 1) {
      const x = -3 + index * 0.2;
      expect(Math.abs(dsin(x) - Math.sin(x))).toBeLessThan(1e-12);
      expect(Math.abs(dcos(x) - Math.cos(x))).toBeLessThan(1e-12);
    }
  });
});

describe('fixture ·「正对镜头的假人偶」测试数据', () => {
  it('v1-minimal 就是它：站立、面朝镜头（facing = 0、身体朝 +Z）', () => {
    const { pkg, motion } = loadFixture('v1-minimal');
    const material = parseMaterial(pkg, motion);
    const track = material.tracks[0];
    if (track === undefined || track.kind !== 'full') throw new Error('缺少 full 轨');
    const skeleton = track.skeleton;

    for (let frame = 0; frame < track.frameCount; frame += 1) {
      // ① 面朝镜头：`facing = 0`（1 点 = 正前）。
      expect(track.getFacing(frame)).toBe(0);
      // ② 身体朝 +Z：`cross(l_shoulder − r_shoulder, up)` 的 z 分量为正
      //    （归一化后 = (0, 0, 1) = 正前方）。
      const left = track.getPosition(frame, jointIndex(skeleton, 'l_shoulder'));
      const right = track.getPosition(frame, jointIndex(skeleton, 'r_shoulder'));
      expect(left.z - right.z).toBeCloseTo(0, 6);
      expect(left.x - right.x).toBeGreaterThan(0);
      // ③ 站立：髋高 0.95 m，双脚着地。
      expect(track.getPosition(frame, jointIndex(skeleton, 'hips')).y).toBeCloseTo(0.95, 6);
    }
    // ⚠️ **画面层面的断言（解剖学左手出现在画面右侧）属 T10 的镜像守门 ①** ——
    //   它的断言对象是**渲染画面** → 需要 T08 的 player 与 T09 的 `renderAt`。
    //   本任务**只造数据**，不实现该守门（审计 H14 的依赖倒置警示）。
  });
});
