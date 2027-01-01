/**
 * **任务队列**（实施计划 §6.4：顶部折叠 + 作业卡片：stage 进度条 + 错误 + 重试 / 取消）。
 *
 * ⚠️ **凭据从哪来**：卡片上的「重试 / 取消」用的是**显式入口**与**普通回写**
 * → 凭据 = 作业行里的 `lease_epoch`（**原样带回** · 实施计划 §6.2）。
 */

import type { Job, JobStatusRules } from '../api/client';
import { toPlainText } from '../editor/plainText';
import { canCancel, canRetry } from './jobStatus';

interface Props {
  readonly jobs: readonly Job[];
  readonly collapsed: boolean;
  /** **后端给的**状态规则（唯一真相源 = 后端 · 审计 **BK4** · P3）。 */
  readonly rules: JobStatusRules;
  readonly onToggle: () => void;
  readonly onRetry: (job: Job) => void;
  readonly onCancel: (job: Job) => void;
}

/**
 * 任务队列面板。
 *
 * @param props 组件属性
 * @returns 组件
 */
export function JobQueue({ jobs, collapsed, rules, onToggle, onRetry, onCancel }: Props) {
  return (
    <section className="section">
      <button type="button" className="section__head" onClick={onToggle}>
        <span>任务队列（{jobs.length}）</span>
        <span>{collapsed ? '展开' : '折叠'}</span>
      </button>
      {collapsed ? null : (
        <div className="section__body">
          {jobs.map((job) => {
            const percent = Math.round(Math.max(0, Math.min(1, job.progress)) * 100);
            // ⚠️ **「可重试 / 可取消」由后端给的集合决定**（审计 **BK4** · P3）：
            // 前端**不许**自带作业状态字面量（自带 = 界面比后端宽 / 窄 = 各说各话）。
            const retryable = canRetry(job.status, rules);
            return (
              <article className="job" key={job.id}>
                <div className="job__head">
                  <span className="job__title">{job.title || job.id}</span>
                  <span className="job__meta">
                    {job.queue} · {job.status} · {job.stage}
                  </span>
                </div>
                <div className="job__bar">
                  <span style={{ width: percent + '%' }} />
                </div>
                <div className="job__meta">
                  {percent}% · 世代 {job.lease_epoch} · 更新于 {job.updated_at}
                  {job.material_id ? ' · 素材 ' + job.material_id : ''}
                </div>
                {job.error ? <div className="job__error">{toPlainText(job.error)}</div> : null}
                <div className="job__meta">
                  <button
                    type="button"
                    className="button"
                    disabled={!retryable}
                    onClick={() => onRetry(job)}
                  >
                    重试
                  </button>{' '}
                  <button
                    type="button"
                    className="button"
                    disabled={!canCancel(job.status, rules)}
                    onClick={() => onCancel(job)}
                  >
                    取消
                  </button>
                </div>
              </article>
            );
          })}
          {jobs.length === 0 ? <p className="job__meta">队列是空的。</p> : null}
        </div>
      )}
    </section>
  );
}
