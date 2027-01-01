/**
 * **候选抽屉的数据口径**（实施计划 **T26** · 阶段 ⑦ · 候选确认闭环）—— **纯函数**。
 *
 * ⚠️ **候选不是权威值**：机器给候选，**人只确认**（`AGENTS.md` §7.2：
 *   发布前人工确认 · 候选**不许**自动变成正式标注）→ 「接受」是**人的动作**。
 *
 * ⚠️ **候选类别不许自带一份**（运行期取值机 = 后端 `GET /api/candidates/kinds` ·
 *   唯一真相源 = **管线那一份**）→ 本文件里的 `CANDIDATE_KINDS` 只是
 *   **编译期**的类型约束（收窄用），**运行期**的类别**从后端取**。
 *   → 两者的一致性由**跨层用例**守着（后端取值机 vs 前端编译期清单）。
 *
 * ⚠️ **本仓没有 jsdom** → 组件本体渲染不出来 → **可测的那一半必须抽成纯函数**
 *   （与 `timeline-edit.ts` / `motion-edit.ts` 同款口径）。
 */

// ⚠️ **类型来源唯一**（前端来源类型去重）→ 留痕的「人工改稿」形状只在 `api/client.ts` 定义。
import type { CandidateRecordEdits } from '../api/client';

/** **候选**的一类（**编译期**联合类型 · **运行期**取值机从后端取）。 */
export type CandidateKind =
  | 'eight_count'
  | 'facing_block'
  | 'formation_change'
  | 'low_confidence';

/**
 * **候选类别**的**编译期**清单（**只用于收窄**）。
 *
 * ⚠️ **为什么它不是「取值机」**：取值机**只有一份** = 后端那个端点
 *   （`pipeline.candidates` 派生）→ 前端自带一份运行期清单 = **各说各话**
 *   → 界面能选、后端不认（**不报错**）。
 *   → 这里只是**类型**：后端加了新类别而前端还没跟上时，
 *   {@link collectCandidates} 会把那些候选**如实报出来**（不静默丢）。
 */
export const CANDIDATE_KINDS = [
  'eight_count',
  'facing_block',
  'formation_change',
  'low_confidence',
] as const satisfies readonly CandidateKind[];

/** **决策**的一类（接受 / 改后接受 / 拒绝）。 */
export type CandidateDecision = 'accept' | 'accept_edited' | 'reject';

/** 后端给的**一条候选**（**未经信任** → 收窄在 {@link collectCandidates} 里做）。 */
export interface RawCandidate {
  /** **稳定 id**（由后端派生 · 客户端不许自己拼）。 */
  readonly id: string;
  /** 类别（**取值机外的值**可能出现 → 收窄时报出来）。 */
  readonly kind: string;
  /** 显示名（**后端给** · 前端不许自己编）。 */
  readonly label: string;
  /** 起始（**秒**）。 */
  readonly start: number;
  /** 结束（**秒**）。 */
  readonly end: number;
  /** 判据代号（**机器可读**）。 */
  readonly reason: string;
  /** 补充信息（**只读**）。 */
  readonly detail?: Readonly<Record<string, unknown>>;
  /**
   * 决策（**待处理** = `null` / 缺省）。
   *
   * ⚠️ **为什么要有这一项**（审计 **BZ8 · P3**）：「这条被人处理过没有」
   *   **只存在于**已接受 / 已拒绝两段里 → 前端**必须**读它 → 才画得出「已处理」。
   */
  readonly decision?: string | null;
  /** 决策时刻（**ISO** · 待处理 = `null`）。 */
  readonly decided_at?: string | null;
  /** **人工耗时**（**毫秒** · 待处理 = `null`）。 */
  readonly elapsed_ms?: number | null;
  /** 这次决策**有没有写包**（待处理 = `null`）。 */
  readonly written?: boolean | null;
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

/** 一条候选（**界面用的形状** · 类别**已收窄**）。 */
export interface Candidate {
  /** **稳定 id**（React key + 决策请求都用它）。 */
  readonly id: string;
  /** 类别（**收窄后**）。 */
  readonly kind: CandidateKind;
  /** 显示名（**后端给**）。 */
  readonly label: string;
  /** 起始（**秒**）。 */
  readonly start: number;
  /** 结束（**秒**）。 */
  readonly end: number;
  /** 判据代号（**机器可读**）。 */
  readonly reason: string;
}

/** {@link collectCandidates} 的结果。 */
export interface CollectedCandidates {
  /** **认得**的候选（界面按它渲染）。 */
  readonly candidates: readonly Candidate[];
  /**
   * **不认识**的类别（**如实报出来**，不静默丢）。
   *
   * ⚠️ **为什么要有这一项**：后端加了新类别而前端还没跟上 → 那些候选**直接消失**
   *   → 标注员**看不到**它们 → 「候选没生成」与「前端不认识」**分不开**。
   */
  readonly unknownKinds: readonly string[];
}

/**
 * **收窄一批候选**（后端给的 → 界面用的）。
 *
 * ⚠️ **类别在取值机外 → 如实报出来**（不静默丢 · 见 {@link CollectedCandidates}）。
 *
 * @param raw 后端给的候选
 * @returns 收窄后的候选 + 不认识的类别
 */
export function collectCandidates(raw: readonly RawCandidate[]): CollectedCandidates {
  const candidates: Candidate[] = [];
  const unknownKinds: string[] = [];
  for (const item of raw) {
    if (!isCandidateKind(item.kind)) {
      if (!unknownKinds.includes(item.kind)) unknownKinds.push(item.kind);
      continue;
    }
    candidates.push({
      id: item.id,
      kind: item.kind,
      label: item.label,
      start: item.start,
      end: item.end,
      reason: item.reason,
    });
  }
  return { candidates, unknownKinds };
}

/**
 * 某个类别**认不认得**（**编译期清单**那一族）。
 *
 * @param kind 类别
 * @returns 认得时为 `true`
 */
export function isCandidateKind(kind: string): kind is CandidateKind {
  return (CANDIDATE_KINDS as readonly string[]).includes(kind);
}

/** 一条**已处理**的候选（**界面用的形状**）。 */
export interface DecidedCandidate extends Candidate {
  /** 决策（`accept` / `accept_edited` / `reject`）。 */
  readonly decision: string;
  /** **人工耗时**（**毫秒** · 没有就 `null`）。 */
  readonly elapsedMs: number | null;
  /** 这次决策**有没有写包**（`null` = 不知道）。 */
  readonly written: boolean | null;
  /**
   * **人工备注**（人在「改后接受」里填的那句 · 没有就 `null`）。
   *
   * ⚠️ **为什么要有它**（审计 **CE1 · P2**）：人工备注**只存在于后端留痕里**
   *   → 读侧原先**把它丢了** → 界面上「已处理」那条**看不到人写了什么**
   *   → 「改了什么」**事后查不出来**（且**不报错**）。
   */
  readonly humanNote: string | null;
  /** **改前**的起始（**秒** · 没有就 `null`）。 */
  readonly originalStart: number | null;
  /** **改前**的结束（**秒** · 没有就 `null`）。 */
  readonly originalEnd: number | null;
  /**
   * **说明**（写进了哪里 / **为什么没写** · 没有就 `null`）。
   *
   * ⚠️ **`written === false` 时这是唯一的解释**（审计 **CD5 · P2**）。
   */
  readonly writeNote: string | null;
}

/** {@link collectDecidedCandidates} 的结果（**已处理**的那两段）。 */
export interface CollectedDecidedCandidates {
  /** **已接受**的。 */
  readonly accepted: readonly DecidedCandidate[];
  /** **已拒绝**的。 */
  readonly rejected: readonly DecidedCandidate[];
  /** 已处理的**总条数**（界面上那一句「已处理 N 条」）。 */
  readonly count: number;
  /** **认不得**的类别（**如实报出来**，不静默丢）。 */
  readonly unknownKinds: readonly string[];
}

/**
 * **收窄「已处理」的那两段**（后端给的 → 界面用的）。
 *
 * ⚠️ **为什么要有这个函数**（审计 **BZ8 · P3**）：后端**三段都返回**了
 * （待处理 / 已接受 / 已拒绝）→ 前端**只把待处理交给抽屉**
 * → 「这条被人处理过没有」**在界面上查不到**
 * → 标注员**看不到自己拒过什么** → 「拒绝过的不许再冒出来」这条规格
 * **在界面上不可验证**。
 *
 * @param listing 后端给的**三段**（这里只用已接受 / 已拒绝两段）
 * @returns 两段收窄后的结果 + 已处理条数
 */
export function collectDecidedCandidates(listing: {
  readonly accepted: readonly RawCandidate[];
  readonly rejected: readonly RawCandidate[];
}): CollectedDecidedCandidates {
  const accepted = collectDecided(listing.accepted);
  const rejected = collectDecided(listing.rejected);
  const unknownKinds = [...accepted.unknownKinds];
  for (const kind of rejected.unknownKinds) {
    if (!unknownKinds.includes(kind)) unknownKinds.push(kind);
  }
  return {
    accepted: accepted.items,
    rejected: rejected.items,
    count: accepted.items.length + rejected.items.length,
    unknownKinds,
  };
}

/** **决策**的显示名（**取值机** = 后端那三个 · 键不认识就用兜底）。 */
const DECISION_LABELS: Readonly<Record<string, string>> = {
  accept: '接受',
  accept_edited: '改后接受',
  reject: '拒绝',
};

/**
 * **说一句「这条被怎么处理的」**（**纯函数** · 界面上那一行）。
 *
 * ⚠️ **为什么要有它**（审计 **BZ8 · P3**）：「已处理」那一段**要看得懂**
 * → 只显示类别与时刻 → 看不出**是接受还是拒绝** → 等于没显示。
 *
 * @param candidate 一条已处理的候选
 * @returns 一句话（决策 · 写没写包 · 耗时）
 */
export function describeDecision(candidate: DecidedCandidate): string {
  const label = DECISION_LABELS[candidate.decision] ?? '已处理';
  const written =
    candidate.written === true
      ? '写进了包'
      : candidate.written === false
        ? '没写包'
        : '写没写包不知道';
  const elapsed =
    candidate.elapsedMs === null ? '耗时未知' : `耗时 ${(candidate.elapsedMs / 1000).toFixed(1)} 秒`;
  return `${label} · ${written} · ${elapsed}`;
}

/**
 * **说一句「这条改了些什么 / 为什么没写进包」**（**纯函数** · 界面上那一行明细）。
 *
 * ⚠️ **为什么要有它**（审计 **CE1 · P2** / **CD5 · P2**）：
 *   · **人工备注**（「改后接受」里人填的那句）**只在后端留痕里**
 *     → 读侧原先**把它丢了** → 界面上**看不见人写了什么**；
 *   · **改前 / 改后的区间** → 「到底改了哪一段」**查不出来**；
 *   · **说明**（写进了哪里 / **为什么没写**）→ 「接受却没写进包」时
 *     **这是唯一的解释** → 不显示 → 用户以为改好了（**且不报错**）。
 *
 * ⚠️ **没有就不显示**（老素材的留痕里没有这些字段 → 这一行是空的）。
 *
 * @param candidate 一条已处理的候选
 * @returns 一行明细（**空串** = 没有可说的）
 */
export function describeDecisionDetail(candidate: DecidedCandidate): string {
  const parts: string[] = [];
  if (candidate.humanNote !== null && candidate.humanNote !== '') {
    parts.push(`人工备注：${candidate.humanNote}`);
  }
  const startChange = describeTimeChange('起始', candidate.originalStart, candidate.start);
  if (startChange !== null) parts.push(startChange);
  const endChange = describeTimeChange('结束', candidate.originalEnd, candidate.end);
  if (endChange !== null) parts.push(endChange);
  if (candidate.writeNote !== null && candidate.writeNote !== '') {
    parts.push(
      candidate.written === false
        ? `⚠️ 没写进包 —— ${candidate.writeNote}`
        : `说明：${candidate.writeNote}`,
    );
  }
  return parts.join(' · ');
}

/**
 * **说一句「这个端点从哪儿改到哪儿」**（**纯函数** · 内部用）。
 *
 * ⚠️ **没改过就不说**（改前 = 改后 → 说了也是废话）。
 *
 * @param label 端点名（起始 / 结束）
 * @param before 改前的值（**秒** · `null` = 留痕里没有）
 * @param after 改后的值（**秒**）
 * @returns 一句话（`null` = 没有可说的）
 */
function describeTimeChange(label: string, before: number | null, after: number): string | null {
  if (before === null) return null;
  if (before === after) return null;
  return `${label}：改前 ${before.toFixed(2)}s → 改后 ${after.toFixed(2)}s`;
}

/**
 * **收窄一段「已处理」的候选**（**单段** · 内部用）。
 *
 * @param raw 后端给的那一段
 * @returns 收窄后的条目 + 不认识的类别
 */
function collectDecided(raw: readonly RawCandidate[]): {
  items: DecidedCandidate[];
  unknownKinds: string[];
} {
  const items: DecidedCandidate[] = [];
  const unknownKinds: string[] = [];
  for (const item of raw) {
    if (!isCandidateKind(item.kind)) {
      if (!unknownKinds.includes(item.kind)) unknownKinds.push(item.kind);
      continue;
    }
    const edits = item.edits;
    items.push({
      id: item.id,
      kind: item.kind,
      label: item.label,
      start: item.start,
      end: item.end,
      reason: item.reason,
      decision: item.decision ?? 'unknown',
      elapsedMs: typeof item.elapsed_ms === 'number' ? item.elapsed_ms : null,
      written: typeof item.written === 'boolean' ? item.written : null,
      // ⚠️ **留痕的四个字段**（审计 **CE1 · P2** / **CD5 · P2**）：
      //   人工备注 · 改前区间 · 说明 —— **缺省就是 `null`**（老素材没有 → 不显示）。
      humanNote: typeof edits?.note === 'string' ? edits.note : null,
      originalStart: typeof item.original_start === 'number' ? item.original_start : null,
      originalEnd: typeof item.original_end === 'number' ? item.original_end : null,
      writeNote: typeof item.note === 'string' ? item.note : null,
    });
  }
  return { items, unknownKinds };
}

/** **人工改稿**（**改后接受**时给后端的那几项）。 */
export interface CandidateEdits {
  /** 改后的起始（**秒**）。 */
  readonly start?: number;
  /** 改后的结束（**秒**）。 */
  readonly end?: number;
  /** 改后的备注。 */
  readonly note?: string;
}

/** 决策的**载荷**（后端要的形状）。 */
export interface CandidateDecisionPayload {
  /** 决策。 */
  readonly decision: CandidateDecision;
  /** **人工耗时**（**毫秒** · 计划 §10.3 的验收指标 → **每条决策都要带**）。 */
  readonly elapsed_ms: number;
  /** 改后的起始（**秒**）。 */
  readonly start?: number;
  /** 改后的结束（**秒**）。 */
  readonly end?: number;
  /** 改后的备注。 */
  readonly note?: string;
}

/**
 * **改稿键清单**（类别 → 该类别支持的改稿键）—— **后端给的那一份**（审计 **CA1 · P3**）。
 *
 * ⚠️ **前端不许自带一份**：后端**按类别限制**可改的键（`candidate_edit_not_supported`）
 * → 前端自带一份 → 界面给出的操作**必被 422 拒**（且**不报错**地失败）
 * → 另一头「8 拍组改 `end`」在界面上**根本不可达**。
 * → 所以：**取值机从后端取**（`GET /api/candidates/edit-keys`）→ 这里只做**派生**。
 */
export type CandidateEditKeyMap = Readonly<Record<string, readonly string[]>>;

/**
 * **改稿表单的字段**（**通用**的三个：起始 / 结束 / 备注）。
 *
 * ⚠️ **这不是「哪一类支持哪些键」**：那一份**只有后端有**
 * → 这里只是「**键名 → 表单字段**」的**通用**映射（渲染一个键要知道自己画什么）。
 */
export type CandidateEditField = 'start' | 'end' | 'note';

/** **键名 → 表单字段**（通用映射 · 与候选类别**无关**）。 */
const EDIT_FIELD_BY_KEY: Readonly<Record<string, CandidateEditField>> = {
  start: 'start',
  end: 'end',
  note: 'note',
};

/** 某个候选类别的**改稿表单**。 */
export interface CandidateEditForm {
  /** **要渲染的字段**（顺序 = 后端给的顺序）。 */
  readonly fields: readonly CandidateEditField[];
  /** **能不能改**（一个字段都没有 → **不许**出现「改后接受」）。 */
  readonly canEdit: boolean;
}

/**
 * **把后端给的清单收成「类别 → 键」的映射**（**纯函数**）。
 *
 * ⚠️ **不认识的键 → 不渲染**（不猜它是什么字段）→ 界面不会画出一个后端不认的输入框。
 *
 * @param list 后端给的清单（`GET /api/candidates/edit-keys`）
 * @returns 类别 → 改稿键的映射
 */
export function buildEditKeyMap(
  list: readonly { readonly kind: string; readonly keys: readonly string[] }[],
): CandidateEditKeyMap {
  const map: Record<string, readonly string[]> = {};
  for (const item of list) {
    map[item.kind] = [...item.keys];
  }
  return map;
}

/**
 * **某个候选类别能改哪些字段**（**纯函数** · 从后端那份清单派生）。
 *
 * ⚠️ **清单里没有这个类别** → **一个字段都不给**（不许前端自己脑补）
 * → 界面只出现「接受 / 拒绝」→ 不会出现「必被拒」的操作。
 *
 * @param kind 候选类别
 * @param map 后端给的映射
 * @returns 要渲染的字段 + 能不能改
 */
export function resolveEditFields(
  kind: string,
  map: CandidateEditKeyMap,
): CandidateEditForm {
  const keys = map[kind];
  if (keys === undefined) return { fields: [], canEdit: false };
  const fields: CandidateEditField[] = [];
  for (const key of keys) {
    const field = EDIT_FIELD_BY_KEY[key];
    if (field === undefined) continue;
    if (!fields.includes(field)) fields.push(field);
  }
  return { fields, canEdit: fields.length > 0 };
}

/**
 * **算人工耗时**（**毫秒**）。
 *
 * ⚠️ **两个时间戳必须同一个时间原点**：界面那侧用的是
 *   `requestAnimationFrame` 回调的 `timestamp` 与 DOM 事件的 `timeStamp`
 *   （都是 **DOMHighResTimeStamp** · 同一个 time origin）→ 可以相减。
 * ⚠️ **倒退 / 非有限 → 0**（时钟回拨**不许**让耗时变成负数）。
 *
 * @param shownAtMs 候选**进入界面**的时刻（**毫秒**）
 * @param decidedAtMs 决策的时刻（**毫秒**）
 * @returns 耗时（**毫秒** · 非正时为 0）
 */
export function computeElapsedMs(shownAtMs: number, decidedAtMs: number): number {
  if (!Number.isFinite(shownAtMs) || !Number.isFinite(decidedAtMs)) return 0;
  const elapsed = decidedAtMs - shownAtMs;
  if (!Number.isFinite(elapsed) || elapsed <= 0) return 0;
  return Math.round(elapsed);
}

/**
 * **造一次决策的载荷**（**纯函数** · 可测的那一半）。
 *
 * ⚠️ **「接受」不许带改稿**（带了 → 后端**当场拒** → 界面**白等一次**）。
 *   → 这里**先**判掉（错在**前端**看得见）。
 *
 * @param candidate 候选
 * @param decision 决策
 * @param elapsedMs **人工耗时**（**毫秒**）
 * @param edits 改稿（**改后接受**时给）
 * @returns 决策载荷
 * @throws Error 载荷不合法时（**当场报错**，不静默发一个错的请求）
 */
export function buildCandidateDecision(
  candidate: Candidate,
  decision: CandidateDecision,
  elapsedMs: number,
  edits?: CandidateEdits,
): CandidateDecisionPayload {
  if (!Number.isFinite(elapsedMs) || elapsedMs < 0) {
    throw new Error(`候选 ${candidate.id} 的耗时不合法：${elapsedMs}`);
  }
  const hasEdits =
    edits !== undefined &&
    (edits.start !== undefined || edits.end !== undefined || edits.note !== undefined);
  if (decision === 'accept' && hasEdits) {
    throw new Error('「接受」不许带改稿（要改就用「改后接受」）');
  }
  if (decision === 'accept_edited' && !hasEdits) {
    throw new Error('「改后接受」必须带上改稿');
  }
  if (decision === 'reject' && hasEdits) {
    throw new Error('「拒绝」不带改稿');
  }
  return {
    decision,
    elapsed_ms: Math.round(elapsedMs),
    ...(edits?.start === undefined ? {} : { start: edits.start }),
    ...(edits?.end === undefined ? {} : { end: edits.end }),
    ...(edits?.note === undefined ? {} : { note: edits.note }),
  };
}
