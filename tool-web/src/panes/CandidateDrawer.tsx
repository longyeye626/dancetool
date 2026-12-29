/**
 * **候选抽屉**（实施计划 **T26** · 阶段 ⑦ · 候选确认闭环）。
 *
 * ⚠️ **候选不是权威值**：机器给候选，**人只确认**（`AGENTS.md` §7.2）
 *   → 「接受 / 改后接受 / 拒绝」都是**人的动作** → **候选不许自动变成正式标注**。
 *
 * ⚠️ **三个动作**（计划 §10.2）：
 *   ① **接受** → 按候选原值写回包；
 *   ② **改后接受** → 按**人工改过的值**写回包；
 *   ③ **拒绝** → **不写包** + 记进 `rejected` 列表（**不许**下次又冒出来）。
 *
 * ⚠️ **每次决策都记耗时**（计划 §10.3 的验收指标：人工耗时）
 *   → 时钟**只用 rAF 回调的 `timestamp` 与 DOM 事件的 `timeStamp`**
 *   （都是 **DOMHighResTimeStamp** · 同一个 time origin）
 *   → **不许** `performance.now()` / `Date.now()`（门禁 ⑬ 的「时钟 / 累加」禁令）。
 *
 * ⚠️ **本仓没有 jsdom** → 组件本体渲染不出来 → 可测的那一半在
 *   `editor/candidates.ts`（**纯函数**）。
 */
import { useEffect, useRef, useState } from 'react';

import {
  computeElapsedMs,
  describeDecision,
  type Candidate,
  type CandidateEdits,
  type CollectedDecidedCandidates,
} from '../editor/candidates';

interface Props {
  /** 候选列表（**真实数据** · 从后端取）。 */
  readonly candidates: readonly Candidate[];
  /** **认不认得**的类别（**如实报出来**，不静默丢）。 */
  readonly unknownKinds?: readonly string[];
  /**
   * **已处理**的候选（已接受 / 已拒绝）。
   *
   * ⚠️ **为什么要有这一段**（审计 **BZ8 · P3**）：「这条被人处理过没有」
   *   **只存在于**后端返回的已接受 / 已拒绝两段里 → 前端**不画**它
   *   → 标注员**查不到**自己处理过什么 → 「拒绝过的不许再冒出来」
   *   **在界面上不可验证**。
   */
  readonly decided?: CollectedDecidedCandidates;
  /** 接受（按候选原值写回）。 */
  readonly onAccept: (candidate: Candidate, elapsedMs: number) => void;
  /** 改后接受（按人工改过的值写回）。 */
  readonly onAcceptEdited: (
    candidate: Candidate,
    edits: CandidateEdits,
    elapsedMs: number,
  ) => void;
  /** 拒绝（不写包 · 记进 rejected 列表）。 */
  readonly onReject: (candidate: Candidate, elapsedMs: number) => void;
}

/** 一条候选的**改稿输入**（**原始文本** · 解析在点按钮时做）。 */
interface EditForm {
  /** 改后的起始（**秒** · 文本）。 */
  readonly start: string;
  /** 改后的备注（文本）。 */
  readonly note: string;
}

/**
 * 候选抽屉。
 *
 * @param props 组件属性
 * @returns 组件
 */
export function CandidateDrawer({
  candidates,
  unknownKinds,
  decided,
  onAccept,
  onAcceptEdited,
  onReject,
}: Props) {
  /** **进入界面**的时刻（**毫秒** · rAF 时间戳 · 按候选 id 记）。 */
  const shownAt = useRef(new Map<string, number>());
  /** 改稿输入（按候选 id 记）。 */
  const [forms, setForms] = useState<Record<string, EditForm>>({});

  // ⚠️ **盖「进入界面」的时刻**：用 **rAF 的 timestamp**（不许读系统时钟）。
  useEffect(() => {
    if (candidates.length === 0) return;
    const handle = window.requestAnimationFrame((timestampMs: number) => {
      for (const candidate of candidates) {
        if (!shownAt.current.has(candidate.id)) {
          shownAt.current.set(candidate.id, timestampMs);
        }
      }
    });
    return () => {
      window.cancelAnimationFrame(handle);
    };
  }, [candidates]);

  /** 某条候选的耗时（**毫秒** · 没盖过戳就用事件自己的时刻）。 */
  const elapsedOf = (candidate: Candidate, eventTimeStampMs: number): number =>
    computeElapsedMs(shownAt.current.get(candidate.id) ?? eventTimeStampMs, eventTimeStampMs);

  /** 把改稿输入**解析**成载荷（**空输入 = 不改**）。 */
  const editsOf = (candidate: Candidate): CandidateEdits => {
    const form = forms[candidate.id];
    if (form === undefined) return {};
    const edits: {
      start?: number;
      note?: string;
    } = {};
    const trimmedStart = form.start.trim();
    if (trimmedStart !== '') {
      const parsed = Number(trimmedStart);
      if (!Number.isFinite(parsed)) {
        throw new Error(`候选 ${candidate.id} 的起始秒数不合法：${form.start}`);
      }
      edits.start = parsed;
    }
    const trimmedNote = form.note.trim();
    if (trimmedNote !== '') edits.note = trimmedNote;
    return edits;
  };

  return (
    <section className="pane pane--candidates">
      <div className="pane__head">候选（人工确认 · 接受 / 改后接受 / 拒绝）</div>
      {unknownKinds !== undefined && unknownKinds.length > 0 ? (
        <p className="pane__note">
          ⚠️ 有 {unknownKinds.length} 类候选本版还不认识（{unknownKinds.join('、')}）
          —— 已如实报出，**没有**静默丢掉。
        </p>
      ) : null}
      {candidates.length === 0 ? (
        <p className="pane__note">暂无候选（这一条素材没跑过候选生成，或都已处理）。</p>
      ) : (
        <ul className="candidates">
          {candidates.map((candidate) => {
            const form = forms[candidate.id];
            return (
              <li key={candidate.id} className="candidates__item">
                <span className="candidates__label">
                  {candidate.label} · {candidate.start.toFixed(2)}s
                </span>
                <span className="candidates__reason">{candidate.reason}</span>
                <label className="candidates__edit">
                  起始（秒）
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    value={form?.start ?? ''}
                    placeholder={String(candidate.start)}
                    onChange={(event) => {
                      const value = event.target.value;
                      setForms((current) => ({
                        ...current,
                        [candidate.id]: {
                          start: value,
                          note: current[candidate.id]?.note ?? '',
                        },
                      }));
                    }}
                  />
                </label>
                <label className="candidates__edit">
                  备注
                  <input
                    type="text"
                    value={form?.note ?? ''}
                    onChange={(event) => {
                      const value = event.target.value;
                      setForms((current) => ({
                        ...current,
                        [candidate.id]: {
                          start: current[candidate.id]?.start ?? '',
                          note: value,
                        },
                      }));
                    }}
                  />
                </label>
                <button
                  type="button"
                  className="button"
                  onClick={(event) => {
                    onAccept(candidate, elapsedOf(candidate, event.timeStamp));
                  }}
                >
                  接受
                </button>
                <button
                  type="button"
                  className="button"
                  onClick={(event) => {
                    onAcceptEdited(
                      candidate,
                      editsOf(candidate),
                      elapsedOf(candidate, event.timeStamp),
                    );
                  }}
                >
                  改后接受
                </button>
                <button
                  type="button"
                  className="button"
                  onClick={(event) => {
                    onReject(candidate, elapsedOf(candidate, event.timeStamp));
                  }}
                >
                  拒绝
                </button>
              </li>
            );
          })}
        </ul>
      )}
      {decided !== undefined && decided.count > 0 ? (
        <details className="candidates__decided">
          <summary>已处理 {decided.count} 条（展开看明细）</summary>
          <ul className="candidates">
            {[...decided.accepted, ...decided.rejected].map((item) => (
              <li key={item.id} className="candidates__item candidates__item--decided">
                <span className="candidates__label">
                  {item.label} · {item.start.toFixed(2)}s
                </span>
                <span className="candidates__reason">{describeDecision(item)}</span>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </section>
  );
}
