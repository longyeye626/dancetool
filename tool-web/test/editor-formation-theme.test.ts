/**
 * **队形图的呈现参数与底色**（实施计划 **§11** · 阶段 ⑧ / ⑨ · **审计 CB2 · P3**）。
 *
 * ⚠️ **判据分型**：
 * · 「底色**取自调色板**（**不许写死**）」= **拒绝型**；
 * · 「导出端与工具端**同一份推导**」= **拒绝型**（分叉 = 两张不同的图 · **不报错**）；
 * · 「CSS 里**不许**再写死黑底」= **拒绝型**（黑底 + 纸底的图 = 首帧闪黑 · 且分叉）。
 */

import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { THEME_COLORS } from '@material/material/core/model';

import { describe, expect, it } from 'vitest';

import {
  FORMATION_THEME,
  resolveFormationThemePresentation,
} from '../src/editor/formationTheme';

const TOOL_WEB_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const EXPORT_MAIN_TS = resolve(TOOL_WEB_ROOT, 'src', 'export', 'main.ts');
const EDITOR_VIEW_TS = resolve(TOOL_WEB_ROOT, 'src', 'views', 'EditorView.tsx');
const FORMATION_PANE_TS = resolve(TOOL_WEB_ROOT, 'src', 'panes', 'FormationPane.tsx');
const EDITOR_CSS = resolve(TOOL_WEB_ROOT, 'src', 'app', 'editor.css');

describe('队形图的主题推导（审计 CB2 · P3）', () => {
  it('主题 = `paper`（分享卡片要在白底上**看得见**）', () => {
    expect(FORMATION_THEME).toBe('paper');
  });

  it('**底色取自调色板**（拒绝型 · 不许写死色值）', () => {
    const theme = resolveFormationThemePresentation();
    expect(theme.background).toBe(THEME_COLORS.paper.background);
    expect(theme.presentation.colors).toBe(THEME_COLORS.paper);
  });

  it('呈现参数与底色**成对**（许可型 · 少了底色就会退回透明底）', () => {
    const theme = resolveFormationThemePresentation();
    expect(typeof theme.background).toBe('string');
    expect(theme.background.length).toBeGreaterThan(0);
    expect(theme.presentation.fontSizePx).toBeGreaterThan(0);
    expect(theme.presentation.strokeWidthPx).toBeGreaterThan(0);
  });

  it('**两次调用结果一致**（许可型 · 纯函数）', () => {
    expect(resolveFormationThemePresentation()).toEqual(resolveFormationThemePresentation());
  });
});

describe('两端同源的源码级守门（审计 CB2 · P3 · 分叉 = 两张不同的图）', () => {
  it('导出端与工具端**都**调**同一个**推导函数', () => {
    expect(readFileSync(EXPORT_MAIN_TS, 'utf8')).toContain('resolveFormationThemePresentation()');
    expect(readFileSync(EDITOR_VIEW_TS, 'utf8')).toContain('resolveFormationThemePresentation()');
  });

  it('导出端把底色**传给** `drawFormation`', () => {
    expect(readFileSync(EXPORT_MAIN_TS, 'utf8')).toContain('background: formationTheme.background');
  });

  it('工具端把底色**传给**队形图面板 → 面板**传给** `drawFormation`', () => {
    expect(readFileSync(EDITOR_VIEW_TS, 'utf8')).toContain('background={formationTheme.background}');
    expect(readFileSync(FORMATION_PANE_TS, 'utf8')).toContain('background,');
  });

  it('`.formation__canvas` 的 CSS 里**不许**再写死底色（审计 CB2 · P3）', () => {
    // ⚠️ **只查这一条规则**：别的黑底（源视频 / 3D 舞台）**本来就该是黑的** → 不许误伤。
    const css = readFileSync(EDITOR_CSS, 'utf8');
    const block = css.match(/\.formation__canvas\s*\{[^}]*\}/u)?.[0] ?? '';
    expect(block).not.toBe('');
    expect(block).not.toMatch(/#[0-9a-fA-F]{3,6}/u);
  });
});