/**
 * **ViewState** —— 全局观看状态（`实施方案.md` §4.4）。
 *
 * ⚠️ **为什么是「全局」而不是每个 Player 一份**（§4.4）：镜像 / 主题 / 人偶形态是**全局**的
 *   —— 多个 Player（主视图 + 俯视队形图）共享一份 → 从根上杜绝「主视图与俯视图不一致」。
 *
 * ⚠️ **「未设置」= `undefined`**（不是 `false`、不是某个具体值）→ 交给 deviceTier 默认
 *   （`resolvePresentation` 的优先级：**用户显式设置 > deviceTier 默认**）。
 *
 * ⚠️ **`mirror` 的语义**（`AGENTS.md` §9 / §4.4）：
 *   · `false`（默认）= **非镜像视图** = 解剖学左手出现在**画面右侧** → 「照着学」用的基准视图；
 *   · `true` = **镜像练习视图** = 照镜子的样子（解剖学左手出现在画面左侧）。
 *   → **颜色始终标记解剖学左右**（红 = 左、蓝 = 右）：镜像后画面左右对调，
 *     红色的那条手臂出现在另一侧，但它标记的**仍然是左手**。
 *   → **8 点方位文案不随镜像改变**（它描述的是**舞台方位**，不是画面方位）。
 */
import type { ThemeName } from '@material/material/core/model';

import type { DepthCue } from './presentation.js';

/** 人偶形态（`silhouette` = 极简剪影；`skeleton` = 纯骨架；`both` = 两者叠加）。 */
export type FigureForm = 'silhouette' | 'skeleton' | 'both';

/** 背景模式（`none` = 纯色 + 淡地面投影；`blur` = 模糊底图）。 */
export type BackgroundMode = 'none' | 'blur';

/**
 * 全局观看状态。
 *
 * ⚠️ 四个**可选项**（`theme` / `figure` / `background` / `groundShadow`）= **用户显式设置**；
 *   `undefined` = **未设置** → 由 deviceTier 默认决定。
 */
export interface ViewState {
  /** 是否镜像（见文件头的语义）。 */
  readonly mirror: boolean;
  /** 主题（**未设置 = undefined** —— 与「用户没设过」同义）。 */
  readonly theme?: ThemeName | undefined;
  /** 人偶形态（**未设置 = undefined**）。 */
  readonly figure?: FigureForm | undefined;
  /** 背景（**未设置 = undefined**）。 */
  readonly background?: BackgroundMode | undefined;
  /** 地面投影（**未设置 = undefined**）。 */
  readonly groundShadow?: boolean | undefined;
  /**
   * 深度线索的层（**四层，逐层可独立开关**）。
   *
   * ⚠️ **未设置 = `undefined` = 全部四层都开**（`AGENTS.md` §9：深度线索**用了多层**，
   *   不是只靠其中一层）→ 交给 deviceTier 默认。
   * ⚠️ 这是**用户显式设置**（关掉某一层 → 画面**必须变** —— 审计 §7I.3 的判据 ④）。
   */
  readonly depthCues?: readonly DepthCue[] | undefined;
  /** 是否高亮低置信度关节。 */
  readonly confidenceHighlight: boolean;
  /** 置信度阈值（低于它算「低置信度」）。 */
  readonly confidenceThreshold: number;
  /** 是否显示朝向标记。 */
  readonly showFacing: boolean;
  /**
   * 改状态（**局部合并**）。
   *
   * @param patch 要改的字段；四个可选项**传 `undefined` = 改回「未设置」**
   */
  set(patch: ViewStatePatch): void;
  /**
   * 订阅状态变化。
   *
   * @param cb 回调（无参数）
   * @returns 退订函数
   */
  on(cb: () => void): () => void;
}

/**
 * `set()` 的入参类型。
 *
 * ⚠️ 与 `Partial<ViewState>` 的差别：四个可选项**允许显式传 `undefined`** ——
 *   「改回未设置」是**合法的用户操作**（用户把主题改回「跟随设备」），
 *   而 `Partial<ViewState>`（在 `exactOptionalPropertyTypes` 下）**不允许**传 `undefined`。
 */
export type ViewStatePatch = Partial<
  Omit<ViewState, 'theme' | 'figure' | 'background' | 'groundShadow' | 'depthCues'>
> & {
  readonly theme?: ThemeName | undefined;
  readonly figure?: FigureForm | undefined;
  readonly background?: BackgroundMode | undefined;
  readonly groundShadow?: boolean | undefined;
  readonly depthCues?: readonly DepthCue[] | undefined;
};

/**
 * 两组深度线索层**是否相同**（**逐项比较，顺序也算**）。
 *
 * ⚠️ 「键在场」= 用户**显式设置过**（哪怕设成同一个值）→ 那不算「变了」→ 不广播。
 *
 * @param a 第一组
 * @param b 第二组
 * @returns 是否相同
 */
function sameCues(a: readonly DepthCue[] | undefined, b: readonly DepthCue[] | undefined): boolean {
  if (a === undefined || b === undefined) return a === b;
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i += 1) {
    if (a[i] !== b[i]) return false;
  }
  return true;
}

/** 置信度高亮的**默认阈值**（低于它算低置信度）。 */
export const DEFAULT_CONFIDENCE_THRESHOLD = 0.5;

/**
 * 创建全局观看状态。
 *
 * @param initial 初始状态（**只覆盖给定的字段**；其余取默认值）
 * @returns ViewState
 */
export function createViewState(initial?: Partial<ViewState>): ViewState {
  const state = {
    mirror: false,
    theme: undefined,
    figure: undefined,
    background: undefined,
    groundShadow: undefined,
    depthCues: undefined,
    confidenceHighlight: false,
    confidenceThreshold: DEFAULT_CONFIDENCE_THRESHOLD,
    showFacing: true,
  } as {
    mirror: boolean;
    theme: ThemeName | undefined;
    figure: FigureForm | undefined;
    background: BackgroundMode | undefined;
    groundShadow: boolean | undefined;
    depthCues: readonly DepthCue[] | undefined;
    confidenceHighlight: boolean;
    confidenceThreshold: number;
    showFacing: boolean;
  };

  const listeners: Array<() => void> = [];

  if (initial !== undefined) applyPatch(initial);

  /**
   * 合并一个局部补丁。
   *
   * ⚠️ **「键在场」才算设置**（`'theme' in patch`）——
   *   四个可选项**传 `undefined` = 改回「未设置」**（合法的用户操作），
   *   而**不传这个键** = 保持原值。两者必须能区分，否则「用户没设置」与「用户设成未设置」分不清。
   */
  function applyPatch(patch: ViewStatePatch): void {
    let changed = false;
    if (patch.mirror !== undefined && patch.mirror !== state.mirror) {
      state.mirror = patch.mirror;
      changed = true;
    }
    if (patch.confidenceHighlight !== undefined && patch.confidenceHighlight !== state.confidenceHighlight) {
      state.confidenceHighlight = patch.confidenceHighlight;
      changed = true;
    }
    if (
      patch.confidenceThreshold !== undefined &&
      patch.confidenceThreshold !== state.confidenceThreshold
    ) {
      state.confidenceThreshold = patch.confidenceThreshold;
      changed = true;
    }
    if (patch.showFacing !== undefined && patch.showFacing !== state.showFacing) {
      state.showFacing = patch.showFacing;
      changed = true;
    }
    if ('theme' in patch && patch.theme !== state.theme) {
      state.theme = patch.theme;
      changed = true;
    }
    if ('figure' in patch && patch.figure !== state.figure) {
      state.figure = patch.figure;
      changed = true;
    }
    if ('background' in patch && patch.background !== state.background) {
      state.background = patch.background;
      changed = true;
    }
    if ('groundShadow' in patch && patch.groundShadow !== state.groundShadow) {
      state.groundShadow = patch.groundShadow;
      changed = true;
    }
    if ('depthCues' in patch && !sameCues(patch.depthCues, state.depthCues)) {
      state.depthCues = patch.depthCues;
      changed = true;
    }
    if (changed) {
      for (const cb of [...listeners]) cb();
    }
  }

  return {
    get mirror(): boolean {
      return state.mirror;
    },
    get theme(): ThemeName | undefined {
      return state.theme;
    },
    get figure(): FigureForm | undefined {
      return state.figure;
    },
    get background(): BackgroundMode | undefined {
      return state.background;
    },
    get groundShadow(): boolean | undefined {
      return state.groundShadow;
    },
    get depthCues(): readonly DepthCue[] | undefined {
      return state.depthCues;
    },
    get confidenceHighlight(): boolean {
      return state.confidenceHighlight;
    },
    get confidenceThreshold(): number {
      return state.confidenceThreshold;
    },
    get showFacing(): boolean {
      return state.showFacing;
    },
    set(patch: ViewStatePatch): void {
      applyPatch(patch);
    },
    on(cb: () => void): () => void {
      listeners.push(cb);
      return () => {
        const index = listeners.indexOf(cb);
        if (index >= 0) listeners.splice(index, 1);
      };
    },
  };
}
