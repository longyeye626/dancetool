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
  describeDecisionDetail,
  resolveEditFields,
  type Candidate,
  type CandidateEdits,
  type CandidateEditKeyMap,
  type CollectedDecidedCandidates,
} from '../editor/candidates';
import { toPlainText } from '../editor/plainText';

interface Props {
  /** 候选列表（**真实数据** · 从后端取）。 */
  readonly candidates: readonly Candidate[];
  /** **认不认得**的类别（**如实报出来**，不静默丢）。 */
  readonly unknownKinds?: readonly string[];
  /**
   * **每个类别支持哪些改稿键**（**后端给的那一份** · 审计 **CA1 · P3**）。
   *
   * ⚠️ **前端不许自带一份**：后端**按类别限制**可改的键 → 前端不知道
   * → 界面上给出的操作**必被 422 拒**（例：给 8 拍组填「备注」）
   * → 另一头「8 拍组改 `end`」在界面上**根本不可达**。
   * → 所以这里**只按后端给的清单渲染**：清单里没有的字段**根本不出现**
   * （而不是提交后才被拒）。
   */
  readonly editKeys: CandidateEditKeyMap;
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
  /** 改后的结束（**秒** · 文本）。 */
  readonly end: string;
  /** 改后的备注（文本）。 */
  readonly note: string;
}

/** **一个空表单**（三个字段都空）。 */
function emptyEditForm(): EditForm {
  return { start: '', end: '', note: '' };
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
  editKeys,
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

  /**
   * 把改稿输入**解析**成载荷（**空输入 = 不改**）。
   *
   * ⚠️ **只产出后端允许的键**（审计 **CA1 · P3**）：这个类别不支持的键
   * → **连输入框都不出现** → 这里也**不可能**产出它 → 界面**不会**给出
   * 「必被 422 拒」的操作。
   */
  const editsOf = (candidate: Candidate): CandidateEdits => {
    const form = forms[candidate.id];
    if (form === undefined) return {};
    const allowed = resolveEditFields(candidate.kind, editKeys).fields;
    const edits: {
      start?: number;
      end?: number;
      note?: string;
    } = {};
    const trimmedStart = form.start.trim();
    if (trimmedStart !== '' && allowed.includes('start')) {
      const parsed = Number(trimmedStart);
      if (!Number.isFinite(parsed)) {
        throw new Error(`候选 ${candidate.id} 的起始秒数不合法：${form.start}`);
      }
      edits.start = parsed;
    }
    const trimmedEnd = form.end.trim();
    if (trimmedEnd !== '' && allowed.includes('end')) {
      const parsed = Number(trimmedEnd);
      if (!Number.isFinite(parsed)) {
        throw new Error(`候选 ${candidate.id} 的结束秒数不合法：${form.end}`);
      }
      edits.end = parsed;
    }
    const trimmedNote = form.note.trim();
    if (trimmedNote !== '' && allowed.includes('note')) edits.note = trimmedNote;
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
            // ⚠️ **按类别决定渲染哪些字段**（审计 **CA1 · P3**）：
            //   **后端给的那份清单**说了算 → 不支持的字段**根本不出现**
            //   （而不是提交后才被 422 拒）。
            const editable = resolveEditFields(candidate.kind, editKeys);
            const setField = (field: 'start' | 'end' | 'note', value: string): void => {
              setForms((current) => ({
                ...current,
                [candidate.id]: {
                  ...(current[candidate.id] ?? emptyEditForm()),
                  [field]: value,
                },
              }));
            };
            return (
              <li key={candidate.id} className="candidates__item">
                <span className="candidates__label">
                  {candidate.label} · {candidate.start.toFixed(2)}s
                </span>
                <span className="candidates__reason">{toPlainText(candidate.reason)}</span>
                {editable.fields.includes('start') ? (
                  <label className="candidates__edit">
                    起始（秒）
                    <input
                      type="number"
                      step="0.01"
                      min="0"
                      value={form?.start ?? ''}
                      placeholder={String(candidate.start)}
                      onChange={(event) => {
                        setField('start', event.target.value);
                      }}
                    />
                  </label>
                ) : null}
                {editable.fields.includes('end') ? (
                  <label className="candidates__edit">
                    结束（秒）
                    <input
                      type="number"
                      step="0.01"
                      min="0"
                      value={form?.end ?? ''}
                      placeholder={String(candidate.end)}
                      onChange={(event) => {
                        setField('end', event.target.value);
                      }}
                    />
                  </label>
                ) : null}
                {editable.fields.includes('note') ? (
                  <label className="candidates__edit">
                    备注
                    <input
                      type="text"
                      value={form?.note ?? ''}
                      onChange={(event) => {
                        setField('note', event.target.value);
                      }}
                    />
                  </label>
                ) : null}
                <button
                  type="button"
                  className="button"
                  onClick={(event) => {
                    onAccept(candidate, elapsedOf(candidate, event.timeStamp));
                  }}
                >
                  接受
                </button>
                {editable.canEdit ? (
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
                ) : null}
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
            {[...decided.accepted, ...decided.rejected].map((item) => {
              // ⚠️ **明细那一行**（审计 **CE1 · P2** / **CD5 · P2**）：
              //   人工备注 · 改前 / 改后的区间 · 说明（**为什么没写进包**）
              //   → 没有就**不显示**（老素材的留痕里没有这些字段）。
              const detail = describeDecisionDetail(item);
              return (
                <li key={item.id} className="candidates__item candidates__item--decided">
                  <span className="candidates__label">
                    {item.label} · {item.start.toFixed(2)}s
                  </span>
                  <span className="candidates__reason">{toPlainText(describeDecision(item))}</span>
                  {detail === '' ? null : (
                    <span className="candidates__reason">{toPlainText(detail)}</span>
                  )}
                </li>
              );
            })}
          </ul>
        </details>
      ) : null}
    </section>
  );
}
