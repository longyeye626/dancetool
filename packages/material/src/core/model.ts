/**
 * `@material/material/core/model` —— **不含 ajv** 的 core 子路径（类型 + stride + errors + track）。
 *
 * ⚠️ **给谁用**（审计 X6）：产品端（移动优先）与 `@material/player`（共享渲染器）
 *   只需要**类型**与**轨道视图**，**不需要** schema 校验 ——
 *   让它们带上 `ajv`（约 +40 KB gzip）等于「把校验器的代价摊给不需要它的人」。
 *   → **player / 产品端只准 import 这个子路径**；
 *     需要「解析 + 校验整个包」的工具端才 import `@material/material/core`（它含解析器 → 含 ajv）。
 *
 * ⚠️ **只导类型时**用 `import type { … } from '@material/material/core/model'` ——
 *   `verbatimModuleSyntax` 下 `import type` 会被**整条擦除**（连模块都不加载）。
 *
 * 本子路径里的每个模块都**不得** import `ajv` 或 schema JSON（否则「无 ajv」的口径当场失真）。
 */
export * from './material.types.js';
export * from './stride.js';
export * from './errors.js';
export * from './track.js';
