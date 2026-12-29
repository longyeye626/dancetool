/**
 * **批量写回的请求体构造**（实施计划 **T24** · 审计 **BU2 / BU3**）—— **纯函数**那一半。
 *
 * ⚠️ **为什么单独一个模块**：编辑动作（React hook）**不好单测**（本仓**无 jsdom**
 *   且**不新增依赖**）→ 可测的那一半必须抽成**纯函数**（与计划 §7.4 的口径一致）。
 *
 * ⚠️ **登记由 core 算好**（审计 **BU3 · P3**）：本模块**只搬运**core 登记口里的
 *   那份记录 → **前端不许自己拼登记**（登记职责在 core · 审计 **F7**）。
 *
 * ⚠️ **本文件不读时钟、不累加**（门禁 ⑬ 的「时钟 / 累加」两族）。
 */
import type { Material } from '@material/material/core/model';

import { base64FromBytes } from '../app/importForm';
import type { FacingOverrideRecord, MaterialMotionMember } from '../api/client';

/**
 * 取运行时包里的**朝向覆盖登记**（**core 登记口里的那份**）。
 *
 * ⚠️ **前端不许自己拼登记**（审计 **F7**）→ 这里**只搬运**。
 *
 * @param material 运行时素材包
 * @returns 登记列表（**完整**的那份 · 后端**整块替换** → 重做**不会重复登记**）
 */
export function facingOverrideRecords(material: Material): FacingOverrideRecord[] {
  const records = material.annotations?.facing_overrides ?? [];
  return records.map((record) => ({
    member_id: record.member_id,
    start: record.start,
    end: record.end,
    reason: record.reason,
  }));
}

/**
 * 构造**批量写回**的请求体（**成员 + 可选的登记**）。
 *
 * ⚠️ **登记是「完整的那份」**（审计 **BU2 / BU3**）：后端**整块替换**
 * → 重做同一次写回**不会重复登记**（替换 ≠ 追加）。
 *
 * ⚠️ **不给登记时**请求体里**根本没有** `facing_overrides` 这个键
 * → 后端**不碰** `package.json`（只改二进制）。
 *
 * @param members 要写的成员（成员 id + 新轨数据）
 * @param records 新的完整登记（`undefined` = 这次不登记）
 * @returns 请求体
 */
export function buildMotionBatchPayload(
  members: readonly { readonly memberId: string; readonly binary: ArrayBuffer }[],
  records: readonly FacingOverrideRecord[] | undefined,
): {
  readonly members: MaterialMotionMember[];
  readonly facing_overrides?: FacingOverrideRecord[];
} {
  const payload = {
    members: members.map((member) => ({
      member_id: member.memberId,
      data_base64: base64FromBytes(new Uint8Array(member.binary)),
    })),
  };
  return records === undefined ? payload : { ...payload, facing_overrides: [...records] };
}