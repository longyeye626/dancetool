/**
 * **数据面文案 → 纯文本**（实施计划 **§11** · 阶段 ⑦ / ⑧ · **审计 CE2 · P3**）。
 *
 * ⚠️ **为什么要有这一处兜底**：后端给界面的文案**本不该带 markdown**
 *   （留痕是 JSON · 不是文档）→ 后端那 20 处已经改掉（审计 **CE2 · P3**）
 *   → 但**别的服务路径**（管线报错 / 历史留痕 / 别的服务）的文案仍可能带 `**`
 *   → 界面是**纯文本渲染**（React 默认）→ 星号会**裸露**给用户看。
 * → 现在**渲染前**统一剥掉**成对**的 `**`（**兜底** · 不是让后端继续带）。
 *
 * ⚠️ **不写 markdown 解析器**：只剥 `**` 这**一个**标记
 *   → 别的 markdown 语法（`#` / `*` / `` ` ``）**一概不解释**。
 *
 * ⚠️ **落单的那个 `**` 保留**：成对剥掉，落单保留
 *   → 正文里**字面的** `**`（比如正则 `a**b`）不许被吃掉。
 */

/**
 * **把一段文案剥成纯文本**（剥掉**成对**的 `**` 强调标记）。
 *
 * @param text 原始文案（可为空串）
 * @returns 剥掉强调标记后的纯文本（**没有成对标记时原样返回**）
 */
export function toPlainText(text: string): string {
  const marks: number[] = [];
  let index = text.indexOf('**');
  while (index >= 0) {
    marks.push(index);
    index = text.indexOf('**', index + 2);
  }
  if (marks.length === 0) return text;
  // ⚠️ **落单的最后一个保留**（成对剥掉 → 落单的不动）。
  const stripCount = marks.length % 2 === 0 ? marks.length : marks.length - 1;
  let out = '';
  let cursor = 0;
  for (const mark of marks.slice(0, stripCount)) {
    out += text.slice(cursor, mark);
    cursor = mark + 2;
  }
  out += text.slice(cursor);
  return out;
}