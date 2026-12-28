/**
 * **作业状态的可执行性判定**（**纯逻辑** · 审计 **BK4** · P3）。
 *
 * ⚠️ **为什么单独一个模块**：前端的单测**只能测纯逻辑层** → 必须**可测**。
 *
 * ⚠️ **为什么不写死状态名**：`JobQueue.tsx` 与 `App.tsx` 曾经**各写一份**
 * 作业状态字面量（`'failed'` / `'canceled'` / `'done'`）→ **界面比后端宽 / 窄**
 * → **各说各话** → 现在**集合从后端取**（`GET /api/job-statuses`）。
 */

import type { JobStatusRules } from '../api/client';

/**
 * 某条作业**能不能重试**。
 *
 * @param status 作业的状态
 * @param rules **后端给的**状态规则
 * @returns 能不能重试
 */
export function canRetry(status: string, rules: JobStatusRules): boolean {
  return rules.retryable.includes(status);
}

/**
 * 某条作业**能不能取消**。
 *
 * ⚠️ **集合 = 后端那份** → 「能不能取消」由**状态机**说了算
 * → 界面**不会**再给出点了必得 409 的按钮。
 *
 * @param status 作业的状态
 * @param rules **后端给的**状态规则
 * @returns 能不能取消
 */
export function canCancel(status: string, rules: JobStatusRules): boolean {
  return rules.cancellable.includes(status);
}

/**
 * 某个状态**是不是后端认可的**（用来标出「不认识的状态」）。
 *
 * @param status 作业的状态
 * @param rules **后端给的**状态规则
 * @returns 认不认识
 */
export function isKnownJobStatus(status: string, rules: JobStatusRules): boolean {
  return rules.statuses.includes(status);
}
