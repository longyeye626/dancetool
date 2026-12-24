/**
 * 运行期的 schema 校验层（ajv，draft 2020-12）。
 *
 * ⚠️ **为什么共享层要依赖 ajv**（`AGENTS.md` §4 / `实施方案.md` §4.8，2026-12-24 裁决 · 审计 W2 = 方案 A'）：
 * **校验器（JSON Schema 校验）不算 UI 框架 / 状态管理库**；共享层**允许**依赖 `ajv`
 * （仅用于解析期校验，不读时钟、不发网络）→ 依赖集合 = `{three, ajv}`。
 *
 * ⚠️ **为什么必须由运行期执行**（审计 V1 / V2 / V3）：生成的类型是 schema 的**静态投影**，而**投影会丢约束**
 * —— TS 侧丢 `prefixItems`（V1），两端都丢 `allOf` 与「`required` + `additionalProperties`」的组合（V2）
 * → 「**类型是给编译器看的，schema 是给运行时看的**」。
 * 解析器**先 ajv 校验整包**，再跑 `实施方案.md` §3.2 的 12 条硬校验（schema 表达不了的那部分）。
 */
import Ajv2020 from 'ajv/dist/2020.js';
import addFormats from 'ajv-formats';

// ⚠️ **唯一真相源直接 import**（不复制、不生成第二份）：
//   schema 改了 → 打包产物自动跟着变 → **运行期用的就是仓里那一份**，不存在「两份 schema 分叉」。
//   代价：包对仓库目录结构有依赖（`@material/material` 是 `private: true` 的工作区包，不发布）。
import materialSchemaJson from '../../../../schema/material.schema.json';

/**
 * ajv 实例（draft 2020-12）。
 *
 * ⚠️ 选项与门禁 ⑤（`scripts/check.mjs` 的「文档示例可校验」）**保持同款**：
 * · `allErrors: true` —— 一次报全部错误，便于定位；
 * · `strictRequired: false` —— 「在 `not` / `anyOf` 里用 `required` 判断字段存在」是**合法**写法，
 *   它是 schema 的写法 lint，不是「包不符合契约」，不该让解析失败。
 */
const ajv = new Ajv2020({ allErrors: true, strict: true, strictRequired: false });

// `format` 断言（`format: uri` / `format: date`）—— ajv 默认不校验 format，必须显式加。
addFormats(ajv);

/** 编译好的整包校验函数（draft 2020-12）。 */
export const validateMaterialSchema = ajv.compile(materialSchemaJson);