/**
 * `@material/player` —— 共享渲染层（场景 / 相机 / 人偶 / 队形图 / 呈现解析 / 时间轴）。
 *
 * 红线（`AGENTS.md` §4 / R9）：`renderAt(t)` 必须是**纯函数**；
 * 共享层不自己取时钟（宿主调 `transport.tick(dt)` / `advanceTo(t)`）。
 *
 * 当前状态：阶段 ① 空壳（T08 / T09 实现）。
 */
export {};
