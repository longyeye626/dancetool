/**
 * **拖拽几何 / 提交时机 / Undo-Redo 栈**（纯逻辑单测 · 实施计划 **T23**）。
 *
 * ⚠️ **判据分型**：
 * · 「像素 ↔ 秒 ↔ 全局帧号」= **公式型**；
 * · 「mousemove 不发请求、松手才提交」= **许可型**；
 * · 「Undo 栈深度 ≥ 50」= **公式型**。
 */
import { describe, expect, it } from 'vitest';

import {
  beginDrag,
  isCommitDue,
  pixelToTime,
  ratioToTime,
  releaseDrag,
  timeToPixel,
  timeToRatio,
  updateDrag,
  zoomViewport,
  type DragTarget,
} from '../src/editor/drag';
import {
  commitEdit,
  createUndoStack,
  pushEdit,
  redo,
  replacePresent,
  undo,
  UNDO_STACK_LIMIT,
} from '../src/editor/undo-stack';

const VIEWPORT = { start: 0, end: 10 };

describe('拖拽几何（公式型）', () => {
  it('像素 → 秒：轨道中点 = 窗口中点', () => {
    expect(pixelToTime(50, 100, VIEWPORT)).toBe(5);
    expect(pixelToTime(0, 100, VIEWPORT)).toBe(0);
    expect(pixelToTime(100, 100, VIEWPORT)).toBe(10);
  });

  it('秒 → 像素：与上面**互为逆运算**', () => {
    expect(timeToPixel(5, 100, VIEWPORT)).toBe(50);
    expect(timeToPixel(2.5, 200, VIEWPORT)).toBe(50);
  });

  it('比例 ↔ 秒（窗口退化时比例恒为 0，不炸）', () => {
    expect(timeToRatio(5, VIEWPORT)).toBe(0.5);
    expect(ratioToTime(0.5, VIEWPORT)).toBe(5);
    expect(timeToRatio(5, { start: 0, end: 0 })).toBe(0);
  });

  it('缩放：以窗口中心为锚（放大 2 倍 → 窗口减半）', () => {
    const zoomed = zoomViewport(VIEWPORT, 2, 0.5);
    expect(zoomed.start).toBeCloseTo(2.5, 9);
    expect(zoomed.end).toBeCloseTo(7.5, 9);
  });
});

describe('提交时机（许可型 · mousemove 不发请求）', () => {
  const target: DragTarget = { kind: 'beat', index: 1 };

  it('拖拽中反复移动 → **一次都不许提交**', () => {
    let session = beginDrag(target, 0);
    for (let step = 1; step <= 30; step += 1) {
      session = updateDrag(session, step * 0.01);
      expect(isCommitDue(session)).toBe(false);
    }
    expect(session.currentTime).toBeCloseTo(0.3, 9);
  });

  it('**松手之后**才允许提交', () => {
    const session = releaseDrag(updateDrag(beginDrag(target, 0), 0.5));
    expect(isCommitDue(session)).toBe(true);
  });

  it('松手之后不再接受移动（**拖拽已结束**）', () => {
    const released = releaseDrag(beginDrag(target, 0));
    const moved = updateDrag(released, 9);
    expect(moved.currentTime).toBe(0);
  });
});

describe('Undo / Redo 栈（公式型 · 深度 ≥ 50）', () => {
  it('默认深度下限是 50（计划 §7.4）', () => {
    expect(UNDO_STACK_LIMIT).toBeGreaterThanOrEqual(50);
  });

  it('连续 60 步 → 只能撤 50 步（**超出部分被丢弃**）', () => {
    let stack = createUndoStack(0);
    for (let step = 1; step <= 60; step += 1) {
      stack = pushEdit(stack, step);
    }
    let undoCount = 0;
    while (stack.canUndo) {
      stack = undo(stack);
      undoCount += 1;
    }
    expect(undoCount).toBe(50);
    expect(stack.present).toBe(10);
  });

  it('撤销 → 重做 → 回到原值', () => {
    let stack = createUndoStack('a');
    stack = pushEdit(stack, 'b');
    stack = pushEdit(stack, 'c');
    stack = undo(stack);
    expect(stack.present).toBe('b');
    expect(stack.canRedo).toBe(true);
    stack = redo(stack);
    expect(stack.present).toBe('c');
  });

  it('**一次拖拽 = 一步**（撤销一次回到拖拽之前）', () => {
    let stack = createUndoStack('base');
    stack = replacePresent(stack, 'dragging');
    stack = commitEdit(stack, 'base');
    expect(stack.past).toHaveLength(1);
    stack = undo(stack);
    expect(stack.present).toBe('base');
  });

  it('拖拽没改动 → **不记历史**', () => {
    const stack = createUndoStack('same');
    expect(commitEdit(stack, 'same').past).toHaveLength(0);
  });

  it('新编辑 → **清空重做栈**', () => {
    let stack = createUndoStack('a');
    stack = pushEdit(stack, 'b');
    stack = undo(stack);
    expect(stack.canRedo).toBe(true);
    stack = pushEdit(stack, 'c');
    expect(stack.canRedo).toBe(false);
  });
});
