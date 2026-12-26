/**
 * **Player 单测**（T08）—— API 面 / Overlay 挂载 / 无 WebGL 环境的口径。
 *
 * ⚠️ **判据分型**（审计 S2）：
 *   · **拒绝型**：无 DOM 时 `getCanvas()` → 断言错误类型 + 错误码；
 *   · **许可型**：其余路径 → 断言状态与回调。
 *
 * ⚠️ **测试环境没有 WebGL、也没有 DOM** → 本文件正好用来钉住
 *   「**装配层与 WebGL 渲染器解耦**」这条口径（`AGENTS.md` §4 的时钟 / 环境红线）。
 */
import { describe, expect, it } from 'vitest';

import { PlayerError } from '../src/player/errors';
import type { Overlay, OverlayContext } from '../src/player/overlay';
import { createPlayer, type Player } from '../src/player/player';
import { createTransport } from '../src/player/transport';
import { createViewState } from '../src/player/view-state';
import { makePlayerMaterial } from './helpers/player-package';

/**
 * 造一个**记录调用**的 Overlay（用来验挂载机制）。
 */
function makeRecordingOverlay(id: string, log: string[]): Overlay {
  return {
    id,
    layer: 'overlay',
    order: 1,
    onAttach(): void {
      log.push(`attach:${id}`);
    },
    onDetach(): void {
      log.push(`detach:${id}`);
    },
    onUpdate(ctx: OverlayContext): void {
      log.push(`update:${id}:${ctx.frame}`);
    },
  };
}

describe('Player · 装配层（无 DOM / 无 WebGL 也能创建）', () => {
  it('createPlayer 在**无 DOM 环境**照常创建成功', () => {
    const player = createPlayer({ material: makePlayerMaterial() });
    expect(player.transport.duration).toBe(2);
    expect(player.viewState.mirror).toBe(false);
    player.dispose();
  });

  it('getCanvas() 在无 DOM 环境**抛 PlayerError（code = no-dom）**（不静默降级）', () => {
    const player = createPlayer({ material: makePlayerMaterial() });
    let caught: unknown;
    try {
      player.getCanvas();
    } catch (error) {
      caught = error;
    }
    expect(caught).toBeInstanceOf(PlayerError);
    expect((caught as PlayerError).code).toBe('no-dom');
    player.dispose();
  });

  it('**renderAt 只推进姿态装配层**（不出画；出画属 T09）', () => {
    const player = createPlayer({ material: makePlayerMaterial() });
    expect(() => player.renderAt(0.5)).not.toThrow();
    player.dispose();
  });

  it('renderAt 是**纯函数**：同一个 t 两次调用 → 装配状态**逐位相同**', () => {
    const material = makePlayerMaterial();
    const first = createPlayer({ material });
    const second = createPlayer({ material });
    first.renderAt(0.4);
    second.renderAt(0.4);
    first.renderAt(0.9);
    first.renderAt(0.4);
    const a = first.getView();
    const b = second.getView();
    expect(JSON.stringify(a)).toBe(JSON.stringify(b));
    first.dispose();
    second.dispose();
  });

  it('外部的 transport / viewState 可以**复用**（多视图共享一份）', () => {
    const transport = createTransport(makePlayerMaterial());
    const viewState = createViewState({ mirror: true });
    const player = createPlayer({ material: makePlayerMaterial(), transport, viewState });
    expect(player.transport).toBe(transport);
    expect(player.viewState).toBe(viewState);
    player.dispose();
  });

  it('autoplay 只是置标志（**时间推进仍靠宿主 tick**）', () => {
    const player = createPlayer({ material: makePlayerMaterial(), autoplay: true });
    expect(player.transport.playing).toBe(true);
    expect(player.transport.time).toBe(0);
    player.dispose();
  });
});

describe('Player · 视图与成员', () => {
  it('setView / getView / setCamera（**只登记**）+ viewchange 事件', () => {
    const player = createPlayer({ material: makePlayerMaterial() });
    const seen: string[] = [];
    player.on('viewchange', (view) => seen.push(view.camera));
    player.setView({ aspect: '9:16' });
    expect(player.getView().aspect).toBe('9:16');
    player.setCamera('back');
    expect(player.getView().camera).toBe('back');
    expect(seen).toEqual(['front', 'back']);
    expect(player.getFraming().framing.aspect).toBe('9:16');
    player.dispose();
  });

  it('setVisibleMembers / getVisibleMembers', () => {
    const player = createPlayer({ material: makePlayerMaterial() });
    expect(player.getVisibleMembers()).toEqual(['center']);
    player.setVisibleMembers([]);
    expect(player.getVisibleMembers()).toEqual([]);
    player.setVisibleMembers('all');
    expect(player.getVisibleMembers()).toEqual(['center']);
    player.dispose();
  });

  it('setRenderSize 改视口（**像素**），非法尺寸抛错', () => {
    const player = createPlayer({ material: makePlayerMaterial() });
    player.setRenderSize(800, 600);
    expect(() => player.setRenderSize(0, 600)).toThrow(PlayerError);
    player.dispose();
  });

  it('**视口变了 → 构图跟着变**（审计 AD5 · P2：竖屏手机的比例不能还是 16:9）', () => {
    const player = createPlayer({ material: makePlayerMaterial() });
    // 宿主**没给过视口** → 'auto' 走**档位默认**（mid → 16:9）。
    expect(player.getFraming().framing.aspect).toBe('16:9');
    // 给了竖屏视口 → 比例必须**跟着视口**变（否则人偶被裁、留白反了）。
    player.setRenderSize(390, 844);
    const portrait = player.getFraming();
    expect(portrait.framing.aspect).toBe('9:16');
    expect(portrait.framing.figureHeightRatio).toBe(0.52);
    expect(portrait.framing.portraitPad).toBe(true);
    expect(portrait.mode).toBe('portrait_pad');
    // 换回横屏 → 比例跟着回（构图是视口的**纯函数**）。
    player.setRenderSize(1280, 720);
    expect(player.getFraming().framing.aspect).toBe('16:9');
    player.dispose();
  });

  it('**显式的比例不被视口改写**（只有 \'auto\' 才跟视口走）', () => {
    const player = createPlayer({ material: makePlayerMaterial(), view: { aspect: '1:1' } });
    player.setRenderSize(390, 844);
    expect(player.getFraming().framing.aspect).toBe('1:1');
    player.dispose();
  });
});

describe('Player · Overlay 挂载机制', () => {
  it('add → onAttach；renderAt → onUpdate；remove → onDetach', () => {
    const log: string[] = [];
    const player = createPlayer({ material: makePlayerMaterial() });
    const overlay = makeRecordingOverlay('a', log);
    player.addOverlay(overlay);
    expect(player.getOverlay('a')).toBe(overlay);
    player.renderAt(0.2);
    player.removeOverlay('a');
    expect(player.getOverlay('a')).toBeUndefined();
    expect(log).toEqual(['attach:a', 'update:a:6', 'detach:a']);
    player.dispose();
  });

  it('初始 Overlay 列表在创建时就挂上', () => {
    const log: string[] = [];
    const player = createPlayer({
      material: makePlayerMaterial(),
      overlays: [makeRecordingOverlay('b', log)],
    });
    expect(log).toEqual(['attach:b']);
    expect(player.getOverlay('b')).toBeDefined();
    player.dispose();
  });

  it('dispose 会**卸载全部 Overlay**（并释放装配）', () => {
    const log: string[] = [];
    const player = createPlayer({
      material: makePlayerMaterial(),
      overlays: [makeRecordingOverlay('c', log)],
    });
    player.dispose();
    expect(log).toEqual(['attach:c', 'detach:c']);
  });

  it('已释放的播放器继续调用 → 抛 PlayerError（code = disposed）', () => {
    const player: Player = createPlayer({ material: makePlayerMaterial() });
    player.dispose();
    expect(() => player.renderAt(0.1)).toThrow(PlayerError);
    expect(() => player.renderAt(0.1)).toThrow(/已释放/);
  });
});
