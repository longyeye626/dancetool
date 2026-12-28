/**
 * **编辑台会话的身份稳定**（纯逻辑单测 · 实施计划 **T22**）—— 审计 **BO6 · P3**。
 *
 * ⚠️ **判据分型**：本文件是**不变式型 + 许可型**断言（不是「抛了就算」）：
 * · 「多帧之间**同一份**对象」= **不变式**（身份不变）；
 * · 「值读到的是**当前值**」= **许可型**（允许值变）。
 *
 * ⚠️ **为什么不用 React 渲染器**：本仓**没有 jsdom**、**不新增依赖**
 * → 组件本体没法测 → **会话载体**（纯逻辑）才是可测的那一半
 * → 「身份稳定」这条保证由**载体**承担（`useRef` 持有它）。
 */
import { describe, expect, it } from 'vitest';
import type { Player, Transport } from '@material/material/player';

import { createEditorSessionStore } from '../src/editor/editor-session-store';

/**
 * 造一个**只实现载体用到的成员**的 transport 替身。
 *
 * ⚠️ **为什么用替身而不是真的 `createTransport`**：真的 transport 要一份完整的
 *   `Material`（本用例要测的是**身份**，不是 transport 本身）→ 替身足够。
 */
function makeTransportStub(): Transport {
  return {
    time: 0,
    fps: 30,
    duration: 2,
    playing: false,
    toggle: () => undefined,
    seek: () => undefined,
  } as unknown as Transport;
}

/** 造一个**只实现载体用到的成员**的 player 替身。 */
function makePlayerStub(): Player {
  return { setView: () => undefined } as unknown as Player;
}

describe('编辑台会话的身份稳定', () => {
  it('多帧之间**身份不变**（帧号 / 播放状态 / 机位变了也不换对象）', () => {
    const store = createEditorSessionStore();
    const session = store.attach(makeTransportStub(), makePlayerStub(), 60);

    store.updateFrame(1);
    store.updateFrame(2);
    store.updatePlaying(true);
    store.updateCamera('side');

    expect(store.session).toBe(session);
    expect(session.frame).toBe(2);
    expect(session.playing).toBe(true);
    expect(session.camera).toBe('side');
  });

  it('卸载后会话为 null（素材 / 容器换掉 → 旧会话不留在场上）', () => {
    const store = createEditorSessionStore();
    store.attach(makeTransportStub(), makePlayerStub(), 60);
    expect(store.session).not.toBeNull();

    store.detach();
    expect(store.session).toBeNull();
  });

  it('换素材 → **换一份**会话（身份变 · 旧的不再是当前会话）', () => {
    const store = createEditorSessionStore();
    const first = store.attach(makeTransportStub(), makePlayerStub(), 60);
    const second = store.attach(makeTransportStub(), makePlayerStub(), 30);

    expect(second).not.toBe(first);
    expect(store.session).toBe(second);
    expect(second.frameCount).toBe(30);
  });
});
