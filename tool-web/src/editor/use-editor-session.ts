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
 */
import { useCallback, useEffect, useState } from 'react';
import type { Material } from '@material/material/core/model';
import {
  createPlayer,
  createTransport,
  frameAt,
  type CameraMode,
  type Player,
  type Transport,
} from '@material/material/player';

import { createHostClock } from './clock';

/** **编辑台会话**（界面各面板共享的那一份）。 */
export interface EditorSession {
  /** 时间轴（**宿主驱动** · 唯一的时间来源）。 */
  readonly transport: Transport;
  /** 人偶渲染器（**共享渲染器** · R10）。 */
  readonly player: Player;
  /** 当前**全局帧号**（由共享层 `frameAt` 换算）。 */
  readonly frame: number;
  /** 帧率（帧/秒）。 */
  readonly fps: number;
  /** 总帧数。 */
  readonly frameCount: number;
  /** 时长（**秒**）。 */
  readonly duration: number;
  /** 是否在播。 */
  readonly playing: boolean;
  /** 当前机位。 */
  readonly camera: CameraMode;
  /** 播放 / 暂停。 */
  toggle(): void;
  /** 定位到某个时间（**秒**）。 */
  seek(timeSeconds: number): void;
  /** 改机位（**人偶画布**用；队形图的方向**不受**它影响）。 */
  setCamera(camera: CameraMode): void;
}

/**
 * 建（并维护）编辑台会话。
 *
 * ⚠️ **会话的生命周期 = 素材 + 画布容器**：两者任一换掉 → **重建**（旧的停掉）
 *   → 播放器**不会**拿着上一份素材继续画。
 *
 * @param material 运行时素材包（**没加载出来时是 `null`**）
 * @param container 画布容器（**DOM 就位后才有**）
 * @returns 会话（**还没就绪时是 `null`**）
 */
export function useEditorSession(
  material: Material | null,
  container: HTMLElement | null,
): EditorSession | null {
  const [transport, setTransport] = useState<Transport | null>(null);
  const [player, setPlayer] = useState<Player | null>(null);
  const [frame, setFrame] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [camera, setCameraState] = useState<CameraMode>('front');

  useEffect(() => {
    if (material === null || container === null) {
      setTransport(null);
      setPlayer(null);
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
    setTransport(createdTransport);
    setPlayer(createdPlayer);

    const unsubscribePlay = createdTransport.on('play', () => setPlaying(true));
    const unsubscribePause = createdTransport.on('pause', () => setPlaying(false));

    // ⚠️ **宿主驱动的唯一时钟**：rAF → tick(dt) → renderAt(t)。
    const clock = createHostClock((dtSeconds) => {
      createdTransport.tick(dtSeconds);
      const now = createdTransport.time;
      createdPlayer.renderAt(now);
      const nextFrame = frameAt(now, createdTransport.fps, material.choreo.frame_count);
      // ⚠️ **只在帧号真的变了时才 setState**（每帧都 set → 整棵界面每帧重渲染）。
      setFrame((previous) => (previous === nextFrame ? previous : nextFrame));
    });
    clock.start();

    return () => {
      clock.stop();
      unsubscribePlay();
      unsubscribePause();
      setTransport(null);
      setPlayer(null);
    };
  }, [material, container]);

  const toggle = useCallback((): void => {
    transport?.toggle();
  }, [transport]);

  const seek = useCallback(
    (timeSeconds: number): void => {
      transport?.seek(timeSeconds, { snap: true });
    },
    [transport],
  );

  const setCamera = useCallback(
    (next: CameraMode): void => {
      setCameraState(next);
      player?.setView({ camera: next });
    },
    [player],
  );

  if (transport === null || player === null) return null;

  return {
    transport,
    player,
    frame,
    fps: transport.fps,
    frameCount: material?.choreo.frame_count ?? 0,
    duration: transport.duration,
    playing,
    camera,
    toggle,
    seek,
    setCamera,
  };
}
