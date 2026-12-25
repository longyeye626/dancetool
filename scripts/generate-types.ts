/**
 * 由 `schema/material.schema.json` 生成 `packages/material/src/core/material.types.ts`。
 *
 * - **唯一真相源 = schema**（`AGENTS.md` §3.4 规则 4 / §7.2）：改字段要改 schema，
 *   然后重新生成；**生成物禁止手改**（手改会被门禁 ④「生成物与仓库一致」当场抓住）。
 * - 重新生成：`node scripts/generate-types.ts`（门禁 ③ 会自动跑它）。
 *
 * ⚠️ **Node 的类型剥离**（`node <file>.ts`）**不支持** `enum` / `namespace` / 参数属性 ——
 *   门禁 ⑥ 用 `--erasableSyntaxOnly` 精确对齐这条限制 → 本文件只用 `type` / `interface`，
 *   不写任何运行期构造（那属于 `@material/core`，不是生成器）。
 */
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { compile } from 'json-schema-to-typescript';

/** 仓库根目录（本文件位于 `<root>/scripts/`）。 */
const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
/** 唯一真相源。 */
const SCHEMA_PATH = join(ROOT, 'schema', 'material.schema.json');
/** 产物：放在 `@material/core` 里（T05 的解析器会 import 它）。 */
const OUT_PATH = join(ROOT, 'packages', 'material', 'src', 'core', 'material.types.ts');

/** 形状未知的 JSON 值（schema 是外部输入，静态不可知）。 */
type JsonValue = string | number | boolean | null | JsonValue[] | { [key: string]: JsonValue };

/** `json-schema-to-typescript` 接受的 schema 形状（从它的函数签名取，避免额外依赖 `json-schema` 的类型）。 */
type SchemaInput = Parameters<typeof compile>[0];

/**
 * 把 draft 2020-12 的 `$defs` **机械**改写成 draft-07 的 `definitions`。
 *
 * ⚠️ **为什么必须改**：`json-schema-to-typescript` 只认 `definitions`；本项目的 schema 是
 *   draft 2020-12（用 `$defs`）→ 不改的话，产物里**只有引用、没有定义**
 *   （`export type V1 = …` 会指向一个根本不存在的类型）。
 * ⚠️ **只动键名与引用路径**：字段、约束、枚举、`description` 一律**原样保留**
 *   （遍历时只改 `$defs` 这个键，以及**只**出现在 `$ref` 里的 `#/$defs/…` 路径 ——
 *   `description` 里若出现同样的字样也**不会**被误改）。
 */
function toDefinitions(node: JsonValue): JsonValue {
  if (Array.isArray(node)) return node.map(toDefinitions);
  if (node === null || typeof node !== 'object') return node;
  const out: { [key: string]: JsonValue } = {};
  for (const [key, value] of Object.entries(node)) {
    if (key === '$defs') {
      out['definitions'] = toDefinitions(value);
      continue;
    }
    if (key === '$ref' && typeof value === 'string' && value.startsWith('#/$defs/')) {
      out[key] = value.replace('#/$defs/', '#/definitions/');
      continue;
    }
    out[key] = toDefinitions(value);
  }
  return out;
}

/**
 * 把 2020-12 的 `prefixItems`（+ `items: false`）**机械**改写成 draft-07 的**元组**形式 `items: [...]`。
 *
 * ⚠️ **为什么必须改**（审计 V1 · P2）：`json-schema-to-typescript` v16 **不认 2020-12 的
 *   `prefixItems`** → 它只看到 `items: false`，按「**不许有元素**」处理 → 产出 `never[]`。
 *   而 `never[]` 是**不可用**的类型：TS 里**连一个合法的 `Skeleton` 都构造不出来**
 *   （任何 `string[]` 都不满足 `never[]`）→ T05 的解析器与 T07 的 fixture 生成器只能 `as never[]` 强转
 *   → **类型从「帮助」变成「误导」**；而且 R5 的「**19 关节、顺序固定**」（`AGENTS.md` §3.2 的第一约束）
 *   被**整个丢掉**。⚠️ 而**没有任何门禁能抓它**：禁 any ✓ / tsc ✓（`never[]` 是合法 TS）/
 *   门禁 ④ ✓（产物确实忠实复现了生成器的输出）→ **静默失真**。
 * ⚠️ **不要改 schema 去迁就生成器**：schema 是**唯一真相源**，Python 侧（datamodel-code-generator 认
 *   `prefixItems` ✓）与 ajv 都按 **2020-12** 读它 —— 降级 schema 只会把正确的写法变成方言。
 *   → **只改生成器**：契约零变化 → `AGENTS.md` §11 的红线顺序**不触发** ✓。
 *
 * 改写后：产物是**恰好 19 个字面量的元组**（探针已验证 ✓，`any` 计数 0 ✓）——
 * 这正是「19 关节、顺序固定」在静态类型里**最强的表达**。
 */
function toTuple(node: JsonValue): JsonValue {
  if (Array.isArray(node)) return node.map(toTuple);
  if (node === null || typeof node !== 'object') return node;
  const out: { [key: string]: JsonValue } = {};
  for (const [key, value] of Object.entries(node)) {
    // `prefixItems` 由 `items` 接管（draft-07 的元组形式只有一个 `items`）。
    if (key === 'prefixItems') continue;
    // `items: false`（「不许有额外元素」）→ 元组本身已经表达了这个意思，直接丢掉。
    if (key === 'items' && value === false) continue;
    out[key] = toTuple(value);
  }
  const prefix = node['prefixItems'];
  if (Array.isArray(prefix)) {
    // ⚠️ 审计 W1：`prefixItems` 与**非 `false`** 的 `items` 同时存在时（2020-12 里 items 是
    //    「元组之后的额外元素」的 schema），draft-07 的元组形式表达不了它 → 下面写 out['items']
    //    会把 items 静默丢掉。→ **显式抛错**，而不是静默丢弃约束（与 V1 同一族：机械变换必须
    //    显式拒绝它表达不了的形状）。
    const extraItems = node['items'];
    if (extraItems !== undefined && extraItems !== false) {
      throw new Error(
        'generate-types: 同一 schema 节点同时出现 prefixItems 与非 false 的 items —— ' +
          'draft-07 元组形式无法无损表达「额外元素」的约束，拒绝静默丢弃（审计 W1）',
      );
    }
    out['items'] = toTuple(prefix);
  }
  return out;
}

/** 生成物的文件头（**禁止手改**）。 */
const BANNER = [
  '/* eslint-disable */',
  '/**',
  ' * 本文件是**生成物** —— 由 `scripts/generate-types.ts` 从 `schema/material.schema.json` 生成。',
  ' *',
  ' * ⚠️ **禁止手改**（`AGENTS.md` §7.2）：要改字段请改 schema，然后重新生成并一起提交。',
  ' *   手改会被门禁 ④「生成物与仓库一致」当场抓住。',
  ' *',
  ' * 重新生成：`node scripts/generate-types.ts`',
  ' */',
].join('\n');

/**
 * 生成 TS 类型并写入产物路径。
 */
async function main(): Promise<void> {
  const raw: JsonValue = JSON.parse(readFileSync(SCHEMA_PATH, 'utf8')) as JsonValue;
  // 两道机械变换：`$defs` → `definitions`（draft-07 的键名）、`prefixItems` → 元组（draft-07 的元组形式）。
  // ⚠️ **两道都不改字段、约束与语义** —— 只改**关键字的方言**，让生成器读得懂 2020-12 的写法。
  const transformed = toTuple(toDefinitions(raw)) as { [key: string]: JsonValue };

  // 根类型名固定为 `Material`：json-schema-to-typescript 用 schema 的 `title` 命名根类型，
  // 而本项目的 title 带中文与括号（「DanceTool 素材包 v1（Material Package v1）」）→ 名字不可用。
  // 原 title 仍保留在 schema 与 Pydantic 产物（`Field(title=…)`）里，没有丢。
  transformed['title'] = 'Material';

  const output = await compile(transformed as unknown as SchemaInput, 'Material', {
    bannerComment: BANNER,
    // 契约里的**每个** `$defs` 都要出类型（哪怕根类型暂时没引用到它 ——
    // 例如将来加的 v2 分支）：否则产物会少掉一整类定义。
    unreachableDefinitions: true,
    // 未知结构用 `unknown` 而不是 `any`（`AGENTS.md` §8 禁止 `any`；门禁 ⑦ 会扫）。
    unknownAny: false,
    // 不额外补 `additionalProperties` —— schema 里已经逐处写死了。
    additionalProperties: false,
    declareExternallyReferenced: true,
    cwd: ROOT,
  });

  mkdirSync(dirname(OUT_PATH), { recursive: true });
  writeFileSync(OUT_PATH, output.endsWith('\n') ? output : `${output}\n`, 'utf8');
  console.log(`已生成 ${OUT_PATH}`);
}

try {
  await main();
} catch (error) {
  console.error(`生成 TS 类型失败：${String(error)}`);
  process.exitCode = 1;
}
