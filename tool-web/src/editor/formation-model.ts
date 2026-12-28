/**
 * **俯视队形图**的坐标口径（实施计划 **T22** · 编辑台 · **本棒只做外壳**）。
 *
 * ⚠️ **方向是红线**（`AGENTS.md` §3.1）：正上方俯视、**非镜像**视图；
 *   `+Z`（舞台前方 / 观众侧）画在图的**下方**，`+X`（角色左手）画在图的**右侧**。
 *   → 于是 1 点在正下、3 点在正左、5 点在正上、7 点在正右。
 * ⚠️ **本文件只做**「世界坐标 → 俯视图归一化坐标」的**换算**与**成员位置收集**；
 *   **真正的绘制**属 **T25**（共享层的 `drawFormation`）→ **不在工具端另写一份**（R10）。
 */

/** 舞台的横向范围（米 · `AGENTS.md` §3.1）。 */
export const STAGE_X_RANGE_M = { min: -3.0, max: 3.0 } as const;

/** 舞台的纵深范围（米 · `AGENTS.md` §3.1）。 */
export const STAGE_Z_RANGE_M = { min: -4.0, max: 4.0 } as const;

/** **俯视图归一化坐标**（0 ~ 1；`py` 向下增长 = **+Z 在下**）。 */
export interface FormationProjection {
  /** 横向位置（0 = 最左 = `-X`，1 = 最右 = `+X`）。 */
  readonly px: number;
  /** 纵向位置（0 = 最上 = `-Z`，1 = 最下 = `+Z`）。 */
  readonly py: number;
}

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
 * 把一个数夹到 `[0, 1]`。
 *
 * @param value 待夹的值
 * @returns 夹取后的值
 */
function clamp01(value: number): number {
  if (!Number.isFinite(value)) return 0;
  if (value < 0) return 0;
  if (value > 1) return 1;
  return value;
}

/**
 * 把**舞台世界坐标**换算成**俯视图归一化坐标**。
 *
 * ⚠️ **非镜像**：`+X` → **右**、`+Z` → **下**（`AGENTS.md` §3.1 的俯视队形图口径）。
 *   镜像了 → 「1 点在正下」变成「1 点在正上」→ 8 点方位整体对调、且**不报错**。
 *
 * @param x 走位横坐标（米）
 * @param z 走位纵深坐标（米）
 * @returns 归一化坐标
 */
export function projectStageToFormation(x: number, z: number): FormationProjection {
  const px = (x - STAGE_X_RANGE_M.min) / (STAGE_X_RANGE_M.max - STAGE_X_RANGE_M.min);
  const py = (z - STAGE_Z_RANGE_M.min) / (STAGE_Z_RANGE_M.max - STAGE_Z_RANGE_M.min);
  return { px: clamp01(px), py: clamp01(py) };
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
