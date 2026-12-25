/**
 * 素材包解析器 —— `@material/core` 的**导入路径**（工具端：解析 + 校验整个包）。
 *
 * ⚠️ **执行顺序（不可颠倒）**：
 *   ① **版本分派**（`AGENTS.md` §3.4 规则 7 / 规则 8）：`schema_version` 未识别 → 抛 `UnsupportedSchemaVersionError`；
 *   ② **降级**（硬校验 ②：`beats.downbeats` **字段缺失** → 按 `beats[]` 下标 % 4 == 0 推定强拍 + 记 warning）；
 *   ③ **ajv 整包校验**（schema 表达得了的约束全在这一层，审计 V3 的方案 A；
 *      校验器在**独立子路径** `./validate.js`、**惰性编译**，审计 X6）；
 *   ④ **12 条硬校验**（`实施方案.md` §3.2 —— schema 表达不了的那部分）；
 *   ⑤ **轨长校验**（轨长必须 = `choreo.frame_count − tracks[].start_index`，且必须等于 `.bin` 的实际帧数）。
 *
 * ⚠️ **为什么 ② 必须排在 ③ 之前**：否则「缺 `downbeats`」的包会被 ajv 当场拒掉，
 *   硬校验 ② 的「**降级而不是报错**」口径就**永不触发**（两份清单都写明降级优先）。
 * ⚠️ 这是**唯一**一条排在 ajv 之前的处理，且它**只补 `beats.downbeats` 的「字段缺失」**；
 *   其余必填字段、以及 `downbeats: []`（空数组，schema 的 `minItems: 1` 判非法）与形状不对的
 *   `downbeats`（如 `downbeats: 5`）一律由 ajv 拒收（审计 X2 裁决 A：**解析器不得比 schema 更宽容**）。
 *
 * ⚠️ **错误必须可定位**（计划 §4.4）：每个错误都带**字段路径**或**帧号**与期望值，不抛笼统的 `Invalid material`。
 *
 * ⚠️ **本文件含 ajv**（经 `./validate.js`）→ 它**只在导入 / 入库边界**使用；
 *   产品端与 `@material/player` 走**无 ajv 的读包路径** `@material/material/core/model` 的
 *   `readMaterial`（审计 Y2 —— 见 `./read.ts` 的文件头：两条路径**只差 ajv 那一行**）。
 */
import { SchemaValidationError, UnsupportedSchemaVersionError } from './errors.js';
import type { ErrorObject } from 'ajv';

import { materialSchemaErrors, validateMaterialSchema } from './validate.js';
import {
  SCHEMA_VERSION_V1,
  degradeDownbeats,
  finalizeMaterial,
  readSchemaVersion,
} from './read.js';
import type { Material, ParseWarning } from './runtime.js';
import type { V1 } from './material.types.js';

export { SCHEMA_VERSION_V1 } from './read.js';
export type { ChoreoRuntime, Material, ParseWarning } from './runtime.js';

/**
 * 解析素材包（**导入路径** —— 含 ajv 整包校验）。
 *
 * ⚠️ **按 `pkg.schema_version` 分派**（`AGENTS.md` §3.4 规则 8）：v1 → `parseV1`；
 *   未识别版本 → 抛 `UnsupportedSchemaVersionError`（**不静默降级、不猜测、不「尽力渲染」**）。
 *
 * @param pkg 素材包的 `package.json` 内容（**未经信任**：先过版本分派，再过 ajv 整包校验，再过 12 条硬校验）
 * @param motion 运动数据（键 = 包内相对路径，如 `motion/center.bin`）
 * @returns 解析后的运行时素材包
 * @throws {UnsupportedSchemaVersionError} `schema_version` 未识别
 * @throws {SchemaValidationError} 不符合 `schema/material.schema.json`
 * @throws {HardCheckError} 违反 `实施方案.md` §3.2 的 12 条硬校验
 * @throws {TrackDataError} 轨道数据缺失或轨长不符
 */
export function parseMaterial(pkg: unknown, motion: Record<string, ArrayBuffer>): Material {
  const version = readSchemaVersion(pkg);
  if (version !== SCHEMA_VERSION_V1) throw new UnsupportedSchemaVersionError(version);
  return parseV1(pkg, motion);
}

/**
 * 解析 v1 素材包。
 *
 * ⚠️ 正常路径请用 {@link parseMaterial}（它负责版本分派）；本函数**只**在已知版本为 1 时调用，
 *   但仍会**复查**版本（防御性：直接调用它也不会绕过「未识别版本必须抛错」）。
 *
 * @param pkg 素材包的 `package.json` 内容
 * @param motion 运动数据（键 = 包内相对路径）
 * @returns 解析后的运行时素材包
 */
export function parseV1(pkg: unknown, motion: Record<string, ArrayBuffer>): Material {
  const version = readSchemaVersion(pkg);
  if (version !== SCHEMA_VERSION_V1) throw new UnsupportedSchemaVersionError(version);

  const warnings: ParseWarning[] = [];
  // ② 降级必须先于 ajv（见文件头的顺序说明）。
  const normalized = degradeDownbeats(pkg, warnings);
  const v1 = validateAgainstSchema(normalized);
  // ④ 12 条硬校验 + ⑤ 轨长校验 + 组装（**与读包路径共用同一份实现**，见 ./read.ts）。
  return finalizeMaterial(v1, motion, warnings);
}

/**
 * 序列化（往返等价）。
 *
 * ⚠️ **往返等价**：`parseMaterial(serializeMaterial(m).pkg, serializeMaterial(m).motion)`
 *   得到的包与 `m.pkg` **逐字段一致**（降级补上的 `downbeats` 也在内 —— 它是包的一部分）。
 *
 * @param m 运行时素材包
 * @returns 包内容 + 运动数据（**同一批 `ArrayBuffer`** → 轨道上的原地修改会被带出）
 */
export function serializeMaterial(m: Material): { pkg: unknown; motion: Record<string, ArrayBuffer> } {
  return { pkg: m.pkg, motion: { ...m.motion } };
}

/**
 * 把 ajv 的错误定位成**字段路径**。
 *
 * ⚠️ ajv 的 `required` 错误落在**父对象**上（`instancePath` = 父路径），
 *   真正缺的是 `params.missingProperty` → 这里把它拼进路径
 *   （否则「缺 `source`」只会显示成 `/`，定位不到具体字段）。
 */
function locateSchemaIssue(error: ErrorObject): string {
  const base = error.instancePath === '' ? '' : error.instancePath;
  if (error.keyword === 'required') {
    const missing = error.params['missingProperty'];
    if (typeof missing === 'string') return `${base}/${missing}`;
  }
  return base === '' ? '/' : base;
}

/**
 * ajv 整包校验（schema 表达得了的约束全在这一层）。
 *
 * ⚠️ 校验器住在**独立子路径** `./validate.js`（审计 X6：产品端 / player 不该拖进 ajv），
 *   且**惰性编译** —— 校验器实例是模块作用域的，编译是第一次校验时才发生。
 */
function validateAgainstSchema(pkg: unknown): V1 {
  if (validateMaterialSchema(pkg)) return pkg as V1;
  // ⚠️ ajv 的 `errors` 只在**最近一次**校验后有值 → 必须紧接着取（审计 X6 的惰性编译改动）。
  const issues = materialSchemaErrors().map((error) => ({
    path: locateSchemaIssue(error),
    message: error.message ?? '不符合 schema',
  }));
  throw new SchemaValidationError(issues);
}
