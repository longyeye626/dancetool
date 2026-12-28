/**
 * **拒因码 → 提示**（**纯逻辑** · 审计 **BK3** · P3）。
 *
 * ⚠️ **为什么单独一个模块**：前端的单测**只能测纯逻辑层**（本仓**没有** jsdom
 * → **不许**引入）→ 「409 要怎么提示」是「看得见的规则」→ 必须**可测**。
 *
 * ⚠️ **为什么不解析 `detail` 字符串**：改文案 / 改格式都会**静默打断**分流
 * → 后端把码**单独放一个字段**（`reason`）→ 这里**按字段读**。
 *
 * ⚠️ **码表从后端取**（`GET /api/conflict-reasons`）→ 前端**不自带一份**
 * → 后端加了新码 → 前端**照样分得开**（未知类别 → 兜底文案）。
 */

import { ApiError } from '../api/client';

/**
 * **冲突的类别**（后端定义的三种 · 前端按它**分流**）。
 *
 * ⚠️ **这三类是「协议」不是「数据」**：后端决定**哪个码归哪类**
 * → 前端只需要知道**这三类的处理方式不同**。
 */
export type ConflictCategory = 'stale' | 'invalid' | 'state';

/** 分流的结果（**类别 + 文案**）。 */
export interface ConflictNotice {
  readonly category: ConflictCategory | 'unknown';
  readonly message: string;
}

/**
 * **每一类的文案**（**唯一一份** · 前端按类别分流）。
 *
 * ⚠️ **三类必须**给**不同的处理建议**：别人改过 → 刷新；你写错了 → 改请求；
 * 状态不允许 → 先解决前置条件。
 */
const MESSAGES: Readonly<Record<ConflictCategory, string>> = {
  stale: '这条作业已被别人改过或已被领走 —— 请刷新后重试。',
  invalid: '阶段 / 状态迁移不合法 —— 请按当前状态重试。',
  state: '当前状态不允许这件事 —— 请先满足前置条件。',
};

/**
 * 把**拒因码**变成一条**分流后的提示**。
 *
 * ⚠️ **类别来自后端给的码表** → **换个码表结论跟着换**（判定不许写死某个码）。
 *
 * @param reason 拒因码（没有时为 `null`）
 * @param status HTTP 状态码（兜底文案里要点名）
 * @param categories **后端给的**码表（拒因码 → 类别）
 * @returns 分流结果
 */
export function conflictNotice(
  reason: string | null,
  status: number,
  categories: Readonly<Record<string, string>>,
): ConflictNotice {
  const raw = reason === null ? undefined : categories[reason];
  if (raw === 'stale' || raw === 'invalid' || raw === 'state') {
    return { category: raw, message: MESSAGES[raw] };
  }
  return {
    category: 'unknown',
    message: `操作被拒绝（HTTP ${status}）—— 请查看详情。`,
  };
}

/**
 * 把任意异常变成一句话（**冲突走分流**，其余走原始信息）。
 *
 * @param cause 异常
 * @param categories **后端给的**码表
 * @returns 文案
 */
export function describeApiError(
  cause: unknown,
  categories: Readonly<Record<string, string>>,
): string {
  if (cause instanceof ApiError) {
    return conflictNotice(cause.reason, cause.status, categories).message;
  }
  return cause instanceof Error ? cause.message : String(cause);
}
