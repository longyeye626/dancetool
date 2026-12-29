/**
 * **队形朝向的提交**（实施计划 **T25** · 审计 **BX1 · P2**）—— **纯逻辑**那一半。
 *
 * ⚠️ **为什么单独一个模块**：编辑动作（React hook / 组件）**不好单测**
 *   （本仓**无 jsdom** 且**不新增依赖**）→ 可测的那一半必须抽成**纯函数**。
 *
 * ⚠️ **登记与数据同一个请求**（审计 **BX1 · P2** · 与 **BU3** 同款口径）：
 *   此前队形朝向拖拽**只改 `.bin`、不碰 `package.json`** → 包内
 *   `annotations.facing_overrides` 与实际数据**分叉**
 *   → 不变式 ⑧「按记录跳过」**跳不掉**那些帧 → **假红**（数据本身是对的，登记是旧的）。
 *
 * ⚠️ **前端不许自己拼登记**（审计 **F7**）：登记由 **core 的登记口**
 *   （`recordFacingOverride` → 帧→秒的换算只发生在 core 的一处）算
 *   → 本模块只**调用**它 + **搬运**结果（与 `motion-batch.ts` 的 `facingOverrideRecords` 同款口径）。
 *
 * ⚠️ **登记要是「完整的那份」**（审计 **BU2 / BU3**）：后端**整块替换** → 重做不会重复登记。
 *
 * ⚠️ **本文件不读时钟、不累加**（门禁 ⑬ 的「时钟 / 累加」两族）。
 */
import type { Material } from '@material/material/core/model';
import { recordFormationFacingOverride } from '@material/material/tool';

import type { FacingOverrideRecord, FormationFacingPoint } from '../api/client';
import { facingOverrideRecords } from './motion-batch';

/**
 * **把一次队形朝向写回送出去**（**由宿主注入** → 本模块保持纯、可单测）。
 *
 * ⚠️ **第 4 个参数 = 新的完整登记**（不给 = 这次不登记）——
 *   队形朝向这一路**必须给**（审计 **BX1**）。
 */
export type FormationFacingSender = (
  materialId: string,
  memberId: string,
  facing: readonly FormationFacingPoint[],
  facingOverrides?: readonly FacingOverrideRecord[],
) => Promise<unknown>;

/** 一次队形朝向提交的入参。 */
export interface FormationFacingCommitInput {
  /** 运行时素材包（**登记口在它身上**）。 */
  readonly material: Material;
  /** 素材 id（**落盘用**）。 */
  readonly materialId: string;
  /** 成员 id。 */
  readonly memberId: string;
  /** 这次**实际写入**的逐帧朝向（**全局帧号**）。 */
  readonly frames: readonly FormationFacingPoint[];
}

/**
 * **提交一次队形朝向编辑**（**登记与数据同一个请求** · 审计 **BX1 · P2**）。
 *
 * ⚠️ **顺序不能颠倒**：① 先**登记**（写进 core 的登记口）→ ② 再**取出完整登记**
 *   → ③ 随**同一个请求**送出去 → 数据与登记**不会**分叉。
 *
 * ⚠️ **登记区间 = 实际写入的那些帧**（共享层那一份登记原语负责）→
 *   不多覆盖一帧（多覆盖 = 不变式 ⑧ 白白跳过一个**本该被检查**的帧 → **假绿**）。
 *
 * @param input 入参
 * @param send 送请求的函数（**宿主注入**）
 * @returns 无
 */
export async function commitFormationFacing(
  input: FormationFacingCommitInput,
  send: FormationFacingSender,
): Promise<void> {
  const track = input.material.tracks.find((item) => item.memberId === input.memberId);
  if (track === undefined) {
    throw new Error(`素材里没有成员 ${input.memberId}`);
  }
  // ⚠️ **登记走 core 的登记口**（共享层那一份原语）→ 前端**不许**自己拼。
  recordFormationFacingOverride(
    track,
    input.frames.map((frame) => frame.frame),
  );
  // ⚠️ **完整的那份登记**（core 登记口里的全部记录）→ 后端**整块替换**。
  const records = facingOverrideRecords(input.material);
  await send(input.materialId, input.memberId, input.frames, records);
}
