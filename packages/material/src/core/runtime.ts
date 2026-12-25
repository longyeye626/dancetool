/**
 * 运行时素材包对象（`Material`）与它的伴生类型 —— **不含 ajv**。
 *
 * ⚠️ **为什么单独一个文件**（审计 Y2）：运行时对象是**读包路径**（产品端 / player）
 *   与**导入路径**（工具端）的**同一个产物** → 它必须住在**无 ajv** 的模块里；
 *   否则产品端为了拿 `Material` 这个**类型**也得 import 带 ajv 的入口
 *   （ajv ≈ +40 KB gzip 进移动端 bundle，`AGENTS.md` §7.3「移动端体验 > 桌面端功能」）。
 *   → 本文件**不得** import `ajv` 或 schema JSON
 *     （门禁 ⑭「共享层导入边界」静态核对，见 `scripts/check.mjs`）。
 *
 * ⚠️ **命名**：包类型（`schema/material.schema.json` 的静态投影）与运行时对象**同名**
 *   —— 生成物把根类型命名为 `Material`（= `V1` 的别名）→ 本文件的运行时接口也叫 `Material`，
 *   **包类型用 `V1` 取**（两者是同一个类型）。
 *   `@material/material/core/model` 用**显式再导出**把 `Material` 指向**运行时对象**
 *   （显式导出优先于 `export *` —— 否则两处同名 → 编译期报歧义）。
 */
import type {
  Beats,
  Choreo,
  Derived,
  FacingOverride,
  Song,
  Source,
} from './material.types.js';
import type { TrackView } from './track.js';

/**
 * **读包路径保证的包形状**（`Material.pkg` 的类型）—— **不是 `V1`**（审计 Z1 · P2）。
 *
 * ⚠️ **为什么不是 `V1`**：`V1` 是「**已过 schema 整包校验**的包」的静态投影；
 *   读包路径（产品端 / player）**没有** ajv → 它只能保证「**自己会透传给下游的那些字段**」。
 *   → 把 `pkg` 声明成 `V1` = 「类型系统向所有下游承诺了一份运行期没有强制的东西」
 *     —— 那正是审计 Z1 的病根（32 个 schema-illegal 值里 30 个静默穿过）。
 * ⚠️ **本类型与 `V1` 的唯一差别** = `annotations` 的三块教学内容（`sections` / `point_part` /
 *   `cues`）在读包路径**不校验** → 标成 `unknown`（下游必须自己收窄）。
 *   → 正因为这一处，`ReadPackage` **不能**被当成 `V1` 用（TS 的结构化类型会拒绝）。
 * ⚠️ **保证的清单**（逐条兑现于 `core/read.ts` 的 `narrowV1`；登记在 `实施方案.md` §3.2
 *   与计划 §4.4）：见该函数的头部注释。
 */
export interface ReadPackage {
  /** 格式版本号（恒为 1 —— 未识别的版本在版本分派阶段就被拒）。 */
  readonly schema_version: 1;
  /** 素材 id（**已按 `song_slug__version_type__editNN` 校验**）。 */
  readonly id: string;
  /** 镜头相对舞台前方的方位角（**弧度**；已校验是数字）。 */
  readonly stage_rotation?: number;
  /** 歌曲信息（`version_type` 已校验在枚举内）。 */
  readonly song: Song;
  /** 权属记录（`kind` / `license` 已校验在枚举内，`url` 已校验可解析）。 */
  readonly source: Source;
  /** 节拍网格（`bpm` / `offset` / 拍时间 / `eight_counts[]` 已校验）。 */
  readonly beats: Beats;
  /** 编舞数据（`fps` / `frame_count` / 轨 / 成员 / 队形事件已校验）。 */
  readonly choreo: Choreo;
  /** 教学语义标注（**可选**；`facing_overrides` 已校验，其余三块**不保证**）。 */
  readonly annotations?: ReadAnnotations;
  /** 派生产物（**可选**；四个路径已校验是包内相对路径）。 */
  readonly derived?: Derived;
}

/**
 * 教学语义标注（**读包路径保证的形状**）。
 *
 * ⚠️ `sections` / `point_part` / `cues` **不保证** → `unknown`（读包路径**不校验**它们；
 *   导入边界用 ajv 校验过，但产品端 / player 读的是**没走过导入边界**的包）。
 * ⚠️ `facing_overrides` **保证**：四字段齐全、`reason` 在枚举内、起止时间 ≥ 0。
 */
export interface ReadAnnotations {
  /** 段落标注（**不保证** —— 读包路径不校验）。 */
  readonly sections?: unknown;
  /** 招牌动作区间（**不保证** —— 读包路径不校验）。 */
  readonly point_part?: unknown;
  /** 提示点（**不保证** —— 读包路径不校验）。 */
  readonly cues?: unknown;
  /** 覆盖记录（**保证**：四字段齐全、`reason` 在枚举内、起止时间 ≥ 0）。 */
  readonly facing_overrides?: readonly FacingOverride[];
}

/**
 * 运行时的 `annotations` —— **登记口恒存在**（审计 F7 / AA2）。
 *
 * ⚠️ core 维护覆盖记录 → 运行时的 `annotations` **必定**带一个 `facing_overrides` 数组
 *   （空数组 = 本包无覆盖）→ 这是**已登记的运行期事实**（见 `实施方案.md` §3.2）。
 */
export interface RuntimeAnnotations extends ReadAnnotations {
  /**
   * 覆盖记录登记口（**可变** —— core 往里 `push`；空数组 = 本包无覆盖）。
   *
   * ⚠️ 它必须**可变**：登记口就是包内 `annotations.facing_overrides` 的**同一个数组对象**
   *   （审计 F7）→ 运行时登记的记录立刻出现在包里。
   */
  readonly facing_overrides: FacingOverride[];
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
  /**
   * 原始包（与 `package.json` 逐字段一致；`downbeats` 降级后的版本）。
   *
   * ⚠️ **类型是 `ReadPackage` 而不是 `V1`**（审计 Z1）：读包路径**只保证**自己透传的那些字段
   *   → 下游**不得**把它当成「已过 schema 整包校验的 v1 包」用。
   */
  readonly pkg: ReadPackage;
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
  /**
   * 教学语义标注（**登记口恒存在** —— `facing_overrides` 必定在；其余三块**不保证**）。
   */
  readonly annotations?: RuntimeAnnotations;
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
 * 解析期警告（**不是**错误：降级型 ② 与警告型 ⑫）。
 *
 * ⚠️ 读包路径（`readMaterial`）也会产生降级型 ② 的 warning —— 降级规则住在 core 的**共享实现**里，
 *   导入路径与读包路径**不会分叉**。
 */
export interface ParseWarning {
  /** 警告代号。 */
  readonly code: 'downbeats_degraded' | 'downbeat_not_in_beats';
  /** 人可读的说明（含字段路径）。 */
  readonly message: string;
}
