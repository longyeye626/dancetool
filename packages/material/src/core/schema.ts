/**
 * @deprecated 校验层已移到 {@link ./validate.js}（**独立子路径导出**，审计 X6）。
 *
 * ⚠️ 本文件**保留**是为了不打断旧路径的 import（`./schema.js`）；
 *   新代码一律 import `./validate.js` 或包级子路径 `@material/material/core/validate`。
 *
 * ⚠️ **为什么校验层要独立成子路径**（审计 X6）：`ajv` + schema JSON 是运行期依赖，
 *   而产品端 / player 只需要类型与轨道视图 → 不该让它们拖进 ajv（约 +40 KB gzip）。
 *   → 不含 ajv 的那部分见 `@material/material/core/model`。
 */
export { materialSchemaErrors, validateMaterialSchema } from './validate.js';
