/**
 * **导入弹窗的纯逻辑**（表单 → 请求体）。
 *
 * ⚠️ **为什么单独一个模块**：前端的单测**只能测纯逻辑层**（本仓**没有** jsdom
 * → **不许**引入）→ 所以「哪些字段必填」「机位角怎么算」「请求体长什么样」
 * 全部收在这里 → **可测**。
 *
 * ⚠️ **必填清单不写在这里**：它由后端给（`GET /api/import-fields` · 唯一真相源 =
 * `tool_api.stages.REVIEW_FIELDS`）→ 本模块**只按传进来的清单**渲染、校验、
 * **并拼装请求体**（审计 **BI3** 的整改）→ 「两处各说各话」**不可能**。
 *
 * ⚠️ **准确的说法**（审计 **BI3** 订正了计划里那句「漂移不可能」）：
 * **渲染**与**缺项判定**与**提交**三者**同源于清单** → 后端加一项必填 →
 * 前端**自动**多一个输入**并自动**提交它 → **不会**出现「填了却不提交」。
 * **但**：清单项的**形态**目前只有 `text` / `file` 两种 → 派生规则覆盖得住；
 * **若后端新增第三种形态**（枚举 / 结构）→ 前端**需要**扩展那条派生规则
 * → 所以「漂移**不可能**」这句**说过头了**，准确说法是「**清单驱动的这三件事不会漂**」。
 */

/**
 * 来源类型 —— **唯一出处 = `api/client.ts`**（本文件**不再**另写一份）。
 *
 * ⚠️ 曾经这里与 `api/client.ts` **各有一份**（审计 §0.84 前置清单第 6 条 · P3）
 *   → 新增来源类型时**两处都会漏** → 两层各说各话且**不报错** → 现在只从唯一出处 `import`。
 */
import type { SourceKind } from '../api/client';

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
  /** **素材内容类型**（**后端给的取值机里的那一个** · 审计 **BV1** · **P2**）。 */
  readonly contentKind: string;
  readonly stageRotation: number;
}

/**
 * **素材登记那一半**的请求体（**字段集合由后端给的清单派生** · 审计 **BI3** · P3）。
 *
 * ⚠️ **为什么带索引签名**：后端往清单里加一项必填 → 前端**自动**多一个字段
 * → 类型**不许**把它挡在门外（否则「自动提交」只在运行期成立、编译期先红）。
 */
export interface ImportMaterialPayload {
  readonly id: string;
  readonly song: string;
  readonly artist: string;
  readonly stage_rotation: number;
  readonly [key: string]: string | number;
}

/** 导入请求体（`POST /api/imports`）。 */
export interface ImportPayload {
  readonly source_kind: SourceKind;
  readonly source: string;
  readonly material: ImportMaterialPayload;
}

/** **拼装用**的可变素材体（拼完再交给只读的那一份）。 */
interface MutableImportMaterial {
  id: string;
  song: string;
  artist: string;
  stage_rotation: number;
  [key: string]: string | number;
}

/**
 * **清单一项**在请求体里的**落点**（**派生规则** · 审计 **BI3** · P3）。
 *
 * ⚠️ **规则只有两条**（**不写死字段名**）：
 * · `text` → **同名字段**（`source_url` → `source_url`）；
 * · `file` → **两个字段**：`<name>_filename`（文件名）+ `<name>_base64`（内容）。
 *
 * ⚠️ **为什么这样就够**：后端加一项必填 → 前端**自动**多一个输入
 * → **自动**多一个请求体字段 → **自动**提交它 → 不再「填了却不提交」。
 *
 * @param field 清单里的一项
 * @returns 请求体里的字段名
 */
export function importFieldPayloadKeys(field: ImportField): readonly string[] {
  return field.kind === 'file'
    ? [`${field.name}_filename`, `${field.name}_base64`]
    : [field.name];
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
 * 拼装导入请求体（**清单驱动** · 审计 **BI3** · P3）。
 *
 * ⚠️ **为什么不许写死字段名**（审计 **BI3** 的要害）：旧写法是**逐项写死**的映射
 * → 后端往 `REVIEW_FIELDS` **加一项**必填 → 前端**渲染**了那个输入框、**也**算进了
 * 「还没填完」→ 但**请求体里没有它** → 导入被后端**按字段名当场拒**（422）
 * → 用户「全填了还是导不进」。
 *
 * ⚠️ **现在的做法**：**字段集合从清单派生**（规则见 `importFieldPayloadKeys`）
 * → 后端加一项必填 → 前端**自动**多一个输入**并自动**提交它。
 *
 * ⚠️ **仍可能需要扩展的地方**（**说真话**）：清单项的**形态**目前只有
 * `text` 与 `file` 两种 → 派生规则覆盖得住；**若后端新增第三种形态**
 * （例如一个枚举 / 一个结构）→ 前端**需要**扩展那条规则 → 「漂移不可能」这句话
 * **说过头了**（已在计划与方案里改成准确表述）。
 *
 * @param state 表单状态
 * @param fields **后端给的**必填来源字段清单（`GET /api/import-fields`）
 * @returns 请求体
 */
export function buildImportPayload(
  state: ImportFormState,
  fields: readonly ImportField[],
): ImportPayload {
  const values = state.values;
  const text = (name: string): string => (values[name] ?? '').trim();
  const material: MutableImportMaterial = {
    id: state.materialId.trim(),
    song: state.song.trim(),
    artist: state.artist.trim(),
    // ⚠️ **素材内容类型**（审计 **BV1** · **P2**）：**登记真值**（包内 `source.kind`）
    // → 前端**不许自带取值机**（那一份从后端取）→ 这里**原样带上**。
    content_kind: state.contentKind,
    stage_rotation: state.stageRotation,
  };
  for (const field of fields) {
    if (field.kind === 'file') {
      material[`${field.name}_filename`] = text(field.name);
      material[`${field.name}_base64`] = state.fileBase64[field.name] ?? '';
    } else {
      material[field.name] = text(field.name);
    }
  }
  return {
    source_kind: state.sourceKind,
    source: state.source.trim(),
    material,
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
