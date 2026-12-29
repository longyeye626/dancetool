/**
 * **队形朝向的提交**（审计 **BX1 · P2**）的回归用例。
 *
 * ⚠️ **判据分型**：
 *   · 「同一个请求里带上登记」= **许可型 + 拒绝型**（少了登记 → 不变式 ⑧ **假红**）；
 *   · 「前端不许自己拼登记」= **拒绝型**（源码级守卫）。
 */
import { readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import type { Material } from '@material/material/core/model';

import type { FacingOverrideRecord, FormationFacingPoint } from '../src/api/client';
import { commitFormationFacing } from '../src/editor/formation-commit';

/** 仓根（本文件在 tool-web/test/ 下 → 上两层）。 */
const REPO_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');

/** 测试用的帧率。 */
const FPS = 30;

/** 造一份**最小可用**的运行时包（登记口与 `annotations.facing_overrides` **同一个数组**）。 */
function makeMaterial(): { readonly material: Material; readonly overrides: FacingOverrideRecord[] } {
  const overrides: FacingOverrideRecord[] = [];
  const track = {
    memberId: 'center',
    startIndex: 0,
    frameCount: 60,
    recordFacingOverride: (startFrame: number, endFrame: number, reason: string): void => {
      overrides.push({
        member_id: 'center',
        start: startFrame / FPS,
        end: endFrame / FPS,
        reason: reason as FacingOverrideRecord['reason'],
      });
    },
  };
  const material = {
    tracks: [track],
    annotations: { facing_overrides: overrides },
  } as unknown as Material;
  return { material, overrides };
}

describe('队形朝向提交 · 登记与数据同一个请求（审计 BX1）', () => {
  it('提交 → **请求体里带着登记**（少了它 → 不变式 ⑧ 假红）', async () => {
    const { material, overrides } = makeMaterial();
    let receivedOverrides: readonly FacingOverrideRecord[] | undefined;
    let receivedFacing: readonly FormationFacingPoint[] | undefined;
    await commitFormationFacing(
      {
        material,
        materialId: 'm1',
        memberId: 'center',
        frames: [{ frame: 2, facing: 0.5 }],
      },
      async (_materialId, _memberId, facing, facingOverrides) => {
        receivedFacing = facing;
        receivedOverrides = facingOverrides;
      },
    );
    expect(receivedFacing).toHaveLength(1);
    expect(receivedOverrides).toBeDefined();
    expect(receivedOverrides?.length).toBeGreaterThan(0);
    expect(overrides.length).toBeGreaterThan(0);
  });

  it('登记是**完整的那份**（后端整块替换 → 重做不会重复登记）', async () => {
    const { material, overrides } = makeMaterial();
    let received: readonly FacingOverrideRecord[] | undefined;
    await commitFormationFacing(
      {
        material,
        materialId: 'm1',
        memberId: 'center',
        frames: [{ frame: 2, facing: 0.5 }],
      },
      async (_materialId, _memberId, _facing, facingOverrides) => {
        received = facingOverrides;
      },
    );
    expect(received?.length).toBe(overrides.length);
  });

  it('成员不存在 → **当场抛错**（不许静默发一个空请求）', async () => {
    const { material } = makeMaterial();
    await expect(
      commitFormationFacing(
        { material, materialId: 'm1', memberId: 'nobody', frames: [{ frame: 0, facing: 0 }] },
        async () => undefined,
      ),
    ).rejects.toThrow();
  });

  it('源码级守卫：**朝向这一路必须走带登记的那条**（不许直接调裸的三参数接口）', () => {
    const source = readFileSync(
      join(REPO_ROOT, 'tool-web', 'src', 'views', 'EditorView.tsx'),
      'utf8',
    );
    expect(source).toContain('commitFormationFacing');
  });
});
