/**
 * **「`start_index > 0` 的轨 + 朝向登记」**的回归用例（审计 `AUDIT.md` §0.84
 * 「T22 开工前置清单」第 5 条 · P3）。
 *
 * ⚠️ **为什么必须有这一条**：此前**全部** fixture 与 TS 单测的 `start_index` **都是 0**
 *   → 「拿**段内局部下标**当帧号」这个错法**全套单测照样全绿**（审计 AS1 实测）
 *   → 现在有一条 `start_index = 50` 的**反例**在守。
 *
 * ⚠️ **判据分型**（审计 S2）：本文件里**没有**「抛了就算」的断言 ——
 *   拒绝型用例都断言**具体错误类型**（`TrackAccessError`）。
 * ⚠️ **导入面**：朝向原语与读包路径都从**无 ajv 的子路径**导入
 *   （门禁 ⑭ ③ 的运行期证据）。
 */
import { describe, expect, it } from 'vitest';

import { TrackAccessError } from '../src/core/errors';
import type { V1 } from '../src/core/index';
import { coveredFrameRanges } from '../src/core/model';
import { readMaterial } from '../src/core/read';
import {
  BASE_FRAME_COUNT,
  BASE_FPS,
  CENTER_DATA,
  makeBasePackage,
  makeFullTrackBuffer,
} from './helpers/base-package';

/** 这条轨的**起始全局帧号**（中途入场 → `start_index > 0`）。 */
const TRACK_START = 50;

/** 该轨的**轨长**（= `choreo.frame_count − start_index` · `AGENTS.md` §3.3）。 */
const TRACK_FRAMES = BASE_FRAME_COUNT - TRACK_START;

/** 覆盖区间的**全局帧**范围（半开 `[50, 55)`）。 */
const OVERRIDE_FROM = 50;
const OVERRIDE_TO = 55;

/**
 * 造一份「**只有一条轨、且该轨在第 50 帧入场**」的包。
 *
 * ⚠️ **覆盖记录按【全局帧】登记**（`AGENTS.md` §3.3）：
 *   `秒 = 全局帧号 / choreo.fps` → 50 帧 = 1.666… s · 55 帧 = 1.833… s。
 *
 * @returns 通过 schema 校验的包（`start_index = 50`）
 */
function makeLateTrackPackage(): V1 {
  const base = makeBasePackage();
  const center = base.choreo.tracks[0];
  if (center === undefined) throw new Error('基包缺少第一条轨');
  return {
    ...base,
    choreo: {
      ...base.choreo,
      tracks: [{ ...center, start_index: TRACK_START }],
      members: [{ member_id: 'center', name: '成员A', role: 'center' }],
    },
    annotations: {
      facing_overrides: [
        {
          member_id: 'center',
          start: OVERRIDE_FROM / BASE_FPS,
          end: OVERRIDE_TO / BASE_FPS,
          reason: 'manual_flip',
        },
      ],
    },
  };
}

/**
 * 读那份包（轨长必须**正好**是 `frame_count − start_index` = 10 帧）。
 *
 * @returns 运行时素材包
 */
function readLateTrackPackage() {
  const motion = { [CENTER_DATA]: makeFullTrackBuffer(TRACK_FRAMES) };
  return readMaterial(makeLateTrackPackage(), motion);
}

/** 取那条 full 轨（拿不到就当场失败 —— 不返回 undefined 让断言变成假绿）。 */
function lateTrack(material: ReturnType<typeof readMaterial>) {
  const track = material.tracks[0];
  if (track === undefined || track.kind !== 'full') throw new Error('缺少 full 轨');
  return track;
}

/** 某帧**是否落在覆盖区间**里（半开 `[start, end)`）。 */
function isCovered(
  ranges: ReadonlyArray<{ readonly start: number; readonly end: number }>,
  frame: number,
): boolean {
  return ranges.some((range) => frame >= range.start && frame < range.end);
}

describe('start_index > 0 的轨 · 朝向登记按【全局帧号】（审计 §0.84 前置清单第 5 条）', () => {
  it('轨的 startIndex / frameCount 按全局帧算（= frame_count − start_index）', () => {
    const track = lateTrack(readLateTrackPackage());
    expect(track.startIndex).toBe(TRACK_START);
    expect(track.frameCount).toBe(TRACK_FRAMES);
    expect(TRACK_START + track.frameCount).toBe(BASE_FRAME_COUNT);
  });

  it('读侧把覆盖记录还原成**全局帧区间** [50, 55)（不是段内局部下标）', () => {
    const material = readLateTrackPackage();
    const records = material.annotations?.facing_overrides ?? [];
    const ranges = coveredFrameRanges(records, BASE_FPS, 'center');
    expect(ranges).toEqual([{ start: OVERRIDE_FROM, end: OVERRIDE_TO }]);
    // ⚠️ **逐帧核对**：覆盖区间内的帧**都在**区间里，区间外的**都不在**。
    for (let frame = TRACK_START; frame < TRACK_START + TRACK_FRAMES; frame += 1) {
      const expected = frame >= OVERRIDE_FROM && frame < OVERRIDE_TO;
      expect(isCovered(ranges, frame)).toBe(expected);
    }
  });

  it('全局帧 50 读到的是**轨内第 0 帧**（偏移必须真的减掉 startIndex）', () => {
    const track = lateTrack(readLateTrackPackage());
    // 造数据时 `facing[local] = local × 0.01` → 轨内第 0 帧 = 0。
    expect(track.getFacing(TRACK_START)).toBeCloseTo(0, 6);
    expect(track.getFacing(TRACK_START + TRACK_FRAMES - 1)).toBeCloseTo(
      (TRACK_FRAMES - 1) * 0.01,
      5,
    );
  });

  it('全局帧 49 越界 → 抛 TrackAccessError（该轨还没入场）', () => {
    const track = lateTrack(readLateTrackPackage());
    expect(() => track.getFacing(TRACK_START - 1)).toThrow(TrackAccessError);
  });

  it('按**全局帧**登记覆盖 → 落进包里（秒 = 全局帧号 / fps）', () => {
    const material = readLateTrackPackage();
    const track = lateTrack(material);
    track.recordFacingOverride(OVERRIDE_FROM, OVERRIDE_TO, 'manual_point');
    const records = material.annotations?.facing_overrides ?? [];
    expect(records).toHaveLength(2);
    const appended = records[1];
    expect(appended?.member_id).toBe('center');
    expect(appended?.start).toBeCloseTo(OVERRIDE_FROM / BASE_FPS, 9);
    expect(appended?.end).toBeCloseTo(OVERRIDE_TO / BASE_FPS, 9);
    expect(appended?.reason).toBe('manual_point');
  });

  it('拿**段内局部下标**当帧号去登记 → 当场被拒（TrackAccessError）', () => {
    const material = readLateTrackPackage();
    const track = lateTrack(material);
    // ⚠️ **这是那个错法**：局部下标 0 ~ 10 落在**全局帧 0 ~ 10** → 该轨还没入场。
    expect(() => track.recordFacingOverride(0, TRACK_FRAMES, 'manual_flip')).toThrow(TrackAccessError);
    // 登记被拒 → **包里不许留下半条记录**（登记是「先校验再落盘」）。
    expect(material.annotations?.facing_overrides ?? []).toHaveLength(1);
  });
});
