/**
 * **门禁阈值** —— **唯一出处是 `scripts/check.mjs`**（它把这份 JSON 传给本工具）。
 *
 * ⚠️ **本模块不自带默认值**：阈值写两处 → 迟早漂移（项目的老毛病：清单与实现对不上）。
 *   → 工具启动时必须收到 `--thresholds=<json>`，缺字段即报错退出。
 *
 * ⚠️ **阈值的规格出处**在 `后台工具实施计划.md` §4.7（覆盖轴表 + 阈值表）——
 *   代码、门禁脚本、规格文档三处说的是**同一组数**。
 */

/** 门禁 ①（视觉回归）的阈值。 */
export interface VisualThresholds {
  /** 最大差异像素占比（0 ~ 1）—— 规格：< 0.5%。 */
  readonly maxDiffRatio: number;
  /** 最大平均色差（0 ~ 1）—— 规格：< 0.1%。 */
  readonly maxAvgColorDeltaRatio: number;
  /** pixelmatch 的逐像素阈值（越小越敏感）。 */
  readonly pixelThreshold: number;
}

/** 门禁 ⑪（镜像守门 ①）的阈值。 */
export interface MirrorThresholds {
  /** 红色像素重心翻转关系的容差（像素）。 */
  readonly centroidTolerancePx: number;
  /** 红色像素总数的相对容差（0 ~ 1）。 */
  readonly redCountToleranceRatio: number;
  /** 「结构一致」的最大差异占比（0 ~ 1）—— 镜像图 vs 非镜像图水平翻转。 */
  readonly structureMaxDiffRatio: number;
  /** 「非空洞」的下限（0 ~ 1）—— 被测画面左右不对称的最小差异占比。 */
  readonly minAsymmetryRatio: number;
  /** 「左右可区分」的最小间距（像素）—— 红色重心必须比蓝色重心靠右这么多。 */
  readonly minRedBlueGapPx: number;
}

/** 全部阈值。 */
export interface Thresholds {
  /** 视觉回归的阈值。 */
  readonly visual: VisualThresholds;
  /** 镜像守门的阈值。 */
  readonly mirror: MirrorThresholds;
}

/**
 * 读一个 JSON 对象里的数值字段。
 *
 * @param source 源对象
 * @param key 字段名
 * @returns 数值
 */
function numberField(source: Record<string, unknown>, key: string): number {
  const value = source[key];
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new Error('阈值里缺字段或类型不对：' + key);
  }
  return value;
}

/**
 * 解析阈值 JSON（**缺字段即报错** —— 不许静默用默认值）。
 *
 * @param json JSON 文本
 * @returns 阈值
 */
export function parseThresholds(json: string): Thresholds {
  const parsed: unknown = JSON.parse(json);
  if (typeof parsed !== 'object' || parsed === null) {
    throw new Error('阈值不是一个 JSON 对象');
  }
  const root = parsed as Record<string, unknown>;
  const visualRaw = root.visual;
  const mirrorRaw = root.mirror;
  if (typeof visualRaw !== 'object' || visualRaw === null) {
    throw new Error('阈值里缺 visual 段');
  }
  if (typeof mirrorRaw !== 'object' || mirrorRaw === null) {
    throw new Error('阈值里缺 mirror 段');
  }
  const visual = visualRaw as Record<string, unknown>;
  const mirror = mirrorRaw as Record<string, unknown>;
  return {
    visual: {
      maxDiffRatio: numberField(visual, 'maxDiffRatio'),
      maxAvgColorDeltaRatio: numberField(visual, 'maxAvgColorDeltaRatio'),
      pixelThreshold: numberField(visual, 'pixelThreshold'),
    },
    mirror: {
      centroidTolerancePx: numberField(mirror, 'centroidTolerancePx'),
      redCountToleranceRatio: numberField(mirror, 'redCountToleranceRatio'),
      structureMaxDiffRatio: numberField(mirror, 'structureMaxDiffRatio'),
      minAsymmetryRatio: numberField(mirror, 'minAsymmetryRatio'),
      minRedBlueGapPx: numberField(mirror, 'minRedBlueGapPx'),
    },
  };
}