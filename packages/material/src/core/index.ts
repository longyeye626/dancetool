/**
 * `@material/core` —— 共享数据层（类型 / 解析 / 轨道读写 / 骨架语义）。
 *
 * 红线（`AGENTS.md` §4）：本层**不得**出现 fetch / localStorage / Math.random /
 * performance.now / Date.now，也不得读时钟（时钟由宿主注入给 `@material/player`）。
 *
 * 当前状态：阶段 ① 空壳（T05 / T06 实现解析、轨道、朝向原语）。
 */
// 生成物：schema → TS 类型（T04 的产出；**禁止手改**，改 schema 后重新生成）。
// 导出它，类型才够得着 —— 本包的 exports 只暴露 `./core` 这一个入口。
export * from './material.types.js';
export {};
