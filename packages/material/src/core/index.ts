/**
 * `@material/core` —— 共享数据层（类型 / 解析 / 轨道读写 / 骨架语义）。
 *
 * 红线（`AGENTS.md` §4）：本层**不得**出现 fetch / localStorage / Math.random /
 * performance.now / Date.now，也不得读时钟（时钟由宿主注入给 `@material/player`）。
 *
 * 当前状态：阶段 ① 空壳（T05 / T06 实现解析、轨道、朝向原语）。
 */
export {};
