/**
 * 素材包解析器 —— `@material/core` 的入口。
 *
 * ⚠️ **执行顺序（不可颠倒）**：
 *   ① **版本分派**（`AGENTS.md` §3.4 规则 7 / 规则 8）：`schema_version` 未识别 → 抛 `UnsupportedSchemaVersionError`；
 *   ② **降级**（硬校验 ②：`beats.downbeats` **字段缺失** → 按 `beats[]` 下标 % 4 == 0 推定强拍 + 记 warning）；
 *   ③ **ajv 整包校验**（schema 表达得了的约束全在这一层，审计 V3 的方案 A；
 *      校验器在**独立子路径** `./validate.js`、**惰性编译**，审计 X6）；
 *   ④ **12 条硬校验**（`实施方案.md` §3.2 —— schema 表达不了的那部分）；
 *   ⑤ **轨长校验**（轨长必须 = `choreo.frame_count − tracks[].start_index`，且必须等于 `.bin` 的实际帧数）。
 *
 * ⚠️ **为什么 ② 必须排在 ③ 之前**：否则「缺 `downbeats`」的包会被 ajv 当场拒掉，
 * 硬校验 ② 的「**降级而不是报错**」口径就**永不触发**（两份清单都写明降级优先）。
 * ⚠️ 这是**唯一**一条排在 ajv 之前的处理，且它**只补 `beats.downbeats` 的「字段缺失」**；
 * 其余必填字段、以及 `downbeats: []`（空数组，schema 的 `minItems: 1` 判非法）与形状不对的
 * `downbeats`（如 `downbeats: 5`）一律由 ajv 拒收（审计 X2 裁决 A：**解析器不得比 schema 更宽容**）。
 *
 * ⚠️ **错误必须可定位**（计划 §4.4）：每个错误都带**字段路径**或**帧号**与期望值，不抛笼统的 `Invalid material`。
 */
import {
  HardCheckError,
  SchemaValidationError,
  TrackDataError,
  UnsupportedSchemaVersionError,
} from './errors.js';
import type { ErrorObject } from 'ajv';

import { materialSchemaErrors, validateMaterialSchema } from './validate.js';
import { FLOAT32_BYTES, strideOf } from './stride.js';
import { FullTrack, RootTrack } from './track.js';
import type { TrackView } from './track.js';
import type {
  Annotations,
  Beats,
  Choreo,
  Derived,
  Skeleton,
  Song,
  Source,
  V1,
} from './material.types.js';

/** 本解析器认识的格式版本（`AGENTS.md` §3.4 规则 8：版本逻辑只在一处实现）。 */
export const SCHEMA_VERSION_V1 = 1;

/** 解析期警告（**不是**错误：降级型 ② 与警告型 ⑫）。 */
export interface ParseWarning {
  /** 警告代号。 */
  readonly code: 'downbeats_degraded' | 'downbeat_not_in_beats';
  /** 人可读的说明（含字段路径）。 */
  readonly message: string;
}

/**
 * 运行时的编舞数据。
 *
 * ⚠️ 与包里的 `choreo` **只差一处**：`tracks` 是**运行时轨道视图**（`TrackView[]`），
 * 其余字段（`fps` / `frame_count` / `members` / `formation_events` …）**原样沿用包内字段**（snake_case）。
 */
export interface ChoreoRuntime extends Omit<Choreo, 'tracks'> {
  /** 成员轨道视图（顺序与包里的 `choreo.tracks` 一致）。 */
  readonly tracks: readonly TrackView[];
}

/**
 * 解析后的素材包（运行时对象）。
 *
 * ⚠️ **命名与字段**：`AGENTS.md` §6 的命名约定是「字段 `snake_case`」，包里的一切**原样保留**；
 * 只有本接口自己新增的**运行时派生量**用 camelCase（`schemaVersion` / `stageRotation` / `duration` /
 * `tracks` / `warnings` / `motion` / `pkg`）—— 其中 `schemaVersion` 与 `stageRotation` 是
 * `实施方案.md` §4.2 点名的两个字段。
 * ⚠️ **包的原貌在 `pkg` 里**（`serializeMaterial` 的输入）：运行时对象的 `choreo.tracks` 是**视图**，
 * 包里的 `choreo.tracks` 是**轨道描述** —— 两者是**同一批轨道的两种视角**，不是两份数据。
 */
export interface Material {
  /** 原始包（与 `package.json` 逐字段一致；`downbeats` 降级后的版本）。 */
  readonly pkg: V1;
  /** 格式版本号（= `pkg.schema_version`）。 */
  readonly schemaVersion: number;
  /** 素材 id。 */
  readonly id: string;
  /** 镜头相对舞台前方的方位角（**弧度**，缺省 0）。溯源用；渲染器不读（坐标已旋好）。 */
  readonly stageRotation: number;
  /** 歌曲信息。 */
  readonly song: Song;
  /** 权属记录。 */
  readonly source: Source;
  /** 节拍网格。 */
  readonly beats: Beats;
  /** 编舞数据（`tracks` 为运行时视图）。 */
  readonly choreo: ChoreoRuntime;
  /** 教学语义标注（可选：老素材可能没有）。 */
  readonly annotations?: Annotations;
  /** 派生产物（可选：分享物料可能还没生成）。 */
  readonly derived?: Derived;
  /** 成员轨道视图（**与 `choreo.tracks` 是同一份数组**）。 */
  readonly tracks: readonly TrackView[];
  /** 时长（**秒**）= `choreo.frame_count ÷ choreo.fps`（单源口径，硬校验 ③）。 */
  readonly duration: number;
  /** 解析期警告（降级型 ② 与警告型 ⑫）。 */
  readonly warnings: readonly ParseWarning[];
  /** 运动数据（包内相对路径 → 二进制）。 */
  readonly motion: Readonly<Record<string, ArrayBuffer>>;
}

/**
 * 解析素材包。
 *
 * ⚠️ **按 `pkg.schema_version` 分派**（`AGENTS.md` §3.4 规则 8）：v1 → `parseV1`；
 * 未识别版本 → 抛 `UnsupportedSchemaVersionError`（**不静默降级、不猜测、不「尽力渲染」**）。
 *
 * @param pkg 素材包的 `package.json` 内容（**未经信任**：先过版本分派，再过 ajv 整包校验，再过 12 条硬校验）
 * @param motion 运动数据（键 = 包内相对路径，如 `motion/center.bin`）
 * @returns 解析后的运行时素材包
 * @throws {UnsupportedSchemaVersionError} `schema_version` 未识别
 * @throws {SchemaValidationError} 不符合 `schema/material.schema.json`
 * @throws {HardCheckError} 违反 `实施方案.md` §3.2 的 12 条硬校验
 * @throws {TrackDataError} 轨道数据缺失或轨长不符
 */
export function parseMaterial(pkg: unknown, motion: Record<string, ArrayBuffer>): Material {
  const version = readSchemaVersion(pkg);
  if (version !== SCHEMA_VERSION_V1) throw new UnsupportedSchemaVersionError(version);
  return parseV1(pkg, motion);
}

/**
 * 解析 v1 素材包。
 *
 * ⚠️ 正常路径请用 {@link parseMaterial}（它负责版本分派）；本函数**只**在已知版本为 1 时调用，
 * 但仍会**复查**版本（防御性：直接调用它也不会绕过「未识别版本必须抛错」）。
 *
 * @param pkg 素材包的 `package.json` 内容
 * @param motion 运动数据（键 = 包内相对路径）
 * @returns 解析后的运行时素材包
 */
export function parseV1(pkg: unknown, motion: Record<string, ArrayBuffer>): Material {
  const version = readSchemaVersion(pkg);
  if (version !== SCHEMA_VERSION_V1) throw new UnsupportedSchemaVersionError(version);

  const warnings: ParseWarning[] = [];
  // ② 降级必须先于 ajv（见文件头的顺序说明）。
  const normalized = degradeDownbeats(pkg, warnings);
  const v1 = validateAgainstSchema(normalized);
  runHardChecks(v1, warnings);
  const tracks = buildTracks(v1, motion);

  const choreo: ChoreoRuntime = { ...v1.choreo, tracks };
  const material: Material = {
    pkg: v1,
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
    ...(v1.annotations !== undefined ? { annotations: v1.annotations } : {}),
    ...(v1.derived !== undefined ? { derived: v1.derived } : {}),
  };
  return material;
}

/**
 * 序列化（往返等价）。
 *
 * ⚠️ **往返等价**：`parseMaterial(serializeMaterial(m).pkg, serializeMaterial(m).motion)`
 * 得到的包与 `m.pkg` **逐字段一致**（降级补上的 `downbeats` 也在内 —— 它是包的一部分）。
 *
 * @param m 运行时素材包
 * @returns 包内容 + 运动数据（**同一批 `ArrayBuffer`** → 轨道上的原地修改会被带出）
 */
export function serializeMaterial(m: Material): { pkg: unknown; motion: Record<string, ArrayBuffer> } {
  return { pkg: m.pkg, motion: { ...m.motion } };
}

/** 读包里的 `schema_version`（不是对象 → `undefined`）。 */
function readSchemaVersion(pkg: unknown): unknown {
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
function degradeDownbeats(pkg: unknown, warnings: ParseWarning[]): unknown {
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
 * 把 ajv 的错误定位成**字段路径**。
 *
 * ⚠️ ajv 的 `required` 错误落在**父对象**上（`instancePath` = 父路径），
 * 真正缺的是 `params.missingProperty` → 这里把它拼进路径
 * （否则「缺 `source`」只会显示成 `/`，定位不到具体字段）。
 */
function locateSchemaIssue(error: ErrorObject): string {
  const base = error.instancePath === '' ? '' : error.instancePath;
  if (error.keyword === 'required') {
    const missing = error.params['missingProperty'];
    if (typeof missing === 'string') return `${base}/${missing}`;
  }
  return base === '' ? '/' : base;
}

/**
 * ajv 整包校验（schema 表达得了的约束全在这一层）。
 *
 * ⚠️ 校验器住在**独立子路径** `./validate.js`（审计 X6：产品端 / player 不该拖进 ajv），
 *   且**惰性编译** —— 校验器实例是模块作用域的，编译是第一次校验时才发生。
 */
function validateAgainstSchema(pkg: unknown): V1 {
  if (validateMaterialSchema(pkg)) return pkg as V1;
  // ⚠️ ajv 的 `errors` 只在**最近一次**校验后有值 → 必须紧接着取（审计 X6 的惰性编译改动）。
  const issues = materialSchemaErrors().map((error) => ({
    path: locateSchemaIssue(error),
    message: error.message ?? '不符合 schema',
  }));
  throw new SchemaValidationError(issues);
}

/**
 * 12 条硬校验（`实施方案.md` §3.2 的清单，逐条一一对应）。
 *
 * ⚠️ 本清单**只管「schema 表达不了」的那部分** —— schema 表达得了的约束由 ajv 的整包校验兜住
 * （审计 V3 的方案 A）→ 两层合起来才是完整的运行期校验。
 *
 * 判据分型（审计 S2）：**拒绝型 8 条**（① ⑤ ⑥ ⑦ ⑧ ⑨ ⑩ ⑪）抛错；
 * **降级型 ②** 与 **警告型 ⑫** 记 warning；**许可型 ④**（`tracks` 可为空）不拦；
 * **公式型 ③**（`duration = frame_count ÷ fps`）没有独立反例（它的失败面由 ⑧ 覆盖）。
 */
function runHardChecks(v1: V1, warnings: ParseWarning[]): void {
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
  for (const [index, downbeat] of beats.downbeats.entries()) {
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
 */
function buildTracks(v1: V1, motion: Record<string, ArrayBuffer>): TrackView[] {
  const frameCount = v1.choreo.frame_count;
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
        new FullTrack(track.member_id, startIndex, expectedFrames, track.data, values, skeleton),
      );
    } else {
      tracks.push(new RootTrack(track.member_id, startIndex, expectedFrames, track.data, values));
    }
  }
  return tracks;
}