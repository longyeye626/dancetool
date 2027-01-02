/**
 * **URL 参数解析**的单测（纯函数）。
 */
import { describe, expect, it } from 'vitest';

import { DEFAULT_APP_PARAMS, parseAppParams } from '../src/app/params';

describe('parseAppParams', () => {
  it('空 query → 默认值', () => {
    const params = parseAppParams('');
    expect(params.material).toBe(DEFAULT_APP_PARAMS.material);
    expect(params.base).toBe('/materials');
    expect(params.form).toBe('both');
    expect(params.camera).toBe('front');
    expect(params.tier).toBe('mid');
    expect(params.mirror).toBe(false);
    expect(params.parity).toBe(false);
    expect(params.cues).toEqual(['painter', 'stroke_width', 'brightness', 'back_dim']);
  });

  it('合法值原样取用', () => {
    const params = parseAppParams(
      '?material=v1-full&form=skeleton&camera=side&tier=high&frame=15&width=540&height=960&mirror=1&parity=1',
    );
    expect(params.material).toBe('v1-full');
    expect(params.form).toBe('skeleton');
    expect(params.camera).toBe('side');
    expect(params.tier).toBe('high');
    expect(params.frame).toBe(15);
    expect(params.width).toBe(540);
    expect(params.height).toBe(960);
    expect(params.mirror).toBe(true);
    expect(params.parity).toBe(true);
  });

  it('非法枚举值 → 回落默认值（不抛错）', () => {
    const params = parseAppParams('?form=zzz&camera=nowhere&tier=ultra');
    expect(params.form).toBe(DEFAULT_APP_PARAMS.form);
    expect(params.camera).toBe(DEFAULT_APP_PARAMS.camera);
    expect(params.tier).toBe(DEFAULT_APP_PARAMS.tier);
  });

  it('非法整数 → 回落默认值', () => {
    const params = parseAppParams('?frame=-3&width=abc');
    expect(params.frame).toBe(DEFAULT_APP_PARAMS.frame);
    expect(params.width).toBe(DEFAULT_APP_PARAMS.width);
  });

  it('cues=none → 一层都不开', () => {
    expect(parseAppParams('?cues=none').cues).toEqual([]);
  });

  it('cues= 子集 → 只留那几层（其余忽略）', () => {
    expect(parseAppParams('?cues=painter,brightness,nope').cues).toEqual([
      'painter',
      'brightness',
    ]);
  });
});
