/**
 * **俯视队形图面板**（实施计划 **T25** · 编辑台）—— **人工队形标注的主入口**。
 *
 * ⚠️ **绘制只有一份**（R10）：`<canvas>` 上调**共享层**的 `drawFormation`
 *   → 工具标注台 / 导出 `formation.png` / 产品端分享卡片**用同一个函数、同一组参数**
 *   → 「像素级一致」不是靠约定，是靠**同一份代码**（**不许**在这里另画一份）。
 *
 * ⚠️ **方向是红线**（`AGENTS.md` §3.1）：正上方俯视、**非镜像**；
 *   `+Z`（舞台前方）画在图的**下方**、`+X`（角色左手）画在图的**右侧**
 *   → 1 点在正下、3 点在正左、5 点在正上、7 点在正右。
 *
 * ⚠️ **松手才提交**（计划 §7.9）：`pointermove` **不发请求** → 只改本地预览；
 *   `pointerup` 才把提交载荷交给宿主（宿主去发请求）。
 *
 * ⚠️ **v1 走位是相对量**（计划 §9.7）：像素代理的参考系是**图像**、不是舞台
 *   → **UI 必须标注**（别让用户以为那是米制坐标）。
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import type { PointerEvent as ReactPointerEvent } from 'react';
import {
  DEFAULT_FORMATION_STAGE_BOUNDS,
  drawFormation,
  formationFacingDirection,
  projectStageToFormation,
  sampleFormationTrack,
  type FormationEvent,
  type FormationMember,
  type FormationPresentation,
  type FormationRootTrack,
} from '@material/material/player';

import {
  clearFormationCommit,
  dragFormationPointer,
  finishFormationDrag,
  startFormationDrag,
  EMPTY_FORMATION_EDIT_STATE,
  type FormationDragCommit,
  type FormationEditState,
  type FormationDragKind,
} from '../editor/formation-edit';

/** 画布的边长（**像素** · 正方形 → 舞台的比例不失真）。 */
const CANVAS_SIZE = 320;

/** 命中半径（**像素** · 位置点）。 */
const DOT_HIT_RADIUS_PX = 14;

/** 命中半径（**像素** · 朝向箭头）。 */
const ARROW_HIT_RADIUS_PX = 10;

interface Props {
  /** 成员（**只带身份**）。 */
  readonly members: readonly FormationMember[];
  /** 各成员的走位轨（**关键点**序列）。 */
  readonly rootTracks: readonly FormationRootTrack[];
  /** 队形变化点。 */
  readonly formationEvents: readonly FormationEvent[];
  /** 当前时刻（**秒**）—— 与 3D 视图**共用同一个 `t`**。 */
  readonly time: number;
  /** 呈现参数（**颜色 / 线宽 / 字号**全部来自它）。 */
  readonly presentation: FormationPresentation;
  /** **底色**（**不透明** · 取自调色板 · 审计 **CB2 · P3** · 与导出端**同一份**）。 */
  readonly background: string;
  /** **松手**时的提交回调（宿主去发请求）。 */
  readonly onCommit: (commit: FormationDragCommit) => void;
}

/** 某个成员在画布上的**屏幕位置**（**像素**）与它的**世界走位**（**米**）。 */
interface ScreenSpot {
  readonly memberId: string;
  /** 屏幕横坐标（**像素**）。 */
  readonly x: number;
  /** 屏幕纵坐标（**像素**）。 */
  readonly y: number;
  /** 走位横坐标（**米**）。 */
  readonly worldX: number;
  /** 走位纵深坐标（**米**）。 */
  readonly worldZ: number;
  /** 朝向角（**弧度**）。 */
  readonly facing: number;
}

/**
 * 点到**线段**的距离（**像素**）。
 *
 * @param px 点横坐标
 * @param py 点纵坐标
 * @param ax 线段起点横坐标
 * @param ay 线段起点纵坐标
 * @param bx 线段终点横坐标
 * @param by 线段终点纵坐标
 * @returns 距离
 */
function distanceToSegment(
  px: number,
  py: number,
  ax: number,
  ay: number,
  bx: number,
  by: number,
): number {
  const dx = bx - ax;
  const dy = by - ay;
  const lengthSquared = dx * dx + dy * dy;
  if (lengthSquared === 0) return Math.hypot(px - ax, py - ay);
  let t = ((px - ax) * dx + (py - ay) * dy) / lengthSquared;
  if (t < 0) t = 0;
  if (t > 1) t = 1;
  return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
}

/**
 * 俯视队形图面板。
 *
 * @param props 组件属性
 * @returns 组件
 */
export function FormationPane({
  members,
  rootTracks,
  formationEvents,
  time,
  presentation,
  background,
  onCommit,
}: Props) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [state, setState] = useState<FormationEditState>(EMPTY_FORMATION_EDIT_STATE);
  const dragOriginRef = useRef<{ x: number; y: number } | null>(null);
  // ⚠️ **越界的成员**（审计 **BX5 · P3**）：走位越界被**夹到画面边缘** →
  //   光看画面**发现不了**（错误数据被画成正常画面）→ 这里**点名报出来**。
  const [outOfBounds, setOutOfBounds] = useState<readonly string[]>([]);

  /** 各成员在画布上的**屏幕位置**（**由数据推导** → 不累加）。 */
  const spots = (): ScreenSpot[] => {
    const result: ScreenSpot[] = [];
    for (const member of members) {
      const track = rootTracks.find((item) => item.memberId === member.memberId);
      if (track === undefined) continue;
      const sample = sampleFormationTrack(track, time);
      if (sample === null) continue;
      const projection = projectStageToFormation(sample.x, sample.z, DEFAULT_FORMATION_STAGE_BOUNDS);
      result.push({
        memberId: member.memberId,
        x: projection.px * CANVAS_SIZE,
        y: projection.py * CANVAS_SIZE,
        worldX: sample.x,
        worldZ: sample.z,
        facing: sample.facing,
      });
    }
    return result;
  };

  /** **重画**（**同一函数、同一组参数** → 导出与预览必然一致）。 */
  const paint = useCallback((): void => {
    const canvas = canvasRef.current;
    if (canvas === null) return;
    const ctx = canvas.getContext('2d');
    if (ctx === null) return;
    const report = drawFormation(ctx, {
      members,
      rootTracks,
      formationEvents,
      time,
      presentation,
      background,
      viewport: { width: CANVAS_SIZE, height: CANVAS_SIZE },
    });
    // ⚠️ **画布自身的底色也跟主题**（审计 **CB2 · P3**）：首帧绘制前**不许**闪一下黑
    //   → 颜色**取自同一份调色板**（**不在 CSS 里写死** · R8）。
    canvas.style.background = background;
    // ⚠️ **越界信号**（审计 **BX5 · P3**）：夹到边缘的成员**必须被看见**。
    setOutOfBounds((current) =>
      current.join('\u0000') === report.outOfBoundsMemberIds.join('\u0000')
        ? current
        : report.outOfBoundsMemberIds,
    );
  }, [members, rootTracks, formationEvents, time, presentation, background]);

  useEffect(() => {
    paint();
  }, [paint]);

  /** **每像素多少米**（舞台横向范围 / 画布宽度）。 */
  const metersPerPixel = (): number =>
    (DEFAULT_FORMATION_STAGE_BOUNDS.x.max - DEFAULT_FORMATION_STAGE_BOUNDS.x.min) / CANVAS_SIZE;

  /** **命中测试**：先看朝向箭头，再看位置点。 */
  const hitTest = (x: number, y: number): { memberId: string; kind: FormationDragKind } | null => {
    const list = spots();
    const arrowLength = presentation.strokeWidthPx * 4;
    for (const spot of list) {
      const direction = formationFacingDirection(spot.facing);
      const distance = distanceToSegment(
        x,
        y,
        spot.x,
        spot.y,
        spot.x + direction.x * arrowLength,
        spot.y + direction.y * arrowLength,
      );
      if (distance <= ARROW_HIT_RADIUS_PX) return { memberId: spot.memberId, kind: 'facing' };
    }
    for (const spot of list) {
      if (Math.hypot(x - spot.x, y - spot.y) <= DOT_HIT_RADIUS_PX) {
        return { memberId: spot.memberId, kind: 'position' };
      }
    }
    return null;
  };

  const onPointerDown = (event: ReactPointerEvent<HTMLCanvasElement>): void => {
    const canvas = canvasRef.current;
    if (canvas === null) return;
    const rect = canvas.getBoundingClientRect();
    const x = event.clientX - rect.left;
    const y = event.clientY - rect.top;
    const hit = hitTest(x, y);
    if (hit === null) return;
    const spot = spots().find((item) => item.memberId === hit.memberId);
    if (spot === undefined) return;
    dragOriginRef.current = { x, y };
    setState(
      startFormationDrag(
        hit.memberId,
        hit.kind,
        time,
        spot.worldX,
        spot.worldZ,
        spot.facing,
      ),
    );
  };

  const onPointerMove = (event: ReactPointerEvent<HTMLCanvasElement>): void => {
    if (state.drag === null) return;
    const canvas = canvasRef.current;
    if (canvas === null) return;
    const rect = canvas.getBoundingClientRect();
    const origin = dragOriginRef.current;
    if (origin === null) return;
    // ⚠️ **这里不发请求**（计划 §7.9）→ 只改本地预览。
    setState((current) =>
      dragFormationPointer(
        current,
        event.clientX - rect.left,
        event.clientY - rect.top,
        origin.x,
        origin.y,
        metersPerPixel(),
      ),
    );
  };

  const onPointerUp = (): void => {
    if (state.drag === null) return;
    dragOriginRef.current = null;
    // ⚠️ **松手才提交**（宿主在这里发请求）。
    const finished = finishFormationDrag(state);
    setState(finished);
    if (finished.commit !== null) {
      onCommit(finished.commit);
      setState(clearFormationCommit(finished));
    }
  };

  return (
    <section className="pane">
      <div className="pane__head">俯视队形图（T25 · 拖成员位置 / 拖朝向箭头）</div>
      <div className="formation__axes">
        <span className="formation__axis formation__axis--down">+Z（舞台前方）在下</span>
        <span className="formation__axis formation__axis--right">+X（角色左手）在右</span>
        <span className="formation__axis">正上方俯视 · 非镜像</span>
      </div>
      <canvas
        ref={canvasRef}
        className="formation__canvas"
        width={CANVAS_SIZE}
        height={CANVAS_SIZE}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
      />
      <p className="pane__note">
        ⚠️ **v1 走位是相对量**（像素代理的参考系是**图像**、不是舞台）→ 图上**不标米数**。
        拖成员位置点 = 改走位；拖朝向箭头 = **落成 8 点整数档**（更省事）。
      </p>
      {outOfBounds.length === 0 ? null : (
        <p className="pane__note">
          ⚠️ **走位越界**：{outOfBounds.join('、')} 的走位**超出舞台范围**
          （图上被**夹到边缘**）→ **数据有问题**（单位错 / 量纲错 / 坐标系搞反）。
        </p>
      )}
    </section>
  );
}

