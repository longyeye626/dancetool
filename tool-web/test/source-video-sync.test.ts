/**
 * **源视频只跟随 `t`**（纯逻辑单测 · 实施计划 **T22**）—— 审计 **BO4 · P2**。
 *
 * ⚠️ **判据分型**：本文件是**不变式型 + 许可型**断言（不是「抛了就算」）：
 * · 「写入的时间 = 宿主给的时间」= **不变式**（`t` 的**唯一来源**是 transport）；
 * · 「漂移在容差内不 seek」= **许可型**（允许不纠正）。
 *
 * ⚠️ **为什么读源码**：本仓**没有 jsdom** → 组件本体渲染不出来
 * → 「`<video>` 不许有原生控件」这条**只能读源码**断言（源文本是事实）。
 */
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import {
  followSourceVideo,
  SOURCE_VIDEO_SYNC_TOLERANCE_SECONDS,
} from '../src/editor/source-video-sync';

/**
 * 源视频面板的源码（**读源码**断言「没有原生控件」）。
 *
 * ⚠️ **为什么先剥注释**：源码的**说明文字**里会提到 `<video controls>` 这个**反例**
 *   → 不剥注释就会把**说明**当成**属性**判红 → 断言必须只落在**真正的 JSX** 上。
 */
const PANE_SOURCE = readFileSync(
  resolve(dirname(fileURLToPath(import.meta.url)), '..', 'src', 'panes', 'SourceVideoPane.tsx'),
  'utf8',
)
  .replace(/\/\*[\s\S]*?\*\//g, '')
  .replace(/^\s*\/\/.*$/gm, '');

/** 视频替身（带计数 → 能断言「有没有被播放 / 暂停」）。 */
interface FakeVideo {
  currentTime: number;
  paused: boolean;
  playCount: number;
  pauseCount: number;
  play(): Promise<void>;
  pause(): void;
}

/**
 * 造一个视频替身。
 *
 * @param currentTime 视频当前的播放位置（秒）
 * @param paused 是否处于暂停态
 * @returns 视频替身
 */
function makeVideo(currentTime: number, paused: boolean): FakeVideo {
  return {
    currentTime,
    paused,
    playCount: 0,
    pauseCount: 0,
    play(): Promise<void> {
      this.playCount += 1;
      this.paused = false;
      return Promise.resolve();
    },
    pause(): void {
      this.pauseCount += 1;
      this.paused = true;
    },
  };
}

describe('源视频只跟随 t', () => {
  it('落后超过容差 → 把视频定位到**宿主给的时间**', () => {
    const video = makeVideo(0, true);
    followSourceVideo({ video, timeSeconds: 1.2, playing: false });
    expect(video.currentTime).toBeCloseTo(1.2, 6);
  });

  it('漂移在容差内 → 不 seek（每帧都 seek 会让视频卡顿）', () => {
    const video = makeVideo(1, true);
    followSourceVideo({
      video,
      timeSeconds: 1 + SOURCE_VIDEO_SYNC_TOLERANCE_SECONDS / 2,
      playing: false,
    });
    expect(video.currentTime).toBe(1);
  });

  it('播放中且视频暂停 → 播放视频', () => {
    const video = makeVideo(0, true);
    followSourceVideo({ video, timeSeconds: 0, playing: true });
    expect(video.playCount).toBe(1);
  });

  it('暂停中且视频在播 → 暂停视频', () => {
    const video = makeVideo(0, false);
    followSourceVideo({ video, timeSeconds: 0, playing: false });
    expect(video.pauseCount).toBe(1);
  });

  it('**绝不**从 video.currentTime 取 t（视频自己的时间再离谱也不影响写入值）', () => {
    const video = makeVideo(999, false);
    followSourceVideo({ video, timeSeconds: 2.5, playing: false });
    expect(video.currentTime).toBeCloseTo(2.5, 6);
  });

  it('play() 被浏览器拒绝（自动播放未获允许）→ **兜底接住 rejection**（不炸）', async () => {
    const video = makeVideo(0, true);
    // ⚠️ **替身的 play() 返回一个被拒的 Promise**（浏览器拒绝自动播放的真实情形）。
    //   生产代码是 `void video.play().catch(() => undefined);` —— **catch 存在**才不炸。
    // ⚠️ **为什么不能只断言「不抛」**：`play()` 返回的是 Promise → rejection 是**异步**的
    //   → 同步断言「没抛」在**删掉 catch 之后照样通过**（审计 M8 变异实测：vitest 全绿 → 没抓住）。
    //   → 这里**直接观测「生产代码有没有给这个 promise 挂 catch」**：
    //     挂了 → 标志为真（兜底在位）；没挂 → 标志为假 → **用例变红**（M8 被抓住）。
    const rejected = Promise.reject(new Error('NotAllowedError'));
    // ⚠️ **先自己接住一次**：否则「生产代码没挂 catch」时这个 rejection 会变成
    //   **未处理的 rejection** → 噪声（甚至让整轮 vitest 变红）→ 掩盖用例本身的判据。
    rejected.catch(() => undefined);
    let productionCatchAttached = false;
    const originalCatch = rejected.catch.bind(rejected);
    rejected.catch = ((onRejected?: (reason: unknown) => unknown) => {
      productionCatchAttached = true;
      return originalCatch(onRejected);
    }) as typeof rejected.catch;
    video.play = (): Promise<void> => {
      video.playCount += 1;
      return rejected;
    };
    expect(() => followSourceVideo({ video, timeSeconds: 0, playing: true })).not.toThrow();
    // 让被拒的 promise 走完微任务队列
    await Promise.resolve();
    await Promise.resolve();
    expect(video.playCount).toBe(1);
    // ⚠️ **兜底在位**：生产代码**挂了** catch → 标志为真
    //   （若为假 → 生产代码没接住 rejection → 变异 M8 成立 → 用例变红 ✅）。
    expect(productionCatchAttached).toBe(true);
  });

  it('源视频**没有原生控件**（原生进度条 = 界面上的第二个时间源）', () => {
    const start = PANE_SOURCE.indexOf('<video');
    expect(start).toBeGreaterThan(-1);
    const tag = PANE_SOURCE.slice(start, PANE_SOURCE.indexOf('/>', start));
    expect(tag).not.toMatch(/\bcontrols\b/);
  });
});
