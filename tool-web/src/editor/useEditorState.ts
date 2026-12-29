/**
 * **标注编辑状态**（实施计划 **T23** · 标注台 · 计划 §7.4）—— 工具私有。
 *
 * ⚠️ **编辑状态在工具侧**（计划 §7.4）：这是**编辑器**的事，不进共享层、不进素材包。
 * ⚠️ **拖拽时本地即时生效**（乐观更新），**松手后**才 PATCH 落盘（计划 §7.4 / §7.9）。
 *   → 「什么时候允许提交」由 drag.ts 的 isCommitDue 判定（**纯函数** → 可单测）。
 * ⚠️ **Undo / Redo 栈在工具侧**，深度 ≥ 50 步（计划 §7.4）→ undo-stack.ts。
 * ⚠️ **朝向覆盖的登记走 core 的 recordFacingOverride**（登记职责在 core，不在 UI）。
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  recordFacingOverride,
  type FacingOverrideReason,
  type Material,
} from '@material/material/core/model';

import { ApiError, listSectionLabels, patchMaterialAnnotations } from '../api/client';
import {
  buildTimelineEdits,
  setFacingOverrides,
  toPatch,
  type TimelineEdits,
} from './timeline-edit';
import {
  commitEdit,
  createUndoStack,
  pushEdit,
  redo,
  replacePresent,
  undo,
  type UndoStack,
} from './undo-stack';

/** 编辑状态对外的**接口**。 */
export interface EditorStateApi {
  /** 当前草稿（**素材没加载出来时是 null**）。 */
  readonly edits: TimelineEdits | null;
  /** 有没有**未落盘**的改动。 */
  readonly dirty: boolean;
  /** 正在落盘。 */
  readonly saving: boolean;
  /** 最近一次落盘的错误（**没有就 null**）。 */
  readonly error: string | null;
  /** 能不能撤销。 */
  readonly canUndo: boolean;
  /** 能不能重做。 */
  readonly canRedo: boolean;
  /** **段落标签的取值机**（**从后端取** —— 前端不许自带一份）。 */
  readonly sectionLabels: readonly string[];
  /** 记**一步**编辑（键盘触发的那种）并落盘。 */
  applyEdit(next: TimelineEdits): void;
  /** **拖拽开始**：把「拖之前」的值存下来。 */
  beginDragEdit(): void;
  /** **拖拽中**：本地即时生效（**不记历史、不落盘**）。 */
  previewDragEdit(next: TimelineEdits): void;
  /** **拖拽结束**：记一步 + 落盘。 */
  endDragEdit(): void;
  /** 撤销一步。 */
  undoEdit(): void;
  /** 重做一步。 */
  redoEdit(): void;
  /** **登记一段朝向覆盖**（**登记走 core** —— 界面只给帧号区间）。 */
  registerFacingOverride(
    memberId: string,
    startFrame: number,
    endFrame: number,
    reason: FacingOverrideReason,
  ): void;
}

/** 编辑状态的**入参**。 */
export interface EditorStateOptions {
  /** 运行时素材包（**没加载出来时是 null**）。 */
  readonly material: Material | null;
  /** 素材 id（**落盘用**）。 */
  readonly materialId: string;
  /** 落盘成功后回调（**回读包 → 重新对齐**）。 */
  readonly onResync?: (merged: unknown) => void;
}

/**
 * 把异常变成一句话（给界面看）。
 *
 * @param cause 异常
 * @returns 文案
 */
function describeError(cause: unknown): string {
  if (cause instanceof ApiError) {
    return (
      '写回失败（HTTP ' +
      cause.status +
      '）：' +
      (cause.serverDetail ?? cause.reason ?? '未知原因')
    );
  }
  return cause instanceof Error ? cause.message : String(cause);
}

/**
 * 建（并维护）标注编辑状态。
 *
 * @param options 入参
 * @returns 编辑状态
 */
export function useEditorState(options: EditorStateOptions): EditorStateApi {
  const { material, materialId, onResync } = options;
  const [edits, setDraft] = useState<TimelineEdits | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sectionLabels, setSectionLabels] = useState<readonly string[]>([]);
  const [historyVersion, setHistoryVersion] = useState(0);
  const stackRef = useRef<UndoStack<TimelineEdits> | null>(null);
  const baselineRef = useRef<TimelineEdits | null>(null);
  const dragBaseRef = useRef<TimelineEdits | null>(null);

  // ⚠️ **素材换了 → 重建草稿 + 清空历史**（旧素材的标注不该带过来）。
  useEffect(() => {
    if (material === null) {
      stackRef.current = null;
      baselineRef.current = null;
      setDraft(null);
      return;
    }
    const built = buildTimelineEdits(material);
    stackRef.current = createUndoStack(built);
    baselineRef.current = built;
    dragBaseRef.current = null;
    setDraft(built);
    setError(null);
    setHistoryVersion((count) => count + 1);
  }, [material]);

  // ⚠️ **段落标签从后端取**（唯一真相源 = schema · 前端不许自带一份）。
  useEffect(() => {
    let cancelled = false;
    void listSectionLabels()
      .then((labels) => {
        if (!cancelled) setSectionLabels(labels);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  const commit = useCallback(async (): Promise<void> => {
    const stack = stackRef.current;
    const baseline = baselineRef.current;
    if (stack === null || baseline === null) return;
    const patch = toPatch(stack.present, baseline);
    if (Object.keys(patch).length === 0) return;
    setSaving(true);
    setError(null);
    try {
      const merged = await patchMaterialAnnotations(materialId, patch);
      baselineRef.current = stack.present;
      onResync?.(merged);
    } catch (cause) {
      setError(describeError(cause));
    } finally {
      setSaving(false);
    }
  }, [materialId, onResync]);

  const applyEdit = useCallback(
    (next: TimelineEdits): void => {
      const stack = stackRef.current;
      if (stack === null) return;
      const updated = pushEdit(stack, next);
      stackRef.current = updated;
      setDraft(updated.present);
      setHistoryVersion((count) => count + 1);
      void commit();
    },
    [commit],
  );

  const beginDragEdit = useCallback((): void => {
    const stack = stackRef.current;
    if (stack === null) return;
    dragBaseRef.current = stack.present;
  }, []);

  const previewDragEdit = useCallback((next: TimelineEdits): void => {
    const stack = stackRef.current;
    if (stack === null) return;
    const updated = replacePresent(stack, next);
    stackRef.current = updated;
    setDraft(updated.present);
  }, []);

  const endDragEdit = useCallback((): void => {
    const stack = stackRef.current;
    const base = dragBaseRef.current;
    if (stack === null || base === null) return;
    const updated = commitEdit(stack, base);
    stackRef.current = updated;
    dragBaseRef.current = null;
    setDraft(updated.present);
    setHistoryVersion((count) => count + 1);
    void commit();
  }, [commit]);

  const undoEdit = useCallback((): void => {
    const stack = stackRef.current;
    if (stack === null) return;
    const updated = undo(stack);
    stackRef.current = updated;
    setDraft(updated.present);
    setHistoryVersion((count) => count + 1);
    void commit();
  }, [commit]);

  const redoEdit = useCallback((): void => {
    const stack = stackRef.current;
    if (stack === null) return;
    const updated = redo(stack);
    stackRef.current = updated;
    setDraft(updated.present);
    setHistoryVersion((count) => count + 1);
    void commit();
  }, [commit]);

  const registerFacingOverride = useCallback(
    (
      memberId: string,
      startFrame: number,
      endFrame: number,
      reason: FacingOverrideReason,
    ): void => {
      const stack = stackRef.current;
      const current = material;
      if (stack === null || current === null) return;
      const track = current.tracks.find((item) => item.memberId === memberId);
      const records = current.annotations?.facing_overrides;
      if (track === undefined || records === undefined) return;
      // ⚠️ **先复位成草稿里的那份** → core 的登记口与草稿**永远是同一份**。
      records.length = 0;
      for (const record of stack.present.facingOverrides) {
        records.push({
          member_id: record.memberId,
          start: record.start,
          end: record.end,
          reason: record.reason,
        });
      }
      // ⚠️ **登记职责在 core**（界面不许自己往包里拼 annotations.facing_overrides）。
      recordFacingOverride(track, startFrame, endFrame, reason);
      const next = records.map((record) => ({
        memberId: record.member_id,
        start: record.start,
        end: record.end,
        reason: record.reason,
      }));
      applyEdit(setFacingOverrides(stack.present, next));
    },
    [material, applyEdit],
  );

  const stack = stackRef.current;
  const baseline = baselineRef.current;
  const dirty =
    edits !== null && baseline !== null && !Object.is(edits, baseline) && historyVersion >= 0;

  return {
    edits,
    dirty,
    saving,
    error,
    canUndo: stack?.canUndo ?? false,
    canRedo: stack?.canRedo ?? false,
    sectionLabels,
    applyEdit,
    beginDragEdit,
    previewDragEdit,
    endDragEdit,
    undoEdit,
    redoEdit,
    registerFacingOverride,
  };
}
