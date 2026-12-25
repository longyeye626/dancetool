/**
 * **读包路径**（`readMaterial`）的单测 —— 审计 Y2 的落地验收。
 *
 * ⚠️ **这条路径的意义**：产品端 / player 要「读一个包」（manifest + `.bin` → 轨道视图），
 *   但**不必** import 带 ajv 的入口 → ajv 不进移动端 bundle。
 *   → 本文件把这条路径的**语义边界钉死**（哪些检查在、哪些不在）。
 *
 * ⚠️ **判据分型**（审计 S2）：拒绝型用 `toThrow`；许可 / 降级 / 警告型**不抛**。
 */
import { describe, expect, it } from 'vitest';

import {
  HardCheckError,
  PackageShapeError,
  TrackDataError,
  UnsupportedSchemaVersionError,
} from '../src/core/errors';
import { parseMaterial } from '../src/core/index';
import { readMaterial } from '../src/core/read';
import {
  BASE_FRAME_COUNT,
  CENTER_DATA,
  makeBaseMotion,
  makeBasePackage,
  makeFullTrackBuffer,
} from './helpers/base-package';

describe('readMaterial · 正例（无 ajv 的读包路径）', () => {
  it('读出的运行时对象与 parseMaterial 的产物**逐字段一致**（同一份契约，不是第二份）', () => {
    const pkg = makeBasePackage();
    const parsed = parseMaterial(pkg, makeBaseMotion());
    const read = readMaterial(pkg, makeBaseMotion());

    expect(read.schemaVersion).toBe(parsed.schemaVersion);
    expect(read.id).toBe(parsed.id);
    expect(read.stageRotation).toBe(parsed.stageRotation);
    expect(read.duration).toBe(parsed.duration);
    expect(read.pkg).toEqual(parsed.pkg);
    expect(read.tracks).toHaveLength(parsed.tracks.length);
    expect(read.tracks[0]?.frameCount).toBe(BASE_FRAME_COUNT);
    expect(read.warnings).toHaveLength(0);
  });

  it('轨道视图可用（坐标 / 朝向 / 走位与解析路径同源）', () => {
    const read = readMaterial(makeBasePackage(), makeBaseMotion());
    const center = read.tracks[0];
    if (center === undefined || center.kind !== 'full') throw new Error('缺少 full 轨');

    expect(center.getPosition(0, 0)).toEqual({ x: 0, y: 0, z: 0.5 });
    expect(center.getFacing(4)).toBeCloseTo(0.04, 6);
    expect(center.getRoot(0)).toEqual({ x: 0, z: 0.5 });
  });

  it('缺 `beats.downbeats` → **降级**（不是报错）+ 记 warning（与导入路径同一条规则）', () => {
    const pkg = makeBasePackage();
    const beats = pkg.beats as unknown as Record<string, unknown>;
    delete beats['downbeats'];

    const read = readMaterial(pkg, makeBaseMotion());

    expect(read.warnings.map((warning) => warning.code)).toContain('downbeats_degraded');
    // ⚠️ 降级口径 = 「beats[] **下标** % 4 == 0 的那些**拍时间**」→ 基包 8 拍 → 下标 0 与 4 → [0, 2]。
    expect(read.pkg.beats.downbeats).toEqual([0, 2]);
  });
});

describe('readMaterial · 拒绝型反例（该抛的必须抛）', () => {
  it('未识别的 `schema_version` → 抛错（AGENTS.md §3.4 规则 7：不得静默降级）', () => {
    const pkg = { ...makeBasePackage(), schema_version: 2 };
    expect(() => readMaterial(pkg, makeBaseMotion())).toThrow(UnsupportedSchemaVersionError);
  });

  it('轨长不符（.bin 少一帧）→ 抛错（AGENTS.md §3.3：数据损坏，解析期即报错）', () => {
    const motion = makeBaseMotion();
    motion[CENTER_DATA] = makeFullTrackBuffer(BASE_FRAME_COUNT - 1);

    expect(() => readMaterial(makeBasePackage(), motion)).toThrow(TrackDataError);
    expect(() => readMaterial(makeBasePackage(), motion)).toThrow(/轨长不符/);
  });

  it('12 条硬校验在读包路径上**同样生效**（拍时间倒序 → 报错，不是放行）', () => {
    const pkg = makeBasePackage();
    pkg.beats.beats.reverse();

    expect(() => readMaterial(pkg, makeBaseMotion())).toThrow(HardCheckError);
    expect(() => readMaterial(pkg, makeBaseMotion())).toThrow(/⑤/);
  });

  it('包的基本形状不对（缺 `choreo.frame_count`）→ 抛可定位的错（不是 TypeError）', () => {
    const pkg = makeBasePackage();
    const choreo = pkg.choreo as unknown as Record<string, unknown>;
    delete choreo['frame_count'];

    expect(() => readMaterial(pkg, makeBaseMotion())).toThrow(PackageShapeError);
    expect(() => readMaterial(pkg, makeBaseMotion())).toThrow(/frame_count/);
  });

  it('关节数不是 19 → 抛错（R5：19 个语义关节、顺序固定）', () => {
    const pkg = makeBasePackage();
    const track = pkg.choreo.tracks[0];
    if (track === undefined || track.kind !== 'full') throw new Error('基包缺少 full 轨');
    const skeleton = track.skeleton as unknown as Record<string, unknown>;
    skeleton['joint_names'] = ['hips', 'spine'];

    expect(() => readMaterial(pkg, makeBaseMotion())).toThrow(/恰好 19 个/);
  });
});

describe('readMaterial · 边界（校验属于导入边界，不属于读包路径）', () => {
  it('**schema 违例**（额外字段 / id 不合规）在读包路径上**不拦** —— 那是导入边界的 ajv 的活', () => {
    // ⚠️ 这不是「读包路径不校验」的漏洞，而是**边界本身**：包入库前已经过 ajv 整包校验
    //   （parseMaterial）→ 运行期读取路径不必重复（也不该把 ajv 拖进移动端 bundle）。
    const pkg: Record<string, unknown> = {
      ...makeBasePackage(),
      id: '不合规的 id',
      unexpected: 1,
    };

    const read = readMaterial(pkg, makeBaseMotion());

    expect(read.id).toBe('不合规的 id');
    expect(read.tracks).toHaveLength(2);
    // 对照：同一个包走**导入路径**必须被 ajv 拒收（证明两层职责确实不同）。
    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow();
  });
});
