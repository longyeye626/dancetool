/**
 * **编辑台会话**（实施计划 **T22**）—— **单一 Transport + 单一 Player + 单一 `t`**。
 *
 * ⚠️ **统一 `t`**（计划 §7.2）：**一个**绝对时间 `t` 驱动所有层（人偶 / 时间轴 / 队形图）。
 *   → 播放循环由**宿主**驱动：`requestAnimationFrame` → `transport.tick(dt)` →
 *     `player.renderAt(transport.time)`。
 * ⚠️ **帧号换算统一走共享层 `frameAt(t, fps, frameCount)`**（计划 §7.10）
 *   → **前端不许自己写 `floor(t * fps)`**。
 * ⚠️ **时钟只从 rAF 回调的 `timestamp` 参数取**（门禁 ⑬ 的「时钟 / 累加」禁令）。
 * ⚠️ **动画状态一律由 `t` 推导**：本文件里**没有任何**对状态的累加。
 * ⚠️ **会话身份稳定**（审计 **BO6 · P3**）：会话对象由 `editor-session-store.ts` 持有
 *   → **帧号变化不改身份** → 依赖 `session` 的订阅与 memo **不会每帧失效**。
 */
import { useEffect, useRef, useState } from 'react';
import type { Material } from '@material/material/core/model';
import { createPlayer, createTransport, frameAt } from '@material/material/player';

import { createHostClock } from './clock';
import {
  createEditorSessionStore,
  type EditorSession,
  type EditorSessionStore,
} from './editor-session-store';

export type { EditorSession } from './editor-session-store';

/**
 * 建（并维护）编辑台会话。
 *
 * ⚠️ **会话的生命周期 = 素材 + 画布容器**：两者任一换掉 → **重建**（旧的停掉）
 *   → 播放器**不会**拿着上一份素材继续画。
 * ⚠️ **身份稳定**（审计 **BO6 · P3**）：**素材 + 容器不变 → 会话对象是同一份**
 *   （载体由 `useRef` 持有）→ 面板的 `useEffect(…, [session])` **只注册一次**订阅。
 *
 * @param material 运行时素材包（**没加载出来时是 `null`**）
 * @param container 画布容器（**DOM 就位后才有**）
 * @returns 会话（**还没就绪时是 `null`**）
 */
export function useEditorSession(
  material: Material | null,
  container: HTMLElement | null,
): EditorSession | null {
  // ⚠️ **载体只建一次**（`useRef` 持有）→ 会话对象**跨帧同一份**。
  const storeRef = useRef<EditorSessionStore | null>(null);
  if (storeRef.current === null) storeRef.current = createEditorSessionStore();
  const store = storeRef.current;
  // ⚠️ **这个 state 只用来触发重渲染**（值本身不用）→ 会话里的值变了 → 界面重画。
  const [, rerender] = useState(0);

  useEffect(() => {
    if (material === null || container === null) {
      store.detach();
      return;
    }

    const createdTransport = createTransport(material);
    const createdPlayer = createPlayer({
      material,
      transport: createdTransport,
      container,
      view: { camera: 'front', aspect: 'auto', framing: 'auto' },
    });
    // ⚠️ **先出一帧**（否则画布在第一帧之前是空的 → 截图 / 观感都像「坏了」）。
    createdPlayer.renderAt(createdTransport.time);
    store.attach(createdTransport, createdPlayer, material.choreo.frame_count);
    rerender((count) => count + 1);

    const unsubscribePlay = createdTransport.on('play', () => {
      store.updatePlaying(true);
      rerender((count) => count + 1);
    });
    const unsubscribePause = createdTransport.on('pause', () => {
      store.updatePlaying(false);
      rerender((count) => count + 1);
    });

    // ⚠️ **宿主驱动的唯一时钟**：rAF → tick(dt) → renderAt(t)。
    const clock = createHostClock((dtSeconds) => {
      createdTransport.tick(dtSeconds);
      const now = createdTransport.time;
      createdPlayer.renderAt(now);
      const nextFrame = frameAt(now, createdTransport.fps, material.choreo.frame_count);
      // ⚠️ **只在帧号真的变了时才重渲染**（每帧都 set → 整棵界面每帧重渲染）。
      if (store.frame !== nextFrame) {
        store.updateFrame(nextFrame);
        rerender((count) => count + 1);
      }
    });
    clock.start();

    return () => {
      clock.stop();
      unsubscribePlay();
      unsubscribePause();
      store.detach();
    };
  }, [material, container, store]);

  return store.session;
}
