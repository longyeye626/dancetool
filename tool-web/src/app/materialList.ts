/**
 * **素材库列表的纯逻辑**（筛选 + 排序）。
 *
 * ⚠️ **为什么单独一个模块**：前端的单测**只能测纯逻辑层** → 筛选与排序
 * 是「看得见的规则」→ 必须**可测**。
 */

/** 列表里的一行（= 后端的 `MaterialOut` 的子集）。 */
export interface MaterialRow {
  readonly id: string;
  readonly song: string;
  readonly artist: string | null;
  readonly version_type: string;
  readonly status: string;
  readonly updated_at: string;
}

/** 筛选条件（**空串 = 不筛**）。 */
export interface MaterialFilter {
  readonly status: string;
  readonly versionType: string;
  readonly query: string;
}

/**
 * 按条件筛素材。
 *
 * ⚠️ **关键词**匹配 **id / 歌曲 / 艺人**（用户找的是「那首歌」）。
 *
 * @param rows 全部素材
 * @param filter 筛选条件
 * @returns 筛出来的素材
 */
export function filterMaterials(
  rows: readonly MaterialRow[],
  filter: MaterialFilter,
): MaterialRow[] {
  const keyword = filter.query.trim().toLowerCase();
  return rows.filter((row) => {
    if (filter.status !== '' && row.status !== filter.status) {
      return false;
    }
    if (filter.versionType !== '' && row.version_type !== filter.versionType) {
      return false;
    }
    if (keyword === '') {
      return true;
    }
    return (
      row.id.toLowerCase().includes(keyword) ||
      row.song.toLowerCase().includes(keyword) ||
      (row.artist ?? '').toLowerCase().includes(keyword)
    );
  });
}

/**
 * 按**最近更新**排序（新的在前）。
 *
 * ⚠️ **同刻的按 id 兜底**（时间戳只到秒 → 同秒很多条）→ 排序**稳定且确定**
 * （不靠数组本身的偶然次序）。
 *
 * @param rows 素材
 * @returns 排好的素材
 */
export function sortByUpdatedAt(rows: readonly MaterialRow[]): MaterialRow[] {
  return [...rows].sort((left, right) => {
    if (left.updated_at === right.updated_at) {
      return left.id.localeCompare(right.id);
    }
    return left.updated_at < right.updated_at ? 1 : -1;
  });
}
