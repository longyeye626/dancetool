/**
 * **导入弹窗**（实施计划 §6.4：贴链接 / 选本地文件 + 歌曲元信息 + **来源字段** + **机位选择器**）。
 *
 * ⚠️ **来源字段按后端给的清单渲染**（`GET /api/import-fields`）
 * → 前端**不自带清单** → 后端加一项必填 → 这里**自动**多一个输入框。
 *
 * ⚠️ **机位四档也按后端给的**（`GET /api/stage-rotation-presets`）
 * → 档位表**只有一份** → 措辞（「舞者左侧 / 舞者右侧」）由后端说了算。
 *
 * ⚠️ **素材内容类型也按后端给的**（`GET /api/content-kinds` · 审计 **BV1** · **P2**）
 * → 前端**不许自带取值机** → 也不许**推导**（那是**编造的权属记录**）。
 */

import { useEffect, useState } from 'react';

import { describeApiError } from './conflictNotice';

import {
  importMaterial,
  listContentKinds,
  listImportFields,
  listStageRotationPresets,
  type ContentKind,
  type ImportField,
  type SourceKind,
  type StageRotationPreset,
} from '../api/client';
import {
  base64FromBytes,
  buildImportPayload,
  composeMaterialId,
  isAsciiFilename,
  missingRequiredFields,
  resolveStageRotation,
  type ImportFormState,
} from './importForm';

interface Props {
  /** **后端给的**拒因码 → 类别（冲突提示据此分流 · 审计 **BK3** · P3）。 */
  readonly conflictReasons: Readonly<Record<string, string>>;
  readonly onClose: () => void;
  readonly onImported: () => void;
}

/**
 * 把任意异常变成一句话（给界面看）。
 *
 * ⚠️ **冲突走分流**（审计 **BK3** · P3）→ 「素材已存在」与「请求写错了」
 * 是**两种**提示 → **按拒因码分流**。
 *
 * @param cause 异常
 * @param conflictReasons **后端给的**拒因码 → 类别
 * @returns 文案
 */
function messageOf(cause: unknown, conflictReasons: Readonly<Record<string, string>>): string {
  return describeApiError(cause, conflictReasons);
}

/**
 * 导入弹窗。
 *
 * @param props 组件属性
 * @returns 组件
 */
export function ImportDialog({ conflictReasons, onClose, onImported }: Props) {
  const [fields, setFields] = useState<readonly ImportField[]>([]);
  const [presets, setPresets] = useState<readonly StageRotationPreset[]>([]);
  const [contentKinds, setContentKinds] = useState<readonly ContentKind[]>([]);
  const [contentKind, setContentKind] = useState('');
  const [sourceKind, setSourceKind] = useState<SourceKind>('url');
  const [source, setSource] = useState('');
  const [materialId, setMaterialId] = useState('');
  const [song, setSong] = useState('');
  const [artist, setArtist] = useState('');
  const [values, setValues] = useState<Readonly<Record<string, string>>>({});
  const [fileBase64, setFileBase64] = useState<Readonly<Record<string, string>>>({});
  const [presetKey, setPresetKey] = useState('');
  const [customText, setCustomText] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const load = async (): Promise<void> => {
      try {
        const [loadedFields, loadedPresets, loadedKinds] = await Promise.all([
          listImportFields(),
          listStageRotationPresets(),
          listContentKinds(),
        ]);
        if (cancelled) {
          return;
        }
        setFields(loadedFields);
        setPresets(loadedPresets);
        setPresetKey(loadedPresets[0]?.key ?? '');
        // ⚠️ **素材内容类型**（审计 **BV1** · **P2**）：取值机**从后端取**
        // → 默认选**第一项**（**不许**在前端写死任何一个取值）。
        setContentKinds(loadedKinds);
        setContentKind(loadedKinds[0]?.key ?? '');
      } catch (cause) {
        if (!cancelled) {
          setError(messageOf(cause, conflictReasons));
        }
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
  }, []);

  const onFile = async (field: string, file: File | undefined): Promise<void> => {
    if (!file) {
      return;
    }
    if (!isAsciiFilename(file.name)) {
      setError('凭证文件名必须是 ASCII（AGENTS.md §5 规则 4）');
      return;
    }
    const bytes = new Uint8Array(await file.arrayBuffer());
    setValues((previous) => ({ ...previous, [field]: file.name }));
    setFileBase64((previous) => ({ ...previous, [field]: base64FromBytes(bytes) }));
  };

  const submit = async (): Promise<void> => {
    const missing = missingRequiredFields(fields, values);
    if (missing.length > 0) {
      setError('还没填完：' + missing.join('、'));
      return;
    }
    const rotation = resolveStageRotation(presets, presetKey, customText);
    if (rotation.error !== null) {
      setError(rotation.error);
      return;
    }
    // ⚠️ **素材内容类型必选**（审计 **BV1** · **P2**）：它是**权属记录**
    // → 没选就不许提交（后端也会拒 → 但那时用户已经填完一堆）。
    if (contentKind === '') {
      setError('还没选素材内容类型');
      return;
    }
    const state: ImportFormState = {
      sourceKind,
      source,
      materialId,
      song,
      artist,
      values,
      fileBase64,
      contentKind,
      stageRotation: rotation.radians,
    };
    setBusy(true);
    try {
      // ⚠️ **清单要传进去**（审计 **BI3**）：请求体的字段集合**从清单派生**
      // → 后端加一项必填 → 这里**自动**多提交一项（不写死字段名）。
      await importMaterial(buildImportPayload(state, fields));
      onImported();
    } catch (cause) {
      setError(messageOf(cause, conflictReasons));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="dialog" role="dialog" aria-label="导入">
      <div className="dialog__panel">
        <div className="dialog__head">
          <strong>导入</strong>
          <button type="button" className="button" onClick={onClose}>
            关闭
          </button>
        </div>
        <p className="dialog__hint">
          一次导入 = 登记素材（来源记录 + 机位）+ 建一条推理作业。
          <strong>来源字段全部必填</strong>（今天不记，两年后补不上）。
        </p>

        {error ? <div className="app__error">{error}</div> : null}

        <label className="field">
          <span className="field__label">来源类型</span>
          <select
            className="field__input"
            value={sourceKind}
            onChange={(event) => setSourceKind(event.target.value === 'local' ? 'local' : 'url')}
          >
            <option value="url">链接</option>
            <option value="local">本地文件</option>
          </select>
        </label>

        <label className="field">
          <span className="field__label">来源（链接 / 本地路径）</span>
          <input
            className="field__input"
            value={source}
            onChange={(event) => setSource(event.target.value)}
          />
        </label>

        <label className="field">
          <span className="field__label">歌名</span>
          <input
            className="field__input"
            value={song}
            onChange={(event) => setSong(event.target.value)}
          />
        </label>

        <label className="field">
          <span className="field__label">艺人（可空）</span>
          <input
            className="field__input"
            value={artist}
            onChange={(event) => setArtist(event.target.value)}
          />
        </label>

        <label className="field">
          <span className="field__label">素材 id（song_slug__version_type__editNN）</span>
          <input
            className="field__input"
            value={materialId}
            onChange={(event) => setMaterialId(event.target.value)}
          />
        </label>
        <button
          type="button"
          className="button"
          onClick={() => setMaterialId(composeMaterialId(song, values['version_type'] ?? '', 1))}
        >
          按歌名生成建议 id
        </button>

        {fields.map((field) => (
          <label className="field" key={field.name}>
            <span className="field__label">
              {field.label}
              {field.required ? ' *' : ''}
            </span>
            {field.kind === 'file' ? (
              <input
                className="field__input"
                type="file"
                onChange={(event) => {
                  void onFile(field.name, event.target.files?.[0]);
                }}
              />
            ) : (
              <input
                className="field__input"
                value={values[field.name] ?? ''}
                onChange={(event) =>
                  setValues((previous) => ({ ...previous, [field.name]: event.target.value }))
                }
              />
            )}
          </label>
        ))}

        <label className="field">
          <span className="field__label">素材内容类型</span>
          <select
            className="field__input"
            value={contentKind}
            onChange={(event) => setContentKind(event.target.value)}
          >
            {contentKinds.map((kind) => (
              <option key={kind.key} value={kind.key}>
                {kind.label}
              </option>
            ))}
          </select>
        </label>

        <label className="field">
          <span className="field__label">机位</span>
          <select
            className="field__input"
            value={presetKey}
            onChange={(event) => setPresetKey(event.target.value)}
          >
            {presets.map((preset) => (
              <option key={preset.key} value={preset.key}>
                {preset.label}
              </option>
            ))}
          </select>
        </label>

        <label className="field">
          <span className="field__label">自定义机位角（弧度 · 留空 = 用上面那档）</span>
          <input
            className="field__input"
            value={customText}
            placeholder="-6.283185 ~ 6.283185"
            onChange={(event) => setCustomText(event.target.value)}
          />
        </label>

        <div className="dialog__actions">
          <button type="button" className="button" onClick={onClose}>
            取消
          </button>
          <button type="button" className="button" disabled={busy} onClick={() => void submit()}>
            {busy ? '导入中…' : '导入'}
          </button>
        </div>
      </div>
    </div>
  );
}
