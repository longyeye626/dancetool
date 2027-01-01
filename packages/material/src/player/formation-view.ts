/**
 * **俯视队形图**（实施计划 **T25** · `@material/player`）—— **唯一的绘制实现**。
 *
 * ⚠️ **R10：一份实现，三个消费者**（工具标注台 / 导出 `formation.png` / 产品端分享卡片）
 *   → **只许有这一个 `drawFormation`** → **不许**在 tool-web 里另画一份
 *   （各画一套 = 方位文案与箭头打架，且**不报错**）。
 *
 * ⚠️ **方向是红线**（`实施方案.md` §3.1 + 计划 §9.2）：
 *   俯视 = **正上方俯视、非镜像**视图；
 *   `+Z`（舞台前方 / 观众侧）画在图的**下方**，`+X`（角色左手方向）画在图的**右侧**
 *   → 于是 **1 点在正下、3 点在正左、5 点在正上、7 点在正右**。
 *   ⚠️ **图像像素 y 轴向下、舞台 z 轴向前** → **必须翻转**（计划 §9.7 的坑）
 *   → 上下颠倒**不报错**（图看着还挺像回事）→ 只能靠**方向用例**钉死。
 *
 * ⚠️ **8 点方位来自 core 的原语**（`facingIndex` / `FACING_8_LABELS`）
 *   → **不许**在本文件手抄一份角度表（两份定义迟早分叉 → 同一个角度两处给出不同点位）。
 *
 * ⚠️ **红线**（`AGENTS.md` §4）：本文件**不画**写死的色值 / 线宽 / 字号
 *   （颜色与线宽来自 `presentation` · 计划 §9.3）· **不读时钟** · **不发网络** · **不持久化**。
 */
import {
  FACING_8_LABELS,
  facingIndex,
  normalizeFacing,
  type ThemeColors,
} from '@material/material/core/model';

import { PlayerError } from './errors.js';
import type { ResolvedPresentation } from './presentation.js';

/** 舞台的横向范围（**米** · `AGENTS.md` §3.1）。 */
export const FORMATION_STAGE_X_RANGE_M = { min: -3.0, max: 3.0 } as const;

/** 舞台的纵深范围（**米** · `AGENTS.md` §3.1）。 */
export const FORMATION_STAGE_Z_RANGE_M = { min: -4.0, max: 4.0 } as const;

/** 一维的舞台范围（**米**）。 */
export interface FormationStageAxis {
  /** 最小值（**米**）。 */
  readonly min: number;
  /** 最大值（**米**）。 */
  readonly max: number;
}

/** 舞台平面范围（**米**）。 */
export interface FormationStageBounds {
  /** 横向（`+X` = 角色左手方向 → 画在图的**右侧**）。 */
  readonly x: FormationStageAxis;
  /** 纵深（`+Z` = 舞台前方 → 画在图的**下方**）。 */
  readonly z: FormationStageAxis;
}

/** **缺省的舞台范围**（=`AGENTS.md` §3.1 的契约值）。 */
export const DEFAULT_FORMATION_STAGE_BOUNDS: FormationStageBounds = {
  x: { min: FORMATION_STAGE_X_RANGE_M.min, max: FORMATION_STAGE_X_RANGE_M.max },
  z: { min: FORMATION_STAGE_Z_RANGE_M.min, max: FORMATION_STAGE_Z_RANGE_M.max },
};

/**
 * **队形图专用的呈现参数**（**全部由调用方注入** · 计划 §9.3）。
 *
 * ⚠️ **为什么单独一个类型**：`ResolvedPresentation` 里**没有字号**
 *   （R8：渲染参数不进包；字号是**渲染器**的事）→ 队形图要写字（成员标签 / 8 点文案）
 *   → 字号也**不许**在共享层写死 → 由**调用方**（宿主）给。
 *   → 三个消费者**用同一个 `resolveFormationPresentation`** → 必然一致。
 */
export interface FormationPresentation {
  /** 主线宽（**绝对 px**）—— 成员点 / 朝向箭头 / 事件标记。 */
  readonly strokeWidthPx: number;
  /** 网格线宽（**绝对 px**）。 */
  readonly gridStrokeWidthPx: number;
  /** 字号（**px**）。 */
  readonly fontSizePx: number;
  /** 颜色（**来自主题调色板** · 渲染器不写死）。 */
  readonly colors: ThemeColors;
}

/**
 * 从**已解析的呈现参数**推出**队形图专用**的呈现参数。
 *
 * ⚠️ **三个消费者都调它**（工具标注台 / 导出 / 产品端）→ 字号与线宽**必然一致**
 *   → 「工具端队形图与 `formation.png` 像素级一致」不是靠约定，是靠**同一份推导**。
 *
 * @param resolved 已解析的呈现参数（`resolvePresentation` 的产物）
 * @returns 队形图专用呈现参数
 */
export function resolveFormationPresentation(
  resolved: ResolvedPresentation,
): FormationPresentation {
  return {
    strokeWidthPx: resolved.strokeWidthPx,
    gridStrokeWidthPx: resolved.strokeWidthPx / 2,
    fontSizePx: resolved.strokeWidthPx * 3,
    colors: resolved.colors,
  };
}

/** 俯视队形图上的**一个成员**（**只带身份**，位置来自 root 轨）。 */
export interface FormationMember {
  /** 成员 id（对应 `choreo.tracks[].member_id`）。 */
  readonly memberId: string;
  /** 显示用的名字（缺省 = 成员 id）。 */
  readonly label?: string;
}

/** 队形的一个**关键点**（**折线**上的一个点）。 */
export interface FormationKeyPoint {
  /** 时间（**秒**）。 */
  readonly time: number;
  /** 走位横坐标（**米** · `+X` = 角色左手方向）。 */
  readonly x: number;
  /** 走位纵深坐标（**米** · `+Z` = 舞台前方）。 */
  readonly z: number;
  /** 朝向角（**弧度**；0 = +Z，正值 = 俯视逆时针）。 */
  readonly facing: number;
}

/** 某成员的**走位轨**（**关键点**序列 · 中间线性插值）。 */
export interface FormationRootTrack {
  /** 成员 id。 */
  readonly memberId: string;
  /** 关键点（**按时间升序**）。 */
  readonly points: readonly FormationKeyPoint[];
}

/** 一个**队形变化点**（时间 + 备注）。 */
export interface FormationEvent {
  /** 时间（**秒**）。 */
  readonly time: number;
  /** 备注（**可选**）。 */
  readonly note?: string;
}

/** `drawFormation` 的参数。 */
export interface FormationViewOptions {
  /** 成员（**顺序 = 绘制顺序**）。 */
  readonly members: readonly FormationMember[];
  /** 各成员的走位轨。 */
  readonly rootTracks: readonly FormationRootTrack[];
  /** 队形变化点（**标在图底部的时间带上**）。 */
  readonly formationEvents: readonly FormationEvent[];
  /** 当前时刻（**秒**）—— 队形图与 3D 视图**共用同一个 `t`**。 */
  readonly time: number;
  /** 呈现参数（**颜色 / 线宽 / 字号**全部来自它）。 */
  readonly presentation: FormationPresentation;
  /**
   * **底色**（**可选** · **宿主注入** · 共享层**不许写死**）。
   *
   * ⚠️ **为什么要有它**（审计 **CB2 · P3**）：`formation.png` 原本是**透明底**
   *   → 消费端把它放到**白底**上 → 深色主题的**近白前景**（`figure` 色）对白底只有 **1.21:1**
   *   → **人偶与成员名整体消失**（且**不报错**）。
   * → 现在由**宿主**把底色注入进来（**取自 `resolvePresentation` 的调色板** · R8）
   *   → 画布**不透明** → 分享卡片上**看得见**。
   *
   * ⚠️ **不给就不填**（**保持旧行为**）：别的消费者（产品端分享卡片自己合成底色）不受影响。
   */
  readonly background?: string;
  /** 画布尺寸（**像素**）；缺省 = 从 `ctx.canvas` 读。 */
  readonly viewport?: { readonly width: number; readonly height: number };
  /** 舞台范围（**米**）；缺省 = 契约值。 */
  readonly stageBounds?: FormationStageBounds;
}

/**
 * **画一个 2D 上下文**要用的**最小接口**。
 *
 * ⚠️ **为什么不用 `CanvasRenderingContext2D`**：本仓**没有 jsdom** → 单测拿不出真的
 *   `CanvasRenderingContext2D` → 判据只能落在**「假 ctx 记录调用」**上
 *   → 这里声明**结构化的最小面** → 真的 ctx **可以**传进来（结构兼容）。
 */
export interface FormationCanvasContext {
  save(): void;
  restore(): void;
  beginPath(): void;
  closePath(): void;
  moveTo(x: number, y: number): void;
  lineTo(x: number, y: number): void;
  arc(x: number, y: number, radius: number, startAngle: number, endAngle: number): void;
  stroke(): void;
  fill(): void;
  fillText(text: string, x: number, y: number): void;
  setLineDash?(segments: readonly number[]): void;
  /** 描边色（**由调用方的 presentation 给**）。 */
  strokeStyle: unknown;
  /** 填充色（**由调用方的 presentation 给**）。 */
  fillStyle: unknown;
  /** 线宽（**绝对 px** · 由 presentation 给）。 */
  lineWidth: number;
  /** 字体（**由 presentation 给字号**）。 */
  font: string;
  /** 文字对齐（可选）。 */
  textAlign?: string;
  /** 文字基线（可选）。 */
  textBaseline?: string;
}

/** **归一化坐标**（0 ~ 1；`py` 向下增长 = **+Z 在下**）。 */
export interface FormationProjection {
  /** 横向位置（0 = 最左 = `-X`，1 = 最右 = `+X`）。 */
  readonly px: number;
  /** 纵向位置（0 = 最上 = `-Z`，1 = 最下 = `+Z`）。 */
  readonly py: number;
  /**
   * **这个位置是不是越界**（**越界 → 被夹到画面边缘**）。
   *
   * ⚠️ **为什么要有它**（审计 **BX5 · P3**）：越界的走位（写坏 / 单位错 / 量纲错）
   *   被 `clamp01` **夹到画面边缘** → 「人在贴边站着」看起来还挺像回事
   *   → **错误数据被画成正常画面**，且**不报错、不告警**。
   * → 这里**只给信号**（绘制口径**不变** · 本轮不必改画法）→ 由**调用方**决定
   *   画「越界标记」还是至少在工具端提示一句。
   */
  readonly clamped: boolean;
}

/**
 * 把一个数夹到 `[0, 1]`。
 *
 * @param value 待夹的值
 * @returns 夹取后的值
 */
function clamp01(value: number): number {
  if (!Number.isFinite(value)) return 0;
  if (value < 0) return 0;
  if (value > 1) return 1;
  return value;
}

/**
 * 把**舞台世界坐标**换算成**俯视图归一化坐标**。
 *
 * ⚠️ **非镜像**（`AGENTS.md` §3.1）：`+X` → **右**、`+Z` → **下**
 *   → 1 点在正下、3 点在正左、5 点在正上、7 点在正右。
 *   镜像了 → 8 点方位整体对调、且**不报错**。
 *
 * ⚠️ **y 轴翻转**（计划 §9.7）：图像像素 y 轴**向下**、舞台 z 轴**向前**
 *   → `py` 必须随 `z` **增大**（去掉这个翻转 = 队形图上下颠倒，且**不报错**）。
 *
 * @param x 走位横坐标（**米**）
 * @param z 走位纵深坐标（**米**）
 * @param bounds 舞台范围（**米**；缺省 = 契约值）
 * @returns 归一化坐标
 */
export function projectStageToFormation(
  x: number,
  z: number,
  bounds: FormationStageBounds = DEFAULT_FORMATION_STAGE_BOUNDS,
): FormationProjection {
  const px = (x - bounds.x.min) / (bounds.x.max - bounds.x.min);
  const py = (z - bounds.z.min) / (bounds.z.max - bounds.z.min);
  // ⚠️ **越界信号**（审计 **BX5 · P3**）：夹取**不拦下**这件事 → 把它**标出来**。
  const clamped = !isWithinStage(x, z, bounds);
  return { px: clamp01(px), py: clamp01(py), clamped };
}

/**
 * 某个走位**在不在舞台范围内**（**米**）。
 *
 * ⚠️ **越界不是「画边上」**（审计 **BX5 · P3**）：越界说明**数据有问题**
 *   （写坏 / 单位错 / 量纲错 / 坐标系搞反）→ 调用方**必须能发现**它
 *   → 本函数是那一份**判定**（与 `projectStageToFormation` 的 `clamped` **同一口径**）。
 *
 * @param x 走位横坐标（**米**）
 * @param z 走位纵深坐标（**米**）
 * @param bounds 舞台范围（**米**；缺省 = 契约值）
 * @returns 在范围内时为 `true`
 */
export function isWithinStage(
  x: number,
  z: number,
  bounds: FormationStageBounds = DEFAULT_FORMATION_STAGE_BOUNDS,
): boolean {
  if (!Number.isFinite(x) || !Number.isFinite(z)) return false;
  return x >= bounds.x.min && x <= bounds.x.max && z >= bounds.z.min && z <= bounds.z.max;
}

/**
 * 朝向角 → **屏幕方向**（单位向量；**屏幕坐标** · y 向下）。
 *
 * ⚠️ **公式来自 `AGENTS.md` §3.1 的旋转式**：前向量 `(0, 0, 1)` 绕 Y 轴转 `θ`
 *   → `(sin θ, 0, cos θ)` → 屏幕 x = `sin θ`、屏幕 y = `cos θ`
 *   → `facing = 0` → `(0, 1)` = **正下** = **1 点** ✓
 *   → `facing = −π/2` → `(−1, 0)` = **正左** = **3 点** ✓
 *   → `facing = π` → `(0, −1)` = **正上** = **5 点** ✓
 *   → `facing = +π/2` → `(1, 0)` = **正右** = **7 点** ✓
 *
 * ⚠️ **不是角度表**（本文件**不许**手抄 8 个角）→ 公式 + core 的 `facingIndex` 说了算。
 *
 * @param facing 朝向角（**弧度**）
 * @returns 屏幕方向单位向量
 */
export function formationFacingDirection(facing: number): { readonly x: number; readonly y: number } {
  return { x: Math.sin(facing), y: Math.cos(facing) };
}

/**
 * 读某时刻的**8 点方位文案**（**core 的原语** · 不在本文件手抄表）。
 *
 * @param facing 朝向角（**弧度**）
 * @returns 8 点方位文案（如 `1点`）
 */
export function formationFacingLabel(facing: number): string {
  const label = FACING_8_LABELS[facingIndex(facing)];
  if (label === undefined) {
    // 不可达：`facingIndex` 的返回值恒在 0 ~ 7 —— 这里只是让 TS 收窄。
    throw new PlayerError('invalid-argument', `8 点方位序号越界：${facingIndex(facing)}`);
  }
  return label;
}

/**
 * 在某条轨上**按时刻采样**（**折线插值** —— 队长变化是折线，不是曲线）。
 *
 * ⚠️ **折线**（计划 §9.4）：关键点之间**线性插值**
 *   → 拖出来的队形**不会**变成一条平滑曲线（那不是人走出来的形状）。
 * ⚠️ **朝向着陆走「最短弧」**：`normalizeFacing` 把差值归一化到 `(-π, π]`
 *   → 不会因为跨过 ±π 而**绕一整圈**。
 *
 * @param track 走位轨
 * @param time 时刻（**秒**）
 * @returns 该时刻的走位与朝向（**轨为空时为 `null`**）
 */
export function sampleFormationTrack(
  track: FormationRootTrack,
  time: number,
): FormationKeyPoint | null {
  const points = track.points;
  const first = points[0];
  if (first === undefined) return null;
  if (points.length === 1 || time <= first.time) return first;
  const last = points[points.length - 1];
  if (last === undefined) return first;
  if (time >= last.time) return last;
  for (let index = 0; index + 1 < points.length; index += 1) {
    const a = points[index];
    const b = points[index + 1];
    if (a === undefined || b === undefined) continue;
    if (time < a.time || time > b.time) continue;
    const span = b.time - a.time;
    const ratio = span > 0 ? (time - a.time) / span : 0;
    return {
      time,
      x: a.x + (b.x - a.x) * ratio,
      z: a.z + (b.z - a.z) * ratio,
      facing: a.facing + normalizeFacing(b.facing - a.facing) * ratio,
    };
  }
  return last;
}

/**
 * 取**视口尺寸**（**像素**）。
 *
 * ⚠️ **两个来源**：显式传入的 `viewport` → 否则从 `ctx.canvas` 读
 *   → 都没有 → **当场报错**（不许用 0 尺寸画一张空图，那会「看起来正常」）。
 *
 * @param ctx 画布上下文
 * @param viewport 显式给的视口
 * @returns 视口尺寸
 * @throws {PlayerError} 两个来源都没有时
 */
function resolveViewport(
  ctx: FormationCanvasContext,
  viewport: { readonly width: number; readonly height: number } | undefined,
): { readonly width: number; readonly height: number } {
  if (viewport !== undefined) return viewport;
  const canvas = (ctx as { canvas?: { width?: number; height?: number } }).canvas;
  const width = canvas?.width;
  const height = canvas?.height;
  if (
    typeof width === 'number' &&
    typeof height === 'number' &&
    width > 0 &&
    height > 0
  ) {
    return { width, height };
  }
  throw new PlayerError(
    'invalid-argument',
    '队形图需要视口尺寸：请传 viewport，或用带 canvas 的 2D 上下文',
  );
}

/**
 * 画**底色**（**不透明** · 整张画布）。
 *
 * ⚠️ **为什么用路径而不是 `fillRect`**：本文件的画布上下文是**结构化的最小面**
 *   （本仓**没有 jsdom** → 单测拿不出真的 `CanvasRenderingContext2D`）
 *   → `fillRect` **不在**那个最小面里 → 用**已有的**路径接口（`beginPath/moveTo/lineTo/closePath/fill`）
 *   → 真 ctx 与假 ctx **都能画**（不需要给最小面加方法）。
 *
 * @param ctx 画布上下文
 * @param width 画布宽度（**像素**）
 * @param height 画布高度（**像素**）
 * @param background 底色（**由宿主注入** · 共享层**不写死**）
 */
function drawFormationBackground(
  ctx: FormationCanvasContext,
  width: number,
  height: number,
  background: string,
): void {
  ctx.fillStyle = background;
  ctx.beginPath();
  ctx.moveTo(0, 0);
  ctx.lineTo(width, 0);
  ctx.lineTo(width, height);
  ctx.lineTo(0, height);
  ctx.closePath();
  ctx.fill();
}

/**
 * 画**舞台平面网格**（**淡**）。
 *
 * @param ctx 画布上下文
 * @param bounds 舞台范围
 * @param width 地图区宽度（**像素**）
 * @param height 地图区高度（**像素**）
 * @param presentation 呈现参数
 */
function drawStageGrid(
  ctx: FormationCanvasContext,
  bounds: FormationStageBounds,
  width: number,
  height: number,
  presentation: FormationPresentation,
): void {
  ctx.strokeStyle = presentation.colors.groundShadow;
  ctx.lineWidth = presentation.gridStrokeWidthPx;
  ctx.setLineDash?.([presentation.gridStrokeWidthPx * 2, presentation.gridStrokeWidthPx * 2]);
  ctx.beginPath();
  for (let x = bounds.x.min; x <= bounds.x.max; x += 1) {
    const screenX = ((x - bounds.x.min) / (bounds.x.max - bounds.x.min)) * width;
    ctx.moveTo(screenX, 0);
    ctx.lineTo(screenX, height);
  }
  for (let z = bounds.z.min; z <= bounds.z.max; z += 1) {
    const screenY = ((z - bounds.z.min) / (bounds.z.max - bounds.z.min)) * height;
    ctx.moveTo(0, screenY);
    ctx.lineTo(width, screenY);
  }
  ctx.stroke();
  ctx.setLineDash?.([]);
}

/**
 * 画**一个成员**（位置点 + 朝向箭头 + 8 点文案 + 标签）。
 *
 * @param ctx 画布上下文
 * @param member 成员
 * @param sample 该时刻的走位与朝向
 * @param bounds 舞台范围
 * @param width 地图区宽度（**像素**）
 * @param height 地图区高度（**像素**）
 * @param presentation 呈现参数
 */
function drawMember(
  ctx: FormationCanvasContext,
  member: FormationMember,
  sample: FormationKeyPoint,
  bounds: FormationStageBounds,
  width: number,
  height: number,
  presentation: FormationPresentation,
): void {
  const projection = projectStageToFormation(sample.x, sample.z, bounds);
  const centerX = projection.px * width;
  const centerY = projection.py * height;
  const direction = formationFacingDirection(sample.facing);
  const arrowLength = presentation.strokeWidthPx * 4;

  // ── 朝向箭头 ────────────────────────────────────────────────────────
  ctx.strokeStyle = presentation.colors.figure;
  ctx.lineWidth = presentation.strokeWidthPx;
  ctx.beginPath();
  ctx.moveTo(centerX, centerY);
  ctx.lineTo(centerX + direction.x * arrowLength, centerY + direction.y * arrowLength);
  ctx.stroke();
  // 箭头头部（两条短线）。
  const headLength = presentation.strokeWidthPx * 2;
  const headAngle = Math.PI / 6;
  const tipX = centerX + direction.x * arrowLength;
  const tipY = centerY + direction.y * arrowLength;
  ctx.beginPath();
  ctx.moveTo(tipX, tipY);
  ctx.lineTo(
    tipX - direction.x * headLength * Math.cos(headAngle) +
      direction.y * headLength * Math.sin(headAngle),
    tipY - direction.y * headLength * Math.cos(headAngle) -
      direction.x * headLength * Math.sin(headAngle),
  );
  ctx.moveTo(tipX, tipY);
  ctx.lineTo(
    tipX - direction.x * headLength * Math.cos(headAngle) -
      direction.y * headLength * Math.sin(headAngle),
    tipY - direction.y * headLength * Math.cos(headAngle) +
      direction.x * headLength * Math.sin(headAngle),
  );
  ctx.stroke();

  // ── 位置点 ──────────────────────────────────────────────────────────
  ctx.fillStyle = presentation.colors.figure;
  ctx.beginPath();
  ctx.arc(centerX, centerY, presentation.strokeWidthPx * 1.5, 0, Math.PI * 2);
  ctx.fill();

  // ── 8 点文案 + 成员标签 ─────────────────────────────────────────────
  ctx.fillStyle = presentation.colors.figure;
  ctx.font = `${presentation.fontSizePx}px sans-serif`;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(
    formationFacingLabel(sample.facing),
    tipX + direction.x * presentation.fontSizePx,
    tipY + direction.y * presentation.fontSizePx,
  );
  ctx.fillText(member.label ?? member.memberId, centerX, centerY - presentation.fontSizePx * 2);
}

/**
 * 画**队形变化点**（图底部的**时间带**上的菱形标记）。
 *
 * ⚠️ **为什么画在时间带上**：队形变化点是**时间**上的事件（不是空间上的位置）
 *   → 画在图里某个位置会**误导**（看着像「成员在那儿」）。
 *   → 时间带 = 一条横轴 + 每个变化点一个菱形 + 当前时刻的一根竖线。
 *
 * @param ctx 画布上下文
 * @param options 参数
 * @param bandTop 时间带的顶边（**像素**）
 * @param bandHeight 时间带的高度（**像素**）
 * @param width 画布宽度（**像素**）
 * @param presentation 呈现参数
 */
function drawFormationEventStrip(
  ctx: FormationCanvasContext,
  options: FormationViewOptions,
  bandTop: number,
  bandHeight: number,
  width: number,
  presentation: FormationPresentation,
): void {
  const times: number[] = [options.time];
  for (const event of options.formationEvents) times.push(event.time);
  for (const track of options.rootTracks) {
    for (const point of track.points) times.push(point.time);
  }
  let min = Number.POSITIVE_INFINITY;
  let max = Number.NEGATIVE_INFINITY;
  for (const time of times) {
    if (time < min) min = time;
    if (time > max) max = time;
  }
  if (!Number.isFinite(min) || !Number.isFinite(max) || max <= min) return;

  const centerY = bandTop + bandHeight / 2;
  const toX = (time: number): number => ((time - min) / (max - min)) * width;

  ctx.strokeStyle = presentation.colors.groundShadow;
  ctx.lineWidth = presentation.gridStrokeWidthPx;
  ctx.beginPath();
  ctx.moveTo(0, centerY);
  ctx.lineTo(width, centerY);
  ctx.stroke();

  // 当前时刻（**竖线**）。
  ctx.strokeStyle = presentation.colors.figure;
  ctx.lineWidth = presentation.strokeWidthPx;
  ctx.beginPath();
  ctx.moveTo(toX(options.time), bandTop);
  ctx.lineTo(toX(options.time), bandTop + bandHeight);
  ctx.stroke();

  // 队形变化点（**菱形**）。
  ctx.fillStyle = presentation.colors.highlight;
  const radius = presentation.strokeWidthPx * 1.5;
  for (const event of options.formationEvents) {
    const x = toX(event.time);
    ctx.beginPath();
    ctx.moveTo(x, centerY - radius);
    ctx.lineTo(x + radius, centerY);
    ctx.lineTo(x, centerY + radius);
    ctx.lineTo(x - radius, centerY);
    ctx.closePath();
    ctx.fill();
  }
}

/**
 * `drawFormation` 的**结果**（**越界信号** · 审计 **BX5 · P3**）。
 *
 * ⚠️ **为什么要有它**：越界的走位被**夹到画面边缘**（画法不变）→ 光看画面**发现不了**
 *   → 这里把**越界的成员**点名报出来 → 调用方（工具端 / 导出 / 产品端）
 *   **能画「越界标记」或至少提示一句** → 错误数据不再被画成正常画面。
 */
export interface FormationDrawReport {
  /** **走位越界**的成员 id（**顺序 = `options.members` 的顺序**）。 */
  readonly outOfBoundsMemberIds: readonly string[];
}

/**
 * **画俯视队形图**（**唯一的绘制实现** · 计划 §9.3）。
 *
 * ⚠️ **纯函数**：同一组参数 → **同一张图**（逐笔相同）
 *   → 「工具端队形图与导出的 `formation.png` 像素级一致」= **同一函数、同一参数**。
 * ⚠️ **动画状态全部由 `time` 推导** → 没有累加、没有自取时钟。
 *
 * @param ctx 2D 画布上下文
 * @param options 参数（成员 / 走位轨 / 队形变化点 / 时刻 / 呈现参数）
 * @returns 绘制报告（**越界信号** · 审计 **BX5 · P3**）
 * @throws {PlayerError} 视口尺寸拿不到时
 */
export function drawFormation(
  ctx: FormationCanvasContext,
  options: FormationViewOptions,
): FormationDrawReport {
  const viewport = resolveViewport(ctx, options.viewport);
  const bounds = options.stageBounds ?? DEFAULT_FORMATION_STAGE_BOUNDS;
  const presentation = options.presentation;
  // ⚠️ **底部留一条时间带**（队形变化点标在上面）。
  const bandHeight = presentation.fontSizePx * 2;
  const mapHeight = Math.max(0, viewport.height - bandHeight);

  ctx.save();
  // ⚠️ **底色先铺**（审计 **CB2 · P3**）：宿主给了底色 → **不透明** → 分享卡片上看得见。
  if (options.background !== undefined) {
    drawFormationBackground(ctx, viewport.width, viewport.height, options.background);
  }
  drawStageGrid(ctx, bounds, viewport.width, mapHeight, presentation);
  const outOfBoundsMemberIds: string[] = [];
  for (const member of options.members) {
    const track = options.rootTracks.find((item) => item.memberId === member.memberId);
    if (track === undefined) continue;
    const sample = sampleFormationTrack(track, options.time);
    if (sample === null) continue;
    drawMember(ctx, member, sample, bounds, viewport.width, mapHeight, presentation);
    // ⚠️ **越界信号**（审计 **BX5 · P3**）：夹到边缘的成员**点名报出来**
    //   → 调用方能发现「错误数据被画成正常画面」。
    if (!isWithinStage(sample.x, sample.z, bounds)) outOfBoundsMemberIds.push(member.memberId);
  }
  drawFormationEventStrip(
    ctx,
    options,
    mapHeight,
    bandHeight,
    viewport.width,
    presentation,
  );
  ctx.restore();
  return { outOfBoundsMemberIds };
}
