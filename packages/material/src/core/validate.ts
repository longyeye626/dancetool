/**
 * 运行期的 schema 校验层（ajv，draft 2020-12）—— **独立子路径导出**（审计 X6）。
 *
 * ⚠️ **为什么独立成子路径**（审计 X6）：`ajv` + schema JSON 是**运行期依赖**，
 *   而产品端（移动优先）与 `@material/player`（共享渲染器）只需要**类型与轨道视图** ——
 *   让每个消费者都带上 ajv（约 +40 KB gzip）等于「把校验器的代价摊给不需要它的人」。
 *   → 校验层单独一个子路径（`@material/material/core/validate`），
 *     **不含 ajv** 的那部分另开 `@material/material/core/model`（类型 + stride + errors + track）。
 *
 * ⚠️ **为什么不得在模块作用域 `ajv.compile`**：编译是**一次性开销**，
 *   而「import 即编译」会让**从不校验任何包**的消费者（player）也付这笔钱（冷启动代价）。
 *   → 改成**惰性编译**：第一次真正校验时才编译，之后复用（缓存编译结果）。
 *
 * ⚠️ **为什么必须由运行期执行**（审计 V1 / V2 / V3）：生成的类型是 schema 的**静态投影**，
 *   而投影会丢约束 —— TS 侧丢 `prefixItems`（V1），两端都丢 `allOf` 与
 *   「`required` + `additionalProperties`」的组合（V2）
 *   → 「**类型是给编译器看的，schema 是给运行时看的**」。
 *   解析器**先 ajv 校验整包**，再跑 `实施方案.md` §3.2 的 12 条硬校验（schema 表达不了的那部分）。
 *
 * 红线（`AGENTS.md` §4）：校验器**不读时钟、不发网络**（允许依赖 `ajv`，2026-12-24 裁决 · 审计 W2 = 方案 A'）。
 */
import Ajv2020 from 'ajv/dist/2020.js';
import addFormats from 'ajv-formats';
import type { ErrorObject, ValidateFunction } from 'ajv';

// ⚠️ **唯一真相源直接 import**（不复制、不生成第二份）：
//   schema 改了 → 打包产物自动跟着变 → **运行期用的就是仓里那一份**，不存在「两份 schema 分叉」。
//   代价：包对仓库目录结构有依赖（`@material/material` 是 `private: true` 的工作区包，不发布）—— 审计 X7 已登记。
import materialSchemaJson from '../../../../schema/material.schema.json' with { type: 'json' };

/**
 * ajv 实例（draft 2020-12）。
 *
 * ⚠️ 选项与门禁 ⑤（`scripts/check.mjs` 的「文档示例可校验」）**保持同款**：
 * · `allErrors: true` —— 一次报全部错误，便于定位；
 * · `strictRequired: false` —— 「在 `not` / `anyOf` 里用 `required` 判断字段存在」是**合法**写法，
 *   它是 schema 的写法 lint，不是「包不符合契约」，不该让解析失败。
 *
 * ⚠️ **实例化本身是廉价的**（不编译任何 schema）→ 放在模块作用域没问题；
 *   贵的是 `ajv.compile`（见下面的惰性编译）。
 */
const ajv = new Ajv2020({ allErrors: true, strict: true, strictRequired: false });

// `format` 断言（`format: uri` / `format: date`）—— ajv 默认不校验 format，必须显式加。
addFormats(ajv);

/** 编译结果缓存（惰性编译：第一次真正校验时才编译，之后复用）。 */
let validator: ValidateFunction | undefined;

/** 取编译好的校验器（**惰性编译** + 缓存）。 */
function getValidator(): ValidateFunction {
  if (validator === undefined) {
    // ⚠️ **编译放在函数体内，不放模块作用域**（审计 X6）：
    //   「import 即编译」会让**从不校验任何包**的消费者（player / 产品端）白付一次编译的冷启动代价。
    validator = ajv.compile(materialSchemaJson);
  }
  return validator;
}

/**
 * 按 schema 校验整个素材包。
 *
 * @param pkg 素材包的 `package.json` 内容（**未经信任**）
 * @returns 符合 schema 时 `true`，否则 `false`（**不抛错** —— 抛错由调用方决定，见 {@link materialSchemaErrors}）
 */
export function validateMaterialSchema(pkg: unknown): boolean {
  return getValidator()(pkg);
}

/**
 * 最近一次 {@link validateMaterialSchema} 校验的错误列表（ajv 的 `errors`）。
 *
 * ⚠️ ajv 的 `errors` 只在**最近一次**校验后有值 —— 调用方必须在 `validateMaterialSchema` 返回
 *   `false` 之后**紧接着**取它（否则拿到 `null`）。
 *
 * @returns 错误列表（每项带字段路径与 ajv 的 message）；没有错误时为空数组
 */
export function materialSchemaErrors(): readonly ErrorObject[] {
  return getValidator().errors ?? [];
}
