/**
 * **时间轴面板**（实施计划 **T22** · 编辑台 · **本棒只读**）。
 *
 * ⚠️ **读什么一律从素材包读**（拍点 / downbeat / 8 拍组 / 段落 / point part / cue /
 *   队形变化点 / 低置信度段）→ 面板**不另找数据源**。
 * ⚠️ **帧号换算统一走共享层 `frameAt`**（计划 §7.10）→ 标记与播放头**同一口径**。
 * ⚠️ **本棒不拖拽**：拖拽 / 快捷键 / Undo 属 **T23**。
 */
import type { TimelineModel } from '../editor/timeline-model';

interface Props {
  /** 时间轴模型（**由包读出**）。 */
  readonly model: TimelineModel;
  /** 当前**全局帧号**（播放头）。 */
  readonly frame: number;
}

/**
 * 把帧号换算成**百分比**（轨上的位置）。
 *
 * @param frame 全局帧号
 * @param frameCount 总帧数
 * @returns 百分比（0 ~ 100）
 */
function percentOf(frame: number, frameCount: number): number {
  if (frameCount <= 0) return 0;
  return (frame / frameCount) * 100;
}

/**
 * 时间轴面板。
 *
 * @param props 组件属性
 * @returns 组件
 */
export function TimelinePane({ model, frame }: Props) {
  const count = model.frameCount;
  return (
    <section className="pane">
      <div className="pane__head">时间轴（只读 · 拖拽属 T23）</div>
      <div className="timeline">
        <div className="timeline__row timeline__row--beats">
          {model.beats.map((beat) => (
            <span
              key={`beat-${beat.frame}`}
              className="timeline__tick"
              style={{ left: `${percentOf(beat.frame, count)}%` }}
            />
          ))}
          {model.downbeats.map((beat) => (
            <span
              key={`down-${beat.frame}`}
              className="timeline__tick timeline__tick--down"
              style={{ left: `${percentOf(beat.frame, count)}%` }}
            />
          ))}
        </div>
        <div className="timeline__row">
          {model.eightCounts.map((group) => (
            <span
              key={`eight-${group.index}`}
              className="timeline__band timeline__band--eight"
              style={{
                left: `${percentOf(group.startFrame, count)}%`,
                width: `${Math.max(0, percentOf(group.endFrame, count) - percentOf(group.startFrame, count))}%`,
              }}
            >
              {group.index}
            </span>
          ))}
          {model.sections.map((section) => (
            <span
              key={`section-${section.label}-${section.startFrame}`}
              className="timeline__band timeline__band--section"
              style={{
                left: `${percentOf(section.startFrame, count)}%`,
                width: `${Math.max(0, percentOf(section.endFrame, count) - percentOf(section.startFrame, count))}%`,
              }}
            >
              {section.name ?? section.label}
            </span>
          ))}
          {model.pointPart === null ? null : (
            <span
              className="timeline__band timeline__band--point"
              style={{
                left: `${percentOf(model.pointPart.startFrame, count)}%`,
                width: `${Math.max(
                  0,
                  percentOf(model.pointPart.endFrame, count) -
                    percentOf(model.pointPart.startFrame, count),
                )}%`,
              }}
            >
              招牌动作
            </span>
          )}
          {model.lowConfidence.map((span) => (
            <span
              key={`low-${span.memberId}-${span.startFrame}`}
              className="timeline__band timeline__band--low"
              style={{
                left: `${percentOf(span.startFrame, count)}%`,
                width: `${Math.max(
                  0,
                  percentOf(span.endFrame, count) - percentOf(span.startFrame, count),
                )}%`,
              }}
            />
          ))}
        </div>
        <div className="timeline__row timeline__row--events">
          {model.cues.map((cue) => (
            <span
              key={`cue-${cue.frame}-${cue.type}`}
              className="timeline__marker timeline__marker--cue"
              style={{ left: `${percentOf(cue.frame, count)}%` }}
              title={cue.note ?? cue.type}
            />
          ))}
          {model.formationEvents.map((event) => (
            <span
              key={`formation-${event.frame}`}
              className="timeline__marker timeline__marker--formation"
              style={{ left: `${percentOf(event.frame, count)}%` }}
              title={event.note ?? '队形变化'}
            />
          ))}
        </div>
        <div className="timeline__playhead" style={{ left: `${percentOf(frame, count)}%` }} />
      </div>
      <div className="timeline__legend">
        <span>拍点</span>
        <span>强拍</span>
        <span>8 拍组</span>
        <span>段落</span>
        <span>招牌动作</span>
        <span>提示点</span>
        <span>队形变化</span>
        <span>低置信度</span>
        <span className="timeline__note">共 {model.beats.length} 拍 · {model.eightCounts.length} 个 8 拍组</span>
      </div>
    </section>
  );
}
