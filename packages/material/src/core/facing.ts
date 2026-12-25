/**
 * 朝向原语 —— 8 点方位 + 覆盖记录 + 左右对调（**不含 ajv**）。
 *
 * ⚠️ **为什么住在无 ajv 的子路径**（审计 Y2 · 计划 §4.4 / 附录 B 的 T06 条目）：
 *   朝向原语必须能从 `@material/material/core/model` 拿到 ——
 *   否则 player / 产品端为了读 `facingIndex` 必须 import 带 ajv 的 `@material/material/core`
 *   → ajv（≈ +40 KB gzip）进移动端 bundle → X6 的收益当场归零。
 *   → 本文件**不得** import `ajv` / `ajv-formats` / schema JSON（门禁 ⑭ 静态核对）。
 *
 * ⚠️ **8 点方位是「舞者口径」**（`AGENTS.md` §3.1 的 R12 澄清）：
 *   1 正前 / 2 前右 / 3 右 / 4 后右 / 5 后 / 6 后左 / 7 左 / 8 前左
 *   —— **3 点 = 角色右手方向 / 7 点 = 角色左手方向**（右手系下 `+X` = 角色左手）。
 *   ⚠️ **不得**改成「观众视角」：观众视角与舞者口径**正好相反** → 8 点方位整体差 180° 且**不报错**。
 *
 * ⚠️ **函数式内核 + 薄方法**（为什么不是把逻辑直接写进类里）：
 *   · 本文件导出的是**自由函数**（第一个参数是轨道视图）→ 对**公开视图接口**编程，
 *     任何满足 `TrackViewBase` 的对象都能用（测试替身、将来的另一种轨道实现）；
 *   · 轨道视图上的同名方法（`track.flipFacing(...)`，`实施方案.md` §4.2 的 API 形状）是**薄委托**；
 *   · ⚠️ 还有一层**门禁上的**理由：门禁 ⑭ ③ 按**顶层导出名**核对「朝向原语有无 ajv 的家」
 *     → 只写在接口里的**方法名**，静态扫描**看不见**（`collectExportNames` 只认顶层声明）。
 *
 * 红线（`AGENTS.md` §4）：本文件不读时钟、不发网络、不持久化。
 */
import { TrackAccessError } from './errors.js';
import type { FacingOverride, Skeleton } from './material.types.js';
import type { FullTrackView, TrackViewBase } from './track.js';

/**
 * 8 点方位文案（**舞者口径**）。
 *
 * ⚠️ **下标 0 → 1 点**；下标 `i` → **i + 1 点**。
 * ⚠️ **不得**改成「观众视角」（那与舞者口径正好相反 → 8 点方位整体差 180° 且**不报错**）。
 */
export const FACING_8_LABELS = ['1点', '2点', '3点', '4点', '5点', '6点', '7点', '8点'] as const;

/**
 * 8 点方位文案的类型（由 {@link FACING_8_LABELS} **推导** —— 标签改了类型自动跟着改）。
 */
export type Facing8 = (typeof FACING_8_LABELS)[number];

/**
 * 覆盖原因（**三值**，与 `schema/material.schema.json` 的 `facing_override.reason` 枚举一致）。
 *
 * ⚠️ 类型**从生成物推导**（`FacingOverride['reason']`）→ schema 改了这里自动跟着改，
 *   不会与唯一真相源分叉。
 */
export type FacingOverrideReason = FacingOverride['reason'];

/**
 * 把朝向角（**弧度**）转成 8 点方位序号。**下标 0 → 1 点**。
 *
 * ⚠️ **唯一允许的实现 = 度域 + floor**（`实施方案.md` §4.2 的「计算域必须写死」）：
 *   · 弧度域里 `π/8` / `π/4` **不是二进制精确值** → naive `Math.round` 在扇区边界会
 *     **差一整个扇区**，而且**不报错**（`AGENTS.md` §9）；
 *   · 度域里 22.5 / 45 / 337.5 / 360 **全是可精确表示的二进制小数** → 8 个边界**全部命中**
 *     （实测 8/8，见 `packages/material/test/facing.test.ts`）。
 *
 * @param facing 朝向角（**弧度**，绕 Y 轴；0 = +Z，正值 = 俯视逆时针）
 * @returns 方位序号 0 ~ 7（0 → 1 点）
 */
export function facingIndex(facing: number): number {
  const deg = facing * 180 / Math.PI; // 度域（facing 是弧度 —— AGENTS.md §8）
  const tcw = ((-deg % 360) + 360) % 360; // 顺时针角，落在 [0, 360)
  return Math.floor((tcw + 22.5) / 45) % 8; // 半开区间 [下界, 上界) → 边界取顺时针后一个
}

/**
 * 把朝向角（**弧度**）转成 8 点方位文案。
 *
 * ⚠️ **唯一实现路径** = `FACING_8_LABELS[facingIndex(...)]`（审计 G5）——
 *   不许有第二条路径（两条路径会分叉 → 同一个角度在两个函数里给出不同点位，且**不报错**）。
 *
 * @param radians 朝向角（**弧度**）
 * @returns 8 点方位文案（`Facing8`）
 */
export function facingToPoints(radians: number): Facing8 {
  const index = facingIndex(radians);
  const label = FACING_8_LABELS[index];
  if (label === undefined) {
    // 不可达：`facingIndex` 的返回值恒在 0 ~ 7（末尾的 `% 8`）—— 这里只是让 TS 收窄。
    throw new RangeError(`8 点方位序号越界：${index}`);
  }
  return label;
}

/**
 * 把角度归一化到 **(-π, π]**。
 *
 * ⚠️ **半开区间的方向别搞反**：目标是 `(-π, π]` → **-π 要归到 +π**，+π 保持 +π。
 *
 * @param angle 角度（**弧度**）
 * @returns 归一化后的角度（**弧度**，落在 `(-π, π]`）
 */
export function normalizeFacing(angle: number): number {
  const twoPi = Math.PI * 2;
  let result = angle - twoPi * Math.floor((angle + Math.PI) / twoPi);
  if (result <= -Math.PI) result += twoPi;
  if (result > Math.PI) result -= twoPi;
  return result;
}

/**
 * 校验一个**全局帧**区间（半开 `[startFrame, endFrame)`）。
 *
 * ⚠️ **半开**（与包内 `facing_overrides[].end` 的语义一致）：
 *   覆盖的帧区间 = `[startFrame, endFrame)` → 落包成秒 = `[start / fps, end / fps)`
 *   → 落包后按秒还原回来的帧区间**一致**（按闭区间实现会**多跳一帧**）。
 *
 * @param track 目标轨道视图
 * @param startFrame 区间起始**全局帧号**（闭）
 * @param endFrame 区间结束**全局帧号**（开）
 * @throws {TrackAccessError} 区间越界 / 起点大于终点 / 帧号不是整数
 */
export function checkFacingFrameRange(
  track: TrackViewBase,
  startFrame: number,
  endFrame: number,
): void {
  const first = track.startIndex;
  const last = track.startIndex + track.frameCount; // 开区间上界
  if (!Number.isInteger(startFrame) || !Number.isInteger(endFrame)) {
    throw new TrackAccessError(
      `成员 ${track.memberId} 的区间端点必须是整数帧号（startFrame=${startFrame}、endFrame=${endFrame}）`,
    );
  }
  if (startFrame >= endFrame) {
    // ⚠️ **零长度区间也拒收**（审计 AA5）：`start == end` 的区间**什么都不覆盖**，
    //   却会在包里留下一条「一段被覆盖的区间」→ 语义被稀释，且**不报错**。
    throw new TrackAccessError(
      `成员 ${track.memberId} 的区间 [${startFrame}, ${endFrame}) 为空或倒置 —— ` +
        '区间必须至少覆盖 1 帧（零长度区间不登记）',
    );
  }
  if (startFrame < first || endFrame > last) {
    throw new TrackAccessError(
      `成员 ${track.memberId} 的区间 [${startFrame}, ${endFrame}) 越界 —— ` +
        `该轨覆盖全局帧 [${first}, ${last})`,
    );
  }
}

/**
 * 追加一条覆盖记录（**帧 → 秒的换算只在这一处发生** —— 计划 §4.4）。
 *
 * ⚠️ **为什么换算只在这一处**：帧→秒散落在多处 → 同一区间在两处算出**差一帧**的秒数，
 *   而按秒还原帧区间时会**多跳 / 少跳一帧** → 不变式断言的覆盖率悄悄变了，且**不报错**。
 *
 * @param records 目标数组（**包内 `annotations.facing_overrides` 的同一个对象**）
 * @param memberId 成员 id（**按成员**登记 —— `facing` 是逐成员逐帧的量）
 * @param startFrame 区间起始**帧号**（闭）
 * @param endFrame 区间结束**帧号**（开）
 * @param fps 帧率（`choreo.fps`）
 * @param reason 覆盖原因（三值枚举）
 */
export function appendFacingOverride(
  records: FacingOverride[],
  memberId: string,
  startFrame: number,
  endFrame: number,
  fps: number,
  reason: FacingOverrideReason,
): void {
  records.push({
    member_id: memberId,
    start: startFrame / fps,
    end: endFrame / fps,
    reason,
  });
}

/**
 * 读侧原语：把包内的**覆盖记录**（秒）换算成**帧区间**（半开 `[start, end)`）。
 *
 * ⚠️ **这是读侧的唯一实现**（审计 AB3）：写侧是 `appendFacingOverride`（帧 → 秒），
 *   读侧是本函数（秒 → 帧）—— **区间语义（半开）只在这里定义一次**。
 *   → 下游（player / 产品端）要「这一帧被覆盖了吗」时**必须**调它，
 *     否则会**再实现一遍**（按闭区间实现 → 多跳一帧 → 不变式 ⑧ 的覆盖率悄悄变低且**不报错**）。
 *
 * @param records 包内的覆盖记录（`annotations.facing_overrides`）
 * @param fps 帧率（`choreo.fps`）
 * @param memberId 成员 id（**按成员** —— `facing` 是逐成员逐帧的量）
 * @returns 该成员的覆盖帧区间列表（`start` 闭 / `end` 开，均为**全局帧号**）
 */
export function coveredFrameRanges(
  records: readonly FacingOverride[],
  fps: number,
  memberId: string,
): CoveredFrameRange[] {
  return records
    .filter((record) => record.member_id === memberId)
    .map((record) => ({
      start: Math.round(record.start * fps),
      end: Math.round(record.end * fps),
    }));
}

/**
 * 一段被覆盖的**帧区间**（半开 `[start, end)`，全局帧号）。
 */
export interface CoveredFrameRange {
  /** 区间起始**全局帧号**（闭）。 */
  readonly start: number;
  /** 区间结束**全局帧号**（**开** —— 帧 `end` **不在**区间内）。 */
  readonly end: number;
}

/**
 * 写入侧原语：把朝向角**吸附到所在扇区的中心**（再落盘 → float32）。
 *
 * ⚠️ **为什么必须吸附**（审计 AA1 · P2）：`facing` 落盘是 **float32**，
 *   而**扇区边界角**（±22.5° / ±67.5° / ±112.5° / ±157.5°）经 float32 量化后会
 *   **落到边界的另一侧** → 同一帧的 8 点标签**差一整个扇区（45°）**，且**全程不报错**
 *   （本轮实测：8 个边界里 **4 个**翻面）。
 *   → **写入侧必须先吸附到扇区中心**：扇区中心是 45° 的整数倍 → 量化误差离边界极远
 *     → 落盘后**仍在同一个扇区** ✓。
 * ⚠️ **公式与实现同源**：扇区归属只有 `facingIndex` 一条实现路径（审计 G5），
 *   本函数**只调它** → 不会出现「第二套扇区定义」。
 *
 * @param facing 朝向角（**弧度**，未吸附的原始值）
 * @returns 吸附到扇区中心后的朝向角（**弧度**；落盘时再量化到 float32）
 */
export function snapFacingToSectorCenter(facing: number): number {
  const index = facingIndex(facing);
  // 扇区 i 在顺时针域上覆盖 [i×45 − 22.5, i×45 + 22.5) → 中心 = i×45 → 回到朝向域（deg = −tcw）。
  const deg = -index * 45;
  return (deg * Math.PI) / 180;
}

/**
 * 读某帧的 8 点方位文案。
 *
 * @param track 轨道视图
 * @param frame 全局帧号
 * @returns 8 点方位文案（`Facing8`）
 */
export function getFacingDiscrete(track: TrackViewBase, frame: number): Facing8 {
  return facingToPoints(track.getFacing(frame));
}

/**
 * 区间内每帧 `facing += π`（归一化到 **(-π, π]**）；**关节坐标不动**。
 *
 * ⚠️ **自动登记一条覆盖记录**（`reason = manual_flip`）—— 登记职责在 core，不在 UI
 *   （审计 F7）：绕过登记 → 不变式 ⑧ **必然假红**（不是「可能」）。
 *
 * @param track 轨道视图
 * @param startFrame 区间起始**帧号**（闭）
 * @param endFrame 区间结束**帧号**（开）
 */
export function flipFacing(track: TrackViewBase, startFrame: number, endFrame: number): void {
  checkFacingFrameRange(track, startFrame, endFrame);
  for (let frame = startFrame; frame < endFrame; frame += 1) {
    track.setFacing(frame, normalizeFacing(track.getFacing(frame) + Math.PI));
  }
  track.recordFacingOverride(startFrame, endFrame, 'manual_flip');
}

/**
 * 登记一段「`facing` 被覆盖」的区间（写进 `annotations.facing_overrides`，**带 `member_id`**）。
 *
 * ⚠️ **与视图方法同名同义**：这里是**顶层入口**（门禁 ⑭ ③ 按顶层导出名核对朝向原语的
 *   无 ajv 归属）；实现落在轨道视图的方法上（core 内部持有登记口）。
 *
 * @param track 轨道视图
 * @param startFrame 区间起始**帧号**（闭）
 * @param endFrame 区间结束**帧号**（开）
 * @param reason 覆盖原因（三值枚举）
 */
export function recordFacingOverride(
  track: TrackViewBase,
  startFrame: number,
  endFrame: number,
  reason: FacingOverrideReason,
): void {
  track.recordFacingOverride(startFrame, endFrame, reason);
}

/**
 * 交换 `l_` / `r_` 关节的**槽位值**，并同步 `facing += π`。
 *
 * ⚠️ **不是「交换 + X 取反」**：对矢状面**对称**的人体，那几乎等于**什么都没做**
 *   （左手拿到镜像后的右手、右手拿到镜像后的左手 → 回到原位）。
 * ⚠️ **`facing` 必须同步 `+= π`**：任何交换 l_/r_ 的操作都会让肩向量
 *   `l_shoulder − r_shoulder` **取反** → `facing = cross(leftVec, up)` 必然差 π；
 *   不同步 → 朝向箭头与 8 点文案整个错半圈，且**不报错**。
 * ⚠️ **不登记覆盖记录**（审计 G3）：交换后肩向量取反、`facing` 同步 `+π` → 两者**仍然自洽**
 *   → 不变式 ⑧ 依然成立 → 登记反而会让断言白白跳过一个**本该被检查**的区间。
 *
 * @param track **full 轨**视图（root 轨没有关节 → 无从交换）
 * @param startFrame 区间起始**帧号**（闭）
 * @param endFrame 区间结束**帧号**（开）
 */
export function swapLeftRight(
  track: FullTrackView,
  startFrame: number,
  endFrame: number,
): void {
  checkFacingFrameRange(track, startFrame, endFrame);
  const pairs = leftRightJointPairs(track.skeleton);
  for (let frame = startFrame; frame < endFrame; frame += 1) {
    for (const [leftIndex, rightIndex] of pairs) {
      const leftPosition = track.getPosition(frame, leftIndex);
      const leftConfidence = track.getConfidence(frame, leftIndex);
      const rightPosition = track.getPosition(frame, rightIndex);
      const rightConfidence = track.getConfidence(frame, rightIndex);
      // ⚠️ 换的是**整个槽位**（坐标 + 置信度）：只换坐标会把「这一帧的检测质量」留在旧位置
      //   → 低置信度的检测被记到另一条肢体上（不报错，但会误导降级策略）。
      track.setPosition(frame, leftIndex, rightPosition);
      track.setConfidence(frame, leftIndex, rightConfidence);
      track.setPosition(frame, rightIndex, leftPosition);
      track.setConfidence(frame, rightIndex, leftConfidence);
    }
    track.setFacing(frame, normalizeFacing(track.getFacing(frame) + Math.PI));
  }
}

/**
 * 从骨架推出 `l_` ↔ `r_` 的关节下标对。
 *
 * ⚠️ **从关节名推**（不硬编码下标）：关节顺序是契约（R5），但「哪两个是一对」是**语义** ——
 *   从名字推 → 顺序变了也不会配错对。
 *
 * @param skeleton 骨架元信息
 * @returns `[左下标, 右下标]` 列表（没有对应 `r_` 关节的 `l_` 关节会被跳过）
 */
function leftRightJointPairs(skeleton: Skeleton): Array<[number, number]> {
  const names = skeleton.joint_names;
  const pairs: Array<[number, number]> = [];
  for (let index = 0; index < names.length; index += 1) {
    const name = names[index];
    if (name === undefined || !name.startsWith('l_')) continue;
    const rightName = `r_${name.slice(2)}`;
    const rightIndex = names.findIndex((candidate) => candidate === rightName);
    if (rightIndex < 0) continue; // 没有对应的 `r_` 关节 → 不配对
    pairs.push([index, rightIndex]);
  }
  return pairs;
}
