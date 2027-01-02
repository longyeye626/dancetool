/**
 * **8 拍显示条**（移动优先：横向可滚动 · 当前拍高亮 · 拍号可见）。
 *
 * ⚠️ **数据来自包的顶层 `beats` 块**（`beats.beats[]` / `downbeats[]` / `eight_counts[]`）
 *   —— **不许**在产品端另算一套节拍（那会让产品端与工具端各认一份拍）。
 */
import type { ReactElement } from 'react';

import type { EightCountView } from './eight-count';

/** 8 拍显示条的属性。 */
export interface EightCountStripProps {
  /** 各组的展示态。 */
  readonly views: readonly EightCountView[];
}

/**
 * 8 拍显示条。
 *
 * @param props 属性
 * @returns 元素
 */
export function EightCountStrip(props: EightCountStripProps): ReactElement {
  if (props.views.length === 0) {
    return <p className="eight-empty">这个素材没有 8 拍分组（按拍网格看）。</p>;
  }
  return (
    <div className="eight-strip" role="list" aria-label="8 拍分组">
      {props.views.map((view) => (
        <div
          key={view.index}
          className={view.current ? 'eight-group eight-group-current' : 'eight-group'}
          role="listitem"
          aria-current={view.current ? 'true' : undefined}
        >
          <span className="eight-group-index">组 {view.index}</span>
          <ol className="eight-beats">
            {Array.from({ length: view.beatCount }, (_, offset) => {
              const beatNumber = offset + 1;
              const active = view.current && view.beatNumber === beatNumber;
              return (
                <li
                  key={beatNumber}
                  className={active ? 'eight-beat eight-beat-current' : 'eight-beat'}
                  aria-current={active ? 'true' : undefined}
                >
                  {beatNumber}
                </li>
              );
            })}
          </ol>
        </div>
      ))}
    </div>
  );
}
