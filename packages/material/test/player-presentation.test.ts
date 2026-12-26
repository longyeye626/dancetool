/**
 * **呈现与构图解析单测**（T08）—— `resolvePresentation` / `resolveFraming` / `ViewState`。
 *
 * ⚠️ **判据分型**（审计 S2）：
 *   · 本文件全部是**许可型 / 公式型**断言（不抛错，只比对值）；
 *   · **逐字段反例**：每个字段都测「用户设置了 → 用用户的」「没设置 → 用档位默认」。
 *
 * ⚠️ **颜色不许写死**：断言的是「解析结果 **等于调色板里的那一份**」
 *   （调色板在 `core/presentation.ts`）→ 渲染器里若写死色值，这条断言**不会**红，
 *   但门禁 ⑬ 的红线 grep 会红（两道门禁互补）。
 */
import { THEME_COLORS } from '@material/material/core/model';
import { describe, expect, it } from 'vitest';

import {
  resolveFraming,
  resolveFramingMode,
  resolvePresentation,
  type ResolvedPresentation,
} from '../src/player/presentation';
import { createViewState, type ViewState } from '../src/player/view-state';

/**
 * 造一个「什么都设过」的 ViewState（用来测「用户设置优先」）。
 *
 * @returns ViewState
 */
function explicitView(): ViewState {
  return createViewState({
    mirror: true,
    theme: 'light',
    figure: 'skeleton',
    background: 'blur',
    groundShadow: false,
    confidenceHighlight: true,
    confidenceThreshold: 0.8,
    showFacing: false,
  });
}

describe('呈现参数 · 单一真相源（审计 AD6 · P3）', () => {
  it('**`resolvePresentation` 不再输出 `interpolation`**（运行期的档位只认 transport）', () => {
    const presentation = resolvePresentation(createViewState(), 'mid');
    // ⚠️ 以前这里有一个**恒为 'none'** 的同名字段 → 两处真相源 → T09 会读错一边。
    expect('interpolation' in presentation).toBe(false);
  });
});

describe('ViewState · 「未设置」= undefined（交给 deviceTier 默认）', () => {
  it('新建时四个可选项都是 **undefined**（不是 false、不是某个值）', () => {
    const view = createViewState();
    expect(view.theme).toBeUndefined();
    expect(view.figure).toBeUndefined();
    expect(view.background).toBeUndefined();
    expect(view.groundShadow).toBeUndefined();
  });

  it('默认值：非镜像 / 不高亮 / 阈值 0.5 / 显示朝向', () => {
    const view = createViewState();
    expect(view.mirror).toBe(false);
    expect(view.confidenceHighlight).toBe(false);
    expect(view.confidenceThreshold).toBe(0.5);
    expect(view.showFacing).toBe(true);
  });

  it('set() 触发回调；改回 undefined = 回到「未设置」', () => {
    const view = createViewState();
    let count = 0;
    const off = view.on(() => {
      count += 1;
    });
    view.set({ theme: 'paper' });
    expect(view.theme).toBe('paper');
    expect(count).toBe(1);
    view.set({ theme: undefined });
    expect(view.theme).toBeUndefined();
    expect(count).toBe(2);
    off();
    view.set({ theme: 'dark' });
    expect(count).toBe(2);
  });
});

describe('resolvePresentation · 用户显式设置 > deviceTier 默认（**逐字段**）', () => {
  it('theme：用户设了用用户的，没设用档位默认', () => {
    expect(resolvePresentation(explicitView(), 'high').theme).toBe('light');
    expect(resolvePresentation(createViewState(), 'high').theme).toBe('dark');
    expect(resolvePresentation(createViewState(), 'low').theme).toBe('dark');
  });

  it('figure：用户设了用用户的，没设用档位默认', () => {
    expect(resolvePresentation(explicitView(), 'high').figure).toBe('skeleton');
    expect(resolvePresentation(createViewState(), 'high').figure).toBe('silhouette');
  });

  it('background：用户设了用用户的，没设用档位默认', () => {
    expect(resolvePresentation(explicitView(), 'high').background).toBe('blur');
    expect(resolvePresentation(createViewState(), 'high').background).toBe('none');
  });

  it('groundShadow：用户设了用用户的（含低档）；没设时低档关、中高档开', () => {
    expect(resolvePresentation(explicitView(), 'low').groundShadow).toBe(false);
    expect(resolvePresentation(createViewState(), 'low').groundShadow).toBe(false);
    expect(resolvePresentation(createViewState(), 'mid').groundShadow).toBe(true);
    expect(resolvePresentation(createViewState(), 'high').groundShadow).toBe(true);
    // 用户在低档显式打开 → **用户优先**（降级只对「没有用户设置」的项生效）。
    const lowWithShadow = createViewState({ groundShadow: true });
    expect(resolvePresentation(lowWithShadow, 'low').groundShadow).toBe(true);
  });

  it('mirror / showFacing / confidenceThreshold 直接取 ViewState（应用级设置）', () => {
    const resolved = resolvePresentation(explicitView(), 'high');
    expect(resolved.mirror).toBe(true);
    expect(resolved.showFacing).toBe(false);
    expect(resolved.confidenceThreshold).toBe(0.8);
    const plain = resolvePresentation(createViewState(), 'high');
    expect(plain.mirror).toBe(false);
    expect(plain.showFacing).toBe(true);
    expect(plain.confidenceThreshold).toBe(0.5);
  });

  it('confidenceHighlight：用户开了才亮；**低档强制关**（降级只能收紧）', () => {
    const on = createViewState({ confidenceHighlight: true });
    expect(resolvePresentation(on, 'high').confidenceHighlight).toBe(true);
    expect(resolvePresentation(on, 'mid').confidenceHighlight).toBe(true);
    expect(resolvePresentation(on, 'low').confidenceHighlight).toBe(false);
    expect(resolvePresentation(createViewState(), 'high').confidenceHighlight).toBe(false);
  });

  it('降级口径：低档简化人偶 + 少关节绘制；高档都不开', () => {
    const low = resolvePresentation(createViewState(), 'low');
    const mid = resolvePresentation(createViewState(), 'mid');
    const high = resolvePresentation(createViewState(), 'high');
    expect(low.simplifiedFigure).toBe(true);
    expect(low.omitLowConfidenceJoints).toBe(true);
    expect(mid.simplifiedFigure).toBe(false);
    expect(mid.omitLowConfidenceJoints).toBe(true);
    expect(high.simplifiedFigure).toBe(false);
    expect(high.omitLowConfidenceJoints).toBe(false);
  });

  it('线宽是**绝对 px**（逐档递增，不是视口比例）', () => {
    const low = resolvePresentation(createViewState(), 'low');
    const mid = resolvePresentation(createViewState(), 'mid');
    const high = resolvePresentation(createViewState(), 'high');
    expect(low.strokeWidthPx).toBe(3);
    expect(mid.strokeWidthPx).toBe(4);
    expect(high.strokeWidthPx).toBe(5);
    expect(Number.isInteger(high.strokeWidthPx)).toBe(true);
  });

  it('深度线索是**多层**（不是只靠其中一层）', () => {
    const resolved = resolvePresentation(createViewState(), 'high');
    expect([...resolved.depthCues]).toEqual(['painter', 'stroke_width', 'brightness', 'back_dim']);
  });

  it('颜色**来自调色板**（与主题一一对应；渲染器不写死）', () => {
    const dark = resolvePresentation(createViewState(), 'high');
    expect(dark.colors).toEqual(THEME_COLORS.dark);
    const paper = resolvePresentation(createViewState({ theme: 'paper' }), 'high');
    expect(paper.colors).toEqual(THEME_COLORS.paper);
    expect(paper.colors.left).not.toBe(paper.colors.right);
  });

  it('resolvePresentation 是**纯函数**（同输入 → 同输出，逐位相同）', () => {
    const view = explicitView();
    const first: ResolvedPresentation = resolvePresentation(view, 'mid');
    const second: ResolvedPresentation = resolvePresentation(view, 'mid');
    expect(JSON.stringify(second)).toBe(JSON.stringify(first));
  });
});

describe('resolveFraming · 构图（`实施方案.md` §4.6 · **逐字**）', () => {
  it('构图表：16:9 → 0.85 / 不 pad；9:16 → 0.52 / pad；1:1 → 0.72 / 不 pad', () => {
    expect(resolveFraming('16:9', 'high')).toEqual({
      aspect: '16:9',
      figureHeightRatio: 0.85,
      portraitPad: false,
    });
    expect(resolveFraming('9:16', 'high')).toEqual({
      aspect: '9:16',
      figureHeightRatio: 0.52,
      portraitPad: true,
    });
    expect(resolveFraming('1:1', 'high')).toEqual({
      aspect: '1:1',
      figureHeightRatio: 0.72,
      portraitPad: false,
    });
  });

  it('`auto` 被**解析成实际比例**并写回（不再返回 auto）', () => {
    const low = resolveFraming('auto', 'low');
    expect(low.aspect).toBe('9:16');
    const desktop = resolveFraming('auto', 'mid');
    expect(desktop.aspect).toBe('16:9');
    // 给了视口 → 按视口比例取**最接近**的一种。
    expect(resolveFraming('auto', 'mid', { width: 1000, height: 1000 }).aspect).toBe('1:1');
    expect(resolveFraming('auto', 'mid', { width: 1000, height: 2000 }).aspect).toBe('9:16');
    expect(resolveFraming('auto', 'mid', { width: 1600, height: 900 }).aspect).toBe('16:9');
  });

  it('构图**不随档位变**（表里的比例值与档位无关）', () => {
    for (const tier of ['low', 'mid', 'high'] as const) {
      expect(resolveFraming('16:9', tier).figureHeightRatio).toBe(0.85);
      expect(resolveFraming('9:16', tier).figureHeightRatio).toBe(0.52);
      expect(resolveFraming('1:1', tier).figureHeightRatio).toBe(0.72);
    }
  });

  it('构图模式：竖屏默认留白，横屏 / 方屏默认撑满', () => {
    expect(resolveFramingMode('auto', '9:16')).toBe('portrait_pad');
    expect(resolveFramingMode('auto', '16:9')).toBe('full');
    expect(resolveFramingMode('auto', '1:1')).toBe('full');
    expect(resolveFramingMode('full', '9:16')).toBe('full');
  });
});
