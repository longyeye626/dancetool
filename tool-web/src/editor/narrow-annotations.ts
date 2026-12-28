/**
 * **教学标注的收窄**（实施计划 **T22** · 时间轴）。
 *
 * ⚠️ **为什么必须自己收窄**：读包路径（`readMaterial`）**不校验** `annotations` 的
 *   三块教学内容（`sections` / `point_part` / `cues`）→ 它们的类型是 `unknown`
 *   → **直接当对象用 = 运行时炸**（`Cannot read properties of undefined`）。
 *   → 这里逐项收窄，**形状不对就当没有**（**不猜、不造**）。
 *
 * ⚠️ **收窄口径**：只认「**字段齐、类型对**」的项；其余**丢弃**（并保持原有次序）。
 *   → 丢一个坏标记 = 时间轴少一根线；不丢 = 整个面板炸掉。**取舍写在代码注释里**。
 */

/** 一个段落（**包里的原样字段**）。 */
export interface SectionInput {
  readonly label: string;
  readonly name?: string;
  readonly start: number;
  readonly end: number;
}

/** 招牌动作区间（**包里的原样字段**）。 */
export interface PointPartInput {
  readonly start: number;
  readonly end: number;
}

/** 一个提示点（**包里的原样字段**）。 */
export interface CueInput {
  readonly t: number;
  readonly type: string;
  readonly note?: string;
}

/**
 * 判断一个值是不是**有限数**。
 *
 * @param value 待判的值
 * @returns 是有限数时为 `true`
 */
function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

/**
 * 收窄**段落**列表。
 *
 * @param value `annotations.sections`（**未经信任**）
 * @returns 形状对的段落（保序）
 */
export function narrowSections(value: unknown): readonly SectionInput[] {
  if (!Array.isArray(value)) return [];
  const sections: SectionInput[] = [];
  for (const item of value) {
    if (typeof item !== 'object' || item === null) continue;
    const record = item as Record<string, unknown>;
    if (typeof record.label !== 'string') continue;
    if (!isFiniteNumber(record.start) || !isFiniteNumber(record.end)) continue;
    const name = typeof record.name === 'string' ? record.name : undefined;
    sections.push(
      name === undefined
        ? { label: record.label, start: record.start, end: record.end }
        : { label: record.label, name, start: record.start, end: record.end },
    );
  }
  return sections;
}

/**
 * 收窄**招牌动作区间**。
 *
 * @param value `annotations.point_part`（**未经信任**）
 * @returns 形状对时是区间，否则是 `null`
 */
export function narrowPointPart(value: unknown): PointPartInput | null {
  if (typeof value !== 'object' || value === null) return null;
  const record = value as Record<string, unknown>;
  if (!isFiniteNumber(record.start) || !isFiniteNumber(record.end)) return null;
  return { start: record.start, end: record.end };
}

/**
 * 收窄**提示点**列表。
 *
 * @param value `annotations.cues`（**未经信任**）
 * @returns 形状对的提示点（保序）
 */
export function narrowCues(value: unknown): readonly CueInput[] {
  if (!Array.isArray(value)) return [];
  const cues: CueInput[] = [];
  for (const item of value) {
    if (typeof item !== 'object' || item === null) continue;
    const record = item as Record<string, unknown>;
    if (!isFiniteNumber(record.t)) continue;
    if (typeof record.type !== 'string') continue;
    const note = typeof record.note === 'string' ? record.note : undefined;
    cues.push(
      note === undefined
        ? { t: record.t, type: record.type }
        : { t: record.t, type: record.type, note },
    );
  }
  return cues;
}
