/**
 * **数据面文案 → 纯文本**（实施计划 **§11** · 阶段 ⑦ / ⑧ · **审计 CE2 · P3**）。
 *
 * ⚠️ **判据分型**：
 * · 「**成对**的 `**` → 剥掉」= **拒绝型**（星号**不许**裸露给用户看）；
 * · 「**落单**的 `**` → 保留」= **许可型**（正文里字面的星号**不许**被吃掉）；
 * · 「三个渲染点**都**走这一个函数」= **拒绝型**（漏一处 = 那一处仍会裸露星号）。
 */

import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import { toPlainText } from '../src/editor/plainText';

const TOOL_WEB_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const CANDIDATE_DRAWER_TS = resolve(TOOL_WEB_ROOT, 'src', 'panes', 'CandidateDrawer.tsx');
const EDITOR_VIEW_TS = resolve(TOOL_WEB_ROOT, 'src', 'views', 'EditorView.tsx');
const JOB_QUEUE_TS = resolve(TOOL_WEB_ROOT, 'src', 'app', 'JobQueue.tsx');

describe('数据面文案的纯文本兜底（审计 CE2 · P3）', () => {
  it('**成对**的 `**` → 剥掉（拒绝型 · 审计方实测的那 21 处）', () => {
    expect(toPlainText('写进 **choreo.formation_events[]**（包内唯一合法位置）')).toBe(
      '写进 choreo.formation_events[]（包内唯一合法位置）',
    );
    expect(toPlainText('拒绝 → 记进 rejected 列表（**不许**下次又冒出来）')).toBe(
      '拒绝 → 记进 rejected 列表（不许下次又冒出来）',
    );
  });

  it('**多组**成对的 `**` → 全剥（拒绝型）', () => {
    expect(toPlainText('**甲** 与 **乙**')).toBe('甲 与 乙');
  });

  it('**没有** `**` → 原样返回（许可型）', () => {
    expect(toPlainText('素材没有登记内容类型（source.kind）→ 无从组包')).toBe(
      '素材没有登记内容类型（source.kind）→ 无从组包',
    );
  });

  it('**落单**的 `**` → **保留**（许可型 · 正文里字面的星号不许被吃掉）', () => {
    expect(toPlainText('a ** b')).toBe('a ** b');
    expect(toPlainText('**a')).toBe('**a');
  });

  it('空串 → 空串（许可型）', () => {
    expect(toPlainText('')).toBe('');
  });

  it('**别的** markdown 语法**不解释**（不许写成 markdown 解析器）', () => {
    expect(toPlainText('# 标题')).toBe('# 标题');
    expect(toPlainText('*斜体*')).toBe('*斜体*');
  });
});

describe('三个渲染点的源码级守门（审计 CE2 · P3 · 漏一处就裸露星号）', () => {
  it('候选抽屉：候选理由 / 已处理明细 / 明细 → **都**走清洗', () => {
    const source = readFileSync(CANDIDATE_DRAWER_TS, 'utf8');
    expect(source).toContain('toPlainText(candidate.reason)');
    expect(source).toContain('toPlainText(describeDecision(item))');
    expect(source).toContain('toPlainText(detail)');
  });

  it('编辑台：提示 / 报错 → **都**走清洗', () => {
    const source = readFileSync(EDITOR_VIEW_TS, 'utf8');
    expect(source).toContain('toPlainText(notice)');
    expect(source).toContain('toPlainText(error)');
  });

  it('作业队列：作业错误 → **走清洗**', () => {
    const source = readFileSync(JOB_QUEUE_TS, 'utf8');
    expect(source).toContain('toPlainText(job.error)');
  });
});