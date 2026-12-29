/**
 * **导出页的 URL 参数**（实施计划 **§11.2**）—— **纯函数**。
 *
 * ⚠️ **为什么参数走 URL**：驱动脚本（Playwright）要能在**不改动任何代码**的前提下
 *   指定「哪条素材 · 哪个比例 · 什么尺寸」→ 参数化是唯一能做到这件事的方式。
 *
 * ⚠️ **非法值一律回落到默认值并告警**（不抛错）—— 驱动脚本是**调用方**。
 */
import type { ExportAspect } from './plan';
import { EXPORT_ASPECTS } from './plan';

/** 导出页的全部参数。 */
export interface ExportParams {
  /** 素材 id（**机器可读** · 路径由它拼出 → 服务端**必须**做目录穿越防护）。 */
  readonly materialId: string;
  /** 素材在静态服务上的根（`/material/<id>`）。 */
  readonly materialRoot: string;
  /** 画面比例。 */
  readonly aspect: ExportAspect;
  /** 宽（像素）。 */
  readonly width: number;
  /** 高（像素）。 */
  readonly height: number;
}

/** **比例 → 尺寸**的取值机（**唯一**一份 · 计划 §11.2）。 */
const ASPECTS: readonly ExportAspect[] = ['16:9', '9:16'];

/**
 * 从 query 串解析参数。
 *
 * @param search `location.search`（含前导 `?`）
 * @returns 导出参数（非法值已回落到默认值）
 */
export function parseExportParams(search: string): ExportParams {
  const query = new URLSearchParams(search);
  const warnings: string[] = [];

  const materialId = query.get('material') ?? '';
  if (materialId === '') warnings.push('material 缺省 → 导出页会读不到素材');

  const rawAspect = query.get('aspect') ?? '16:9';
  const aspect = (ASPECTS as readonly string[]).includes(rawAspect)
    ? (rawAspect as ExportAspect)
    : '16:9';
  if (aspect !== rawAspect) warnings.push(`aspect=${rawAspect} 不在允许值内 → 用 16:9`);

  const spec = EXPORT_ASPECTS[aspect];
  const width = readPositiveInt(query, 'width', spec.width, warnings);
  const height = readPositiveInt(query, 'height', spec.height, warnings);

  if (warnings.length > 0) console.warn(`[export] 参数回落：${warnings.join('；')}`);

  return {
    materialId,
    materialRoot: `/material/${encodeURIComponent(materialId)}`,
    aspect,
    width,
    height,
  };
}

/**
 * 读一个正整型参数。
 *
 * @param query query 串
 * @param key 参数名
 * @param fallback 缺省值
 * @param warnings 告警收集器
 * @returns 整数值
 */
function readPositiveInt(
  query: URLSearchParams,
  key: string,
  fallback: number,
  warnings: string[],
): number {
  const raw = query.get(key);
  if (raw === null) return fallback;
  const value = Number(raw);
  if (!Number.isInteger(value) || value <= 0) {
    warnings.push(`${key}=${raw} 不是正整数 → 用 ${fallback}`);
    return fallback;
  }
  return value;
}