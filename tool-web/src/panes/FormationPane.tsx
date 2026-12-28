/**
 * **俯视队形图面板**（实施计划 **T22** · 编辑台 · **本棒只做外壳**）。
 *
 * ⚠️ **方向是红线**（`AGENTS.md` §3.1）：正上方俯视、**非镜像**；
 *   `+Z`（舞台前方）画在图的**下方**、`+X`（角色左手）画在图的**右侧**
 *   → 1 点在正下、3 点在正左、5 点在正上、7 点在正右。
 * ⚠️ **不许在工具端另写一份绘制**（R10：一份代码）→ **真正的绘制属 T25**
 *   （共享层的 `drawFormation`）→ 本面板只**写清方向** + **列出成员走位** + 占位。
 */
import type { FormationPoint } from '../editor/formation-model';

interface Props {
  /** 各成员在某帧的走位（**由 root 轨读出**）。 */
  readonly points: readonly FormationPoint[];
}

/**
 * 俯视队形图面板。
 *
 * @param props 组件属性
 * @returns 组件
 */
export function FormationPane({ points }: Props) {
  return (
    <section className="pane">
      <div className="pane__head">俯视队形图（外壳 · 绘制待 T25 落地）</div>
      <div className="formation__axes">
        <span className="formation__axis formation__axis--down">+Z（舞台前方）在下</span>
        <span className="formation__axis formation__axis--right">+X（角色左手）在右</span>
        <span className="formation__axis">正上方俯视 · 非镜像</span>
      </div>
      <ul className="formation__members">
        {points.length === 0 ? (
          <li className="formation__empty">本帧没有可读的成员走位。</li>
        ) : (
          points.map((point) => (
            <li key={point.memberId}>
              <strong>{point.memberId}</strong> · x = {point.x.toFixed(2)} m · z ={' '}
              {point.z.toFixed(2)} m · 画面位置：右{' '}
              {(point.projection.px * 100).toFixed(0)}% / 下{' '}
              {(point.projection.py * 100).toFixed(0)}%
            </li>
          ))
        )}
      </ul>
      <p className="pane__note">
        ⚠️ **本棒只做外壳**：成员标记的**真正绘制**属 **T25**（共享层 `drawFormation`）
        → **不在工具端另写一份**（R10：一份代码）。
      </p>
    </section>
  );
}
