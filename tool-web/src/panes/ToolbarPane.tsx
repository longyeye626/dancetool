/**
 * **工具条面板**（实施计划 **T23** · 标注台 · **T24** 关节 / 朝向修正入口）。
 *
 * ⚠️ **播放 / 暂停的唯一入口**（审计 **BO4 · P2**）：源视频**没有原生控件**
 *   → 界面上**没有第二个时间源** → 播放状态**只由 transport 决定**。
 * ⚠️ **快捷键提示条常驻右侧**（计划 §7.5：一次性投入，长期收益）。
 * ⚠️ **修正操作的作用范围 = 当前 8 拍组**（`motionRange`）—— 帧区间**由共享层的
 *   `frameAt` 换算**（计划 §7.10）→ 界面**不自己算帧**。
 */
import { CAMERA_MODES, type CameraMode } from '@material/material/player';
import { FACING_8_LABELS } from '@material/material/core/model';

import { SHORTCUT_HINTS } from '../editor/shortcuts';
import type { EditorSession } from '../editor/use-editor-session';
import { timeOfFrame } from '../editor/timeline-model';
import type { FrameRange } from '../editor/motion-edit';
import type { MotionEditorApi } from '../editor/use-motion-editor';

/** **机位档位的中文标签**（界面显示用；档位本身来自共享层）。 */
const CAMERA_LABELS: Readonly<Record<CameraMode, string>> = {
  front: '正面',
  back: '背面',
  side: '侧面',
  top: '俯视',
  free: '前右上',
  follow: '跟随主体',
};

/**
 * 判断一个字符串是不是**合法机位档位**。
 *
 * @param value 待判的值
 * @returns 是合法档位时为 true
 */
function isCameraMode(value: string): value is CameraMode {
  return (CAMERA_MODES as readonly string[]).includes(value);
}

/** 工具条上的一个**成员**（下拉用）。 */
export interface ToolbarMember {
  /** 成员 id。 */
  readonly id: string;
  /** 显示名（**成员名**；没有就退回成员 id）。 */
  readonly label: string;
}

interface Props {
  /** 当前会话（**没就绪时是 null**）。 */
  readonly session: EditorSession | null;
  /** 素材 id（**显示用**）。 */
  readonly materialId: string;
  /** 回素材库。 */
  readonly onClose: () => void;
  /** 有没有**未落盘**的改动。 */
  readonly dirty: boolean;
  /** 正在落盘。 */
  readonly saving: boolean;
  /** 最近一次落盘的错误（**没有就 null**）。 */
  readonly error: string | null;
  /** 能不能撤销。 */
  readonly canUndo: boolean;
  /** 能不能重做。 */
  readonly canRedo: boolean;
  /** 撤销。 */
  readonly onUndo: () => void;
  /** 重做。 */
  readonly onRedo: () => void;
  /** 成员列表（**修正操作作用于选中的那个**）。 */
  readonly members: readonly ToolbarMember[];
  /** 当前选中的成员 id（**没有就 null**）。 */
  readonly memberId: string | null;
  /** 换成员。 */
  readonly onSelectMember: (memberId: string) => void;
  /** **运动数据编辑**的操作入口（**没有就 null**）。 */
  readonly motion: MotionEditorApi | null;
  /** 当前 8 拍组的**帧区间**（**没有就 null** —— 修正操作的作用范围）。 */
  readonly motionRange: FrameRange | null;
}

/**
 * 工具条。
 *
 * @param props 组件属性
 * @returns 组件
 */
export function ToolbarPane({
  session,
  materialId,
  onClose,
  dirty,
  saving,
  error,
  canUndo,
  canRedo,
  onUndo,
  onRedo,
  members,
  memberId,
  onSelectMember,
  motion,
  motionRange,
}: Props) {
  const motionReady = motion !== null && memberId !== null && motionRange !== null;
  return (
    <div className="toolbar">
      <button type="button" className="button" onClick={onClose}>
        ← 素材库
      </button>
      <span className="toolbar__id">{materialId}</span>
      {session === null ? (
        <span className="toolbar__hint">加载中…</span>
      ) : (
        <>
          {/* ⚠️ **播放 / 暂停的唯一入口**（审计 **BO4 · P2**）：源视频**没有原生控件**
              → 界面上的**第二个时间源**已消除 → 播放状态**只由 transport 决定**。 */}
          <button type="button" className="button" onClick={session.toggle}>
            {session.playing ? '暂停' : '播放'}
          </button>
          <button type="button" className="button" onClick={() => session.seek(0)}>
            回到起点
          </button>
          <span className="toolbar__readout">
            {timeOfFrame(session.frame, session.fps).toFixed(2)} 秒 · 第 {session.frame} 帧 /{' '}
            {session.frameCount} 帧（{session.fps} fps）
          </span>
          <label className="toolbar__camera">
            机位
            <select
              className="field__input"
              value={session.camera}
              onChange={(event) => {
                const next = event.target.value;
                if (isCameraMode(next)) session.setCamera(next);
              }}
            >
              {CAMERA_MODES.map((mode) => (
                <option key={mode} value={mode}>
                  {CAMERA_LABELS[mode]}
                </option>
              ))}
            </select>
          </label>
          <button type="button" className="button" onClick={onUndo} disabled={!canUndo}>
            撤销
          </button>
          <button type="button" className="button" onClick={onRedo} disabled={!canRedo}>
            重做
          </button>
          <span className="toolbar__hint">
            {saving ? '保存中…' : dirty ? '有未保存的改动' : '已保存'}
          </span>
          {error === null ? null : <span className="toolbar__error">{error}</span>}
        </>
      )}
      {/* ── 关节 / 朝向修正（实施计划 **T24**）────────────────────────────── */}
      <label className="toolbar__camera">
        成员
        <select
          className="field__input"
          value={memberId ?? ''}
          disabled={members.length === 0}
          onChange={(event) => onSelectMember(event.target.value)}
        >
          {members.map((member) => (
            <option key={member.id} value={member.id}>
              {member.label}
            </option>
          ))}
        </select>
      </label>
      <button
        type="button"
        className="button"
        disabled={!motionReady || motion?.busy === true}
        onClick={() => {
          if (motion === null || memberId === null || motionRange === null) return;
          motion.swapLeftRight(memberId, motionRange);
        }}
      >
        左右对调
      </button>
      <button
        type="button"
        className="button"
        disabled={!motionReady || motion?.busy === true}
        onClick={() => {
          if (motion === null) return;
          // ⚠️ **翻转一次作用于全部成员**（队形里整排人同判反了是常见情况 · 计划 §8.2）。
          if (motionRange === null) return;
          motion.flipFacing(
            members.map((member) => member.id),
            motionRange,
          );
        }}
      >
        批量翻转
      </button>
      {FACING_8_LABELS.map((label, sector) => (
        <button
          key={label}
          type="button"
          className="button"
          disabled={!motionReady || motion?.busy === true}
          onClick={() => {
            if (motion === null || memberId === null || motionRange === null) return;
            motion.overrideFacingPoint(memberId, motionRange, sector);
          }}
        >
          {label}
        </button>
      ))}
      {motion === null || motion.error === null ? null : (
        <span className="toolbar__error">{motion.error}</span>
      )}
      {/* ⚠️ **快捷键提示条常驻右侧**（计划 §7.5）。 */}
      <span className="toolbar__shortcuts">
        {SHORTCUT_HINTS.map((hint) => (
          <span key={hint.keys} className="toolbar__shortcut">
            <kbd>{hint.keys}</kbd> {hint.label}
          </span>
        ))}
      </span>
    </div>
  );
}
