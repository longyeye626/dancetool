/**
 * `@material/core` —— 共享数据层（类型 / 解析 / 轨道读写 / 骨架语义）。
 *
 * 红线（`AGENTS.md` §4）：本层**不得**出现 fetch / localStorage / Math.random /
 * performance.now / Date.now，也不得读时钟（时钟由宿主注入给 `@material/player`）。
 *
 * ⚠️ **允许依赖 `ajv`**（2026-12-24 裁决 · 审计 W2 = 方案 A'）：校验器（JSON Schema 校验）
 * 不算 UI 框架 / 状态管理库；共享层**允许**依赖 `ajv`（仅用于解析期校验，不读时钟、不发网络）。
 *
 * ⚠️ **本入口含解析器 → 含 `ajv`**（审计 X6）：只要「解析 + 校验整个包」才用这个入口
 *   （**工具端的导入 / 入库边界**）。产品端与 `@material/player` 只用**无 ajv** 的
 *   `@material/material/core/model`（类型 + stride + errors + track + **读包路径 `readMaterial`**）；
 *   单独要校验器时用 `@material/material/core/validate`。
 *   → 本文件**不再**无条件 `export * from './schema.js'`（那会让每个消费者都带上 ajv）。
 *
 * 当前状态：阶段 ① —— **T05 已落地**（解析器 / 轨道视图 / 12 条硬校验）；
 * **T06 已落地**（`facingIndex` / `facingToPoints` / `FACING_8_LABELS` / `getFacingDiscrete` /
 * `flipFacing` / `recordFacingOverride` / `swapLeftRight` —— **住在无 ajv 的 `core/model` 子路径**，
 * 门禁 ⑭ ③ 守着这条）。
 */
// 生成物：schema → TS 类型（T04 的产出；**禁止手改**，改 schema 后重新生成）。
// 无 ajv 的那部分（类型 / stride / errors / track / 读包路径）—— 产品端与 player 的入口。
export * from './model.js';
// ⚠️ `parser.ts` 的运行时 `Material`（`实施方案.md` §4.2）与生成物的 `Material`（**包**类型）同名
//    → 这里**必须显式再导出**：显式导出优先于 `export *`（否则两处同名 → 编译期报歧义）。
//    包类型仍可用 `V1` 取到（`Material` 就是 `V1` 的别名）。
export {
  parseMaterial,
  parseV1,
  serializeMaterial,
  SCHEMA_VERSION_V1,
  type Material,
  type ParseWarning,
  type ChoreoRuntime,
} from './parser.js';
