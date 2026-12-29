/**
 * **队形图编辑**（实施计划 **T25** · 工具端）的**纯逻辑**。
 *
 * ⚠️ **本仓没有 jsdom** → 组件本体渲染不出来 → **可测的那一半必须抽成纯函数**
 *   （与 `timeline-edit.ts` / `motion-edit.ts` 同款口径）。
 *
 * ⚠️ **方向是红线**（`AGENTS.md` §3.1）：`+Z`（舞台前方）画在图的**下方**、
 *   `+X`（角色左手）画在图的**右侧** → 屏幕上的 `+y`（向下）就是 `+z`，
 *   屏幕上的 `+x`（向右）就是 `+X` → **拖拽的方向与走位的方向同号**。
 *
 * ⚠️ **松手才提交**（计划 §7.9 / §9.4）：`mousemove` **不发请求** →
 *   拖拽期间只改**本地预览**，`finishFormationDrag` 才产出**提交载荷**。
 *
 * ⚠️ **「什么都没改」判「值」不判「档位」**（审计 **BY2 · P3** · 第七十六轮）→
 *   见 {@link isFormationDragUnchanged} 的 TSDoc（**注释与实现必须一致**）。
 *
 * ⚠️ **朝向落 8 点整数档**（计划 §9.4）→ 用**共享层**的 `formationFacingPointIndex`
 *   与 `formationFacingPointAngle`（**不许**自己算扇区）。
 *
 * ⚠️ **折线插值只有一份实现**：共享层的 `formationFramesFromKeyPoints`。
 */
import {
  formationFacingPointAngle,
  formationFacingPointIndex,
  formationFramesFromKeyPoints,
  upsertFormationKeyPoint,
} from '@material/material/tool';
import type { FormationKeyPoint } from '@material/material/player';

/** 拖拽的目标（**位置点**还是**朝向箭头**）。 */
export type FormationDragKind = 'position' | 'facing';

/** 一次拖拽的**会话**（**本地状态** · 不发请求）。 */
export interface FormationDragSession {
  /** 成员 id。 */
  readonly memberId: string;
  /** 拖的是位置点还是朝向箭头。 */
  readonly kind: FormationDragKind;
  /** 起始时刻（**秒**）。 */
  readonly time: number;
  /** 起始的走位横坐标（**米**）。 */
  readonly originX: number;
  /** 起始的走位纵深坐标（**米**）。 */
  readonly originZ: number;
  /** 起始的朝向角（**弧度**）。 */
  readonly originFacing: number;
}

/** 拖拽中的**本地预览**（**乐观更新** · 还没提交）。 */
export interface FormationDragPreview {
  /** 成员 id。 */
  readonly memberId: string;
  /** 新的走位横坐标（**米**）。 */
  readonly x: number;
  /** 新的走位纵深坐标（**米**）。 */
  readonly z: number;
  /** 新的朝向角（**弧度** · 已吸附到 8 点扇区中心）。 */
  readonly facing: number;
}

/** **松手**才产出的提交载荷。 */
export interface FormationDragCommit {
  /** 成员 id。 */
  readonly memberId: string;
  /** 拖拽起始的时刻（**秒**）—— 落关键点时用它。 */
  readonly time: number;
  /** 拖的是位置点还是朝向箭头。 */
  readonly kind: FormationDragKind;
  /** 新的走位横坐标（**米**）。 */
  readonly x: number;
  /** 新的走位纵深坐标（**米**）。 */
  readonly z: number;
  /** 新的朝向角（**弧度** · 8 点扇区中心）。 */
  readonly facing: number;
  /** 新的 8 点方位序号（0 ~ 7；0 → 1 点）。 */
  readonly facingIndex: number;
}

/** 队形编辑的**状态**（**纯数据**）。 */
export interface FormationEditState {
  /** 当前拖拽会话（没有则 `null`）。 */
  readonly drag: FormationDragSession | null;
  /** 拖拽中的本地预览（没有则 `null`）。 */
  readonly preview: FormationDragPreview | null;
  /** **松手**才有的提交载荷（没有则 `null`）。 */
  readonly commit: FormationDragCommit | null;
}

/** **空状态**。 */
export const EMPTY_FORMATION_EDIT_STATE: FormationEditState = {
  drag: null,
  preview: null,
  commit: null,
};

/**
 * **开始一次拖拽**（按下）。
 *
 * ⚠️ **这里不发任何请求**（请求只在**松手**时发）。
 *
 * @param memberId 成员 id
 * @param kind 拖拽目标
 * @param time 起始时刻（**秒**）
 * @param x 起始走位横坐标（**米**）
 * @param z 起始走位纵深坐标（**米**）
 * @param facing 起始朝向角（**弧度**）
 * @returns 新的状态
 */
export function startFormationDrag(
  memberId: string,
  kind: FormationDragKind,
  time: number,
  x: number,
  z: number,
  facing: number,
): FormationEditState {
  return {
    drag: { memberId, kind, time, originX: x, originZ: z, originFacing: facing },
    preview: null,
    commit: null,
  };
}

/**
 * **拖到某个屏幕坐标**（`mousemove`）—— **只改本地预览**。
 *
 * ⚠️ **不许在这里发请求**（计划 §7.9）：一次拖拽会触发**几十次** `mousemove`
 *   → 每次发一次请求 = 几十次落盘 → 素材库被拖垮、且**中途失败会留半改状态**。
 *
 * @param state 当前状态
 * @param pointerX 指针横坐标（**屏幕像素**）
 * @param pointerY 指针纵坐标（**屏幕像素**）
 * @param originPointerX 按下时的指针横坐标（**屏幕像素**）
 * @param originPointerY 按下时的指针纵坐标（**屏幕像素**）
 * @param metersPerPixel 每像素对应多少米（**由视口与舞台范围算出**）
 * @returns 新的状态（`commit` **仍然是 `null`**）
 */
export function dragFormationPointer(
  state: FormationEditState,
  pointerX: number,
  pointerY: number,
  originPointerX: number,
  originPointerY: number,
  metersPerPixel: number,
): FormationEditState {
  const drag = state.drag;
  if (drag === null) return state;
  const dx = (pointerX - originPointerX) * metersPerPixel;
  const dy = (pointerY - originPointerY) * metersPerPixel;
  if (drag.kind === 'position') {
    // ⚠️ **屏幕向下 = +Z**（非镜像俯视：+Z 在下）→ 拖动方向与走位方向**同号**。
    return {
      ...state,
      preview: {
        memberId: drag.memberId,
        x: drag.originX + dx,
        z: drag.originZ + dy,
        facing: drag.originFacing,
      },
    };
  }
  // ⚠️ **朝向箭头**：方向 = 从成员位置指向指针 → 屏幕方向 (dx, dy)
  // → 朝向角 = atan2(dx, dy)（屏幕 y 向下 → 与 `formationFacingDirection` 同口径）。
  const angle = Math.atan2(dx, dy);
  const index = formationFacingPointIndex(angle);
  return {
    ...state,
    preview: {
      memberId: drag.memberId,
      x: drag.originX,
      z: drag.originZ,
      facing: formationFacingPointAngle(index),
    },
  };
}

/**
 * **松手**（`mouseup`）—— **这时才产出提交载荷**。
 *
 * ⚠️ **一次没动过的拖拽 → 没有提交**（不许发一个「什么都没改」的请求）。
 * ⚠️ **「没动过」= 位移与朝向的**值**都没变**（审计 **BX6 · P3** · **BY2**）——
 *   零位移的 `pointermove` 也**不算改动**（值完全相同 → 白发一次请求 + 刷新 `updated_at`）。
 *
 * @param state 当前状态
 * @returns 新的状态（带 `commit`）
 */
/**
 * 这次拖拽**到底改没改**（**落盘载荷与原值逐字段相同** = 什么都没改）。
 *
 * ⚠️ **为什么要单独判**（审计 **BX6 · P3**）：「一次没动过的拖拽 → 没有提交」
 *   此前**只兑现了一半** —— 只判「有没有 `pointermove`」→ 一次**零位移**的
 *   `pointermove`（手抖 / 浏览器补一次事件）照样产出**值完全相同**的提交载荷
 *   → 「什么都没改」的请求被发了 → 还**刷新了 `updated_at`**（素材库「最近更新」被顶上去）。
 *
 * ⚠️ **朝向那一条判「值」，不判「档位」**（审计 **BY2 · P3** · 第七十六轮写死）：
 *   比的是「**预览的扇区中心角 == 原朝向角**」。
 *   - 零位移 + 原朝向**恰好在**扇区中心 → 载荷与原值相同 → **不提交** ✓
 *   - 零位移 + 原朝向**不在**扇区中心 → 预览被**吸附**到扇区中心 → 值**真的变了**
 *     → **提交**（这正是用户要的吸附）✓
 *   ⚠️ **判「档位」会静默丢弃一次真改动**：同扇区内拖动时档位不变 → 不提交
 *     → 用户的编辑**静默消失**（不报错、不提示）→ 那是**一次用户意图被丢掉**。
 *
 * @param drag 拖拽会话
 * @param preview 拖拽中的预览
 * @returns 位移与朝向的**值**都没变时为 `true`
 */
export function isFormationDragUnchanged(
  drag: FormationDragSession,
  preview: FormationDragPreview,
): boolean {
  const samePosition = preview.x === drag.originX && preview.z === drag.originZ;
  // ⚠️ **判「值」**（审计 **BY2 · P3**）：预览的朝向**恒为扇区中心角** → 与原朝向角
  //   逐值比较即可 → **不判档位**（判档位会静默丢弃一次「吸附到扇区中心」的真改动）。
  const sameFacing = preview.facing === drag.originFacing;
  return samePosition && sameFacing;
}

export function finishFormationDrag(state: FormationEditState): FormationEditState {
  const drag = state.drag;
  const preview = state.preview;
  if (drag === null || preview === null) {
    return { ...state, drag: null, preview: null };
  }
  // ⚠️ **什么都没改 → 不提交**（审计 **BX6 · P3**）：位移与朝向的**值**都没变
  //   → 产出的载荷**值完全相同** → 不许发那个「什么都没改」的请求（还会刷新 `updated_at`）。
  //   ⚠️ **判「值」不判「档位」**（审计 **BY2 · P3**）—— 见 {@link isFormationDragUnchanged}。
  if (isFormationDragUnchanged(drag, preview)) {
    return { ...state, drag: null, preview: null, commit: null };
  }
  return {
    drag: null,
    preview: null,
    commit: {
      memberId: drag.memberId,
      time: drag.time,
      kind: drag.kind,
      x: preview.x,
      z: preview.z,
      facing: preview.facing,
      facingIndex: formationFacingPointIndex(preview.facing),
    },
  };
}

/**
 * **清掉提交载荷**（提交完 / 放弃）。
 *
 * @param state 当前状态
 * @returns 新的状态
 */
export function clearFormationCommit(state: FormationEditState): FormationEditState {
  return { ...state, commit: null };
}

/**
 * **受影响的那一段帧**（关键点与**相邻关键点**之间的帧）。
 *
 * ⚠️ **为什么要算这一段**：拖一个关键点 → **它与邻居之间**的折线变了
 *   → 只有这一段的帧需要重算与落库（其余帧**一个字都不动**）。
 *
 * @param points 关键点（**按时间升序**）
 * @param time 被拖的关键点的时刻（**秒**）
 * @param fps 帧率
 * @param frameCount 整段帧数
 * @returns 帧区间（`startFrame` **闭** / `endFrame` **开** · 全局帧号）
 *
 * ⚠️ **半开**（审计 **BX4 · P3**）：落盘的帧 = `[startFrame, endFrame)` → **`endFrame` 那一帧不在内**
 *   （邻居关键点**自己那一帧**不动 · 它有自己的值）。
 *   → 文档口径与实现**必须一致**（此前这里写成**全闭**、实现却是半开 → 后人按全闭去理解会算错帧数）。
 */
export function formationAffectedFrames(
  points: readonly FormationKeyPoint[],
  time: number,
  fps: number,
  frameCount: number,
): { startFrame: number; endFrame: number } {
  const frame = Math.round(time * fps);
  const before = points.filter((point) => point.time < time);
  const after = points.filter((point) => point.time > time);
  const previous = before.length > 0 ? before[before.length - 1] : undefined;
  const next = after.length > 0 ? after[0] : undefined;
  const previousFrame = previous === undefined ? frame : Math.round(previous.time * fps);
  const nextFrame = next === undefined ? frame : Math.round(next.time * fps);
  const startFrame = Math.max(0, Math.min(previousFrame, frame));
  const endFrame = Math.min(frameCount, Math.max(nextFrame, frame) + 1);
  return { startFrame, endFrame };
}

/**
 * **把一次拖拽摊成逐帧的值**（**折线** · 共享层那一份实现）。
 *
 * @param points 关键点（**按时间升序**）
 * @param startFrame 起始**全局帧号**（闭）
 * @param endFrame 结束**全局帧号**（**开**）
 * @param fps 帧率
 * @returns 逐帧的走位与朝向
 */
export function formationFramesForCommit(
  points: readonly FormationKeyPoint[],
  startFrame: number,
  endFrame: number,
  fps: number,
): Array<{ frame: number; x: number; z: number; facing: number }> {
  return formationFramesFromKeyPoints(points, startFrame, endFrame, fps);
}

/**
 * **把一次拖拽落成关键点**（**插入 / 替换** · 共享层那一份实现）。
 *
 * @param points 现有关键点
 * @param memberId 成员 id
 * @param commit 提交载荷
 * @returns 新的关键点列表
 */
export function applyFormationCommitToKeyPoints(
  points: readonly FormationKeyPoint[],
  commit: FormationDragCommit,
): FormationKeyPoint[] {
  return upsertFormationKeyPoint(points, {
    time: commit.time,
    x: commit.x,
    z: commit.z,
    facing: commit.facing,
  });
}
