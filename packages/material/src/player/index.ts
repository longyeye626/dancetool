/**
 * `@material/player` —— 共享渲染层（场景 / 相机 / 人偶 / 队形图 / 呈现解析 / 时间轴）。
 *
 * 红线（`AGENTS.md` §4 / R9）：`renderAt(t)` 必须是**纯函数**；
 * 共享层不自己取时钟（宿主调 `transport.tick(dt)` / `advanceTo(t)`）。
 *
 * 当前状态：阶段 ① 空壳（T08 / T09 实现）。
 *
 * ⚠️ **T08 起 import core 的边界**（审计 X6）：本层只准 import
 *   `@material/material/core/model`（**无 ajv**：类型 + stride + errors + track）
 *   —— **不准** import `@material/material/core`（那个入口含解析器 → 含 ajv 与 schema JSON，
 *   会把约 +40 KB gzip 的校验器拖进移动端 bundle）。
 *   确需校验包时走 `@material/material/core/validate`（**独立子路径**）。
 */
export {};
