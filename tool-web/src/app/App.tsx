/**
 * **工具端根组件**（阶段 ③：素材库视图 + 任务队列 + 导入弹窗）。
 *
 * ⚠️ **轮询**（实施计划 §6.2：v1 用**轮询**，不引入 SSE 复杂度）。
 * ⚠️ **宿主侧**：这里可以 `fetch` 本机 API（共享层不许 · `AGENTS.md` §4）。
 */

import { useCallback, useEffect, useState } from 'react';

import {
  cancelJob,
  createExportJob,
  listConflictReasons,
  listContentKinds,
  listExportableMaterialStatuses,
  listJobStatuses,
  listJobs,
  listMaterials,
  patchMaterialContentKind,
  retryJob,
  type ContentKind,
  type Job,
  type JobStatusRules,
  type Material,
} from '../api/client';
import { EditorView } from '../views/EditorView';
import { describeApiError } from './conflictNotice';
import { ImportDialog } from './ImportDialog';
import { JobQueue } from './JobQueue';
import { MaterialLibrary } from './MaterialLibrary';
import './app.css';

/** 轮询间隔（毫秒）。 */
const POLL_INTERVAL_MS = 2000;

/**
 * 把任意异常变成一句话（给界面看）。
 *
 * ⚠️ **冲突走分流**（审计 **BK3** · P3）：「别人改过」与「你写错了阶段」
 * 是**两种**提示 → **按拒因码分流**，**不解析中文措辞**。
 *
 * @param cause 异常
 * @param conflictReasons **后端给的**拒因码 → 类别
 * @returns 文案
 */
function messageOf(cause: unknown, conflictReasons: Readonly<Record<string, string>>): string {
  return describeApiError(cause, conflictReasons);
}

/**
 * 工具端根组件。
 *
 * @returns 组件
 */
export function App() {
  const [jobs, setJobs] = useState<readonly Job[]>([]);
  const [materials, setMaterials] = useState<readonly Material[]>([]);
  // ⚠️ **可导出状态集合 = 后端那一份**（审计 **BI5** · P3）：前端**不许**自带一份。
  const [exportableStatuses, setExportableStatuses] = useState<readonly string[]>([]);
  // ⚠️ **作业状态规则 = 后端那一份**（审计 **BK4** · P3）：前端**不许**自带状态字面量。
  const [jobStatusRules, setJobStatusRules] = useState<JobStatusRules>({
    statuses: [],
    retryable: [],
    cancellable: [],
    cancelStatus: '',
  });
  // ⚠️ **拒因码 → 类别 = 后端那一份**（审计 **BK3** · P3）：前端**不许**自带码表。
  const [conflictReasons, setConflictReasons] = useState<Readonly<Record<string, string>>>({});
  // ⚠️ **素材内容类型的取值机 = 后端那一份**（审计 **BW3** · **P3**）
  //   → 素材库里**补录入口**的下拉**从后端取** → 前端**不许自带一份枚举**。
  const [contentKinds, setContentKinds] = useState<readonly ContentKind[]>([]);
  const [collapsed, setCollapsed] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // ⚠️ **编辑台**：本棒只做**只读**的编辑台骨架（实施计划 **T22**）——
  //   拖拽 / 快捷键 / Undo 属 **T23**，共享层的队形图绘制属 **T25**。
  const [editingMaterialId, setEditingMaterialId] = useState<string | null>(null);

  const refresh = useCallback(async (): Promise<void> => {
    try {
      const [nextJobs, nextMaterials, nextExportable, nextRules, nextReasons, nextKinds] =
        await Promise.all([
          listJobs(),
          listMaterials(),
          listExportableMaterialStatuses(),
          listJobStatuses(),
          listConflictReasons(),
          listContentKinds(),
        ]);
      setJobs(nextJobs);
      setMaterials(nextMaterials);
      setExportableStatuses(nextExportable);
      setJobStatusRules(nextRules);
      setConflictReasons(nextReasons);
      setContentKinds(nextKinds);
    } catch (cause) {
      setError(messageOf(cause, conflictReasons));
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => {
      void refresh();
    }, POLL_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [refresh]);

  const onRetry = async (job: Job): Promise<void> => {
    try {
      // ⚠️ **原样回传当前状态**（审计 **BK4** · P3）：前端**不自带**状态字面量
      // → 由**后端**判它合不合法（不合法 → 409）。
      await retryJob(job.id, job.status);
      await refresh();
    } catch (cause) {
      setError(messageOf(cause, conflictReasons));
    }
  };

  const onCancel = async (job: Job): Promise<void> => {
    try {
      await cancelJob(job, jobStatusRules.cancelStatus);
      await refresh();
    } catch (cause) {
      setError(messageOf(cause, conflictReasons));
    }
  };

  /**
   * **补录素材内容类型**（审计 **BW3** · **P3**）。
   *
   * ⚠️ **诚实报错 ≠ 可修复**：旧库的行**没有**真值 → 组包**明确报错**
   *   → 现在素材库里**有一条补录的路**（**只改那一列**）。
   */
  const onSetContentKind = async (material: Material, contentKind: string): Promise<void> => {
    try {
      await patchMaterialContentKind(material.id, contentKind);
      await refresh();
    } catch (cause) {
      setError(messageOf(cause, conflictReasons));
    }
  };

  const onExport = async (material: Material): Promise<void> => {
    try {
      await createExportJob(material.id);
      await refresh();
    } catch (cause) {
      setError(messageOf(cause, conflictReasons));
    }
  };

  if (editingMaterialId !== null) {
    return (
      <EditorView
        materialId={editingMaterialId}
        onClose={() => {
          setEditingMaterialId(null);
        }}
      />
    );
  }

  return (
    <main className="app">
      <header className="app__header">
        <h1 className="app__title">DanceTool · 工具端</h1>
        <button type="button" className="button" onClick={() => setImportOpen(true)}>
          + 导入
        </button>
      </header>

      {error ? <div className="app__error">{error}</div> : null}

      <JobQueue
        jobs={jobs}
        collapsed={collapsed}
        rules={jobStatusRules}
        onToggle={() => setCollapsed((previous) => !previous)}
        onRetry={(job) => {
          void onRetry(job);
        }}
        onCancel={(job) => {
          void onCancel(job);
        }}
      />

      <MaterialLibrary
        materials={materials}
        exportableStatuses={exportableStatuses}
        contentKinds={contentKinds}
        onSetContentKind={(material, contentKind) => {
          void onSetContentKind(material, contentKind);
        }}
        onEdit={(material) => {
          setEditingMaterialId(material.id);
        }}
        onExport={(material) => {
          void onExport(material);
        }}
      />

      {importOpen ? (
        <ImportDialog
          conflictReasons={conflictReasons}
          onClose={() => setImportOpen(false)}
          onImported={() => {
            setImportOpen(false);
            void refresh();
          }}
        />
      ) : null}
    </main>
  );
}
