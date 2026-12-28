/**
 * **编辑台**（实施计划 **T22** · 源视频 + 人偶 + 俯视队形图 + 时间轴 · **统一 `t`**）。
 *
 * ⚠️ **统一 `t`**（计划 §7.2）：**一个**绝对时间 `t` 驱动所有层 ——
 *   人偶（共享渲染器）· 时间轴播放头 · 队形图的成员位置 · 源视频的跟随。
 *   → **一个 Transport + 一个 Player**（不是「每个面板各来一个」）。
 * ⚠️ **读什么一律从素材包读**（拍点 / 段落 / cue / 队形点 / 低置信度段 …）。
 * ⚠️ **本棒只读**：拖拽 / 快捷键 / Undo 属 **T23**；共享层的 `drawFormation` 属 **T25**。
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import type { Material } from '@material/material/core/model';

import { ApiError } from '../api/client';
import { collectFormationPoints } from '../editor/formation-model';
import { buildEditorTimeline, loadEditorMaterial, readFormationEntries } from '../editor/material-source';
import { useEditorSession } from '../editor/use-editor-session';
import { FormationPane } from '../panes/FormationPane';
import { PlayerPane } from '../panes/PlayerPane';
import { SourceVideoPane } from '../panes/SourceVideoPane';
import { TimelinePane } from '../panes/TimelinePane';
import { ToolbarPane } from '../panes/ToolbarPane';
import '../app/editor.css';

interface Props {
  /** 要编辑的素材 id。 */
  readonly materialId: string;
  /** 回素材库。 */
  readonly onClose: () => void;
}

/**
 * 把任意异常变成一句话（给界面看）。
 *
 * ⚠️ **按拒因码说话**（审计 **BK3** 的同款口径）：后端给 **404 + 拒因码**
 *   → 界面读**码**、不解析中文措辞 → 改文案**不会**静默打断分流。
 *
 * @param cause 异常
 * @returns 文案
 */
function describeEditorError(cause: unknown): string {
  if (cause instanceof ApiError) {
    return `读取素材失败（HTTP ${cause.status}）：${cause.serverDetail ?? cause.reason ?? '未知原因'}`;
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

  const containerRef = useCallback((node: HTMLDivElement | null): void => {
    setContainer(node);
  }, []);

  useEffect(() => {
    let cancelled = false;
    setError(null);
    setMaterial(null);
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

  const session = useEditorSession(material, container);
  // ⚠️ **当前帧号**读会话的**取值器**（会话**身份**跨帧不变 · 审计 BO6）
  // → 值照样每帧更新，但**不**让依赖 `session` 的 memo 每帧失效。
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

  return (
    <main className="editor">
      <ToolbarPane session={session} materialId={materialId} onClose={onClose} />
      {error === null ? null : <div className="app__error">{error}</div>}
      <div className="editor__grid">
        <SourceVideoPane materialId={materialId} session={session} />
        <PlayerPane containerRef={containerRef} />
        <FormationPane points={formation} />
      </div>
      {timeline === null ? null : <TimelinePane model={timeline} frame={currentFrame} />}
    </main>
  );
}
