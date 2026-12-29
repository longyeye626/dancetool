/**
 * **候选抽屉**（实施计划 **T23** · 标注台 · 计划 §7.7）—— **接口占位**。
 *
 * ⚠️ **候选生成属 T26**（计划 §7.7：「本阶段先把抽屉与数据读通，阶段 ⑦ 再接生成逻辑」）
 *   → 本组件**只**把**抽屉 / 动作 / 挂载点**接通；候选列表今天是空的。
 * ⚠️ **为什么空着而不是编几个**：编出来的候选**看起来能用**
 *   → 标注员会拿它当真的 → **错了还不报错**。
 */
import type { Candidate } from '../editor/candidates';

interface Props {
  /** 候选列表（**今天恒为空** —— 生成逻辑属 T26）。 */
  readonly candidates: readonly Candidate[];
  /** 接受。 */
  readonly onAccept: (candidate: Candidate) => void;
  /** 改后接受。 */
  readonly onAcceptEdited: (candidate: Candidate) => void;
  /** 拒绝。 */
  readonly onReject: (candidate: Candidate) => void;
}

/**
 * 候选抽屉。
 *
 * @param props 组件属性
 * @returns 组件
 */
export function CandidateDrawer({ candidates, onAccept, onAcceptEdited, onReject }: Props) {
  return (
    <section className="pane pane--candidates">
      <div className="pane__head">候选（生成逻辑属 T26 · 本棒只接通接口）</div>
      {candidates.length === 0 ? (
        <p className="pane__note">暂无候选（候选生成属 T26）。</p>
      ) : (
        <ul className="candidates">
          {candidates.map((candidate) => (
            <li key={candidate.id} className="candidates__item">
              <span className="candidates__label">{candidate.label}</span>
              <button
                type="button"
                className="button"
                onClick={() => {
                  onAccept(candidate);
                }}
              >
                接受
              </button>
              <button
                type="button"
                className="button"
                onClick={() => {
                  onAcceptEdited(candidate);
                }}
              >
                改后接受
              </button>
              <button
                type="button"
                className="button"
                onClick={() => {
                  onReject(candidate);
                }}
              >
                拒绝
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
