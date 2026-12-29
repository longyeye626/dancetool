/**
 * **批量写回 + 朝向登记**（纯逻辑单测 · 实施计划 **T24** · 审计 **BU2 / BU3**）。
 *
 * ⚠️ **判据分型**：
 * · 「请求体带登记 / 不带登记」= **许可型**；
 * · 「批量走**一个**请求」= **公式型**（成员数 → 请求里的成员数）；
 * · 「登记**随同一个请求**提交」= **拒绝型**（不许再单独 PATCH 一次）。
 *
 * ⚠️ **本仓无 jsdom**（且**不新增依赖**）→ 可测的那一半抽成**纯函数**
 * （`src/editor/motion-batch.ts`）+ **源码级**守卫。
 */
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import { ApiError } from '../src/api/client';
import {
  buildMotionBatchPayload,
  facingOverrideRecords,
} from '../src/editor/motion-batch';
import { describeMotionError } from '../src/editor/motion-error';

const HERE: string = dirname(fileURLToPath(import.meta.url));
const SRC: string = resolve(HERE, '..', 'src');

/** 运行时包的**最小**形状（只要 `annotations.facing_overrides` 那一块）。 */
const MATERIAL = {
  annotations: {
    facing_overrides: [
      { member_id: 'center', start: 0, end: 0.5, reason: 'manual_flip' },
      { member_id: 'solo', start: 1, end: 1.5, reason: 'manual_point' },
    ],
  },
} as unknown as Parameters<typeof facingOverrideRecords>[0];

describe('朝向登记的搬运（许可型 · 审计 F7 / BU3）', () => {
  it('**只搬运** core 登记口里的那份（前端不许自己拼）', () => {
    const records = facingOverrideRecords(MATERIAL);
    expect(records).toHaveLength(2);
    expect(records[0]).toEqual({
      member_id: 'center',
      start: 0,
      end: 0.5,
      reason: 'manual_flip',
    });
    expect(records[1]?.member_id).toBe('solo');
  });

  it('包里没有登记 → **空列表**（不是 `undefined`）', () => {
    const empty = { annotations: {} } as unknown as Parameters<
      typeof facingOverrideRecords
    >[0];
    expect(facingOverrideRecords(empty)).toEqual([]);
  });
});

describe('批量请求体的构造（公式型 · 审计 BU2 / BU3）', () => {
  const binary = new Uint8Array([1, 2, 3, 4]).buffer;

  it('**成员数 → 请求里的成员数**（一个请求写 N 个成员）', () => {
    const payload = buildMotionBatchPayload(
      [
        { memberId: 'center', binary },
        { memberId: 'solo', binary },
      ],
      undefined,
    );
    expect(payload.members).toHaveLength(2);
    expect(payload.members.map((item) => item.member_id)).toEqual(['center', 'solo']);
  });

  it('**二进制是 base64**（JSON 请求体只能带文本）', () => {
    const payload = buildMotionBatchPayload([{ memberId: 'center', binary }], undefined);
    expect(payload.members[0]?.data_base64).toBe('AQIDBA==');
  });

  it('**带登记** → 请求体里有 `facing_overrides`（**随同一个请求**提交）', () => {
    const payload = buildMotionBatchPayload(
      [{ memberId: 'center', binary }],
      facingOverrideRecords(MATERIAL),
    );
    expect(payload.facing_overrides).toHaveLength(2);
  });

  it('**不带登记** → 请求体里**根本没有**这个键（后端不碰 package.json）', () => {
    const payload = buildMotionBatchPayload([{ memberId: 'center', binary }], undefined);
    expect('facing_overrides' in payload).toBe(false);
  });
});

describe('源码级守卫（拒绝型 · 审计 BU2 / BU3）', () => {
  const editorSource = readFileSync(resolve(SRC, 'editor', 'use-motion-editor.ts'), 'utf8');

  it('**批量翻转走批量端点**（不许逐个成员 PUT）', () => {
    expect(editorSource).toContain('putMaterialMotionBatch');
    expect(editorSource).not.toContain('putMaterialMotion(');
  });

  it('**登记随同一个请求提交**（不许再单独 PATCH 一次）', () => {
    expect(editorSource).toContain('facingOverrideRecords');
    expect(editorSource).not.toContain('patchMaterialAnnotations');
  });

  it('**失败要如实汇报**（不许静默：失败时重新读一遍素材再抛）', () => {
    expect(editorSource).toContain('restore');
  });
});

describe('失败文案（**如实汇报** · 拒绝型 · 审计 BU2）', () => {
  it('**后端的诊断正文原样转述**（「已回滚 · 没有任何成员被改动」必须在文案里）', () => {
    const detail =
      '运动数据写盘失败，**已回滚（没有任何成员被改动）**：替换失败（故障注入探针）';
    const text = describeMotionError(
      new ApiError(500, '/api/materials/x/motion', detail, 'motion_write_failed', detail),
    );
    expect(text).toContain('已回滚');
    expect(text).toContain('没有任何成员被改动');
    expect(text).toContain('HTTP 500');
  });

  it('**没有正文 → 用拒因码**（机器可读的那一份不许丢）', () => {
    const text = describeMotionError(
      new ApiError(400, '/api/materials/x/motion', '写回目标不在 motion/ 之内', 'motion_target_outside_motion_dir'),
    );
    expect(text).toContain('motion_target_outside_motion_dir');
    expect(text).toContain('HTTP 400');
  });

  it('**正文与拒因码都没有 → 兜底**（不许空文案）', () => {
    const text = describeMotionError(new ApiError(500, '/api/materials/x/motion', 'x', null));
    expect(text).toContain('未知原因');
    expect(text.length).toBeGreaterThan(0);
  });

  it('**不是接口错误 → 原样转述那条消息**', () => {
    expect(describeMotionError(new Error('素材还没加载出来'))).toBe('素材还没加载出来');
  });
});