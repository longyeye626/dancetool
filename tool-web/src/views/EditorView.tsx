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
import {
  type FormationKeyPoint,
  type FormationMember,
  type FormationRootTrack,
} from '@material/material/player';

import {
  ApiError,
  decideMaterialCandidate,
  listCandidateEditKeys,
  listCandidateKinds,
  listMaterialCandidates,
  patchMaterialMemberFacing,
  patchMaterialMemberRoot,
} from '../api/client';
import { resolveFormationThemePresentation } from '../editor/formationTheme';
import { memberLabel, memberLabelMap } from '../editor/member-labels';
import {
  buildCandidateDecision,
  buildEditKeyMap,
  collectCandidates,
  collectDecidedCandidates,
  isCandidateKind,
  type Candidate,
  type CandidateDecision,
  type CandidateEdits,
  type CandidateEditKeyMap,
  type CollectedCandidates,
  type CollectedDecidedCandidates,
} from '../editor/candidates';
import {
  applyFormationCommitToKeyPoints,
  formationAffectedFrames,
  formationFramesForCommit,
  type FormationDragCommit,
} from '../editor/formation-edit';
import { commitFormationFacing } from '../editor/formation-commit';
import { toPlainText } from '../editor/plainText';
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
  /**
   * **「处理完了，但没写进包」**的提示（审计 **CD5 · P2**）。
   *
   * ⚠️ **这不是错误**：决策**成立**（HTTP 200 · 候选进了「已处理」）→ 但**包里什么都没写**
   *   → 不提示 → 用户以为改好了（**且不报错**）→ 所以这里**必须显示后端给的那句说明**。
   */
  const [notice, setNotice] = useState<string | null>(null);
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
  /**
   * **把运行时的朝向登记口复位成草稿里的那份**（**登记之前必须做**）。
   *
   * ⚠️ **为什么**：core 的登记口 = 包内 `annotations.facing_overrides` 的**同一个数组对象**
   *   → 登记之前必须让登记口与草稿**一致**（否则提交的是**上一轮**的登记 · 审计 **BU3 / BX1**）。
   */
  const syncFacingOverridePort = editor.syncFacingOverridePort;
  const motion = useMotionEditor({
    material,
    materialId,
    syncFacingOverridePort: editor.syncFacingOverridePort,
    reload,
  });

  /** **关节手柄拖完** → 走共享层算 → 后端原子落盘。 */
  const onJointMoved = useCallback(
    (member: string, frame: number, joint: number, position: Vec3): void => {
      motion.moveJoint(member, frame, joint, position);
    },
    [motion],
  );

  // ⚠️ **出画失败要如实汇报**（审计 CB1 · P1）：共享层故意抛错而不是静默给空画布。
  const session = useEditorSession(material, container, onJointMoved, setError);
  // ⚠️ **当前帧号**读会话的**取值器**（会话**身份**跨帧不变 · 审计 BO6）
  // → 值照样每帧更新，但**不**让依赖 session 的 memo 每帧失效。
  const currentFrame = session?.frame ?? 0;

  const timeline = useMemo(
    () => (material === null ? null : buildEditorTimeline(material)),
    [material],
  );

  // ⚠️ **队形图的关键点**（人工队形标注 = v1 的正式产能环节 · 计划 §9.4）：
  //   每个成员一份**稀疏**的关键点列表 → 中间**线性插值**（折线，不是曲线）。
  const [formationKeyPoints, setFormationKeyPoints] = useState<
    Record<string, readonly FormationKeyPoint[]>
  >({});

  // ⚠️ **呈现参数与底色与导出端同一份推导**（审计 **CB2 · P3** · R10）
  //   → 工具端队形图与导出的 `formation.png` **同一套颜色 + 同一块底色** → 两边**不会分叉**。
  const formationTheme = useMemo(() => resolveFormationThemePresentation(), []);

  /** **队形图的成员**（身份来自包内 `choreo.tracks[]`）。 */
  const formationMembers = useMemo<readonly FormationMember[]>(() => {
    if (material === null) return [];
    // ⚠️ **显示名与工具条同一份口径**（审计 **CB5 · P3**）：队形图与下拉**不许**各写各的
    //   → 曾经一处显示「成员A」、另一处显示「center」→ **同一个成员两套叫法**。
    const names = memberLabelMap(material.choreo.members ?? []);
    return material.tracks.map((track) => {
      const label = names.get(track.memberId);
      return label === undefined
        ? { memberId: track.memberId }
        : { memberId: track.memberId, label };
    });
  }, [material]);

  /** **队形图的走位轨**（有关键点用关键点；没有就用**当前帧**的走位）。 */
  const formationRootTracks = useMemo<readonly FormationRootTrack[]>(() => {
    if (material === null || session === null) return [];
    const time = timeOfFrame(currentFrame, material.choreo.fps);
    return formationMembers.map((member) => {
      const points = formationKeyPoints[member.memberId];
      if (points !== undefined && points.length > 0) {
        return { memberId: member.memberId, points };
      }
      const entry = readFormationEntries(material, currentFrame).find(
        (item) => item.memberId === member.memberId,
      );
      if (entry === undefined) return { memberId: member.memberId, points: [] };
      return {
        memberId: member.memberId,
        points: [{ time, x: entry.x, z: entry.z, facing: 0 }],
      };
    });
  }, [material, session, currentFrame, formationMembers, formationKeyPoints]);

  /** **队形变化点**（包内 `choreo.formation_events`）。 */
  const formationEvents = useMemo(() => {
    if (material === null) return [];
    return (material.choreo.formation_events ?? []).map((event) => ({
      time: event.t,
      ...(event.note === undefined ? {} : { note: event.note }),
    }));
  }, [material]);

  /**
   * **队形编辑提交**（**松手才走到这里** · 计划 §7.9）。
   *
   * ⚠️ **逐帧的值由前端算好**（折线插值只有**一份实现** —— 共享层）
   *   → 后端**只写**、不另算一套。
   */
  const onFormationCommit = useCallback(
    (commit: FormationDragCommit): void => {
      if (material === null) return;
      const fps = material.choreo.fps;
      const frameCount = material.choreo.frame_count;
      const points = applyFormationCommitToKeyPoints(
        formationKeyPoints[commit.memberId] ?? [],
        commit,
      );
      setFormationKeyPoints((current) => ({ ...current, [commit.memberId]: points }));
      const range = formationAffectedFrames(points, commit.time, fps, frameCount);
      const frames = formationFramesForCommit(points, range.startFrame, range.endFrame, fps);
      void (async () => {
        try {
          if (commit.kind === 'position') {
            await patchMaterialMemberRoot(
              materialId,
              commit.memberId,
              frames.map((frame) => ({ frame: frame.frame, x: frame.x, z: frame.z })),
            );
          } else {
            // ⚠️ **登记与数据同一个请求**（审计 **BX1 · P2**）：
            //   队形朝向这一路**也必须带登记** → 数据改了、登记没改
            //   → 不变式 ⑧「按记录跳过」跳不掉那些帧 → **假红**（数据本身是对的）。
            //   登记由 **core 的登记口**算（前端**不许**自己拼 · 审计 **F7**）。
            syncFacingOverridePort();
            await commitFormationFacing(
              {
                material,
                materialId,
                memberId: commit.memberId,
                frames: frames.map((frame) => ({ frame: frame.frame, facing: frame.facing })),
              },
              patchMaterialMemberFacing,
            );
          }
          await reload();
        } catch (cause) {
          setError(describeEditorError(cause));
          // ⚠️ **失败后复位登记口**：core 的登记口**已经被写进了一条记录** →
          //   重新读一遍素材 → 运行时与服务端**一致**
          //   （否则下一次提交会带上**幻影登记** · 与 T24 的 `restore()` 同款口径）。
          try {
            await reload();
          } catch {
            // 读不回来也不许盖掉原本的错误（**如实汇报**上面那条）。
          }
        }
      })();
    },
    [material, materialId, formationKeyPoints, reload, syncFacingOverridePort],
  );

  /** **候选**（**真实数据** · 从后端取 · 实施计划 **T26**）。 */
  const [candidates, setCandidates] = useState<CollectedCandidates>({
    candidates: [],
    unknownKinds: [],
  });

  /**
   * **每个类别支持哪些改稿键**（**后端给的那一份** · 审计 **CA1 · P3**）。
   *
   * ⚠️ **前端不许自带一份**：后端**按类别限制**可改的键 → 前端不知道
   * → 界面上给出的操作**必被 422 拒**（且**不报错**地失败）
   * → 另一头「8 拍组改 `end`」在界面上**根本不可达**。
   * → 取值机 = **后端端点**（`GET /api/candidates/edit-keys`）。
   */
  const [editKeys, setEditKeys] = useState<CandidateEditKeyMap>({});

  /**
   * **已处理**的候选（已接受 / 已拒绝）—— 界面上要**看得见**（审计 **BZ8 · P3**）。
   *
   * ⚠️ **为什么不能只留待处理段**：后端**三段都返回**了 → 前端**只把待处理交给抽屉**
   * → 「这条被人处理过没有」**只存在于文件里** → 标注员**看不到自己拒过什么**
   * → 「拒绝过的不许再冒出来」这条规格**在界面上不可验证**。
   */
  const [decided, setDecided] = useState<CollectedDecidedCandidates>({
    accepted: [],
    rejected: [],
    count: 0,
    unknownKinds: [],
  });

  /**
   * **拉一遍候选**（**素材换了就重拉**）。
   *
   * ⚠️ **类别取值机从后端取**（前端**不许**自带一份）→ 后端加了新类别而前端没跟上
   *   → **如实报出来**（`unknownKinds`），不静默丢。
   */
  const reloadCandidates = useCallback(async (): Promise<void> => {
    const [kinds, editKeyList, listing] = await Promise.all([
      listCandidateKinds(),
      listCandidateEditKeys(),
      listMaterialCandidates(materialId),
    ]);
    setEditKeys(buildEditKeyMap(editKeyList));
    const collected = collectCandidates(listing.pending);
    const extra = kinds.map((item) => item.key).filter((kind) => !isCandidateKind(kind));
    setCandidates({
      candidates: collected.candidates,
      unknownKinds: [...collected.unknownKinds, ...extra],
    });
    setDecided(collectDecidedCandidates(listing));
  }, [materialId]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const [kinds, editKeyList, listing] = await Promise.all([
          listCandidateKinds(),
          listCandidateEditKeys(),
          listMaterialCandidates(materialId),
        ]);
        setEditKeys(buildEditKeyMap(editKeyList));
        if (cancelled) return;
        const collected = collectCandidates(listing.pending);
        const extra = kinds.map((item) => item.key).filter((kind) => !isCandidateKind(kind));
        setCandidates({
          candidates: collected.candidates,
          unknownKinds: [...collected.unknownKinds, ...extra],
        });
        setDecided(collectDecidedCandidates(listing));
      } catch (cause) {
        if (!cancelled) setError(describeEditorError(cause));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [materialId]);

  /**
   * **对一条候选做决策**（**人的动作** · 候选**不许**自动变成正式标注）。
   *
   * ⚠️ **写回了包 → 重读素材**（人偶 / 队形图要看到新数据）；
   *   **只标记已处理** → 只重拉候选（包没变 → 不必重读）。
   */
  const decideCandidate = useCallback(
    async (
      candidate: Candidate,
      decision: CandidateDecision,
      elapsedMs: number,
      edits?: CandidateEdits,
    ): Promise<void> => {
      try {
        const payload = buildCandidateDecision(candidate, decision, elapsedMs, edits);
        const result = await decideMaterialCandidate(materialId, candidate.id, payload);
        // ⚠️⚠️ **「没写进包」必须让人看见**（审计 **CD5 · P2**）：
        //   后端**已经**给了 `note`（为什么没写）→ 原先**前端只读 `package_updated`**
        //   → `note` **全仓无人消费** → 请求 200 · 候选进了「已处理」· **包里什么都没写**
        //   → **界面零提示** → 用户以为改好了（**且不报错**）。
        //   → 现在**如实显示后端给的那句说明**（不是「没写包」三个字）。
        if (result.written) {
          setNotice(null);
        } else {
          setNotice('这条候选**没有写进素材包** —— ' + result.note);
        }
        if (result.package_updated) await reload();
        await reloadCandidates();
      } catch (cause) {
        setError(describeEditorError(cause));
      }
    },
    [materialId, reload, reloadCandidates],
  );

  /** 播放头的时刻（**秒** · 唯一的时间来源 = transport）。 */
  const playheadTime = session === null ? 0 : timeOfFrame(session.frame, session.fps);

  /** **成员列表**（下拉用；显示名来自 `choreo.members[]`）。 */
  const members = useMemo<readonly ToolbarMember[]>(() => {
    if (material === null) return [];
    // ⚠️ **显示名映射 = 队形图用的那一份**（审计 **CB5 · P3** · 唯一口径）。
    const names = memberLabelMap(material.choreo.members ?? []);
    return material.tracks.map((track) => ({
      id: track.memberId,
      label: memberLabel(track.memberId, names),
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
      {error === null ? null : <div className="app__error">{toPlainText(error)}</div>}
      {notice === null ? null : <div className="app__notice">{toPlainText(notice)}</div>}
      <div className={'editor__grid editor__grid--' + viewMode}>
        <div className="editor__slot editor__slot--source">
          <SourceVideoPane materialId={materialId} session={session} />
        </div>
        <div className="editor__slot editor__slot--figure">
          <PlayerPane containerRef={containerRef} />
        </div>
        <div className="editor__slot editor__slot--formation">
          <FormationPane
            members={formationMembers}
            rootTracks={formationRootTracks}
            formationEvents={formationEvents}
            time={playheadTime}
            presentation={formationTheme.presentation}
            background={formationTheme.background}
            onCommit={onFormationCommit}
          />
        </div>
      </div>
      <CandidateDrawer
        candidates={candidates.candidates}
        unknownKinds={candidates.unknownKinds}
        editKeys={editKeys}
        decided={decided}
        onAccept={(candidate, elapsedMs) => {
          void decideCandidate(candidate, 'accept', elapsedMs);
        }}
        onAcceptEdited={(candidate, edits, elapsedMs) => {
          void decideCandidate(candidate, 'accept_edited', elapsedMs, edits);
        }}
        onReject={(candidate, elapsedMs) => {
          void decideCandidate(candidate, 'reject', elapsedMs);
        }}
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
