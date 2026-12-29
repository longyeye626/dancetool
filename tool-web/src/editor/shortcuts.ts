/**
 * **快捷键**（实施计划 **T23** · 标注台 · 计划 §7.5）—— **纯函数**。
 *
 * ⚠️ **统一注册在一处**（计划 §7.5：shortcuts.ts）→ 各面板**不许各写一份**
 *   → 两处各说各话 → 同一个键在两处做不同的事（**不报错**）。
 * ⚠️ **输入框聚焦时不触发**（计划 §7.5）→ 否则打字会顺手拖时间轴。
 * ⚠️ **不许读时钟 / 不许自己取时间**（门禁 ⑬ 的「时钟 / 累加」禁令）。
 */

/** 快捷键触发的**动作**。 */
export type ShortcutAction =
  | 'togglePlay'
  | 'stepBack'
  | 'stepForward'
  | 'prevEightCount'
  | 'nextEightCount'
  | 'viewSource'
  | 'viewFigure'
  | 'viewSideBySide'
  | 'markCue'
  | 'markSection'
  | 'markPointPart'
  | 'markFormation'
  | 'confirmExit'
  | 'undo'
  | 'redo';

/** **键盘事件**的最小形态（只声明用到的成员）。 */
export interface KeyEventLike {
  /** 按下的键（event.key）。 */
  readonly key: string;
  /** Ctrl（Windows / Linux）。 */
  readonly ctrlKey: boolean;
  /** Shift。 */
  readonly shiftKey: boolean;
  /** Alt。 */
  readonly altKey: boolean;
  /** Meta（macOS 的 Command）。 */
  readonly metaKey: boolean;
}

/** **可能正在编辑**的 DOM 目标（只声明用到的成员）。 */
export interface EditableTargetLike {
  /** 标签名（大写）。 */
  readonly tagName?: string;
  /** 是否可编辑（contenteditable）。 */
  readonly isContentEditable?: boolean;
}

/** **会被输入框吃掉的标签名**。 */
const EDITABLE_TAGS: readonly string[] = ['INPUT', 'TEXTAREA', 'SELECT'];

/**
 * 这个目标是不是**正在编辑**（输入框 / 下拉 / 可编辑区域）。
 *
 * @param target 事件目标（**没有就当不在编辑**）
 * @returns 在编辑时为 true
 */
export function isEditableTarget(target: EditableTargetLike | null | undefined): boolean {
  if (target === null || target === undefined) return false;
  if (target.isContentEditable === true) return true;
  const tagName = target.tagName ?? '';
  return EDITABLE_TAGS.includes(tagName.toUpperCase());
}

/**
 * 由键盘事件**算出动作**（**没有对应动作就返回 null**）。
 *
 * ⚠️ **Ctrl+Z / Ctrl+Shift+Z**：撤销 / 重做（计划 §7.4）。
 *
 * @param event 键盘事件
 * @returns 动作（null = 不处理）
 */
export function shortcutFor(event: KeyEventLike): ShortcutAction | null {
  const modifier = event.ctrlKey || event.metaKey;
  if (modifier) {
    if (event.key === 'z' || event.key === 'Z') {
      return event.shiftKey ? 'redo' : 'undo';
    }
    return null;
  }
  switch (event.key) {
    case ' ':
      return 'togglePlay';
    case 'ArrowLeft':
      return 'stepBack';
    case 'ArrowRight':
      return 'stepForward';
    case ',':
      return 'prevEightCount';
    case '.':
      return 'nextEightCount';
    case '1':
      return 'viewSource';
    case '2':
      return 'viewFigure';
    case '3':
      return 'viewSideBySide';
    case 'm':
    case 'M':
      return 'markCue';
    case 's':
    case 'S':
      return 'markSection';
    case 'p':
    case 'P':
      return 'markPointPart';
    case 'f':
    case 'F':
      return 'markFormation';
    case 'q':
    case 'Q':
      return 'confirmExit';
    default:
      return null;
  }
}

/**
 * **由键盘事件算出动作**（**输入框聚焦时返回 null** —— 计划 §7.5）。
 *
 * ⚠️ **这是「输入框聚焦时不触发」的守门**：打字时手放在快捷键上
 *   → 顺手按了空格 → **画面跳走**（还**不报错**）。
 *
 * @param event 键盘事件
 * @param target 事件目标（**没有就当不在编辑**）
 * @returns 动作（null = 不处理）
 */
export function resolveShortcut(
  event: KeyEventLike,
  target: EditableTargetLike | null,
): ShortcutAction | null {
  if (isEditableTarget(target)) return null;
  return shortcutFor(event);
}

/** 快捷键提示条的一行。 */
export interface ShortcutHint {
  /** 按键（显示用）。 */
  readonly keys: string;
  /** 做什么（显示用）。 */
  readonly label: string;
}

/**
 * **快捷键提示条**的内容（**常驻工具栏右侧** —— 计划 §7.5）。
 */
export const SHORTCUT_HINTS: readonly ShortcutHint[] = [
  { keys: '空格', label: '播放 / 暂停' },
  { keys: '← / →', label: '逐帧' },
  { keys: ', / .', label: '上/下一个 8 拍' },
  { keys: '1 / 2 / 3', label: '单屏显示' },
  { keys: 'M', label: '打标记' },
  { keys: 'S', label: '打段落' },
  { keys: 'P', label: '打招牌动作' },
  { keys: 'F', label: '打队形点' },
  { keys: 'Q', label: '退出（确认未保存）' },
  { keys: 'Ctrl+Z', label: '撤销' },
  { keys: 'Ctrl+Shift+Z', label: '重做' },
];
