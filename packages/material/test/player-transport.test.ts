/**
 * **Transport 单测**（T08）—— 宿主注入时钟 + 纯计算。
 *
 * ⚠️ **判据分型**（审计 S2）：
 *   · **拒绝型**：`setRate` / `setLoop` / `setInterpolation` 的非法参数 → 断言抛错类型；
 *   · **许可型**：不抛错的路径 → 断言状态**逐位**符合预期；
 *   · **公式型**：`duration` / `frame` 的推导 → 与**独立算式**比对（不「两边各算一次」）。
 *
 * ⚠️ **纯计算**（审计 §7F 的验收判据 3）：同一个「(初始状态, 调用序列)」两次运行
 *   必须产出**逐位相同**的结果 → 用**调用轨迹**逐项比对。
 *
 * ⚠️ **不读时钟**（`AGENTS.md` §4）：本文件直接扫源码 → 出现 `performance.now` / `Date.now`
 *   就**当场变红**。
 */
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import { readMaterial } from '../src/core/model';
import { createTransport, frameAt, type Transport } from '../src/player/transport';
import { PlayerError } from '../src/player/errors';
import { makeBaseMotion, makeBasePackage } from './helpers/base-package';

/** 被测的运行时素材包（读包路径的产物）。 */
const material = readMaterial(makeBasePackage(), makeBaseMotion());

/** 帧率（基包：30）。 */
const FPS = 30;

/** 帧数（基包：60）。 */
const FRAMES = 60;

/**
 * 跑一串调用，返回**逐步的状态轨迹**（用来比对「逐位相同」）。
 *
 * @param transport Transport
 * @returns 轨迹（每步一行）
 */
function trace(transport: Transport): string[] {
  const lines: string[] = [];
  const record = (label: string): void => {
    lines.push(
      `${label}|time=${transport.time}|frame=${transport.frame}|playing=${transport.playing}|rate=${transport.rate}`,
    );
  };
  transport.play();
  record('play');
  transport.tick(1 / 30);
  record('tick-1');
  transport.tick(2 / 30);
  record('tick-2');
  transport.pause();
  record('pause');
  transport.tick(1 / 30);
  record('tick-while-paused');
  transport.seek(0.5);
  record('seek');
  transport.seek(0.51, { snap: true });
  record('seek-snap');
  transport.step(-3);
  record('step-back');
  transport.step(10);
  record('step-forward');
  transport.setRate(2);
  transport.tick(1 / 30);
  record('tick-rate2');
  transport.advanceTo(1.25);
  record('advanceTo');
  transport.toggle();
  record('toggle');
  transport.setLoop({ start: 0.2, end: 0.6 });
  transport.advanceTo(0.55);
  transport.tick(1 / 30);
  record('loop-wrap');
  transport.setLoop(null);
  transport.setInterpolation('linear');
  record('final');
  return lines;
}

describe('Transport · 状态与推导', () => {
  it('duration = frame_count ÷ fps（**单源**，与 core 一致）', () => {
    const transport = createTransport(material);
    expect(transport.duration).toBe(material.choreo.frame_count / material.choreo.fps);
    expect(transport.duration).toBe(2);
    expect(transport.fps).toBe(FPS);
  });

  it('frame = floor(time × fps)，并**夹到最后一帧**', () => {
    const transport = createTransport(material);
    transport.advanceTo(0.5);
    expect(transport.frame).toBe(15);
    // time = duration 时 floor 会给出 frame_count → 越界 → 必须夹住。
    transport.advanceTo(transport.duration);
    expect(transport.frame).toBe(FRAMES - 1);
    expect(frameAt(0.5, FPS, FRAMES)).toBe(15);
    expect(frameAt(99, FPS, FRAMES)).toBe(FRAMES - 1);
  });

  it('初始时间可指定，且**夹取**到 [0, duration]', () => {
    expect(createTransport(material, { initialTime: 0.25 }).time).toBe(0.25);
    expect(createTransport(material, { initialTime: -1 }).time).toBe(0);
    expect(createTransport(material, { initialTime: 99 }).time).toBe(material.duration);
  });

  it('tick 只在**播放中**推进，且按 rate 缩放', () => {
    const transport = createTransport(material);
    transport.tick(0.5);
    expect(transport.time).toBe(0);
    transport.play();
    transport.tick(0.5);
    expect(transport.time).toBe(0.5);
    transport.setRate(2);
    transport.tick(0.5);
    expect(transport.time).toBe(1.5);
  });

  it('播到末尾会**停住**（不越界、不回绕）', () => {
    const transport = createTransport(material);
    transport.play();
    transport.tick(10);
    expect(transport.time).toBe(material.duration);
    expect(transport.playing).toBe(false);
  });

  it('**play / pause 是幂等的**（连按两次只广播**一次**事件 —— 审计 AD7）', () => {
    const transport = createTransport(material);
    const events: string[] = [];
    transport.on('play', () => events.push('play'));
    transport.on('pause', () => events.push('pause'));
    transport.play();
    transport.play();
    transport.pause();
    transport.pause();
    transport.toggle();
    transport.toggle();
    // ⚠️ **断言的是事件序列**（不是最终状态）—— 删掉 `pause()` 的幂等守卫，这里立刻变红。
    expect(events).toEqual(['play', 'pause', 'play', 'pause']);
    expect(transport.playing).toBe(false);
  });

  it('play / pause / toggle 是幂等的状态切换', () => {
    const transport = createTransport(material);
    transport.play();
    transport.play();
    expect(transport.playing).toBe(true);
    transport.pause();
    transport.pause();
    expect(transport.playing).toBe(false);
    transport.toggle();
    expect(transport.playing).toBe(true);
    transport.toggle();
    expect(transport.playing).toBe(false);
  });

  it('seek 夹取；snap 吸附到最近的帧边界', () => {
    const transport = createTransport(material);
    transport.seek(99);
    expect(transport.time).toBe(material.duration);
    transport.seek(-1);
    expect(transport.time).toBe(0);
    transport.seek(0.51, { snap: true });
    expect(transport.time).toBe(Math.round(0.51 * FPS) / FPS);
  });

  it('step 按**帧**步进（正负皆可），并夹取', () => {
    const transport = createTransport(material);
    transport.advanceTo(1);
    transport.step(15);
    expect(transport.time).toBe(1.5);
    transport.step(-30);
    expect(transport.time).toBe(0.5);
    transport.step(-1000);
    expect(transport.time).toBe(0);
  });

  it('advanceTo 是**绝对定位**（暂停时也能用 —— 逐帧渲染就靠它）', () => {
    const transport = createTransport(material);
    transport.advanceTo(1.5);
    expect(transport.time).toBe(1.5);
    expect(transport.playing).toBe(false);
  });

  it('循环区间：到 end 回到 start；置 null 后不再回绕', () => {
    const transport = createTransport(material);
    transport.play();
    transport.setLoop({ start: 0.2, end: 0.6 });
    transport.advanceTo(0.55);
    transport.tick(0.1);
    // 0.55 + 0.1 = 0.65 → 回绕到 0.2 + ((0.65 - 0.2) % 0.4) = 0.25。
    expect(transport.time).toBeCloseTo(0.25, 12);
    transport.setLoop(null);
    transport.advanceTo(0.55);
    transport.tick(0.1);
    expect(transport.time).toBeCloseTo(0.65, 12);
  });
});

describe('Transport · 拒绝型（非法参数 → 抛 PlayerError）', () => {
  it('setRate 拒绝非有限 / 非正数', () => {
    const transport = createTransport(material);
    for (const bad of [0, -1, Number.NaN, Number.POSITIVE_INFINITY]) {
      expect(() => transport.setRate(bad)).toThrow(PlayerError);
    }
    expect(transport.rate).toBe(1);
  });

  it('setLoop 拒绝非法区间', () => {
    const transport = createTransport(material);
    expect(() => transport.setLoop({ start: 1, end: 1 })).toThrow(PlayerError);
    expect(() => transport.setLoop({ start: -1, end: 1 })).toThrow(PlayerError);
    expect(() => transport.setLoop({ start: 2, end: 1 })).toThrow(PlayerError);
  });

  it('setInterpolation 拒绝未知档位', () => {
    const transport = createTransport(material);
    expect(() => transport.setInterpolation('bezier' as 'none')).toThrow(PlayerError);
    expect(transport.interpolation).toBe('none');
  });

  it('tick / advanceTo 拒绝非有限数', () => {
    const transport = createTransport(material);
    expect(() => transport.tick(Number.NaN)).toThrow(PlayerError);
    expect(() => transport.advanceTo(Number.POSITIVE_INFINITY)).toThrow(PlayerError);
  });
});

describe('Transport · 事件', () => {
  it('change / play / pause / rate 都会广播，退订后不再收到', () => {
    const transport = createTransport(material);
    const seen: string[] = [];
    const offChange = transport.on('change', () => seen.push('change'));
    transport.on('play', () => seen.push('play'));
    transport.on('pause', () => seen.push('pause'));
    transport.on('rate', () => seen.push('rate'));
    transport.play();
    transport.tick(0.1);
    transport.setRate(3);
    transport.pause();
    expect(seen).toEqual(['play', 'change', 'rate', 'pause']);
    offChange();
    transport.seek(0.2);
    expect(seen.filter((item) => item === 'change')).toHaveLength(1);
  });
});

describe('Transport · **纯计算**（审计 §7F 的验收判据 3）', () => {
  it('同一个「(初始状态, 调用序列)」两次运行**逐位相同**', () => {
    const first = trace(createTransport(material));
    const second = trace(createTransport(material));
    expect(second).toEqual(first);
    expect(first.length).toBeGreaterThan(10);
  });

  it('源码里**不出现** `performance.now` / `Date.now`（时钟由宿主注入）', () => {
    const source = readFileSync(
      resolve(dirname(fileURLToPath(import.meta.url)), '..', 'src', 'player', 'transport.ts'),
      'utf8',
    );
    // ⚠️ **先剥注释**再扫（否则本文件自己的红线注释会误报 —— 门禁 ⑬ 的同一口径）。
    const code = source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/.*$/gm, '');
    expect(code).not.toMatch(/performance\s*\.\s*now/);
    expect(code).not.toMatch(/Date\s*\.\s*now/);
    expect(code).not.toMatch(/Math\s*\.\s*random/);
  });
});
