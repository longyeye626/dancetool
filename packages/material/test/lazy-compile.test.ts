/**
 * ajv 的**惰性编译**（审计 X6 / Y2 的第 ③ 条）—— 「**import ≠ 编译**」。
 *
 * ⚠️ **为什么要有这条测试**：ajv.compile 若在**模块作用域**执行 →
 *   每一个「从不校验任何包」的消费者（产品端 / player）也要白付一次编译的冷启动代价。
 *   → 计数器探针直接量这件事：**import 之后 compile 调用数必须仍是 0**。
 *
 * ⚠️ 本文件**单独成文件**：vitest 默认按文件隔离模块图 → 编译计数不会被别的测试文件污染。
 */
import { describe, expect, it } from 'vitest';

import Ajv2020 from 'ajv/dist/2020.js';

describe('ajv 惰性编译（AGENTS.md §7.3 · 移动端冷启动）', () => {
  it('import 校验层**不编译** schema；第一次真正校验才编译，之后复用', async () => {
    // ⚠️ 补丁必须是**方法**（`this` = Ajv **实例**）—— 用箭头函数会把 `this` 弄丢。
    const proto = Ajv2020.prototype as unknown as {
      compile: (this: unknown, ...args: unknown[]) => unknown;
    };
    const original = proto.compile;
    let compileCount = 0;
    proto.compile = function patched(this: unknown, ...args: unknown[]): unknown {
      compileCount += 1;
      return original.apply(this, args);
    };

    try {
      // ① import **不得**触发编译（编译在模块作用域 = 每个消费者都付钱）。
      const validate = await import('../src/core/validate');
      expect(compileCount).toBe(0);

      // ② 第一次**真正校验**才编译。
      expect(validate.validateMaterialSchema({})).toBe(false);
      expect(compileCount).toBe(1);

      // ③ 之后复用编译结果（不重复编译）。
      expect(validate.validateMaterialSchema({})).toBe(false);
      expect(compileCount).toBe(1);
    } finally {
      proto.compile = original;
    }
  });
});
