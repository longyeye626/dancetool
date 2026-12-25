/**
 * 解析期错误类型。
 *
 * ⚠️ `后台工具实施计划.md` §4.4：「校验失败要给出**可定位的错误**（哪个字段、哪一帧、期望什么），
 * 不能只抛 `Invalid material`」→ 本文件的每个错误都带**字段路径**或**帧号**。
 */

/** 所有解析期错误的基类。 */
export class MaterialError extends Error {
  constructor(message: string, name: string) {
    super(message);
    this.name = name;
  }
}

/**
 * 未识别的 `schema_version`（`AGENTS.md` §3.4 规则 7）。
 *
 * ⚠️ **不静默降级、不猜测、不「尽力渲染」** —— 渲染错了用户还以为是素材本身的问题。
 */
export class UnsupportedSchemaVersionError extends MaterialError {
  /** 实际遇到的版本号（可能是 `undefined` —— 包里根本没有这个字段）。 */
  readonly version: unknown;

  constructor(version: unknown) {
    super(
      `未识别的 schema_version：${JSON.stringify(version) ?? 'undefined'} —— ` +
        '本解析器只支持 schema_version = 1（`AGENTS.md` §3.4 规则 7：未识别版本必须抛错，不得静默降级）。',
      'UnsupportedSchemaVersionError',
    );
    this.version = version;
  }
}

/** 一条 schema 校验失败（ajv）。 */
export interface SchemaIssue {
  /** 出错字段的 JSON 指针（`/` 开头；根为 `/`）。 */
  readonly path: string;
  /** 期望什么（ajv 的 message）。 */
  readonly message: string;
}

/** 整包 schema 校验失败（ajv 层）。 */
export class SchemaValidationError extends MaterialError {
  /** 全部失败项（可定位到字段）。 */
  readonly issues: readonly SchemaIssue[];

  constructor(issues: readonly SchemaIssue[]) {
    const shown = issues
      .slice(0, 8)
      .map((issue) => `${issue.path} ${issue.message}`)
      .join('；');
    const more = issues.length > 8 ? ` 等共 ${issues.length} 项` : '';
    super(`素材包不符合 schema/material.schema.json：${shown}${more}`, 'SchemaValidationError');
    this.issues = issues;
  }
}

/**
 * 硬校验失败（`实施方案.md` §3.2 的 ① ~ ⑫）。
 *
 * @param check 清单编号与简称（如 `⑤ beats[] 升序`）
 * @param path 出错字段的路径（如 `beats.beats[3]`）
 */
export class HardCheckError extends MaterialError {
  /** 清单编号与简称（与 `实施方案.md` §3.2 的编号一一对应）。 */
  readonly check: string;
  /** 出错字段路径。 */
  readonly path: string;

  constructor(check: string, path: string, detail: string) {
    super(`硬校验 ${check} 不通过：${path} —— ${detail}`, 'HardCheckError');
    this.check = check;
    this.path = path;
  }
}

/**
 * 读包路径的**运行期收窄**失败（包的基本形状不对 —— 不是 schema 校验失败）。
 *
 * ⚠️ **与 `SchemaValidationError` 的区别**（别混）：
 *   · `SchemaValidationError` = **ajv 整包校验**不通过（导入边界，`core/validate`）；
 *   · `PackageShapeError` = 读包路径**要用的字段**缺失 / 类型不对（`core/read` 的运行期收窄）。
 *   两者**不重叠**：读包路径**不做** ajv 校验，所以它自己的形状问题必须自己报（否则会炸成
 *   `Cannot read properties of undefined` —— 指不到病根）。
 */
export class PackageShapeError extends MaterialError {
  /** 出错字段路径（JSON 指针风格，如 `/choreo/tracks[0]/kind`）。 */
  readonly path: string;

  constructor(path: string, detail: string) {
    super(`素材包基本形状不对：${path} —— ${detail}`, 'PackageShapeError');
    this.path = path;
  }
}

/** 运动数据（`.bin`）的问题：缺文件、长度不符等。 */
export class TrackDataError extends MaterialError {
  /** 涉及的成员 id。 */
  readonly memberId: string;
  /** 包内相对路径。 */
  readonly data: string;

  constructor(memberId: string, data: string, detail: string) {
    super(`轨道数据错误（成员 ${memberId} · ${data}）：${detail}`, 'TrackDataError');
    this.memberId = memberId;
    this.data = data;
  }
}

/** 访问轨道时越界（帧号或关节号不合法）。 */
export class TrackAccessError extends MaterialError {
  constructor(detail: string) {
    super(`轨道访问越界：${detail}`, 'TrackAccessError');
  }
}