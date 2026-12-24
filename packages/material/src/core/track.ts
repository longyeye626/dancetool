/**
 * 轨道视图 —— `FullTrackView`（19 关节全身）与 `RootTrackView`（只存走位与朝向）。
 *
 * ⚠️ **判别联合**（审计 C9）：用 `kind` 区分 —— 只有 full 轨有 19 个关节；
 * root 轨只有走位与朝向。渲染器按 `kind` 分支，不得硬编码「所有轨都是 19 关节」。
 *
 * ⚠️ **帧号 = 全局帧号**（与 `choreo.frame_count`、时间轴同一坐标系）：
 * 轨内偏移 = `frame − startIndex`；该轨覆盖的全局帧区间是 `[startIndex, startIndex + frameCount)`。
 * 越界一律**抛错**（`TrackAccessError`），不静默夹取 —— 夹取会把「成员还没入场」伪装成「站在第 0 帧」。
 *
 * ⚠️ **坐标是右手系**（`AGENTS.md` §3.1）：`+X` = 角色**左手**方向 / `+Y` = 上 / `+Z` = 角色正前方。
 * 关节坐标是**世界坐标**（含走位），`hips` **不在原点**。
 */
import { TrackAccessError } from './errors.js';
import {
  CONF_OFFSET,
  FACING_OFFSET,
  FULL_STRIDE,
  JOINT_COUNT,
  ROOT_FACING_OFFSET,
  ROOT_STRIDE,
  XYZ_STRIDE,
} from './stride.js';
import type { Skeleton } from './material.types.js';

/** 三维坐标（米）。 */
export interface Vec3 {
  readonly x: number;
  readonly y: number;
  readonly z: number;
}

/** 走位：角色在地面（Y = 0）上的投影点，水平分量（米）。 */
export interface RootPosition {
  readonly x: number;
  readonly z: number;
}

/** 两种轨道视图的公共部分。 */
export interface TrackViewBase {
  /** 成员 id（对应 `choreo.tracks[].member_id`）。 */
  readonly memberId: string;
  /**
   * 该轨在全局帧序列中的起始帧（缺省 0）。
   *
   * ⚠️ **不是成员序号**（成员序号由 `choreo.members[]` 的顺序决定，与帧无关）。
   */
  readonly startIndex: number;
  /** 轨长（帧）= `choreo.frame_count − start_index`（**不是** `.bin` 的长度 —— 两者不等即数据损坏，解析期报错）。 */
  readonly frameCount: number;
  /** 包内相对路径（`.bin`）。 */
  readonly data: string;
  /** 读该帧的朝向角（**弧度**，权威标注量）。 */
  getFacing(frame: number): number;
  /** 写该帧的朝向角（**弧度**）。⚠️ 逐帧原语，**不自动登记**覆盖记录（T06 的 `recordFacingOverride` 才登记）。 */
  setFacing(frame: number, angle: number): void;
  /** 读该帧的走位（地面投影）。 */
  getRoot(frame: number): RootPosition;
  /** 写该帧的走位（地面投影）。 */
  setRoot(frame: number, x: number, z: number): void;
}

/** full 轨：19 关节全身（世界坐标，含走位与垂直起伏）。 */
export interface FullTrackView extends TrackViewBase {
  readonly kind: 'full';
  /** 关节数（恒为 19，R5）。 */
  readonly jointCount: number;
  /** 关节元信息（角色 / 父子关系）—— 降级策略依赖它，不得硬编码在渲染器里。 */
  readonly skeleton: Skeleton;
  /** 读某关节的世界坐标。 */
  getPosition(frame: number, joint: number): Vec3;
  /** 写某关节的世界坐标。 */
  setPosition(frame: number, joint: number, v: Vec3): void;
  /** 读某关节的置信度（0 ~ 1）。 */
  getConfidence(frame: number, joint: number): number;
  /** 写某关节的置信度（0 ~ 1）。 */
  setConfidence(frame: number, joint: number, v: number): void;
}

/** root 轨：只存走位与朝向（降采样成员）。 */
export interface RootTrackView extends TrackViewBase {
  readonly kind: 'root';
}

/** 轨道视图（判别联合，用 `kind` 区分）。 */
export type TrackView = FullTrackView | RootTrackView;

/**
 * 轨道视图的公共实现（缓冲区访问 + 越界保护）。
 *
 * ⚠️ **越界一律抛错**：写越界在 `Float32Array` 上是**静默 no-op** —— 不检查就会把
 * 「写不进去」伪装成「写成功了」（这类失败不报错，最难发现）。
 */
abstract class TrackBase implements TrackViewBase {
  readonly memberId: string;
  readonly startIndex: number;
  readonly frameCount: number;
  readonly data: string;
  /** 轨道数据（float32 视图，直接落在解析期校验过的那块 `ArrayBuffer` 上 → 原地修改会被序列化带出）。 */
  protected readonly values: Float32Array;

  constructor(
    memberId: string,
    startIndex: number,
    frameCount: number,
    data: string,
    values: Float32Array,
  ) {
    this.memberId = memberId;
    this.startIndex = startIndex;
    this.frameCount = frameCount;
    this.data = data;
    this.values = values;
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

  /** 关节号校验（0 ~ 18）。 */
  protected checkJoint(joint: number): void {
    if (!Number.isInteger(joint) || joint < 0 || joint >= JOINT_COUNT) {
      throw new TrackAccessError(`关节号 ${joint} 越界（合法范围 0 ~ ${JOINT_COUNT - 1}）`);
    }
  }
}

/** full 轨的运行时实现。 */
export class FullTrack extends TrackBase implements FullTrackView {
  readonly kind = 'full';
  readonly jointCount = JOINT_COUNT;
  readonly skeleton: Skeleton;

  constructor(
    memberId: string,
    startIndex: number,
    frameCount: number,
    data: string,
    values: Float32Array,
    skeleton: Skeleton,
  ) {
    super(memberId, startIndex, frameCount, data, values);
    this.skeleton = skeleton;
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
}

/** root 轨的运行时实现。 */
export class RootTrack extends TrackBase implements RootTrackView {
  readonly kind = 'root';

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