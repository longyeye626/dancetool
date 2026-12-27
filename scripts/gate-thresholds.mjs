/**
 * **门禁阈值**（**唯一出处**）—— 视觉回归 / 镜像守门 ① / 镜像守门 ② 的全部阈值。
 *
 * ⚠️ **为什么单独成文件**（2026-12-27 · T18-B2）：阈值原先是 `scripts/check.mjs` 里的
 *   一个**内联常量** → 门禁脚本**一跑就把整套门禁都执行了** → 别的调用方
 *   （例如门禁 ⑫ 的**真实素材层**集成测试）**没法读到它** → 要么**抄一份**
 *   （两份副本必然漂移），要么**各写各的**（阈值对不上）。
 *   → 现在它是**独立模块**：`scripts/check.mjs` **读它**，真实素材层测试**也读它**
 *   → **仍然只有一份**。
 *
 * ⚠️ **规格出处**：`后台工具实施计划.md` §4.7（覆盖轴表 + 阈值表）——
 *   代码、门禁脚本、规格文档说的是**同一组数**。
 * ⚠️ **不许为了让门禁变绿而调松这些数**：出现差异必须**判红 + 打印差异**。
 */
/**
 * **视觉门禁的阈值** —— **唯一出处**（工具侧**不自带默认值**，由本文件传给它）。
 *
 * ⚠️ **规格出处**：`后台工具实施计划.md` §4.7（覆盖轴表 + 阈值表）——
 *   代码、门禁脚本、规格文档说的是**同一组数**（项目的老毛病：清单与实现对不上）。
 *
 * ⚠️ **不许为了让门禁变绿而调松这些数**：出现差异必须**判红 + 打印差异**。
 *
 * @type {{visual: {maxDiffRatio: number, maxAvgColorDeltaRatio: number, pixelThreshold: number}, mirror: {centroidTolerancePx: number, redCountToleranceRatio: number, structureMaxDiffRatio: number, minAsymmetryRatio: number, minRedBlueGapPx: number}, mirrorReal: {mirrorMargin: number, minGap: number, lumaThreshold: number, profileLength: number}}}
 */
export const VISUAL_THRESHOLDS = {
  visual: {
    /** 最大差异像素占比（规格：< 0.5%）。 */
    maxDiffRatio: 0.005,
    /** 最大平均色差（规格：< 0.1%）。 */
    maxAvgColorDeltaRatio: 0.001,
    /**
     * pixelmatch 的**逐像素**阈值（越小越敏感；**不是**规格里的两个比率阈值）。
     *
     * ⚠️ **为什么是 0.005 而不是 0.02**：逐像素阈值决定「多少算不同」。
     *   实测（`v1-no-formation` 的 `skeleton` 形态图，线宽 mid 4 → 5 的变异）：
     *   · 0.02 → 差异 0.3382%（**低于**规格的 0.5% → 门禁放过 → **抓不到一档线宽的变化**）；
     *   · 0.005 → 差异 0.6366%（**高于** 0.5% → **判红** ✓）；
     *   · 复原后差异恒为 **0 px**（渲染**逐位确定**）→ 不会假红。
     */
    pixelThreshold: 0.005,
  },
  mirror: {
    /** 红色重心翻转关系的容差（像素；实测误差 1.06 px）。 */
    centroidTolerancePx: 2,
    /** 红色像素总数的相对容差（实测差 1.46% —— 镜像翻的是投影矩阵、不是移动相机 → 透视略有差别）。 */
    redCountToleranceRatio: 0.03,
    /** 「结构一致」的最大差异占比（实测真镜像 0.006%）。 */
    structureMaxDiffRatio: 0.001,
    /** 「非空洞」的下限（实测侧视自我翻转 1.56%）。 */
    minAsymmetryRatio: 0.005,
    /** 「左右可区分」的最小红蓝间距（像素；实测 49 px）。 */
    minRedBlueGapPx: 10,
  },
  mirrorReal: {
    /**
     * 门禁 ⑫（镜像守门 ② · 叠加比对）：翻转版要比不翻转版高这么多才算「镜像」。
     *
     * ⚠️ **判据是客观数值**（两条相关分 + 它们的差）—— 不许用目视判断替代。
     */
    mirrorMargin: 0.15,
    /**
     * 两条相关分之差至少要这么多；否则「判据分不开」→ **判红**。
     *
     * ⚠️ **为什么要有这一条**：被测对象左右**本来就对称**时，两条相关分几乎相等
     * → 「翻转前后一样」= 恒真断言 → 门禁**恒绿** → 「登记了 ≠ 会被验」。
     */
    minGap: 0.1,
    /** 前景的亮度阈值（**低于**它算背景；与门禁 ⑪ 的掩码同口径）。 */
    lumaThreshold: 8,
    /** 质量曲线重采样的长度（源与渲染各自在自己的支撑区间上重采样到这个长度）。 */
    profileLength: 256,
  },
};
