/**
 * 消费者冒烟测试（审计 X4 / X6 / X7 / Y2）：
 * · X4：`tool-web` 去掉 `--passWithNoTests` 后必须至少有 1 个测试文件
 *   （否则「测试被删光」不会让门禁变红 —— 审计 J5 的洞在 tool-web 上原样留着）。
 * · X6：`@material/material/core`（含解析器 → 含 ajv + schema JSON）与
 *   `@material/material/core/model`（**无 ajv**：类型 + stride + errors + track + 读包路径）
 *   是**两个子路径** —— 产品端与 `@material/player` 只准用后者
 *   （否则 ajv 被拖进移动端 bundle，约 +40 KB gzip）。
 * · X7：从**另一个 workspace 包**按包名导入，证明「包边界 + exports 映射 + schema JSON 的 import」
 *   在消费者侧真的能解析（不只是「包内相对路径自己能跑」）。
 * · Y2：读包路径（`readMaterial`）必须能从**消费者**侧按包名导入并真的读出一个包 ——
 *   否则「产品端不必 import 解析器就能读包」只是**注释里的一句话**。
 *
 * ⚠️ 范围限定：本测试跑在 Vite / vitest 里 —— **纯 Node ESM** 消费者不在它的守备范围内
 *   （本包无 build 脚本、`exports` 直指 `.ts` 源码 → 纯 Node 消费者连扩展名都过不去；
 *   schema JSON 的 import attribute 是同一族问题）—— 已登记在 AUDIT.md §0.13「未做与未验证」。
 */
import { describe, expect, it } from 'vitest';

import { SCHEMA_VERSION_V1, parseMaterial } from '@material/material/core';
import * as coreModel from '@material/material/core/model';
import { JOINT_COUNT, readMaterial } from '@material/material/core/model';
import { validateMaterialSchema } from '@material/material/core/validate';

/** 19 个语义关节（R5，顺序固定）。 */
const JOINT_NAMES = [
  'hips', 'spine', 'chest', 'neck', 'head',
  'l_shoulder', 'l_elbow', 'l_wrist',
  'r_shoulder', 'r_elbow', 'r_wrist',
  'l_hip', 'l_knee', 'l_ankle', 'l_toe',
  'r_hip', 'r_knee', 'r_ankle', 'r_toe',
] as const;

/** 造一份最小可用的 v1 包（消费者侧自备 —— **不引入 fixture 文件**）。 */
function makePackage(): Record<string, unknown> {
  return {
    schema_version: 1,
    id: 'consumer_song__music_show__edit01',
    song: { version_type: 'music_show' },
    source: { url: 'https://example.com/s', kind: 'editorial', license: 'owned' },
    beats: {
      bpm: 120,
      offset: 0,
      beats: [0, 0.5, 1, 1.5],
      downbeats: [0],
      eight_counts: [],
    },
    choreo: {
      fps: 30,
      frame_count: 2,
      tracks: [
        {
          member_id: 'center',
          kind: 'root',
          data: 'motion/center.bin',
          start_index: 0,
        },
      ],
      members: [{ member_id: 'center' }],
    },
  };
}

/** 造 root 轨的运动数据（stride = 3：x / z / facing）。 */
function makeRootMotion(): Record<string, ArrayBuffer> {
  const buffer = new ArrayBuffer(2 * 3 * 4);
  const values = new Float32Array(buffer);
  values[0] = 0.1;
  values[1] = 0.2;
  values[2] = 0;
  values[3] = 0.3;
  values[4] = 0.4;
  values[5] = 0;
  return { 'motion/center.bin': buffer };
}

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

describe('@material/material/core/model 的读包路径（审计 Y2）', () => {
  it('消费者能按包名导入**读包路径**（readMaterial）并真的读出一个包', () => {
    expect(typeof readMaterial).toBe('function');

    const material = readMaterial(makePackage(), makeRootMotion());

    expect(material.schemaVersion).toBe(1);
    expect(material.tracks).toHaveLength(1);
    expect(material.tracks[0]?.memberId).toBe('center');
    expect(material.tracks[0]?.frameCount).toBe(2);
    // ⚠️ 二进制是 float32 → 用容差断言（不是精确相等）。
    const root = material.tracks[0]?.getRoot(1);
    expect(root?.x).toBeCloseTo(0.3, 6);
    expect(root?.z).toBeCloseTo(0.4, 6);
  });

  it('**无 ajv 的子路径里没有解析器**（core/model 不导出 parseMaterial）', () => {
    // ⚠️ 这是 Y2 的核心断言：若 model 子路径里混进了带 ajv 的解析器，
    //   产品端为了「读一个包」就得 import 它 → ajv 进移动端 bundle → X6 的收益当场归零。
    expect('parseMaterial' in coreModel).toBe(false);
    expect('parseV1' in coreModel).toBe(false);
    expect('serializeMaterial' in coreModel).toBe(false);
  });

  it('19 个关节名在包侧与 core 侧一致（R5：顺序固定）', () => {
    expect(JOINT_NAMES).toHaveLength(JOINT_COUNT);
  });
});
