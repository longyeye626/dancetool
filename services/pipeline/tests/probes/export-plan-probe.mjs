/**
 * **导出计划的跨层探针**（T27 · 实施计划 §11）—— 把前端那一份**导出常量**原样吐成 JSON。
 *
 * ⚠️ **为什么要有这个探针**：导出的**产物清单 / 双版本尺寸 / 顺序**在仓库里有**两份**
 *   （Python 侧 `pipeline/export.py` = 真相源 · 前端 `tool-web/src/export/plan.ts` = 消费方）
 *   → 两份**各写各的**时，**谁也不知道对不上**（不报错 · 只是某个文件少一个 / 尺寸错一个）
 *   → 所以必须有一条**逐条核对**的跨层用例（`test_export_cross_layer.py`）。
 *
 * ⚠️ **不许**在这里写死任何常量 —— 只做「导入 → 原样吐出」。
 */
const plan = await import('../../../../tool-web/src/export/plan.ts');

process.stdout.write(
  JSON.stringify({
    aspectOrder: plan.EXPORT_ASPECT_ORDER,
    aspects: plan.EXPORT_ASPECTS,
    formationFilename: plan.EXPORT_FORMATION_FILENAME,
    coverFilename: plan.EXPORT_COVER_FILENAME,
    artifacts: plan.EXPORT_ARTIFACTS,
  }),
);