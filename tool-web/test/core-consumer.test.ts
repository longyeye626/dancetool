/**
 * 消费者冒烟测试（审计 X4 / X6 / X7）：
 * · X4：`tool-web` 去掉 `--passWithNoTests` 后必须至少有 1 个测试文件
 *   （否则「测试被删光」不会让门禁变红 —— 审计 J5 的洞在 tool-web 上原样留着）。
 * · X6：`@material/material/core`（含解析器 → 含 ajv + schema JSON）与
 *   `@material/material/core/model`（**无 ajv**：类型 + stride + errors + track）是**两个子路径** ——
 *   产品端与 `@material/player` 只准用后者（否则 ajv 被拖进移动端 bundle，约 +40 KB gzip）。
 * · X7：从**另一个 workspace 包**按包名导入，证明「包边界 + exports 映射 + schema JSON 的 import」
 *   在消费者侧真的能解析（不只是「包内相对路径自己能跑」）。
 *
 * ⚠️ 范围限定：本测试跑在 Vite / vitest 里 —— **纯 Node ESM** 消费者不在它的守备范围内
 *   （本包无 build 脚本、`exports` 直指 `.ts` 源码 → 纯 Node 消费者连扩展名都过不去；
 *   schema JSON 的 import attribute 是同一族问题）—— 已登记在 AUDIT.md §0.13「未做与未验证」。
 */
import { describe, expect, it } from 'vitest';

import { SCHEMA_VERSION_V1, parseMaterial } from '@material/material/core';
import * as coreModel from '@material/material/core/model';
import { JOINT_COUNT } from '@material/material/core/model';
import { validateMaterialSchema } from '@material/material/core/validate';

describe('@material/material/core 消费者解析（冒烟）', () => {
  it('按包名导入可解析（exports 映射 → src/core/index.ts）', () => {
    expect(SCHEMA_VERSION_V1).toBe(1);
    expect(typeof parseMaterial).toBe('function');
  });

  it('schema 校验层在**独立子路径**上可用（ajv + schema JSON 能被消费者加载）', () => {
    expect(validateMaterialSchema({})).toBe(false);
  });

  it('产品端用的 model 子路径可解析（无 ajv 的那部分）', () => {
    expect(JOINT_COUNT).toBe(19);
  });

  it('model 子路径**不暴露**校验器（无 ajv 的口径可观测）', () => {
    expect('validateMaterialSchema' in coreModel).toBe(false);
  });
});
