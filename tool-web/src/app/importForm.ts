/**
 * **导入弹窗的纯逻辑**（表单 → 请求体）。
 *
 * ⚠️ **为什么单独一个模块**：前端的单测**只能测纯逻辑层**（本仓**没有** jsdom
 * → **不许**引入）→ 所以「哪些字段必填」「机位角怎么算」「请求体长什么样」
 * 全部收在这里 → **可测**。
 *
 * ⚠️ **必填清单不写在这里**：它由后端给（`GET /api/import-fields` · 唯一真相源 =
 * `tool_api.stages.REVIEW_FIELDS`）→ 本模块**只按传进来的清单**渲染与校验
 * → 「两处各说各话」**不可能**（审计 **BH2** 的同一族病灶）。
 */

/** 后端给的「必填来源字段」一项。 */
export interface ImportField {
  readonly name: string;
  readonly label: string;
  readonly kind: 'text' | 'file';
  readonly required: boolean;
}

/** 机位档位（后端给的四档）。 */
export interface StageRotationPreset {
  readonly key: string;
  readonly label: string;
  readonly radians: number;
}

/** 来源类型。 */
export type SourceKind = 'url' | 'local';

/** 一整圈（弧度）—— `stage_rotation` 的取值域是 ±2π。 */
export const TWO_PI = 6.283185307179586;

/** 导入弹窗的表单状态。 */
export interface ImportFormState {
  readonly sourceKind: SourceKind;
  readonly source: string;
  readonly materialId: string;
  readonly song: string;
  readonly artist: string;
  /** 清单里每一项的值（**键 = 字段名**；文件项的值 = 文件名）。 */
  readonly values: Readonly<Record<string, string>>;
  /** 文件项的内容（base64 · 键 = 字段名）。 */
  readonly fileBase64: Readonly<Record<string, string>>;
  readonly stageRotation: number;
}

/** 导入请求体（`POST /api/imports`）。 */
export interface ImportPayload {
  readonly source_kind: SourceKind;
  readonly source: string;
  readonly material: {
    readonly id: string;
    readonly song: string;
    readonly artist: string;
    readonly version_type: string;
    readonly source_url: string;
    readonly license: string;
    readonly license_evidence_filename: string;
    readonly license_evidence_base64: string;
    readonly reviewer: string;
    readonly reviewed_at: string;
    readonly source_captured_at: string;
    readonly stage_rotation: number;
  };
}

/**
 * 歌名 → 素材 id 里那段（`song_slug`）。
 *
 * ⚠️ **只做 ASCII 的安全化**：素材 id 的命名约定是 `song_slug__version_type__editNN`
 * （`AGENTS.md` §6）→ 非 ASCII 字符**没有**对应写法 → 一律换成下划线。
 *
 * @param song 歌名
 * @returns slug
 */
export function slugifySong(song: string): string {
  return song
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '');
}

/**
 * 素材 id 的**建议值**（`song_slug__version_type__editNN`）。
 *
 * ⚠️ **只是建议值**：库层**照旧校验**（`pipeline.store.validate_material_id`）
 * → 人可以改 → 改坏了登记时**当场被拒**。
 *
 * @param song 歌名
 * @param versionType 版本类型
 * @param editNo 第几版（从 1 起）
 * @returns 建议的素材 id
 */
export function composeMaterialId(song: string, versionType: string, editNo: number): string {
  const edit = String(Math.max(1, Math.trunc(editNo))).padStart(2, '0');
  return `${slugifySong(song)}__${slugifySong(versionType)}__edit${edit}`;
}

/**
 * 清单里**还没填**的必填字段（字段名）。
 *
 * ⚠️ **按后端给的清单算**（不认得哪个字段必填）→ 后端加一项 → 这里自动多一条。
 *
 * @param fields 后端给的清单
 * @param values 当前的值
 * @returns 缺着的字段名
 */
export function missingRequiredFields(
  fields: readonly ImportField[],
  values: Readonly<Record<string, string>>,
): string[] {
  return fields
    .filter((field) => field.required && (values[field.name] ?? '').trim() === '')
    .map((field) => field.name);
}

/** 机位选择的解析结果。 */
export interface StageRotationChoice {
  readonly radians: number;
  readonly error: string | null;
}

/**
 * 解析机位选择（**四档** + **自定义角度**）。
 *
 * ⚠️ **取值域 = ±2π**（后端 `MaterialRegister.stage_rotation` 的同一口径）
 * → 超界**当场拒**（不许悄悄夹到边界）。
 *
 * @param presets 后端给的四档
 * @param presetKey 选中的档位
 * @param customText 自定义角度（文本 · 空 = 用档位）
 * @returns 解析结果
 */
export function resolveStageRotation(
  presets: readonly StageRotationPreset[],
  presetKey: string,
  customText: string,
): StageRotationChoice {
  const custom = customText.trim();
  if (custom !== '') {
    const value = Number(custom);
    if (!Number.isFinite(value)) {
      return { radians: 0, error: '自定义角度不是数字' };
    }
    if (value < -TWO_PI || value > TWO_PI) {
      return { radians: 0, error: '自定义角度超出 ±2π（-6.283185 ~ 6.283185）' };
    }
    return { radians: value, error: null };
  }
  const preset = presets.find((item) => item.key === presetKey);
  if (!preset) {
    return { radians: 0, error: `未知的机位档位：${presetKey}` };
  }
  return { radians: preset.radians, error: null };
}

/**
 * 拼装导入请求体。
 *
 * ⚠️ **字段名逐项照后端**（`MaterialRegister`）→ 不另起一套名字。
 *
 * @param state 表单状态
 * @returns 请求体
 */
export function buildImportPayload(state: ImportFormState): ImportPayload {
  const values = state.values;
  const text = (name: string): string => (values[name] ?? '').trim();
  return {
    source_kind: state.sourceKind,
    source: state.source.trim(),
    material: {
      id: state.materialId.trim(),
      song: state.song.trim(),
      artist: state.artist.trim(),
      version_type: text('version_type'),
      source_url: text('source_url'),
      license: text('license'),
      license_evidence_filename: text('license_evidence'),
      license_evidence_base64: state.fileBase64['license_evidence'] ?? '',
      reviewer: text('reviewer'),
      reviewed_at: text('reviewed_at'),
      source_captured_at: text('source_captured_at'),
      stage_rotation: state.stageRotation,
    },
  };
}


/**
 * 凭证文件名**必须是 ASCII**（`AGENTS.md` §5 规则 4 · 落盘层的硬要求）。
 *
 * ⚠️ **为什么前端也要查**：库层会拒（`NonAsciiFilenameError`）→ 但那时用户已经填完一堆
 * → **当场拦**更省事（而且错误信息更直白）。
 *
 * @param name 文件名
 * @returns 合不合法
 */
export function isAsciiFilename(name: string): boolean {
  if (name === '' || name.includes('/') || name.includes('\\')) {
    return false;
  }
  return /^[\x20-\x7e]+$/.test(name);
}

/**
 * 字节 → base64（**浏览器与 Node 都有** `btoa`）。
 *
 * ⚠️ **分块编码**：一次 `String.fromCharCode` 太多参数会**爆栈**
 * → 按 8 KB 一段拼。
 *
 * @param bytes 字节
 * @returns base64 文本
 */
export function base64FromBytes(bytes: Uint8Array): string {
  const chunkSize = 0x8000;
  let binary = '';
  for (let offset = 0; offset < bytes.length; offset += chunkSize) {
    const chunk = bytes.subarray(offset, offset + chunkSize);
    binary += String.fromCharCode(...chunk);
  }
  return btoa(binary);
}
