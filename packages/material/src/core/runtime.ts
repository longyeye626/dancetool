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
  Annotations,
  Beats,
  Choreo,
  Derived,
  Song,
  Source,
  V1,
} from './material.types.js';
import type { TrackView } from './track.js';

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
