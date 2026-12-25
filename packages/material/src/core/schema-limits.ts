/**
 * **读包路径的判据表** —— `schema/material.schema.json` 的**镜像**（审计 Z1 · P2）。
 *
 * ⚠️ **为什么要有这张表**：读包路径（`readMaterial`）**不做** ajv 整包校验
 *   （产品端 / player 不能因此拖进 ajv —— 审计 X6 / Y2），
 *   但它**必须**对「自己会透传给下游的字段」给出**与 schema 一致**的判定，
 *   否则一个没走过导入边界的包（手改 / CDN 被改 / 旧工具产出）会带着**非法值**
 *   一路走到渲染器，且**不报错**（审计 Z1 的 30 个穿透值）。
 *
 * ⚠️ **「同源」怎么保证**（别手抄第二份 —— 审计 Z9 的教训）：
 *   本文件是 schema 的**镜像**，镜像与真相源的一致性由**契约测试**守住 ——
 *   `packages/material/test/schema-limits.test.ts` **逐条**把这里的常量与
 *   `schema/material.schema.json` 的对应值对比 → **schema 一改，测试当场变红**。
 *   → 这比「手抄一份然后祈祷它不漂移」强，也比「把 ajv 拖回读包路径」强（后者会让 X6 归零）。
 *
 * ⚠️ **本文件不得 import `ajv` / schema JSON**（门禁 ⑭ 静态核对）：
 *   这里放的是**判据的副本**，不是判据的来源。
 */
import type { FacingOverride, JointName, Skeleton } from './material.types.js';

/** 顶层允许的字段（schema `$defs.v1.properties` 的键）。 */
export const TOP_LEVEL_KEYS = [
  'schema_version',
  'id',
  'stage_rotation',
  'song',
  'source',
  'beats',
  'choreo',
  'annotations',
  'derived',
] as const;

/** 素材 id 的格式（schema `$defs.v1.properties.id.pattern`）。 */
export const ID_PATTERN = /^[a-z0-9_]+__(mv|music_show|live|fancam|official_dance|other)__edit[0-9]{2,}$/;

/** 包内相对路径（schema `$defs.relative_path.pattern`）。 */
export const RELATIVE_PATH_PATTERN = /^(?!\/)(?!.*\.\.)[A-Za-z0-9._/-]+$/;

/** 日期形状（schema `$defs.date.pattern`）。 */
export const DATE_PATTERN = /^\d{4}-\d{2}-\d{2}$/;

/** 授权凭证的包内相对路径（schema `$defs.source.properties.license_evidence.pattern`）。 */
export const LICENSE_EVIDENCE_PATTERN = /^license\/[A-Za-z0-9._-]+$/;

/** 编排版本类型（schema `$defs.song.properties.version_type.enum`）。 */
export const SONG_VERSION_TYPES = [
  'mv',
  'music_show',
  'live',
  'fancam',
  'official_dance',
  'other',
] as const;

/** 素材来源类型（schema `$defs.source.properties.kind.enum`）。 */
export const SOURCE_KINDS = ['editorial', 'ugc'] as const;

/** 授权状态（schema `$defs.source.properties.license.enum`）。 */
export const SOURCE_LICENSES = ['owned', 'cc_by_4_0', 'permission_granted', 'unknown'] as const;

/** 覆盖原因（schema `$defs.facing_override.properties.reason.enum`）。 */
export const FACING_OVERRIDE_REASONS = ['manual_flip', 'manual_point', 'temporal_disambig'] as const;

/** 关节角色（schema `$defs.skeleton.properties.joint_roles.additionalProperties.enum`）。 */
export const JOINT_ROLES = ['head', 'torso', 'arm', 'hand', 'leg', 'foot'] as const;

/** 队形变化点类型（schema `$defs.formation_event.properties.type.enum`）。 */
export const FORMATION_EVENT_TYPES = ['formation_change'] as const;

/**
 * 派生产物的键集合（schema `$defs.derived.properties` 的键）。
 *
 * ⚠️ **为什么单列一张表**（审计 AC1 · P3）：读包路径原先在 `read.ts` 里**内联手抄**这四个键
 *   → 「schema 的镜像」在**这一处**退化成「**手抄的第二份真相源**」→ schema 加 / 删一个派生资产，
 *   契约测试**不红** → 读包路径与导入路径**各说各话，且都不报错**。
 *   → 判据提到本文件（schema 的**镜像**），并由 `schema-limits.test.ts` 的契约断言逐项比对。
 */
export const DERIVED_ASSET_KEYS = [
  'landscape_video',
  'portrait_video',
  'formation_image',
  'cover',
] as const;

/**
 * 19 个语义关节名，**顺序固定**（schema `$defs.skeleton.properties.joint_names.prefixItems`）。
 *
 * ⚠️ **类型从生成物推导**（`Skeleton['joint_names']`）→ schema 改了顺序，**这里编译期就红**
 *   （不必等契约测试）。
 */
export const CANONICAL_JOINT_NAMES = [
  'hips',
  'spine',
  'chest',
  'neck',
  'head',
  'l_shoulder',
  'l_elbow',
  'l_wrist',
  'r_shoulder',
  'r_elbow',
  'r_wrist',
  'l_hip',
  'l_knee',
  'l_ankle',
  'l_toe',
  'r_hip',
  'r_knee',
  'r_ankle',
  'r_toe',
] as const satisfies readonly JointName[];

/** 帧率下限（schema `$defs.choreo.properties.fps.minimum`）。 */
export const FPS_MIN = 1;

/** 帧率上限（schema `$defs.choreo.properties.fps.maximum`）。 */
export const FPS_MAX = 240;

/** 曲速下界（**不含**；schema `$defs.beats.properties.bpm.exclusiveMinimum`）。 */
export const BPM_MIN_EXCLUSIVE = 0;

/** 音频偏移下界（schema `$defs.beats.properties.offset.minimum`）。 */
export const OFFSET_MIN = 0;

/** 绝对时间下界（秒；schema 里 `minimum: 0` 的那批时间字段）。 */
export const ABSOLUTE_TIME_MIN = 0;

/** 8 拍编号下界（schema `$defs.eight_count.properties.index.minimum`）。 */
export const EIGHT_COUNT_INDEX_MIN = 1;

/** 拍序号下界（schema `$defs.eight_count.properties.beat_start.minimum`）。 */
export const BEAT_INDEX_MIN = 0;

/** 骨架的二进制格式（schema `$defs.skeleton.properties.format.const`）。 */
export const SKELETON_FORMAT = 'bin_f32_v1';

/** 骨架的帧内布局（schema `$defs.skeleton.properties.layout.const`）。 */
export const SKELETON_LAYOUT = 'xyz_conf_facing';

/** root 轨的二进制格式（schema `$defs.track.properties.root_format.const`）。 */
export const ROOT_FORMAT = 'bin_root_f32_v1';

/** root 轨的帧内布局（schema `$defs.track.properties.root_layout.const`）。 */
export const ROOT_LAYOUT = 'xz_facing';

/** 覆盖记录的枚举类型（= 生成物推导 → schema 改了枚举，这里自动跟着改）。 */
export type SchemaFacingOverrideReason = FacingOverride['reason'];

/** 骨架类型（= 生成物推导）—— 读包路径校验过它 → 类型可信。 */
export type SchemaSkeleton = Skeleton;
