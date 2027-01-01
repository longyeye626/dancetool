/**
 * **候选抽屉**（实施计划 **T26** · 阶段 ⑦）的回归用例。
 *
 * ⚠️ **判据分型**：
 *   · 「类别在取值机外 → **如实报出来**」= **拒绝型**（不许静默丢）；
 *   · 「耗时 = 两个时间戳之差 · 倒退 → 0」= **公式型**；
 *   · 「接受不许带改稿 / 改后接受必须带改稿」= **拒绝型**；
 *   · 「前端**不许**自带运行期取值机」= **拒绝型**（源码级守卫）。
 *
 * ⚠️ **本仓没有 jsdom** → 组件本体渲染不出来 → 这里验的是**抽出来的纯函数**。
 */
import { readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import {
  CANDIDATE_KINDS,
  buildCandidateDecision,
  collectCandidates,
  collectDecidedCandidates,
  computeElapsedMs,
  describeDecision,
  describeDecisionDetail,
  isCandidateKind,
  type Candidate,
  type RawCandidate,
} from '../src/editor/candidates';

/** 仓根（本文件在 `tool-web/test/` 下 → 上两层）。 */
const REPO_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');

/**
 * **剥掉注释**（守卫只看**代码** —— 注释里提到那个名字**不算**）。
 *
 * ⚠️ **为什么要有这一步**：本文件自己就在注释里写「不许 `Date.now()`」
 * → 不剥注释的话这条守门会**误伤自己**（门禁 ⑬ 也是**先剥注释再匹配**）。
 *
 * @param source 源码
 * @returns 剥掉注释后的文本
 */
function stripComments(source: string): string {
  return source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/[^\n]*/g, '');
}

/** 造一条候选（**后端给的形状**）。 */
function rawCandidate(overrides: Partial<RawCandidate> = {}): RawCandidate {
  return {
    id: 'facing_block_1.000000_1.500000_facing_block_change',
    kind: 'facing_block',
    label: '朝向分段（8 点方位）',
    start: 1,
    end: 1.5,
    reason: 'facing_block_change',
    ...overrides,
  };
}

describe('候选抽屉 · 收窄与如实报出', () => {
  it('**认得**的类别 → 进候选列表', () => {
    const result = collectCandidates([rawCandidate()]);
    expect(result.candidates).toHaveLength(1);
    expect(result.candidates[0]?.kind).toBe('facing_block');
    expect(result.unknownKinds).toEqual([]);
  });

  it('**认不得**的类别 → **如实报出来**（不静默丢）', () => {
    const result = collectCandidates([
      rawCandidate({ kind: 'point_part', id: 'point_part_1.000000_2.000000_x' }),
    ]);
    expect(result.candidates).toEqual([]);
    expect(result.unknownKinds).toEqual(['point_part']);
  });

  it('四类候选**都认得**（与后端的取值机同款）', () => {
    for (const kind of CANDIDATE_KINDS) {
      expect(isCandidateKind(kind)).toBe(true);
    }
    expect(isCandidateKind('point_part')).toBe(false);
    expect(isCandidateKind('section')).toBe(false);
  });
});

describe('候选抽屉 · 人工耗时', () => {
  it('耗时 = 两个时间戳之差（**毫秒**）', () => {
    expect(computeElapsedMs(1000, 4500)).toBe(3500);
  });

  it('**倒退 / 非有限 → 0**（时钟回拨不许让耗时变成负数）', () => {
    expect(computeElapsedMs(4500, 1000)).toBe(0);
    expect(computeElapsedMs(Number.NaN, 1000)).toBe(0);
    expect(computeElapsedMs(1000, Number.POSITIVE_INFINITY)).toBe(0);
  });
});

describe('候选抽屉 · 决策载荷', () => {
  const candidate: Candidate = {
    id: 'facing_block_1.000000_1.500000_facing_block_change',
    kind: 'facing_block',
    label: '朝向分段（8 点方位）',
    start: 1,
    end: 1.5,
    reason: 'facing_block_change',
  };

  it('**接受** → 载荷只带决策与耗时', () => {
    const payload = buildCandidateDecision(candidate, 'accept', 1200);
    expect(payload.decision).toBe('accept');
    expect(payload.elapsed_ms).toBe(1200);
    expect(payload.start).toBeUndefined();
  });

  it('**接受**带改稿 → **当场报错**（不许发一个会被后端拒掉的请求）', () => {
    expect(() => buildCandidateDecision(candidate, 'accept', 1200, { start: 2 })).toThrow();
  });

  it('**改后接受**必须带改稿', () => {
    expect(() => buildCandidateDecision(candidate, 'accept_edited', 1200)).toThrow();
    const payload = buildCandidateDecision(candidate, 'accept_edited', 1200, {
      start: 4.25,
      note: '手动挪到 4.25 秒',
    });
    expect(payload.decision).toBe('accept_edited');
    expect(payload.start).toBe(4.25);
    expect(payload.note).toBe('手动挪到 4.25 秒');
  });

  it('**拒绝**不带改稿', () => {
    expect(() => buildCandidateDecision(candidate, 'reject', 10, { note: 'x' })).toThrow();
    const payload = buildCandidateDecision(candidate, 'reject', 10);
    expect(payload.decision).toBe('reject');
    expect(payload.elapsed_ms).toBe(10);
  });

  it('耗时**不合法** → 当场报错', () => {
    expect(() => buildCandidateDecision(candidate, 'accept', -1)).toThrow();
    expect(() => buildCandidateDecision(candidate, 'accept', Number.NaN)).toThrow();
  });
});

describe('候选抽屉 · 已处理的那两段（审计 BZ8）', () => {
  it('**已接受 / 已拒绝**两段都收进来（界面上要看得见「处理过」）', () => {
    const result = collectDecidedCandidates({
      accepted: [
        {
          ...rawCandidate(),
          decision: 'accept_edited',
          decided_at: '2026-12-30T00:00:00+00:00',
          elapsed_ms: 1200,
          written: true,
        },
      ],
      rejected: [{ ...rawCandidate({ id: 'low_confidence_2.000000_3.000000_x' }), decision: 'reject' }],
    });
    expect(result.accepted).toHaveLength(1);
    expect(result.rejected).toHaveLength(1);
    expect(result.count).toBe(2);
    expect(result.accepted[0]?.decision).toBe('accept_edited');
    expect(result.accepted[0]?.elapsedMs).toBe(1200);
    expect(result.accepted[0]?.written).toBe(true);
  });

  it('**认不得**的类别 → **如实报出来**（不静默丢）', () => {
    const result = collectDecidedCandidates({
      accepted: [rawCandidate({ kind: 'point_part' })],
      rejected: [],
    });
    expect(result.accepted).toEqual([]);
    expect(result.unknownKinds).toEqual(['point_part']);
    expect(result.count).toBe(0);
  });

  it('一句话说得清「这条被怎么处理的」', () => {
    const [accepted] = collectDecidedCandidates({
      accepted: [{ ...rawCandidate(), decision: 'accept', elapsed_ms: 2500, written: true }],
      rejected: [],
    }).accepted;
    expect(describeDecision(accepted!)).toContain('接受');
    expect(describeDecision(accepted!)).toContain('写进了包');
    expect(describeDecision(accepted!)).toContain('2.5 秒');
  });
});

describe('候选抽屉 · 留痕的读侧与明细（审计 CE1 · CD5）', () => {
  /**
   * 一条**已处理**的候选（**带留痕的四个字段**）。
   *
   * ⚠️ **`start` 是「写回值」**（后端留痕里就是它）→ `original_start` 才是**改前**的值
   *   → 两者**不等** → 界面上才说得清「从哪儿改到哪儿」。
   */
  const decidedRaw = {
    ...rawCandidate(),
    start: 4.25,
    decision: 'accept_edited',
    decided_at: '2026-12-30T00:00:00+00:00',
    elapsed_ms: 1200,
    written: false,
    edits: { start: 4.25, note: 'UI_NOTE_PROBE_2027' },
    original_start: 1,
    original_end: 1.5,
    note: '低置信度段 = 「去修」的提示 → **没有写回落点**（接受 = 标记已处理）',
  };

  it('**人工备注 / 改前区间 / 说明**都从留痕里读出来', () => {
    const [accepted] = collectDecidedCandidates({
      accepted: [decidedRaw],
      rejected: [],
    }).accepted;
    expect(accepted?.humanNote).toBe('UI_NOTE_PROBE_2027');
    expect(accepted?.originalStart).toBe(1);
    expect(accepted?.originalEnd).toBe(1.5);
    expect(accepted?.writeNote).toContain('没有写回落点');
  });

  it('老素材**没有**那四个字段 → 缺省（`null`）· **不崩**', () => {
    const [accepted] = collectDecidedCandidates({
      accepted: [{ ...rawCandidate(), decision: 'accept', written: true }],
      rejected: [],
    }).accepted;
    expect(accepted?.humanNote).toBeNull();
    expect(accepted?.originalStart).toBeNull();
    expect(accepted?.originalEnd).toBeNull();
    expect(accepted?.writeNote).toBeNull();
    expect(describeDecisionDetail(accepted!)).toBe('');
  });

  it('明细那一行：人工备注 + **改前 / 改后** + **没写进包的说明**', () => {
    const [accepted] = collectDecidedCandidates({
      accepted: [decidedRaw],
      rejected: [],
    }).accepted;
    const detail = describeDecisionDetail(accepted!);
    expect(detail).toContain('人工备注：UI_NOTE_PROBE_2027');
    expect(detail).toContain('改前 1.00s → 改后 4.25s');
    expect(detail).toContain('没写进包');
    expect(detail).toContain('没有写回落点');
  });

  it('**没改过的区间不说**（没改过 = 说了也是废话）', () => {
    const [accepted] = collectDecidedCandidates({
      accepted: [
        {
          ...rawCandidate(),
          decision: 'accept',
          written: true,
          original_start: 1,
          original_end: 1.5,
        },
      ],
      rejected: [],
    }).accepted;
    expect(describeDecisionDetail(accepted!)).not.toContain('改前');
  });

  it('**写进了包**时 → 说明照说（只是不喊「没写进包」）', () => {
    const [accepted] = collectDecidedCandidates({
      accepted: [{ ...rawCandidate(), decision: 'accept', written: true, note: '写进了 annotations.cues[]' }],
      rejected: [],
    }).accepted;
    const detail = describeDecisionDetail(accepted!);
    expect(detail).toContain('写进了 annotations.cues[]');
    expect(detail).not.toContain('没写进包');
  });
});

describe('候选抽屉 · 源码级守门（审计 BZ7 / BZ8 / BZ10）', () => {
  it('队形变化点的落点注释指向 **choreo**（不是非法的 annotations）', () => {
    const source = readFileSync(
      join(REPO_ROOT, 'tool-web', 'src', 'views', 'EditorView.tsx'),
      'utf8',
    );
    expect(source).toContain('choreo.formation_events');
    expect(source).not.toContain('annotations.formation_events');
  });

  it('抽屉**真的画**「已处理」那一段', () => {
    const source = readFileSync(
      join(REPO_ROOT, 'tool-web', 'src', 'panes', 'CandidateDrawer.tsx'),
      'utf8',
    );
    expect(source).toContain('已处理');
    expect(source).toContain('decided');
    expect(source).toContain('decided.accepted');
    expect(source).toContain('decided.rejected');
    expect(source).toContain('describeDecision');
  });

  it('编辑台**把两段都接上**（不许只取待处理段）', () => {
    const source = readFileSync(
      join(REPO_ROOT, 'tool-web', 'src', 'views', 'EditorView.tsx'),
      'utf8',
    );
    expect(source).toContain('collectDecidedCandidates');
    expect(source).toContain('decided={decided}');
  });

  it('「没动过」判**值**不判「档位」（文档与实现一致）', () => {
    const source = readFileSync(
      join(REPO_ROOT, 'tool-web', 'src', 'editor', 'formation-edit.ts'),
      'utf8',
    );
    expect(source).toContain('位移与朝向的**值**都没变');
    expect(source).not.toContain('位移与朝向档位都没变');
  });
});

describe('候选抽屉 · 源码级守门', () => {
  it('前端**不许**自取时钟（门禁 ⑬ 的「时钟 / 累加」禁令）', () => {
    const source = stripComments(
      readFileSync(join(REPO_ROOT, 'tool-web', 'src', 'panes', 'CandidateDrawer.tsx'), 'utf8'),
    );
    expect(source).not.toContain('Date.now');
    expect(source).not.toContain('performance.now');
  });

  it('抽屉的**三个动作**都在（接受 / 改后接受 / 拒绝）', () => {
    const source = readFileSync(
      join(REPO_ROOT, 'tool-web', 'src', 'panes', 'CandidateDrawer.tsx'),
      'utf8',
    );
    expect(source).toContain('接受');
    expect(source).toContain('改后接受');
    expect(source).toContain('拒绝');
    expect(source).toContain('onAccept');
    expect(source).toContain('onAcceptEdited');
    expect(source).toContain('onReject');
  });

  it('编辑台**真的接上**了候选抽屉（不是空实现）', () => {
    const source = readFileSync(
      join(REPO_ROOT, 'tool-web', 'src', 'views', 'EditorView.tsx'),
      'utf8',
    );
    expect(source).toContain('listMaterialCandidates');
    expect(source).toContain('decideMaterialCandidate');
    expect(source).not.toContain('collectCandidates()');
  });
});

describe('候选抽屉 · 「没写进包」与留痕的守门（审计 CD5 / CE1）', () => {
  it('编辑台**消费**后端给的 `note`（没写进包时**必须**显示为什么）', () => {
    const source = readFileSync(
      join(REPO_ROOT, 'tool-web', 'src', 'views', 'EditorView.tsx'),
      'utf8',
    );
    expect(source).toContain('result.written');
    expect(source).toContain('result.note');
  });

  it('抽屉**画**留痕的明细（人工备注 / 改前改后 / 说明）', () => {
    const source = readFileSync(
      join(REPO_ROOT, 'tool-web', 'src', 'panes', 'CandidateDrawer.tsx'),
      'utf8',
    );
    expect(source).toContain('describeDecisionDetail');
  });

  it('前端类型**带着**那三个留痕字段（读侧不许再丢）', () => {
    const source = readFileSync(join(REPO_ROOT, 'tool-web', 'src', 'api', 'client.ts'), 'utf8');
    expect(source).toContain('edits');
    expect(source).toContain('original_start');
    expect(source).toContain('original_end');
  });
});
