/**
 * **播放台** —— 把**共享渲染器**（`@material/player`）挂到 DOM 上。
 *
 * ⚠️ **出画必须走共享渲染器**（R10 · `AGENTS.md` §7.2「不得另写一套离屏渲染」）：
 *   本组件只做三件事：① 建 Player → ② 定渲染尺寸 → ③ 出画 + 报就绪。
 *   **没有任何自绘逻辑**（不画人偶、不画线、不画阴影）。
 *
 * ⚠️ **就绪信号**：`onReady` 在**两帧 rAF 之后**才回调（确保这一帧真的被合成上屏）
 *   → parity 的截图工具等这个信号，**不许用固定 sleep 撞运气**。
 */
import { useEffect, useRef } from 'react';
import type { ReactElement } from 'react';

import type { DeviceTier, Material } from '@material/material/core/model';
import { createPlayer, createViewState, type CameraMode, type Player } from '@material/material/player';

import type { DepthCue, FigureForm } from '../app/params';

/** 渲染尺寸（像素）。 */
export interface StageSize {
  readonly width: number;
  readonly height: number;
}

/** 播放台的属性。 */
export interface StagePlayerProps {
  /** 运行时素材包。 */
  readonly material: Material;
  /** 人偶形态。 */
  readonly form: FigureForm;
  /** 机位。 */
  readonly camera: CameraMode;
  /** 设备档位。 */
  readonly tier: DeviceTier;
  /** 深度线索的层。 */
  readonly cues: readonly DepthCue[];
  /** 是否镜像。 */
  readonly mirror: boolean;
  /** 渲染尺寸（缺省 = 跟随容器）。 */
  readonly size?: StageSize;
  /** 起始时间（秒）。 */
  readonly initialTime: number;
  /** 就绪回调（**出画之后**、两帧 rAF 之后）。 */
  readonly onReady?: (player: Player) => void;
  /** 出错回调。 */
  readonly onError?: (error: unknown) => void;
}

/**
 * 等两帧 `requestAnimationFrame`（确保 WebGL 的这一帧已被合成上屏）。
 *
 * @returns 完成的 promise
 */
function nextPaint(): Promise<void> {
  return new Promise((resolve) => {
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        resolve();
      });
    });
  });
}

/**
 * 播放台（共享渲染器的宿主）。
 *
 * @param props 属性
 * @returns 元素
 */
export function StagePlayer(props: StagePlayerProps): ReactElement {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const onReadyRef = useRef(props.onReady);
  const onErrorRef = useRef(props.onError);
  onReadyRef.current = props.onReady;
  onErrorRef.current = props.onError;

  const { material, form, camera, tier, cues, mirror, size, initialTime } = props;
  // ⚠️ **依赖用**原始值**（不是对象身份）**：`size` 若是每次渲染新建的对象
  //   → effect 每次渲染都重跑 → **每次重跑都新建一个 Player** → 画布越积越多（画布孤儿）。
  const width = size?.width;
  const height = size?.height;

  useEffect(() => {
    const container = containerRef.current;
    if (container === null) return undefined;

    let disposed = false;
    let canvasElement: HTMLCanvasElement | undefined;
    try {
      const viewState = createViewState({ mirror, figure: form, depthCues: cues });
      const player = createPlayer({
        material,
        viewState,
        deviceTier: tier,
        view: { camera, aspect: 'auto', framing: 'auto' },
        container,
      });

      if (width !== undefined && height !== undefined) {
        // ⚠️ **先定尺寸再取画布** → canvas 的属性尺寸 = 请求的尺寸（不缩放）。
        player.setRenderSize(width, height);
        canvasElement = player.getCanvas();
        canvasElement.style.width = `${width}px`;
        canvasElement.style.height = `${height}px`;
      } else {
        const containerWidth = container.clientWidth;
        const containerHeight = container.clientHeight;
        if (containerWidth > 0 && containerHeight > 0) {
          player.setRenderSize(containerWidth, containerHeight);
        }
        canvasElement = player.getCanvas();
        canvasElement.style.width = '100%';
        canvasElement.style.height = '100%';

        // ⚠️ **容器尺寸变了 → 渲染尺寸跟着变**（构图是视口的纯函数 · 审计 AD5）。
        //   ⚠️ **只在「跟随容器」时观察**：固定尺寸时容器是被画布撑大的 →
        //   观察它会形成「画布变大 → 容器变大 → 再观察」的**自反馈循环**。
        const observer = new ResizeObserver(() => {
          if (disposed) return;
          const nextWidth = container.clientWidth;
          const nextHeight = container.clientHeight;
          if (nextWidth <= 0 || nextHeight <= 0) return;
          player.setRenderSize(nextWidth, nextHeight);
          player.renderAt(player.transport.time);
        });
        observer.observe(container);
      }

      player.renderAt(initialTime);

      void nextPaint().then(() => {
        if (disposed) return;
        onReadyRef.current?.(player);
      });

      return () => {
        disposed = true;
        // ⚠️ **画布孤儿**：共享层的 `dispose()` **不摘画布元素** → 宿主自己摘
        //   （否则每次重建都留下一张孤儿画布 · DOM 里无界增长 · **且不报错**）。
        player.dispose();
        canvasElement?.remove();
      };
    } catch (error) {
      onErrorRef.current?.(error);
      return undefined;
    }
  }, [material, form, camera, tier, cues, mirror, width, height, initialTime]);

  return <div className="stage" ref={containerRef} />;
}
