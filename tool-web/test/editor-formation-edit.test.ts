/**
 * **队形图编辑**（实施计划 **T25** · 工具端）的回归用例。
 *
 * ⚠️ **判据分型**：
 *   · 「`mousemove` **不**提交 / **松手**才提交」= **许可型 + 拒绝型**（这是最容易
 *     悄悄坏掉的一条：改成「每次移动都发请求」→ 一次拖拽几十次落盘）；
 *   · 「朝向落 **8 点整数档**」= **公式型**（扇区中心角 · 落盘 float32 后不翻面）；
 *   · 「关键点之间**折线**」= **公式型**（不是曲线）；
 *   · 「取值机从后端取」/「只许有一个 `drawFormation`」= **拒绝型**（源码级守卫）。
 *
 * ⚠️ **本仓没有 jsdom** → 组件本体渲染不出来 → 这里验的是**抽出来的纯函数**。
 */
import { readFileSync, readdirSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import {
  applyFormationCommitToKeyPoints,
  clearFormationCommit,
  dragFormationPointer,
  finishFormationDrag,
  formationAffectedFrames,
  formationFramesForCommit,
  startFormationDrag,
} from '../src/editor/formation-edit';

/** 仓根（本文件在 `tool-web/test/` 下 → 上两层）。 */
const REPO_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');

/** 扫描时跳过的目录名。 */
const SKIP_DIRS = new Set([
  'node_modules',
  'dist',
  '.git',
  '.venv',
  '__pycache__',
  'workspace',
  'coverage',
]);

/**
 * 收集仓内**全部** TypeScript 源文件（相对仓根 · POSIX 路径）。
 *
 * @returns 相对路径列表（按路径排序）
 */
function collectTsSources(): string[] {
  const out: string[] = [];
  const walk = (dir: string): void => {
    let entries;
    try {
      entries = readdirSync(dir, { withFileTypes: true });
    } catch {
      return;
    }
    for (const entry of entries) {
      if (entry.isDirectory()) {
        if (SKIP_DIRS.has(entry.name)) continue;
        walk(join(dir, entry.name));
      } else if (entry.isFile() && /\.tsx?$/.test(entry.name)) {
        out.push(relative(REPO_ROOT, join(dir, entry.name)).split('\\').join('/'));
      }
    }
  }
  walk(REPO_ROOT);
  return out.sort();
}

/**
 * 某个字面量在**工具端源码**里出现的位置。
 *
 * @param needle 要数的字面量
 * @returns 命中位置列表
 */
function findInToolWeb(needle: string): string[] {
  const hits: string[] = [];
  for (const file of collectTsSources()) {
    if (!file.startsWith('tool-web/src/')) continue;
    const lines = readFileSync(join(REPO_ROOT, file), 'utf8').split(/\r?\n/);
    lines.forEach((line, index) => {
      if (!line.includes(needle)) return;
      hits.push(`${file}:${index + 1}`);
    });
  }
  return hits;
}

describe('队形图编辑 · 松手才提交', () => {
  it('`mousemove` **反复移动** → **一个提交都不许有**', () => {
    let state = startFormationDrag('m1', 'position', 1, 0, 0, 0);
    for (let step = 1; step <= 20; step += 1) {
      state = dragFormationPointer(state, step * 5, step * 3, 0, 0, 0.01);
      expect(state.commit).toBeNull();
    }
    expect(state.preview).not.toBeNull();
  });

  it('**松手**才产出提交载荷', () => {
    let state = startFormationDrag('m1', 'position', 1, 0, 0, 0);
    state = dragFormationPointer(state, 100, 50, 0, 0, 0.01);
    state = finishFormationDrag(state);
    expect(state.commit).not.toBeNull();
    expect(state.commit?.memberId).toBe('m1');
    expect(state.commit?.kind).toBe('position');
    expect(state.commit?.x).toBeCloseTo(1, 6);
    expect(state.commit?.z).toBeCloseTo(0.5, 6);
  });

  it('没动过的拖拽 → **没有提交**（不许发一个「什么都没改」的请求）', () => {
    const state = finishFormationDrag(startFormationDrag('m1', 'position', 1, 0, 0, 0));
    expect(state.commit).toBeNull();
  });

  it('提交后**清掉载荷**（下一次拖拽从干净状态开始）', () => {
    let state = startFormationDrag('m1', 'position', 1, 0, 0, 0);
    state = dragFormationPointer(state, 10, 0, 0, 0, 0.01);
    state = finishFormationDrag(state);
    state = clearFormationCommit(state);
    expect(state.commit).toBeNull();
    expect(state.drag).toBeNull();
  });

  it('拖拽方向与走位方向**同号**（屏幕向下 = +Z · 非镜像俯视）', () => {
    let state = startFormationDrag('m1', 'position', 1, 0, 0, 0);
    state = dragFormationPointer(state, 0, 100, 0, 0, 0.01);
    state = finishFormationDrag(state);
    expect(state.commit?.z).toBeCloseTo(1, 6);
    expect(state.commit?.x).toBeCloseTo(0, 6);
  });
});

describe('队形图编辑 · 朝向落 8 点整数档', () => {
  it('拖朝向箭头 → **扇区中心角**（整数档）', () => {
    let state = startFormationDrag('m1', 'facing', 1, 0, 0, 0);
    state = dragFormationPointer(state, 100, 0, 0, 0, 0.01);
    state = finishFormationDrag(state);
    const commit = state.commit;
    expect(commit).not.toBeNull();
    expect(Number.isInteger(commit?.facingIndex)).toBe(true);
    expect(commit?.facingIndex).toBeGreaterThanOrEqual(0);
    expect(commit?.facingIndex).toBeLessThanOrEqual(7);
  });

  it('拖到**正右** → **7 点**（+X = 角色左手 = 图右）', () => {
    let state = startFormationDrag('m1', 'facing', 1, 0, 0, 0);
    state = dragFormationPointer(state, 100, 0, 0, 0, 0.01);
    state = finishFormationDrag(state);
    expect(state.commit?.facingIndex).toBe(6);
  });

  it('拖到**正下** → **1 点**（+Z = 舞台前方 = 图下）', () => {
    // ⚠️ **起点必须是别的档位**（审计 BX6）：从 **1 点**拖到**正下** = **什么都没改**
    //   → **不许提交**（零改动 → 不发请求）→ 这里从 **5 点**出发 → 拖到正下**是真的换档**。
    let state = startFormationDrag('m1', 'facing', 1, 0, 0, Math.PI);
    state = dragFormationPointer(state, 0, 100, 0, 0, 0.01);
    state = finishFormationDrag(state);
    expect(state.commit?.facingIndex).toBe(0);
  });

  it('拖到**正左** → **3 点**（角色右手 = 图左）', () => {
    let state = startFormationDrag('m1', 'facing', 1, 0, 0, 0);
    state = dragFormationPointer(state, -100, 0, 0, 0, 0.01);
    state = finishFormationDrag(state);
    expect(state.commit?.facingIndex).toBe(2);
  });
});

describe('队形图编辑 · 关键点折线', () => {
  it('关键点之间 → **线性插值**（折线，不是曲线）', () => {
    const frames = formationFramesForCommit(
      [
        { time: 0, x: 0, z: 0, facing: 0 },
        { time: 2, x: 2, z: 4, facing: 0 },
      ],
      0,
      60,
      30,
    );
    expect(frames).toHaveLength(60);
    const half = frames.find((frame) => frame.frame === 30);
    expect(half?.x).toBeCloseTo(1, 6);
    expect(half?.z).toBeCloseTo(2, 6);
  });

  it('拖一个关键点 → **受影响的是它与邻居之间**那一段', () => {
    const points = [
      { time: 0, x: 0, z: 0, facing: 0 },
      { time: 2, x: 2, z: 4, facing: 0 },
      { time: 4, x: 4, z: 0, facing: 0 },
    ];
    const range = formationAffectedFrames(points, 2, 30, 120);
    expect(range.startFrame).toBe(0);
    // ⚠️ **半开**：邻居关键点**自己那一帧**不动（它有自己的值）。
    expect(range.endFrame).toBe(120);
    expect(range.endFrame - range.startFrame).toBe(120);
  });

  it('只有一个关键点 → **只影响它自己**', () => {
    const range = formationAffectedFrames([{ time: 1, x: 0, z: 0, facing: 0 }], 1, 30, 120);
    expect(range.startFrame).toBe(30);
    expect(range.endFrame).toBe(31);
  });

  it('提交 → 落成关键点（**同一时刻替换，不追加**）', () => {
    let state = startFormationDrag('m1', 'position', 1, 0, 0, 0);
    state = dragFormationPointer(state, 100, 0, 0, 0, 0.01);
    state = finishFormationDrag(state);
    const commit = state.commit;
    expect(commit).not.toBeNull();
    if (commit === null) return;
    const points = applyFormationCommitToKeyPoints([], commit);
    expect(points).toHaveLength(1);
    expect(points[0]?.time).toBe(1);
    const again = applyFormationCommitToKeyPoints(points, commit);
    expect(again).toHaveLength(1);
  });
});

describe('队形图编辑 · 源码级守门', () => {
  it('**内容类型的取值机不许自带一份**（前端从后端取）', () => {
    expect(findInToolWeb("'editorial'")).toEqual([]);
    expect(findInToolWeb('"editorial"')).toEqual([]);
    expect(findInToolWeb("'ugc'")).toEqual([]);
    expect(findInToolWeb('"ugc"')).toEqual([]);
  });

  it('**只许有一个 `drawFormation`**（R10 · 一份实现，三个消费者）', () => {
    const hits: string[] = [];
    for (const file of collectTsSources()) {
      // ⚠️ **测试目录不算**（本文件自己就提到那个名字）。
      if (file.includes('/test/')) continue;
      const source = readFileSync(join(REPO_ROOT, file), 'utf8');
      if (source.includes('export function drawFormation')) hits.push(file);
    }
    expect(hits).toEqual(['packages/material/src/player/formation-view.ts']);
  });

  it('工具端**不许**自己算 8 点扇区（**走共享层的原语**）', () => {
    const source = readFileSync(join(REPO_ROOT, 'tool-web', 'src', 'editor', 'formation-edit.ts'), 'utf8');
    expect(source).toContain('formationFacingPointIndex');
    expect(source).toContain('formationFacingPointAngle');
    expect(source).not.toContain('Math.PI / 4');
  });
});


describe('队形图编辑 · 什么都没改就不提交（审计 BX6）', () => {
  it('**零位移**的拖拽 → **没有提交**（不许发一个「什么都没改」的请求）', () => {
    let state = startFormationDrag('m1', 'position', 1, 0, 0, 0);
    state = dragFormationPointer(state, 0, 0, 0, 0, 0.01);
    state = finishFormationDrag(state);
    expect(state.commit).toBeNull();
  });

  it('位移**不为零**（再小也算改）→ **有提交**', () => {
    let state = startFormationDrag('m1', 'position', 1, 0, 0, 0);
    state = dragFormationPointer(state, 1, 0, 0, 0, 0.01);
    state = finishFormationDrag(state);
    expect(state.commit).not.toBeNull();
  });

  it('朝向的**值**没变（原值恰好在扇区中心）→ **没有提交**（审计 BY2：判「值」不判「档位」）', () => {
    let state = startFormationDrag('m1', 'facing', 1, 0, 0, 0);
    state = dragFormationPointer(state, 1, 100, 0, 0, 0.01);
    state = finishFormationDrag(state);
    expect(state.commit).toBeNull();
  });

  it('朝向**换了档位** → **有提交**', () => {
    let state = startFormationDrag('m1', 'facing', 1, 0, 0, 0);
    state = dragFormationPointer(state, 100, 0, 0, 0, 0.01);
    state = finishFormationDrag(state);
    expect(state.commit).not.toBeNull();
  });
});

describe('队形图编辑 · 区间口径（审计 BX4）', () => {
  it('落盘的帧**不含 `endFrame`**（半开 · 邻居关键点自己那一帧不动）', () => {
    const points = [
      { time: 0, x: 0, z: 0, facing: 0 },
      { time: 2, x: 2, z: 4, facing: 0 },
    ];
    const range = formationAffectedFrames(points, 2, 30, 120);
    const frames = formationFramesForCommit(points, range.startFrame, range.endFrame, 30);
    expect(frames.length).toBeGreaterThan(0);
    expect(frames.some((frame) => frame.frame === range.startFrame)).toBe(true);
    expect(frames.some((frame) => frame.frame === range.endFrame)).toBe(false);
  });

  it('落盘帧的上界 = **endFrame 减一**（半开 · 把实现口径钉死）', () => {
    const points = [
      { time: 0, x: 0, z: 0, facing: 0 },
      { time: 2, x: 2, z: 4, facing: 0 },
    ];
    const range = formationAffectedFrames(points, 2, 30, 120);
    const frames = formationFramesForCommit(points, range.startFrame, range.endFrame, 30);
    const last = Math.max(...frames.map((frame) => frame.frame));
    expect(last).toBe(range.endFrame - 1);
    expect(frames.length).toBe(range.endFrame - range.startFrame);
  });

  it('源码级守门：区间口径**不许**再写成「闭区间」', () => {
    const source = readFileSync(
      join(REPO_ROOT, 'tool-web', 'src', 'editor', 'formation-edit.ts'),
      'utf8',
    );
    // ⚠️ **只看这个函数自己的文档块**（别处提到「闭区间」的历史说明**不算**）。
    const marker = 'export function formationAffectedFrames(';
    const index = source.indexOf(marker);
    expect(index).toBeGreaterThan(-1);
    const docStart = source.slice(0, index).lastIndexOf('/**');
    const doc = source.slice(docStart, index);
    expect(doc).not.toContain('闭区间');
    expect(doc).toContain('半开');
  });
});

describe('队形图编辑 · 「什么都没改」判「值」不判「档位」（审计 BY2）', () => {
  it('零位移 + 原朝向**恰好在**扇区中心 → **没有提交**（载荷与原值逐字段相同）', () => {
    let state = startFormationDrag('m1', 'facing', 1, 0, 0, 0);
    state = dragFormationPointer(state, 0, 0, 0, 0, 0.01);
    state = finishFormationDrag(state);
    expect(state.commit).toBeNull();
  });

  it('零位移 + 原朝向**不在**扇区中心（同一扇区）→ **有提交**（吸附到扇区中心 = 真的改了）', () => {
    // ⚠️ **生产常态**：MediaPipe 的 `facing` 是**连续值** → 常常落在扇区内但**不是**中心。
    const origin = 0.1;
    let state = startFormationDrag('m1', 'facing', 1, 0, 0, origin);
    state = dragFormationPointer(state, 0, 0, 0, 0, 0.01);
    state = finishFormationDrag(state);
    expect(state.commit).not.toBeNull();
    // ⚠️ **1 点的扇区中心角是 -0**（`===` 视它与 0 相等 · 断言用绝对值避开 -0 的坑）。
    expect(Math.abs(state.commit?.facing ?? 1)).toBeCloseTo(0, 9);
  });

  it('源码级守门：判据**不许**比较「档位」（那会静默丢弃一次真改动）', () => {
    const source = readFileSync(
      join(REPO_ROOT, 'tool-web', 'src', 'editor', 'formation-edit.ts'),
      'utf8',
    );
    const marker = 'export function isFormationDragUnchanged(';
    const index = source.indexOf(marker);
    expect(index).toBeGreaterThan(-1);
    const body = source.slice(index, source.indexOf('\n}', index));
    expect(body).not.toContain('formationFacingPointIndex');
    expect(body).toContain('preview.facing === drag.originFacing');
  });
});
