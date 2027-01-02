/**
 * **读包路径**的单测（**只测纯逻辑那一半**：运动数据路径的收集）。
 *
 * ⚠️ **不许自己写解析器** → 这里只验证「运动二进制的键 = 包内相对路径」这条口径。
 */
import { describe, expect, it } from 'vitest';

import { collectMotionPaths } from '../src/material/load';

describe('collectMotionPaths', () => {
  it('按包里的顺序收集运动数据路径', () => {
    const pkg = {
      choreo: {
        tracks: [
          { member_id: 'a', kind: 'full', data: 'motion/a.bin' },
          { member_id: 'b', kind: 'root', data: 'motion/b.bin' },
        ],
      },
    };
    expect(collectMotionPaths(pkg)).toEqual(['motion/a.bin', 'motion/b.bin']);
  });

  it('重复路径只留一次', () => {
    const pkg = {
      choreo: {
        tracks: [
          { member_id: 'a', kind: 'full', data: 'motion/a.bin' },
          { member_id: 'b', kind: 'root', data: 'motion/a.bin' },
        ],
      },
    };
    expect(collectMotionPaths(pkg)).toEqual(['motion/a.bin']);
  });

  it('不是对象 / 没有 choreo → 空数组（不炸）', () => {
    expect(collectMotionPaths(null)).toEqual([]);
    expect(collectMotionPaths('x')).toEqual([]);
    expect(collectMotionPaths({})).toEqual([]);
    expect(collectMotionPaths({ choreo: {} })).toEqual([]);
  });

  it('非法的 data（不是非空字符串）→ 忽略', () => {
    const pkg = {
      choreo: {
        tracks: [
          { member_id: 'a', kind: 'full', data: 5 },
          { member_id: 'b', kind: 'root', data: '' },
          { member_id: 'c', kind: 'root', data: 'motion/c.bin' },
        ],
      },
    };
    expect(collectMotionPaths(pkg)).toEqual(['motion/c.bin']);
  });
});
