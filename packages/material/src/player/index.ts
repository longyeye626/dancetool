/**
 * `@material/player` —— 共享渲染层（场景 / 相机 / 人偶 / 队形图 / 呈现解析 / 时间轴）。
 *
 * 红线（`AGENTS.md` §4 / R9）：`renderAt(t)` 必须是**纯函数**；
 * 共享层不自己取时钟（宿主调 `transport.tick(dt)` / `advanceTo(t)`）。
 *
 * 当前状态：阶段 ① 空壳（T08 / T09 实现）。
 *
 * ⚠️ **T08 起的 import 边界**（审计 X6 / Y2 · **门禁 ⑭ 静态核对，不是注释**）：
 *   本层**只准** import `@material/material/core/model`（**无 ajv**：类型 + stride + errors + track
 *   + **读包路径 `readMaterial`**）。
 *   **不准** import：
 *   · `@material/material/core` —— 那个入口含**解析器** → 含 ajv 与 schema JSON；
 *   · `@material/material/core/validate` —— 那是**校验器**子路径，**同样**含 ajv
 *     （「独立子路径」只是**不拖累别人**，它自己**照样**把 ajv 拖进 bundle —— 这一条曾被写错过，
 *     现已按门禁 ⑭ 的口径改正）。
 *   → ajv ≈ +40 KB gzip 进移动端 bundle（`AGENTS.md` §7.3「移动端体验 > 桌面端功能」）。
 *   → **校验属于导入 / 入库边界**（工具端 `parseMaterial`），不属于运行期读取路径。
 *
 * ⚠️ **朝向原语**（`facingIndex` / `getFacingDiscrete` / `FACING_8_LABELS` 等，T06）
 *   **必须**落在**无 ajv 的子路径**里（`core/model`），**不准**进 `core/index.ts` ——
 *   否则 player 为了读 `facingIndex` 必须 import `core` → ajv 进移动端 bundle → X6 的收益当场归零。
 *   （口径由门禁 ⑭ 守着；见 `后台工具实施计划.md` §4.4 与附录 B 的 T06 条目。）
 */
export {};
