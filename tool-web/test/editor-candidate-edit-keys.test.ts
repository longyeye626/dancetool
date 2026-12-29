/**
 * **改稿表单按类别派生**（审计 **CA1 · P3**）的回归用例。
 *
 * ⚠️ **判据分型**：
 *   · 「某类支持哪些键 → **只渲染那些**」= **拒绝型**（不许渲染后端不认的字段）；
 *   · 「清单里没有的类别 → **一个字段都不给**」= **拒绝型**；
 *   · 「字段集 = 后端给的键集」= **公式型**。
 *
 * ⚠️ **本仓没有 jsdom** → 组件本体渲染不出来 → 这里验的是**抽出来的纯函数**
 * （`buildEditKeyMap` / `resolveEditFields`）。
 *
 * ⚠️ **前端不许自带清单**（CA1）→ 那条**源码级**守门住在
 * `services/tool-api/tests/test_candidate_edit_keys.py`（它要扫**全部**前端源码）。
 */
import { describe, expect, it } from 'vitest';

import {
  buildEditKeyMap,
  resolveEditFields,
  type CandidateEditKeyMap,
} from '../src/editor/candidates';

/**
 * **后端给的那份清单**（形状与 `GET /api/candidates/edit-keys` 的响应**一致**）。
 *
 * ⚠️ **这是「后端说什么前端就画什么」的样本**，**不是**前端自带的取值机
 * → 用例里它只是**输入**。
 */
const BACKEND_KEYS: readonly { readonly kind: string; readonly keys: readonly string[] }[] = [
  { kind: 'formation_change', keys: ['note', 'start'] },
  { kind: 'facing_block', keys: ['note', 'start'] },
  { kind: 'eight_count', keys: ['end', 'start'] },
  { kind: 'low_confidence', keys: [] },
];

describe('改稿表单按类别派生（CA1）', () => {
  it('八 拍组只给起始与结束（不给备注）', () => {
    const map = buildEditKeyMap(BACKEND_KEYS);
    const form = resolveEditFields('eight_count', map);
    expect(form.canEdit).toBe(true);
    expect([...form.fields].sort()).toEqual(['end', 'start']);
    // ⚠️ **反例**：备注**不许**出现（后端对 8 拍组**不支持** `note`
    // → 界面给出它 → 用户一填就必被 422 拒）。
    expect(form.fields).not.toContain('note');
  });

  it('八 拍组的改稿**到得了** `end`（BZ2 的界面可达性）', () => {
    const map = buildEditKeyMap(BACKEND_KEYS);
    expect(resolveEditFields('eight_count', map).fields).toContain('end');
  });

  it('低置信度一个字段都不给（后端一个键都不支持）', () => {
    const map = buildEditKeyMap(BACKEND_KEYS);
    const form = resolveEditFields('low_confidence', map);
    expect(form.canEdit).toBe(false);
    expect(form.fields).toEqual([]);
  });

  it('清单里没有的类别 → 一个字段都不给（不许前端自己脑补）', () => {
    const map = buildEditKeyMap(BACKEND_KEYS);
    const form = resolveEditFields('brand_new_kind', map);
    expect(form.canEdit).toBe(false);
    expect(form.fields).toEqual([]);
  });

  it('后端给了不认识的键 → 不渲染（不猜它是什么字段）', () => {
    const map: CandidateEditKeyMap = { eight_count: ['start', 'weird_key'] };
    const form = resolveEditFields('eight_count', map);
    expect([...form.fields]).toEqual(['start']);
  });

  it('字段集**逐字等于**后端给的键集（公式型）', () => {
    const map = buildEditKeyMap(BACKEND_KEYS);
    for (const item of BACKEND_KEYS) {
      const form = resolveEditFields(item.kind, map);
      const expected = item.keys.filter((key) => key !== 'weird_key');
      expect([...form.fields].sort()).toEqual([...expected].sort());
    }
  });
});