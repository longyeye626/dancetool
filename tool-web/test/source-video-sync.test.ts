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

  it('源视频**没有原生控件**（原生进度条 = 界面上的第二个时间源）', () => {
    const start = PANE_SOURCE.indexOf('<video');
    expect(start).toBeGreaterThan(-1);
    const tag = PANE_SOURCE.slice(start, PANE_SOURCE.indexOf('/>', start));
    expect(tag).not.toMatch(/\bcontrols\b/);
  });
});
