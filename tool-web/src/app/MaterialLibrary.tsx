/**
 * **素材库视图**（实施计划 §6.4：ID / 歌曲 / 版本 / 状态 / 更新时间 + 筛选）。
 *
 * ⚠️ **筛选与排序是纯逻辑**（在 `materialList.ts`）→ 单测能直接钉住。
 */

import { useMemo, useState } from 'react';

import type { ContentKind, Material } from '../api/client';
import { canExport, filterMaterials, sortByUpdatedAt, type MaterialFilter } from './materialList';

interface Props {
  readonly materials: readonly Material[];
  /** **后端给的**可导出状态集合（唯一真相源 = 后端 · 审计 **BI5**）。 */
  readonly exportableStatuses: readonly string[];
  /**
   * **素材内容类型的取值机**（**后端给的** · 审计 **BW3** · **P3**）。
   *
   * ⚠️ **前端不许自带一份枚举**（自带 = 两处各说各话 → 界面能选、后端不认）。
   */
  readonly contentKinds: readonly ContentKind[];
  /** 进**编辑台**（实施计划 **T22** · 只读骨架）。 */
  readonly onEdit: (material: Material) => void;
  readonly onExport: (material: Material) => void;
  /** **补录内容类型**（审计 **BW3** · **P3** · **只改那一列**）。 */
  readonly onSetContentKind: (material: Material, contentKind: string) => void;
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
  contentKinds,
  onEdit,
  onExport,
  onSetContentKind,
}: Props) {
  const [status, setStatus] = useState('');
  const [versionType, setVersionType] = useState('');
  const [query, setQuery] = useState('');
  // ⚠️ **补录内容类型**：每条素材一个**待选值**（缺省 = 空 = 未选）。
  const [pendingKind, setPendingKind] = useState<Readonly<Record<string, string>>>({});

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
              <th>内容类型</th>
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
                  <td>
                    {material === undefined || material === null || material.content_kind !== null ? (
                      <span>{material?.content_kind ?? ''}</span>
                    ) : (
                      <span className="field__inline">
                        <select
                          className="field__input"
                          value={pendingKind[row.id] ?? ''}
                          onChange={(event) => {
                            setPendingKind((current) => ({
                              ...current,
                              [row.id]: event.target.value,
                            }));
                          }}
                        >
                          <option value="">（未登记）</option>
                          {contentKinds.map((kind) => (
                            <option key={kind.key} value={kind.key}>
                              {kind.label}
                            </option>
                          ))}
                        </select>
                        <button
                          type="button"
                          className="button"
                          disabled={(pendingKind[row.id] ?? '') === ''}
                          // ⚠️ **只改那一列**（审计 **BW3** · **P3**）。
                          onClick={() => {
                            const chosen = pendingKind[row.id];
                            if (material === undefined || material === null) return;
                            if (chosen === undefined || chosen === '') return;
                            onSetContentKind(material, chosen);
                          }}
                        >
                          补录
                        </button>
                      </span>
                    )}
                  </td>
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
                <td colSpan={7}>没有匹配的素材。</td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
    </section>
  );
}
