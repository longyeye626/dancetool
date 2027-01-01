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
import type { FullTrackView, Material, Vec3 } from '@material/material/core/model';
import { createPlayer, createTransport, frameAt } from '@material/material/player';
import { createJointHandleOverlay } from '@material/material/tool';

import { createHostClock } from './clock';
import {
  createEditorSessionStore,
  type EditorSession,
  type EditorSessionStore,
} from './editor-session-store';

export type { EditorSession } from './editor-session-store';

/**
 * **把异常变成一句话**（给界面看）。
 *
 * @param cause 异常
 * @returns 一句话
 */
function describeCause(cause: unknown): string {
  return cause instanceof Error ? cause.message : String(cause);
}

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
 * @param onJointMoved **关节手柄拖完**的回调（**共享层拖拽 → 工具端落盘**）
 * @returns 会话（**还没就绪时是 `null`**）
 */
export function useEditorSession(
  material: Material | null,
  container: HTMLElement | null,
  onJointMoved?: (memberId: string, frame: number, joint: number, position: Vec3) => void,
  onError?: (message: string) => void,
): EditorSession | null {
  // ⚠️ **载体只建一次**（`useRef` 持有）→ 会话对象**跨帧同一份**。
  const storeRef = useRef<EditorSessionStore | null>(null);
  if (storeRef.current === null) storeRef.current = createEditorSessionStore();
  const store = storeRef.current;
  // ⚠️ **回调进 ref** → 它的身份变化**不会**让会话重建（会话身份跨帧不变 · 审计 BO6）。
  const onJointMovedRef = useRef(onJointMoved);
  useEffect(() => {
    onJointMovedRef.current = onJointMoved;
  }, [onJointMoved]);
  // ⚠️ **错误汇报也进 ref**（同一条理由：回调身份变化**不许**让会话重建）。
  const onErrorRef = useRef(onError);
  useEffect(() => {
    onErrorRef.current = onError;
  }, [onError]);
  // ⚠️ **这个 state 只用来触发重渲染**（值本身不用）→ 会话里的值变了 → 界面重画。
  const [, rerender] = useState(0);

  useEffect(() => {
    if (material === null || container === null) {
      store.detach();
      return;
    }

    const createdTransport = createTransport(material);
    // ⚠️ **关节手柄**（实施计划 **T24** · `@material/tool`）—— **一份代码**（R10）：
    //   命中测试 / 拖拽回调 / 屏幕投影全在共享层 → 工具端**不另写一份**。
    const fullTrack = material.tracks.find(
      (track): track is FullTrackView => track.kind === 'full',
    );
    const jointOverlay =
      fullTrack === undefined
        ? undefined
        : createJointHandleOverlay({
            track: fullTrack,
            id: `tool.joint-handle.${fullTrack.memberId}`,
            onDragEnd: (joint, position) => {
              onJointMovedRef.current?.(
                fullTrack.memberId,
                createdTransport.frame,
                joint,
                position,
              );
            },
          });
    const createdPlayer = createPlayer({
      material,
      transport: createdTransport,
      container,
      view: { camera: 'front', aspect: 'auto', framing: 'auto' },
      ...(jointOverlay === undefined ? {} : { overlays: [jointOverlay] }),
    });
    // ⚠️⚠️ **必须先拿一次 canvas**（审计 **CB1 · P1** · 主会话人眼 + DOM 取证）：
    //   「getCanvas」是**唯一**创建 canvas 与 WebGL 渲染器的地方（**懒创建** · player.ts）
    //   → 不调它 → renderAt 里「渲染器存在时才算画」**永远不成立**
    //   → **人偶面板一片空白**（DOM 里连 canvas 都没有）**而且不报错**。
    //   ⚠️ 渲染页（harness/main.ts）与导出页（export/main.ts）都调了 → **只有编辑台漏了**。
    //   → 这里调一次：canvas **挂进容器** + 渲染器建起来 → 后面 renderAt 才真的出画。
    // ⚠️ **画布引用要留着**（审计 **CB7 · P1**）：会话重建时**必须**把它从容器里摘掉
    //   → 否则容器里**越积越多**张画布 → 人偶面板越来越高 → 页面越来越长。
    let playerCanvas: HTMLCanvasElement | undefined;
    try {
      playerCanvas = createdPlayer.getCanvas();
    } catch (cause) {
      // ⚠️ **不静默降级**（共享层故意抛 webgl-unavailable，而不是给一个空画布）
      //   → 这里**如实汇报**：素材包与时间轴**仍可用**（只是出不了画）。
      onErrorRef.current?.(
        '人偶出画不可用（' + describeCause(cause) + '）—— 素材包与时间轴照常可用。',
      );
    }
    // ⚠️ **容器尺寸变了要跟上**（审计 **CB3 · P3**）：「单屏显示 1 / 2 / 3」会改布局
    //   → 容器尺寸变、画布尺寸不变 → 人偶被拉伸 / 留白。
    //   → ResizeObserver 盯着容器 → player.resize()（**共享层**按容器尺寸重设渲染尺寸）。
    // ⚠️ **尺寸没变就不重画**（审计 **CB8 · P1**）：`resize()` 会改画布的尺寸
    //   → 若画布的尺寸**又影响**容器尺寸 → `ResizeObserver` 再次触发 → **无限撑高**
    //   （实测：260 → 22100 → 29900 px → 页面彻底不可用）。
    // ⚠️⚠️ **归因订正**（审计 **CD2 · P3** · 第八十一轮实测）：**上面这条不是防线** ——
    //   实测「守卫在 / 守卫不在」**爆炸曲线完全一样** → 它只防**重复 resize**（省一次重画），
    //   对「无限撑高」**零保护**。
    //   → **真正承重的是 CSS 那条「画布绝对定位」**（画布不参与容器高度 → 尺寸变了也不会撑大容器）
    //   → **真正的放大器是画布泄漏**（审计 **CB7**：一张画布是**不动点** · 泄漏 ≥ 2 张才复现爆炸）。
    //   → 所以**别删 CSS 那条规则**（删了就复现「页面撑到三万像素」· 候选按钮被推到屏幕外）。
    let lastWidth = 0;
    let lastHeight = 0;
    const resizeObserver = new ResizeObserver(() => {
      const width = container.clientWidth;
      const height = container.clientHeight;
      if (width <= 0 || height <= 0) return;
      if (width === lastWidth && height === lastHeight) return;
      lastWidth = width;
      lastHeight = height;
      createdPlayer.resize();
      createdPlayer.renderAt(createdTransport.time);
    });
    resizeObserver.observe(container);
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
      resizeObserver.disconnect();
      unsubscribePlay();
      unsubscribePause();
      store.detach();
      // ⚠️ **旧画布必须摘掉 + 播放器必须释放**（审计 **CB7 · P1**）：
      //   会话的生命周期 = 素材 + 容器 → 素材一换（候选写回后必然重载）→ **会话重建**
      //   → 旧画布若还挂在容器里 → **画布一张张叠起来** → 人偶面板越来越高
      //   → 页面被撑到几万像素 → **剩下的候选按钮被推到屏幕外 → 人根本点不到**。
      //   ⚠️ 共享层的 `dispose()` 只丢引用、**不摘 DOM 节点** → 这里**必须自己摘**。
      createdPlayer.dispose();
      playerCanvas?.remove();
    };
  }, [material, container, store]);

  return store.session;
}
