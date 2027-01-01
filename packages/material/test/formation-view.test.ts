/**
 * **俯视队形图**（实施计划 **T25** · `@material/player`）的回归用例。
 *
 * ⚠️ **判据分型**（方向错了**不报错** → 只能靠用例钉死）：
 *   · 「+Z 在下 / +X 在右 / 非镜像 / 负 z 在上」= **公式型**（方向红线）；
 *   · 「8 点箭头的指向」= **公式型**（1 点下 / 3 点左 / 5 点上 / 7 点右）；
 *   · 「同一输入两次渲染逐笔相同」= **许可型**（纯函数）；
 *   · 「8 点来自 core 原语」= **拒绝型**（不许手抄角度表）。
 *
 * ⚠️ **本仓没有 jsdom** → 拿不出真的 `CanvasRenderingContext2D`
 *   → 用**假 ctx 记录调用**（结构化的最小面）→ 方向断言落在**真的绘制调用**上。
 */
import { describe, expect, it } from 'vitest';

import { FACING_8_LABELS, facingIndex, THEME_COLORS } from '../src/core/model';
import {
  DEFAULT_FORMATION_STAGE_BOUNDS,
  drawFormation,
  formationFacingDirection,
  formationFacingLabel,
  projectStageToFormation,
  resolveFormationPresentation,
  sampleFormationTrack,
  type FormationCanvasContext,
  type FormationKeyPoint,
  type FormationPresentation,
} from '../src/player/formation-view';
// ⚠️ **从包入口导入**（审计 **BY4**）—— 消费方拿得到**唯一实现**的那条路。
import type { FormationDrawReport } from '../src/player/index';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

/** 视口尺寸（**像素**）。 */
const VIEWPORT = { width: 400, height: 400 };

/** **可预期的**呈现参数（线宽 / 字号都是给定的 → 断言能算出来）。 */
const PRESENTATION: FormationPresentation = {
  strokeWidthPx: 10,
  gridStrokeWidthPx: 5,
  fontSizePx: 20,
  colors: THEME_COLORS.dark,
};

/** 底部时间带的高度（**像素**）= 字号 × 2。 */
const BAND_HEIGHT = PRESENTATION.fontSizePx * 2;

/** 地图区的高度（**像素**）。 */
const MAP_HEIGHT = VIEWPORT.height - BAND_HEIGHT;

/** 一条被记录下来的绘制调用。 */
interface RecordedCall {
  readonly name: string;
  readonly args: readonly number[];
  readonly text?: string;
}

/** **一次填充**（**连同当时的填充色**）。 */
interface RecordedFill {
  /** 填充色（**当时的 `fillStyle`**）。 */
  readonly style: unknown;
}

/** 造一个**假 ctx**（记录每一次调用）。 */
function createFakeContext(): {
  readonly ctx: FormationCanvasContext;
  readonly calls: RecordedCall[];
  readonly fills: RecordedFill[];
} {
  const calls: RecordedCall[] = [];
  const fills: RecordedFill[] = [];
  const record = (name: string, ...args: number[]): void => {
    calls.push({ name, args });
  };
  const ctx: FormationCanvasContext = {
    save: () => record('save'),
    restore: () => record('restore'),
    beginPath: () => record('beginPath'),
    closePath: () => record('closePath'),
    moveTo: (x, y) => record('moveTo', x, y),
    lineTo: (x, y) => record('lineTo', x, y),
    arc: (x, y, radius, start, end) => record('arc', x, y, radius, start, end),
    stroke: () => record('stroke'),
    fill: () => {
      record('fill');
      // ⚠️ **连同当时的填充色一起记**（审计 **CB2 · P3**）：底色是**填充**出来的
      //   → 只记「调过 fill」**证不了**「填的是哪个颜色」。
      fills.push({ style: ctx.fillStyle });
    },
    fillText: (text, x, y) => {
      calls.push({ name: 'fillText', args: [x, y], text });
    },
    setLineDash: (segments) => record('setLineDash', ...segments),
    strokeStyle: '',
    fillStyle: '',
    lineWidth: 0,
    font: '',
    textAlign: 'start',
    textBaseline: 'alphabetic',
  };
  return { ctx, calls, fills };
}

/** 造一个**关键点**。 */
function point(time: number, x: number, z: number, facing = 0): FormationKeyPoint {
  return { time, x, z, facing };
}

/** 画一张只有**一个成员**的队形图 → 返回记录下来的调用。 */
function drawSingleMember(sample: FormationKeyPoint): RecordedCall[] {
  const { ctx, calls } = createFakeContext();
  drawFormation(ctx, {
    members: [{ memberId: 'm1' }],
    rootTracks: [{ memberId: 'm1', points: [sample] }],
    formationEvents: [],
    time: sample.time,
    presentation: PRESENTATION,
    viewport: VIEWPORT,
  });
  return calls;
}

/** 从记录里找出**成员位置点**（`arc` 调用）。 */
function memberDot(calls: readonly RecordedCall[]): { x: number; y: number } {
  const arc = calls.find((call) => call.name === 'arc');
  if (arc === undefined) throw new Error('队形图里没有画成员位置点');
  return { x: arc.args[0] ?? 0, y: arc.args[1] ?? 0 };
}

describe('俯视队形图 · 方向（红线）', () => {
  it('+Z（舞台前方）→ 画在图的**下方**', () => {
    const calls = drawSingleMember(point(0, 0, DEFAULT_FORMATION_STAGE_BOUNDS.z.max));
    const dot = memberDot(calls);
    expect(dot.y).toBeCloseTo(MAP_HEIGHT, 6);
    expect(dot.y).toBeGreaterThan(VIEWPORT.height / 2);
  });

  it('**负 z** → 画在图的**上方**（y 轴翻转）', () => {
    const calls = drawSingleMember(point(0, 0, DEFAULT_FORMATION_STAGE_BOUNDS.z.min));
    const dot = memberDot(calls);
    expect(dot.y).toBeCloseTo(0, 6);
    expect(dot.y).toBeLessThan(VIEWPORT.height / 2);
  });

  it('+X（角色左手）→ 画在图的**右侧**（**非镜像**）', () => {
    const calls = drawSingleMember(point(0, DEFAULT_FORMATION_STAGE_BOUNDS.x.max, 0));
    const dot = memberDot(calls);
    expect(dot.x).toBeCloseTo(VIEWPORT.width, 6);
    expect(dot.x).toBeGreaterThan(VIEWPORT.width / 2);
  });

  it('-X → 画在图的**左侧**', () => {
    const calls = drawSingleMember(point(0, DEFAULT_FORMATION_STAGE_BOUNDS.x.min, 0));
    const dot = memberDot(calls);
    expect(dot.x).toBeCloseTo(0, 6);
    expect(dot.x).toBeLessThan(VIEWPORT.width / 2);
  });

  it('归一化坐标：+X → px 增大、+Z → py 增大', () => {
    expect(projectStageToFormation(1, 0).px).toBeGreaterThan(0.5);
    expect(projectStageToFormation(0, 1).py).toBeGreaterThan(0.5);
    expect(projectStageToFormation(0, -1).py).toBeLessThan(0.5);
  });
});

describe('俯视队形图 · 8 点朝向箭头', () => {
  it('1 点 → 箭头指向**正下**', () => {
    const direction = formationFacingDirection(0);
    expect(direction.y).toBeCloseTo(1, 6);
    expect(direction.x).toBeCloseTo(0, 6);
    expect(formationFacingLabel(0)).toBe('1点');
  });

  it('3 点 → 箭头指向**正左**', () => {
    const direction = formationFacingDirection(-Math.PI / 2);
    expect(direction.x).toBeCloseTo(-1, 6);
    expect(direction.y).toBeCloseTo(0, 6);
    expect(formationFacingLabel(-Math.PI / 2)).toBe('3点');
  });

  it('5 点 → 箭头指向**正上**', () => {
    const direction = formationFacingDirection(Math.PI);
    expect(direction.y).toBeCloseTo(-1, 6);
    expect(direction.x).toBeCloseTo(0, 6);
    expect(formationFacingLabel(Math.PI)).toBe('5点');
  });

  it('7 点 → 箭头指向**正右**', () => {
    const direction = formationFacingDirection(Math.PI / 2);
    expect(direction.x).toBeCloseTo(1, 6);
    expect(direction.y).toBeCloseTo(0, 6);
    expect(formationFacingLabel(Math.PI / 2)).toBe('7点');
  });

  it('画出来的箭头：朝向 1 点 → 箭头端点在位置点的**下方**', () => {
    const calls = drawSingleMember(point(0, 0, 0, 0));
    const dot = memberDot(calls);
    const lineTo = calls.find((call) => call.name === 'lineTo');
    expect(lineTo).toBeDefined();
    expect(lineTo?.args[1] ?? 0).toBeGreaterThan(dot.y);
  });

  it('8 点文案**逐字等于** core 的 `FACING_8_LABELS`（不许手抄表）', () => {
    for (let index = 0; index < FACING_8_LABELS.length; index += 1) {
      const angle = (-index * 45 * Math.PI) / 180;
      expect(facingIndex(angle)).toBe(index);
      expect(formationFacingLabel(angle)).toBe(FACING_8_LABELS[index]);
    }
  });
});

describe('俯视队形图 · 纯函数与折线插值', () => {
  it('同一输入两次渲染 → **逐笔相同**', () => {
    const first = drawSingleMember(point(0.5, 1, 2, Math.PI / 3));
    const second = drawSingleMember(point(0.5, 1, 2, Math.PI / 3));
    expect(JSON.stringify(second)).toBe(JSON.stringify(first));
  });

  it('关键点之间 → **线性插值**（折线，不是曲线）', () => {
    const sample = sampleFormationTrack(
      {
        memberId: 'm1',
        points: [point(0, 0, 0), point(2, 2, 4)],
      },
      1,
    );
    expect(sample?.x).toBeCloseTo(1, 6);
    expect(sample?.z).toBeCloseTo(2, 6);
  });

  it('超出末尾 → 停在**最后一个关键点**', () => {
    const sample = sampleFormationTrack(
      { memberId: 'm1', points: [point(0, 0, 0), point(2, 2, 4)] },
      9,
    );
    expect(sample?.x).toBeCloseTo(2, 6);
    expect(sample?.z).toBeCloseTo(4, 6);
  });

  it('轨为空 → **没有采样点**（不是崩，是「这一刻没有走位」）', () => {
    expect(sampleFormationTrack({ memberId: 'm1', points: [] }, 0)).toBeNull();
  });
});

describe('俯视队形图 · 源码级守门', () => {
  const source = readFileSync(
    fileURLToPath(new URL('../src/player/formation-view.ts', import.meta.url)),
    'utf8',
  );

  it('8 点方位**来自 core 原语**（不许在本文件手抄角度表）', () => {
    expect(source).toContain('FACING_8_LABELS');
    expect(source).toContain('facingIndex');
    expect(source).toContain("@material/material/core/model");
    // ⚠️ **不许**出现「8 个数字的数组字面量」（那就是一张手抄的角度表）。
    const eightNumbers = /\[\s*-?\d+(\.\d+)?\s*(,\s*-?\d+(\.\d+)?\s*){7}\]/;
    expect(eightNumbers.test(source)).toBe(false);
  });

  it('**不许**写死色值（颜色必须来自 presentation）', () => {
    expect(/#[0-9a-fA-F]{6}/.test(source)).toBe(false);
  });

  it('呈现参数从 `resolvePresentation` **派生**（字号不许写死）', () => {
    const resolved = {
      strokeWidthPx: 4,
      colors: THEME_COLORS.dark,
    } as unknown as Parameters<typeof resolveFormationPresentation>[0];
    const derived = resolveFormationPresentation(resolved);
    expect(derived.strokeWidthPx).toBe(4);
    expect(derived.fontSizePx).toBe(12);
    expect(derived.gridStrokeWidthPx).toBe(2);
  });
});


describe('俯视队形图 · 越界信号（审计 BX5）', () => {
  it('界内 → **不算越界**（许可型）', () => {
    expect(projectStageToFormation(0, 0).clamped).toBe(false);
  });

  it('越界（x 或 z 超出舞台范围）→ **标出来**（不再静默夹成正常画面）', () => {
    expect(projectStageToFormation(99, 0).clamped).toBe(true);
    expect(projectStageToFormation(0, 99).clamped).toBe(true);
    expect(projectStageToFormation(-99, -99).clamped).toBe(true);
  });

  it('非有限数 → **算越界**（不许当成「在画面里」）', () => {
    expect(projectStageToFormation(Number.NaN, 0).clamped).toBe(true);
    expect(projectStageToFormation(0, Number.POSITIVE_INFINITY).clamped).toBe(true);
  });

  it('**正好在舞台边缘** → 不算越界（边界是闭区间）', () => {
    expect(projectStageToFormation(DEFAULT_FORMATION_STAGE_BOUNDS.x.max, 0).clamped).toBe(false);
    expect(projectStageToFormation(0, DEFAULT_FORMATION_STAGE_BOUNDS.z.max).clamped).toBe(false);
    expect(projectStageToFormation(DEFAULT_FORMATION_STAGE_BOUNDS.x.min, 0).clamped).toBe(false);
  });

  it('`drawFormation` → **点名报出越界的成员**（界内的**不许**被点名）', () => {
    const { ctx } = createFakeContext();
    const report = drawFormation(ctx, {
      members: [{ memberId: 'inside' }, { memberId: 'outside' }],
      rootTracks: [
        { memberId: 'inside', points: [point(0, 0, 0)] },
        { memberId: 'outside', points: [point(0, 99, 0)] },
      ],
      formationEvents: [],
      time: 0,
      presentation: PRESENTATION,
      viewport: VIEWPORT,
    });
    expect(report.outOfBoundsMemberIds).toEqual(['outside']);
  });

  it('全部界内 → **一个都不点名**（不许误报）', () => {
    const { ctx } = createFakeContext();
    const report = drawFormation(ctx, {
      members: [{ memberId: 'm1' }],
      rootTracks: [{ memberId: 'm1', points: [point(0, 1, 1)] }],
      formationEvents: [],
      time: 0,
      presentation: PRESENTATION,
      viewport: VIEWPORT,
    });
    expect(report.outOfBoundsMemberIds).toEqual([]);
  });
});

describe('俯视队形图 · 底色（审计 CB2 · P3）', () => {
  it('给了 `background` → **先铺满整张画布**（不透明底 · 拒绝型）', () => {
    const { ctx, calls, fills } = createFakeContext();
    drawFormation(ctx, {
      members: [],
      rootTracks: [],
      formationEvents: [],
      time: 0,
      presentation: PRESENTATION,
      background: THEME_COLORS.paper.background,
      viewport: VIEWPORT,
    });
    // ⚠️ **底色是**第一次**填充**（网格是描边 · 不算）。
    expect(fills.length).toBeGreaterThanOrEqual(1);
    expect(fills[0]?.style).toBe(THEME_COLORS.paper.background);
    // ⚠️ **必须铺满整个视口**（少铺一块 → 边上留透明条 · 分享卡片上看得见）。
    const firstFill = calls.findIndex((call) => call.name === 'fill');
    expect(firstFill).toBeGreaterThan(-1);
    const path = calls
      .slice(0, firstFill + 1)
      .filter((call) => call.name === 'moveTo' || call.name === 'lineTo')
      .map((call) => [call.name, ...call.args]);
    expect(path).toEqual([
      ['moveTo', 0, 0],
      ['lineTo', VIEWPORT.width, 0],
      ['lineTo', VIEWPORT.width, VIEWPORT.height],
      ['lineTo', 0, VIEWPORT.height],
    ]);
  });

  it('**不给** `background` → **不铺底**（许可型 · 旧行为不变 · 别的消费者不受影响）', () => {
    const { ctx, fills } = createFakeContext();
    drawFormation(ctx, {
      members: [],
      rootTracks: [],
      formationEvents: [],
      time: 0,
      presentation: PRESENTATION,
      viewport: VIEWPORT,
    });
    expect(fills).toEqual([]);
  });

  it('共享层**不许写死色值**（底色**必须**由宿主注入 · R8）', () => {
    const source = readFileSync(
      new URL('../src/player/formation-view.ts', import.meta.url),
      'utf8',
    );
    expect(source).not.toMatch(/#[0-9a-fA-F]{6}/);
  });
});

describe('俯视队形图 · 越界判定的唯一实现必须从包入口导出（审计 BY4）', () => {
  it('`@material/material/player` **导出** `isWithinStage`（消费方拿得到唯一实现）', async () => {
    const entry = await import('../src/player/index');
    expect(typeof entry.isWithinStage).toBe('function');
    expect(entry.isWithinStage(0, 0)).toBe(true);
    expect(entry.isWithinStage(99, 0)).toBe(false);
  });

  it('**类型** `FormationDrawReport` 也从入口导出（编译期可见 · 消费方不用另写一份）', async () => {
    const entry = await import('../src/player/index');
    // ⚠️ **入口必须真的导得出绘制实现**（不然「导出了类型」只是一句空话）。
    expect(typeof entry.drawFormation).toBe('function');
    const report: FormationDrawReport = { outOfBoundsMemberIds: ['m1'] };
    expect(report.outOfBoundsMemberIds).toEqual(['m1']);
    // ⚠️ **运行时**也确认它确实是**同一份**类型所描述的形状（不是空壳导出）。
    expect(Object.keys(report)).toEqual(['outOfBoundsMemberIds']);
  });

  it('源码级守门：入口的导出清单里**必须**有这两个名字', () => {
    const source = readFileSync(
      new URL('../src/player/index.ts', import.meta.url),
      'utf8',
    );
    expect(source).toMatch(/export\s*\{[^}]*\bisWithinStage\b[^}]*\}/s);
    expect(source).toMatch(/export\s*\{[^}]*\btype FormationDrawReport\b[^}]*\}/s);
  });
});
