/**
 * `@material/core` —— 共享数据层（类型 / 解析 / 轨道读写 / 骨架语义）。
 *
 * 红线（`AGENTS.md` §4）：本层**不得**出现 fetch / localStorage / Math.random /
 * performance.now / Date.now，也不得读时钟（时钟由宿主注入给 `@material/player`）。
 *
 * ⚠️ **允许依赖 `ajv`**（2026-12-24 裁决 · 审计 W2 = 方案 A'）：校验器（JSON Schema 校验）
 * 不算 UI 框架 / 状态管理库；共享层**允许**依赖 `ajv`（仅用于解析期校验，不读时钟、不发网络）。
 *
 * 当前状态：阶段 ① —— **T05 已落地**（解析器 / 轨道视图 / 12 条硬校验）；
 * **T06 待做**（`facingIndex` / `flipFacing` / `recordFacingOverride` / `swapLeftRight` / `getFacingDiscrete`）。
 */
// 生成物：schema → TS 类型（T04 的产出；**禁止手改**，改 schema 后重新生成）。
// 导出它，类型才够得着 —— 本包的 exports 只暴露 `./core` 这一个入口。
export * from './material.types.js';
export * from './stride.js';
export * from './errors.js';
export * from './schema.js';
export * from './track.js';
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