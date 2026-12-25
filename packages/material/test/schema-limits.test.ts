/**
 * **判据表与 schema 的契约测试**（审计 Z1 · Z9 的「同源」兜底）。
 *
 * ⚠️ **为什么要有这个文件**：`core/schema-limits.ts` 是 `schema/material.schema.json` 的**镜像**
 *   （读包路径**不能**把 ajv 拖进来 —— 审计 X6 / Y2）。
 *   镜像最容易出的事是「**漂移**」：schema 改了、镜像没改 → 读包路径按旧判据放行 →
 *   「几层各说各话、都不报错」（本项目反复处罚的形状）。
 * → 本文件**逐条**把镜像的常量与 schema 的对应值对比 → **schema 一改，这里当场变红**。
 * ⚠️ **判据分型**（审计 S2）：本文件是**许可型 / 公式型**断言（不抛错，只比对值）。
 *
 * ⚠️ **不 import ajv**：本文件只**读** schema JSON 当数据用（不需要校验器）→
 *   共享层的依赖集合仍是 `{three, ajv}`（ajv 只在 `core/validate` 与 `core/index` 一侧）。
 */
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import {
  ABSOLUTE_TIME_MIN,
  BEAT_INDEX_MIN,
  BPM_MIN_EXCLUSIVE,
  CANONICAL_JOINT_NAMES,
  DATE_PATTERN,
  DERIVED_ASSET_KEYS,
  EIGHT_COUNT_INDEX_MIN,
  FACING_OVERRIDE_REASONS,
  FORMATION_EVENT_TYPES,
  FPS_MAX,
  FPS_MIN,
  ID_PATTERN,
  JOINT_ROLES,
  LICENSE_EVIDENCE_PATTERN,
  OFFSET_MIN,
  RELATIVE_PATH_PATTERN,
  ROOT_FORMAT,
  ROOT_LAYOUT,
  SKELETON_FORMAT,
  SKELETON_LAYOUT,
  SONG_VERSION_TYPES,
  SOURCE_KINDS,
  SOURCE_LICENSES,
  TOP_LEVEL_KEYS,
} from '../src/core/schema-limits';

/** 仓库根下的唯一真相源。 */
const SCHEMA_PATH = resolve(
  dirname(fileURLToPath(import.meta.url)),
  '..',
  '..',
  '..',
  'schema',
  'material.schema.json',
);

/** schema 的一个节点（形状未知的 JSON）。 */
type Node = Record<string, unknown>;

/** 读 schema 的原始内容。 */
const schema = JSON.parse(readFileSync(SCHEMA_PATH, 'utf8')) as Node;

/** `$defs`。 */
const defs = schema['$defs'] as Record<string, Node>;
/** `$defs.v1`（根类型）。 */
const v1 = defs['v1'] as Node;
/** 根类型的属性表。 */
const v1Props = v1['properties'] as Record<string, Node>;

/**
 * 取某个 `$defs` 的属性表。
 *
 * @param name `$defs` 里的名字
 * @returns 属性表
 */
function propsOf(name: string): Record<string, Node> {
  const def = defs[name] as Node;
  return def['properties'] as Record<string, Node>;
}

/**
 * 把正则的 `source` **归一化**（去掉 `\/` 里的转义反斜杠）。
 *
 * ⚠️ **为什么**：正则**字面量**里的 `/` 必须写成 `\/`（否则它会结束字面量），
 *   而 schema 里的 pattern 字符串**不需要**转义 → 两边字面不同、语义相同。
 *   归一化后比对的是**同一条模式**。
 *
 * @param source 正则的 source
 * @returns 归一化后的字符串
 */
function normalize(source: string): string {
  return source.replace(/\\\//g, '/');
}

describe('判据表 ↔ schema/material.schema.json（**同源**契约）', () => {
  it('顶层允许的字段 = 根类型的属性键', () => {
    expect([...TOP_LEVEL_KEYS]).toEqual(Object.keys(v1Props));
  });

  it('id / 包内相对路径 / 日期 / 凭证路径的 pattern 与 schema 一致', () => {
    expect(normalize(ID_PATTERN.source)).toBe(
      normalize(String((v1Props['id'] as Node)['pattern'])),
    );
    expect(normalize(RELATIVE_PATH_PATTERN.source)).toBe(
      normalize(String((defs['relative_path'] as Node)['pattern'])),
    );
    expect(normalize(DATE_PATTERN.source)).toBe(
      normalize(String((defs['date'] as Node)['pattern'])),
    );
    expect(normalize(LICENSE_EVIDENCE_PATTERN.source)).toBe(
      normalize(
        String((propsOf('source')['license_evidence'] as Node)['pattern']),
      ),
    );
  });

  it('枚举值与 schema 一致', () => {
    expect([...SONG_VERSION_TYPES]).toEqual(
      (propsOf('song')['version_type'] as Node)['enum'],
    );
    expect([...SOURCE_KINDS]).toEqual((propsOf('source')['kind'] as Node)['enum']);
    expect([...SOURCE_LICENSES]).toEqual(
      (propsOf('source')['license'] as Node)['enum'],
    );
    expect([...FACING_OVERRIDE_REASONS]).toEqual(
      (propsOf('facing_override')['reason'] as Node)['enum'],
    );
    expect([...JOINT_ROLES]).toEqual(
      ((propsOf('skeleton')['joint_roles'] as Node)['additionalProperties'] as Node)['enum'],
    );
  });

  it('队形变化点类型 = schema 的枚举（审计 AC1：**不得内联手抄**）', () => {
    expect([...FORMATION_EVENT_TYPES]).toEqual(
      (propsOf('formation_event')['type'] as Node)['enum'],
    );
  });

  it('派生产物的键集合 = schema 的 `derived.properties`（审计 AC1：**不得内联手抄**）', () => {
    expect([...DERIVED_ASSET_KEYS]).toEqual(Object.keys(propsOf('derived')));
  });

  it('19 个关节名与顺序 = schema 的 prefixItems（顺序即二进制下标顺序）', () => {
    const prefix = (propsOf('skeleton')['joint_names'] as Node)['prefixItems'] as Node[];
    expect([...CANONICAL_JOINT_NAMES]).toEqual(prefix.map((item) => item['const']));
  });

  it('数值边界与 schema 一致', () => {
    expect(FPS_MIN).toBe((propsOf('choreo')['fps'] as Node)['minimum']);
    expect(FPS_MAX).toBe((propsOf('choreo')['fps'] as Node)['maximum']);
    expect(BPM_MIN_EXCLUSIVE).toBe((propsOf('beats')['bpm'] as Node)['exclusiveMinimum']);
    expect(OFFSET_MIN).toBe((propsOf('beats')['offset'] as Node)['minimum']);
    expect(ABSOLUTE_TIME_MIN).toBe(
      ((propsOf('beats')['beats'] as Node)['items'] as Node)['minimum'],
    );
    expect(ABSOLUTE_TIME_MIN).toBe((propsOf('facing_override')['start'] as Node)['minimum']);
    expect(EIGHT_COUNT_INDEX_MIN).toBe((propsOf('eight_count')['index'] as Node)['minimum']);
    expect(BEAT_INDEX_MIN).toBe((propsOf('eight_count')['beat_start'] as Node)['minimum']);
  });

  it('const 值与 schema 一致', () => {
    expect(SKELETON_FORMAT).toBe((propsOf('skeleton')['format'] as Node)['const']);
    expect(SKELETON_LAYOUT).toBe((propsOf('skeleton')['layout'] as Node)['const']);
    expect(ROOT_FORMAT).toBe((propsOf('track')['root_format'] as Node)['const']);
    expect(ROOT_LAYOUT).toBe((propsOf('track')['root_layout'] as Node)['const']);
  });
});
