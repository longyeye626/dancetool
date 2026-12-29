/**
 * **运动数据编辑**（实施计划 **T24** · 标注台）—— 工具端接线那一半。
 *
 * ⚠️ **共享层负责算、后端负责落盘**（本批的口径）：
 *   ① 共享层（`@material/material/tool`）算出一份**新的**轨数据（**纯函数**）；
 *   ② 后端 `PUT /api/materials/{id}/motion/{member_id}` **原子**落盘；
 *   ③ 朝向覆盖的**登记**走 `useEditorState.registerFacingOverride`（**core 的登记口**）
 *      → 那条链路顺带把 `annotations.facing_overrides` **PATCH** 回去。
 *
 * ⚠️ **登记与写回是两条路**（各司其职）：**不许**把二进制塞进 annotations 的请求体。
 *
 * ⚠️ **本文件不读时钟、不累加**（门禁 ⑬ 的「时钟 / 累加」两族）。
 */
import { useCallback, useState } from 'react';
import type { FacingOverrideReason, Material, Vec3 } from '@material/material/core/model';
import {
  FACING_SECTOR_ANGLES_RAD,
  flipFacingInTrack,
  overrideFacingPointInTrack,
  setJointPositionInTrack,
  setRootInTrack,
  swapLeftRightInTrack,
  type MotionEditInput,
} from '@material/material/tool';

import { ApiError, putMaterialMotion } from '../api/client';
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
   * **登记一段朝向覆盖**（走 `useEditorState` 的既有链路 → core 的登记口 + PATCH）。
   *
   * @param memberId 成员 id
   * @param startFrame 区间起始**全局帧号**（闭）
   * @param endFrame 区间结束**全局帧号**（开）
   * @param reason 覆盖原因
   */
  readonly registerFacingOverride: (
    memberId: string,
    startFrame: number,
    endFrame: number,
    reason: FacingOverrideReason,
  ) => void;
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
  const { material, materialId, registerFacingOverride, reload } = options;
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
   * 对某个成员做一次编辑并**落盘**。
   *
   * ⚠️ **顺序**：先算（共享层）→ 再 PUT（后端原子写）→ **成功后**才登记朝向覆盖
   *   → 写回失败时**不留**一条没落盘的覆盖记录。
   */
  const editMember = useCallback(
    async (
      memberId: string,
      mutate: (input: MotionEditInput) => { readonly values: Float32Array },
      after?: () => void,
    ): Promise<void> => {
      const current = material;
      if (current === null) return;
      const track = current.tracks.find((item) => item.memberId === memberId);
      if (track === undefined) throw new Error(`素材里没有成员 ${memberId}`);
      const values = trackValuesOf(current, track);
      const result = mutate({ track, values });
      await putMaterialMotion(materialId, memberId, toBinary(result.values));
      after?.();
      await reload();
    },
    [material, materialId, reload],
  );

  const swapLeftRight = useCallback(
    (memberId: string, range: FrameRange): void => {
      void run(async () => {
        await editMember(memberId, (input) =>
          swapLeftRightInTrack(input, range.start, range.end),
        );
      });
    },
    [run, editMember],
  );

  const flipFacing = useCallback(
    (memberIds: readonly string[], range: FrameRange): void => {
      void run(async () => {
        for (const memberId of memberIds) {
          await editMember(
            memberId,
            (input) => flipFacingInTrack(input, range.start, range.end),
            () =>
              registerFacingOverride(
                memberId,
                range.start,
                range.end,
                'manual_flip',
              ),
          );
        }
      });
    },
    [run, editMember, registerFacingOverride],
  );

  const overrideFacingPoint = useCallback(
    (memberId: string, range: FrameRange, sector: number): void => {
      void run(async () => {
        const angle = FACING_SECTOR_ANGLES_RAD[sector];
        if (angle === undefined) throw new RangeError(`8 点方位序号越界：${sector}`);
        await editMember(
          memberId,
          (input) => overrideFacingPointInTrack(input, range.start, range.end, angle),
          () =>
            registerFacingOverride(
              memberId,
              range.start,
              range.end,
              'manual_point',
            ),
        );
      });
    },
    [run, editMember, registerFacingOverride],
  );

  const moveJoint = useCallback(
    (memberId: string, frame: number, joint: number, position: Vec3): void => {
      void run(async () => {
        await editMember(memberId, (input) =>
          // ⚠️ **拖髋部 = 改走位**（平移该帧全部关节的水平分量 · 计划 §8.1）
          //   → 只改 `hips` 会渲染出「错的人」。
          joint === 0
            ? setRootInTrack(input, frame, position.x, position.z)
            : setJointPositionInTrack(input, frame, joint, position),
        );
      });
    },
    [run, editMember],
  );

  return { busy, error, swapLeftRight, flipFacing, overrideFacingPoint, moveJoint };
}
