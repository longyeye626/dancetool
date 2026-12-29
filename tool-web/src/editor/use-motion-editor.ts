/**
 * **运动数据编辑**（实施计划 **T24** · 标注台）—— 工具端接线那一半。
 *
 * ⚠️ **共享层负责算、后端负责落盘**（本批的口径）：
 *   ① 共享层（`@material/material/tool`）算出一份**新的**轨数据（**纯函数**）；
 *   ② 后端 `PUT /api/materials/{id}/motion`（**批量端点**）**原子**落盘；
 *   ③ 朝向覆盖的**登记**由 **core 的 `recordFacingOverride`** 在①里算好
 *      → **随同一个请求提交** → 后端**一起落盘**。
 *
 * ⚠️ **登记与写回是同一个请求**（审计 **BU3 · P3**）：以前是「先 PUT、再 PATCH」
 *   → 两条独立请求 → PUT 成功、登记失败 → **数据已改、登记未写**
 *   → 不变式 ⑧「按记录跳过」的覆盖率变低 → **假红**（而数据本身是对的）
 *   → 现在**合并成一个请求** → 数据与登记**不会**分叉。
 *
 * ⚠️ **批量翻转走批量端点**（审计 **BU2 · P3**）：以前是**逐个成员**串行 PUT
 *   → 第 k 个失败 → 前 k−1 个**已落盘** → 素材停在**半改状态**
 *   → 且**重做会重复登记** → 现在**一次请求写 N 个成员**：
 *   **要么全成、要么全不成** → 失败时**如实汇报**（后端正文写明「已全部回滚」）。
 *
 * ⚠️ **本文件不读时钟、不累加**（门禁 ⑬ 的「时钟 / 累加」两族）。
 */
import { useCallback, useState } from 'react';
import type { Material, Vec3 } from '@material/material/core/model';
import {
  FACING_SECTOR_ANGLES_RAD,
  flipFacingInTrack,
  overrideFacingPointInTrack,
  setJointPositionInTrack,
  setRootInTrack,
  swapLeftRightInTrack,
  type MotionEditInput,
} from '@material/material/tool';

import { ApiError, putMaterialMotionBatch } from '../api/client';
import { buildMotionBatchPayload, facingOverrideRecords } from './motion-batch';
import { toBinary, trackValuesOf, type FrameRange } from './motion-edit';

/**
 * 运动数据编辑的对外接口。
 */
export interface MotionEditorApi {
  /** 正在落盘。 */
  readonly busy: boolean;
  /** 最近一次落盘的错误（**没有就 null**）。 */
  readonly error: string | null;
  /** **左右对调**（交换 `l_`/`r_` 槽位 + `facing += π`）。 */
  readonly swapLeftRight: (memberId: string, range: FrameRange) => void;
  /** **批量翻转**（区间内 `facing += π`）—— **一次可作用于多个成员**。 */
  readonly flipFacing: (memberIds: readonly string[], range: FrameRange) => void;
  /** **8 点离散方位覆盖**（区间内 `facing` = 目标扇区中心）。 */
  readonly overrideFacingPoint: (memberId: string, range: FrameRange, sector: number) => void;
  /** **关节位置修正**（只改目标帧的目标关节；**髋部走位**另走 `setRoot`）。 */
  readonly moveJoint: (memberId: string, frame: number, joint: number, position: Vec3) => void;
}

/**
 * 运动数据编辑的入参。
 */
export interface MotionEditorOptions {
  /** 运行时素材包（**没加载出来时是 null**）。 */
  readonly material: Material | null;
  /** 素材 id（**落盘用**）。 */
  readonly materialId: string;
  /**
   * **把运行时的朝向登记口复位成草稿里的那份**。
   *
   * ⚠️ **为什么需要**：core 的登记口 = 包内 `annotations.facing_overrides` 的
   *   **同一个数组对象** → 批量写回要**自己算**登记内容随请求提交
   *   → 算之前必须让登记口与草稿**一致**（否则提交的是**上一轮**的登记）。
   *
   * @returns 无
   */
  readonly syncFacingOverridePort: () => void;
  /** 落盘成功后**重新读一遍素材**（运行时的那块缓冲是旧的 → 人偶要看到新数据）。 */
  readonly reload: () => Promise<void>;
}

/**
 * 把异常变成一句话（给界面看）。
 *
 * @param cause 异常
 * @returns 文案
 */
function describeMotionError(cause: unknown): string {
  if (cause instanceof ApiError) {
    return (
      '运动数据写回失败（HTTP ' +
      cause.status +
      '）：' +
      (cause.serverDetail ?? cause.reason ?? '未知原因')
    );
  }
  return cause instanceof Error ? cause.message : String(cause);
}

/**
 * 建（并维护）运动数据编辑的操作入口。
 *
 * @param options 入参
 * @returns 编辑操作
 */
export function useMotionEditor(options: MotionEditorOptions): MotionEditorApi {
  const { material, materialId, syncFacingOverridePort, reload } = options;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = useCallback(async (task: () => Promise<void>): Promise<void> => {
    setBusy(true);
    setError(null);
    try {
      await task();
    } catch (cause) {
      setError(describeMotionError(cause));
    } finally {
      setBusy(false);
    }
  }, []);

  /**
   * 失败时**把运行时素材读回一遍**（登记口复位）→ 再把原始错误抛出去。
   *
   * ⚠️ **为什么**：算的时候 core 已经往运行时的登记数组里写了记录
   *   → 请求失败 → 运行时比服务端**多**一条登记 → 下一次提交就会**带上幻影登记**
   *   → 重新读一遍 → 运行时与服务端**一致**。
   *
   * @param cause 原始错误
   * @returns 永远抛出
   */
  const restore = useCallback(
    async (cause: unknown): Promise<never> => {
      try {
        await reload();
      } catch (reloadCause) {
        throw new Error(
          `${describeMotionError(cause)}（另外，重新读取素材也失败了：${describeMotionError(
            reloadCause,
          )}）`,
        );
      }
      throw cause;
    },
    [reload],
  );

  /**
   * 算出一个成员的**新轨数据**（共享层 · 纯函数）。
   *
   * @param memberId 成员 id
   * @param mutate 编辑动作
   * @returns 新轨数据（**自己的** `ArrayBuffer`）
   */
  const computeMember = useCallback(
    (memberId: string, mutate: (input: MotionEditInput) => { readonly values: Float32Array }): ArrayBuffer => {
      const current = material;
      if (current === null) throw new Error('素材还没加载出来');
      const track = current.tracks.find((item) => item.memberId === memberId);
      if (track === undefined) throw new Error(`素材里没有成员 ${memberId}`);
      const values = trackValuesOf(current, track);
      const result = mutate({ track, values });
      return toBinary(result.values);
    },
    [material],
  );

  /**
   * 一次**批量写回**（**登记与写回同一个请求** · 审计 **BU2 / BU3**）。
   *
   * @param members 要写的成员（**成员 id + 新轨数据**）
   * @param withRegistration 这次**带不带**朝向登记
   * @returns 无
   */
  const writeBatch = useCallback(
    async (
      members: readonly { readonly memberId: string; readonly binary: ArrayBuffer }[],
      withRegistration: boolean,
    ): Promise<void> => {
      const current = material;
      if (current === null) throw new Error('素材还没加载出来');
      const registration = withRegistration ? facingOverrideRecords(current) : undefined;
      const payload = buildMotionBatchPayload(members, registration);
      await putMaterialMotionBatch(materialId, payload.members, payload.facing_overrides);
      await reload();
    },
    [material, materialId, reload],
  );

  const swapLeftRight = useCallback(
    (memberId: string, range: FrameRange): void => {
      void run(async () => {
        try {
          const binary = computeMember(memberId, (input) =>
            swapLeftRightInTrack(input, range.start, range.end),
          );
          // ⚠️ **左右对调不登记**（core 的口径 · 审计 G3：交换后朝向自洽 → 登记
          //   只会让断言白白跳过一个**本该被检查**的区间）→ 这次**不带登记**。
          await writeBatch([{ memberId, binary }], false);
        } catch (cause) {
          await restore(cause);
        }
      });
    },
    [run, computeMember, writeBatch, restore],
  );

  const flipFacing = useCallback(
    (memberIds: readonly string[], range: FrameRange): void => {
      void run(async () => {
        try {
          // ⚠️ **登记口先复位成草稿里的那份** → core 的登记口与草稿**永远是同一份**。
          syncFacingOverridePort();
          // ⚠️ **一次请求写 N 个成员**（审计 BU2）：中途失败 → **一个都没改**。
          const members = memberIds.map((memberId) => ({
            memberId,
            binary: computeMember(memberId, (input) =>
              flipFacingInTrack(input, range.start, range.end),
            ),
          }));
          // ⚠️ **登记随同一个请求提交**（core 算好的 · 审计 BU3）。
          await writeBatch(members, true);
        } catch (cause) {
          await restore(cause);
        }
      });
    },
    [run, computeMember, writeBatch, syncFacingOverridePort, restore],
  );

  const overrideFacingPoint = useCallback(
    (memberId: string, range: FrameRange, sector: number): void => {
      void run(async () => {
        try {
          const angle = FACING_SECTOR_ANGLES_RAD[sector];
          if (angle === undefined) throw new RangeError(`8 点方位序号越界：${sector}`);
          syncFacingOverridePort();
          const binary = computeMember(memberId, (input) =>
            overrideFacingPointInTrack(input, range.start, range.end, angle),
          );
          await writeBatch([{ memberId, binary }], true);
        } catch (cause) {
          await restore(cause);
        }
      });
    },
    [run, computeMember, writeBatch, syncFacingOverridePort, restore],
  );

  const moveJoint = useCallback(
    (memberId: string, frame: number, joint: number, position: Vec3): void => {
      void run(async () => {
        try {
          const binary = computeMember(memberId, (input) =>
            // ⚠️ **拖髋部 = 改走位**（平移该帧全部关节的水平分量 · 计划 §8.1）
            //   → 只改 `hips` 会渲染出「错的人」。
            joint === 0
              ? setRootInTrack(input, frame, position.x, position.z)
              : setJointPositionInTrack(input, frame, joint, position),
          );
          await writeBatch([{ memberId, binary }], false);
        } catch (cause) {
          await restore(cause);
        }
      });
    },
    [run, computeMember, writeBatch, restore],
  );

  return { busy, error, swapLeftRight, flipFacing, overrideFacingPoint, moveJoint };
}