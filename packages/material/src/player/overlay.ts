/**
 * **Overlay** —— 宿主注入的图层（`实施方案.md` §4.5）。
 *
 * ⚠️ **本模块只定义接口与挂载机制**（T08 的边界）：
 *   · `JointHandleOverlay` / `MarkerHandleOverlay` 是**工具端专属** → 属 **T24**（`@material/tool`），
 *     **本层不得实现**，也**不得**依赖 `@material/material/tool`（`AGENTS.md` §4）。
 *   · `FacingArrowOverlay` / `PointPartOverlay` 是「工具端 + 产品端」共用 → 由**宿主**实现，
 *     本层只提供**挂载机制**与**上下文**。
 *
 * ⚠️ **共享层不做 UI 框架**（`AGENTS.md` §4）：Overlay 是**回调协议**，不是组件树。
 */
import * as THREE from 'three';

import type { Material as MaterialPackage, Vec3 } from '@material/material/core/model';

/** Overlay 所在的层（`scene` = 场景内；`overlay` = 画面之上）。 */
export type OverlayLayer = 'scene' | 'overlay';

/**
 * **Overlay 上下文** —— 宿主实现 Overlay 时能拿到的东西。
 */
export interface OverlayContext {
  /** 运行时素材包。 */
  readonly material: MaterialPackage;
  /** 当前时间（**秒**）。 */
  readonly time: number;
  /** 当前帧号。 */
  readonly frame: number;
  /** three.js 场景。 */
  readonly scene: THREE.Scene;
  /** three.js 相机。 */
  readonly camera: THREE.Camera;
  /** 视口尺寸（**像素**）。 */
  readonly viewport: { readonly width: number; readonly height: number };
  /**
   * 世界坐标 → 屏幕坐标（**像素**，左上原点）。
   *
   * @param world 世界坐标（米）
   * @returns 屏幕坐标 + 是否在相机前方
   */
  project(world: Vec3): { x: number; y: number; visible: boolean };
  /**
   * 屏幕坐标 → 世界坐标。
   *
   * @param x 屏幕横坐标（像素）
   * @param y 屏幕纵坐标（像素）
   * @param planeY 与哪个水平面求交（米；不给 = 取相机前方的点）
   * @returns 世界坐标（米）
   */
  unproject(x: number, y: number, planeY?: number): Vec3;
  /** 请求重画（宿主据此安排一帧）。 */
  requestRender(): void;
}

/**
 * **Overlay 协议** —— 全部回调**可选**。
 */
export interface Overlay {
  /** 唯一 id（移除 / 查询用）。 */
  readonly id: string;
  /** 所在的层。 */
  readonly layer: OverlayLayer;
  /** 同层内的顺序（**小的先画**；缺省 0）。 */
  readonly order?: number;
  /**
   * 挂载时调用一次。
   *
   * @param ctx 上下文
   */
  onAttach?(ctx: OverlayContext): void;
  /** 卸载时调用一次。 */
  onDetach?(): void;
  /**
   * 每帧调用（**宿主推进时间轴后**）。
   *
   * @param ctx 上下文
   */
  onUpdate?(ctx: OverlayContext): void;
  /**
   * 指针按下（宿主从 canvas 转发）。
   *
   * @param e 指针事件
   * @param ctx 上下文
   */
  onPointerDown?(e: PointerEvent, ctx: OverlayContext): void;
  /**
   * 指针移动（宿主从 canvas 转发）。
   *
   * @param e 指针事件
   * @param ctx 上下文
   */
  onPointerMove?(e: PointerEvent, ctx: OverlayContext): void;
  /**
   * 指针抬起（宿主从 canvas 转发）。
   *
   * @param e 指针事件
   * @param ctx 上下文
   */
  onPointerUp?(e: PointerEvent, ctx: OverlayContext): void;
  /**
   * 键盘按下（宿主从窗口转发）。
   *
   * @param e 键盘事件
   * @param ctx 上下文
   */
  onKeyDown?(e: KeyboardEvent, ctx: OverlayContext): void;
}

/**
 * **Overlay 宿主**（挂载机制）—— 负责排序、挂载 / 卸载与事件转发。
 */
export interface OverlayHost {
  /**
   * 挂载一个 Overlay（同 id 的先卸载旧的）。
   *
   * @param overlay Overlay
   */
  add(overlay: Overlay): void;
  /**
   * 卸载一个 Overlay。
   *
   * @param id Overlay id
   */
  remove(id: string): void;
  /**
   * 查一个 Overlay。
   *
   * @param id Overlay id
   * @returns Overlay（没有则是 `undefined`）
   */
  get(id: string): Overlay | undefined;
  /** 当前挂载的 Overlay（**按绘制顺序**）。 */
  list(): readonly Overlay[];
  /**
   * 全部卸载（释放时调用）。
   */
  detachAll(): void;
  /**
   * 把事件转发给 Overlay（**按绘制顺序**）。
   *
   * @param kind 事件种类
   * @param event 原始事件
   * @param ctx 上下文
   */
  forward(kind: 'pointerdown' | 'pointermove' | 'pointerup' | 'keydown', event: Event, ctx: OverlayContext): void;
}

/**
 * 创建 Overlay 宿主。
 *
 * ⚠️ **绘制顺序**：`scene` 层在前、`overlay` 层在后；同层按 `order`（小的先）、再按 id。
 *
 * @returns Overlay 宿主
 */
export function createOverlayHost(): OverlayHost {
  const overlays: Overlay[] = [];

  /** 排序（**稳定**；id 兜底 → 同层同 order 时也有确定的顺序）。 */
  function sorted(): Overlay[] {
    return [...overlays].sort((a, b) => {
      if (a.layer !== b.layer) return a.layer === 'scene' ? -1 : 1;
      const orderA = a.order ?? 0;
      const orderB = b.order ?? 0;
      if (orderA !== orderB) return orderA - orderB;
      return a.id < b.id ? -1 : a.id > b.id ? 1 : 0;
    });
  }

  return {
    add(overlay: Overlay): void {
      const existing = overlays.find((item) => item.id === overlay.id);
      if (existing !== undefined) {
        existing.onDetach?.();
        overlays.splice(overlays.indexOf(existing), 1);
      }
      overlays.push(overlay);
    },
    remove(id: string): void {
      const index = overlays.findIndex((item) => item.id === id);
      if (index < 0) return;
      const overlay = overlays[index];
      overlays.splice(index, 1);
      overlay?.onDetach?.();
    },
    get(id: string): Overlay | undefined {
      return overlays.find((item) => item.id === id);
    },
    list(): readonly Overlay[] {
      return sorted();
    },
    detachAll(): void {
      for (const overlay of overlays) overlay.onDetach?.();
      overlays.length = 0;
    },
    forward(
      kind: 'pointerdown' | 'pointermove' | 'pointerup' | 'keydown',
      event: Event,
      ctx: OverlayContext,
    ): void {
      for (const overlay of sorted()) {
        if (kind === 'pointerdown') {
          overlay.onPointerDown?.(event as PointerEvent, ctx);
        } else if (kind === 'pointermove') {
          overlay.onPointerMove?.(event as PointerEvent, ctx);
        } else if (kind === 'pointerup') {
          overlay.onPointerUp?.(event as PointerEvent, ctx);
        } else {
          overlay.onKeyDown?.(event as KeyboardEvent, ctx);
        }
      }
    },
  };
}

/**
 * 世界坐标 → 屏幕坐标（**纯计算**：只依赖相机与视口尺寸）。
 *
 * @param camera 相机
 * @param viewport 视口尺寸（像素）
 * @param world 世界坐标（米）
 * @returns 屏幕坐标（像素）+ 是否在相机前方
 */
export function projectToScreen(
  camera: THREE.Camera,
  viewport: { width: number; height: number },
  world: Vec3,
): { x: number; y: number; visible: boolean } {
  const vector = new THREE.Vector3(world.x, world.y, world.z);
  camera.updateMatrixWorld();
  vector.project(camera);
  const visible = vector.z >= -1 && vector.z <= 1;
  return {
    x: (vector.x * 0.5 + 0.5) * viewport.width,
    y: (-vector.y * 0.5 + 0.5) * viewport.height,
    visible,
  };
}

/**
 * 屏幕坐标 → 世界坐标（**纯计算**）。
 *
 * @param camera 相机
 * @param viewport 视口尺寸（像素）
 * @param x 屏幕横坐标（像素）
 * @param y 屏幕纵坐标（像素）
 * @param planeY 与哪个水平面求交（米；不给 = 取相机前方 1 米处的点）
 * @returns 世界坐标（米）
 */
export function unprojectFromScreen(
  camera: THREE.Camera,
  viewport: { width: number; height: number },
  x: number,
  y: number,
  planeY?: number,
): Vec3 {
  camera.updateMatrixWorld();
  const ndc = new THREE.Vector3(
    (x / viewport.width) * 2 - 1,
    -(y / viewport.height) * 2 + 1,
    0.5,
  );
  ndc.unproject(camera);
  if (planeY === undefined) {
    return { x: ndc.x, y: ndc.y, z: ndc.z };
  }
  // 与水平面 y = planeY 求交。
  const origin = camera.position;
  const direction = ndc.clone().sub(origin);
  if (Math.abs(direction.y) < 1e-9) {
    return { x: ndc.x, y: planeY, z: ndc.z };
  }
  const t = (planeY - origin.y) / direction.y;
  return {
    x: origin.x + direction.x * t,
    y: planeY,
    z: origin.z + direction.z * t,
  };
}
