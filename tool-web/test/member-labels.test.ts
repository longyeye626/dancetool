/**
 * **成员显示名的唯一口径**（审计 **CB5 · P3**）。
 *
 * ⚠️ **守的是什么**：工具条与俯视队形图**必须**用**同一份**显示名映射
 *   → 曾经一处显示「成员A」、另一处显示「center」→ **同一个成员两套叫法**。
 */
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import { memberLabel, memberLabelMap } from '../src/editor/member-labels';

const TOOL_WEB_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const EDITOR_VIEW = resolve(TOOL_WEB_ROOT, 'src', 'views', 'EditorView.tsx');

describe('成员显示名的唯一口径（审计 CB5）', () => {
  it('显示名来自包内 choreo.members[]（**按 member_id 对齐**）', () => {
    const names = memberLabelMap([
      { member_id: 'center', name: '成员A' },
      { member_id: 'left', name: '成员B' },
    ]);
    expect(memberLabel('center', names)).toBe('成员A');
    expect(memberLabel('left', names)).toBe('成员B');
  });

  it('**缺名 / 空名** → 不进映射 → 退回成员 id', () => {
    const names = memberLabelMap([
      { member_id: 'center' },
      { member_id: 'left', name: '' },
    ]);
    expect(names.has('center')).toBe(false);
    expect(names.has('left')).toBe(false);
    expect(memberLabel('center', names)).toBe('center');
    expect(memberLabel('left', names)).toBe('left');
  });

  it('映射的键**只有一个来源**（按 member_id，不按数组下标）', () => {
    const names = memberLabelMap([
      { member_id: 'left', name: '成员B' },
      { member_id: 'center', name: '成员A' },
    ]);
    // ⚠️ **顺序换了也不该换名**（成员数组的顺序不是身份）。
    expect(memberLabel('center', names)).toBe('成员A');
    expect(memberLabel('left', names)).toBe('成员B');
  });

  it('**队形图与工具条用的是同一份映射**（源码级 · 不许各写各的）', () => {
    const source = readFileSync(EDITOR_VIEW, 'utf8');
    const uses = source.split('memberLabelMap(').length - 1;
    // ⚠️ **至少两处**（工具条 + 队形图）；少一处 = 有一处自己另写了一份口径。
    expect(uses, '工具条与队形图都必须走 memberLabelMap').toBeGreaterThanOrEqual(2);
    // ⚠️ **不许另写一件**：再有一个 Map → 两处口径分断。
    expect(source, '不许另写一件明名映射').not.toContain('new Map<string, string>()');
  });
});
