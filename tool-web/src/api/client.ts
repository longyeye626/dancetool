/**
 * **工具端的 API 客户端**（**宿主侧** → 允许 `fetch`）。
 *
 * ⚠️ **共享层的禁止项只管共享层**（`AGENTS.md` §4：core / player / tool）
 * → `tool-web` 是**宿主** → 这里可以发请求 → 但**只打本机**（R16）。
 *
 * ⚠️ **不许**把这段搬进 `@material/*`（共享层不许 fetch / 不许持久化）。
 */

/** 工具端 API 的基址（**本机回环** · R16 · 实施计划 §6.3）。 */
export const API_BASE = 'http://127.0.0.1:8765';

/** 作业行（= 后端的 `JobOut`）。 */
export interface Job {
  readonly id: string;
  readonly title: string;
  readonly source_kind: string;
  readonly source: string;
  readonly queue: string;
  readonly status: string;
  readonly stage: string;
  readonly progress: number;
  readonly error: string | null;
  readonly out_dir: string;
  readonly material_id: string | null;
  readonly created_at: string;
  readonly updated_at: string;
  /** **租约世代**（凭据来源 · 实施计划 §6.2）。 */
  readonly lease_epoch: number;
}

/** 素材行（= 后端的 `MaterialOut`）。 */
export interface Material {
  readonly id: string;
  readonly song: string;
  readonly artist: string | null;
  readonly version_type: string;
  readonly status: string;
  readonly path: string;
  readonly source_url: string;
  readonly license: string;
  readonly license_evidence: string;
  readonly reviewer: string;
  readonly reviewed_at: string;
  readonly source_kind: string | null;
  readonly source_captured_at: string;
  readonly stage_rotation: number;
  readonly created_at: string;
  readonly updated_at: string;
  readonly published_at: string | null;
}

/** **必填来源字段**的一项（后端给的清单 · 唯一真相源）。 */
export interface ImportField {
  readonly name: string;
  readonly label: string;
  readonly kind: 'text' | 'file';
  readonly required: boolean;
}

/** **机位档位**（后端给的四档）。 */
export interface StageRotationPreset {
  readonly key: string;
  readonly label: string;
  readonly radians: number;
}

/** **导入**的结果（一条作业 + 一条素材）。 */
export interface ImportResult {
  readonly job: Job;
  readonly material: Material;
}

/** 来源类型（`url` / `local`）。 */
export type SourceKind = 'url' | 'local';

/**
 * 发一次请求并把响应体解成 `T`。
 *
 * ⚠️ **失败不许静默**：非 2xx → 抛错（带状态码与响应体）→ 界面显示给用户。
 *
 * @param path 路径（相对 `API_BASE`）
 * @param init 请求选项
 * @returns 响应体
 */
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, init);
  if (!response.ok) {
    const body = await response.text();
    throw new Error(`${response.status} ${path}：${body}`);
  }
  return (await response.json()) as T;
}

/**
 * 列作业（**任务队列**）。
 *
 * @returns 作业列表
 */
export function listJobs(): Promise<Job[]> {
  return request<Job[]>('/api/jobs');
}

/**
 * 列素材（**素材库**）。
 *
 * @returns 素材列表
 */
export function listMaterials(): Promise<Material[]> {
  return request<Material[]>('/api/materials');
}

/**
 * 取**必填来源字段清单**（唯一真相源 = 后端）。
 *
 * @returns 字段清单
 */
export function listImportFields(): Promise<ImportField[]> {
  return request<ImportField[]>('/api/import-fields');
}

/**
 * 取**机位四档**（唯一真相源 = 后端）。
 *
 * @returns 档位列表
 */
export function listStageRotationPresets(): Promise<StageRotationPreset[]> {
  return request<StageRotationPreset[]>('/api/stage-rotation-presets');
}

/**
 * 取**允许导出（建导出作业）的素材状态**（唯一真相源 = 后端）。
 *
 * ⚠️ **为什么前端不许自带一份**（审计 **BI5** · P3）：前端原来把「导出」按钮
 * 钉死在 `status === 'reviewed'` → **比后端窄**（后端还许 `exported`）
 * → 「两处各说各话」→ 现在**从后端取**。
 *
 * @returns 状态名列表
 */
export function listExportableMaterialStatuses(): Promise<string[]> {
  return request<string[]>('/api/material-exportable-statuses');
}

/**
 * 导入（**一次登记素材 + 建一条作业**）。
 *
 * @param body 请求体
 * @returns 作业 + 素材
 */
export function importMaterial(body: unknown): Promise<ImportResult> {
  return request<ImportResult>('/api/imports', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

/**
 * 重试一条**失败 / 已取消**的作业（**显式入口** · 实施计划 §6.2）。
 *
 * @param jobId 作业 id
 * @param expectedStatus 调用方读到的旧状态
 * @returns 更新后的作业
 */
export function retryJob(jobId: string, expectedStatus: 'failed' | 'canceled'): Promise<Job> {
  return request<Job>(`/api/jobs/${jobId}/retry`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ expected_status: expectedStatus }),
  });
}

/**
 * 取消一条作业（**走普通回写**：`status='canceled'` + 期望旧值 + 租约凭据）。
 *
 * ⚠️ **凭据从哪来**：`Job.lease_epoch`（**原样带回** · 实施计划 §6.2）
 * → 已被领用的作业上**缺它就是 409**（不许静默失败）。
 *
 * @param job 作业行（**调用方读到的旧值**）
 * @returns 更新后的作业
 */
export function cancelJob(job: Job): Promise<Job> {
  return request<Job>(`/api/jobs/${job.id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      status: 'canceled',
      expected_status: job.status,
      expected_lease_epoch: job.lease_epoch,
    }),
  });
}

/**
 * 为一条素材建**导出作业**。
 *
 * @param materialId 素材 id
 * @returns 新建的作业
 */
export function createExportJob(materialId: string): Promise<Job> {
  return request<Job>(`/api/materials/${materialId}/export`, { method: 'POST' });
}
