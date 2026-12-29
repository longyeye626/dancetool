/**
 * **Undo / Redo 栈**（实施计划 **T23** · 标注台 · 工具私有）—— **纯函数**。
 *
 * ⚠️ **为什么在工具侧**：这是**编辑器的历史**，不是素材的一部分
 *   → 共享层（core / player / tool）**不许**有它（AGENTS.md §4：共享层只做纯计算）。
 * ⚠️ **深度 ≥ 50 步**（计划 §7.4）→ 一次拖拽算**一步**（不是每个像素一步）。
 * ⚠️ **不写死条数**：深度做成**参数**（默认 50）→ 门禁与测试都按「结构性质」断言。
 */

/** Undo / Redo 栈的**深度下限**（计划 §7.4：≥ 50 步）。 */
export const UNDO_STACK_LIMIT = 50;

/** Undo / Redo 栈。 */
export interface UndoStack<T> {
  /** 当前值。 */
  readonly present: T;
  /** 可撤销的历史（**从早到晚**）。 */
  readonly past: readonly T[];
  /** 可重做的未来（**从近到远**）。 */
  readonly future: readonly T[];
  /** 能不能撤销。 */
  readonly canUndo: boolean;
  /** 能不能重做。 */
  readonly canRedo: boolean;
  /** 深度上限（**随栈一起走** → 推进历史时用的是同一个上限）。 */
  readonly limit: number;
}

/**
 * 建一个栈。
 *
 * @param initial 初值
 * @param limit 深度上限（默认 {@link UNDO_STACK_LIMIT}）
 * @returns 栈
 */
export function createUndoStack<T>(initial: T, limit: number = UNDO_STACK_LIMIT): UndoStack<T> {
  return {
    present: initial,
    past: [],
    future: [],
    canUndo: false,
    canRedo: false,
    limit,
  };
}

/**
 * **替换当前值**（**不记历史**）—— 拖拽过程中每次移动都走这里。
 *
 * ⚠️ **为什么拖拽不记历史**：一次拖拽会产生几十次移动
 *   → 每次都记一步 → 撤销一次只回退一个像素（**撤销变得没法用**）。
 *
 * @param stack 栈
 * @param next 新值
 * @returns 新栈
 */
export function replacePresent<T>(stack: UndoStack<T>, next: T): UndoStack<T> {
  if (Object.is(stack.present, next)) return stack;
  return { ...stack, present: next };
}

/**
 * **记一步编辑**（把 base 推进历史 · 当前值不变）。
 *
 * ⚠️ **一次拖拽 = 一步**：拖拽开始时把「拖之前」的值存下来，
 *   松手时用本函数推进历史 → 撤销一次 = 撤销整段拖拽。
 *
 * @param stack 栈
 * @param base 拖拽之前（或编辑之前）的值
 * @param limit 深度上限
 * @returns 新栈
 */
export function commitEdit<T>(stack: UndoStack<T>, base: T): UndoStack<T> {
  if (Object.is(stack.present, base)) return stack;
  const past = [...stack.past, base];
  const trimmed = past.length > stack.limit ? past.slice(past.length - stack.limit) : past;
  return {
    present: stack.present,
    past: trimmed,
    future: [],
    canUndo: trimmed.length > 0,
    canRedo: false,
    limit: stack.limit,
  };
}

/**
 * **记一步编辑并换当前值**（键盘触发的那种「一步」）。
 *
 * @param stack 栈
 * @param next 新值
 * @param limit 深度上限
 * @returns 新栈
 */
export function pushEdit<T>(stack: UndoStack<T>, next: T): UndoStack<T> {
  const base = stack.present;
  if (Object.is(base, next)) return stack;
  const past = [...stack.past, base];
  const trimmed = past.length > stack.limit ? past.slice(past.length - stack.limit) : past;
  return {
    present: next,
    past: trimmed,
    future: [],
    canUndo: trimmed.length > 0,
    canRedo: false,
    limit: stack.limit,
  };
}

/**
 * **撤销一步**。
 *
 * @param stack 栈
 * @returns 新栈（**没得撤时原样返回**）
 */
export function undo<T>(stack: UndoStack<T>): UndoStack<T> {
  const base = stack.past[stack.past.length - 1];
  if (base === undefined) return stack;
  const past = stack.past.slice(0, stack.past.length - 1);
  return {
    present: base,
    past,
    future: [stack.present, ...stack.future],
    canUndo: past.length > 0,
    canRedo: true,
    limit: stack.limit,
  };
}

/**
 * **重做一步**。
 *
 * @param stack 栈
 * @returns 新栈（**没得重做时原样返回**）
 */
export function redo<T>(stack: UndoStack<T>): UndoStack<T> {
  const next = stack.future[0];
  if (next === undefined) return stack;
  const future = stack.future.slice(1);
  const past = [...stack.past, stack.present];
  return {
    present: next,
    past,
    future,
    canUndo: true,
    canRedo: future.length > 0,
    limit: stack.limit,
  };
}
