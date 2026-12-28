/**
 * **作业状态的可执行性判定**（**纯逻辑单测** · 审计 **BK4** · P3）。
 *
 * ⚠️ **判据分型**：
 * · 「可重试 / 可取消**由集合决定**」= **许可型**（集合驱动）；
 * · 「**换个集合结论跟着换**」= **许可型**（判定不许写死某个状态名）；
 * · 「**不认识**的状态 → 不许当成可重试 / 可取消」= **拒绝型**。
 */

import { describe, expect, it } from 'vitest';

import type { JobStatusRules } from '../src/api/client';
import { canCancel, canRetry, isKnownJobStatus } from '../src/app/jobStatus';

/**
 * **后端给的**状态规则（**测试样本**）。
 *
 * ⚠️ **这里抄一份只是「样本」**：运行期前端**从端点取**
 * → 这份样本的作用是**证明判定逻辑是集合驱动的**。
 */
const RULES: JobStatusRules = {
  statuses: ['queued', 'running', 'done', 'failed', 'canceled'],
  retryable: ['failed', 'canceled'],
  cancellable: ['queued', 'running'],
  cancelStatus: 'canceled',
};

describe('作业状态的可执行性（审计 BK4）', () => {
  it('可重试的**由后端给的集合决定**', () => {
    expect(canRetry('failed', RULES)).toBe(true);
    expect(canRetry('canceled', RULES)).toBe(true);
    expect(canRetry('queued', RULES)).toBe(false);
    expect(canRetry('running', RULES)).toBe(false);
    expect(canRetry('done', RULES)).toBe(false);
  });

  it('可取消的**由后端给的集合决定**', () => {
    expect(canCancel('queued', RULES)).toBe(true);
    expect(canCancel('running', RULES)).toBe(true);
    expect(canCancel('done', RULES)).toBe(false);
    expect(canCancel('canceled', RULES)).toBe(false);
  });

  it('**终态不可取消**（界面不许给出点了必得 409 的按钮）', () => {
    expect(canCancel('failed', RULES)).toBe(false);
  });

  it('**换个集合结论跟着换**（判定不许写死某个状态名）', () => {
    const narrowed: JobStatusRules = { ...RULES, retryable: ['queued'] };
    expect(canRetry('failed', narrowed)).toBe(false);
    expect(canRetry('queued', narrowed)).toBe(true);
  });

  it('**不认识**的状态 → 不许当成可重试 / 可取消', () => {
    expect(isKnownJobStatus('teleported', RULES)).toBe(false);
    expect(canRetry('teleported', RULES)).toBe(false);
    expect(canCancel('teleported', RULES)).toBe(false);
  });

  it('空集合 → 一个都不可（**不许**默认放行）', () => {
    const empty: JobStatusRules = { ...RULES, retryable: [], cancellable: [] };
    expect(canRetry('failed', empty)).toBe(false);
    expect(canCancel('queued', empty)).toBe(false);
  });
});
