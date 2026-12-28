/**
 * **人偶面板**（实施计划 **T22** · 编辑台）。
 *
 * ⚠️ **出画必须走共享渲染器**（R10 / `AGENTS.md` §7.2「不得另写一套离屏渲染」）：
 *   本面板只提供**容器**；画布由 `@material/material/player` 挂进去。
 * ⚠️ **不在工具端另画人偶**（另画一份 = 两套渲染 → 工具所见 ≠ 用户所见）。
 */
interface Props {
  /** 画布容器的 ref 回调（**DOM 就位后**才建播放器）。 */
  readonly containerRef: (node: HTMLDivElement | null) => void;
}

/**
 * 人偶面板。
 *
 * @param props 组件属性
 * @returns 组件
 */
export function PlayerPane({ containerRef }: Props) {
  return (
    <section className="pane">
      <div className="pane__head">人偶（共享渲染器 · 与源视频同一个 t）</div>
      <div className="pane__stage" ref={containerRef} />
    </section>
  );
}
