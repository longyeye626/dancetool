/**
 * 帧布局常量 —— **所有偏移量集中在本文件**。
 *
 * ⚠️ `后台工具实施计划.md` §4.4：「**所有偏移常量集中在 `packages/material/src/core/stride.ts` 单一文件**，
 * 字段全部从常量读取，**禁止在别处硬编码 19 / 76 / 77 之类数字**」。
 *
 * 契约来源：`AGENTS.md` §3.2（19 个语义关节，顺序固定）/ §3.3（帧布局与 stride）。
 */

/** 语义关节数（R5：19 个，顺序固定）。 */
export const JOINT_COUNT = 19;

/** 单个关节坐标占用的 float 数（x, y, z）。 */
export const XYZ_STRIDE = 3;

/** full 轨帧内：置信度区起始下标（= 19 × 3）。 */
export const CONF_OFFSET = JOINT_COUNT * XYZ_STRIDE;

/** full 轨帧内：`facing` 的下标（= 19 × 3 + 19）。 */
export const FACING_OFFSET = CONF_OFFSET + JOINT_COUNT;

/** full 轨：每帧 float 数（19 × 3 + 19 + 1 = 77）。 */
export const FULL_STRIDE = FACING_OFFSET + 1;

/** root 轨帧内：`facing` 的下标（x, z, facing）。 */
export const ROOT_FACING_OFFSET = 2;

/** root 轨：每帧 float 数（x, z, facing = 3）。 */
export const ROOT_STRIDE = ROOT_FACING_OFFSET + 1;

/** float32 的字节数。 */
export const FLOAT32_BYTES = 4;

/** full 轨的二进制格式标识。 */
export const FULL_FORMAT = 'bin_f32_v1';

/** full 轨的帧内布局标识。 */
export const FULL_LAYOUT = 'xyz_conf_facing';

/** root 轨的二进制格式标识。 */
export const ROOT_FORMAT = 'bin_root_f32_v1';

/** root 轨的帧内布局标识。 */
export const ROOT_LAYOUT = 'xz_facing';

/**
 * 按轨道类型取每帧 float 数。
 *
 * @param kind 轨道类型（`full` = 19 关节全身；`root` = 只存走位与朝向）
 * @returns 每帧的 float 数
 */
export function strideOf(kind: 'full' | 'root'): number {
  return kind === 'full' ? FULL_STRIDE : ROOT_STRIDE;
}