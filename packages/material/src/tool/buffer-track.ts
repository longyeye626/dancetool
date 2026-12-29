/**
 * **缓冲支撑的轨道视图**（实施计划 **T24** · `@material/tool`）—— 让 core 的原语能作用在「一份拷贝」上。
 *
 * ⚠️ **为什么需要它**：core 的原语（`swapLeftRight` / `flipFacing` / `recordFacingOverride`）
 *   都作用在**轨道视图**上，而运行时的轨道视图**直接落在解析期那块 `ArrayBuffer` 上**
 *   → 调用即**原地改**。编辑台要的是「**算出一份新的**、再决定要不要落盘」
 *   → 必须有一份**拷贝支撑**的视图。
 *
 * ⚠️ **登记口仍然在 core 支撑的那条轨上**：本模块的 `recordFacingOverride`
 *   **转交**给 `core.recordFacingOverride(运行时轨道, …)` → 记录写进包内
 *   `annotations.facing_overrides`（**core 维护登记** · 审计 **F7**）→ 界面**不许**自己拼。
 *
 * ⚠️ **stride 一律从 core 取**（`core/stride.ts`）—— **不许**在本目录手抄 19 / 77 / 3。
 *
 * 红线（`AGENTS.md` §4）：本文件不读时钟、不发网络、不持久化。
 */
import {
  CONF_OFFSET,
  FACING_OFFSET,
  FULL_STRIDE,
  JOINT_COUNT,
  ROOT_FACING_OFFSET,
  ROOT_STRIDE,
  TrackAccessError,
  XYZ_STRIDE,
  flipFacing as flipFacingRange,
  getFacingDiscrete as getFacingDiscreteOf,
  recordFacingOverride as recordFacingOverrideOn,
  strideOf,
  swapLeftRight as swapLeftRightOn,
  type Facing8,
  type FacingOverrideReason,
  type FullTrackView,
  type RootPosition,
  type RootTrackView,
  type Skeleton,
  type TrackView,
  type TrackViewBase,
  type Vec3,
} from '@material/material/core/model';

/**
 * **缓冲支撑的轨道视图**的公共部分。
 *
 * ⚠️ **越界一律抛错**：`Float32Array` 的越界写是**静默 no-op**
 * → 不检查就会把「写不进去」伪装成「写成功了」（这类失败不报错，最难发现）。
 */
abstract class BufferTrackBase implements TrackViewBase {
  /** 成员 id（对应 `choreo.tracks[].member_id`）。 */
  readonly memberId: string;
  /** 该轨在全局帧序列中的起始帧（缺省 0）。 */
  readonly startIndex: number;
  /** 轨长（帧）。 */
  readonly frameCount: number;
  /** 包内相对路径（`.bin`）。 */
  readonly data: string;
  /** 轨数据（**拷贝** —— 改动落在这里，调用方给的那块缓冲一个字节都不动）。 */
  readonly values: Float32Array;
  /** 每帧 float 数（full = 77 / root = 3 · **从 core 取**）。 */
  protected readonly stride: number;
  /** 登记口（**core 支撑的运行时轨道**）—— 覆盖记录写进包内 `annotations.facing_overrides`。 */
  private readonly registry: TrackViewBase;

  /**
   * @param track 运行时轨道（**登记口**与元信息的来源）
   * @param values 轨数据的**拷贝**（改动落在这里）
   */
  constructor(track: TrackView, values: Float32Array) {
    this.memberId = track.memberId;
    this.startIndex = track.startIndex;
    this.frameCount = track.frameCount;
    this.data = track.data;
    this.values = values;
    this.stride = strideOf(track.kind);
    this.registry = track;
  }

  /** 全局帧号 → 轨内帧号（越界抛错）。 */
  protected localFrame(frame: number): number {
    const local = frame - this.startIndex;
    if (!Number.isInteger(frame) || !Number.isInteger(local) || local < 0 || local >= this.frameCount) {
      throw new TrackAccessError(
        `成员 ${this.memberId} 的帧号 ${frame} 越界 —— 该轨覆盖全局帧 ` +
          `[${this.startIndex}, ${this.startIndex + this.frameCount})`,
      );
    }
    return local;
  }

  /** 读一个 float（越界抛错，不返回 `undefined`）。 */
  protected at(index: number): number {
    const value = this.values[index];
    if (value === undefined) {
      throw new TrackAccessError(
        `成员 ${this.memberId} 读取越界（下标 ${index}，数据长度 ${this.values.length}）`,
      );
    }
    return value;
  }

  /** 写一个 float（越界抛错 —— `Float32Array` 的越界写是**静默 no-op**）。 */
  protected put(index: number, value: number): void {
    if (index < 0 || index >= this.values.length) {
      throw new TrackAccessError(
        `成员 ${this.memberId} 写入越界（下标 ${index}，数据长度 ${this.values.length}）`,
      );
    }
    this.values[index] = value;
  }

  abstract getFacing(frame: number): number;

  abstract setFacing(frame: number, angle: number): void;

  abstract getRoot(frame: number): RootPosition;

  abstract setRoot(frame: number, x: number, z: number): void;

  /**
   * 读该帧的 8 点方位（**复用 core 的 `getFacingDiscrete`**）。
   *
   * @param frame 全局帧号
   * @returns 8 点方位文案
   */
  getFacingDiscrete(frame: number): Facing8 {
    return getFacingDiscreteOf(this, frame);
  }

  /**
   * 区间内每帧 `facing += π`（**复用 core 的 `flipFacing`**）。
   *
   * @param startFrame 区间起始**全局帧号**（闭）
   * @param endFrame 区间结束**全局帧号**（开）
   */
  flipFacing(startFrame: number, endFrame: number): void {
    flipFacingRange(this, startFrame, endFrame);
  }

  /**
   * 登记一段覆盖区间（**转交给 core 支撑的运行时轨道** → 记录进包内 `annotations.facing_overrides`）。
   *
   * ⚠️ **为什么转交**：登记职责在 core（审计 **F7**）—— 界面 / 脚本**不许**自己往包里拼
   * `facing_overrides` → 绕过登记 → 不变式 ⑧ **必然假红**。
   *
   * @param startFrame 区间起始**全局帧号**（闭）
   * @param endFrame 区间结束**全局帧号**（开）
   * @param reason 覆盖原因（三值枚举）
   */
  recordFacingOverride(
    startFrame: number,
    endFrame: number,
    reason: FacingOverrideReason,
  ): void {
    recordFacingOverrideOn(this.registry, startFrame, endFrame, reason);
  }
}

/** 缓冲支撑的 **full 轨**视图（19 关节全身）。 */
export class BufferFullTrack extends BufferTrackBase implements FullTrackView {
  readonly kind = 'full';
  /** 关节数（恒为 19，R5）。 */
  readonly jointCount = JOINT_COUNT;
  /** 关节元信息（角色 / 父子关系）。 */
  readonly skeleton: Skeleton;

  /**
   * @param track 运行时 **full 轨**（**登记口**与骨架的来源）
   * @param values 轨数据的**拷贝**
   */
  constructor(track: FullTrackView, values: Float32Array) {
    super(track, values);
    this.skeleton = track.skeleton;
  }

  /**
   * 交换 `l_` / `r_` 关节的**槽位值**，并同步 `facing += π`（**复用 core 的 `swapLeftRight`**）。
   *
   * @param startFrame 区间起始**全局帧号**（闭）
   * @param endFrame 区间结束**全局帧号**（开）
   */
  swapLeftRight(startFrame: number, endFrame: number): void {
    swapLeftRightOn(this, startFrame, endFrame);
  }

  getPosition(frame: number, joint: number): Vec3 {
    const local = this.localFrame(frame);
    this.checkJoint(joint);
    const base = local * FULL_STRIDE + joint * XYZ_STRIDE;
    return { x: this.at(base), y: this.at(base + 1), z: this.at(base + 2) };
  }

  setPosition(frame: number, joint: number, v: Vec3): void {
    const local = this.localFrame(frame);
    this.checkJoint(joint);
    const base = local * FULL_STRIDE + joint * XYZ_STRIDE;
    this.put(base, v.x);
    this.put(base + 1, v.y);
    this.put(base + 2, v.z);
  }

  getConfidence(frame: number, joint: number): number {
    const local = this.localFrame(frame);
    this.checkJoint(joint);
    return this.at(local * FULL_STRIDE + CONF_OFFSET + joint);
  }

  setConfidence(frame: number, joint: number, v: number): void {
    const local = this.localFrame(frame);
    this.checkJoint(joint);
    this.put(local * FULL_STRIDE + CONF_OFFSET + joint, v);
  }

  getFacing(frame: number): number {
    const local = this.localFrame(frame);
    return this.at(local * FULL_STRIDE + FACING_OFFSET);
  }

  setFacing(frame: number, angle: number): void {
    const local = this.localFrame(frame);
    this.put(local * FULL_STRIDE + FACING_OFFSET, angle);
  }

  /** 走位 = `hips` 的水平投影（full 轨的 `hips` 是第 0 个关节）。 */
  getRoot(frame: number): RootPosition {
    const local = this.localFrame(frame);
    const base = local * FULL_STRIDE;
    return { x: this.at(base), z: this.at(base + 2) };
  }

  /**
   * 写走位 = **平移该帧全部关节的水平分量**（不是只改 `hips`）。
   *
   * ⚠️ 只改 `hips` 会让「身体还在老位置、只有髋部被搬过去」—— 渲染出来是**错的人**。
   * **Y 分量不变**（接地由 `hip_height(t)` 负责）。
   */
  setRoot(frame: number, x: number, z: number): void {
    const local = this.localFrame(frame);
    const base = local * FULL_STRIDE;
    const current = this.getRoot(frame);
    const dx = x - current.x;
    const dz = z - current.z;
    for (let joint = 0; joint < JOINT_COUNT; joint += 1) {
      const offset = base + joint * XYZ_STRIDE;
      this.put(offset, this.at(offset) + dx);
      this.put(offset + 2, this.at(offset + 2) + dz);
    }
  }

  /** 关节号校验（0 ~ 18）。 */
  private checkJoint(joint: number): void {
    if (!Number.isInteger(joint) || joint < 0 || joint >= JOINT_COUNT) {
      throw new TrackAccessError(`关节号 ${joint} 越界（合法范围 0 ~ ${JOINT_COUNT - 1}）`);
    }
  }
}

/** 缓冲支撑的 **root 轨**视图（只存走位与朝向）。 */
export class BufferRootTrack extends BufferTrackBase implements RootTrackView {
  readonly kind = 'root';

  /**
   * @param track 运行时 **root 轨**（**登记口**的来源）
   * @param values 轨数据的**拷贝**
   */
  constructor(track: RootTrackView, values: Float32Array) {
    super(track, values);
  }

  getFacing(frame: number): number {
    const local = this.localFrame(frame);
    return this.at(local * ROOT_STRIDE + ROOT_FACING_OFFSET);
  }

  setFacing(frame: number, angle: number): void {
    const local = this.localFrame(frame);
    this.put(local * ROOT_STRIDE + ROOT_FACING_OFFSET, angle);
  }

  getRoot(frame: number): RootPosition {
    const local = this.localFrame(frame);
    const base = local * ROOT_STRIDE;
    return { x: this.at(base), z: this.at(base + 1) };
  }

  /** root 轨的走位就是它自己存的 (x, z)（没有关节可平移）。 */
  setRoot(frame: number, x: number, z: number): void {
    const local = this.localFrame(frame);
    const base = local * ROOT_STRIDE;
    this.put(base, x);
    this.put(base + 1, z);
  }
}

/** 缓冲支撑的轨道视图（判别联合，用 `kind` 区分）。 */
export type BufferTrack = BufferFullTrack | BufferRootTrack;
