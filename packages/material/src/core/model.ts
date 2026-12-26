/**
 * `@material/material/core/model` —— **不含 ajv** 的 core 子路径（类型 + stride + errors + track + 朝向原语 +
 * 读包路径 + **呈现调色板**）。
 *
 * ⚠️ **给谁用**（审计 X6 / Y2）：产品端（移动优先）与 `@material/player`（共享渲染器）
 *   只需要**类型**、**轨道视图**与**读包路径** —— **不需要** schema 校验 ——
 *   让它们带上 `ajv`（约 +40 KB gzip）等于「把校验器的代价摊给不需要它的人」。
 *   → **player / 产品端只准 import 这个子路径**；
 *     需要「解析 + 校验整个包」的**导入边界**（工具端）才 import `@material/material/core`（它含解析器 → 含 ajv）。
 *
 * ⚠️ **读包路径**（审计 Y2）：`readMaterial` 在本子路径里 —— 它做「版本分派 + 降级 + **运行期收窄**
 *   + 12 条硬校验 + 轨长校验」，**不做** ajv 整包校验（校验属于**导入 / 入库边界**，不属于运行期读取路径）。
 *   → 产品端 / player **不必** import 解析器就能「读一个包」。
 *
 * ⚠️ **导出面是**显式清单**（审计 AA3 · P3）：本文件**逐个列出**导出的名字 ——
 *   否则「清单（`实施方案.md` §4.2）与实际导出面」会**各说各话**（审计 Z9 同族）。
 *   · 轨道：**只导接口** —— `FullTrack` / `RootTrack` / `TrackContext` **不导出**
 *     （审计 AA4：`TrackContext` 让帧率与登记口变成调用方可任意指定的**公开构造参数**
 *      → 覆盖记录可以登记进一个**脱离包**的数组 → 不报错）；
 *   · 朝向原语：只导**公共 API**（`normalizeFacing` 是公共 API；`checkFacingFrameRange` /
 *     `appendFacingOverride` 是**内部管线零件**，不导出）；
 *   · 读包路径：只导**入口** `readMaterial`（收窄 / 硬校验 / 建轨是**内部件**，
 *     导出它们就能**绕过收窄**—— 审计 Z9）。
 *
 * ⚠️ **只导类型时**用 `import type { … } from '@material/material/core/model'` ——
 *   `verbatimModuleSyntax` 下 `import type` 会被**整条擦除**（连模块都不加载）。
 *
 * 本子路径里的每个模块都**不得** import `ajv` 或 schema JSON（否则「无 ajv」的口径当场失真）
 * —— 门禁 ⑭「共享层导入边界」静态核对（`scripts/check.mjs`）。
 */
export * from './material.types.js';
export * from './stride.js';
export * from './errors.js';
// 轨道视图：**只导接口**（审计 AA4 —— 构造器与 `TrackContext` 不导出，外部无法自造轨道、
//   无法把登记口指到包外）。
export {
  type FullTrackView,
  type RootPosition,
  type RootTrackView,
  type TrackView,
  type TrackViewBase,
  type Vec3,
} from './track.js';
// 朝向原语（**无 ajv**）—— 8 点方位 / 覆盖记录 / 左右对调 / 读侧区间原语（审计 Y2 · T06 · AB3 · AA1）。
export {
  FACING_8_LABELS,
  type CoveredFrameRange,
  type Facing8,
  type FacingOverrideReason,
  coveredFrameRanges,
  facingIndex,
  facingToPoints,
  flipFacing,
  getFacingDiscrete,
  normalizeFacing,
  recordFacingOverride,
  snapFacingToSectorCenter,
  swapLeftRight,
} from './facing.js';
// 呈现调色板 / 线宽（**无 ajv**）—— **颜色只此一份**，渲染器只**读**不写。
//   ⚠️ 它住在 core 而不是 player：门禁 ⑬ 的色值扫描覆盖**共享层全量**（core + player + tool；
//     调色板是**登记在案**的豁免，范围由标记块界定 —— 审计 AE1 / AE2），
//     而 player **只准 import `@material/material/core/model`**（门禁 ⑭ 的白名单）→
//     走同一个公开子路径拿到调色板，**不拖 ajv**。
export {
  STROKE_WIDTHS_PX,
  THEME_COLORS,
  type DeviceTier,
  type ThemeColors,
  type ThemeName,
} from './presentation.js';
// 读包路径（**无 ajv**）—— 只导**入口**（内部件不导出，审计 Z9）。
export { readMaterial } from './read.js';
// ⚠️ **显式导出优先于 `export *`**：`.material.types.js` 里也有一个叫 `Material` 的名字
//   （生成物把根类型命名为 `Material` = `V1` 的别名）→ 这里的 `Material` 指向
//   **运行时对象**（`实施方案.md` §4.2 的那一个）；**包类型用 `V1` 取**（两者是同一个类型）。
export type {
  ChoreoRuntime,
  Material,
  ParseWarning,
  ReadAnnotations,
  ReadPackage,
  RuntimeAnnotations,
} from './runtime.js';
