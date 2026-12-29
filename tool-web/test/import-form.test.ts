/**
 * **导入弹窗的纯逻辑单测**（T21）。
 *
 * ⚠️ **为什么只能测纯逻辑层**：本仓**没有** jsdom（**不许**新增依赖）→ 组件本身测不了
 * → 所以「哪些字段必填」「机位角怎么算」「请求体长什么样」都收在 `importForm.ts`
 * → 在这里**逐条钉住**。
 *
 * ⚠️ **判据分型**：
 * · 「缺一项 → 报出那个字段」= **拒绝型**（反例：把必填判定去掉 → 变红）；
 * · 「机位角超界 → 报错」= **拒绝型**（反例：悄悄夹到边界 → 变红）；
 * · 「档位 → 弧度」= **许可型**（正控制）。
 */

import { readFileSync, readdirSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import {
  base64FromBytes,
  buildImportPayload,
  composeMaterialId,
  importFieldPayloadKeys,
  isAsciiFilename,
  missingRequiredFields,
  resolveStageRotation,
  type ImportField,
  type ImportFormState,
  type StageRotationPreset,
} from '../src/app/importForm';

/** 后端给的清单（形状与 `GET /api/import-fields` 一致）。 */
const FIELDS: readonly ImportField[] = [
  { name: 'source_url', label: '来源 URL', kind: 'text', required: true },
  { name: 'source_captured_at', label: '获取日期', kind: 'text', required: true },
  { name: 'license_evidence', label: '授权凭证位置', kind: 'file', required: true },
  { name: 'reviewer', label: '审核人', kind: 'text', required: true },
  { name: 'reviewed_at', label: '审核日期', kind: 'text', required: true },
  { name: 'version_type', label: '版本类型', kind: 'text', required: true },
  { name: 'license', label: '许可', kind: 'text', required: true },
];

/** 后端给的机位四档（形状与 `GET /api/stage-rotation-presets` 一致）。 */
const PRESETS: readonly StageRotationPreset[] = [
  { key: 'front', label: '正面机位（镜头在舞台正前方）', radians: 0 },
  { key: 'dancer_left', label: '舞者左侧机位（镜头在舞者左手边）', radians: Math.PI / 2 },
  { key: 'back', label: '背面机位（镜头在舞台正后方）', radians: Math.PI },
  { key: 'dancer_right', label: '舞者右侧机位（镜头在舞者右手边）', radians: -Math.PI / 2 },
];

/** 一份**全填齐**的值。 */
const FILLED: Readonly<Record<string, string>> = {
  source_url: 'https://example.com/clip',
  source_captured_at: '2026-12-27',
  license_evidence: 'authorization.eml',
  reviewer: 'tester',
  reviewed_at: '2026-12-27',
  version_type: 'fancam',
  license: 'owned',
};

describe('导入的必填判定（清单由后端给）', () => {
  it('缺一项 → 报出**那个字段的名字**（逐项）', () => {
    for (const field of FIELDS) {
      const values: Record<string, string> = { ...FILLED };
      delete values[field.name];
      expect(missingRequiredFields(FIELDS, values)).toEqual([field.name]);
    }
  });

  it('全填齐 → 没有缺失', () => {
    expect(missingRequiredFields(FIELDS, FILLED)).toEqual([]);
  });

  it('只有空格的项**也算没填**', () => {
    const values: Record<string, string> = { ...FILLED, reviewer: '   ' };
    expect(missingRequiredFields(FIELDS, values)).toEqual(['reviewer']);
  });

  it('清单里多出一项必填 → 自动也算缺失（**不认得**哪个字段必填）', () => {
    const extended: readonly ImportField[] = [
      ...FIELDS,
      { name: 'brand_new_field', label: '新的一项', kind: 'text', required: true },
    ];
    expect(missingRequiredFields(extended, FILLED)).toEqual(['brand_new_field']);
  });
});

describe('素材 id 的建议值（命名约定 · AGENTS.md §6）', () => {
  it('ASCII 歌名 + 版本 → song_slug__version_type__edit01', () => {
    expect(composeMaterialId('NewJeans', 'music_show', 1)).toBe(
      'newjeans__music_show__edit01',
    );
  });

  it('非 ASCII → 换成下划线（id 里**没有**对应写法）', () => {
    expect(composeMaterialId('NewJeans 演唱会', 'fancam', 2)).toBe(
      'newjeans__fancam__edit02',
    );
    expect(composeMaterialId('NewJeans 演唱会 Ver', 'fancam', 2)).toBe(
      'newjeans_ver__fancam__edit02',
    );
  });

  it('编辑号从 1 起（0 → 01）', () => {
    expect(composeMaterialId('a', 'b', 0)).toBe('a__b__edit01');
  });
});

describe('机位角（取值域 ±2π）', () => {
  it('选档位 → 那个档位的弧度', () => {
    expect(resolveStageRotation(PRESETS, 'front', '').radians).toBe(0);
    expect(resolveStageRotation(PRESETS, 'dancer_left', '').radians).toBeCloseTo(
      Math.PI / 2,
      9,
    );
    expect(resolveStageRotation(PRESETS, 'dancer_right', '').radians).toBeCloseTo(
      -Math.PI / 2,
      9,
    );
  });

  it('自定义角度 → 那个数（填了自定义就不再看档位）', () => {
    const choice = resolveStageRotation(PRESETS, 'front', '1.25');
    expect(choice.error).toBeNull();
    expect(choice.radians).toBe(1.25);
  });

  it('自定义角度超界 → **报错**（不许悄悄夹到边界）', () => {
    expect(resolveStageRotation(PRESETS, 'front', '7').error).not.toBeNull();
    expect(resolveStageRotation(PRESETS, 'front', '-7').error).not.toBeNull();
  });

  it('自定义角度不是数字 → **报错**', () => {
    expect(resolveStageRotation(PRESETS, 'front', '正面').error).not.toBeNull();
  });

  it('未知档位 → **报错**（不许猜一个角）', () => {
    expect(resolveStageRotation(PRESETS, 'sideways', '').error).not.toBeNull();
  });
});

describe('导入请求体（字段名逐项照后端）', () => {
  it('值逐项对上（源记录 + 机位 + 歌名）', () => {
    const state: ImportFormState = {
      sourceKind: 'url',
      source: ' https://example.com/clip ',
      materialId: ' newjeans__fancam__edit01 ',
      song: ' NewJeans ',
      artist: ' NewJeans ',
      values: FILLED,
      fileBase64: { license_evidence: 'YXV0aA==' },
      contentKind: 'ugc',
      stageRotation: Math.PI / 2,
    };
    const payload = buildImportPayload(state, FIELDS);
    expect(payload.source_kind).toBe('url');
    expect(payload.source).toBe('https://example.com/clip');
    expect(payload.material.id).toBe('newjeans__fancam__edit01');
    expect(payload.material.song).toBe('NewJeans');
    expect(payload.material.artist).toBe('NewJeans');
    expect(payload.material.version_type).toBe('fancam');
    expect(payload.material.source_url).toBe('https://example.com/clip');
    expect(payload.material.license).toBe('owned');
    expect(payload.material.license_evidence_filename).toBe('authorization.eml');
    expect(payload.material.license_evidence_base64).toBe('YXV0aA==');
    expect(payload.material.reviewer).toBe('tester');
    expect(payload.material.reviewed_at).toBe('2026-12-27');
    expect(payload.material.source_captured_at).toBe('2026-12-27');
    expect(payload.material.content_kind).toBe('ugc');
    expect(payload.material.stage_rotation).toBeCloseTo(Math.PI / 2, 9);
  });

  it('缺字段 → **空串**（由后端当场拒 · 前端不偷偷补默认值）', () => {
    const payload = buildImportPayload(
      {
        sourceKind: 'local',
        source: '',
        materialId: '',
        song: '',
        artist: '',
        values: {},
        fileBase64: {},
        contentKind: 'ugc',
        stageRotation: 0,
      },
      FIELDS,
    );
    expect(payload.material.source_url).toBe('');
    expect(payload.material.license_evidence_base64).toBe('');
  });
});

describe('凭证文件名（必须是 ASCII）', () => {
  it('ASCII 名字 → 放行', () => {
    expect(isAsciiFilename('authorization.eml')).toBe(true);
  });

  it('中文名 → 拒', () => {
    expect(isAsciiFilename('授权.eml')).toBe(false);
  });

  it('带路径分隔符 / 空名 → 拒', () => {
    expect(isAsciiFilename('a/b.eml')).toBe(false);
    expect(isAsciiFilename('a\\b.eml')).toBe(false);
    expect(isAsciiFilename('')).toBe(false);
  });
});

describe('字节 → base64（凭证实体走这条）', () => {
  it('abc → YWJj', () => {
    expect(base64FromBytes(new TextEncoder().encode('abc'))).toBe('YWJj');
  });

  it('空 → 空串', () => {
    expect(base64FromBytes(new Uint8Array())).toBe('');
  });
});

describe('请求体的字段集合**从清单派生**（审计 BI3）', () => {
  const STATE: ImportFormState = {
    sourceKind: 'url',
    source: 'https://example.com/clip',
    materialId: 'newjeans__fancam__edit01',
    song: 'NewJeans',
    artist: 'NewJeans',
    values: FILLED,
    fileBase64: { license_evidence: 'YXV0aA==' },
    contentKind: 'ugc',
    stageRotation: 0,
  };

  it('清单里的**每一项**都在请求体里有落点（逐项）', () => {
    const payload = buildImportPayload(STATE, FIELDS);
    for (const field of FIELDS) {
      for (const key of importFieldPayloadKeys(field)) {
        expect(payload.material[key]).toBeDefined();
      }
    }
  });

  it('后端**加一项必填** → 请求体**自动**多出那一项（不许写死字段名）', () => {
    const extended: readonly ImportField[] = [
      ...FIELDS,
      { name: 'brand_new_field', label: '新的一项', kind: 'text', required: true },
    ];
    const payload = buildImportPayload(
      { ...STATE, values: { ...FILLED, brand_new_field: '新填的值' } },
      extended,
    );
    expect(payload.material.brand_new_field).toBe('新填的值');
  });

  it('后端**加一项文件** → 请求体**自动**多出「文件名 + 内容」两个字段', () => {
    const extended: readonly ImportField[] = [
      ...FIELDS,
      { name: 'extra_evidence', label: '另一份凭证', kind: 'file', required: true },
    ];
    const payload = buildImportPayload(
      {
        ...STATE,
        values: { ...FILLED, extra_evidence: 'extra.eml' },
        fileBase64: { license_evidence: 'YXV0aA==', extra_evidence: 'ZXh0cmE=' },
      },
      extended,
    );
    expect(payload.material.extra_evidence_filename).toBe('extra.eml');
    expect(payload.material.extra_evidence_base64).toBe('ZXh0cmE=');
  });

  it('**清单里没有的字段**不进请求体（前端不许自作主张多发）', () => {
    const narrowed: readonly ImportField[] = FIELDS.filter((f) => f.name !== 'reviewer');
    const payload = buildImportPayload(STATE, narrowed);
    expect(payload.material.reviewer).toBeUndefined();
  });

  it('文件项的落点 = **两个字段**（文件名 + base64）', () => {
    expect(importFieldPayloadKeys({ name: 'license_evidence', label: '凭证', kind: 'file', required: true })).toEqual([
      'license_evidence_filename',
      'license_evidence_base64',
    ]);
    expect(importFieldPayloadKeys({ name: 'reviewer', label: '审核人', kind: 'text', required: true })).toEqual([
      'reviewer',
    ]);
  });
});

// ── 素材内容类型（登记真值 · 审计 BV1 · P2）────────────────────────────
//
// ⚠️ **病灶**：组包那一步按 `version_type` **推导** `source.kind`
//   → **编造的权属记录**（`AGENTS.md` §5 规则 4「每条素材必须记录来源」）
//   → **不报错**（包能过 schema 校验 → 没人看得出来它是编的）。
// → 现在**由人登记**：取值机**只从后端取** → 前端**不许自带一份**。
//
// ⚠️ **判据分型**：本段是**拒绝型 + 公式型**断言：
// · 「请求体带上选中的那一个」= **公式型**（表单状态 → 请求体）；
// · 「前端源码里没有取值机字面量」= **拒绝型**（自带一份 → 变红）；
// · 「弹窗从后端取」= **源码级守卫**（拒绝型）。

/** 仓根（本文件在 `tool-web/test/` 下 → 上两层）。 */
const REPO_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');

/** 前端源码目录（扫描范围 = **全部**前端源码）。 */
const FRONTEND_SRC = resolve(REPO_ROOT, 'tool-web', 'src');

/**
 * 扫前端源码里的某个**字符串字面量**（**先剥注释** —— 说明文字里会提到取值本身）。
 *
 * @param needle 要找的字面量（**带引号**）
 * @returns 命中位置列表（`相对路径:行号`）
 */
function frontendLiteralHits(needle: string): string[] {
  const hits: string[] = [];
  const walk = (dir: string): void => {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const full = join(dir, entry.name);
      if (entry.isDirectory()) {
        walk(full);
        continue;
      }
      if (!/\.tsx?$/.test(entry.name)) {
        continue;
      }
      const text = readFileSync(full, 'utf8')
        .replace(/\/\*[\s\S]*?\*\//g, '')
        .replace(/^\s*\/\/.*$/gm, '');
      text.split(/\r?\n/).forEach((line, index) => {
        if (line.includes(needle)) {
          hits.push(`${relative(REPO_ROOT, full)}:${index + 1}`);
        }
      });
    }
  };
  walk(FRONTEND_SRC);
  return hits;
}

describe('素材内容类型（登记真值 · 审计 BV1）', () => {
  it('请求体**带上**选中的那一个（原样带上 · 不许推导）', () => {
    const payload = buildImportPayload(
      {
        sourceKind: 'url',
        source: 'https://example.com/clip',
        materialId: 'newjeans__fancam__edit01',
        song: 'NewJeans',
        artist: 'NewJeans',
        values: FILLED,
        fileBase64: { license_evidence: 'YXV0aA==' },
        contentKind: 'editorial',
        stageRotation: 0,
      },
      FIELDS,
    );
    expect(payload.material.content_kind).toBe('editorial');
  });

  it('前端源码里**没有**内容类型的取值机字面量（取值机只从后端取）', () => {
    for (const needle of ["'editorial'", '"editorial"', "'ugc'", '"ugc"']) {
      expect(frontendLiteralHits(needle)).toEqual([]);
    }
  });

  it('导入弹窗从**后端**取取值机（不许前端自带一份）', () => {
    const source = readFileSync(resolve(FRONTEND_SRC, 'app', 'ImportDialog.tsx'), 'utf8');
    expect(source).toContain('listContentKinds');
  });
});
