/**
 * **关节手柄 overlay**（实施计划 **T24** · `@material/tool`）—— 命中测试 / 拖拽回调。
 *
 * ⚠️ **为什么住在 `@material/tool`**（`AGENTS.md` §4）：关节手柄是**工具端专属**代码
 *   → 放进 core / player 会把「只有工具端才用的分支」带进共享层（明令禁止）。
 *
 * ⚠️ **屏幕投影复用 player 的实现**（`projectToScreen` / `unprojectFromScreen`）
 *   → **一份投影代码**（R10：工具所见 = 用户所见）→ 不另写一份矩阵运算。
 * ⚠️ **挂载机制复用 player 的 `createOverlayHost`** → 同 id 的先卸载旧的、按顺序转发事件。
 *
 * ⚠️ **动画状态一律由 `t` 推导**：手柄位置取自 `ctx.frame`（宿主推进时间轴后的当前帧），
 *   本模块**不读时钟、不累加**。
 *
 * ⚠️ **颜色由宿主注入**（R8 / `AGENTS.md` §4）：本模块**不画**、**不写死**任何色值。
 *
 * 红线（`AGENTS.md` §4）：本文件不读时钟、不发网络、不持久化。
 */
import {
  createOverlayHost,
  projectToScreen,
  unprojectFromScreen,
  type Overlay,
  type OverlayContext,
  type OverlayHost,
  type OverlayLayer,
} from '@material/material/player';
import type { FullTrackView, Vec3 } from '@material/material/core/model';

/** 命中半径的缺省值（**像素**）。 */
const DEFAULT_HIT_RADIUS_PX = 12;

/** 手柄视觉半径的缺省值（**像素**）—— 供宿主画手柄用。 */
const DEFAULT_HANDLE_RADIUS_PX = 6;

/**
 * 一个关节手柄的**屏幕位置**。
 */
export interface JointHandleScreenPosition {
  /** 关节号（0 ~ 18）。 */
  readonly jointIndex: number;
  /** 关节名（来自骨架元信息）。 */
  readonly jointName: string;
  /** 屏幕横坐标（**像素**，左上原点）。 */
  readonly x: number;
  /** 屏幕纵坐标（**像素**，左上原点）。 */
  readonly y: number;
  /** 是否在相机前方。 */
  readonly visible: boolean;
}

/**
 * **关节手柄 overlay** 的配置。
 */
export interface JointHandleOverlayOptions {
  /** 目标轨道（**full 轨** —— 只有它有关节）。 */
  readonly track: FullTrackView;
  /** overlay id（同一宿主内唯一；缺省 = `tool.joint-handle`）。 */
  readonly id?: string;
  /** 命中半径（**像素**；缺省 12）。 */
  readonly hitRadiusPx?: number;
  /** 手柄视觉半径（**像素**；缺省 6）—— 供宿主画手柄用。 */
  readonly handleRadiusPx?: number;
  /** 命中一个手柄（选中）。 */
  readonly onPick?: (jointIndex: number) => void;
  /** 拖拽开始。 */
  readonly onDragStart?: (jointIndex: number) => void;
  /** 拖拽中（位置已按拖拽平面求交）。 */
  readonly onDrag?: (jointIndex: number, position: Vec3) => void;
  /** 拖拽结束（**提交**）。 */
  readonly onDragEnd?: (jointIndex: number, position: Vec3) => void;
}

/**
 * **关节手柄 overlay**（工具端专属）。
 */
export interface JointHandleOverlay extends Overlay {
  /** 当前所有手柄的屏幕位置（**像素**）。 */
  readonly handlePositions: () => readonly JointHandleScreenPosition[];
  /**
   * **命中测试**（纯计算）：屏幕坐标 → 最近的关节号（没有则 `undefined`）。
   *
   * @param x 屏幕横坐标（**像素**）
   * @param y 屏幕纵坐标（**像素**）
   * @returns 命中的关节号
   */
  readonly hitTest: (x: number, y: number) => number | undefined;
  /** 当前被拖拽的关节号（没有则 `undefined`）。 */
  readonly draggingJoint: number | undefined;
  /** 手柄视觉半径（**像素**）—— 供宿主画手柄用。 */
  readonly handleRadiusPx: number;
  /** 挂载到宿主（**用 player 的 `createOverlayHost` 机制**）。 */
  readonly mount: (host: OverlayHost) => void;
  /** 从宿主卸载。 */
  readonly unmount: () => void;
}

class JointHandleOverlayImpl implements JointHandleOverlay {
  readonly id: string;
  readonly layer: OverlayLayer = 'overlay';
  readonly order = 100;

  private readonly options: JointHandleOverlayOptions;
  private readonly hitRadiusPx: number;
  private positions: JointHandleScreenPosition[] = [];
  private dragging: number | undefined = undefined;
  private host: OverlayHost | undefined = undefined;

  constructor(options: JointHandleOverlayOptions) {
    this.options = options;
    this.id = options.id ?? 'tool.joint-handle';
    this.hitRadiusPx = options.hitRadiusPx ?? DEFAULT_HIT_RADIUS_PX;
  }

  /** 手柄视觉半径（**像素**）—— 供宿主画手柄用。 */
  get handleRadiusPx(): number {
    return this.options.handleRadiusPx ?? DEFAULT_HANDLE_RADIUS_PX;
  }

  mount(host: OverlayHost): void {
    this.host = host;
    host.add(this);
  }

  unmount(): void {
    this.host?.remove(this.id);
    this.host = undefined;
    this.dragging = undefined;
  }

  handlePositions(): readonly JointHandleScreenPosition[] {
    return this.positions;
  }

  get draggingJoint(): number | undefined {
    return this.dragging;
  }

  hitTest(x: number, y: number): number | undefined {
    let best: number | undefined = undefined;
    let bestDistance = Number.POSITIVE_INFINITY;
    for (const position of this.positions) {
      if (!position.visible) continue;
      const dx = position.x - x;
      const dy = position.y - y;
      const distance = Math.sqrt(dx * dx + dy * dy);
      if (distance > this.hitRadiusPx) continue;
      if (distance < bestDistance) {
        bestDistance = distance;
        best = position.jointIndex;
      }
    }
    return best;
  }

  onAttach(ctx: OverlayContext): void {
    this.computePositions(ctx);
  }

  onUpdate(ctx: OverlayContext): void {
    this.computePositions(ctx);
  }

  onDetach(): void {
    this.dragging = undefined;
    this.positions = [];
  }

  onPointerDown(event: PointerEvent, _ctx: OverlayContext): void {
    const hit = this.hitTest(event.offsetX, event.offsetY);
    if (hit === undefined) return;
    this.dragging = hit;
    this.options.onPick?.(hit);
    this.options.onDragStart?.(hit);
  }

  onPointerMove(event: PointerEvent, ctx: OverlayContext): void {
    if (this.dragging === undefined) return;
    const position = this.worldAt(event, ctx);
    this.options.onDrag?.(this.dragging, position);
  }

  onPointerUp(event: PointerEvent, ctx: OverlayContext): void {
    if (this.dragging === undefined) return;
    const joint = this.dragging;
    this.dragging = undefined;
    this.options.onDragEnd?.(joint, this.worldAt(event, ctx));
  }

  /**
   * 屏幕坐标 → 世界坐标（**拖拽平面 = 该关节当前的高度**）。
   *
   * ⚠️ **为什么锁定 Y**：拖拽平面固定在关节的高度上 → 拖出来的位置**不改变接地**
   *   （接地由 `hip_height(t)` 负责 · `AGENTS.md` §3.1）。
   *
   * @param event 指针事件（**画布局部坐标**）
   * @param ctx overlay 上下文
   * @returns 世界坐标（**米**）
   */
  private worldAt(event: PointerEvent, ctx: OverlayContext): Vec3 {
    const planeY = this.jointHeight(ctx.frame);
    return unprojectFromScreen(
      ctx.camera,
      ctx.viewport,
      event.offsetX,
      event.offsetY,
      planeY,
    );
  }

  /** 该关节当前的高度（**米**）；帧不在轨内时取 0。 */
  private jointHeight(frame: number): number {
    const joint = this.dragging;
    if (joint === undefined) return 0;
    try {
      return this.options.track.getPosition(frame, joint).y;
    } catch {
      return 0;
    }
  }

  /** 逐帧重算手柄的屏幕位置（**由 `ctx.frame` 推导** → 动画状态不累加）。 */
  private computePositions(ctx: OverlayContext): void {
    const track = this.options.track;
    const names = track.skeleton.joint_names;
    const next: JointHandleScreenPosition[] = [];
    for (let joint = 0; joint < track.jointCount; joint += 1) {
      let world: Vec3;
      try {
        world = track.getPosition(ctx.frame, joint);
      } catch {
        // 帧不在该轨的范围内 → 这一帧没有手柄（不是错误）。
        continue;
      }
      const screen = projectToScreen(ctx.camera, ctx.viewport, world);
      next.push({
        jointIndex: joint,
        jointName: names[joint] ?? String(joint),
        x: screen.x,
        y: screen.y,
        visible: screen.visible,
      });
    }
    this.positions = next;
  }
}

/**
 * 建一个**关节手柄 overlay**（工具端专属）。
 *
 * @param options 配置
 * @returns overlay
 */
export function createJointHandleOverlay(options: JointHandleOverlayOptions): JointHandleOverlay {
  return new JointHandleOverlayImpl(options);
}

/**
 * 建一个**关节手柄宿主**（**用 player 的 `createOverlayHost`** —— 挂载机制只有一份）。
 *
 * @returns overlay 宿主
 */
export function createJointHandleHost(): OverlayHost {
  return createOverlayHost();
}
