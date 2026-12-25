/* eslint-disable */
/**
 * 本文件是**生成物** —— 由 `scripts/generate-types.ts` 从 `schema/material.schema.json` 生成。
 *
 * ⚠️ **禁止手改**（`AGENTS.md` §7.2）：要改字段请改 schema，然后重新生成并一起提交。
 *   手改会被门禁 ④「生成物与仓库一致」当场抓住。
 *
 * 重新生成：`node scripts/generate-types.ts`
 */

/**
 * DanceTool 素材包 package.json 的唯一真相源。设计文档见同目录 实施方案.md §3 与 AGENTS.md §3。红线：① schema_version 当前恒为 1，任何格式变更都要递增；② 除 required 清单外，新增字段一律可选，老素材缺字段不得崩溃；③ 渲染结果必须是 schema_version 的纯函数；④ 未识别的 schema_version 由解析器抛错，不走本 schema。
 */
export type Material = V1;
/**
 * 日期，YYYY-MM-DD。⚠️ **形状与日历都查**：`pattern` 管形状（`2026-1-1` 被拒），`format: date` 管日历（`2026-13-45` / `2026-02-30` 被拒）—— 两者同时生效。
 */
export type Date = string;
/**
 * 一个成员的运动轨道。kind 决定数据表示：full = **19 关节**全身（世界坐标，含走位与垂直起伏）；root = 只存走位与朝向。⚠️ **track 只带 member_id** —— name / role 只存在于 `choreo.members[]`（两份权威必然出现「渲染端的名字 ≠ 队形图里的角色」）。
 */
export type Track = {
  member_id: string;
  kind: "full" | "root";
  skeleton?: Skeleton;
  /**
   * root 轨二进制格式。缺省 = bin_root_f32_v1。
   */
  root_format?: "bin_root_f32_v1";
  /**
   * root 轨布局（stride = 3：x, z, facing）。缺省 = xz_facing。
   */
  root_layout?: "xz_facing";
  data: RelativePath;
  /**
   * 该轨道在全局帧序列中的起始帧（frame offset），缺省 0。**不是成员序号**（成员序号由 `choreo.members[]` 的顺序决定，与帧无关）。⚠️ **v1 不支持「中途退场」**：每条轨道必须延伸到 `choreo.frame_count` —— 轨长 = `choreo.frame_count − start_index`，且必须等于 `.bin` 的实际帧数（不一致 = **数据损坏 → 解析期报错**，不补帧、不兜底）。
   */
  start_index?: number;
};
/**
 * 19 个语义关节名（R5，顺序固定）。l_ / r_ 为解剖学左 / 右。
 */
export type JointName =
  | "hips"
  | "spine"
  | "chest"
  | "neck"
  | "head"
  | "l_shoulder"
  | "l_elbow"
  | "l_wrist"
  | "r_shoulder"
  | "r_elbow"
  | "r_wrist"
  | "l_hip"
  | "l_knee"
  | "l_ankle"
  | "l_toe"
  | "r_hip"
  | "r_knee"
  | "r_ankle"
  | "r_toe";
/**
 * 包内相对路径（无前导斜杠、无 ..、无盘符、**只允许 ASCII**）。manifest 只含相对 key，禁止出现本地绝对路径。⚠️ 路径里的**文件名一律 ASCII**（`license/` 下尤其如此，见 `source.license_evidence`）—— 非 ASCII 文件名会让本字段校验失败。
 */
export type RelativePath = string;

/**
 * v1 素材包。⚠️ **任何字段的新增 / 删除 / 语义变更，一律递增 `schema_version`**（哪怕新字段是 optional）—— v1 首次发布后其字段集即冻结，此后任何改动走 v2（AGENTS.md §3.4 规则 1 与规则 2）。
 */
export interface V1 {
  /**
   * 格式版本号。解析器按此分派（v1 → parseV1），未识别版本抛 UnsupportedSchemaVersionError，不得静默降级。
   */
  schema_version: 1;
  /**
   * 素材 id，格式 song_slug__version_type__editNN。
   */
  id: string;
  /**
   * **镜头相对舞台前方的方位角**（弧度，俯视逆时针为正），缺省 0。0 = 镜头在舞台正前方（正面机位：打歌舞台 / 直拍）；+π/2 = 镜头在**舞者左侧**；π = 舞台正后方；−π/2 = **舞者右侧**；任意角 = 斜侧机位。⚠️ **基准是「舞台」，不是「谁的右」** —— 档位名一律写「舞者左侧 / 舞者右侧」。⚠️ **施加对象 = 整帧**（每个关节 + root + facing 一起绕 Y 轴旋转），**不是只旋 root 与 facing**（只旋会让「人偶身体」与「朝向箭头 / 8 点文案」差 180°，且**不报错**）。施加后包内坐标**即舞台坐标** → 渲染器不读本字段。它是**溯源数据**，**不是渲染参数**（R8）。
   */
  stage_rotation?: number;
  song: Song;
  source: Source;
  beats: Beats;
  choreo: Choreo;
  annotations?: Annotations;
  derived?: Derived;
}
/**
 * 歌曲信息。只有 version_type 必填 —— 8 拍结构随版本变，队形数据跟着版本走。
 */
export interface Song {
  title?: string;
  title_ko?: string | null;
  artist?: string;
  group?: string;
  /**
   * 编排版本类型。
   */
  version_type: "mv" | "music_show" | "live" | "fancam" | "official_dance" | "other";
  official_url?: string;
  choreographer?: string | null;
  release_date?: Date;
  tags?: string[];
}
/**
 * 权属记录。source 块是权属记录，今天不记两年后补不上（AGENTS.md §3.5 / §5.4）。
 */
export interface Source {
  /**
   * 素材来源类型。
   */
  kind: "editorial" | "ugc";
  /**
   * 来源 URL。
   */
  url: string;
  /**
   * 授权状态。拿不到可留存凭证时只能记 unknown，且该素材不得发布。
   */
  license: "owned" | "cc_by_4_0" | "permission_granted" | "unknown";
  /**
   * 授权备注。
   */
  license_note?: string | null;
  /**
   * 授权凭证的**包内相对路径**（形如 `license/authorization.eml`，**文件名一律 ASCII**）；凭证**实体**在 `workspace/materials/<material_id>/license/`，**该目录不随 CDN 分发**（AGENTS.md §5.4）。没有凭证时为 null。
   */
  license_evidence?: string | null;
  /**
   * 投稿者。
   */
  contributor?: string | null;
  /**
   * 审核人（v1 = 作者本人）。
   */
  reviewer?: string | null;
  /**
   * 审核日期（形状 + 日历都查，见 `$defs.date`）。
   */
  reviewed_at?: string | null;
  /**
   * 获取日期（形状 + 日历都查，见 `$defs.date`）。
   */
  captured_at?: string | null;
}
/**
 * 节拍网格：全系统的公共时间基准。8 拍用绝对时间戳 + 拍序号，不重编号（R11）。时间语义见 实施方案.md §3.2。
 */
export interface Beats {
  /**
   * 曲速；1 拍 = 60 / bpm 秒。
   */
  bpm: number;
  /**
   * 音频第 0 拍落在视频绝对时间轴上的时刻（秒，加性常量）。absolute(i) = offset + local(i)。
   */
  offset: number;
  /**
   * 每一拍的绝对时间（秒，已含 offset），**严格升序**（审计 X5 裁决 A：**重复拍时间也算非升序** → 报错）。**下标即拍序号**（0-based）—— 8 拍编号 = 拍序号，不得另立一套编号。⚠️ **严格升序无法用 JSON Schema 表达 → 由解析器硬校验**（非严格升序即报错）。**至少 1 项**（审计 S4）：`beats: []` 与 ⑩（拍序号必须落在 `beats[]` 的下标范围内）、⑫（`downbeats[]` 的每一项应当是 `beats[]` 中的一项）**自相矛盾** —— 空网格下 ⑩ 必然越界、⑫ 必然不一致 → 本字段收紧为 `minItems: 1`（与 `downbeats[]` 的下限对称）。
   *
   * @minItems 1
   */
  beats: [number, ...number[]];
  /**
   * 强拍的绝对时间（秒）；4/4 拍下每 4 拍一个，必然也是 beats[] 中的一项。**至少 1 个**（8 拍成组的锚点）—— 连 0 帧的空素材也要给出一个下拍。⚠️ **「缺」≠「空」（审计 X2 裁决 A）**：只有**字段缺失**（`downbeats` 不存在）时解析器才**降级**（按 `beats[]` 下标 % 4 == 0 推定强拍 + 记 warning）；**空数组 `[]` 不降级** —— 它被本字段的 `minItems: 1` 拒收（解析器不得比 schema 更宽容）。⚠️ **每一项应当是 `beats[]` 中的一项** —— 不一致时**记 warning**、**不硬报错**（与「老素材缺 downbeats 时降级而非报错」的口径一致）→ 由解析器校验。⚠️ **落包口径（审计 S3 写死）**：写的是该 downbeat **吸附到 `beats[]` 后的拍时间**（= 它对应的那一拍的时间），**不是**检测到的原始脉冲时间 → 与 `beats[]` 的关系是**恒等**；「拍点漂移」用**检测值**判定（> 50 ms → 记漂移、**在作业上标记**、不自动改网格），**不写进包**（工具端时间轴看不到它；⚠️ 载体字段待补）。⚠️ **吸附规则（审计 T3 写死 —— 「吸附到哪一拍」）**：**落到时间上最近的那一拍**（**不设容差**；漂移另由 50 ms 阈值单独判定，**不改网格**、**不改变吸附结果**）—— **不是**按 bpm 理论位置反推、**不是**「容差内才吸附」。⚠️ 由此明确 ⑫ 的地位：它是**写入侧的 sanity check** —— **正常写入时恒成立**（不会因规格歧义而响），只有**写入侧忘了吸附 / 写错**才会响 → **不检查素材质量**。⚠️ 若将来改成落包写检测值，则 ⑫ **必须带 50 ms 容差**（沿用「拍点漂移」阈值，不另发明）。
   *
   * @minItems 1
   */
  downbeats: [number, ...number[]];
  /**
   * 8 拍分组。编号只增不减、不重排（R11）；缺失的段不编造。
   */
  eight_counts: EightCount[];
}
/**
 * 一个 8 拍组。beat_start / beat_end 是拍序号（= beats[] 的下标），闭区间。⚠️ **拍序号必须落在 `beats[]` 的下标范围内**（`0 ≤ beat_start ≤ beat_end < beats[] 的长度`）—— **无法用 JSON Schema 表达 → 由解析器硬校验**（越界 = **数据损坏**，不是「素材风格问题」；D6 不变式「拍序号 = `beats[]` 下标，一一对应」被破坏时，**8 拍编号与节拍网格脱节且不报错**）。
 */
export interface EightCount {
  /**
   * 教学用的 8 拍编号（1 起）。只增不减、不重排。
   */
  index: number;
  /**
   * 该组起始绝对时间（秒）。
   */
  start: number;
  /**
   * 该组结束绝对时间（秒），应 > start。⚠️ **语义（审计 S5 写死）**：`end` = 该组**之后**的边界 = `beats[beat_end + 1]`（= **下一组的 `start`**）→ **可以越过最后一拍**（网格末端的下一个边界，**不在 `beats[]` 里**）—— **不受「`end` ≤ 最后一拍」这类更严的规则约束**（加了会把 `实施方案.md` §3.2 的示例判非法）。该关系**由 `beat_start` / `beat_end` 蕴含，不单独校验**。
   */
  end: number;
  /**
   * 组首拍序号。
   */
  beat_start: number;
  /**
   * 组末拍序号（闭区间）。⚠️ **`beat_end ≥ beat_start` 无法用 JSON Schema 表达 → 由解析器硬校验**。
   */
  beat_end: number;
  /**
   * 显示用标签（通常等于 index 的字符串）。
   */
  label?: string;
}
/**
 * 编舞数据。走位 = root 轨迹：full 成员取其 body 轨 hips 的水平投影 (hips.x, hips.z)，root 成员取 root 轨的 (x, z)。
 */
export interface Choreo {
  /**
   * 全包统一帧率。duration = frame_count / fps（容差 ≤ 1 帧）。
   */
  fps: number;
  /**
   * 时长（秒）。⚠️ **`duration = frame_count / fps`（容差 ≤ 1 帧）无法用 JSON Schema 表达 → 由解析器硬校验**。
   */
  duration?: number;
  /**
   * 总帧数。**必填**（`AGENTS.md` §3.5）—— 它是**轨长校验的参照长度**：轨长 = `frame_count − tracks[].start_index`，且必须等于 `.bin` 的实际帧数（不一致 = **数据损坏 → 解析期报错**）。缺它 → 这条校验**无从执行** → 损坏的 `.bin` 会被放到渲染器。
   */
  frame_count: number;
  /**
   * 成员轨道。**允许空数组** —— 0 成员 / 0 帧是合法素材（空态 fixture 依赖这一点）。
   *
   * @minItems 0
   */
  tracks: Track[];
  /**
   * 成员身份信息。**位置不在这里** —— 走位在 tracks 的 root 轨迹里。⚠️ **每个 `member_id` 必须对应某条轨（`tracks[].member_id`）无法用 JSON Schema 表达 → 由解析器硬校验**（孤立成员即报错）。
   */
  members?: Member[];
  /**
   * 队形变化点（时间标记）。队形状态由 root 轨迹给出，不在这里另存一份。
   */
  formation_events?: FormationEvent[];
}
/**
 * 关节元信息。必须放在包里，不能硬编码在渲染器里（移动端小屏降级依赖语义）。
 */
export interface Skeleton {
  /**
   * 二进制格式。渲染器按 format 分支，老素材照样能读。
   */
  format: "bin_f32_v1";
  /**
   * 帧内布局：19×(x,y,z) + 19×conf + 1×facing，stride = 19*3 + 19 + 1 = 77 floats / 帧。
   */
  layout: "xyz_conf_facing";
  /**
   * 19 个语义关节，顺序固定（R5）。顺序即二进制里的下标顺序，不得变动。
   *
   * @minItems 19
   * @maxItems 19
   */
  joint_names: [
    "hips",
    "spine",
    "chest",
    "neck",
    "head",
    "l_shoulder",
    "l_elbow",
    "l_wrist",
    "r_shoulder",
    "r_elbow",
    "r_wrist",
    "l_hip",
    "l_knee",
    "l_ankle",
    "l_toe",
    "r_hip",
    "r_knee",
    "r_ankle",
    "r_toe"
  ];
  /**
   * 每个关节的角色。19 个关节必须全部给出，不能省略。
   */
  joint_roles: {
    [k: string]: "head" | "torso" | "arm" | "hand" | "leg" | "foot";
  };
  /**
   * 每个关节的父关节。hips 的 parent 为 null。⚠️ **父子关系的合法性（父关节下标更小、无环）无法用 JSON Schema 表达 → 由解析器硬校验**（实施方案 §13.3-A 的 A-9）；这里只校验「名字合法」与「hips 为 null」。
   */
  joint_parents: {
    /**
     * hips 是骨架层级根，parent 必须是 null。
     */
    hips: null;
    [k: string]: null | JointName;
  };
}
/**
 * 成员身份信息。**位置不在这里** —— 走位在 tracks 的 root 轨迹里。
 */
export interface Member {
  member_id: string;
  name?: string;
  role?: string;
}
/**
 * 队形变化点（时间标记 + 备注）。队形状态由 root 轨迹给出，不在这里另存一份。
 */
export interface FormationEvent {
  /**
   * 发生时刻（秒，绝对时间）。
   */
  t: number;
  type: "formation_change";
  note?: string;
}
/**
 * 教学语义标注。整体可选；缺失不得导致解析失败。
 */
export interface Annotations {
  sections?: Section[];
  point_part?: PointPart;
  cues?: Cue[];
  /**
   * `facing` 被**人工覆盖**或被**时序消歧**的区间记录（**按成员**；没有则省略）。⚠️ `facing` 是**权威的标注量**：渲染器的**身体取自关节坐标**、**朝向箭头与 8 点文案取自 `facing`** —— 覆盖后两者会不一致，故必须登记。⚠️ 不变式断言（方案 §5.5.1 的 ⑧）要**按本记录跳过**这些区间。
   */
  facing_overrides?: FacingOverride[];
}
export interface Section {
  label: "intro" | "verse" | "pre_chorus" | "chorus" | "post_chorus" | "bridge" | "dance_break" | "outro";
  name?: string;
  start: number;
  end: number;
}
/**
 * 招牌动作区间（全曲只有一段）。
 */
export interface PointPart {
  start: number;
  end: number;
}
export interface Cue {
  /**
   * 提示点时刻（秒，绝对时间）。
   */
  t: number;
  type: "count_in" | "cue";
  note?: string;
}
/**
 * 一段「`facing` 被覆盖」的区间。⚠️ `member_id` **必填** —— `facing` 是逐成员逐帧的量，不带成员标识在多成员素材里定位不到「是谁被覆盖了」，不变式断言也无法按成员跳过。
 */
export interface FacingOverride {
  /**
   * 被覆盖的成员（对应 `choreo.tracks[].member_id`）。⚠️ **必须对应某条 `choreo.tracks[].member_id`** —— **无法用 JSON Schema 表达 → 由解析器硬校验**（对不上任何轨即报错）：覆盖记录指向**不存在的成员** → 不变式 ⑧ 的「按记录跳过被覆盖区间」**匹配不到** → **该跳的帧没跳** → 不变式 ⑧ **假红**。
   */
  member_id: string;
  /**
   * 区间起始绝对时间（**秒**）。⚠️ **`start ≤ end` 无法用 JSON Schema 表达 → 由解析器硬校验**。
   */
  start: number;
  /**
   * 区间结束绝对时间（**秒**）。⚠️ **`end` 是开区间** → 覆盖的帧区间 = `[start × fps, end × fps)`（帧 → 秒 = `frame / fps`，换算只在这一处发生）。按闭区间实现会**多跳一帧** —— 多跳过的那一帧本该被检查，不变式断言的覆盖率会悄悄变低。
   */
  end: number;
  /**
   * 覆盖原因：`manual_flip` / `manual_point` = **人工覆盖**（批量翻转 / 8 点离散覆盖）；`temporal_disambig` = **时序消歧**（180° 消歧）。两种来源必须区分。
   */
  reason: "manual_flip" | "manual_point" | "temporal_disambig";
}
/**
 * 派生产物（分享用）。整体可选；manifest 只含相对 key，**禁止出现本地绝对路径**。
 */
export interface Derived {
  landscape_video?: RelativePath;
  portrait_video?: RelativePath;
  formation_image?: RelativePath;
  cover?: RelativePath;
}
