/**
 * **拒因码的分流**（**纯逻辑单测** · 审计 **BK3** · P3）。
 *
 * ⚠️ **判据分型**：
 * · 「两类拒因给**不同**的处理」= **许可型**（分流本来就该不同）；
 * · 「码表里没有的码 → **不猜**」= **拒绝型**（不许默认放行成某一类）；
 * · 「换个码表结论跟着换」= **许可型**（判定不许写死某个码）。
 *
 * ⚠️ **为什么码表是参数**：前端**不许自带一份**码表（自带 = 两处各说各话）
 * → 后端给了什么，前端就按什么分流。
 */

import { describe, expect, it } from 'vitest';

import { ApiError } from '../src/api/client';
import { conflictNotice, describeApiError } from '../src/app/conflictNotice';

/**
 * **后端给的**拒因码 → 类别（**测试样本**）。
 *
 * ⚠️ **这里抄一份只是「样本」**：运行期前端**从端点取** → 这份样本的作用是
 * **证明分流逻辑是码表驱动的**（换个码表 → 结论跟着变）。
 */
const CATEGORIES: Readonly<Record<string, string>> = {
  status_conflict: 'stale',
  stage_conflict: 'stale',
  missing_lease_credential: 'stale',
  lease_generation_mismatch: 'stale',
  stage_transition_invalid: 'invalid',
  status_transition_invalid: 'invalid',
  duplicate_material: 'state',
  material_state_conflict: 'state',
  license_unknown: 'state',
};

describe('拒因码的分流（审计 BK3）', () => {
  it('「别人改过」与「你写错了阶段」给**不同的**处理建议', () => {
    const stale = conflictNotice('status_conflict', 409, CATEGORIES);
    const invalid = conflictNotice('stage_transition_invalid', 409, CATEGORIES);
    expect(stale.category).toBe('stale');
    expect(invalid.category).toBe('invalid');
    expect(stale.message).not.toBe(invalid.message);
  });

  it('「凭据冲突」与「状态冲突」也**分开**（两者都是 409，处理方式不同）', () => {
    const missing = conflictNotice('missing_lease_credential', 409, CATEGORIES);
    const conflict = conflictNotice('status_conflict', 409, CATEGORIES);
    expect(missing.category).toBe('stale');
    expect(conflict.category).toBe('stale');
    expect(missing.message).toBe(conflict.message);
    expect(missing.message).not.toBe(
      conflictNotice('status_transition_invalid', 409, CATEGORIES).message,
    );
  });

  it('「状态 / 内容冲突」是第三类（素材已存在 → 先解决前置条件）', () => {
    const state = conflictNotice('duplicate_material', 409, CATEGORIES);
    expect(state.category).toBe('state');
    expect(state.message).not.toBe(conflictNotice('status_conflict', 409, CATEGORIES).message);
  });

  it('码表里**没有**的码 → **兜底**，不猜成某一类', () => {
    const unknown = conflictNotice('a_code_we_never_saw', 409, CATEGORIES);
    expect(unknown.category).toBe('unknown');
  });

  it('**没有**拒因码（非 409）→ 兜底并**点名状态码**', () => {
    const none = conflictNotice(null, 500, CATEGORIES);
    expect(none.category).toBe('unknown');
    expect(none.message).toContain('500');
  });

  it('**换个码表结论跟着换**（分流不许写死某个码）', () => {
    const swapped = conflictNotice('status_conflict', 409, { status_conflict: 'invalid' });
    expect(swapped.category).toBe('invalid');
  });

  it('describeApiError：带拒因码的失败 → 走分流', () => {
    const error = new ApiError(409, '/api/jobs/x', 'detail', 'status_conflict');
    expect(describeApiError(error, CATEGORIES)).toBe(
      conflictNotice('status_conflict', 409, CATEGORIES).message,
    );
  });

  it('describeApiError：没有拒因码的失败 → 原样（带状态码）', () => {
    const error = new ApiError(422, '/api/materials', '字段缺失', null);
    expect(describeApiError(error, CATEGORIES)).toContain('422');
  });

  it('describeApiError：普通异常 → 原样', () => {
    expect(describeApiError(new Error('boom'), CATEGORIES)).toBe('boom');
  });
});
