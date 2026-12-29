/**
 * **俯视队形图**的坐标口径（实施计划 **T22 / T25** · 编辑台）。
 *
 * ⚠️ **方向是红线**（`AGENTS.md` §3.1）：正上方俯视、**非镜像**视图；
 *   `+Z`（舞台前方 / 观众侧）画在图的**下方**，`+X`（角色左手）画在图的**右侧**。
 *   → 于是 1 点在正下、3 点在正左、5 点在正上、7 点在正右。
 *
 * ⚠️ **换算只有一份实现**（R10）：**共享层** `@material/material/player` 的
 *   `projectStageToFormation` 才是**唯一**的那份 → 本文件只做**转出**与**收集**
 *   → 工具端与导出、产品端**必然一致**（各写一份 = 方向迟早分叉、且**不报错**）。
 *
 * ⚠️ **真正的绘制**在共享层的 `drawFormation`（**不许**在工具端另画一份）。
 */
import {
  FORMATION_STAGE_X_RANGE_M,
  FORMATION_STAGE_Z_RANGE_M,
  projectStageToFormation,
  type FormationProjection,
} from '@material/material/player';

/** 舞台的横向范围（米 · `AGENTS.md` §3.1）—— **共享层那一份**的转出。 */
export const STAGE_X_RANGE_M = FORMATION_STAGE_X_RANGE_M;

/** 舞台的纵深范围（米 · `AGENTS.md` §3.1）—— **共享层那一份**的转出。 */
export const STAGE_Z_RANGE_M = FORMATION_STAGE_Z_RANGE_M;

/** **俯视图归一化坐标**（0 ~ 1；`py` 向下增长 = **+Z 在下**）—— **共享层那一份**。 */
export type { FormationProjection };

/** 把**舞台世界坐标**换算成**俯视图归一化坐标**（**共享层那一份**）。 */
export { projectStageToFormation };

/** 某成员在某帧的走位（**世界坐标** · 米）。 */
export interface FormationEntry {
  /** 成员 id。 */
  readonly memberId: string;
  /** 走位横坐标（米 · `+X` = 角色左手方向）。 */
  readonly x: number;
  /** 走位纵深坐标（米 · `+Z` = 舞台前方）。 */
  readonly z: number;
}

/** 俯视图上的一个成员点。 */
export interface FormationPoint extends FormationEntry {
  /** 俯视图归一化坐标。 */
  readonly projection: FormationProjection;
}

/**
 * 把成员的走位列表投影成俯视图上的点（**保序**）。
 *
 * @param entries 成员走位列表
 * @returns 俯视图上的点
 */
export function collectFormationPoints(
  entries: readonly FormationEntry[],
): readonly FormationPoint[] {
  return entries.map((entry) => ({
    ...entry,
    projection: projectStageToFormation(entry.x, entry.z),
  }));
}
