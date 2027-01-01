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
  /** **素材内容类型**（包内 `source.kind` 的**登记真值** · 审计 **BV1**）。 */
  readonly content_kind: string | null;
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

/**
 * **素材内容类型**的一项（后端给的取值机 · 审计 **BV1** · **P2**）。
 *
 * ⚠️ **前端不许自带取值机**（自带 = 两处各说各话 → schema 改了一个取值、
 *   前端还在 → **界面能选、后端不认**（不报错））。
 */
export interface ContentKind {
  readonly key: string;
  readonly label: string;
}

/** **导入**的结果（一条作业 + 一条素材）。 */
export interface ImportResult {
  readonly job: Job;
  readonly material: Material;
}

/**
 * 来源类型（`url` / `local`）—— **前端唯一的定义处**。
 *
 * ⚠️ **为什么只有一份**（审计 §0.84 前置清单第 6 条 · P3）：曾经 `api/client.ts` 与
 *   `app/importForm.ts` **各写一份** → 新增来源类型时**两处都会漏**
 *   → 两层各说各话、且**不报错** → 现在**只此一处**，其余引用它。
 */
export type SourceKind = 'url' | 'local';

/**
 * 来源类型的**取值机**（运行期数组）—— 与 {@link SourceKind} **同一份**。
 *
 * ⚠️ **为什么类型与数组放在一起**：类型是**编译期**的约束、数组是**运行期**的取值机
 *   → 两者是**两处字面量** → 改一处忘了另一处 → 界面能选、后端不认（**不报错**）
 *   → 下面的 {@link SourceKindSetIsExhaustive} 把这件事变成**编译错误**。
 */
export const SOURCE_KINDS = ['url', 'local'] as const satisfies readonly SourceKind[];

/**
 * **编译期断言**：`true` 当且仅当 `SourceKind` 的**每个**取值都列在 {@link SOURCE_KINDS} 里。
 *
 * ⚠️ **怎么用**：把 `false` 传给一个 `T extends true` 的别名 → **编译期直接报错**
 *   （漏改 → 编译红，而不是运行时才发现）。
 */
type AssertExhaustive<T extends true> = T;

/**
 * **编译期穷尽性断言**（类型 ↔ 取值机不许分叉）。
 *
 * 📌 **导出**是为了不被 `noUnusedLocals` 当成未使用的局部量剔除掉。
 */
export type SourceKindSetIsExhaustive = AssertExhaustive<
  Exclude<SourceKind, (typeof SOURCE_KINDS)[number]> extends never ? true : false
>;

/**
 * **作业状态的规则**（= 后端 `GET /api/job-statuses` 的响应形状）。
 *
 * ⚠️ **前端不许自带这些集合**（审计 **BK4** · P3）→ **全部从后端取**。
 */
export interface JobStatusRules {
  /** `jobs.status` 的取值机。 */
  readonly statuses: readonly string[];
  /** **可以重试**的起点。 */
  readonly retryable: readonly string[];
  /** **可以取消**的状态。 */
  readonly cancellable: readonly string[];
  /** **「取消」写入的目标状态**。 */
  readonly cancelStatus: string;
}

/**
 * **API 调用失败**（**带拒因码** · 审计 **BK3** · P3）。
 *
 * ⚠️ **为什么要有 `reason`**：409 的拒因码以前只是 `detail` 的**字符串前缀**
 * → 前端要**解析字符串**才能分流 → 改文案就**静默打断**分流
 * → 现在后端把码**单独放一个字段** → 前端**读字段**。
 */
export class ApiError extends Error {
  /** HTTP 状态码。 */
  readonly status: number;
  /** **拒因码**（409 时有；其余状态为 `null`）。 */
  readonly reason: string | null;
  /**
   * 后端给的**诊断正文**（`detail` 字段；读不到时为 `null`）。
   *
   * ⚠️ **为什么单独留一份**：错误响应的**原始 body** 是 JSON 文本 → 界面要显示
   *   「人话」就得把 `detail` 字段**解出来** → 解一次、存一次（别处直接用）。
   */
  readonly serverDetail: string | null;

  constructor(
    status: number,
    path: string,
    detail: string,
    reason: string | null,
    serverDetail: string | null = null,
  ) {
    super(`${status} ${path}：${detail}`);
    this.name = 'ApiError';
    this.status = status;
    this.reason = reason;
    this.serverDetail = serverDetail;
  }
}

/**
 * 从**错误响应体**里读出**拒因码**（**按字段读** · 不解析字符串）。
 *
 * ⚠️ **为什么这样读**：后端把码**单独放一个字段**（`reason`）→ 前端**按字段读**
 * → 不依赖 `[<码>]` 前缀、不依赖中文措辞 → **改文案不会静默打断分流**。
 *
 * @param body 错误响应体（**原始文本**）
 * @returns 拒因码（读不到时为 `null`）
 */
function extractReason(body: string): string | null {
  let parsed: unknown;
  try {
    parsed = JSON.parse(body);
  } catch {
    return null;
  }
  if (typeof parsed !== 'object' || parsed === null || !('reason' in parsed)) {
    return null;
  }
  const reason = (parsed as { reason: unknown }).reason;
  return typeof reason === 'string' ? reason : null;
}

/**
 * 从**错误响应体**里读出后端的**诊断正文**（`detail` 字段）。
 *
 * @param body 错误响应体（**原始文本**）
 * @returns 诊断正文（读不到时为 `null`）
 */
function extractServerDetail(body: string): string | null {
  let parsed: unknown;
  try {
    parsed = JSON.parse(body);
  } catch {
    return null;
  }
  if (typeof parsed !== 'object' || parsed === null || !('detail' in parsed)) {
    return null;
  }
  const detail = (parsed as { detail: unknown }).detail;
  return typeof detail === 'string' ? detail : null;
}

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
    throw new ApiError(
      response.status,
      path,
      body,
      extractReason(body),
      extractServerDetail(body),
    );
  }
  return (await response.json()) as T;
}

/**
 * 发一次请求并把响应体读成**二进制**（运动数据用）。
 *
 * ⚠️ **为什么单独一个**：`request` 走 `response.json()` → 运动数据是 **f32 裸字节**
 *   → 走 JSON 解析会**静默损坏**（二进制被当 UTF-8 文本解码）→ 必须单独一条路径。
 *
 * @param path 路径（相对 `API_BASE`）
 * @returns 响应体字节
 */
async function requestBinary(path: string): Promise<ArrayBuffer> {
  const response = await fetch(`${API_BASE}${path}`);
  if (!response.ok) {
    const body = await response.text();
    throw new ApiError(
      response.status,
      path,
      body,
      extractReason(body),
      extractServerDetail(body),
    );
  }
  return await response.arrayBuffer();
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
 * 取**拒因码 → 类别**（唯一真相源 = 后端 · 审计 **BK3** · P3）。
 *
 * ⚠️ **为什么前端不许自带码表**：自带一份 = **两处各说各话**
 * → 后端加了新码 → 前端**分不开** → 静默走错分支。
 *
 * @returns 拒因码 → 类别
 */
export function listConflictReasons(): Promise<Record<string, string>> {
  return request<Record<string, string>>('/api/conflict-reasons');
}

/**
 * 取**作业状态的取值机 + 两个派生集合**（唯一真相源 = 后端 · 审计 **BK4** · P3）。
 *
 * ⚠️ **为什么前端不许自带一份**：`JobQueue.tsx` 与 `App.tsx` 曾经**各写一份**
 * 作业状态字面量 → **界面比后端宽 / 窄** → **各说各话**。
 *
 * @returns 状态规则
 */
export function listJobStatuses(): Promise<JobStatusRules> {
  return request<JobStatusRules>('/api/job-statuses');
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
 * 取**素材内容类型**的取值机（唯一真相源 = 后端 · 由 schema 生成物推导）。
 *
 * ⚠️ **为什么前端不许自带一份**（审计 **BV1** · **P2**）：旧写法在组包那一步
 *   按 `version_type` **推导** → **编造的权属记录** → 现在**由人登记**。
 *
 * @returns 取值机列表
 */
export function listContentKinds(): Promise<ContentKind[]> {
  return request<ContentKind[]>('/api/content-kinds');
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
 * ⚠️ **为什么 `expectedStatus` 不再写成字面量联合**（审计 **BK4** · P3）：
 * 前端自带一份状态集合 = **各说各话** → 现在**原样回传**作业当前的状态
 * → **由后端**判它合不合法（**不合法 → 409**）。
 *
 * @param jobId 作业 id
 * @param expectedStatus 调用方读到的旧状态（**原样回传**）
 * @returns 更新后的作业
 */
export function retryJob(jobId: string, expectedStatus: string): Promise<Job> {
  return request<Job>(`/api/jobs/${jobId}/retry`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ expected_status: expectedStatus }),
  });
}

/**
 * 取消一条作业（**走普通回写**：写「取消」状态 + 期望旧值 + 租约凭据）。
 *
 * ⚠️ **凭据从哪来**：`Job.lease_epoch`（**原样带回** · 实施计划 §6.2）
 * → 已被领用的作业上**缺它就是 409**（不许静默失败）。
 *
 * ⚠️ **「取消」写哪个状态 = 后端给**（审计 **BK4** · P3）→ 前端**不自带字面量**。
 *
 * @param job 作业行（**调用方读到的旧值**）
 * @param cancelStatus **「取消」的目标状态**（后端给的那一份）
 * @returns 更新后的作业
 */
export function cancelJob(job: Job, cancelStatus: string): Promise<Job> {
  return request<Job>(`/api/jobs/${job.id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      status: cancelStatus,
      expected_status: job.status,
      expected_lease_epoch: job.lease_epoch,
    }),
  });
}

/**
 * 取**素材包**（**原样**的 `package.json`）—— **编辑台的数据来源**（实施计划 **T22**）。
 *
 * ⚠️ **只读**：这个调用**不改**任何状态（后端那两个端点都是只读的）。
 * ⚠️ **失败不许静默**：素材不存在 / 包不在位 → 后端给 **404 + 拒因码**
 *   → 这里抛 {@link ApiError}（**带 `reason`**）→ 界面据此提示，**不返回空包**。
 *
 * @param materialId 素材 id
 * @returns 包 JSON（**未经信任** → 下游须自己收窄）
 */
export function fetchMaterialPackage(materialId: string): Promise<unknown> {
  return request<unknown>(`/api/materials/${materialId}/package`);
}

/**
 * 取**某成员的运动二进制**（实施计划 **T22**）。
 *
 * ⚠️ **路径由后端按包内容推导**（客户端**不能**指定路径）→ 目录穿越在后端就被拒。
 *
 * @param materialId 素材 id
 * @param memberId 成员 id
 * @returns 轨数据字节
 */
export function fetchMaterialMotion(materialId: string, memberId: string): Promise<ArrayBuffer> {
  return requestBinary(
    `/api/materials/${materialId}/motion/${encodeURIComponent(memberId)}`,
  );
}

/**
 * **写回某成员的运动二进制**（实施计划 **T24**）的落盘结果。
 */
export interface MaterialMotionResult {
  /** 成员 id。 */
  readonly member_id: string;
  /** 写到的**包内相对路径**（后端按包内容推导 → 客户端**不能**指定）。 */
  readonly data: string;
  /** 落盘的字节数。 */
  readonly bytes: number;
}

/**
 * **写回某成员的运动二进制**（实施计划 **T24**）—— **裸二进制**请求体。
 *
 * ⚠️ **路径由后端按素材 id + 成员 id 推导**（客户端**不能**指定路径）。
 * ⚠️ **长度必须与轨长相符** → 不符 = 后端 **400 + 拒因码**（数据损坏，不落盘）。
 * ⚠️ **失败不许静默**：后端给 **4xx / 5xx + 拒因码** → 这里抛 {@link ApiError}。
 *
 * @param materialId 素材 id
 * @param memberId 成员 id
 * @param bytes 新的轨数据字节
 * @returns 落盘结果
 */
export function putMaterialMotion(
  materialId: string,
  memberId: string,
  bytes: ArrayBuffer,
): Promise<MaterialMotionResult> {
  return request<MaterialMotionResult>(
    `/api/materials/${materialId}/motion/${encodeURIComponent(memberId)}`,
    {
      method: 'PUT',
      headers: { 'Content-Type': 'application/octet-stream' },
      body: new Uint8Array(bytes),
    },
  );
}

/**
 * **批量写回**里的**一个成员**（实施计划 **T24** · 审计 **BU2 / BU3**）。
 */
export interface MaterialMotionMember {
  /** 成员 id（**必须在包内 `choreo.tracks[]` 里**）。 */
  readonly member_id: string;
  /** 新的轨数据（**base64** · JSON 请求体只能带文本）。 */
  readonly data_base64: string;
}

/**
 * **朝向覆盖登记**的一条（包内 `annotations.facing_overrides[]` 的形状）。
 *
 * ⚠️ **由 core 的 `recordFacingOverride` 算出**（审计 **BU3**）→ 前端**不许**自己拼。
 */
export interface FacingOverrideRecord {
  /** 成员 id。 */
  readonly member_id: string;
  /** 区间起始（**秒** · 闭）。 */
  readonly start: number;
  /** 区间结束（**秒** · 开）。 */
  readonly end: number;
  /** 覆盖原因（`manual_flip` / `manual_point` / `temporal_disambig`）。 */
  readonly reason: string;
}

/**
 * **批量写回**的结果（实施计划 **T24** · 审计 **BU2 / BU3**）。
 */
export interface MaterialMotionBatchResult {
  /** 每个成员的落盘结果。 */
  readonly members: readonly {
    readonly member_id: string;
    readonly data: string;
    readonly bytes: number;
  }[];
  /** 落盘的朝向覆盖登记**条数**（**登记一次** · 不重复登记）。 */
  readonly facing_overrides: number;
  /** 这次是不是**改了 `package.json`**（带登记时才是 `true`）。 */
  readonly package_updated: boolean;
  /** 素材的 `updated_at`（**写回会刷新它** · 审计 **BU5**）。 */
  readonly updated_at: string;
}

/**
 * **批量写回运动数据**（实施计划 **T24** · 审计 **BU2 / BU3**）—— **一个请求**。
 *
 * ⚠️ **为什么要有批量端点**：多成员批量翻转若逐个 PUT → 中途失败 → 前 k−1 个
 *   **已落盘**、第 k 个没改 → 素材停在**半改状态**，且**重做会重复登记**
 *   → 现在**一次请求写 N 个成员**：**要么全成、要么全不成**。
 *
 * ⚠️ **登记与写回是同一个请求**（审计 **BU3**）：`facingOverrides` 由
 *   **core 的 `recordFacingOverride`** 算好随请求提交 → 后端**一起落盘**
 *   → 数据与登记**不会**分叉（不变式 ⑧ **不会**假红）。
 *
 * ⚠️ **失败不许静默**：后端给 **4xx / 5xx + 拒因码** → 这里抛 {@link ApiError}。
 *
 * @param materialId 素材 id
 * @param members 要写的成员（**同一成员不许出现两次**）
 * @param facingOverrides 新的**完整**朝向覆盖登记（不给 = 这次不登记）
 * @returns 落盘结果
 */
export function putMaterialMotionBatch(
  materialId: string,
  members: readonly MaterialMotionMember[],
  facingOverrides?: readonly FacingOverrideRecord[],
): Promise<MaterialMotionBatchResult> {
  return request<MaterialMotionBatchResult>(
    `/api/materials/${materialId}/motion`,
    {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        members,
        ...(facingOverrides === undefined ? {} : { facing_overrides: facingOverrides }),
      }),
    },
  );
}

/**
 * **代理视频**的 URL（给 `<video src>` 用 · 实施计划 **T22**）。
 *
 * ⚠️ **为什么给 URL 而不是 blob**：代理视频是**流式**端点 → `<video>` 自己拉
 *   → 不必把整段视频搬进内存。
 * ⚠️ **Range 请求仍然支持**（后端按字节范围返回）→ **但源视频没有原生控件**
 *   （审计 **BO4 · P2**：原生进度条 = 界面上的**第二个时间源**）
 *   → **拖动进度条属 T23**（时间轴拖拽）→ 本棒**不提供**。
 * ⚠️ **代理视频在 `jobs/<job_id>/proxy.mp4`**（作业目录 · **用完即删**）
 *   → 作业被清理后这个 URL 会 **404** → 界面据此提示「源视频不可用」。
 *
 * @param materialId 素材 id
 * @returns 代理视频 URL
 */
export function materialProxyUrl(materialId: string): string {
  return `${API_BASE}/api/materials/${materialId}/proxy`;
}

/**
 * 取**段落标签的取值机**（唯一真相源 = 后端 · 由 schema 生成物推导）。
 *
 * ⚠️ **前端不许自带一份**（与作业状态 / 来源类型同款口径）：
 *   自带 = **两处各说各话** → 界面能选、后端不认（**不报错**）。
 *
 * @returns 段落标签列表
 */
export function listSectionLabels(): Promise<string[]> {
  return request<string[]>('/api/section-labels');
}

/**
 * **写回标注**（实施计划 **T23** · 标注台）—— 合并进素材包并落盘。
 *
 * ⚠️ **路径由后端按素材 id 推导**（客户端**不能**指定路径）。
 * ⚠️ **失败不许静默**：素材不存在 / 包不在位 / 请求体不合法 → 后端给 **4xx + 拒因码**
 *   → 这里抛 {@link ApiError}（**带 reason**）→ 界面据此提示。
 *
 * @param materialId 素材 id
 * @param patch patch 文档（**键名 = 包内字段名**）
 * @returns 合并后的包（**后端返回**）
 */
export function patchMaterialAnnotations(materialId: string, patch: unknown): Promise<unknown> {
  return request<unknown>(`/api/materials/${materialId}/annotations`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(patch),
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

/**
 * **补录素材内容类型**（审计 **BW3** · **P3**）—— **只改那一列**。
 *
 * ⚠️ **为什么要有它**：旧库的行**没有** `content_kind` 真值 → 组包**明确报错**
 *   （审计 **BV1**）→ 但**诚实报错 ≠ 可修复** → 现在**有一条补录的路**。
 * ⚠️ **取值机从后端取**（`GET /api/content-kinds`）→ 前端**不许自带一份**。
 *
 * @param materialId 素材 id
 * @param contentKind 内容类型（**必须在后端给的取值机里**）
 * @returns 更新后的素材行
 */
export function patchMaterialContentKind(
  materialId: string,
  contentKind: string,
): Promise<Material> {
  return request<Material>(`/api/materials/${materialId}/content-kind`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ content_kind: contentKind }),
  });
}

/** **走位的一个帧**（队形图拖拽 → 落库）。 */
export interface FormationRootPoint {
  /** 全局帧号。 */
  readonly frame: number;
  /** 走位横坐标（**米**）。 */
  readonly x: number;
  /** 走位纵深坐标（**米**）。 */
  readonly z: number;
}

/** **朝向的一个帧**（拖朝向箭头 → 8 点整数档）。 */
export interface FormationFacingPoint {
  /** 全局帧号。 */
  readonly frame: number;
  /** 朝向角（**弧度**）。 */
  readonly facing: number;
}

/** **队形编辑写回**的结果（实施计划 **T25**）。 */
export interface FormationMemberWriteResult {
  /** 成员 id。 */
  readonly member_id: string;
  /** 写到的**包内相对路径**。 */
  readonly data: string;
  /** 落盘的字节数。 */
  readonly bytes: number;
  /** 实际写入的帧数。 */
  readonly frames: number;
  /** 落盘的朝向覆盖登记**条数**（带登记时才有）。 */
  readonly facing_overrides?: number;
  /** 这次是不是**改了 `package.json`**。 */
  readonly package_updated?: boolean;
  /** 素材的 `updated_at`（**写回会刷新它**）。 */
  readonly updated_at: string;
}

/**
 * **写回某成员的走位**（实施计划 **T25** · 队形图拖拽的落库通道）。
 *
 * ⚠️ **逐帧的值由前端算好**（关键点之间的**折线**只有一份实现 —— 共享层）
 *   → 后端**只写**、**不另算一套**（两份算法迟早分叉 → 同一处拖拽做出两种结果）。
 *
 * @param materialId 素材 id
 * @param memberId 成员 id
 * @param points 逐帧的走位
 * @returns 写回结果
 */
export function patchMaterialMemberRoot(
  materialId: string,
  memberId: string,
  points: readonly FormationRootPoint[],
): Promise<FormationMemberWriteResult> {
  return request<FormationMemberWriteResult>(
    `/api/materials/${materialId}/members/${encodeURIComponent(memberId)}/root`,
    {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ points }),
    },
  );
}

/**
 * **写回某成员的朝向**（实施计划 **T25** · 拖朝向箭头）。
 *
 * ⚠️ **登记与数据同一个请求**（审计 **BU3**）→ `facingOverrides` 随请求提交
 *   → 数据改了、登记没改 → 不变式 ⑧ **假红** → 现在**不会**分叉。
 *
 * @param materialId 素材 id
 * @param memberId 成员 id
 * @param facing 逐帧的朝向
 * @param facingOverrides 新的**完整**朝向覆盖登记（不给 = 这次不登记）
 * @returns 写回结果
 */
export function patchMaterialMemberFacing(
  materialId: string,
  memberId: string,
  facing: readonly FormationFacingPoint[],
  facingOverrides?: readonly FacingOverrideRecord[],
): Promise<FormationMemberWriteResult> {
  return request<FormationMemberWriteResult>(
    `/api/materials/${materialId}/members/${encodeURIComponent(memberId)}`,
    {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        facing,
        ...(facingOverrides === undefined ? {} : { facing_overrides: facingOverrides }),
      }),
    },
  );
}

/**
 * **候选类别**的一项（后端给的取值机 · 唯一真相源 = **管线那一份** · 实施计划 **T26**）。
 *
 * ⚠️ **前端不许自带一份取值机**（与 `content-kinds` / 作业状态同款口径）
 *   → 候选类别决定「**接受**写回包的哪一块」→ 两处各说各话 = 界面能选、后端不认
 *   （**不报错**）。
 */
export interface CandidateKindOption {
  /** 类别的键（**机器可读**）。 */
  readonly key: string;
  /** 显示名（**后端给** · 前端不许自己编）。 */
  readonly label: string;
}

/**
 * **人工改稿**（后端留痕里的那一份 · 审计 **CE1 · P2**）。
 *
 * ⚠️ **唯一出处 = 本文件**（前端来源类型去重）→ `editor/candidates.ts` 只**引用**它。
 */
export interface CandidateRecordEdits {
  /** 改后的起始（**秒**）。 */
  readonly start?: number;
  /** 改后的结束（**秒**）。 */
  readonly end?: number;
  /** **人工备注**（人在「改后接受」里填的那句）。 */
  readonly note?: string;
}

/**
 * 后端给的**一条候选**（**未经信任** → 收窄在 `editor/candidates.ts` 里做）。
 */
export interface MaterialCandidate {
  /** **稳定 id**（由后端派生 · 客户端不许自己拼）。 */
  readonly id: string;
  /** 类别。 */
  readonly kind: string;
  /** 显示名。 */
  readonly label: string;
  /** 起始（**秒**）。 */
  readonly start: number;
  /** 结束（**秒**）。 */
  readonly end: number;
  /** 判据代号。 */
  readonly reason: string;
  /** 补充信息（**只读**）。 */
  readonly detail: Record<string, unknown>;
  /** 决策（**待处理** = `null`）。 */
  readonly decision: string | null;
  /** 决策时刻（**ISO** · 待处理 = `null`）。 */
  readonly decided_at: string | null;
  /** **人工耗时**（**毫秒** · 待处理 = `null`）。 */
  readonly elapsed_ms: number | null;
  /** 这次决策**有没有写包**（待处理 = `null`）。 */
  readonly written: boolean | null;
  /**
   * **人工改稿**（后端留痕里的那一份 · 审计 **CE1 · P2**）。
   *
   * ⚠️ **缺省不崩**：老素材的留痕里**没有**它 → `null` → 界面上不显示。
   */
  readonly edits?: CandidateRecordEdits | null;
  /** **改前**的起始（**秒** · 老素材没有 → `null`）。 */
  readonly original_start?: number | null;
  /** **改前**的结束（**秒** · 老素材没有 → `null`）。 */
  readonly original_end?: number | null;
  /**
   * **说明**（写进了哪里 / **为什么没写** · 审计 **CD5 · P2**）。
   *
   * ⚠️ **`written === false` 时这一句是唯一的解释** → 界面**必须**显示它
   *   （否则「接受却没写进包」→ 用户以为改好了 → **且不报错**）。
   */
  readonly note?: string | null;
}

/**
 * 一条素材的**候选**（三段 · 实施计划 **T26**）。
 *
 * ⚠️ **拒绝过的不在 `pending` 里**（计划 §10.2 第 5 条：避免下次又被提出来）。
 */
export interface MaterialCandidateList {
  /** 待处理。 */
  readonly pending: readonly MaterialCandidate[];
  /** 已接受。 */
  readonly accepted: readonly MaterialCandidate[];
  /** 已拒绝。 */
  readonly rejected: readonly MaterialCandidate[];
  /** 待处理条数。 */
  readonly count: number;
}

/**
 * **候选决策**的结果（**写了什么 / 没写什么**都如实报）。
 */
export interface CandidateDecisionResult {
  /** 候选 id。 */
  readonly candidate_id: string;
  /** 类别。 */
  readonly kind: string;
  /** 决策。 */
  readonly decision: string;
  /** 这次**有没有写包**。 */
  readonly written: boolean;
  /** 素材包**有没有变**。 */
  readonly package_updated: boolean;
  /** 决策时刻（**ISO**）。 */
  readonly decided_at: string;
  /** **人工耗时**（**毫秒**）。 */
  readonly elapsed_ms: number;
  /** 说明（**给人看**）。 */
  readonly note: string;
}

/**
 * 取**候选类别的取值机**（唯一真相源 = 后端 · 实施计划 **T26**）。
 *
 * @returns 候选类别列表
 */
export function listCandidateKinds(): Promise<CandidateKindOption[]> {
  return request<CandidateKindOption[]>('/api/candidates/kinds');
}

/**
 * **某个候选类别支持的改稿键**（后端给的清单 · 唯一真相源 · 审计 **CA1 · P3**）。
 *
 * ⚠️ **前端不许自带一份**：自带 = **两处各说各话** → 界面能填、后端**当场拒**
 * （422 `candidate_edit_not_supported` · **不报错**地失败）。
 */
export interface CandidateEditKeys {
  /** 类别的键（**机器可读**）。 */
  readonly kind: string;
  /** 该类别支持的改稿键（`start` / `end` / `note` 的子集）。 */
  readonly keys: readonly string[];
}

/**
 * 取**每个候选类别支持哪些改稿键**（唯一真相源 = 后端 · 审计 **CA1 · P3**）。
 *
 * ⚠️ **为什么必须有它**：后端**按类别限制**可改的键 → 前端不知道
 * → 界面上给出的操作**必被 422 拒**（例：给 8 拍组填「备注」）
 * → 另一头「8 拍组改 `end`」在界面上**根本不可达**。
 *
 * @returns 改稿键清单
 */
export function listCandidateEditKeys(): Promise<CandidateEditKeys[]> {
  return request<CandidateEditKeys[]>('/api/candidates/edit-keys');
}

/**
 * 取**这条素材的候选**（待处理 / 已接受 / 已拒绝）。
 *
 * ⚠️ **路径由后端按素材 id 推导**（客户端**不能**指定路径）。
 *
 * @param materialId 素材 id
 * @returns 候选列表
 */
export function listMaterialCandidates(materialId: string): Promise<MaterialCandidateList> {
  return request<MaterialCandidateList>(
    `/api/materials/${encodeURIComponent(materialId)}/candidates`,
  );
}

/**
 * **对一条候选做决策**（接受 / 改后接受 / 拒绝 · 实施计划 **T26**）。
 *
 * ⚠️ **候选不许自动变成正式标注**（`AGENTS.md` §7.2）→ 这里是**人的动作**。
 * ⚠️ **每条决策都带耗时**（`elapsed_ms` 必填 · 计划 §10.3 的验收指标）。
 * ⚠️ **失败不许静默**：后端给 **4xx / 5xx + 拒因码** → 这里抛 {@link ApiError}。
 *
 * @param materialId 素材 id
 * @param candidateId 候选 id（**由后端派生**）
 * @param payload 决策载荷
 * @returns 决策结果
 */
export function decideMaterialCandidate(
  materialId: string,
  candidateId: string,
  payload: {
    readonly decision: string;
    readonly elapsed_ms: number;
    readonly start?: number;
    readonly end?: number;
    readonly note?: string;
  },
): Promise<CandidateDecisionResult> {
  return request<CandidateDecisionResult>(
    `/api/materials/${encodeURIComponent(materialId)}/candidates/${encodeURIComponent(candidateId)}/decision`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    },
  );
}
