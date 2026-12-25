/**
 * **读包路径**（`@material/material/core/model` 的一部分）—— **不含 ajv**。
 *
 * ⚠️ **为什么要有这条路径**（审计 Y2）：产品端（移动优先）与 `@material/player`（共享渲染器）
 *   要**读一个包**（manifest + `.bin` → 轨道视图），但**不需要** ajv 整包校验 ——
 *   校验属于**导入 / 入库边界**（工具端把素材收进来时做一次），不属于**运行期读取路径**。
 *   → 若没有这条路径，player 只能 import `@material/material/core`（含解析器 → 含 ajv）
 *     → ajv（≈ +40 KB gzip）与 schema JSON 一起进移动端 bundle → **X6 的收益当场归零**。
 *
 * ⚠️ **本文件不得 import `ajv` / `ajv-formats` / schema JSON**
 *   —— 门禁 ⑭「共享层导入边界」静态核对（`scripts/check.mjs`）。
 *
 * ⚠️ **读包路径 ≠ 导入路径，两者只差「ajv 整包校验」这一步**：
 *   · 导入路径（工具端）：`parseMaterial` = 版本分派 → 降级 → **ajv 整包校验** → 12 条硬校验 → 轨长校验；
 *   · 读包路径（产品端 / player）：`readMaterial` = 版本分派 → 降级 → **（无 ajv）** → 12 条硬校验 → 轨长校验。
 *   降级 / 12 条硬校验 / 轨长校验 / 组装**共用本文件的同一份实现** → **不会分叉成两份真相源**。
 *
 * ⚠️ **读包路径仍然会抛错**（不是「什么都放行」）：
 *   · **未识别的 `schema_version`** → `UnsupportedSchemaVersionError`（`AGENTS.md` §3.4 规则 7 / 规则 8）；
 *   · **轨长不符**（`.bin` 的帧数 ≠ `frame_count − start_index`）→ `TrackDataError`（`AGENTS.md` §3.3）；
 *   · **12 条硬校验**不通过 → `HardCheckError`；
 *   · **包的基本形状不对**（读包路径要用的字段缺失 / 类型不对）→ `PackageShapeError`。
 *   唯一**不在**这条路径上的是 **ajv 整包校验**（枚举 / 格式 / 命名约定 / 额外字段 / 19 键全在 …）
 *   —— 那些由**导入边界**保证（包入库前已经过 ajv）。
 */
import {
  HardCheckError,
  PackageShapeError,
  TrackDataError,
  UnsupportedSchemaVersionError,
} from './errors.js';
import { FLOAT32_BYTES, strideOf } from './stride.js';
import { FullTrack, RootTrack } from './track.js';
import type { TrackContext, TrackView } from './track.js';
import type { Annotations, FacingOverride, Skeleton, V1 } from './material.types.js';
import type { Material, ParseWarning } from './runtime.js';

/** 本解析器认识的格式版本（`AGENTS.md` §3.4 规则 8：版本逻辑只在一处实现）。 */
export const SCHEMA_VERSION_V1 = 1;

/**
 * `annotations` + **必有**的覆盖记录登记口。
 *
 * ⚠️ 包的 `annotations` 整体可选（老素材可能没有），但 **core 维护登记口**（审计 F7）
 *   → 运行时的 `annotations` 必定带一个 `facing_overrides` 数组（空数组 = 本包无覆盖）。
 */
interface AnnotationsWithOverrides extends Annotations {
  facing_overrides: FacingOverride[];
}

/**
 * 读包路径：把**已入库**的素材包读成运行时对象（**无 ajv**）。
 *
 * ⚠️ **前提**：包已经过**导入边界**的校验（`parseMaterial` / ajv 整包校验）。
 *   本函数**不再**做 ajv 整包校验 —— 它做的是「**版本分派 + 12 条硬校验 + 轨长校验**」，
 *   这三样都**不依赖 ajv**，且**必须**在运行期执行（轨长错 = 数据损坏，不能等到渲染时才发现）。
 *
 * @param pkg 素材包的 `package.json` 内容（**未经信任**：先收窄基本形状）
 * @param motion 运动数据（键 = 包内相对路径，如 `motion/center.bin`）
 * @returns 运行时素材包（与 `parseMaterial` 的产物**同一个类型**）
 * @throws {UnsupportedSchemaVersionError} `schema_version` 未识别
 * @throws {PackageShapeError} 包的基本形状不对（读包路径用到的字段缺失 / 类型不对）
 * @throws {HardCheckError} 违反 `实施方案.md` §3.2 的 12 条硬校验
 * @throws {TrackDataError} 轨道数据缺失或轨长不符
 */
export function readMaterial(pkg: unknown, motion: Record<string, ArrayBuffer>): Material {
  const version = readSchemaVersion(pkg);
  if (version !== SCHEMA_VERSION_V1) throw new UnsupportedSchemaVersionError(version);

  const warnings: ParseWarning[] = [];
  // ② 降级必须先于其余检查（与导入路径同一条规则、同一个实现）。
  const normalized = degradeDownbeats(pkg, warnings);
  const v1 = narrowV1(normalized);
  return finalizeMaterial(v1, motion, warnings);
}

/**
 * 组装运行时对象（导入路径与读包路径**共用**）。
 *
 * ⚠️ **只做组装** —— 12 条硬校验与轨长校验已经在 `finalizeMaterial` 之前跑过
 *   （导入路径：ajv → 12 条 → 轨长；读包路径：收窄 → 12 条 → 轨长）。
 *
 * @param v1 已通过检查的包
 * @param motion 运动数据
 * @param warnings 解析期警告
 * @returns 运行时素材包
 */
export function finalizeMaterial(
  v1: V1,
  motion: Record<string, ArrayBuffer>,
  warnings: ParseWarning[],
): Material {
  // ④ 12 条硬校验 → ⑤ 轨长校验 → 组装（顺序与导入路径一致，不可颠倒）。
  runHardChecks(v1, warnings);
  // core 维护覆盖记录（审计 F7）→ 登记口 = **包内 `annotations.facing_overrides` 的同一个数组对象**。
  const annotations = buildAnnotations(v1);
  const tracks = buildTracks(v1, motion, annotations.facing_overrides);
  const choreo = { ...v1.choreo, tracks };
  return {
    pkg: { ...v1, annotations },
    schemaVersion: v1.schema_version,
    id: v1.id,
    stageRotation: v1.stage_rotation ?? 0,
    song: v1.song,
    source: v1.source,
    beats: v1.beats,
    choreo,
    tracks,
    duration: v1.choreo.frame_count / v1.choreo.fps,
    warnings,
    motion: { ...motion },
    annotations,
    ...(v1.derived !== undefined ? { derived: v1.derived } : {}),
  };
}

/**
 * 建 `annotations` —— **覆盖记录的登记口**（core 维护，审计 F7）。
 *
 * ⚠️ **为什么总是建**：轨道视图需要一个**可写的登记口**，而登记口必须**就是包内
 *   `annotations.facing_overrides`**（否则登记的记录落不进包 → 包内**不可识别**）。
 *   → 本函数**复制**一份（原包不被就地改写），并把副本同时交给 `pkg` 与运行时对象
 *     （**同一个对象** → 运行时登记的记录立刻出现在包里）。
 *
 * @param v1 已收窄的包
 * @returns 带登记口的 `annotations`（`facing_overrides` 必定存在）
 */
function buildAnnotations(v1: V1): AnnotationsWithOverrides {
  const overrides: FacingOverride[] = [...(v1.annotations?.facing_overrides ?? [])];
  return { ...v1.annotations, facing_overrides: overrides };
}

/** 读包里的 `schema_version`（不是对象 → `undefined`）。 */
export function readSchemaVersion(pkg: unknown): unknown {
  if (typeof pkg !== 'object' || pkg === null) return undefined;
  return (pkg as { schema_version?: unknown }).schema_version;
}

/**
 * 硬校验 ② 的降级：`beats.downbeats` **字段缺失** → 按「`beats[]` 下标 % 4 == 0」推定强拍。
 *
 * ⚠️ 口径（`实施方案.md` §3.2 ② / 计划 §4.4 ②）：**降级而不是报错** —— 记 warning，不崩。
 * ⚠️ **「缺」≠「空」**（审计 X2 裁决 A）：只有**字段缺失**（`undefined`）才降级；
 *   `downbeats: []`（空数组）被 schema 的 `minItems: 1` 判非法 → **交给 ajv 拒收**
 *   （不静默改成合法 —— 否则**解析器比 schema 更宽容**，绕过「schema 是唯一真相源」）；
 *   形状不对（如 `downbeats: 5`）同样交给 ajv 拒收。
 */
export function degradeDownbeats(pkg: unknown, warnings: ParseWarning[]): unknown {
  if (typeof pkg !== 'object' || pkg === null) return pkg;
  const beats = (pkg as { beats?: unknown }).beats;
  if (typeof beats !== 'object' || beats === null) return pkg;
  const block = beats as { beats?: unknown; downbeats?: unknown };
  const downbeats = block.downbeats;
  // ⚠️ 只有「字段缺失」才降级：存在值（含空数组 `[]` 与形状不对的 5）一律原样交给 ajv。
  if (downbeats !== undefined) return pkg;
  const grid = block.beats;
  if (!Array.isArray(grid) || grid.length === 0) return pkg; // 无从推定 → 交给 ajv 拒收
  const derived = grid.filter((_, index) => index % 4 === 0);
  warnings.push({
    code: 'downbeats_degraded',
    message:
      'beats.downbeats 字段缺失 → 已按「beats[] 下标 % 4 == 0」推定强拍（降级，不是错误）。' +
      '⚠️ 落包应写「吸附到 beats[] 后的拍时间」（硬校验 ⑫）。',
  });
  return {
    ...(pkg as Record<string, unknown>),
    beats: { ...(block as Record<string, unknown>), downbeats: derived },
  };
}

/**
 * 12 条硬校验（`实施方案.md` §3.2 的清单，逐条一一对应）。
 *
 * ⚠️ 本清单**只管「schema 表达不了」的那部分** —— schema 表达得了的约束由 ajv 的整包校验兜住
 *   （审计 V3 的方案 A）→ 两层合起来才是完整的运行期校验。
 *   ⚠️ **读包路径没有 ajv 那一层** → 这里跑的 12 条是读包路径**唯一**的硬约束来源，
 *   所以它住在**共享实现**里（导入路径与读包路径**同一份代码** → 不会分叉）。
 *
 * 判据分型（审计 S2）：**拒绝型 8 条**（① ⑤ ⑥ ⑦ ⑧ ⑨ ⑩ ⑪）抛错；
 * **降级型 ②** 与 **警告型 ⑫** 记 warning；**许可型 ④**（`tracks` 可为空）不拦；
 * **公式型 ③**（`duration = frame_count ÷ fps`）没有独立反例（它的失败面由 ⑧ 覆盖）。
 */
export function runHardChecks(v1: V1, warnings: ParseWarning[]): void {
  const beats = v1.beats;
  const choreo = v1.choreo;
  const trackIds = new Set(choreo.tracks.map((track) => track.member_id));
  const overrides = v1.annotations?.facing_overrides ?? [];

  // ① skeleton.joint_parents：parent 必须存在于 joint_names，且下标必须小于自身（杜绝成环）。
  for (const [trackIndex, track] of choreo.tracks.entries()) {
    if (track.kind !== 'full' || track.skeleton === undefined) continue;
    const names = track.skeleton.joint_names;
    for (const [jointIndex, name] of names.entries()) {
      const parent = track.skeleton.joint_parents[name];
      if (parent === null || parent === undefined) continue;
      const parentIndex = names.indexOf(parent);
      const path = `choreo.tracks[${trackIndex}].skeleton.joint_parents.${name}`;
      if (parentIndex < 0) {
        throw new HardCheckError(
          '① joint_parents 合法性',
          path,
          `父关节 "${parent}" 不在 joint_names 里`,
        );
      }
      if (parentIndex >= jointIndex) {
        throw new HardCheckError(
          '① joint_parents 合法性',
          path,
          `父关节 "${parent}"（下标 ${parentIndex}）必须小于自身下标 ${jointIndex} —— 否则成环`,
        );
      }
    }
  }

  // ⑤ beats[] 必须**严格升序**（非严格升序即报错；审计 X5 裁决 A：重复拍时间也算非升序）。
  for (let index = 1; index < beats.beats.length; index += 1) {
    const previous = beats.beats[index - 1];
    const current = beats.beats[index];
    if (previous === undefined || current === undefined) continue;
    if (current <= previous) {
      const detail =
        current === previous
          ? `拍时间必须严格升序：重复拍时间 ${current} == 前一拍的 ${previous}`
          : `拍时间必须严格升序：${current} < 前一拍的 ${previous}`;
      throw new HardCheckError('⑤ beats[] 严格升序', `beats.beats[${index}]`, detail);
    }
  }

  // ⑥ eight_counts[]：beat_end ≥ beat_start。
  for (const [index, group] of beats.eight_counts.entries()) {
    if (group.beat_end < group.beat_start) {
      throw new HardCheckError(
        '⑥ eight_counts 拍序号闭区间',
        `beats.eight_counts[${index}]`,
        `beat_end（${group.beat_end}）必须 ≥ beat_start（${group.beat_start}）`,
      );
    }
  }

  // ⑦ annotations.facing_overrides[]：start ≤ end（秒）。
  for (const [index, override] of overrides.entries()) {
    if (override.start > override.end) {
      throw new HardCheckError(
        '⑦ facing_overrides 区间',
        `annotations.facing_overrides[${index}]`,
        `start（${override.start}s）必须 ≤ end（${override.end}s）`,
      );
    }
  }

  // ⑧ choreo.duration（若存在）必须 = choreo.frame_count ÷ choreo.fps（容差 ≤ 1 帧）。
  if (choreo.duration !== undefined) {
    const expected = choreo.frame_count / choreo.fps;
    const tolerance = 1 / choreo.fps;
    if (Math.abs(choreo.duration - expected) > tolerance + 1e-9) {
      throw new HardCheckError(
        '⑧ duration 与 frame_count ÷ fps 一致',
        'choreo.duration',
        `声明 ${choreo.duration}s，期望 ${expected}s（容差 ≤ 1 帧 = ${tolerance}s）`,
      );
    }
  }

  // ⑨ choreo.members[]：每个 member_id 必须对应某条 tracks[].member_id。
  for (const [index, member] of (choreo.members ?? []).entries()) {
    if (!trackIds.has(member.member_id)) {
      throw new HardCheckError(
        '⑨ members 对应轨道',
        `choreo.members[${index}].member_id`,
        `孤立成员 "${member.member_id}" —— 没有任何轨道的 member_id 与之对应`,
      );
    }
  }

  // ⑩ eight_counts[]：拍序号必须落在 beats[] 的下标范围内（拍序号 = beats[] 的下标）。
  const beatCount = beats.beats.length;
  for (const [index, group] of beats.eight_counts.entries()) {
    const outOfRange =
      group.beat_start < 0 ||
      group.beat_start >= beatCount ||
      group.beat_end < 0 ||
      group.beat_end >= beatCount;
    if (outOfRange) {
      throw new HardCheckError(
        '⑩ eight_counts 拍序号在 beats[] 范围内',
        `beats.eight_counts[${index}]`,
        `拍序号必须落在 0 ~ ${beatCount - 1}（拍序号 = beats[] 的下标），` +
          `实际 beat_start=${group.beat_start}、beat_end=${group.beat_end} —— 越界即数据损坏`,
      );
    }
  }

  // ⑪ annotations.facing_overrides[]：member_id 必须对应某条 tracks[].member_id。
  for (const [index, override] of overrides.entries()) {
    if (!trackIds.has(override.member_id)) {
      throw new HardCheckError(
        '⑪ facing_overrides 指向真实成员',
        `annotations.facing_overrides[${index}].member_id`,
        `覆盖记录指向成员 "${override.member_id}"，但没有任何轨道的 member_id 与之对应`,
      );
    }
  }

  // ⑫ beats.downbeats[] 的每一项应当是 beats[] 中的一项 —— **记 warning，不硬报错**。
  const beatSet = new Set(beats.beats);
  for (const [index, downbeat] of (beats.downbeats ?? []).entries()) {
    if (!beatSet.has(downbeat)) {
      warnings.push({
        code: 'downbeat_not_in_beats',
        message:
          `beats.downbeats[${index}] = ${downbeat}s 不在 beats[] 里 —— ` +
          '落包应写「吸附到 beats[] 后的拍时间」（写入侧的 sanity check，不检查素材质量）。',
      });
    }
  }
}

/**
 * 建轨道视图 + **轨长校验**。
 *
 * ⚠️ 轨长 = `choreo.frame_count − tracks[].start_index`（**不是成员序号，也不是 `.bin` 的长度**），
 * 且**必须等于 `.bin` 的实际帧数** —— 不一致 = **数据损坏 → 解析期即报错**
 * （不补帧、不做渲染期兜底；`AGENTS.md` §3.3）。
 * ⚠️ **这是轨长校验的唯一执行者**（导入路径与读包路径都调它）→ 不会变成两份真相源。
 */
export function buildTracks(
  v1: V1,
  motion: Record<string, ArrayBuffer>,
  facingOverrides: FacingOverride[],
): TrackView[] {
  const frameCount = v1.choreo.frame_count;
  const context: TrackContext = { fps: v1.choreo.fps, facingOverrides };
  const tracks: TrackView[] = [];
  for (const track of v1.choreo.tracks) {
    const startIndex = track.start_index ?? 0;
    const expectedFrames = frameCount - startIndex;
    if (expectedFrames < 0) {
      throw new TrackDataError(
        track.member_id,
        track.data,
        `start_index（${startIndex}）超过 frame_count（${frameCount}）→ 轨长为负`,
      );
    }
    const buffer = motion[track.data];
    if (buffer === undefined) {
      throw new TrackDataError(track.member_id, track.data, '缺少该轨的二进制数据');
    }
    const stride = strideOf(track.kind);
    const expectedBytes = expectedFrames * stride * FLOAT32_BYTES;
    if (buffer.byteLength !== expectedBytes) {
      const actualFrames = buffer.byteLength / (stride * FLOAT32_BYTES);
      throw new TrackDataError(
        track.member_id,
        track.data,
        `轨长不符：期望 ${expectedFrames} 帧（= frame_count ${frameCount} − start_index ${startIndex}）` +
          ` = ${expectedBytes} 字节，实际 ${buffer.byteLength} 字节（≈ ${actualFrames} 帧）—— ` +
          '数据损坏，解析期报错（不补帧、不兜底）',
      );
    }
    const values = new Float32Array(buffer);
    if (track.kind === 'full') {
      const skeleton: Skeleton | undefined = track.skeleton;
      if (skeleton === undefined) {
        throw new TrackDataError(track.member_id, track.data, 'full 轨缺少 skeleton（schema 已保证必填）');
      }
      tracks.push(
        new FullTrack(
          track.member_id,
          startIndex,
          expectedFrames,
          track.data,
          values,
          skeleton,
          context,
        ),
      );
    } else {
      tracks.push(
        new RootTrack(track.member_id, startIndex, expectedFrames, track.data, values, context),
      );
    }
  }
  return tracks;
}

/**
 * **运行期收窄**：把 `unknown` 收成 `V1` —— **不是第二份数据契约**。
 *
 * ⚠️ **只检查「读包路径真正用到的字段」的存在性与基本类型**；
 *   其余约束（枚举 / 格式 / 命名约定 / 额外字段 / 19 个 joint_roles 全在 …）
 *   由**导入边界**的 ajv 整包校验负责（`core/validate`）—— 读包路径**不做** schema 校验。
 *   → 这里**不是**把 schema 抄一遍（抄一遍就会分叉成两份真相源）。
 *
 * ⚠️ **为什么要收窄**：不收窄的话，一个形状不对的包会在读包路径里炸成
 *   `Cannot read properties of undefined` —— **指不到病根**（`AGENTS.md` §3.4 的「错误必须可定位」）。
 *
 * @param pkg 已降级的包
 * @returns 收窄后的包
 * @throws {PackageShapeError} 基本形状不对
 */
function narrowV1(pkg: unknown): V1 {
  const root = requireObject(pkg, '/');
  requireNumber(root['schema_version'], '/schema_version');
  requireString(root['id'], '/id');
  requireObject(root['song'], '/song');
  requireObject(root['source'], '/source');

  const beats = requireObject(root['beats'], '/beats');
  const beatGrid = requireNumberArray(beats['beats'], '/beats/beats');
  if (beatGrid.length === 0) {
    throw new PackageShapeError('/beats/beats', '拍网格不能为空（读包路径要用它推定强拍与时长）');
  }
  requireNumberArray(beats['downbeats'], '/beats/downbeats');
  requireArray(beats['eight_counts'], '/beats/eight_counts');

  const choreo = requireObject(root['choreo'], '/choreo');
  const fps = requireNumber(choreo['fps'], '/choreo/fps');
  if (fps <= 0) throw new PackageShapeError('/choreo/fps', `帧率必须为正数，实际 ${fps}`);
  const frameCount = requireNumber(choreo['frame_count'], '/choreo/frame_count');
  if (!Number.isInteger(frameCount) || frameCount < 0) {
    throw new PackageShapeError('/choreo/frame_count', `帧数必须是非负整数，实际 ${frameCount}`);
  }
  const tracks = requireArray(choreo['tracks'], '/choreo/tracks');
  for (const [index, rawTrack] of tracks.entries()) {
    const path = `/choreo/tracks[${index}]`;
    const track = requireObject(rawTrack, path);
    requireString(track['member_id'], `${path}/member_id`);
    const kind = track['kind'];
    if (kind !== 'full' && kind !== 'root') {
      throw new PackageShapeError(`${path}/kind`, `轨道类型必须是 "full" 或 "root"，实际 ${JSON.stringify(kind)}`);
    }
    requireString(track['data'], `${path}/data`);
    const startIndex = track['start_index'];
    if (startIndex !== undefined) {
      const value = requireNumber(startIndex, `${path}/start_index`);
      if (!Number.isInteger(value) || value < 0) {
        throw new PackageShapeError(`${path}/start_index`, `起始帧必须是非负整数，实际 ${value}`);
      }
    }
    if (kind === 'full') {
      const skeleton = requireObject(track['skeleton'], `${path}/skeleton`);
      const names = requireArray(skeleton['joint_names'], `${path}/skeleton/joint_names`);
      if (names.length !== 19) {
        throw new PackageShapeError(
          `${path}/skeleton/joint_names`,
          `关节名必须恰好 19 个（R5：19 个语义关节、顺序固定），实际 ${names.length}`,
        );
      }
      for (const [jointIndex, name] of names.entries()) {
        requireString(name, `${path}/skeleton/joint_names[${jointIndex}]`);
      }
    }
  }

  // ⚠️ 收窄到此为止 —— 其余字段（song / source 的内部字段、members / annotations / derived …）
  //   **不在**读包路径的取值范围内 → 不在这里重复 schema 的活（那是导入边界的职责）。
  return root as unknown as V1;
}

/** 必须是对象（否则抛 `PackageShapeError`）。 */
function requireObject(value: unknown, path: string): Record<string, unknown> {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    throw new PackageShapeError(path, `必须是对象，实际 ${describe(value)}`);
  }
  return value as Record<string, unknown>;
}

/** 必须是数组（否则抛 `PackageShapeError`）。 */
function requireArray(value: unknown, path: string): unknown[] {
  if (!Array.isArray(value)) {
    throw new PackageShapeError(path, `必须是数组，实际 ${describe(value)}`);
  }
  return value;
}

/** 必须是数字（否则抛 `PackageShapeError`）。 */
function requireNumber(value: unknown, path: string): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new PackageShapeError(path, `必须是数字，实际 ${describe(value)}`);
  }
  return value;
}

/** 必须是字符串（否则抛 `PackageShapeError`）。 */
function requireString(value: unknown, path: string): string {
  if (typeof value !== 'string') {
    throw new PackageShapeError(path, `必须是字符串，实际 ${describe(value)}`);
  }
  return value;
}

/** 必须是「数字数组」（否则抛 `PackageShapeError`）。 */
function requireNumberArray(value: unknown, path: string): number[] {
  const items = requireArray(value, path);
  for (const [index, item] of items.entries()) {
    if (typeof item !== 'number' || !Number.isFinite(item)) {
      throw new PackageShapeError(`${path}[${index}]`, `必须是数字，实际 ${describe(item)}`);
    }
  }
  return items as number[];
}

/** 值的简短描述（用于错误消息 —— 错误必须可定位）。 */
function describe(value: unknown): string {
  if (value === undefined) return 'undefined';
  if (value === null) return 'null';
  if (Array.isArray(value)) return `数组（长度 ${value.length}）`;
  if (typeof value === 'object') return '对象';
  return `${typeof value}（${JSON.stringify(value)}）`;
}
