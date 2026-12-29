/**
 * **快捷键**（纯逻辑单测 · 实施计划 **T23** · 计划 §7.5）。
 *
 * ⚠️ **判据分型**：
 * · 「输入框聚焦时不触发」= **许可型**；
 * · 「每个键映射到哪个动作」= **公式型**。
 */
import { describe, expect, it } from 'vitest';

import {
  isEditableTarget,
  resolveShortcut,
  shortcutFor,
  SHORTCUT_HINTS,
  type KeyEventLike,
} from '../src/editor/shortcuts';

/** 造一个键盘事件。 */
function key(
  name: string,
  modifiers: { ctrl?: boolean; shift?: boolean } = {},
): KeyEventLike {
  return {
    key: name,
    ctrlKey: modifiers.ctrl === true,
    shiftKey: modifiers.shift === true,
    altKey: false,
    metaKey: false,
  };
}

describe('快捷键映射（公式型）', () => {
  it('空格 = 播放 / 暂停', () => {
    expect(shortcutFor(key(' '))).toBe('togglePlay');
  });

  it('← / → = 逐帧', () => {
    expect(shortcutFor(key('ArrowLeft'))).toBe('stepBack');
    expect(shortcutFor(key('ArrowRight'))).toBe('stepForward');
  });

  it(', / . = 上/下一个 8 拍', () => {
    expect(shortcutFor(key(','))).toBe('prevEightCount');
    expect(shortcutFor(key('.'))).toBe('nextEightCount');
  });

  it('1 / 2 / 3 = 单屏显示模式', () => {
    expect(shortcutFor(key('1'))).toBe('viewSource');
    expect(shortcutFor(key('2'))).toBe('viewFigure');
    expect(shortcutFor(key('3'))).toBe('viewSideBySide');
  });

  it('M / S / P / F = 打标记 / 段落 / 招牌动作 / 队形点', () => {
    expect(shortcutFor(key('m'))).toBe('markCue');
    expect(shortcutFor(key('s'))).toBe('markSection');
    expect(shortcutFor(key('p'))).toBe('markPointPart');
    expect(shortcutFor(key('f'))).toBe('markFormation');
  });

  it('Q = 退出（确认未保存）', () => {
    expect(shortcutFor(key('q'))).toBe('confirmExit');
  });

  it('Ctrl+Z = 撤销 · Ctrl+Shift+Z = 重做', () => {
    expect(shortcutFor(key('z', { ctrl: true }))).toBe('undo');
    expect(shortcutFor(key('z', { ctrl: true, shift: true }))).toBe('redo');
  });

  it('不认识的键 → null（**不处理**）', () => {
    expect(shortcutFor(key('F5'))).toBeNull();
    expect(shortcutFor(key('z'))).toBeNull();
  });
});

describe('输入框聚焦时不触发（许可型）', () => {
  it('输入框 / 下拉 / 文本域 / 可编辑区域 → 正在编辑', () => {
    expect(isEditableTarget({ tagName: 'INPUT' })).toBe(true);
    expect(isEditableTarget({ tagName: 'TEXTAREA' })).toBe(true);
    expect(isEditableTarget({ tagName: 'SELECT' })).toBe(true);
    expect(isEditableTarget({ tagName: 'DIV', isContentEditable: true })).toBe(true);
  });

  it('普通元素 / 没有目标 → 不在编辑', () => {
    expect(isEditableTarget({ tagName: 'DIV' })).toBe(false);
    expect(isEditableTarget(null)).toBe(false);
    expect(isEditableTarget(undefined)).toBe(false);
  });

  it('**聚焦时快捷键不触发**（打字不该顺手拖时间轴）', () => {
    expect(resolveShortcut(key(' '), { tagName: 'INPUT' })).toBeNull();
    expect(resolveShortcut(key('z', { ctrl: true }), { tagName: 'TEXTAREA' })).toBeNull();
    expect(resolveShortcut(key(' '), { tagName: 'DIV' })).toBe('togglePlay');
  });
});

describe('快捷键提示条（计划 §7.5 · 常驻工具栏右侧）', () => {
  it('提示条覆盖计划里列的**每一个键**', () => {
    const keys = SHORTCUT_HINTS.map((hint) => hint.keys).join(' ');
    for (const expected of ['空格', '← / →', ', / .', '1 / 2 / 3', 'M', 'S', 'P', 'F', 'Q', 'Ctrl+Z']) {
      expect(keys).toContain(expected);
    }
  });
});
