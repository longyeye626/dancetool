/**
 * 解析器主测试 —— 版本分派 / ajv 整包校验 / 轨长校验 / 往返等价 / 轨道视图。
 *
 * ⚠️ 12 条硬校验的反例在 `hard-checks.test.ts`（判据按审计 S2 分型）。
 */
import { describe, expect, it } from 'vitest';

import {
  SchemaValidationError,
  TrackDataError,
  UnsupportedSchemaVersionError,
  parseMaterial,
  serializeMaterial,
} from '../src/core/index';
import {
  BASE_FRAME_COUNT,
  BASE_FPS,
  CENTER_DATA,
  LEFT_DATA,
  makeBaseMotion,
  makeBasePackage,
  makeFullTrackBuffer,
  makeRootTrackBuffer,
} from './helpers/base-package';

describe('parseMaterial · 正例', () => {
  it('合法包解析成功，且关键字段与包一致', () => {
    const pkg = makeBasePackage();
    const material = parseMaterial(pkg, makeBaseMotion());

    expect(material.schemaVersion).toBe(1);
    expect(material.id).toBe(pkg.id);
    expect(material.stageRotation).toBe(0);
    // 时长是**单源**推导值：frame_count ÷ fps（硬校验 ③）。
    expect(material.duration).toBe(BASE_FRAME_COUNT / BASE_FPS);
    expect(material.tracks).toHaveLength(2);
    expect(material.tracks[0]?.kind).toBe('full');
    expect(material.tracks[1]?.kind).toBe('root');
    expect(material.warnings).toHaveLength(0);
  });

  it('轨长 = choreo.frame_count − tracks[].start_index（不是成员序号，也不是 .bin 的长度）', () => {
    const pkg = makeBasePackage();
    const track = pkg.choreo.tracks[0];
    if (track === undefined) throw new Error('基包缺少轨道');
    track.start_index = 5;

    // 轨长随 start_index 变短 → 该轨的运动数据必须同步变短（否则解析期报错，见下面的轨长用例）。
    const motion: Record<string, ArrayBuffer> = {
      [CENTER_DATA]: makeFullTrackBuffer(BASE_FRAME_COUNT - 5),
      [LEFT_DATA]: makeRootTrackBuffer(BASE_FRAME_COUNT),
    };
    const material = parseMaterial(pkg, motion);

    expect(material.tracks[0]?.frameCount).toBe(BASE_FRAME_COUNT - 5);
    expect(material.tracks[0]?.startIndex).toBe(5);
  });

  it('轨道视图读出的坐标与二进制一致（右手系：+X = 左手方向、+Z = 正前方）', () => {
    const material = parseMaterial(makeBasePackage(), makeBaseMotion());
    const center = material.tracks[0];
    if (center === undefined || center.kind !== 'full') throw new Error('缺少 full 轨');

    expect(center.getPosition(0, 0)).toEqual({ x: 0, y: 0, z: 0.5 });
    // ⚠️ 二进制是 float32 → 用容差断言（不是 `toEqual` 的精确相等）。
    const position = center.getPosition(3, 2);
    expect(position.x).toBeCloseTo(3 * 0.01 + 2 * 0.1, 6);
    expect(position.y).toBeCloseTo(2 * 0.05, 6);
    expect(position.z).toBeCloseTo(0.5, 6);
    expect(center.getFacing(4)).toBeCloseTo(0.04, 6);
    expect(center.getRoot(0)).toEqual({ x: 0, z: 0.5 });
  });

  it('setRoot 平移该帧**全部关节**的水平分量（Y 不变）', () => {
    const material = parseMaterial(makeBasePackage(), makeBaseMotion());
    const center = material.tracks[0];
    if (center === undefined || center.kind !== 'full') throw new Error('缺少 full 轨');

    const before = center.getPosition(0, 5);
    center.setRoot(0, 1, 2);

    const after = center.getPosition(0, 5);
    expect(after.x).toBeCloseTo(before.x + 1, 10);
    expect(after.z).toBeCloseTo(before.z + 1.5, 10);
    expect(after.y).toBe(before.y); // 接地由 hip_height(t) 负责，Y 不动
    expect(center.getRoot(0)).toEqual({ x: 1, z: 2 });
  });

  it('越界访问抛错（不静默夹取 —— 夹取会把「还没入场」伪装成「站在第 0 帧」）', () => {
    const material = parseMaterial(makeBasePackage(), makeBaseMotion());
    const center = material.tracks[0];
    if (center === undefined) throw new Error('缺少轨道');

    expect(() => center.getFacing(BASE_FRAME_COUNT)).toThrow(/越界/);
    expect(() => center.getFacing(-1)).toThrow(/越界/);
  });
});

describe('parseMaterial · 版本分派（AGENTS.md §3.4 规则 7 / 规则 8）', () => {
  it('未识别的 schema_version 抛明确错误（不静默降级）', () => {
    const pkg = { ...makeBasePackage(), schema_version: 2 };
    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(UnsupportedSchemaVersionError);
    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(/schema_version/);
  });

  it('schema_version 类型不对（字符串 "1"）同样按未识别处理', () => {
    const pkg = { ...makeBasePackage(), schema_version: '1' };
    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(UnsupportedSchemaVersionError);
  });

  it('缺 schema_version → 抛明确错误（不是笼统的 Invalid material）', () => {
    const pkg = makeBasePackage();
    const { schema_version: _omitted, ...withoutVersion } = pkg;
    expect(() => parseMaterial(withoutVersion, makeBaseMotion())).toThrow(
      UnsupportedSchemaVersionError,
    );
  });
});

describe('parseMaterial · ajv 整包校验（schema 表达得了的约束）', () => {
  it('缺必填字段 → SchemaValidationError（错误里带字段路径）', () => {
    const pkg = makeBasePackage();
    const { source: _omitted, ...withoutSource } = pkg;
    expect(() => parseMaterial(withoutSource, makeBaseMotion())).toThrow(SchemaValidationError);
    expect(() => parseMaterial(withoutSource, makeBaseMotion())).toThrow(/required property 'source'/);
  });

  it('字段形状不对（id 不符合命名约定）→ SchemaValidationError', () => {
    const pkg = { ...makeBasePackage(), id: '不合规的 id' };
    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(SchemaValidationError);
  });

  it('未知字段（additionalProperties: false）→ SchemaValidationError', () => {
    const pkg = { ...makeBasePackage(), unexpected: 1 };
    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(SchemaValidationError);
  });
});

describe('parseMaterial · 轨长校验（AGENTS.md §3.3）', () => {
  it('.bin 的实际帧数与「frame_count − start_index」不符 → 解析期报错', () => {
    const pkg = makeBasePackage();
    const motion = makeBaseMotion();
    // 少一帧 → 轨长与参照长度不符 = 数据损坏。
    motion[CENTER_DATA] = makeFullTrackBuffer(BASE_FRAME_COUNT - 1);

    expect(() => parseMaterial(pkg, motion)).toThrow(/轨长不符/);
  });

  it('缺少轨道数据 → 解析期报错', () => {
    const pkg = makeBasePackage();
    const motion: Record<string, ArrayBuffer> = {
      [CENTER_DATA]: makeFullTrackBuffer(BASE_FRAME_COUNT),
    };

    expect(() => parseMaterial(pkg, motion)).toThrow(/缺少该轨的二进制数据/);
  });

  it('start_index 超过 frame_count → 解析期报错（轨长为负）', () => {
    const pkg = makeBasePackage();
    const track = pkg.choreo.tracks[0];
    if (track === undefined) throw new Error('基包缺少轨道');
    track.start_index = BASE_FRAME_COUNT + 1;

    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(TrackDataError);
  });
});

describe('serializeMaterial · 往返等价', () => {
  it('parse → serialize → parse 得到逐字段一致的包', () => {
    const pkg = makeBasePackage();
    const material = parseMaterial(pkg, makeBaseMotion());
    const serialized = serializeMaterial(material);

    expect(serialized.pkg).toEqual(material.pkg);

    const again = parseMaterial(serialized.pkg, serialized.motion);
    expect(again.pkg).toEqual(material.pkg);
    expect(again.duration).toBe(material.duration);
    expect(again.tracks).toHaveLength(material.tracks.length);
  });

  it('轨道上的原地修改会被序列化带出（同一批 ArrayBuffer）', () => {
    const material = parseMaterial(makeBasePackage(), makeBaseMotion());
    const center = material.tracks[0];
    if (center === undefined) throw new Error('缺少轨道');
    center.setFacing(0, 1.25);

    const serialized = serializeMaterial(material);
    const buffer = serialized.motion[CENTER_DATA];
    if (buffer === undefined) throw new Error('缺少 center 轨数据');
    const values = new Float32Array(buffer);
    expect(values[76]).toBeCloseTo(1.25, 10);
  });
});