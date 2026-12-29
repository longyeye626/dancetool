/**
 * **候选抽屉的数据口径**（实施计划 **T23** · 标注台 · 计划 §7.7）—— **纯函数**。
 *
 * ⚠️ **本阶段只留接口**（计划 §7.7：「本阶段先把抽屉与数据读通，阶段 ⑦ 再接生成逻辑」）：
 *   **候选生成属 T26** → 本模块**不生成**任何候选。
 * ⚠️ **为什么留一个空实现**：抽屉 / 动作 / 挂载点**先接通**
 *   → 阶段 ⑦ 只需把 collectCandidates 换成真正的生成器，界面**不用重写**。
 */

/** **候选**的一类。 */
export type CandidateKind = 'section' | 'point_part' | 'formation_event' | 'low_confidence';

/** 一条候选。 */
export interface Candidate {
  /** 稳定 id（**同一份候选重复读出来的 id 相同** → 界面能拿它做 React key）。 */
  readonly id: string;
  /** 哪一类候选。 */
  readonly kind: CandidateKind;
  /** 显示名。 */
  readonly label: string;
  /** 起始（**秒**）。 */
  readonly start: number;
  /** 结束（**秒**）。 */
  readonly end: number;
}

/**
 * 读出这条素材的**候选**（**本棒为空** —— 生成逻辑属 T26）。
 *
 * ⚠️ **为什么现在返回空数组而不是编几个**：编出来的候选会**看起来能用**
 *   → 标注员会拿它当真的 → **错了还不报错**。
 *   → 宁可**明确空着**（界面写明「候选生成属 T26」）。
 *
 * @returns 候选列表（**当前恒为空**）
 */
export function collectCandidates(): readonly Candidate[] {
  return [];
}
