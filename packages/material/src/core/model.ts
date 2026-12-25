/**
 * `@material/material/core/model` —— **不含 ajv** 的 core 子路径（类型 + stride + errors + track + 朝向原语 + 读包路径）。
 *
 * ⚠️ **给谁用**（审计 X6 / Y2）：产品端（移动优先）与 `@material/player`（共享渲染器）
 *   只需要**类型**、**轨道视图**与**读包路径** —— **不需要** schema 校验 ——
 *   让它们带上 `ajv`（约 +40 KB gzip）等于「把校验器的代价摊给不需要它的人」。
 *   → **player / 产品端只准 import 这个子路径**；
 *     需要「解析 + 校验整个包」的**导入边界**（工具端）才 import `@material/material/core`（它含解析器 → 含 ajv）。
 *
 * ⚠️ **读包路径**（审计 Y2）：`readMaterial` 在本子路径里 —— 它做「版本分派 + 降级 + 12 条硬校验 +
 *   轨长校验」，**不做** ajv 整包校验（校验属于**导入 / 入库边界**，不属于运行期读取路径）。
 *   → 产品端 / player **不必** import 解析器就能「读一个包」。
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
export * from './track.js';
// 朝向原语（**无 ajv**）—— 8 点方位 / 覆盖记录 / 左右对调（审计 Y2 的派活前口径 · T06）。
export * from './facing.js';
// 读包路径（**无 ajv**）—— 版本分派 + 降级 + 12 条硬校验 + 轨长校验 + 组装。
export * from './read.js';
// ⚠️ **显式导出优先于 `export *`**：`.material.types.js` 里也有一个叫 `Material` 的名字
//   （生成物把根类型命名为 `Material` = `V1` 的别名）→ 这里的 `Material` 指向
//   **运行时对象**（`实施方案.md` §4.2 的那一个）；**包类型用 `V1` 取**（两者是同一个类型）。
export type { Material, ChoreoRuntime, ParseWarning } from './runtime.js';
