/**
 * **读包路径的运行期收窄**（`readMaterial`）—— 审计 Z1 · P2 的**逐条反例**。
 *
 * ⚠️ **判据来源**：审计 `AUDIT.md` §0.20 的「非法值穿透清单」**B 组 31 项**
 *   （schema 判非法，而**读包路径曾静默穿过**的那些值）。
 *   → 本文件**逐条**断言：读包路径现在**要么拒收**（抛 `PackageShapeError` 且**报出字段路径**），
 *     要么**显式收窄**（类型上标成 `unknown`）—— **不再有「静默穿过」**。
 * ⚠️ **判据分型**（审计 S2）：本文件全部是**拒绝型** → 一律断言「错误类型 + 字段路径」。
 *
 * ⚠️ **不**把 ajv 拖进读包路径（审计 X6 / Y2）：判据取自 `core/schema-limits.ts`
 *   （schema 的**镜像**，由 `schema-limits.test.ts` 逐条核对）。
 */
import { describe, expect, it } from 'vitest';

import { PackageShapeError } from '../src/core/errors';
import { readMaterial } from '../src/core/read';
import type { V1 } from '../src/core/material.types';
import type { ReadPackage } from '../src/core/runtime';
import { makeBaseMotion, makeBasePackage } from './helpers/base-package';

/**
 * 一个「非法值」用例。
 */
interface Case {
  /** 审计编号（B1 ~ B31）。 */
  readonly id: string;
  /** 非法值是什么（用例名里显示）。 */
  readonly what: string;
  /** 期望的**字段路径**（错误必须可定位 —— 计划 §4.4）。 */
  readonly path: string;
  /** 就地改字段。 */
  readonly mutate: (pkg: Record<string, unknown>) => void;
}

/**
 * 按路径取一个**可变的容器**（就地改字段用）。
 *
 * @param pkg 包
 * @param path 路径（`/` 分隔，如 `song` / `beats`）
 * @returns 该容器
 */
function at(pkg: Record<string, unknown>, path: string): Record<string, unknown> {
  let current = pkg;
  for (const segment of path.split('/')) {
    const next = current[segment];
    if (typeof next !== 'object' || next === null) {
      throw new Error(`路径 ${path} 上没有容器（${segment}）`);
    }
    current = next as Record<string, unknown>;
  }
  return current;
}

/**
 * 捕获错误（**不抛**）。
 *
 * @param run 待执行的调用
 * @returns 捕获到的错误
 */
function captureError(run: () => unknown): unknown {
  try {
    run();
  } catch (error) {
    return error;
  }
  return undefined;
}

/** 31 条非法值用例（审计 §0.20 的 B 组）。 */
const CASES: readonly Case[] = [
  {
    id: 'B1',
    what: 'song 缺 version_type',
    path: '/song/version_type',
    mutate: (pkg) => {
      delete at(pkg, 'song')['version_type'];
    },
  },
  {
    id: 'B2',
    what: 'song.version_type 不在枚举内',
    path: '/song/version_type',
    mutate: (pkg) => {
      at(pkg, 'song')['version_type'] = 'bogus';
    },
  },
  {
    id: 'B3',
    what: 'source.license 不在枚举内',
    path: '/source/license',
    mutate: (pkg) => {
      at(pkg, 'source')['license'] = 'public-domain';
    },
  },
  {
    id: 'B4',
    what: 'source.kind 不在枚举内',
    path: '/source/kind',
    mutate: (pkg) => {
      at(pkg, 'source')['kind'] = 'pirated';
    },
  },
  {
    id: 'B5',
    what: 'source.url 不是 URI',
    path: '/source/url',
    mutate: (pkg) => {
      at(pkg, 'source')['url'] = 'not a uri';
    },
  },
  {
    id: 'B6',
    what: 'id 不符合 song_slug__version_type__editNN',
    path: '/id',
    mutate: (pkg) => {
      pkg['id'] = 'not a valid id';
    },
  },
  {
    id: 'B7',
    what: '出现未知顶层字段',
    path: '/unexpected',
    mutate: (pkg) => {
      pkg['unexpected'] = 1;
    },
  },
  {
    id: 'B8',
    what: 'joint_names 不是规范 19 名',
    path: '/choreo/tracks[0]/skeleton/joint_names[0]',
    mutate: (pkg) => {
      const skeleton = at(pkg, 'choreo/tracks/0/skeleton');
      skeleton['joint_names'] = Array.from({ length: 19 }, (_unused, index) => `left_leg_${index}`);
    },
  },
  {
    id: 'B9',
    what: 'joint_names 顺序颠倒',
    path: '/choreo/tracks[0]/skeleton/joint_names[0]',
    mutate: (pkg) => {
      const skeleton = at(pkg, 'choreo/tracks/0/skeleton');
      const names = [...(skeleton['joint_names'] as string[])];
      const first = names[0];
      const second = names[1];
      if (first === undefined || second === undefined) throw new Error('基包异常');
      names[0] = second;
      names[1] = first;
      skeleton['joint_names'] = names;
    },
  },
  {
    id: 'B10',
    what: 'joint_names 重复',
    path: '/choreo/tracks[0]/skeleton/joint_names[1]',
    mutate: (pkg) => {
      const skeleton = at(pkg, 'choreo/tracks/0/skeleton');
      skeleton['joint_names'] = Array.from({ length: 19 }, () => 'hips');
    },
  },
  {
    id: 'B11',
    what: 'joint_roles 整个缺失',
    path: '/choreo/tracks[0]/skeleton/joint_roles',
    mutate: (pkg) => {
      delete at(pkg, 'choreo/tracks/0/skeleton')['joint_roles'];
    },
  },
  // ⚠️ **B12（`joint_roles.head = "leg"`）不在本表里** —— 它**不是** schema-illegal：
  //   schema 的 `joint_roles.additionalProperties.enum` 允许**任一**关节取**任一**角色
  //   → 「角色 ↔ 关节」的对应关系**schema 表达不了** → **导入边界（ajv）同样不拦**。
  //   → 读包路径若拒收它，就会**比导入路径更严** → **两条路径分叉**（违反「不会分叉成两份真相源」）。
  //   → 处置见下面的「**不保证**」用例组（许可型断言）。
  {
    id: 'B13',
    what: 'joint_parents 为空',
    path: '/choreo/tracks[0]/skeleton/joint_parents.hips',
    mutate: (pkg) => {
      at(pkg, 'choreo/tracks/0/skeleton')['joint_parents'] = {};
    },
  },
  {
    id: 'B14',
    what: 'eight_counts 缺 beat_start / beat_end',
    path: '/beats/eight_counts[0]/beat_start',
    mutate: (pkg) => {
      const group = at(pkg, 'beats/eight_counts/0');
      delete group['beat_start'];
      delete group['beat_end'];
    },
  },
  {
    id: 'B15',
    what: 'eight_counts 整条为空',
    path: '/beats/eight_counts[0]/index',
    mutate: (pkg) => {
      at(pkg, 'beats')['eight_counts'] = [{}];
    },
  },
  {
    id: 'B16',
    what: 'eight_counts 的 index = 0',
    path: '/beats/eight_counts[0]/index',
    mutate: (pkg) => {
      at(pkg, 'beats/eight_counts/0')['index'] = 0;
    },
  },
  {
    id: 'B17',
    what: 'eight_counts 的 start / end 是字符串',
    path: '/beats/eight_counts[0]/start',
    mutate: (pkg) => {
      at(pkg, 'beats/eight_counts/0')['start'] = 'abc';
    },
  },
  {
    id: 'B18',
    what: 'beats.bpm = 0',
    path: '/beats/bpm',
    mutate: (pkg) => {
      at(pkg, 'beats')['bpm'] = 0;
    },
  },
  {
    id: 'B19',
    what: 'beats.bpm 为负',
    path: '/beats/bpm',
    mutate: (pkg) => {
      at(pkg, 'beats')['bpm'] = -5;
    },
  },
  {
    id: 'B20',
    what: 'beats.offset 为负',
    path: '/beats/offset',
    mutate: (pkg) => {
      at(pkg, 'beats')['offset'] = -3;
    },
  },
  {
    id: 'B21',
    what: 'beats[] 含负时间',
    path: '/beats/beats[0]',
    mutate: (pkg) => {
      const grid = at(pkg, 'beats')['beats'] as number[];
      grid[0] = -1;
    },
  },
  {
    id: 'B22',
    what: 'choreo.fps 不是整数',
    path: '/choreo/fps',
    mutate: (pkg) => {
      at(pkg, 'choreo')['fps'] = 30.5;
    },
  },
  {
    id: 'B23',
    what: 'choreo.fps 超过上限',
    path: '/choreo/fps',
    mutate: (pkg) => {
      at(pkg, 'choreo')['fps'] = 100000;
    },
  },
  {
    id: 'B24',
    what: 'choreo.duration 是字符串',
    path: '/choreo/duration',
    mutate: (pkg) => {
      at(pkg, 'choreo')['duration'] = 'abc';
    },
  },
  {
    id: 'B25',
    what: 'stage_rotation 不是数字',
    path: '/stage_rotation',
    mutate: (pkg) => {
      pkg['stage_rotation'] = 'abc';
    },
  },
  {
    id: 'B26',
    what: 'track.data 是路径穿越',
    path: '/choreo/tracks[0]/data',
    mutate: (pkg) => {
      at(pkg, 'choreo/tracks/0')['data'] = '../../evil.bin';
    },
  },
  {
    id: 'B27',
    what: 'track.data 是绝对 URL',
    path: '/choreo/tracks[0]/data',
    mutate: (pkg) => {
      at(pkg, 'choreo/tracks/0')['data'] = 'https://evil.example/x.bin';
    },
  },
  {
    id: 'B28',
    what: 'facing_overrides 的 reason 不在枚举内',
    path: '/annotations/facing_overrides[0]/reason',
    mutate: (pkg) => {
      at(pkg, 'annotations/facing_overrides/0')['reason'] = 'bogus';
    },
  },
  {
    id: 'B29',
    what: 'facing_overrides 缺 start / end',
    path: '/annotations/facing_overrides[0]/start',
    mutate: (pkg) => {
      const record = at(pkg, 'annotations/facing_overrides/0');
      delete record['start'];
      delete record['end'];
    },
  },
  {
    id: 'B30',
    what: 'members[].name 不是字符串',
    path: '/choreo/members[0]/name',
    mutate: (pkg) => {
      at(pkg, 'choreo/members/0')['name'] = 5;
    },
  },
  {
    id: 'B31',
    what: 'formation_events[].t 不是数字',
    path: '/choreo/formation_events[0]/t',
    mutate: (pkg) => {
      at(pkg, 'choreo')['formation_events'] = [{ t: 'x', type: 'formation_change' }];
    },
  },
];

describe('readMaterial · 运行期收窄（审计 Z1：非法值逐条不再静默穿过）', () => {
  it.each(CASES)('$id：$what → 被拒并报出 $path', ({ path, mutate }) => {
    const pkg = makeBasePackage() as unknown as Record<string, unknown>;
    mutate(pkg);

    const error = captureError(() => readMaterial(pkg, makeBaseMotion()));

    expect(error).toBeInstanceOf(PackageShapeError);
    expect((error as PackageShapeError).path).toBe(path);
  });

  it('30 条**拒收**用例 + 1 条**不保证**用例 = 31 条，一条都不许漏', () => {
    expect(CASES).toHaveLength(30);
    expect(CASES.map((item) => item.id)).toEqual(
      Array.from({ length: 31 }, (_unused, index) => `B${index + 1}`).filter(
        (id) => id !== 'B12',
      ),
    );
  });

  it('**合法**的包照常读出（收窄不是「什么都拒」）', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion());

    expect(material.id).toBe('test_song__music_show__edit01');
    expect(material.tracks).toHaveLength(2);
    expect(material.warnings).toHaveLength(0);
  });
});

describe('readMaterial · **不保证**的那一条（审计 Z1 的诚实登记）', () => {
  it('B12：角色与关节的对应关系**schema 表达不了** → 读包路径**不拒收**（与导入边界一致）', () => {
    // ⚠️ **处置 = 「显式登记为不保证」**（不是「静默穿过」）：
    //   `joint_roles.head = "leg"` 在 schema 里**合法**（`additionalProperties.enum` 允许任一角色）→
    //   **导入边界（ajv）也不拦** → 读包路径若拦它就会**比导入路径更严** → 两层分叉。
    //   → 本项目对「语义正确性」的态度：**登记**清楚（`实施方案.md` §3.2 / 计划 §4.4 的
    //     「读包路径保证的子集」里写明「角色的**语义正确性**不保证」），
    //     并要求**写入侧**保证（小屏降级若依赖角色语义，由写入侧保证）。
    const pkg = makeBasePackage() as unknown as Record<string, unknown>;
    const roles = at(pkg, 'choreo/tracks/0/skeleton/joint_roles');
    roles['head'] = 'leg';

    const material = readMaterial(pkg, makeBaseMotion());

    // 读得出（不报错）—— 且**角色仍在枚举内**（枚举是保证的）。
    expect(material.tracks).toHaveLength(2);
    // 对照：**枚举外**的角色仍被拒收（这才是读包路径保证的那部分）。
    roles['head'] = 'tail';
    const error = captureError(() => readMaterial(pkg, makeBaseMotion()));
    expect(error).toBeInstanceOf(PackageShapeError);
    expect((error as PackageShapeError).path).toBe(
      '/choreo/tracks[0]/skeleton/joint_roles.head',
    );
  });
});

describe('readMaterial · 「**不保证**」的三块（审计 AC5）—— 注入脏值仍放行且原样透传', () => {
  it('`annotations.sections`：类型完全错误的值**也放行**，并**原样透传**', () => {
    const pkg = makeBasePackage() as unknown as Record<string, unknown>;
    at(pkg, 'annotations')['sections'] = 12345;

    const material = readMaterial(pkg, makeBaseMotion());

    expect(material.annotations?.sections).toBe(12345);
  });

  it('`annotations.point_part`：不是对象也放行，并原样透传', () => {
    const pkg = makeBasePackage() as unknown as Record<string, unknown>;
    at(pkg, 'annotations')['point_part'] = 'not-an-object';

    const material = readMaterial(pkg, makeBaseMotion());

    expect(material.annotations?.point_part).toBe('not-an-object');
  });

  it('`annotations.cues`：元素形状不对也放行，并原样透传', () => {
    const pkg = makeBasePackage() as unknown as Record<string, unknown>;
    at(pkg, 'annotations')['cues'] = [{ t: 'x', type: 'nope' }];

    const material = readMaterial(pkg, makeBaseMotion());

    expect(material.annotations?.cues).toEqual([{ t: 'x', type: 'nope' }]);
  });
});

describe('readMaterial · 类型**不得过度承诺**（审计 Z1）', () => {
  it('`Material.pkg` 的类型是 `ReadPackage`，**不是** `V1`', () => {
    // ⚠️ **类型层断言**（不是运行时断言）：`ReadPackage` **不得**能被当成 `V1` ——
    //   教学标注那三块（`sections` / `point_part` / `cues`）在读包路径**不校验** → 类型是 `unknown`。
    //   → 若哪天有人把 `ReadPackage` 的定义改成「等于 `V1`」，**这里编译期就红**。
    type NotAssignableToV1 = ReadPackage extends V1 ? never : true;
    const check: NotAssignableToV1 = true;
    expect(check).toBe(true);
  });

  it('读包路径**不保证**教学标注（类型上标成 `unknown`）', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion());

    // `sections` / `point_part` / `cues` 在读包路径**不校验** → 类型是 `unknown`，
    // 下游必须**自己收窄**（这正是「类型告诉下游哪些字段没被验证过」的意义）。
    expect(material.annotations?.sections).toBeUndefined();
    expect(material.annotations?.point_part).toBeUndefined();
    expect(material.annotations?.cues).toBeUndefined();
    // 但**覆盖记录**是保证的（core 维护登记口 → 必定存在）。
    expect(material.annotations?.facing_overrides).toHaveLength(1);
  });
});
