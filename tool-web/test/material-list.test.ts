/**
 * **素材库筛选与排序的纯逻辑单测**（T21 · 实施计划 §6.4）。
 *
 * ⚠️ **判据分型**：
 * · 「筛掉不匹配的」= **拒绝型**（反例：把筛选去掉 → 变红）；
 * · 「最近更新在前」= **许可型**（排序规则本身）+ 同刻**确定**（不许靠偶然次序）。
 */

import { describe, expect, it } from 'vitest';

import {
  canExport,
  filterMaterials,
  sortByUpdatedAt,
  type MaterialRow,
} from '../src/app/materialList';

/**
 * **后端给的**可导出状态集合（唯一真相源 = 后端 · 审计 **BI5**）。
 *
 * ⚠️ **这里抄一份只是「测试样本」**：运行期前端**从端点取**（不自带清单）
 * → 这份样本的作用是**证明判定逻辑是集合驱动的**（换个集合 → 结论跟着变）。
 */
const EXPORTABLE: readonly string[] = ['reviewed', 'exported'];

const ROWS: readonly MaterialRow[] = [
  {
    id: 'alpha__fancam__edit01',
    song: 'Alpha',
    artist: 'A团',
    version_type: 'fancam',
    status: 'draft',
    updated_at: '2026-12-27T10:00:00+00:00',
  },
  {
    id: 'beta__music_show__edit02',
    song: 'Beta',
    artist: null,
    version_type: 'music_show',
    status: 'reviewed',
    updated_at: '2026-12-28T10:00:00+00:00',
  },
  {
    id: 'gamma__fancam__edit03',
    song: 'Gamma',
    artist: 'C团',
    version_type: 'fancam',
    status: 'published',
    updated_at: '2026-12-26T10:00:00+00:00',
  },
];

describe('素材库的筛选', () => {
  it('按状态筛', () => {
    const found = filterMaterials(ROWS, { status: 'reviewed', versionType: '', query: '' });
    expect(found.map((row) => row.id)).toEqual(['beta__music_show__edit02']);
  });

  it('按版本筛', () => {
    const found = filterMaterials(ROWS, { status: '', versionType: 'fancam', query: '' });
    expect(found.map((row) => row.id)).toEqual(['alpha__fancam__edit01', 'gamma__fancam__edit03']);
  });

  it('按关键词筛（id / 歌名 / 艺人 都认）', () => {
    expect(
      filterMaterials(ROWS, { status: '', versionType: '', query: 'gamma' }).map((row) => row.id),
    ).toEqual(['gamma__fancam__edit03']);
    expect(
      filterMaterials(ROWS, { status: '', versionType: '', query: 'A团' }).map((row) => row.id),
    ).toEqual(['alpha__fancam__edit01']);
    expect(
      filterMaterials(ROWS, { status: '', versionType: '', query: 'beta' }).map((row) => row.id),
    ).toEqual(['beta__music_show__edit02']);
  });

  it('条件是「与」的关系', () => {
    const found = filterMaterials(ROWS, {
      status: 'published',
      versionType: 'music_show',
      query: '',
    });
    expect(found).toEqual([]);
  });
});

describe('素材库的排序（最近更新在前）', () => {
  it('新的在前', () => {
    const sorted = sortByUpdatedAt(ROWS);
    expect(sorted.map((row) => row.id)).toEqual([
      'beta__music_show__edit02',
      'alpha__fancam__edit01',
      'gamma__fancam__edit03',
    ]);
  });

  it('同刻 → 按 id 兜底（**确定**，不靠偶然次序）', () => {
    const same: readonly MaterialRow[] = [
      { ...ROWS[0]!, id: 'b__x__edit01' },
      { ...ROWS[0]!, id: 'a__x__edit01' },
    ];
    expect(sortByUpdatedAt(same).map((row) => row.id)).toEqual(['a__x__edit01', 'b__x__edit01']);
  });

  it('排序**不改**原数组', () => {
    const original = [...ROWS];
    sortByUpdatedAt(ROWS);
    expect(ROWS).toEqual(original);
  });
});

describe('「导出」按钮的可用条件（**集合驱动** · 审计 BI5）', () => {
  it('状态在**后端给的集合**里 → 可导出', () => {
    expect(canExport('reviewed', EXPORTABLE)).toBe(true);
  });

  it('「已导出」的素材**也**可导出（审计 BI5 抓到的那处界面比后端严）', () => {
    expect(canExport('exported', EXPORTABLE)).toBe(true);
  });

  it('不在集合里 → 不可导出', () => {
    expect(canExport('draft', EXPORTABLE)).toBe(false);
    expect(canExport('published', EXPORTABLE)).toBe(false);
    expect(canExport('taken_down', EXPORTABLE)).toBe(false);
  });

  it('**换个集合结论跟着换**（判定不许写死某个状态名）', () => {
    expect(canExport('reviewed', ['draft'])).toBe(false);
    expect(canExport('draft', ['draft'])).toBe(true);
  });

  it('集合为空 → 一个都不可导出（**不许**默认放行）', () => {
    expect(canExport('reviewed', [])).toBe(false);
  });
});
