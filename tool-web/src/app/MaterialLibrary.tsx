/**
 * **素材库视图**（实施计划 §6.4：ID / 歌曲 / 版本 / 状态 / 更新时间 + 筛选）。
 *
 * ⚠️ **筛选与排序是纯逻辑**（在 `materialList.ts`）→ 单测能直接钉住。
 */

import { useMemo, useState } from 'react';

import type { Material } from '../api/client';
import { canExport, filterMaterials, sortByUpdatedAt, type MaterialFilter } from './materialList';

interface Props {
  readonly materials: readonly Material[];
  /** **后端给的**可导出状态集合（唯一真相源 = 后端 · 审计 **BI5**）。 */
  readonly exportableStatuses: readonly string[];
  /** 进**编辑台**（实施计划 **T22** · 只读骨架）。 */
  readonly onEdit: (material: Material) => void;
  readonly onExport: (material: Material) => void;
}

/**
 * 素材库列表。
 *
 * @param props 组件属性
 * @returns 组件
 */
export function MaterialLibrary({
  materials,
  exportableStatuses,
  onEdit,
  onExport,
}: Props) {
  const [status, setStatus] = useState('');
  const [versionType, setVersionType] = useState('');
  const [query, setQuery] = useState('');

  const rows = useMemo(
    () =>
      materials.map((material) => ({
        id: material.id,
        song: material.song,
        artist: material.artist,
        version_type: material.version_type,
        status: material.status,
        updated_at: material.updated_at,
      })),
    [materials],
  );

  const filter: MaterialFilter = { status, versionType, query };
  const visible = useMemo(() => sortByUpdatedAt(filterMaterials(rows, filter)), [rows, filter]);

  // ⚠️ **筛选选项从数据里派生**（不写死一份清单 → 后端加了状态位也不会漏）。
  const statusOptions = useMemo(() => [...new Set(rows.map((row) => row.status))].sort(), [rows]);
  const versionOptions = useMemo(
    () => [...new Set(rows.map((row) => row.version_type))].sort(),
    [rows],
  );

  return (
    <section className="section">
      <div className="section__head">
        <span>素材库（{visible.length} / {rows.length}）</span>
      </div>
      <div className="section__body">
        <div className="filters">
          <label className="field">
            <span className="field__label">状态</span>
            <select
              className="field__input"
              value={status}
              onChange={(event) => setStatus(event.target.value)}
            >
              <option value="">全部</option>
              {statusOptions.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span className="field__label">版本</span>
            <select
              className="field__input"
              value={versionType}
              onChange={(event) => setVersionType(event.target.value)}
            >
              <option value="">全部</option>
              {versionOptions.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span className="field__label">关键词</span>
            <input
              className="field__input"
              value={query}
              placeholder="id / 歌名 / 艺人"
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
        </div>

        <table className="table">
          <thead>
            <tr>
              <th>ID</th>
              <th>歌曲</th>
              <th>版本</th>
              <th>状态</th>
              <th>更新时间</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {visible.map((row) => {
              const material = materials.find((item) => item.id === row.id);
              return (
                <tr key={row.id}>
                  <td>{row.id}</td>
                  <td>
                    {row.song}
                    {row.artist ? ' · ' + row.artist : ''}
                  </td>
                  <td>{row.version_type}</td>
                  <td>{row.status}</td>
                  <td>{row.updated_at}</td>
                  <td>
                    <button
                      type="button"
                      className="button"
                      // ⚠️ **进编辑台**（实施计划 **T22**）：只读骨架 ——
                      //   拖拽 / 快捷键 / Undo 属 **T23**。
                      onClick={() => {
                        if (material) {
                          onEdit(material);
                        }
                      }}
                    >
                      编辑
                    </button>
                    <button
                      type="button"
                      className="button"
                      // ⚠️ **可导出状态集合 = 后端那一份**（审计 **BI5** · P3）：
                      // 前端**不许**自带一份（原来写死 `reviewed` → 比后端窄）。
                      disabled={!material || !canExport(material.status, exportableStatuses)}
                      onClick={() => {
                        if (material) {
                          onExport(material);
                        }
                      }}
                    >
                      导出
                    </button>
                  </td>
                </tr>
              );
            })}
            {visible.length === 0 ? (
              <tr>
                <td colSpan={6}>没有匹配的素材。</td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
    </section>
  );
}
