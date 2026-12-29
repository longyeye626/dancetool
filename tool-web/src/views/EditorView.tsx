/**
 * **编辑台**（实施计划 **T23** · 源视频 + 人偶 + 俯视队形图 + 时间轴 · **统一 t**；
 * **T24** · 关节 / 朝向修正入口）。
 *
 * ⚠️ **统一 t**（计划 §7.2）：**一个**绝对时间 t 驱动所有层 ——
 *   人偶（共享渲染器）· 时间轴播放头 · 队形图的成员位置 · 源视频的跟随。
 *   → **一个 Transport + 一个 Player**（不是「每个面板各来一个」）。
 * ⚠️ **读什么一律从素材包读**（拍点 / 段落 / cue / 队形点 / 低置信度段 …）。
 * ⚠️ **快捷键统一注册在一处**（shortcuts.ts）→ 各面板**不许各写一份**。
 * ⚠️ **输入框聚焦时不触发快捷键**（计划 §7.5）→ 否则打字会顺手拖时间轴。
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import type { Material, Vec3 } from '@material/material/core/model';

import { ApiError } from '../api/client';
import { collectCandidates } from '../editor/candidates';
import { collectFormationPoints } from '../editor/formation-model';
import { frameRangeOfGroup, groupAt } from '../editor/motion-edit';
import { buildEditorTimeline, loadEditorMaterial, readFormationEntries } from '../editor/material-source';
import { resolveShortcut, type ShortcutAction } from '../editor/shortcuts';
import {
  addCue,
  addFormationEvent,
  addSection,
  setPointPart,
} from '../editor/timeline-edit';
import { timeOfFrame } from '../editor/timeline-model';
import { useEditorSession } from '../editor/use-editor-session';
import { useEditorState } from '../editor/useEditorState';
import { useMotionEditor } from '../editor/use-motion-editor';
import { CandidateDrawer } from '../panes/CandidateDrawer';
import { FormationPane } from '../panes/FormationPane';
import { PlayerPane } from '../panes/PlayerPane';
import { SourceVideoPane } from '../panes/SourceVideoPane';
import { TimelinePane } from '../panes/TimelinePane';
import { ToolbarPane, type ToolbarMember } from '../panes/ToolbarPane';
import '../app/editor.css';

interface Props {
  /** 要编辑的素材 id。 */
  readonly materialId: string;
  /** 回素材库。 */
  readonly onClose: () => void;
}

/** **单屏显示模式**（计划 §7.5 的 1 / 2 / 3；默认**并排**）。 */
type ViewMode = 'source' | 'figure' | 'both';

/**
 * 把任意异常变成一句话（给界面看）。
 *
 * ⚠️ **按拒因码说话**（审计 **BK3** 的同款口径）：后端给 **4xx + 拒因码**
 *   → 界面读**码**、不解析中文措辞 → 改文案**不会**静默打断分流。
 *
 * @param cause 异常
 * @returns 文案
 */
function describeEditorError(cause: unknown): string {
  if (cause instanceof ApiError) {
    return '读取素材失败（HTTP ' + cause.status + '）：' + (cause.serverDetail ?? cause.reason ?? '未知原因');
  }
  return cause instanceof Error ? cause.message : String(cause);
}

/**
 * 编辑台视图。
 *
 * @param props 组件属性
 * @returns 组件
 */
export function EditorView({ materialId, onClose }: Props) {
  const [material, setMaterial] = useState<Material | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [container, setContainer] = useState<HTMLDivElement | null>(null);
  const [viewMode, setViewMode] = useState<ViewMode>('both');
  // ⚠️ **选中的成员**（修正操作作用于它）—— 换素材时**重置**（旧成员的 id 不该带过来）。
  const [selectedMemberId, setSelectedMemberId] = useState<string | null>(null);

  const containerRef = useCallback((node: HTMLDivElement | null): void => {
    setContainer(node);
  }, []);

  useEffect(() => {
    let cancelled = false;
    setError(null);
    setMaterial(null);
    setSelectedMemberId(null);
    void (async () => {
      try {
        const loaded = await loadEditorMaterial(materialId);
        if (!cancelled) setMaterial(loaded);
      } catch (cause) {
        if (!cancelled) setError(describeEditorError(cause));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [materialId]);

  /** **重新读一遍素材**（运动数据落盘后 → 运行时的那块缓冲是旧的 → 人偶要看到新数据）。 */
  const reload = useCallback(async (): Promise<void> => {
    const loaded = await loadEditorMaterial(materialId);
    setMaterial(loaded);
  }, [materialId]);

  const editor = useEditorState({ material, materialId });
  const motion = useMotionEditor({
    material,
    materialId,
    registerFacingOverride: editor.registerFacingOverride,
    reload,
  });

  /** **关节手柄拖完** → 走共享层算 → 后端原子落盘。 */
  const onJointMoved = useCallback(
    (member: string, frame: number, joint: number, position: Vec3): void => {
      motion.moveJoint(member, frame, joint, position);
    },
    [motion],
  );

  const session = useEditorSession(material, container, onJointMoved);
  // ⚠️ **当前帧号**读会话的**取值器**（会话**身份**跨帧不变 · 审计 BO6）
  // → 值照样每帧更新，但**不**让依赖 session 的 memo 每帧失效。
  const currentFrame = session?.frame ?? 0;

  const timeline = useMemo(
    () => (material === null ? null : buildEditorTimeline(material)),
    [material],
  );

  const formation = useMemo(
    () =>
      material === null || session === null
        ? []
        : collectFormationPoints(readFormationEntries(material, currentFrame)),
    [material, currentFrame],
  );

  const candidates = useMemo(() => collectCandidates(), []);

  /** 播放头的时刻（**秒** · 唯一的时间来源 = transport）。 */
  const playheadTime = session === null ? 0 : timeOfFrame(session.frame, session.fps);

  /** **成员列表**（下拉用；显示名来自 `choreo.members[]`）。 */
  const members = useMemo<readonly ToolbarMember[]>(() => {
    if (material === null) return [];
    const names = new Map<string, string>();
    for (const member of material.choreo.members ?? []) {
      // ⚠️ **成员名可缺省**（schema 里 `name` 是可选的）→ 缺了就退回成员 id。
      if (typeof member.name === 'string' && member.name !== '') {
        names.set(member.member_id, member.name);
      }
    }
    return material.tracks.map((track) => ({
      id: track.memberId,
      label: names.get(track.memberId) ?? track.memberId,
    }));
  }, [material]);

  /** **当前选中的成员**（没选就取第一个）。 */
  const memberId =
    selectedMemberId !== null && members.some((member) => member.id === selectedMemberId)
      ? selectedMemberId
      : (members[0]?.id ?? null);

  /**
   * **修正操作的作用范围 = 当前 8 拍组**（帧区间**由共享层的 `frameAt` 换算**）。
   */
  const motionRange = useMemo(() => {
    if (material === null) return null;
    const span = groupAt(
      material.beats.eight_counts.map((count) => ({ start: count.start, end: count.end })),
      playheadTime,
    );
    if (span === null) return null;
    return frameRangeOfGroup(span, material.choreo.fps, material.choreo.frame_count);
  }, [material, playheadTime]);

  /** **执行一个快捷键动作**。 */
  const runAction = useCallback(
    (action: ShortcutAction): void => {
      const edits = editor.edits;
      switch (action) {
        case 'togglePlay':
          session?.toggle();
          return;
        case 'stepBack':
          if (session !== null) session.seek(playheadTime - 1 / session.fps);
          return;
        case 'stepForward':
          if (session !== null) session.seek(playheadTime + 1 / session.fps);
          return;
        case 'prevEightCount':
        case 'nextEightCount': {
          if (session === null || edits === null) return;
          const starts = edits.eightCounts.map((group) => group.start);
          const target =
            action === 'nextEightCount'
              ? starts.find((start) => start > playheadTime + 1 / session.fps)
              : [...starts].reverse().find((start) => start < playheadTime - 1 / session.fps);
          if (target !== undefined) session.seek(target);
          return;
        }
        case 'viewSource':
          setViewMode('source');
          return;
        case 'viewFigure':
          setViewMode('figure');
          return;
        case 'viewSideBySide':
          setViewMode('both');
          return;
        case 'markCue':
          if (edits === null) return;
          editor.applyEdit(addCue(edits, playheadTime));
          return;
        case 'markSection':
          if (edits === null) return;
          editor.applyEdit(addSection(edits, playheadTime, editor.sectionLabels[0] ?? 'verse'));
          return;
        case 'markPointPart':
          if (edits === null) return;
          editor.applyEdit(setPointPart(edits, playheadTime));
          return;
        case 'markFormation':
          if (edits === null) return;
          editor.applyEdit(addFormationEvent(edits, playheadTime));
          return;
        case 'confirmExit':
          if (editor.dirty && !window.confirm('有未保存的改动，确定退出？')) return;
          onClose();
          return;
        case 'undo':
          editor.undoEdit();
          return;
        case 'redo':
          editor.redoEdit();
          return;
        default:
          return;
      }
    },
    [editor, session, playheadTime, onClose],
  );

  // ⚠️ **快捷键统一注册在一处**（计划 §7.5）· **输入框聚焦时不触发**。
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent): void => {
      const action = resolveShortcut(event, event.target as HTMLElement | null);
      if (action === null) return;
      event.preventDefault();
      runAction(action);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [runAction]);

  return (
    <main className="editor">
      <ToolbarPane
        session={session}
        materialId={materialId}
        onClose={onClose}
        dirty={editor.dirty}
        saving={editor.saving}
        error={editor.error}
        canUndo={editor.canUndo}
        canRedo={editor.canRedo}
        onUndo={editor.undoEdit}
        onRedo={editor.redoEdit}
        members={members}
        memberId={memberId}
        onSelectMember={setSelectedMemberId}
        motion={motion}
        motionRange={motionRange}
      />
      {error === null ? null : <div className="app__error">{error}</div>}
      <div className={'editor__grid editor__grid--' + viewMode}>
        <div className="editor__slot editor__slot--source">
          <SourceVideoPane materialId={materialId} session={session} />
        </div>
        <div className="editor__slot editor__slot--figure">
          <PlayerPane containerRef={containerRef} />
        </div>
        <div className="editor__slot editor__slot--formation">
          <FormationPane points={formation} />
        </div>
      </div>
      <CandidateDrawer
        candidates={candidates}
        onAccept={() => undefined}
        onAcceptEdited={() => undefined}
        onReject={() => undefined}
      />
      {timeline === null ? null : (
        <TimelinePane
          model={timeline}
          edits={editor.edits}
          frame={currentFrame}
          sectionLabels={editor.sectionLabels}
          onSeek={(timeSeconds) => {
            session?.seek(timeSeconds);
          }}
          onBeginDrag={editor.beginDragEdit}
          onPreviewDrag={editor.previewDragEdit}
          onEndDrag={editor.endDragEdit}
        />
      )}
    </main>
  );
}
