/**
 * **时间轴面板**（实施计划 **T23** · 标注台）—— **可拖拽**。
 *
 * ⚠️ **读什么一律从素材包读**（拍点 / downbeat / 8 拍组 / 段落 / point part / cue /
 *   队形变化点 / 低置信度段 / 朝向覆盖）→ 面板**不另找数据源**。
 * ⚠️ **帧号换算统一走共享层 frameAt**（计划 §7.10）→ 标记与播放头**同一口径**；
 *   拖拽落点也**吸附到帧**（不许出现「半帧」标记）。
 * ⚠️ **拖拽时本地即时生效**（乐观更新），**松手才提交**（计划 §7.4 / §7.9）
 *   → 什么时候允许提交由 drag.ts 的 isCommitDue 判定（**纯函数** → 可单测）。
 * ⚠️ **时间轴缩放必须有**（计划 §7.9）：60 秒素材挤一屏**没法标**。
 */
import { useCallback, useMemo, useRef, useState } from 'react';
import { frameAt } from '@material/material/player';

import {
  beginDrag,
  isCommitDue,
  pixelToTime,
  releaseDrag,
  timeToRatio,
  updateDrag,
  zoomViewport,
  type DragSession,
  type DragTarget,
  type TimelineViewport,
} from '../editor/drag';
import {
  addCue,
  addFormationEvent,
  addSection,
  clearPointPart,
  eightCountClassName,
  setBeatTime,
  setEightCountEdge,
  setFormationEventTime,
  setPointPart,
  setPointPartEdge,
  setSectionEdge,
  type TimelineEdits,
} from '../editor/timeline-edit';
import { timeOfFrame, type TimelineModel } from '../editor/timeline-model';

interface Props {
  /** 时间轴的**只读**部分（低置信度段等 · 来自包）。 */
  readonly model: TimelineModel;
  /** **可编辑**的草稿（拍点 / 8 拍组 / 段落 / 招牌动作 / 提示点 / 队形点 / 朝向覆盖）。 */
  readonly edits: TimelineEdits | null;
  /** 当前**全局帧号**（播放头）。 */
  readonly frame: number;
  /** **段落标签的取值机**（**从后端取** —— 前端不许自带一份）。 */
  readonly sectionLabels: readonly string[];
  /** 播放头拖动 → **seek**（**统一 t**）。 */
  readonly onSeek: (timeSeconds: number) => void;
  /** 拖拽开始（记下「拖之前」的值）。 */
  readonly onBeginDrag: () => void;
  /** 拖拽中（**本地即时生效** —— 不提交）。 */
  readonly onPreviewDrag: (next: TimelineEdits) => void;
  /** 拖拽结束（**记一步 + 提交**）。 */
  readonly onEndDrag: () => void;
}

/**
 * 把一个时刻**吸附到帧**（**统一走共享层 frameAt**）。
 *
 * @param time 时刻（秒）
 * @param fps 帧率（帧/秒）
 * @param frameCount 总帧数
 * @returns 吸附后的时刻（秒）
 */
function snapToFrame(time: number, fps: number, frameCount: number): number {
  const frame = frameAt(time, fps, frameCount);
  return timeOfFrame(frame, fps);
}

/**
 * 把一次拖拽落到**草稿**上（**纯函数** —— 组件只负责算时间）。
 *
 * @param edits 草稿
 * @param target 拖的是谁
 * @param time 落点时刻（秒）
 * @returns 新草稿
 */
function applyDrag(edits: TimelineEdits, target: DragTarget, time: number): TimelineEdits {
  switch (target.kind) {
    case 'beat':
      return setBeatTime(edits, target.index, time);
    case 'eightCount':
      return setEightCountEdge(edits, target.index, target.edge, time);
    case 'section':
      return setSectionEdge(edits, target.index, target.edge, time);
    case 'pointPart':
      return setPointPartEdge(edits, target.edge, time);
    case 'formationEvent':
      return setFormationEventTime(edits, target.index, time);
    case 'playhead':
      return edits;
    default:
      return edits;
  }
}

/**
 * 时间轴面板。
 *
 * @param props 组件属性
 * @returns 组件
 */
export function TimelinePane({
  model,
  edits,
  frame,
  sectionLabels,
  onSeek,
  onBeginDrag,
  onPreviewDrag,
  onEndDrag,
}: Props) {
  const trackRef = useRef<HTMLDivElement | null>(null);
  const [session, setSession] = useState<DragSession | null>(null);
  const [viewport, setViewport] = useState<TimelineViewport>({ start: 0, end: model.duration });
  const [zoomFactor, setZoomFactor] = useState(1);

  const duration = model.duration;
  const playheadTime = timeOfFrame(frame, model.fps);

  /** 当前可视窗口（**夹在素材时长内**）。 */
  const viewWindow = useMemo<TimelineViewport>(() => {
    const start = Math.max(0, Math.min(viewport.start, duration));
    const end = Math.max(start + 1 / model.fps, Math.min(viewport.end, duration));
    return { start, end };
  }, [viewport, duration, model.fps]);

  /** 时刻 → 窗口内的百分比。 */
  const percent = useCallback(
    (time: number): number => timeToRatio(time, viewWindow) * 100,
    [viewWindow],
  );

  /** 鼠标位置 → 时刻（**吸附到帧**）。 */
  const timeAt = useCallback(
    (clientX: number): number => {
      const element = trackRef.current;
      if (element === null) return 0;
      const rect = element.getBoundingClientRect();
      const raw = pixelToTime(clientX - rect.left, rect.width, viewWindow);
      return snapToFrame(raw, model.fps, model.frameCount);
    },
    [viewWindow, model.fps, model.frameCount],
  );

  /** 开始一次拖拽。 */
  const startDrag = useCallback(
    (event: React.PointerEvent<HTMLElement>, target: DragTarget): void => {
      event.preventDefault();
      event.stopPropagation();
      const element = trackRef.current;
      element?.setPointerCapture(event.pointerId);
      onBeginDrag();
      setSession(beginDrag(target, timeAt(event.clientX)));
    },
    [onBeginDrag, timeAt],
  );

  /** 拖拽中。 */
  const onPointerMove = useCallback(
    (event: React.PointerEvent<HTMLElement>): void => {
      if (session === null) return;
      const updated = updateDrag(session, timeAt(event.clientX));
      setSession(updated);
      // ⚠️ **松手之前不许提交**（isCommitDue 为 false → 只本地更新）。
      if (!isCommitDue(updated) && edits !== null) {
        onPreviewDrag(applyDrag(edits, updated.target, updated.currentTime));
      }
    },
    [session, edits, timeAt, onPreviewDrag],
  );

  /** 松手。 */
  const onPointerUp = useCallback(
    (event: React.PointerEvent<HTMLElement>): void => {
      if (session === null) return;
      const released = releaseDrag(session);
      setSession(null);
      const element = trackRef.current;
      if (element?.hasPointerCapture(event.pointerId) === true) {
        element.releasePointerCapture(event.pointerId);
      }
      if (released.target.kind === 'playhead') {
        onSeek(released.currentTime);
        return;
      }
      if (isCommitDue(released)) onEndDrag();
    },
    [session, onSeek, onEndDrag],
  );

  /** 缩放（**以窗口中心为锚**）。 */
  const changeZoom = useCallback(
    (factor: number): void => {
      setZoomFactor((current) => {
        const next = Math.max(1, Math.min(16, current * factor));
        setViewport((currentWindow) => {
          const zoomed = zoomViewport(currentWindow, next / current, 0.5);
          return { start: zoomed.start, end: zoomed.end };
        });
        return next;
      });
    },
    [],
  );

  /** 回到**全览**。 */
  const resetZoom = useCallback((): void => {
    setZoomFactor(1);
    setViewport({ start: 0, end: duration });
  }, [duration]);

  const beats = edits?.beats ?? model.beats.map((beat) => beat.time);
  const downbeats = edits?.downbeats ?? model.downbeats.map((beat) => beat.time);
  const eightCounts = edits?.eightCounts ?? [];
  const sections = edits?.sections ?? [];
  const pointPart = edits?.pointPart ?? null;
  const cues = edits?.cues ?? [];
  const formationEvents = edits?.formationEvents ?? [];
  const facingOverrides = edits?.facingOverrides ?? [];

  return (
    <section className="pane">
      <div className="pane__head">
        时间轴（可拖拽 · 松手落盘）· 缩放 {zoomFactor.toFixed(1)}×
        <button type="button" className="button" onClick={() => changeZoom(1.5)}>
          放大
        </button>
        <button type="button" className="button" onClick={() => changeZoom(1 / 1.5)}>
          缩小
        </button>
        <button type="button" className="button" onClick={resetZoom}>
          全览
        </button>
      </div>
      <div
        className="timeline"
        ref={trackRef}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
      >
        <div className="timeline__row timeline__row--beats">
          {beats.map((time, index) => (
            <span
              key={'beat-' + index}
              className="timeline__tick timeline__tick--beat"
              style={{ left: percent(time) + '%' }}
              title={'拍 ' + index + ' · ' + time.toFixed(3) + ' 秒（可拖）'}
              onPointerDown={(event) => {
                startDrag(event, { kind: 'beat', index });
              }}
            />
          ))}
          {downbeats.map((time, index) => (
            <span
              key={'down-' + index}
              className="timeline__tick timeline__tick--down"
              style={{ left: percent(time) + '%' }}
            />
          ))}
        </div>
        <div className="timeline__row">
          {eightCounts.map((group, index) => (
            <span
              key={'eight-' + group.index}
              // ⚠️ **交替底色**（计划 §7.3：8 拍分组 = 交替底色 + 编号）——
              //   相邻两组**底色相间** → 组的边界一眼可辨（审计 **BS5 · P3**）。
              className={eightCountClassName(index)}
              style={{
                left: percent(group.start) + '%',
                width: Math.max(0, percent(group.end) - percent(group.start)) + '%',
              }}
            >
              {group.index}
              <span
                className="timeline__handle timeline__handle--start"
                title={'8 拍组 ' + group.index + ' 的起点（可拖）'}
                onPointerDown={(event) => {
                  startDrag(event, { kind: 'eightCount', index, edge: 'start' });
                }}
              />
              <span
                className="timeline__handle timeline__handle--end"
                title={'8 拍组 ' + group.index + ' 的终点（可拖）'}
                onPointerDown={(event) => {
                  startDrag(event, { kind: 'eightCount', index, edge: 'end' });
                }}
              />
            </span>
          ))}
          {sections.map((section, index) => (
            <span
              key={'section-' + index}
              className="timeline__band timeline__band--section"
              style={{
                left: percent(section.start) + '%',
                width: Math.max(0, percent(section.end) - percent(section.start)) + '%',
              }}
            >
              <span
                className="timeline__handle timeline__handle--start"
                title={'段落起点（可拖）'}
                onPointerDown={(event) => {
                  startDrag(event, { kind: 'section', index, edge: 'start' });
                }}
              />
              {section.name ?? section.label}
              <span
                className="timeline__handle timeline__handle--end"
                title={'段落终点（可拖）'}
                onPointerDown={(event) => {
                  startDrag(event, { kind: 'section', index, edge: 'end' });
                }}
              />
            </span>
          ))}
          {pointPart === null ? null : (
            <span
              className="timeline__band timeline__band--point"
              style={{
                left: percent(pointPart.start) + '%',
                width: Math.max(0, percent(pointPart.end) - percent(pointPart.start)) + '%',
              }}
            >
              <span
                className="timeline__handle timeline__handle--start"
                title={'招牌动作起点（可拖）'}
                onPointerDown={(event) => {
                  startDrag(event, { kind: 'pointPart', edge: 'start' });
                }}
              />
              招牌动作
              <span
                className="timeline__handle timeline__handle--end"
                title={'招牌动作终点（可拖）'}
                onPointerDown={(event) => {
                  startDrag(event, { kind: 'pointPart', edge: 'end' });
                }}
              />
            </span>
          )}
          {model.lowConfidence.map((span) => (
            <span
              key={'low-' + span.memberId + '-' + span.startFrame}
              className="timeline__band timeline__band--low"
              style={{
                left: percent(timeOfFrame(span.startFrame, model.fps)) + '%',
                width:
                  Math.max(
                    0,
                    percent(timeOfFrame(span.endFrame, model.fps)) -
                      percent(timeOfFrame(span.startFrame, model.fps)),
                  ) + '%',
              }}
            />
          ))}
        </div>
        <div className="timeline__row timeline__row--events">
          {cues.map((cue, index) => (
            <span
              key={'cue-' + index + '-' + cue.t}
              className="timeline__marker timeline__marker--cue"
              style={{ left: percent(cue.t) + '%' }}
              title={cue.note ?? cue.type}
            />
          ))}
          {formationEvents.map((event, index) => (
            <span
              key={'formation-' + index + '-' + event.t}
              className="timeline__marker timeline__marker--formation"
              style={{ left: percent(event.t) + '%' }}
              title={event.note ?? '队形变化（可拖）'}
              onPointerDown={(pointerEvent) => {
                startDrag(pointerEvent, { kind: 'formationEvent', index });
              }}
            />
          ))}
          {facingOverrides.map((record, index) => (
            <span
              key={'facing-' + index + '-' + record.memberId}
              className="timeline__marker timeline__marker--facing"
              style={{ left: percent(record.start) + '%' }}
              title={'朝向已人工覆盖 · ' + record.memberId + ' · ' + record.reason}
            />
          ))}
        </div>
        <div
          className="timeline__playhead"
          style={{ left: percent(playheadTime) + '%' }}
          title={'播放头（拖动 = seek）'}
          onPointerDown={(event) => {
            startDrag(event, { kind: 'playhead' });
          }}
        />
      </div>
      <div className="timeline__legend">
        <span>拍点（可拖）</span>
        <span>强拍</span>
        <span>8 拍组（边界可拖）</span>
        <span>段落（边界可拖）</span>
        <span>招牌动作</span>
        <span>提示点</span>
        <span>队形变化（可拖）</span>
        <span>低置信度</span>
        <span>朝向已覆盖</span>
        <span className="timeline__note">
          共 {beats.length} 拍 · {eightCounts.length} 个 8 拍组 · 窗口{' '}
          {viewWindow.start.toFixed(2)} ~ {viewWindow.end.toFixed(2)} 秒
        </span>
      </div>
      <div className="timeline__tools">
        <button
          type="button"
          className="button"
          onClick={() => {
            if (edits === null) return;
            onBeginDrag();
            onPreviewDrag(addCue(edits, playheadTime));
            onEndDrag();
          }}
        >
          打标记
        </button>
        <button
          type="button"
          className="button"
          onClick={() => {
            if (edits === null) return;
            const label = sectionLabels[0] ?? 'verse';
            onBeginDrag();
            onPreviewDrag(addSection(edits, playheadTime, label));
            onEndDrag();
          }}
        >
          打段落
        </button>
        <button
          type="button"
          className="button"
          onClick={() => {
            if (edits === null) return;
            onBeginDrag();
            onPreviewDrag(setPointPart(edits, playheadTime));
            onEndDrag();
          }}
        >
          设招牌动作
        </button>
        <button
          type="button"
          className="button"
          onClick={() => {
            if (edits === null) return;
            onBeginDrag();
            onPreviewDrag(clearPointPart(edits));
            onEndDrag();
          }}
        >
          取消招牌动作
        </button>
        <button
          type="button"
          className="button"
          onClick={() => {
            if (edits === null) return;
            onBeginDrag();
            onPreviewDrag(addFormationEvent(edits, playheadTime));
            onEndDrag();
          }}
        >
          打队形点
        </button>
      </div>
      <div className="timeline__sections">
        {sections.map((section, index) => (
          <label key={'section-name-' + index} className="timeline__section-name">
            段落 {index + 1}
            <select
              className="field__input"
              value={section.label}
              onChange={(event) => {
                if (edits === null) return;
                const label = event.target.value;
                const next = {
                  ...section,
                  label,
                };
                const sectionsNext = [...sections];
                sectionsNext[index] = next;
                onBeginDrag();
                onPreviewDrag({ ...edits, sections: sectionsNext });
                onEndDrag();
              }}
            >
              {sectionLabels.map((label) => (
                <option key={label} value={label}>
                  {label}
                </option>
              ))}
            </select>
            <input
              className="field__input"
              type="text"
              placeholder="自定义名"
              value={section.name ?? ''}
              onChange={(event) => {
                if (edits === null) return;
                const name = event.target.value;
                const sectionsNext = [...sections];
                sectionsNext[index] = { ...section, name: name === '' ? null : name };
                onBeginDrag();
                onPreviewDrag({ ...edits, sections: sectionsNext });
                onEndDrag();
              }}
            />
          </label>
        ))}
      </div>
    </section>
  );
}
