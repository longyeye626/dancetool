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
  listExportableMaterialStatuses,
  listJobs,
  listMaterials,
  retryJob,
  type Job,
  type Material,
} from '../api/client';
import { ImportDialog } from './ImportDialog';
import { JobQueue } from './JobQueue';
import { MaterialLibrary } from './MaterialLibrary';
import './app.css';

/** 轮询间隔（毫秒）。 */
const POLL_INTERVAL_MS = 2000;

/**
 * 把任意异常变成一句话（给界面看）。
 *
 * @param cause 异常
 * @returns 文案
 */
function messageOf(cause: unknown): string {
  return cause instanceof Error ? cause.message : String(cause);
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
  const [collapsed, setCollapsed] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async (): Promise<void> => {
    try {
      const [nextJobs, nextMaterials, nextExportable] = await Promise.all([
        listJobs(),
        listMaterials(),
        listExportableMaterialStatuses(),
      ]);
      setJobs(nextJobs);
      setMaterials(nextMaterials);
      setExportableStatuses(nextExportable);
    } catch (cause) {
      setError(messageOf(cause));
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
      await retryJob(job.id, job.status === 'failed' ? 'failed' : 'canceled');
      await refresh();
    } catch (cause) {
      setError(messageOf(cause));
    }
  };

  const onCancel = async (job: Job): Promise<void> => {
    try {
      await cancelJob(job);
      await refresh();
    } catch (cause) {
      setError(messageOf(cause));
    }
  };

  const onExport = async (material: Material): Promise<void> => {
    try {
      await createExportJob(material.id);
      await refresh();
    } catch (cause) {
      setError(messageOf(cause));
    }
  };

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
        onExport={(material) => {
          void onExport(material);
        }}
      />

      {importOpen ? (
        <ImportDialog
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
