# DanceTool 审计报告（第二十三轮 · 2026-12-23 · V1 ~ V3 · **T04 实施审计**）

> **审计对象**：提交 `1d446e9`（`feat: T04 写 scripts/generate-types.ts 与 generate-models.py（生成物入库 + 三道门禁升级为 fail）`）+ `08a4ffc`（`docs: T04 实施记录 + 第二十二轮 U1 ~ U3 整改记录（收尾）`）—— **16 个文件**（其中 **5 个新增**）：
> `scripts/generate-types.ts`（新）、`scripts/generate-models.py`（新）、`packages/material/src/core/material.types.ts`（新·生成物）、`services/pipeline/src/pipeline/generated/material_models.py`（新·生成物）、`services/pipeline/src/pipeline/generated/__init__.py`（新）+ `scripts/check.mjs`、`packages/material/src/core/index.ts`、根 `package.json` / `pyproject.toml` / `pnpm-lock.yaml` / `uv.lock`、`schema/material.schema.json`（**只改 1 处 description**）、`实施方案.md` / `后台工具实施计划.md` / `README.md` / `AUDIT.md`。
> **审计基准**：*第二十二轮 AUDIT.md* 的 **U1 ~ U3**（3 个 P3） + `AGENTS.md` **§11 / §3.5 / §7.2 / §8 / §9 / §12**
> + `实施方案.md` §3.2 / §3.5 / §9.2.2 / §13.3 + `后台工具实施计划.md` §4.3 / §4.4 / §5.3 / §7.3 / §12.1 / 附录 B（T04 / M4 / M7）
> + `schema/material.schema.json`（唯一真相源）+ `scripts/check.mjs`（门禁链）+ `packages/material/fixtures/README.md` §7 / §9
> **审计日期**：2026-12-23
> **状态**：*本轮只写入本文件*（**未修改任何项目代码 / schema / 文档**；探针与临时改动已全部还原，§1.9 有实测）。
>
> ⚠️ **实施方的整改执行记录（§0.7 ~ §0.11）原文保留** —— 本文件是**审计轨迹**，各轮的**发现与判定原文一律不改写**，只把**状态类**表述就地更新（审计 D5 确立的口径）。
> ✅ **实施方整改（2026-12-23）**：**V1 ~ V3 已全部处置** —— 逐条见 **§0.12 整改执行记录**；
> **§3 / §4.0 / §4.1 / §5 / §7 的状态列已就地更新为「✅ 闭环」**（**各轮的发现与判定原文一律未改**）。
> ⚠️ **V1 只改生成器**（`prefixItems` → draft-07 元组的机械变换）→ **数据契约零变化** →
> `AGENTS.md` §11 的红线顺序**不触发**；**V2 / V3 写进 T05 的任务条目**（**未实现**，T05 未开工）。
> ⚠️ **第二十轮的发现原文（T1 ~ T3）也原文保留**，移入 **附录 A**（本轮**不删轨迹**）。
> ⚠️ **本轮未推进 T05 及以后**（core / player 实现、fixture 本体均未开始）。
> ⚠️ **本轮未执行任何整改** —— §5 的动作**待批准**。

---

## 0. 结论摘要

### 0.1 一句话结论 + **施工指令**

> 🟡 **施工指令：T04 判为「有条件通过」—— 先修完 V1（一个 P2）再开 T05。**
>
> **T04 的骨架是对的**：两个生成器写得**规范**（确定性、约束不丢、枚举用 `Literal`、未知结构用 `unknown`、依赖落在**根**、产物过 ruff）；
> **M4 / M7 两条遗留事项落地 ✓**（依赖在根 `package.json` / `pyproject.toml`；门禁 ③ / ④ / ⑥ **从 skip 升级为 fail** ✓ 且实测生效）；
> **生成物入库 ✓**（受控文件 34 → 39）；**未越界** ✓（core / player 仍是空壳、fixture 未造）；**契约零变化** ✓（schema 只改 1 处 description）→ §11 顺序**不触发** ✓。
> **Python 侧的产物保真度很高**（探针 12 条逐条实测：日期的形状 + 日历、`beats: []` / `downbeats: []` 被拒、19 关节的**顺序**被强制、未知字段被拒 ✓）。
>
> **但 TS 侧的产物有一处**不可用**：**`joint_names: never[]`** ——
> `json-schema-to-typescript` v16 **不认 draft 2020-12 的 `prefixItems`** → 把 `items: false` 当成「不许有元素」→
> 产出 `never[]`（**无法构造任何合法骨架**），并**丢掉 R5 的「19 关节、顺序固定」**（Python 侧生成正确 ✓）。
> **没有任何门禁能抓它**：禁 any ✓、tsc ✓（`never[]` 是合法 TS）、④ 一致性 ✓（产物确实忠实复现了生成器输出）→ **静默失真**。
>
> **本轮新发现 1 个 P2 + 2 个 P3**：**V1**（`joint_names: never[]`）、**V2**（「19 个关节必须全部给出」在两套生成物里都丢了）、**V3**（**运行期由谁校验「包满足 schema」没有写明** → schema 表达得了的约束在运行期可能**无人执行**）。
>
> **为什么建议先修 V1 再开 T05**：T05 的解析器与 T07 的 fixture 生成器**都要用这些类型** ——
> 现在写就会撞上 `never[]`（TS 里连一个合法的 `Skeleton` 都构造不出来，只能 `as never[]` 强转 → **类型从「帮助」变成「误导」**）。
> **V1 的修法本轮已由探针验证**：`prefixItems` + `items: false` → 机械改写成 draft-07 的 `items: [...]` →
> 产物**正是 19 元组字面量** ✓、`any` 计数 **0** ✓ → **只改生成器、不改契约、不触发 §11**。

### 0.2 U1 ~ U3 与 T04 的验收核对（本轮独立实测，逐条）

| # | 项 | 本轮独立实测 | 判定 |
|---|---|---|---|
| **U1** | 计划 §5.3 的指针 §7.1 → §7.3 | 第 **1082** 行已改成「见 **§7.3** 的时间轴清单」✓ | ✅ **闭环** |
| **U2** | 漂移的载体统一改成「**在作业上标记**」；删掉时序不成立的「导入时的提示」 | 9 处措辞已统一 ✓；**「导入时的提示」全仓 0 命中** ✓；schema 的 description 里也改了 ✓ | ✅ **闭环** |
| **U3** | §0.11 里那句不可复现的「0 命中」 | 已改成「**5 处命中，全是引述**（无一是仍然生效的口径）」✓ | ✅ **闭环** |
| **T04-①** | 依赖落在**根**（M4） | `json-schema-to-typescript@^16.0.0` 在**根** `package.json` ✓；`datamodel-code-generator>=0.116.0` 在**根** `pyproject.toml` 的 dev 组 ✓ | ✅ **合规** |
| **T04-②** | 两个生成器存在、能跑、产物入库 | `scripts/generate-types.ts`（106 行）、`scripts/generate-models.py`（75 行）✓；两个产物**已入库** ✓（受控文件 34 → 39）；门禁 ③ 实跑「类型与模型已重新生成」✓、门禁 ④ 实跑「生成物与仓库一致」✓ | ✅ **通过** |
| **T04-③** | M7：③ / ④ / ⑥ 从 skip → fail | `scripts/check.mjs` 三处均改为 `fail` ✓；**实测生效**：③ / ④ / ⑥ 三步现在都是 **[通过]**（不再是 skip）✓；④ 保留了审计 **J1** 的「未跟踪 = 失败」逻辑（`git ls-files --error-unmatch`）✓ | ✅ **通过** |
| **T04-④** | 产物保真度（**两端**） | **Python 侧**：12 条探针逐条符合预期 ✓（日期形状 + 日历、`beats: []` / `downbeats: []` 被拒、19 关节**顺序**被强制、未知字段被拒、`extra="forbid"` ✓、`min_length=1` ✓）；**TS 侧**：字段与 `required` 逐项一致 ✓、**无 `any`** ✓，**但 `joint_names` 是 `never[]`** ✗ → **V1** | ⚠️ **Python 侧通过；TS 侧有一处 P2** |
| **T04-⑤** | 确定性（门禁 ④ 不能永远变红） | `--disable-timestamp` ✓；实测连续两次生成**产物一致**（门禁 ④ 通过即证）✓ | ✅ **通过** |
| **T04-⑥** | 未越界 | `packages/material/src/core/` = `index.ts`（空壳 + 一行导出）+ 生成物；`player/` 仍是空壳 ✓；`fixtures/` 仍只有 README ✓；**未写解析器 / 未造 fixture** ✓ | ✅ **合规** |
| **T04-⑦** | 契约零变化 → §11 不触发 | schema 只改 **1 处 description**（漂移载体措辞）✓；把 description 去掉后**形状逐行一致** ✓ | ✅ **合规** |
| **门禁链** | 17 步 | 本轮实测 **12 通过 / 4 跳过 / 1 失败**；唯一失败 = **pnpm store 操作锁的权限问题**（§1.5 注）→ 正常环境 **13 / 4 / 0** ✓（与实施方记录一致） | ✅ **与记录一致** |

### 0.3 更早轮次的闭环状态（复核）

| # | 结论 | 本轮实测 | 判定 |
|---|---|---|---|
| **U1 ~ U3**（第二十二轮） | 见 §0.2 | **3/3 闭环** ✓ | ✅ **闭环** |
| **T1 ~ T3**（第二十轮） | 三份副本 / 漂移载体 / 吸附规则 | 未回归 ✓ | ✅ **维持闭环** |
| **S1 ~ S5**（第十九轮） | 示例 / 判据分型 / 落包口径 / `beats[]` 下限 / `end` 语义 | 回归重测**无回退** ✓（§1.6） | ✅ **维持闭环** |
| **R1 ~ R5 / Q1 / P1 ~ P3 / O1 ~ O4 / N1 ~ N6** | 见 §4 台账 | 未回归 ✓ | ✅ **维持闭环** |

### 0.4 本轮新发现汇总（**编号未用字母** —— 第二十三轮沿用 **V**）

| 级别 | 数量 | 编号 |
|---|---|---|
| **P0** | **0** | ——（连续第十一轮无 P0） |
| **P1** | **0** | ——（连续第十一轮无 P1） |
| **P2** | **1** | **V1**（生成的 TS 里 `joint_names: never[]` —— **不可用**且丢掉 R5 的 19 关节定序；**无门禁能抓**；修法已验证） |
| **P3** | **2** | **V2**（「19 个关节必须全部给出」在**两套**生成物里都丢了）、**V3**（**运行期由谁校验「包满足 schema」没写明** → schema 表达得了的约束可能**无人执行**） |

### 0.5 **施工指令：T04「有条件通过」—— 先修 V1，再开 T05**

| 项 | 判定 | 理由 |
|---|---|---|
| **T04** | 🟡 **有条件通过** | 骨架、门禁、依赖、确定性、边界**全部合规** ✓；**但产物的 TS 侧有一处不可用类型**（V1） |
| **V1** | 🚧 **开 T05 之前必须修** | T05 的解析器 / T07 的 fixture 生成器都要用这些类型 → `never[]` 会逼出 `as never[]` 强转 → **类型从帮助变成误导**；**修法已验证**（`prefixItems`+`items:false` → draft-07 的 `items:[...]`）→ **只改生成器、不改契约、不触发 §11**，修完门禁 ③ / ④ 自动校验 |
| **V2 / V3** | ⏳ 与 V1 同批 / 与 **T05** 同批 | V2 是生成器的表达力边界（同一根因）；V3 是 **T05 的规格待办**（解析器要不要用 ajv 校验整包） |
| **T05** | ⏳ **等 V1 修完再开** | 一次开干净的活，比写完再回来改类型便宜 |
| **T07** | ⏳ 按序（T05 / T06 之后） | fixture 规格**已完整** ✓（「4/4 第一次真的成立」✓） |
| **R1 ~ R21** | ✅ **一条未动** | 本轮未动红线**内容**；`AGENTS.md` 本轮**未动** ✓ |

### 0.6 实施方自检复核（第二十二轮 §0.11 与 T04 实施记录的自检断言，逐条实测）

| 实施方自检原文 | 本轮实测 | 判定 |
|---|---|---|
| 「TS 侧生成 **19 个导出类型**（… + 根 Material），**无 `any`** ✓」 | 产物里 `export` 恰为 **20 条**（19 个类型 + 根 `Material` 别名）✓；全仓 `any` 扫描 **0 命中** ✓ | ✅ **属实** |
| 「生成的类型与 schema 的 `required` **逐项一致** ✓（含 `frame_count`）」 | 逐字段核对**属实** ✓（`V1` 的 `required` 齐全、`frame_count` 必填 ✓）—— 但这句话只覆盖**字段层**，**没覆盖类型层**（`joint_names` 的类型就不对）→ **V1** | ⚠️ **字段层属实、类型层有洞** → **V1** |
| 「Python 侧 `extra="forbid"` ✓、`beats.beats[]` 带 `min_length=1` ✓（S4 的下限真的带进来了）」 | 探针复现 ✓（`beats=[]` → `too_short` ✓；未知字段 → `extra_forbidden` ✓；`min_length=1` ✓） | ✅ **属实** |
| 「门禁链：**17 步 = 13 通过 / 4 跳过 / 0 失败** ✓ —— ③ 生成 / ④ 生成物一致 / ⑥ scripts 类型检查从 skip 转 pass」 | 本轮实测 **12 / 4 / 1**（唯一失败 = pnpm store 锁的**权限**问题，§1.5 注）→ 正常环境即 **13 / 4 / 0** ✓；③ / ④ / ⑥ 三步**实测为 [通过]** ✓ | ✅ **属实（环境注记）** |
| 「入库前 ② / ④ 按预期变红（锁文件与产物尚未进 HEAD —— **这正是 M7 生效的证据**）」 | 认可这个自证方式 ✓（**先红后绿**是 M7 生效的最强证据） | ✅ **属实** |


### 0.7 实施方整改执行记录（第十六轮 · 2026-12-17）

> **本节由实施方写入**：审计方写的**判定原文一律未改**，只把**状态类**表述就地更新。
> 整改依据 = 第十六轮 AUDIT.md 的「建议的最小动作清单」；**未推进 T04 及以后**（生成器 / core / player / fixture 本体均未开始）。

| # | 级别 | 实施方处置 | 落点 | 自检结果 |
|---|---|---|---|---|
| **P1** | P3 | `实施方案.md` 的**头部 3 处 + 第 482 行**改成**事实状态**（schema 已于 2026-12-17 定稿 / 字段集已冻结 / 改字段要走 §11 流程）；**历史表（§13.3-A 的 A 表）未动** | `实施方案.md` 第 4 / 11 / 12 / 482 行 | 头部与 §13.3-A **不再互相打架** ✓；与 `AGENTS.md`「以其头部为准」一致 ✓ |
| **P2** | P3 | 三处日期补 **`format: date`**（`pattern` 与 `format` 同时生效 → 形状 + 日历都查） | `schema/material.schema.json` | 探针实测：`2026-13-45` / `2026-02-30` / 非闰年 `2026-02-29` **被拒** ✓；闰年 `2024-02-29` 与 `2026-02-28` **通过** ✓；形状错的 `2026-1-1` **被拒** ✓ |
| **P3** | P3 | 取**方案 A**：`choreo.frame_count` **提为必填**，按 `AGENTS.md` §11 的顺序（`实施方案.md` §3.5 → `AGENTS.md` §3.5 + §12 变更记录 → schema）；另把 5 条「**JSON Schema 表达不了**」的约束**登记给解析器**（`beats[]` 升序 / `beat_end ≥ beat_start` / `facing_override.start ≤ end` / `duration = frame_count ÷ fps` / `members[].member_id` 对应某条轨） | `实施方案.md` + `AGENTS.md` + `schema/material.schema.json` | 探针实测：「有轨道但缺 `frame_count`」**被拒** ✓（含空素材）；**四个 fixture 的规格仍全过** ✓；§3.2 的示例**一字未改**仍过 ✓ |
| **O1** | P3 | 漂移自检读 `tsconfig.base.json` 时**先剥 JSONC 注释**再解析（解析失败会给出**指向病根**的说明） | `scripts/check.mjs` `stripJsonComments()` | 探针实测：基座里加一行注释 → **不再误伤**（门禁链仍 10 / 7 / 0）✓ |
| **O2** | P3 | 门禁 ⑬ 的命中**按「文件 + 行号 + 规则」去重** | `scripts/check.mjs` | 探针实测：模板插值里的十六进制色值 → **只报一条** ✓（此前报两次、计数虚高） |
| **O3** | P3 | 模板插值的命中**行号取插值自己所在的那一行**（不是模板起始行） | `scripts/check.mjs` `extractTemplateInterpolations()` | 探针实测：多行模板 → 命中指向**插值所在行** ✓（此前指向模板起始行） |
| **O4** | P3 | 规格 §3.1 **不再引用必填清单的序号**（「第三项」→「**轨道级**的那一项」）—— 序号会随清单变动而失效（本次清单已因 P3 变过一次）；同类的另两处「第 1 项」也一并去掉 | `packages/material/fixtures/README.md` | 规格里已无「第 N 项」式引用 ✓ |

**顺带修掉一个同源的行号偏移**（修 O2 时暴露）：「保留字符串」模式下**多行字符串的换行被数了两遍** →
其后每一行的行号都会偏 → 已改为「保留原文就不再补换行」（`stripCommentsAndStrings()` 的两个分支）。

**门禁链复测**（`node scripts/check.mjs`）：**17 步 = 10 通过 / 7 跳过 / 0 失败** ✓

### 0.8 实施方整改执行记录（第十七轮 · 2026-12-22）

> **本节由实施方写入**：审计方写的**判定原文一律未改**，只把**状态类**表述就地更新。
> 整改依据 = 第十七轮 AUDIT.md 的「建议的最小动作清单」第 1 条（**Q1**）；**未推进 T04 及以后**
> （生成器 / core / player / fixture 本体均未开始）。

| # | 级别 | 实施方处置 | 落点 | 自检结果 |
|---|---|---|---|---|
| **Q1** | P3 | ① **两份「解析器的硬校验」清单各补 5 条**（P3 登记给解析器的约束：`beats[]` 升序 / `eight_counts[].beat_end ≥ beat_start` / `facing_overrides[].start ≤ end` / `duration = frame_count ÷ fps`（容差 ≤ 1 帧）/ `members[].member_id` 对应某条轨）；② 两处的 **③ duration 优先级**改口径：`choreo.duration` 可选、**`choreo.frame_count` 必填** → 优先级首项 `frame_count / fps` **永远可用**，并注明「**`frame_count` 缺失 = 包非法 → 由 schema 当场拒掉**，**不是 duration 的兜底分支**」（「三者都缺」分支**不可达**） | `实施方案.md` §3.2「解析器的硬校验」（④ 之后新增 ⑤ ~ ⑨）+ `后台工具实施计划.md` §4.4「解析器的硬校验」（③ 之后新增 ④ ~ ⑧） | 两份清单**逐条对齐**（各 5 条，一条不差）✓；**全仓再无「frame_count 都是可选 / 三者都缺」的残留措辞** ✓；清单与 schema 的 description **口径一致** ✓ |

**两处补充说明**（实施方在落地时写进清单，避免实现者误读）：

| 项 | 说明 |
|---|---|
| **`choreo.duration` 本身仍是可选字段** | 「`duration = frame_count ÷ fps`」这条硬校验**只在 `duration` 存在时生效** —— 缺省**不算违规**（`AGENTS.md` §3.5：必填清单之外的字段一律可选）。缺省时 duration 由 `frame_count ÷ fps` 推出 |
| **清单与 schema 的关系** | schema 的 description 是**唯一真相源**（约束的原始登记处），两份清单是**实现者的工作单** —— 两者必须一致；只登记进 schema 而不进清单 = 约束**静默失效**（这正是 Q1 的成因） |

**门禁链复测**（`node scripts/check.mjs`）：**17 步 = 10 通过 / 7 跳过 / 0 失败** ✓（本轮**只改文档**，门禁 ⑤「文档示例可校验」仍 pass ✓）

> 📌 **本轮数据契约零变化**：`choreo.frame_count` **早在第十六轮就已是必填**（`AGENTS.md` §3.5 + §12 变更记录 + schema 三处一致）——
> 本轮只是**把上一轮的契约变更补同步到两份派生清单** → `AGENTS.md` §11 的「先方案 → 再红线 → 最后代码」顺序**不触发**；
> §11 **规则 5**（引用红线 / 数据契约的文档必须在同一次变更中同步）**已履行**：两份清单**同批**改完。
> 📌 **M4 / M7 不在本轮执行**（第十七轮 AUDIT.md §5 第 2 条）：二者的执行属 **T04**，**已登记在 `后台工具实施计划.md` 附录 B T04** ✓ ——
> 按「不擅自推进项目进度」的指示**留待 T04 落地时照做**（依赖落点 / 三步由 skip 升级为 fail）。

### 0.9 实施方整改执行记录（第十八轮 · 2026-12-22）

> **本节由实施方写入**：审计方写的**判定原文一律未改**，只把**状态类**表述就地更新。
> 整改依据 = 本文件 §5 的「建议的最小动作清单」第 1 ~ 5 条（**R1 ~ R5**）；**未推进 T04 及以后**
> （生成器 / core / player / fixture 本体均未开始；**未新增任何文件**）。

| # | 级别 | 实施方处置 | 落点 | 自检结果 |
|---|---|---|---|---|
| **R1** | P2 | ① `beats[]` **补成 16 项**（`1.234` 起、步长 `0.46875`）—— **时间一个数都没改**，现有 `start` / `end` 全部保持；`downbeats` 补成 4/4 自洽的 4 项（`1.234 / 3.109 / 4.984 / 6.859` = `beats[0/4/8/12]`）；② §3.2 的**自检段落补验到数组末尾**（`beats[8]` / `beats[12]` / `beats[15]` / 网格末端边界 / 两组 `end`），并写明「原自检只验到 `beats[4]` → 数组被截断时照样全绿」 | `实施方案.md` §3.2（示例 + 自检段落） | 探针实测：示例的 `beats[]` 长度 = **16** ✓、升序 ✓、**11 个悬空拍序号清零** ✓；两组拍序号 **0..7 / 8..15** 全部**在范围内** ✓；`start == beats[beat_start]` ✓、`end == beats[beat_end] + 1 拍` ✓；`downbeats` 4 项**全部落在 `beats[]` 里**且在 4/4 网格上 ✓；**门禁 ⑤ 仍 pass** ✓ |
| **R2** | P2 | ① **schema 三处补登记**：第 157 行 `eight_count`（拍序号越界 → **由解析器硬校验**）、第 378 行 `facing_override.member_id`（对应某条轨 → **由解析器硬校验**）、第 144 行 `downbeats`（**不一致时记 warning**、不硬报错 → 措辞用「**由解析器校验**」，**不带**「硬校验」标记）；② **两份清单同批**补 ⑩ ~ ⑫（方案侧 ⑩ ~ ⑫ / 计划侧 ⑩ ~ ⑫），并写清语义（越界 = **数据损坏**；指向不存在的成员 → 不变式 ⑧ **假红**） | `schema/material.schema.json`（第 144 / 157 / 378 行）+ `实施方案.md` §3.2 + `后台工具实施计划.md` §4.4 | 探针实测：schema 里带「**由解析器硬校验**」标记的描述 **6 → 8 处** ✓（+ 第 144 行「由解析器校验」1 处，共 **9 处登记**）；反例探针：`beat_end` 改成 20（`beats.length = 16`）→ **违反 ⑩**、而 **schema 形状校验仍通过** ✓（证实「门禁 ⑤ 抓不到」—— 只能靠硬校验 ⑩ 拦） |
| **R3** | P3 | ① 门禁 ④ 的单测消费清单补「**解析器拒绝路径**（① ~ ⑫ 每条至少一个反例，`expect(() => parse(bad)).toThrow()`；反例**就地改字段** → **不新增任何 fixture 文件**）」；② 附录 B **T05** 写明「首批单测必须含 ① ~ ⑫ 的反例」 | `packages/material/fixtures/README.md` §9（门禁 ④ 行）+ `后台工具实施计划.md` 附录 B T05 | 两处**同批**写明 ✓；**未新增任何 fixture 文件** ✓（仓库内文件数不变） |
| **R4** | P3 | 两份清单的 ③ 改成**单源口径**：`duration = choreo.frame_count ÷ choreo.fps` **恒可用**；`choreo.duration` **若存在**只是**冗余声明**（必须相等，容差 ≤ 1 帧，见 ⑧），**不作为独立来源**；并注明旧口径的第 2 / 3 级在 v1 **都不可达** → **不要实现，也不要为它们写单测用例** | `实施方案.md` §3.2 + `后台工具实施计划.md` §4.4 | 两份**同批**改 ✓；探针实测：示例 `duration = 1875 ÷ 30 = 62.5` **与包内 `duration` 相等** ✓（冗余声明自洽） |
| **R5** | P3 | 采纳审计的**推荐做法**：把 ④「`choreo.tracks` **允许为空数组**」补进 §4.4，并把两侧清单**重排为同一顺序、同一编号（① ~ ⑫）** → 两份**逐条一一对应**；同时写明「**写「`tracks` 非空」的直觉检查会让 v1-empty 被判非法**」 | `后台工具实施计划.md` §4.4 | 两侧清单**条目数一致（各 12 条）、编号与顺序逐条一致** ✓；⚠️ **实施方的措辞已收窄**：不再笼统说「两份清单逐条对齐」，而是「**新增/变更的条目**逐条一致；两侧**整体**为 ① ~ ⑫ 同一顺序」 ✓ |

**探针实测（示例的内部自洽，12 条硬校验逐条）**：

~~~text
=== 示例解析成功（实施方案.md 第 325 ~ 435 行）===
schema 形状校验（门禁 ⑤ 同款）: 通过
  [通过] beats[] 长度 = 16（合法拍序号 0..15）
  [通过] beats[] 升序（⑤）        [通过] downbeats ⊆ beats[]（4 项，⑫）
  [通过] downbeats 落在 4/4 网格    [通过] eight_counts 拍序号在范围内（0..7 / 8..15，⑩）
  [通过] beat_end ≥ beat_start（⑥） [通过] start == beats[beat_start] / end == beats[beat_end] + 1 拍
  [通过] duration = frame_count ÷ fps（1875/30 = 62.5 = 包内 duration，⑧）
  [通过] members[].member_id 对应某条轨（⑨）  [通过] facing_overrides[].member_id 对应某条轨（⑪）
  [通过] facing_overrides[].start ≤ end（⑦）  [通过] joint_parents 父存在且下标更小（①）
=== 反例探针 ===
  beat_end 改成 20（beats.length = 16）→ 违反 ⑩ → parser 应报错
  schema 形状校验：仍然通过（门禁 ⑤ 抓不到 → 只能靠硬校验 ⑩ 拦）
~~~

**门禁链复测**（`node scripts/check.mjs`）：**17 步 = 10 通过 / 7 跳过 / 0 失败** ✓
（门禁 ⑤「文档示例可校验」仍 **pass** ✓ —— 示例改大后**不需要**改 schema；
`packages/material/fixtures/README.md` §7 的四张 fixture 规格表与 schema 的**形状规则均未动** → 4/4 仍成立 ✓）
> ⚠️ **本行已被第十九轮证伪并更正**（审计 S1）：「4/4 仍成立」**从来就不成立** ——
> 严格按各 fixture **自己的字段表**拼装时，`v1-no-formation` 与 `v1-empty` **被 ajv 拒收**（缺必填字段）；
> 那句「4/4」是**探针替规格补上了规格没写的字段**才绿的 → **恒真断言**。
> 真正的 4/4 直到第十九轮（S1）把 §7.3 / §7.4 的字段表补齐后才成立 —— 见 **§0.10**。

> 📌 **本轮数据契约零变化**：schema 只改了 **description 文本**（把已有的叙述**升级为硬校验登记**）——
> **不新增 / 不删除 / 不改语义**任何字段 → `schema_version` **不递增**、v1 字段集**仍冻结** ✓；
> `AGENTS.md` §11 的「先方案 → 再红线 → 最后代码」顺序**不触发**；R1 ~ R21 **一条未动** ✓；
> §11 **规则 5** 的跨文档同步义务已履行（两份清单 + schema + 规格 + README **同批**改完）。
> 📌 **M4 / M7 不在本轮执行**（本文件 §5 第 6 条）：二者的执行属 **T04**，**已登记在 `后台工具实施计划.md` 附录 B T04** ✓ ——
> 按「不擅自推进项目进度」的指示**留待 T04 落地时照做**（依赖落点 / 三步由 skip 升级为 fail）。
> 📌 **一条值得留档的教训**（本轮 R2 ~ R5 归纳）：**「清单补齐 ≠ 清单正确」** ——
> 补齐之后**必须再问一次「这份清单是不是全部」**（R2 漏**约束** / R3 漏**验收** / R5 漏**条目**，
> 三条都发生在「清单已经补齐之后」）；且**两个方向都要查**：
> 只登记进 schema 而不进清单 = 约束**静默失效**（Q1）；只写进清单而没在 schema 里登记 = 实现者**无从发现它存在**（R2）。

### 0.10 实施方整改执行记录（第十九轮 · 2026-12-22）

> **本节由实施方写入**：审计方写的**判定原文一律未改**，只把**状态类**表述就地更新。
> 整改依据 = 本文件 §5 的「建议的最小动作清单」第 1 ~ 6 条（**S1 ~ S5**）；**未推进 T04 及以后**
> （生成器 / core / player / fixture 本体均未开始；**未新增任何文件**）。

| # | 级别 | 实施方处置 | 落点 | 自检结果 |
|---|---|---|---|---|
| **S1** | P2 | ① §7.3（`v1-no-formation`）补 `song`（只给 `version_type: "live"`）/ `source`（只给 `kind` / `url` / `license`）/ `beats`（`bpm: 120`、`offset: 0`、`beats: [0.0]`、`downbeats: [0.0]`、`eight_counts: []`）三行；② §7.4（`v1-empty`）补 `song`（只给 `version_type: "other"`）/ `source` 两行；③ §7 开头**写死验收判据**：「**探针只写各 fixture 自己的字段表里有的字段**（一个都不多补），少一个必填字段就该红」 | `packages/material/fixtures/README.md` §7 / §7.3 / §7.4 | 探针实测（**只写表里有的字段**）：`v1-minimal` **通过** ✓、`v1-no-formation` **通过** ✓、`v1-empty` **通过** ✓、`v1-full`（§7.2 未动）**通过** ✓ → **4/4 第一次真的成立**；反例探针：删掉 `v1-no-formation` 的 `song` → **被拒** ✓、删掉 `v1-empty` 的 `source` → **被拒** ✓（探针**不再替规格补全**） |
| **S2** | P3 | 两处（门禁 ④ 的单测消费清单 + 附录 B **T05**）改成**分型判据**：**拒绝型 8 条**（① ⑤ ⑥ ⑦ ⑧ ⑨ ⑩ ⑪）各 1 个 `toThrow`；**降级型 ②** / **警告型 ⑫** 断言「**不抛** + 有 warning」；**许可型 ④** 断言「空 `tracks` **不抛**」；**公式型 ③** **无独立反例**（失败面由 ⑧ 覆盖，并注明「③ 旧口径的第 2 / 3 级**不可达**，不要为它们写用例」） | `packages/material/fixtures/README.md` §9（门禁 ④ 行）+ `后台工具实施计划.md` 附录 B T05 | 两处**同批**改 ✓；**12 条 → 拒绝型 8 + 降级型 1 + 许可型 1 + 警告型 1 + 公式型 1**（合计 12，无遗漏无重复）✓ |
| **S3** | P3 | **写死：落包写「吸附到 `beats[]` 后的拍时间」**（= 该 downbeat 对应的那一拍的时间，**不是**检测到的原始脉冲）—— 理由：`beats[]` 是唯一真相源；成组规则的 `anchor` 是**下标**（写检测值会出现「下标对得上、时间对不上」的分裂）；写检测值会让 ⑫ 对每份真实素材都误报 → **警告恒响 = 噪音**。「拍点漂移」仍用**检测值**判定（> 50 ms → 标红、**不自动改网格**），**不写进包**；并注明「若将来改成写检测值，⑫ 必须带 50 ms 容差（沿用既有阈值，不另发明）」 | `实施方案.md` §3.2 + §5.5.2 + `后台工具实施计划.md` §5.3 + `schema/material.schema.json`（`downbeats` description）+ 两份清单的 ⑫ | 五处**同批**写明 ✓；探针实测：`v1-full` 与示例的 `downbeats` **全部落在 `beats[]` 里** ✓；⑫ 在两份清单里明确为「**写入侧**的一致性抽查（**不是恒真断言**：写入侧写错就会响）」✓ |
| **S4** | P3 | `beats` 加 **`minItems: 1`** + description 补「**至少 1 项**」；**按 `AGENTS.md` §11 的顺序**执行：**方案（§3.2 的 beats 时间语义 + §3.5 的「必填 vs 可选」表）→ 红线（`AGENTS.md` §3.5 + §12 变更记录）→ schema**；v1 **尚未发布** → 字段集**仍可调**（§3.4 规则 2）→ 不算破坏冻结 | `实施方案.md` + `AGENTS.md`（§3.5 / §12）+ `schema/material.schema.json` | 探针实测：`beats: []` 现在被 ajv **拒收** ✓（`/beats/beats must NOT have fewer than 1 items`）；**四个 fixture 与 §3.2 的示例都已有 ≥ 1 项** → **不打破任何样本** ✓；**§11 流程三步齐备**（方案 → 红线 → schema）✓；R1 ~ R21 **一条未动** ✓ |
| **S5** | P3 | schema 的 `end` description **写死语义**：「`end` = 该组**之后**的边界 = `beats[beat_end + 1]`（= 下一组的 `start`）；⚠️ **可以越过最后一拍**（网格末端的下一个边界，**不在 `beats[]` 里**）—— **不受「≤ 最后一拍」约束**」；两份清单在 ⑥ 下注明「**由 `beat_start` / `beat_end` 蕴含，不单独校验**」（**不另发明更严的规则**） | `schema/material.schema.json`（`eight_count.end`）+ 两份清单的 ⑥ | 探针实测：示例第 1 组 `end = 4.984 = beats[8]` ✓；第 2 组 `end = 8.734` **越过最后一拍 8.265**（网格末端的下一边界，**合法**）✓；`v1-full` 的组 `end = 4.0` 同理 ✓；**门禁 ⑤ 仍 pass** ✓（示例没有被新语义判非法） |

**探针实测（摘要）**：

~~~text
=== S1：严格按各 fixture 自己的字段表拼装（只写表里有的字段）===
  [通过] v1-minimal   [通过] v1-no-formation   [通过] v1-empty   [通过] v1-full（§7.2 未动）
=== S1 反例：少一个必填字段就红（探针不再替规格补全）===
  v1-no-formation 删掉 song   → [被拒 ✓] must have required property 'song'
  v1-empty 删掉 source        → [被拒 ✓] must have required property 'source'
=== S4：beats: [] 现在被 schema 拒掉 ===
  v1-empty 的 beats[] 改成 [] → [被拒 ✓] /beats/beats must NOT have fewer than 1 items
=== S5：示例的 end == beats[beat_end + 1]（可越过最后一拍）===
  组 1: end = 4.984 = beats[8] ✓     组 2: end = 8.734（越过最后一拍 8.265，合法）✓
=== 门禁 ⑤ 同款：示例过 schema 校验 ===   [通过]
~~~

**门禁链复测**（`node scripts/check.mjs`）：**17 步 = 10 通过 / 7 跳过 / 0 失败** ✓（门禁 ⑤ 仍 **pass** ✓）

> 📌 **本轮 S4 改了数据契约**（收紧 `beats[]` 的下限）→ 已按 `AGENTS.md` §11 的顺序执行：
> **`实施方案.md`（第 1 步 ✓）→ `AGENTS.md`（第 2 步 ✓：§3.5 + §12 变更记录）→ schema（第 3、4 步 ✓）**；
> R1 ~ R21 **一条未动** ✓；§11 **规则 5** 的跨文档同步义务已履行（方案 + 红线 + schema + 两份清单 + 规格 + 计划 + README **同批**改完）。
> 📌 **S1 ~ S3 / S5 不改契约**（口径澄清与登记补齐）→ §11 的红线顺序**不触发**。
> 📌 **未推进 T04 及以后**：类型 / 模型生成器（T04）、core / player（T05 ~ T09）、fixture 本体（T07）**均未开始**。
> 📌 **M4 / M7 不在本轮执行**（本文件 §5 第 7 条）：二者的执行属 **T04**，**已登记在 `后台工具实施计划.md` 附录 B T04** ✓ ——
> 按「不擅自推进项目进度」的指示**留待 T04 落地时照做**（依赖落点 / 三步由 skip 升级为 fail）。
> 📌 **一条值得留档的教训**（本轮 S1 归纳）：**「没变」不等于「对」** ——
> 「规格没动 + schema 形状没动 → 4/4 仍成立」这句话连续三轮都是**探针替规格补了字段**才绿的；
> → **判据（`AGENTS.md` §9「独立真值」原则在 fixture 规格上的落地）**：
> **断言的输入必须只来自规格本身** —— 探针**只写表里有的字段**，少一个必填字段就红。
> （已写进 `packages/material/fixtures/README.md` §7 开头，作为后续每一轮的**默认判据**。）

### 0.11 实施方整改执行记录（第二十轮 · 2026-12-23）

> **本节由实施方写入**：审计方写的**判定原文一律未改**，只把**状态类**表述就地更新。
> 整改依据 = 本文件 §5 的「建议的最小动作清单」第 1 ~ 4 条（**T1 ~ T3** + README 指针）；
> **未推进 T04 及以后**（生成器 / core / player / fixture 本体均未开始；**未新增任何文件**）。
> 📌 **第二十一轮（2026-12-23）复核**：**无新内容可审** → **0 个新发现**；本记录即对该轮的回应。

| # | 级别 | 实施方处置 | 落点 | 自检结果 |
|---|---|---|---|---|
| **T1** | P3 | ① 计划文档 §4.3 **第 1 条**补「`beats` 必填，且 **`beats.beats[]` 与 `beats.downbeats[]` 各至少 1 项**（审计 S4：收紧 —— 空网格与硬校验 ⑩ / ⑫ **自相矛盾** → schema `minItems: 1`；`AGENTS.md` §3.5 与方案 §3.5 的表**同款**）」；② §4.3 **第 4 条**补「`beats.beats[]` **同样 `minItems: 1`**（与 `downbeats[]` 的下限对称，别以为只有 downbeats 有下限）」；③ `AGENTS.md` §12 的措辞改成「**追加变更注记**（清单行本身**未改** —— 清单行**表达不了**「数组至少 1 项」）」 | `后台工具实施计划.md` §4.3（第 1 / 第 4 条）+ `AGENTS.md` §12 | 三份「必填字段清单」副本**补齐 3/3** ✓（红线 §3.5 ✅ / 方案 §3.5 表 ✅ / **计划 §4.3 第 1 条 ✅**）；§4.3 第 4 条**不再只提 `downbeats[]`** ✓；§12 的描述与实际落点**一致** ✓ |
| **T2** | P3 | 取**方案 B（漂移不进包）**，并把承诺改成**实话**：漂移 → **记进作业日志 / 导入时的提示**（**不进包**；**工具端时间轴看不到它**）、**不自动改网格**；**同时**在计划 §7.3「时间轴必须显示的内容」与方案 §5.6 的时间轴清单里**明确不含**「拍点漂移」。⚠️ 选 B 不选 A（漂移进 `annotations.cues`）的理由：A 要给「教学提示点」加「数据质量警告」的语义，**与「半拍插入只加 cue」打架**（审计自己标注了这条代价）→ 属**契约级裁决**，不在 P3 文档整改的范围 | `后台工具实施计划.md` §5.3（③）+ §7.3 + `实施方案.md` §3.2 / §5.5.2 ④ / §5.6 + schema 的 `downbeats` description | 全仓 grep「**时间轴标红**」→ **0 命中** ✓（承诺与载体一致）；三处载体（包 / `beats.json` / 时间轴清单）**都不含**漂移 → **不再有悬空的承诺** ✓；§7.3 的清单**明确写了不含它** ✓ |
| **T3** | P3 | **写死吸附规则**：**落到时间上最近的那一拍**（**不设容差**；漂移另由 50 ms 阈值单独判定，**不改网格**、**不改变吸附结果**）—— **不是**按 bpm 理论位置反推、**不是**「容差内才吸附」；并**据此明确 ⑫ 的地位**：它是**写入侧的 sanity check**（**正常写入时恒成立**，**不会因规格歧义而响**；只有**写入侧忘了吸附 / 写错**才会响 → **不检查素材质量**）。**五处同批** | `实施方案.md` §3.2 + §5.5.2 + `后台工具实施计划.md` §5.3 + `schema/material.schema.json`（`downbeats` description）+ 两份清单的 ⑫ | 全仓 grep「吸附」→ **每一处都带规则**（不再有「它对应的那一拍」这种**循环定义**）✓；⑫ 的地位在**五处**均写明「写入侧 sanity check / 不会因规格歧义而响」✓；**数据契约零变化**（只补 description 文本）✓ |

**门禁链复测**（`node scripts/check.mjs`）：**17 步 = 10 通过 / 7 跳过 / 0 失败** ✓（门禁 ⑤「文档示例可校验」仍 **pass** ✓）

> 📌 **本轮数据契约零变化**（只补口径与措辞，不新增 / 不删除 / 不改语义任何字段）→
> `AGENTS.md` §11 的红线顺序**不触发**（**T1 只改 `AGENTS.md` §12 的记录措辞**，§3 的清单本身未动）；
> R1 ~ R21 **一条未动** ✓；§11 **规则 5** 的跨文档同步义务已履行。
> 📌 **未推进 T04 及以后**：类型 / 模型生成器（T04）、core / player（T05 ~ T09）、fixture 本体（T07）**均未开始**。
> 📌 **M4 / M7 不在本轮执行**（本文件 §5 第 5 条）：二者的执行属 **T04**，**已登记在 `后台工具实施计划.md` 附录 B T04** ✓ ——
> 按「不擅自推进项目进度」的指示**留待 T04 落地时照做**（依赖落点 / 三步由 skip 升级为 fail）。
> 📌 **一条值得留档的教训**（本轮 T2 / T3 归纳）：**「承诺必须有载体」「规则必须可判定」** ——
> 「时间轴标红」是一句**没有数据可标的承诺**（包不写、中间产物不写、时间轴清单里也没有）；
> 「它对应的那一拍」是一句**循环定义**（最近的一拍？容差内才吸附？按 bpm 反推？三种都讲得通，
> 而 ⑫ 的行为因此**完全相反**）→
> **判据**：写规格时，凡是「**会出现**」的提示，都要能指出**它落在哪个载体上**；
> 凡是「**对应**某个东西」的选择，都要能给出**可判定的规则**（而不是「对应的那一个」）。

### 0.12 实施方整改执行记录（第二十三轮 · 2026-12-23 · **T04 实施审计**）

> **本节由实施方写入**：审计方写的**判定原文一律未改**，只把**状态类**表述就地更新。
> 整改依据 = 本文件 §5 的「建议的最小动作清单」第 1 ~ 4 条（**V1 / V3 / V2** + README 指针）；
> **未推进 T05 及以后**（core / player 实现、fixture 本体均未开始）。

| # | 级别 | 实施方处置 | 落点 | 自检结果 |
|---|---|---|---|---|
| **V1** | P2 | 在 `scripts/generate-types.ts` 里**再加一道机械变换**：把 2020-12 的 `prefixItems`（+ `items: false`）改写成 draft-07 的**元组**形式 `items: [...]`；并在生成器注释里写明「**为什么**要这道变换」（与 `$defs` 那条同理）。⚠️ **不改 schema 去迁就生成器**（schema 是唯一真相源，Python 侧与 ajv 都按 2020-12 读它）→ **契约零变化 → §11 不触发** ✓；改完**重新生成并提交产物** | `scripts/generate-types.ts` + 重新生成 `packages/material/src/core/material.types.ts` | 探针实测：产物的 `joint_names` 现在是**恰好 19 个字面量的元组** ✓（`"hips" … "r_toe"`）；**正例探针**：按 schema 写一个合法的 `Skeleton` 字面量 → **类型检查通过** ✓（**不再需要 `as never[]` 强转**）；**反例探针**：把前两个关节**颠倒** → **编译期报错** ✓（`Type '"spine"' is not assignable to type '"hips"'`）→ **R5 的「19 关节、顺序固定」第一次在 TS 类型里被表达出来** ✓；`any` 计数 **0** ✓；TS 包严格类型检查 ✓；门禁 ④ 一致性 ✓ |
| **V2** | P3 | **随 V3 一起关闭**（不单独改生成器 —— 那是「`required` + `additionalProperties`」组合在静态类型里的**表达力边界**，不是生成器的错）：V3 决定「**解析器用 ajv 校验整包**」→ 第 ① 层由 schema 兜住，**`joint_roles` 的「19 键全在」自动被兜住** ✓ | 见 V3（`后台工具实施计划.md` 附录 B **T05**） | 「19 个关节必须全部给出」这条约束**有了运行期的执行点**（ajv 按 schema 的 `required` 判）✓；⚠️ 该结论是**规格层**的（T05 未开工 → 解析器**尚未实现**）—— 已在 T05 条目里写成**开工前必须做的事** ✓ |
| **V3** | P3 | **写进 T05 的任务条目**（**开工前定**，本轮**不实现**）：采纳**方案 A** —— 解析器**先用 ajv 校验整包**（schema 与 ajv + ajv-formats 都已在仓里 ✓），**再做 §3.2 的 12 条硬校验**；错误信息必须**可定位**（§4.4 已要求）。⚠️ **代价与退路一并写进条目**：ajv 从根 devDependency 变成 `@material/material` 的**运行期依赖**（产品端 bundle 约 +40 KB gzip）；若日后体积不可接受 → 改为「工具端全量 ajv + 产品端只跑 12 条 + ⑬ ⑭ 两条」的分工（清单 12 → 14 条）。两份硬校验清单**同批**补**分层注**：「本清单只管 schema 表达不了的那部分，schema 表达得了的由 ajv 的整包校验兜住」 | `后台工具实施计划.md` 附录 B **T05** + §4.4 的分层注 + `实施方案.md` §3.2 的分层注 | 分层注**两份同批**写明 ✓；T05 条目里 **ajv → 12 条**的顺序、代价、退路**齐备** ✓；**T05 未开工**（本轮只写规格，不实现）✓ |

**门禁链复测**（`node scripts/check.mjs`）：**17 步 = 13 通过 / 4 跳过 / 0 失败** ✓（③ 生成 / ④ 生成物一致 / ⑥ scripts 类型检查**仍为 pass** ✓；门禁 ⑤ 文档示例仍 pass ✓）

> 📌 **本轮数据契约零变化**（只改**生成器**与文档；schema 一字未动）→ `AGENTS.md` §11 的红线顺序**不触发** ✓；
> R1 ~ R21 **一条未动** ✓；§11 **规则 5** 的跨文档同步义务已履行（两份清单的**分层注**同批写 ✓）。
> 📌 **未推进 T05 及以后**：core / player（T05 ~ T09）、fixture 本体（T07）**均未开始**。
> 📌 **一条值得留档的教训**（本轮 V1 / V3 归纳）：**「类型 ≠ 校验」** ——
> 生成的类型是 schema 的**静态投影**，而**投影会丢约束**（TS 侧丢 `prefixItems`、两端都丢 `allOf` 与
> 「`required` + `additionalProperties`」的组合）→ **必须有第三道「运行期按 schema 校验」**，
> 否则**约束只是文档**。
> ⚠️ 附带一条工程教训：**「四道门禁全绿」不等于「产物对」** —— 门禁 ④ 守的是「产物 == 重新生成的结果」，
> **不是**「产物 == 契约」；生成器与生成物之间**自洽**，产物照样可能是错的 →
> **契约 ↔ 产物**这条线要靠**人眼 + 探针**（本轮就是探针抓到的）。
---

---

---

---

---

---

## 1. 本轮独立复核 —— 确认没问题的部分（可复现）

### 1.1 变更范围核对：**16 个文件、5 个新增、依赖各加在根**

~~~
$ git diff --stat 1ed2266 HEAD
 16 files changed, 1800 insertions(+), 212 deletions(-)
$ git diff --name-status 1ed2266 HEAD | grep -c '^A'
5                            ← 新增：两个生成器 + 两个生成物 + 生成物包的 __init__.py
$ git ls-files | Measure-Object | Select-Object -ExpandProperty Count
39                            ← 34 → 39（+5 全是本任务该有的）
~~~

| 变更 | 内容 | 是否越线 | 判定 |
|---|---|---|---|
| `scripts/generate-types.ts`（新） | schema → TS 类型；`$defs`→`definitions` 的**机械**变换；`unknownAny:false`；`unreachableDefinitions:true` | ❌ T04 的正当产出 | ✅ 合规 ✓ |
| `scripts/generate-models.py`（新） | schema → Pydantic v2 模型；`--disable-timestamp` / `--formatters ruff-*` / `--field-constraints` / `--enum-field-as-literal all` | ❌ 同上 | ✅ 合规 ✓ |
| `packages/material/src/core/material.types.ts`（新·生成物） | 355 行，**已入库** ✓ | ❌ 生成物 | ✅ 合规 ✓（但内容有 **V1**） |
| `services/pipeline/src/pipeline/generated/material_models.py`（新·生成物） | 492 行，**已入库** ✓ | ❌ 生成物 | ✅ 合规 ✓ |
| `scripts/check.mjs` | ③ / ④ / ⑥ 三步 **skip → fail**（M7）；④ 保留 J1 的「未跟踪 = 失败」 | ❌ 只加严、不放松 | ✅ 合规 ✓ |
| 根 `package.json` / `pyproject.toml` + 两个锁文件 | 生成器依赖加在**根**（M4）✓；E501 的 `per-file-ignores` **只**针对生成物目录、**只**豁免 E501 | ❌ 其余 lint 规则照常 | ✅ 合规 ✓ |
| `packages/material/src/core/index.ts` | 加一行 `export * from './material.types.js'` | ❌ | ✅ 合规 ✓ |
| `schema/material.schema.json` | **只改 1 处 description**（漂移载体措辞，U2 的同批） | ❌ 形状零变化 | ✅ **§11 不触发** ✓ |
| `实施方案.md` / `后台工具实施计划.md` / `README.md` / `AUDIT.md` | 头部 + T04 实施记录 + 附录 B T04 标记 `[x]` + 状态指针 | ❌ 状态 / 记录类 | ✅ 合规 ✓ |
| **`AGENTS.md`** | **不在改动清单里** ✓ | — | ✅ **红线一条未动** ✓ |

### 1.2 两个生成器的**关键设计**复核（9 个要点逐条）

| # | 要点 | 实测 | 判定 |
|---|---|---|---|
| 1 | 依赖落点（M4） | 根 `package.json` / 根 `pyproject.toml` ✓ | ✅ |
| 2 | `$defs` → `definitions` 的**机械**变换 | 变换函数只改 `$defs` 键名与**值以 `#/$defs/` 开头的 `$ref`**；`description` 里的同名字样**不会**被误改 ✓（探针：产物里的 description 与 schema 逐字一致） | ✅ |
| 3 | 确定性 | `--disable-timestamp` ✓；门禁 ④ 实跑通过 ✓（= 连续两次生成一致） | ✅ |
| 4 | 产物要过 ruff | `--formatters ruff-check ruff-format` ✓；门禁的 ruff 两步**实测通过** ✓ | ✅ |
| 5 | 约束不丢 | `--field-constraints --use-annotated` ✓；探针：`beats=[]` → `too_short` ✓、`downbeats=[]` → `too_short` ✓ | ✅ |
| 6 | 枚举用 `Literal` | TS 侧 `Literal` 联合 ✓、Python 侧 `Literal[...]` ✓ | ✅ |
| 7 | 未知结构用 `unknown` | `unknownAny: false` ✓；产物里 `any` **0 命中** ✓ | ✅ |
| 8 | 长行豁免 | `per-file-ignores` **只**给 `generated/*.py`、**只** E501 ✓；其余规则照常（产物里 `extra="forbid"` 等都被 ruff 查着 ✓） | ✅ |
| 9 | 类型要够得着 | `core/index.ts` 导出生成物 ✓（本包的 `exports` 只暴露 `./core`） | ✅ |

### 1.3 M7 的**三道门禁**实测：从 skip 变成 fail，且**真的会红**

~~~
--- 生成类型 / 模型 ---   [通过] 类型与模型已重新生成。
--- 生成物与仓库一致 --- [通过] 生成物与仓库一致（packages/material/src/core/material.types.ts、
                       services/pipeline/src/pipeline/generated/material_models.py）。
--- TS 类型检查（scripts/）--- [通过] scripts/ 下的 TypeScript 类型检查通过（1 个文件）。
--- TS 禁 any 扫描 ---   [通过] 未发现显式 any（扫描仓库内全部 8 个 TS / TSX 文件）。
~~~

→ **三步都从 skip 变成 pass** ✓（M7 落地）；
→ 实施方自证「入库前 ② / ④ 按预期变红」= **先红后绿**，是 M7 生效的**最强证据** ✓（审计 M7 / J5 的验收要求）✓

### 1.4 门禁链实测：**17 步**（**12 通过 / 4 跳过 / 1 失败**；唯一失败是**环境权限**）

~~~
$ node scripts/check.mjs
--- 环境准备 ---            [通过]   --- 锁文件未漂移 ---      [失败] ← 见下方环境注记
--- 生成类型 / 模型 ---     [通过]   --- 生成物与仓库一致 ---   [通过]
--- TS 类型检查（TS 包）--- [通过]   --- TS 类型检查（scripts/）--- [通过]
--- TS 禁 any 扫描 ---      [通过]   --- TS 单测 ---            [跳过]
--- Python 格式 / 静态检查 / 单测 ---  [通过] × 3
--- CI 门禁 ① / ② / ③ ---  [跳过] × 3
--- CI 门禁 ⑤ 文档示例可校验 ---  [通过]
--- 门禁 ⑬ 共享层红线 grep ---       [通过]
--- 门禁清单完整性自检 ---            [通过]
=== 汇总：12 通过 / 7 跳过 / 1 失败 →（正常环境 13 / 4 / 0）===
~~~

> ⚠️ **环境注记（不是发现，先看原始输出再下结论）**：本沙箱里 `%LOCALAPPDATA%` 不可写 →
> pnpm 的 store 操作锁打不开 → 第 ② 步失败。**这不是锁文件漂移**（原始输出：
> `Error: ERR_PNPM_STORE_DIR_OPEN_OPERATION_LOCK … 拒绝访问 (os error 5)` —— 该步把原始输出一并带出，审计 **K3** 的整改成果 ✓）。
> 把 `UV_CACHE_DIR` 指向可写目录后其余步骤**全绿** → 正常环境即 **13 通过 / 4 跳过 / 0 失败** ✓。

### 1.5 生成物的**保真度探针**（两端各跑一遍）

**Python 侧（`material_models.py`）—— 12 条逐条实测**：

~~~
  [ACCEPTED] Date 2026-12-01 (valid)
  [REJECTED] Date 2026-13-45 (schema rejects)  (date_from_datetime_parsing)
  [REJECTED] Date 2026-02-30 (schema rejects)  (date_from_datetime_parsing)
  [REJECTED] Date 2026-1-1 (schema pattern rejects)  (date_from_datetime_parsing)
  [REJECTED] Date 2026-12-01T10:00:00 (schema pattern rejects)  (date_from_datetime_inexact)
  [REJECTED] beats=[] (schema minItems:1 rejects)  (too_short)
  [REJECTED] downbeats=[] (schema minItems:1 rejects)  (too_short)
  [REJECTED] joint_names reversed (schema prefixItems rejects)  (literal_error)
  [REJECTED] joint_names 18 items (schema rejects)  (missing)
  [REJECTED] joint_names +nose (schema rejects)  (too_long)
  [REJECTED] V1 unknown extra field (schema additionalProperties:false rejects)  (extra_forbidden)
  [ACCEPTED] beats descending (schema cannot express -> accepted, parser must catch)   ← ⑤ ⑥ 的活 ✓
  [ACCEPTED] eight_count beat_end > beat_start (parser must catch)                     ← ⑥ 的活 ✓
~~~

→ **Python 侧保真度很高** ✓：日历、形状、`minItems`、19 关节的**顺序**、`additionalProperties:false` 全部带进来了 ✓；
**该由 parser 管的（⑤ 升序 / ⑥ beat_end ≥ beat_start）正确地没有被模型越权拦下** ✓（分层正确）。

**TS 侧（`material.types.ts`）**：

~~~
  joint_names: never[];        ← ✗ V1（详见 §2）
  joint_roles: { [k: string]: "head" | "torso" | ... };   ← 丢了「19 个全在」→ V2
  beats: [number, ...number[]];                            ← minItems:1 带进来了 ✓
  downbeats: [number, ...number[]];                        ← minItems:1 带进来了 ✓
  schema_version: 1;  id: string;  song: Song;  source: Source;  beats: Beats;  choreo: Choreo;   ← required 逐项一致 ✓
  全文件 any 命中 = 0 ✓
~~~

### 1.6 回归重测：**第十九 / 二十轮的成果全部保持**

~~~
  [通过] §3.2 示例过 schema
  [通过] v1-minimal / v1-no-formation / v1-empty （只写表里有的字段）
  [ 被拒 ✓ ] beats=[]
~~~

### 1.7 **确定性**复核：产物可重复生成

门禁 ④ 实跑「生成物与仓库一致」= **连续生成的结果与仓库里的一字不差** ✓ → 确定性成立 ✓（`--disable-timestamp` 生效 ✓）。

### 1.8 未越界核对

~~~
$ Get-ChildItem packages/material/src/core  → index.ts（空壳 + 一行导出）、material.types.ts（生成物）
$ Get-ChildItem packages/material/src/player → index.ts（空壳，未动 ✓）
$ Get-ChildItem packages/material/fixtures  → README.md（未造 fixture ✓）
$ Get-ChildItem services/pipeline/src/pipeline → __init__.py、generated/（生成物）
~~~

→ **未写 core 实现（无 parse.ts / stride.ts / track.ts）、未写 player、未造 fixture** ✓ —— **未推进 T05 及以后** ✓

### 1.9 探针复原 + 本轮边界

~~~
$ git status --porcelain -uall
 M AUDIT.md                            ← 本轮只写这一个文件
$ git ls-files | Measure-Object | Select-Object -ExpandProperty Count → 39   ← 未新增任何受控文件 ✓
~~~

→ 探针脚本（Node / Python）写在**系统临时目录**，仓库内零新增 ✓；**未改动任何项目代码 / schema / 文档** ✓

---

## 2. 本轮新发现（逐条）

### V1 〔P2〕生成的 TS 类型里 `joint_names: never[]` —— **不可用**，且丢掉 R5 的「19 关节、顺序固定」

**位置**：`packages/material/src/core/material.types.ts` 第 **256** 行（生成物）· 根因在 `scripts/generate-types.ts` 的输入变换

**原文（现状）**：

~~~
  /**
   * 19 个语义关节，顺序固定（R5）。顺序即二进制里的下标顺序，不得变动。
   *
   * @minItems 19
   * @maxItems 19
   */
  joint_names: never[];
~~~

而 schema 的原文（第 158 ~ 175 行）是：

~~~
"joint_names": {
  "type": "array", "minItems": 19, "maxItems": 19,
  "prefixItems": [ {"const": "hips"}, {"const": "spine"}, … 共 19 项 ],
  "items": false,
  "description": "19 个语义关节，顺序固定（R5）。顺序即二进制里的下标顺序，不得变动。"
}
~~~

**事实（探针实测）**：

~~~
=== 复现（现状：不改 prefixItems）===
   joint_names: never[];

=== 试验：prefixItems + items:false → items:[...]（draft-07 元组形式）===
   joint_names: [ "hips", "spine", "chest", "neck", "head", "l_shoulder", "l_elbow", "l_wrist",
                  "r_shoulder", "r_elbow", "r_wrist", "l_hip", "l_knee", "l_ankle", "l_toe",
                  "r_hip", "r_knee", "r_ankle", "r_toe" ];
  试验产物里的 any 出现次数 = 0
~~~

→ **根因**：`json-schema-to-typescript` v16 **只认 draft-07/2019-09 一族的关键字** →
**不认 2020-12 的 `prefixItems`** → 只看到 `items: false` → 按「**不许有元素**」处理 → 产出 `never[]`。
（**Python 侧没有这个问题**：`datamodel-code-generator` 认 `prefixItems` → 产出 19 元组字面量 ✓，探针实测「顺序颠倒 / 少一个 / 多一个」**全被拒** ✓。）

**为什么值得提**：

1. **这个类型**不可用**：`never[]` 意味着「一个 `never` 的数组」→ **TS 里连一个合法的 `Skeleton` 都构造不出来**
   （任何 `string[]` 都不满足 `never[]`）→ T05 的解析器与 T07 的 fixture 生成器**只能 `as never[]` 强转** →
   **类型从「帮助」变成「误导」**（它看起来在约束你，实际拦不住任何东西，还挡死一切正确用法）。
2. **丢的是 R5 的核心不变式**：「19 个关节，**顺序固定**，顺序即二进制里的下标顺序」——
   这是 `AGENTS.md` §3.2 的**第一约束**（二进制布局的下标顺序全靠它）；
   **Python 侧把它表达成了 19 元组字面量** ✓（那是这个不变式**最强的静态表达**），**TS 侧一个字都没留**。
3. **没有任何门禁能抓**：
   - 门禁 ⑦「禁 any」→ 产物里**没有** `any` ✓ 通过；
   - 门禁 ⑤ / ⑥（tsc）→ `never[]` 是**合法 TS** ✓ 通过；
   - 门禁 ④「生成物与仓库一致」→ 产物**确实忠实复现了生成器的输出** ✓ 通过（**它守的是「产物 == 重新生成的结果」，不是「产物 == 契约」**）；
   → **四道门禁全绿，而产物是错的** —— 这正是本项目最贵的那一类：**静默失真**。
4. **形状与第十六轮 N1 同族**：N1 是「规格漏了必填字段 → 照规格造出来的包过不了校验」，
   这次是「**生成物与契约不符** → 照生成物写出来的代码编译不过 / 只能强转」。

**建议**（**修法本轮已由探针验证**，只改生成器、**不改契约**、**不触发 §11**）：

在 `scripts/generate-types.ts` 的 `toDefinitions()` 之后**再加一道机械变换**：

~~~
/** 把 2020-12 的 `prefixItems`（+ `items: false`）改写成 draft-07 的元组形式 `items: [...]`。 */
function toTuple(node) {
  // prefixItems → items；items:false（不许有额外元素）→ 直接丢掉
}
~~~

→ 产物变成**恰好 19 个字面量的元组** ✓（探针实测），`any` 计数 **0** ✓；
→ 改完**重新生成并提交产物**（门禁 ③ / ④ 会自动校验「产物 == 重新生成的结果」✓）；
→ **同时**在生成器的注释里写明「**为什么**要这道变换」（与 `$defs` 那条同理：变换会改产物形状，必须留痕）。

> ⚠️ **不要**改 schema 来迁就生成器（那会把 `prefixItems` 这个 2020-12 的正确写法降级成 draft-07 的方言，
> 而 schema 是**唯一真相源**、Python 侧与 ajv 都按 2020-12 读它 ✓）。

---

### V2 〔P3〕「19 个关节必须全部给出」在**两套**生成物里都丢了

**位置**：`packages/material/src/core/material.types.ts`（`joint_roles`）与 `services/pipeline/src/pipeline/generated/material_models.py`（`joint_roles`）

**事实**：schema 的 `joint_roles` 同时有 **`required`（19 个关节全在）** 与 **`additionalProperties`（值域）** 与 **`propertyNames`**。
生成物把 `required` 那一半**丢了**：

| 侧 | 生成物 | 探针实测 |
|---|---|---|
| Python | `joint_roles: dict[Literal["hips", …], "head" \| "torso" | …]` | `joint_roles = {}` → **[接受]** ✗（schema 要求 19 个全在） |
| TS | `joint_roles: { [k: string]: "head" \| "torso" | … }` | 类型允许**任意子集**（含空）✗ |

（对照：`joint_parents` 因为 schema 里**显式声明了 `hips`** → Python 侧生成了**必填字段** → `joint_parents = {}` → **[拒绝]** ✓。）

**为什么值得提**：

1. 「**19 个关节必须全部给出，不能省略**」是 schema 写死的（`AGENTS.md` §3.2 同款），
   **却在两端都表达不出来** → **这条约束只剩 schema 一个执行点**。
2. 与 **V3** 叠加就危险了：schema 表达得了、生成物表达不了、§3.2 的 12 条硬校验里**也没有**它
   → **运行期可能无人执行**（见 V3）。
3. **这不是生成器的「错」**，是「`required` + `additionalProperties`」这个组合在**静态类型里没有对应物**
   （dict / 索引签名都表达不了「这 19 个键必须在」）。→ **要靠 V3 的答案兜住**。

**建议**（**不单独改生成器**，随 V3 一起解决）：
- 若 V3 决定「**解析器用 ajv 校验整包**」→ 这条约束**自动被兜住** ✓（本条即可关闭）；
- 若决定「解析器手写校验」→ **必须**把「`joint_roles` / `joint_parents` 的 19 个键全在」补进 §3.2 的硬校验清单。

---

### V3 〔P3〕**运行期由谁校验「包满足 schema」没有写明** → schema 表达得了的约束可能**无人执行**

**位置**：`实施方案.md` §3.2「解析器的硬校验」① ~ ⑫（**只列 schema 表达不了的**）+ `后台工具实施计划.md` §4.4（同款）+ 生成的 TS / Python 模型

**事实**：这个项目的约束分三层，**但第三层没人认领**：

| 层 | 约束 | 谁执行 | 状态 |
|---|---|---|---|
| ① | schema **表达得了**的（`required` / `additionalProperties:false` / `enum` / `const` / `minItems` / `pattern` / `format` / `track` 的 `allOf` 条件 / `joint_roles` 的 19 键全在） | **？** | ❌ **没有写明** |
| ② | schema 表达**不了**的 12 条（§3.2 的 ① ~ ⑫） | 解析器（TS） | ✅ 已写死 |
| ③ | 生成物表达不了的（`allOf` 条件、`joint_roles` 的 19 键全在、`propertyNames`） | **？** | ❌ **没有写明**（→ **V2**） |

- **解析器清单**（§3.2 / §4.4）**只**列第 ② 层 —— 这本身是**对的**（第 ① 层当然该由 schema 管）；
- **但全仓没有任何一处**写明「**运行期会用 schema 校验整包**」：
  `ajv` 只出现在**门禁 ⑤（校验文档示例）**与门禁登记表里；
  工具端的解析器（T05）清单里**没有**「先 ajv 校验整包」这一步；
  管线侧写包用的是 **Pydantic 模型** → 而它**同样表达不了**第 ③ 层（探针：`Track(kind="full")` **无 `skeleton` 被接受** ✗、`Track(kind="root")` **带 `skeleton` 也被接受** ✗）。

**为什么值得提**：

1. **第 ① / ③ 层的约束一旦无人执行，后果正是本项目反复点名的形态**：
   「**数据损坏 → 解析期报错**」这条原则（`AGENTS.md` §3.3）**只在解析器自己校验时成立**；
   一个「full 轨缺 skeleton」的包若**一路畅通**，渲染器会拿到**没有关节的骨架** → 要么崩，要么**静默画错**。
2. **T04 恰好把这条暴露出来**：生成物是「schema 的静态投影」，而投影**丢了几条约束**（V1 / V2）——
   **这正说明「类型不等于校验」**。
3. **它卡在 T05 开工前**：T05 的解析器是**第一处**真正面对外部包的地方 → **该由谁兜底，必须在写代码前定**。

**建议**（**二选一，写进 T05 的任务条目**）：

- **A（推荐，成本最低）**：**解析器先用 ajv 校验整包**（schema 已在仓里、ajv + ajv-formats 已在根 `package.json` ✓），
  再做 §3.2 的 12 条硬校验 → **第 ① 层由 schema 兜住**（含 `additionalProperties` / `required` / `track` 的 `allOf` / `joint_roles` 的 19 键全在 ✓）；
  错误信息要**可定位**（哪个字段、期望什么）✓（§4.4 已要求）。
- **B（不引入运行期 ajv）**：把「schema 表达得了但生成物表达不了」的那几条**补进 §3.2 的硬校验清单**
  （至少：`track` 的 `allOf` 条件、`joint_roles` / `joint_parents` 的 19 键全在）→ 清单从 12 条变 14 条。

> 📌 **判据（补充）**：**类型是给编译器看的，schema 是给运行时看的** ——
> 两者**都会丢约束**（TS 侧丢 `prefixItems`，两端都丢 `allOf` 与 `required`+`additionalProperties` 的组合）→
> **必须有第三道「运行期按 schema 校验」**，否则**约束只是文档**。
---

## 3. 跨文件状态（实测，2026-12-23）

| 文档 / 目录 | 状态 | 残留 |
|---|---|---|
| `scripts/generate-types.ts`（新） | ✅ **本项目第一份真代码** | 写得规范 ✓（机械变换 + 确定性 + `unknown` + 注释交代「为什么」）；✅ **输入变换已补齐两道**（`$defs`→`definitions` + **`prefixItems` → draft-07 元组**）→ **V1 已闭环** ✓ |
| `scripts/generate-models.py`（新） | ✅ | 参数齐 ✓（`--disable-timestamp` / `--formatters ruff-*` / `--field-constraints` / `--enum-field-as-literal all`）；**保真度实测很高** ✓ |
| `packages/material/src/core/material.types.ts`（新·生成物） | ✅ **已入库** ✓，类型**可用**（V1 已修） | `joint_names` 现在是**恰好 19 个字面量的元组** ✓（**R5 的「19 关节、顺序固定」第一次被表达出来**；反例探针：顺序颠倒 → **编译期报错** ✓）；`joint_roles` 的「19 键全在」仍是静态类型**表达不了**的（→ **V2**，由 V3 的 ajv 兜住）；其余字段与 `required` 逐项一致 ✓、`any` 计数 0 ✓ |
| `services/pipeline/src/pipeline/generated/material_models.py`（新·生成物） | ✅ **已入库** ✓，保真度高 | 12 条探针逐条符合预期 ✓；`joint_roles` 的「19 键全在」丢失 → **V2**（由 V3 的 ajv 兜住）；`track` 的 `allOf` 条件丢失 → **V3**（同上） |
| `scripts/check.mjs` | ✅ **只加严** | ③ / ④ / ⑥ **skip → fail** ✓（M7）；④ 保留 J1 的「未跟踪 = 失败」✓；实测三步现在都 [通过] ✓ |
| 根 `package.json` / `pyproject.toml` + 两个锁文件 | ✅ | 生成器依赖**在根** ✓（M4）；E501 豁免**只**给生成物目录、**只** E501 ✓ |
| `packages/material/src/core/index.ts` | ✅ | 一行导出生成物 ✓（`exports` 只暴露 `./core`） |
| `schema/material.schema.json` | ✅ **形状零变化** | 只改 1 处 description（U2 同批）✓ → §11 不触发 ✓ |
| `AGENTS.md` | ✅ **未动** | 红线一条未动 ✓；S4 的收紧仍在 §3.5 注记 + §12 记录里 ✓ |
| `实施方案.md` / `后台工具实施计划.md` | ✅ **已同步** | 头部 + **T04 实施记录**（9 个要点 / M4 / M7 / 产物实测）+ 附录 B **T04 标记 `[x]`** ✓；§13.3 记录 ✓；**V1 ~ V3 的整改记录 + 两份硬校验清单的分层注 + 附录 B T05 的 ajv 决定** ✓ |
| `README.md` | ✅ **指针已更新** | 「下一棒」T04 → **T05** ✓；「最新轮次」→ **第二十三轮** ✓（2026-12-23） |
| `AUDIT.md` | ✅ **本轮已重写为第二十三轮** | 第二十轮判定原文（**附录 A**）与实施方 §0.7 ~ §0.11 **逐字保留** ✓；本轮新增 V1 ~ V3（§2 / §4.0）；实施方新增 **§0.12 整改执行记录** ✓ |
| **门禁链** | ✅ **17 步**（正常环境 **13 / 4 / 0**） | 本轮实测 **12 / 4 / 1**，唯一失败 = **pnpm store 操作锁的权限问题**（§1.4 注） |
| `packages/material/src/player/` · `fixtures/` | ✅ **未推进 T05+** | player 仍是空壳 ✓；fixture 未造 ✓ |

**仍然待办**

| # | 事项 | 阻塞性 | 级别 |
|---|---|---|---|
| 1 | **V1**（`joint_names: never[]` → 生成器补一道 `prefixItems` → `items:[…]` 的机械变换） | ✅ **已于 2026-12-23 闭环**（§0.12）—— T05 / T07 可以直接用这些类型了 | **P2** |
| 2 | **V3**（运行期由谁校验「包满足 schema」） | ✅ **已于 2026-12-23 定案**（§0.12）：**方案 A**（解析器**先 ajv 校验整包**）写进附录 B **T05**（**未实现**，T05 未开工） | P3 |
| 3 | **V2**（「19 个关节必须全部给出」在两端都表达不出来） | ✅ **已于 2026-12-23 随 V3 关闭**（由 ajv 按 schema 的 `required` 兜住） | P3 |
| 4 | **M4 / M7** | ✅ **已落地**（依赖在根 ✓；③ / ④ / ⑥ 已转 fail ✓） | — |
| 5 | **T05**（@material/core：解析器 + 首批单测） | 🚀 **可以开工**（V1 已修 ✓）；分型判据 + **ajv 先行的决定**都在 T05 条目里 ✓ | — |
| 6 | **T06 / T07 / T08 ~ T10** | ⏳ 按序 | — |
| 7 | §13.3-E（8 点编号口径**复核**） | 不阻塞开工；**发布前**做 | — |
| 8 | `tracks[].end_index`（H19 的 v2 备选） | 不阻塞；已登记在方案 §12「待定」 | — |

---

## 4. 归档：历轮结论的闭环台账

> 各轮的**状态类**表述随整改推进会过期，已就地覆盖（见文首说明）。
> 下表保留**各轮的发现与判定**，逐条给出当前状态 —— **未做失真改写**。

### 4.0 第二十三轮：V1 ~ V3 —— **本轮新增**（T04 实施审计）

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **V1** | 生成的 TS 里 **`joint_names: never[]`** —— `json-schema-to-typescript` v16 **不认 2020-12 的 `prefixItems`** → 把 `items:false` 当成「不许有元素」→ 类型**不可用**（连合法 `Skeleton` 都构造不出）+ **丢掉 R5 的「19 关节、顺序固定」**（Python 侧正确 ✓）；**四道门禁全绿**（禁 any ✓ / tsc ✓ / ④ 一致性 ✓ —— 产物确实忠实复现了生成器输出）→ **静默失真**。**修法已由探针验证**：`prefixItems`+`items:false` → draft-07 的 `items:[…]` → 恰好 19 元组字面量、`any` 计数 0 ✓（**只改生成器、不改契约、不触发 §11**） | **P2** | ✅ **闭环**（2026-12-23：生成器加一道 `prefixItems` → draft-07 元组的机械变换；产物改成**恰好 19 个字面量的元组**；正例探针可构造合法 `Skeleton` ✓、反例探针「顺序颠倒」编译期报错 ✓；逐条见 **§0.12**） |
| **V2** | 「**19 个关节必须全部给出**」在**两套**生成物里都丢了（`joint_roles` → Python `dict[…]` / TS 索引签名；探针：`joint_roles = {}` **被接受** ✗）→ 这条约束**只剩 schema 一个执行点** | P3 | ✅ **闭环**（2026-12-23：随 V3 关闭 —— V3 选**方案 A**（解析器先 ajv 校验整包）→ 第 ① 层由 schema 兜住，「19 键全在」自动被兜住 ✓；逐条见 **§0.12**） |
| **V3** | **运行期由谁校验「包满足 schema」没有写明** —— schema 表达得了的约束（`required` / `additionalProperties:false` / `track` 的 `allOf` / `joint_roles` 的 19 键全在）**既不在 §3.2 的 12 条硬校验里、两套生成物也表达不全**（Python 模型探针：`Track(kind="full")` 无 `skeleton` **被接受** ✗）→ **运行期可能无人执行** | P3 | ✅ **闭环**（2026-12-23：决定**方案 A**并写进 T05 的任务条目（**未实现**，T05 未开工）；两份硬校验清单同批补**分层注**；逐条见 **§0.12**） |

> 值得留档：**这是本项目第一次审「代码」**，判据与审文档时**完全不同**：
> 文档的缺陷是「**说法与事实不符**」，代码的缺陷是「**产物与契约不符、而所有门禁都绿**」。
> → **判据（补充）**：**门禁 ④「生成物与仓库一致」守的是「产物 == 重新生成的结果」，不是「产物 == 契约」** ——
> 这两者之间有一条缝，而**没有任何一道门禁站在那条缝上**（V1 就掉进去了）。
> → **判据（补充 2）**：**静态类型必然丢约束**（TS 丢 `prefixItems`，两端都丢 `allOf` 与 `required`+`additionalProperties` 的组合）→
> **类型不是校验**；必须有**第三道「运行期按 schema 校验」**，否则约束只是文档（V3）。
### 4.1 第二十二轮：U1 ~ U3 —— **✅ 已闭环**（2026-12-23 整改，见 §0.11；**第二十三轮复核见 §0.2**，逐条通过）

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **U1** | 计划 §5.3 第 **1082** 行的指针写成「见 **§7.1** 的时间轴清单」，而时间轴清单在 **§7.3「时间轴必须显示的内容」**（§7.1 = 布局）；**同一个改动的另外四处都写对了**（§7.3）→ 指针漂移族（G4 / H9 / M1 / O4 / P1 / T1） | P3 | ✅ **闭环**（2026-12-23：指针已改成 §7.3 ✓；逐条见 **§0.11**） |
| **U2** | T2 的**替代载体**「**作业日志 / 导入时的提示**」本身**没有落点**：`jobs` 表只有 `error`、**无** warnings / log 字段，全仓无「作业日志」artifact；且「导入时的提示」**时序不成立**（漂移在阶段 ② 检测，导入在阶段 ③ **之前**）→ 承诺只是被搬走，**没落进任何地方**（正是 T2 自己立的「承诺必须有载体」判据） | P3 | ✅ **闭环**（2026-12-23：载体统一改成「在作业上标记」、载体字段待补登记在方案 §12「待定」✓；逐条见 **§0.11**） |
| **U3** | 实施方自检 §0.11 的「grep「时间轴标红」→ **0 命中**」与实测 **5 命中**不符 —— **实质结论正确**（全是引述，无一生效），但**字面断言不可复现** → 复核者照跑会看到 5 条 | P3 | ✅ **闭环**（2026-12-23：§0.11 的自检已改成「5 处命中，全是引述」✓；逐条见 **§0.11**） |

> 值得留档：**本轮是「整改落地」的典型一轮**：**T1 ~ T3 全部闭环、契约零变化、生成物输入终审**，
> 剩下的三条 P3 **都在整改的边缘**（一处指针、替代载体的落点、一句自检措辞）——
> **没有一条改变字段、改变解析器契约或影响生成物** → **不阻塞 T04**。
> → **判据（补充）**：**整改本身也可能引入新的「差一点」**（指针写错、替代载体没落点、自检措辞压过头）——
> 因此**每轮整改之后仍然要审**，且**要分清「核心闭环」与「边缘残留」**：前者放行，后者记账。
### 4.2 第二十一轮：**无新内容** —— ✅ **已完成**（2026-12-23；本轮**有**新提交 `1ed2266`，该轮结论已被第二十二轮取代）

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **（无）** | **本轮没有新内容可审**：自第二十轮审计（2026-12-22 17:56）以来**无新提交、无工作树改动、无文件被改**（§1.1 ~ §1.3、§1.7 的六项证据）→ **无新发现**；第十九轮的 S1 ~ S5 **回归重测无回退** ✓；**第二十轮的 T1 ~ T3 三条仍全部未整改**（§1.5 的定点复核） | — | ✅ **本轮完成**（结论：**待整改项原样继承**，见 §5） |

> 值得留档：**「没有新内容」本身也是一条要留痕的结论** ——
> 否则下一轮翻到台账会看到「第二十轮提了三条、实施方说改完了」，却**找不到改在哪**。
> → **判据（补充）**：**审计轮必须写明「审的是什么」** ——
> 「本轮无新提交 / 无文件改动」与「审了某个提交」是**同样有效**的审计对象，**都要落进台账**。
### 4.3 第二十轮：T1 ~ T3 —— **✅ 已闭环**（2026-12-23 整改，见 §0.11；**第二十二轮复核见 §0.2**，逐条通过）

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **T1** | S4 的收紧（`beats.beats[]` 至少 1 项）在**三份「必填字段清单」副本**上只落了两份 —— `后台工具实施计划.md` §4.3 第 1 条（**自称「按 `AGENTS.md` §3.5 一个不少」**）与第 4 条**没跟上**（第 4 条还**只**提 `downbeats[]` 的 `minItems: 1` → 读者会以为 `beats[]` 可以为空）；§11 规则 5 只完成 **2/3**；与**第十六轮 P3 同族、同处**（那份清单的第 1 条上一轮刚补过 `frame_count`）。附带：`AGENTS.md` §12 把落法写成「追加**括注**」，实际是**变更注记段**（清单行未改） | P3 | ✅ **闭环**（2026-12-23：§4.3 第 1 / 第 4 条补齐 + `AGENTS.md` §12 措辞改成「变更注记」；逐条见 **§0.11**） |
| **T2** | 计划 §5.3 内**两条相邻条目**对「拍点漂移」各说各话 —— 新写的「**只用于检测侧的 warning、不写进包**」 vs 相隔 6 行的「**时间轴标红**」；而「时间轴标红」**没有数据来源**（包不写、`beats.json` 无漂移字段、标注台时间轴清单里也没有它） | P3 | ✅ **闭环**（2026-12-23：取**方案 B** —— 漂移**不进包**，载体 = **作业日志 / 导入时的提示**；§7.3 + 方案 §5.6 的时间轴清单**明确不含**它；逐条见 **§0.11**） |
| **T3** | S3 写死了「**落什么值**」，但**「吸附到哪一拍」的选择规则**（最近的一拍？容差内才吸附？按 bpm 理论位置？）**没写死** → ⑫ 的行为是两种**相反**的读法（「永不响」vs「对漂移素材响」）→ 实施方那句「⑫ **不是恒真断言**」只在其中一种读法下成立 | P3 | ✅ **闭环**（2026-12-23：吸附规则写死 = **落到时间上最近的那一拍**（不设容差）+ ⑫ 的地位写明为**写入侧 sanity check**；逐条见 **§0.11**） |

> 值得留档：**三条都是「上一轮结论的下一层」，不是新伤** ——
> **T1** 是**跨文档副本**的第三层（R2 漏约束 / R5 漏条目 → 现在漏**副本**）；
> **T2** 是**同节内部**的自相矛盾（新增条目与**紧邻**的旧条目打架）；
> **T3** 是**同一条款**的另一半（S3 解决了「值」，没解决「选哪一拍」）。
> → **判据（补充）**：
> ① **改契约时，把它的每一份副本都点一遍名**（不是「三处里改了两处」）；
> ② **在某一节里新增一条款时，把它**紧邻**的旧条目一起读一遍 —— 矛盾往往只隔几行**；
> ③ **把一个决定写死时，检查它是不是只写了一半**（「落什么值」≠「怎么选出来」）。
### 4.4 第十九轮：S1 ~ S5 —— **✅ 已闭环**（2026-12-22 整改，见 §0.10；本轮复核见 §0.2）

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **S1** | fixture 规格 **§7.3 / §7.4 漏必填字段**（`v1-no-formation` 缺 `song` / `source` / `beats`；`v1-empty` 缺 `song` / `source`）→ **照规格造的包过不了 schema 校验**，而**没有任何门禁会校验 fixture 包**（N1 原话）；「四个 fixture 4/4 通过」是**探针替规格补字段**才绿的 → **恒真断言**（`AGENTS.md` §9 明列为陷阱），**连续三轮未被抓到** | **P2** | ✅ **闭环**（2026-12-22：§7.3 补三行 / §7.4 补两行 + §7 写死「只写表里有的字段」的判据；**4/4 第一次真的成立**；逐条见 **§0.10**） |
| **S2** | R3 的验收判据把「`expect(...).toThrow()`」套到 **4 条非拒绝型**约束上（② 降级 / ③ 公式 / ④ 许可 / ⑫ warning）→ 实现者会写出语义错误的用例，且这三条（② ④ ⑫）的**正确**判据（「不抛」）会被**整个漏掉** | P3 | ✅ **闭环**（2026-12-22：两处改成**分型判据**；逐条见 **§0.10**） |
| **S3** | ⑫「`downbeats ⊆ beats[]`」依赖一个**没写死的决定**（落包写检测到的强拍时间还是吸附后的拍时间）→ 要么**每份真实素材都误报 warning**，要么**恒真**（白写） | P3 | ✅ **闭环**（2026-12-22：落包口径**写死**为「吸附后的拍时间」；五处同批写明；逐条见 **§0.10**） |
| **S4** | schema 的 `beats[]` **缺 `minItems: 1`**（`downbeats` 有）→ `beats: []` 能过 ajv，而它按新登记的 ⑩ / ⑫ **必然非法** → **schema 放行了一个「按自己约束必然非法」的包** | P3 | ✅ **闭环**（2026-12-22：`beats` 加 `minItems: 1`，按 §11 走 方案 → 红线 → schema；逐条见 **§0.10**） |
| **S5** | `eight_count.end` 与 `beats[]` 的关系**没进 schema**（只有「应 > start」）→ 实现者可能误加「`end` ≤ 最后一拍」而**判掉方案自己的示例**（与 R1 修的同类错，只是这次在 `end` 这一侧） | P3 | ✅ **闭环**（2026-12-22：`end` 语义写进 schema + 两份清单注明「不单独校验」；逐条见 **§0.10**） |

> 值得留档：**S1 是第十八轮那句判据的第二次应验** ——「清单补齐 ≠ 清单正确」。
> 第十八轮的 R2 漏**约束** / R3 漏**验收** / R5 漏**条目**；本轮的 S2 漏**判据的类型** —— 四条同族。
> 而 **S1 则是**「**探针与被测对象共用同一个假设**」的第一次被当场推翻：
> **三轮探针都替规格补了规格没写的必填字段，于是三轮都绿** ——
> 这正是 `AGENTS.md` §9 那条「用同一个式子自证是**恒真断言**，永远不会红」的**升级版**（不是自证，是**替被测对象补全**）。
> → **判据（补充）**：断言的输入必须**只来自规格本身**；**凡是「探针替被测对象补了什么」，那条断言就不算数**。
### 4.5 第十八轮：R1 ~ R5 —— **✅ 已闭环**（2026-12-22 整改，见 §0.9；本轮复核见 §0.2）

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **R1** | `实施方案.md` §3.2 的**示例 package.json 自身不自洽**：`beats[]` 只有 5 项，而 `eight_counts[]` 引用拍序号 0 ~ 15（**11 个悬空下标**）→ 违反 D6 不变式「拍序号 = `beats[]` 下标，一一对应」与 `AGENTS.md` §9；门禁 ⑤ 只验 schema 形状 → **照样 pass** | **P2** | ✅ **闭环**（2026-12-22：`beats[]` **补成 16 项** + 自检**验到数组末尾**；探针实测悬空下标**清零**；逐条见 **§0.9**） |
| **R2** | 解析器硬校验的**登记口径漏了两条边界约束**（8 拍组的**拍序号越界**、`facing_override.member_id` **对应某条轨**）+ 一条弱约束（`downbeats ⊆ beats[]`）→ **照清单实现的 parser 会照单全收** | **P2** | ✅ **闭环**（2026-12-22：schema 三处**补登记** + 两份清单**同批**补 ⑩ ~ ⑫；登记 **6 → 9 处**；逐条见 **§0.9**） |
| **R3** | Q1 补的 5 条约束**没有任何验收点**（门禁 ④ 的单测清单无「拒绝路径」/ T05 未要求反例）→ 「登记了」≠「会被验」 | P3 | ✅ **闭环**（2026-12-22：验收点写进 **T05** 与门禁 ④ 的单测清单；**不新增 fixture 文件**；逐条见 **§0.9**） |
| **R4** | `duration` 的「来源优先级」三级列表里，**第 2 / 3 级已成死代码**（第 1 级恒可用 + ⑧ 把 `duration` 钉死）→ Q1 只标注了末尾分支 | P3 | ✅ **闭环**（2026-12-22：③ 改成**单源口径** + 注明第 2 / 3 级**不可达**；逐条见 **§0.9**） |
| **R5** | 两份硬校验清单**并非整体逐条对齐**（方案 9 条 / 计划 8 条，差 ④「`tracks` 可空」）→ §4.4 这份「工作单」少一条 | P3 | ✅ **闭环**（2026-12-22：两侧**重排为 ① ~ ⑫ 同一顺序、同一编号**，逐条一一对应；逐条见 **§0.9**） |

> 值得留档：**R1 与 R2 是同一件事的两半，必须同批**。
> R1 = **症状**（示例自身就是坏的）；R2 = **病根**（没有任何一层会拒绝它）。
> 只治 R1 → 下次照样能造出坏包；只治 R2 → **方案自己的示例会被新校验判非法**，门禁 ⑤ 当场变红。
> → 这对「**先有判据还是先有样本**」的次序问题，是本项目第一次给出**必须成对处理**的实例。

### 4.6 第十七轮：Q1 —— **✅ 已闭环**（2026-12-22 整改，见 §0.8）

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **Q1** | P3 的契约变更（`choreo.frame_count` 提为必填）**没有同步到两处「解析器的硬校验 / duration 优先级」清单**：① `实施方案.md` 第 581 / 583 行与 ② 计划文档第 718 行仍写「frame_count 都是可选」「三者都缺」（现在**是假话 / 该分支不可达**）；③ 两份硬校验清单**没有** P3 刚登记的 **5 条约束** → **T05 的实现清单缺项** → 那 5 条仍可能不被实现（schema 的 description 里已有 ✓，缺的是两份实现清单的同步 = §11 规则 5） | P3 | ✅ **闭环**（2026-12-22：两份清单**各补 5 条** + ③ 改口径；逐条见 **§0.8**；**本轮复核见 §0.2，逐条 7/7** ✓） |

> 值得留档：**Q1 与第十六轮的 P1 同族，但漏的层级更深一层**：
> P1 漏的是「**状态指针**」（读者会读到假的状态），Q1 漏的是「**实现清单**」（读者会**照着少做 5 条校验**）。
> → **判据**：凡是「**读者会照着做**」的清单（实现清单 / 验收清单 / 必填字段清单），**改动契约时必须同批更新** ——
> 而**文档里写给读者看的叙述**（description / 状态指针）漏了，只是「读到假话」。
> **清单漏一条 = 少做一件事；叙述漏一句 = 想错一件事。** 后者更显眼，前者更贵。
>
> 📌 **第十八轮补一句**：本轮 R2 ~ R5 说明**「清单补齐 ≠ 清单正确」** —— 补齐之后**必须再问一次「这份清单是不是全部」**。
> （R2 漏**约束** / R3 漏**验收** / R5 漏**条目**，三条都是这一句的实例，且都发生在「清单已补齐之后」。）

### 4.7 第十六轮：P1 ~ P3 —— **主体闭环，跨文档同步留一处缺口（Q1）**

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **P1** | `实施方案.md` 的头部 3 处 + 第 482 行仍写「schema 还没动 / 仍未执行 / 待落地」 | P3 | ✅ **闭环**（4 处全部改成事实状态；**历史表未动** ✓；头部与 §13.3-A 不再打架 ✓） |
| **P2** | 日期只校验形状不校验日历 | P3 | ✅ **闭环**（实测含闰年：非闰年 2 月 29 日被拒、闰年 2 月 29 日通过 ✓） |
| **P3** | 一批「JSON Schema 表达不了的约束」没登记给解析器；`choreo.frame_count` 非必填 → 轨长校验无从执行 | P3 | ⚠️ **主体闭环**（§11 流程完整 ✓；缺 frame_count 被拒 ✓；5 条约束已进 schema 的 description ✓）—— **两份实现清单未同步 → Q1**（已闭环）；**登记本身不全 → R2**（本轮新增） |

### 4.8 第十五轮：O1 ~ O4 —— **✅ 4/4 闭环**（2026-12-17 整改，2026-12-18 复核）

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **O1** | 漂移自检用 `JSON.parse` 读 `tsconfig.base.json` → 加一行注释就误伤 | P3 | ✅ **闭环**（加注释仍绿 ✓；加注释后仍能抓到新严格项 ✓） |
| **O2** | 模板插值里的**色值被报两次** | P3 | ✅ **闭环**（只报一条 ✓） |
| **O3** | 模板插值的**行号取模板起始行** | P3 | ✅ **闭环**（指向插值所在行 ✓） |
| **O4** | 规格 §3.1 引用必填清单的序号 | P3 | ✅ **闭环**（序号式引用清零 ✓） |

### 4.9 第十四轮：N1 ~ N6 —— **✅ 6/6 闭环**（N1 已由 S1 完全闭环）

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **N1** | fixture 规格漏了两个**必填字段** | P2 | ✅ **闭环**（N1 点名的 `schema_version` / `skeleton` 两项**确已补上** ✓；**同族漏项亦已由第十九轮 S1 补齐** —— §7.3 / §7.4 补上 `song` / `source`（/ `beats`）→ **「四个 fixture 4/4 通过」第一次真的成立**，本轮以「只写表里有的字段」的探针独立复现 ✓）。📌 **留档**：第十九轮曾**推翻**「4/4 仍成立」那句断言（当时它是**探针替规格补了字段**才绿的 → 恒真断言）；本轮起该断言**才站得住** |
| **N2** | 完整性自检不校验 `state` 取值 | P3 | ✅ **闭环** ✓ |
| **N3** | M2 未闭环：③ / ④ / ⑥ 步的 skip 文案仍写死阶段假设 | P3 | ✅ **闭环** ✓ |
| **N4** | 门禁 ⑬ 继承 K2 的模板插值盲区 | P3 | ✅ **闭环** ✓ |
| **N5** | 规格里 `license_evidence` 指向不存在的文件 | P3 | ✅ **闭环** ✓ |
| **N6** | `facing_overrides` 区间开闭语义没写明 | P3 | ✅ **闭环**（schema 已写「秒 + end 开区间」✓） |

### 4.10 第十三轮：M1 ~ M7 —— **M1 / M2 / M3 / M5 / M6 已闭环；M4 / M7 已登记**

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **M1** | README 三处指针过期 | P3 | ✅ **闭环** ✓ |
| **M2** | 门禁 skip 文案写死阶段假设 | P3 | ✅ **闭环**（由 N3 闭环） ✓ |
| **M3** | `SCRIPTS_TSC_FLAGS` 是基座的手抄副本，无同步机制 | P3 | ✅ **闭环**（漂移自检 ✓；**边界已由 O1 修掉** ✓） |
| **M4** | T04 的 npm 依赖必须加在**根** package.json | P3 | ⏳ **已登记在附录 B T04** |
| **M5** | `scripts/` 下出现 `.tsx` → TS17004 | P3 | ✅ **闭环** ✓ |
| **M6** | `enum` / `namespace` / 参数属性过不了第 ⑥ 步 | P3 | ✅ **闭环** ✓ |
| **M7** | 「文件被删 → ③ / ④ / ⑥ 一起退回 skip 而门禁照样全绿」 | P3 | ⏳ **已登记在附录 B T04** |

### 4.11 第十二轮：L1 ~ L6 —— **✅ 6/6 闭环**

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **L1** | `.gitignore` 的 fixtures 豁免**开得太宽** | P2 | ✅ **闭环** ✓ |
| **L2** | `fixtures/` 下 3 个**未跟踪残渣**会被下一次提交吞进去 | P2 | ✅ **闭环** ✓ |
| **L3** | `probe` 空 extra 组是审计探针残渣 | P3 | ✅ **闭环** ✓ |
| **L4** | `AUDIT.md` 的 K1 ~ K4 状态指针过期 | P3 | ✅ **闭环** ✓ |
| **L5** | `README.md` 的「最新轮次」指针过期 | P3 | ✅ **闭环** ✓ |
| **L6** | `scripts/` 下的 TS 无人做类型检查 | P3 | ✅ **闭环** ✓ |

### 4.12 第十一轮：K1 ~ K4 —— **✅ 4/4 闭环**

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **K1** | 「禁 any」扫描范围比类型检查范围窄 | P3 | ✅ **闭环** ✓ |
| **K2** | 手写词法器的两个洞 + 被证伪的注释保证 | P3 | ✅ **闭环** ✓ |
| **K3** | 锁文件步失败时丢输出 | P3 | ✅ **闭环** ✓ |
| **K4** | T01 没有任何提交 → 两道门禁半开 | P3 | ✅ **闭环** ✓ |

### 4.13 第十轮：J1 ~ J8 —— **8/8 闭环**

| # | 第十轮结论 | 级别 | 状态 |
|---|---|---|---|
| **J1** | 门禁 ② 对未跟踪生成物无效 → 首次生成假绿 | P2 | ✅ **闭环** ✓ |
| **J2** | 门禁 ④「禁 any」零覆盖 | P2 | ✅ **闭环** ✓ |
| **J3** | ruff 作用范围意外覆盖 md | P3 | ✅ **闭环** ✓ |
| **J4** | 门禁 ⑬ 共享层红线 grep 无任务落点 | P3 | ✅ **闭环**（T02 认领并实现 ✓） |
| **J5** | `--passWithNoTests` 使「测试被删光」不报错 | P3 | ✅ **闭环**（升级为 fail 已登记 T05 ✓；同类形状见 M7） |
| **J6** | README「当前状态」已过期 | P3 | ✅ **闭环** ✓ |
| **J7** | uv sync 缺 `--locked` | P3 | ✅ **闭环** ✓ |
| **J8** | `node scripts/generate-types.ts` 有 Node 版本隐含前提 | P3 | ✅ **闭环** ✓ |

### 4.14 第九轮：H20 ~ H25 —— **6/6 闭环**

> 逐条验证见第九轮 §0.2。**H20** 与 **H8** 同形状（「指针修好了，被指端没修」）；
> **H22** 是治理逻辑的缺口（**变更记录里的落点必须真的存在**）；
> ⚠️ **同类证据已出现八次**（第九轮 H25 立的分工线至今仍有效，但**需要靠人记** —— **P1** 与 **Q1** 又是两次同族，
> 本轮 **R1 / R2** 是第三次：*同一处「读者会照着做」的清单，漏的层级一次比一次深*）。

### 4.15 第八轮 / 第七轮 / 第六轮 —— 全部闭环

> 第八轮 H14 ~ H19 **6/6** ✓（H19 的「v1 不支持中途退场」是一个真正的收缩 ✓）；
> 第七轮 H1 ~ H13 **13/13** ✓；
> 第六轮 G1 ~ G6 **6/6** ✓、F1 ~ F9 **9/9** ✓（G4「版本串别写死」已复发七次：H9 / H20 / J6 / M1 / O4 / **P1** / **本轮的 README 指针**）。

### 4.16 更早的轮次（第一 ~ 五轮）

发现与整改落点已分别归档在「实施方案.md」§13.1（第二轮 A/B/C）、§13.4（第三轮 L1~L8 / D 系列）、§13.5（第四轮 E 系列）、§13.6（第五轮 F 系列），以及 `AGENTS.md` §12 变更记录 ——
**本轮未复核这些轮次的每一项**，只在本轮涉及的范围（§0.2 / §0.3 / §1）内做了交叉验证。

---

---

---

---

---

---

## 5. 建议的最小动作清单（**第 1 ~ 4 条已执行 ✅ · 第 5 条早已落地**）

> **1 条 P2 + 2 条 P3。** —— **第 1 ~ 4 条已于 2026-12-23 执行**（逐条见 **§0.12**）；
> **第 5 条（M4 / M7）早已在 T04 落地时做完** ✓。
| 序 | 动作 | 改哪里 | 对应 | 级别 | 时机 |
|---|---|---|---|---|---|
| 1 | **V1**：在 `scripts/generate-types.ts` 里**再加一道机械变换**：把 2020-12 的 `prefixItems`（+ `items: false`）改写成 draft-07 的元组形式 `items: [...]` → 产物变成**恰好 19 个字面量的元组**（探针已验证 ✓、`any` 计数 0 ✓）；改完**重新生成并提交产物**（门禁 ③ / ④ 自动校验）；并在生成器注释里写明「**为什么**要这道变换」。⚠️ **不要改 schema 去迁就生成器**（schema 是唯一真相源，Python 侧与 ajv 都按 2020-12 读它） | `scripts/generate-types.ts` + 重新生成 `packages/material/src/core/material.types.ts` | **V1** | **P2** | ✅ **已于 2026-12-23 执行**（§0.12）—— 原定时机「开 T05 之前」**已提前满足** |
| 2 | **V3**：把「**运行期由谁校验『包满足 schema』**」写进 T05 的任务条目 —— **A（推荐）解析器先用 ajv 校验整包**（schema 与 ajv + ajv-formats 都已在仓里 ✓），再做 §3.2 的 12 条硬校验；**B** 则把「`track` 的 `allOf` 条件」与「`joint_roles` / `joint_parents` 的 19 键全在」**补进 §3.2 的硬校验清单**（12 → 14 条） | `后台工具实施计划.md` 附录 B **T05** + `实施方案.md` §3.2（若走 B） | **V3** | P3 | ✅ **已于 2026-12-23 定案**（§0.12）—— 取**方案 A**（解析器**先 ajv 校验整包**），写进附录 B **T05** |
| 3 | **V2**：「19 个关节必须全部给出」在两端都表达不出来 —— 随 **V3** 一起关闭（A → schema 自动兜住；B → 补进清单） | 同上 | **V2** | P3 | ✅ **已于 2026-12-23 随 V3 关闭**（§0.12） |
| 4 | **README 的「最新轮次」指针**：`第二十二轮` → `第二十三轮`（本轮**未改**：审计轮只写 `AUDIT.md` —— **落地前记得改**） | `README.md` | 指针类 | P3 | ✅ **已于 2026-12-23 执行**（§0.12） |
| 5 | （第十三轮遗留）**M4 / M7** | ✅ **已于 T04 落地时做完**（依赖在根 ✓；③ / ④ / ⑥ 已转 fail ✓） | — | — | — |

---

## 6. 本轮**未**审计的范围（明确划界）

> 按用户指示「审计完成后及时暂停，不要擅自推进项目进度，不要新增代码和文件」，本轮**只审 T04 的实施**，并明确以下内容**未审、未动**：

| 项 | 状态 |
|---|---|
| **T05 ~ T30**（core / player / tool 实现、管线、工具端、导出、发布） | ❌ **未开工**，本轮**未审、未推进** |
| **`packages/material/fixtures/` 的 fixture 本体**（T07） | ❌ **未开始**（只有规格 ✓） |
| **生成物里每一条 description 的措辞** | ⚠️ 只核对了「description 与 schema **逐字一致**」✓（机械变换没有动它们）；**未逐条复核措辞质量** |
| **TS 产物的其余每个字段的类型保真度** | ⚠️ 逐字段核对了 `required` 与 `enum` ✓；**未穷举**每个字段（`joint_names` / `joint_roles` 之外没有再发现类型级错误，但**未证明没有**） |
| **Python 产物的其余每个字段** | ⚠️ 跑了 15 条探针（12 条 + 3 条 skeleton）✓；**未穷举**每个字段 |
| **`json-schema-to-typescript` / `datamodel-code-generator` 的其他配置项** | ⚠️ 只审了**用到的** 9 个要点 ✓；**未逐项审**这两个工具的全部行为（本次只做「用到的部分要正确」） |
| **`packages/material/src/core/index.ts` 的导出形式**（`.js` 后缀 / `export *`） | ⚠️ 只核对了「类型检查通过 ✓ + `exports` 只暴露 `./core`」✓；**未审**打包产物（tsc 未开 `declaration`）的形态 |
| **第一 ~ 二十二轮的逐条复核** | ❌ **未复核**（仅交叉验证，见 §0.3） |
| **项目代码 / schema / 文档** | ❌ **未改动** —— 本轮只写了 `AUDIT.md`（§1.9 实测） |

---

## 7. T05 开工前的检查清单（**给实施方** · 🚀 **可以开工**）

| # | 事项 | 关联 |
|---|---|---|
| 1 | ~~**先修 V1 再开 T05**~~ —— ✅ **已于 2026-12-23 修完**（§0.12）：`joint_names` 现在是**恰好 19 个字面量的元组** → 正例探针可**直接构造**合法 `Skeleton` ✓、反例探针「顺序颠倒」**编译期报错** ✓ → **类型不再误导** | **V1**（本轮） |
| 2 | ~~**先定 V3**~~ —— ✅ **已于 2026-12-23 定案**：取**方案 A**（解析器**先 ajv 校验整包**，再做 12 条硬校验），已写进附录 B **T05** 条目（含**代价**与**退路**）；**V2 随之关闭** ✓ —— ⚠️ **T05 仍未开工**（本轮只写规格） | **V3 / V2**（本轮） |
| 3 | **T05 的首批单测必须含 §3.2 的 ① ~ ⑫ 的反例**（**按五类分型**：拒绝型 8 条各一个 `toThrow`；降级型 ② / 许可型 ④ / 警告型 ⑫ 断言「**不抛**」；公式型 ③ 无独立反例）—— 判据已在附录 B T05 条目里 ✓ | 第十九 / 二十轮 |
| 4 | **往返等价**（`parse → serialize` 必须等价，浮点精度不引入漂移）→ CI 必测项 ✓（计划 §4.4） | 第十轮 / 计划 §4.4 |
| 5 | **TS 包严格类型检查 + 禁 any** 继续常开 ✓（本轮实测通过）；**门禁 ③ / ④ / ⑥ 已转 fail** ✓ —— 生成脚本 / 产物被删或改名**不得再静默跳过** | **M7**（本轮落地） |
| 6 | **`@material/core` 是共享层**：不得出现 fetch / localStorage / Math.random / performance.now / Date.now，不得读时钟 ✓（门禁 ⑬ 已扫 3 个文件 ✓） | `AGENTS.md` §4 |
| 7 | **解析器若用 ajv（方案 A）**：`ajv` + `ajv-formats` 已在**根** `package.json` ✓，但 `@material/core` 是**共享层** → ajv 只在**解析时**用一次（不读时钟、不发网络）✓ 不违反 §4 | 第十轮 / `AGENTS.md` §4 |
| 8 | ~~**S1 ~ S5 / T1 ~ T3 / U1 ~ U3**~~ —— ✅ 全部闭环（§0.2 逐条复核） | 第十九 ~ 二十二轮 |

---
## 附录 A：第二十轮的发现原文（T1 ~ T3 · 2026-12-22 · **原文保留** · **已于 2026-12-23 闭环**）

> 📌 **本附录是第二十轮（52331c7 之后的审计轮）的原文，逐字保留**（审计轨迹不删）。
> **状态**：T1 ~ T3 已于 2026-12-23 整改（1ed2266），**三条全部闭环**；本轮复核见 **§0.2**。
> 本轮（第二十一轮）的复核结论见 **§2**；状态见 **§4.1**。

### T1 〔P3〕S4 的收紧在**第三份「必填字段清单」副本**上没落下 —— §11 规则 5 只完成 2/3

**位置**：`后台工具实施计划.md` **§4.3 第 1 条**（第 669 ~ 672 行）与**§4.3 第 4 条**（第 680 ~ 683 行）

**事实**：「必填字段清单」在仓里有**三份副本**，本轮 S4 的收紧（`beats.beats[]` 至少 1 项）落了两份：

| 副本 | 位置 | S4 的收紧在不在 |
|---|---|---|
| 红线 | `AGENTS.md` §3.5（第 **204** 行清单 + 下方 **2026-12-22 变更注记**） | ✅ **在**（注记里写明「`beats.beats[]` 与 `beats.downbeats[]` 各至少 1 项」） |
| 方案 | `实施方案.md` §3.5 的「必填 vs 可选」表（第 **703** 行） | ✅ **在**（「且 **`beats.beats[]` 与 `beats.downbeats[]` 各至少 1 项**」） |
| **执行计划** | **`后台工具实施计划.md` §4.3 第 1 条（第 669 ~ 672 行）** | ❌ **不在** |

而 §4.3 第 1 条**自称**：「**必填字段**按 `AGENTS.md` §3.5 **一个不少**」—— 现在它与 §3.5 **不同步**了。
更具体地，§4.3 **第 4 条**（第 680 ~ 683 行）是这样写的：

~~~
4. **`beats.beats[]` = 四分音符网格**（与 `bpm`/`offset` 自洽，示例 0.469 s = 60/128）；
   `beats.downbeats[]` = 每 4 个四分音符的下拍，**`minItems: 1`**（8 拍成组的锚点）；
   `beats.eighths` **不存在** —— 8 拍 = 8 个**四分音符**，**拍序号 = `beats[]` 的下标**（下标即序号）。
~~~

→ 它**只**提了 `downbeats[]` 的 `minItems: 1`，**只字未提** `beats.beats[]` 也加了 `minItems: 1`
→ **读者会得出相反的结论**：「只有 downbeats 有下限，`beats[]` 可以是空的」。

**为什么值得提**：

1. **形状与第十六轮 P3 完全同族**：那次是 `choreo.frame_count` 加进 `AGENTS.md` §3.5，而**计划文档 §4.3 第 1 条没跟上**；
   这次是 `beats[]` 的下限收紧进了 §3.5，**计划文档 §4.3 第 1 条又没跟上** ——
   **同一处、连续第二次**（那份清单的第 1 条在上一轮刚被补齐过 `frame_count`）。
2. **§11 规则 5 明写**：「引用红线 / 数据契约的其他文档**同样要在同一次变更中同步**」→ 本轮**只完成了 2/3 份**。
3. **谁会读它**：§4.3 是「**Schema 关键决策（写进 schema 描述 + 本文件附录）**」，紧挨着 §4.4「@material/core 实现要点」
   —— **T05 的实现者按 §4.4 逐条做解析器**，而 §4.3 第 4 条正是他判断「`beats[]` 能不能为空」的依据。
   → 他会照 §4.3 的写法以为「空 `beats[]` 是合法的」，直到 schema 在运行时拒收 —— **报错点离病根很远**。
4. **附带一处小的不符**：`AGENTS.md` §12 的变更记录把这次落法写成「**追加括注**：『`beats.beats[]` 与 `beats.downbeats[]` 各至少 1 项』」，
   而实际落点是**清单下方的「变更注记」段**（与 2026-12-04 / 2026-12-17 两次同款），**清单行本身未改**。
   → 变更记录对自己「改了什么」的描述与实际**不符**（H22「变更记录里的落点必须真的存在」的近亲 —— 这次是**形态**不符）。
   （清单行本来就**表达不了**「数组至少 1 项」，所以用注记是合理的；只是**记录里的措辞**该跟着实际走。）

**建议**（纯文档，两处一行）：

1. **计划文档 §4.3 第 1 条**补一句：「`beats` 必填，且 **`beats.beats[]` 与 `beats.downbeats[]` 各至少 1 项**（审计 S4：收紧；空网格与硬校验 ⑩ / ⑫ 自相矛盾 → schema `minItems: 1`）」；
2. **§4.3 第 4 条**同步补：「`beats.beats[]` **同样 `minItems: 1`**」；
3. **§12 的措辞**改成「**追加变更注记**（清单行本身未改 —— 清单行表达不了『数组至少 1 项』）」。

---

### T2 〔P3〕计划 §5.3 内**两条相邻条目**对「拍点漂移」的去向各说各话

**位置**：`后台工具实施计划.md` §5.3（**第 1033 ~ 1037 行** = 本轮新增的落包口径条目；**第 1043 行** = 8 拍成组规则里的漂移条目）

**原文（现状，两条相距 6 行）**：

~~~
- ⚠️ **落包口径（审计 S3 写死）**：……
  「**拍点漂移**」（检测值与理论位置偏差 > 50 ms）**只用于检测侧的 warning**，**不写进包**
  → 包里不会出现「下标对得上、时间对不上」的分裂。
  ……
  - 某 downbeat 与按 bpm 反推的理论位置偏差 > 50 ms → 记为「拍点漂移」，**时间轴标红**，**不自动改网格**。
~~~

**为什么值得提**：

1. **同一节里两条相邻条目对同一个信号的落点各说各话**：
   前一条说「**只用于检测侧的 warning，不写进包**」，后一条说「**时间轴标红**」——
   而「时间轴」= **标注台的时间轴**（工具端）。
2. **「时间轴标红」没有数据来源**：
   - 包里**不写**（前一条明写）→ 工具端读不到；
   - workspace 的中间产物 `beats.json`（计划 §2：bpm / offset / beats / downbeats）**也没有漂移字段**；
   - 标注台时间轴的功能清单（计划 §7：拍点 / downbeat / 8 拍 / 段落 / point / 队形点 / **低置信度**）**里没有「拍点漂移」**。
   → **三处都没有载体** ——「标红」是一次**没有数据可标的承诺**。
3. **实现的两种结局**：照「时间轴标红」写 → 实现者会发现没有数据（**卡住或自己发明一个载体**）；
   照「不写进包」写 → **这条承诺被静默丢掉**，而且**丢在它自己的小节里**（下一个人读 §5.3 会读到两条打架的话）。
4. **这是 S3 引入的**：S3 之前只有「时间轴标红」一句（本身就是个悬空的承诺）；
   本轮新增的「不写进包」把它**变成了显式的矛盾** ——
   而本轮的 S3 修正是**有义务**把这条邻居条目一起对齐的（它就写在自己新增的条目下面 6 行）。

**建议**（二选一，都要落到**具体载体**上）：

- **A（推荐）**：漂移**进包** —— 但包不是它的归宿（`beats` 块只有 `bpm` / `offset` / `beats` / `downbeats` / `eight_counts`）；
  → 落点应是 **`annotations.cues`**（已有 `t` + `type` + `note`，可记 `type: "cue"` + note 写漂移量），
  代价是「加一个 cue 点 = 加一个提示点」，**要确认不与「半拍插入只加 cue」的语义打架**；
- **B**：漂移**不进包**，那就**把 §5.3 第 1043 行的「时间轴标红」改成实话**：「记为『拍点漂移』→ **记进作业日志 / 导入时的提示**（**不进包**；工具端时间轴看不到它）」，
  并在计划 §7 的标注台时间轴功能清单里**明确不含「拍点漂移」**（避免下次又有人按「时间轴标红」去找它）。

---

### T3 〔P3〕S3 写死了「落什么值」，但**「吸附到哪一拍」的选择规则**仍没写死 → ⑫ 会不会响仍是两种相反的读法

**位置**：`实施方案.md` §3.2（第 **553 ~ 556** 行）、§5.5.2（第 **1692 ~ 1695** 行）；`后台工具实施计划.md` §5.3（第 **1033 ~ 1037** 行）；`schema/material.schema.json` 第 **145** 行；两份清单的 ⑫

**事实**：S3 把「**落什么值**」写死了 —— 落包写**吸附到 `beats[]` 后的拍时间**（五处同批 ✓）。
但全仓 grep「吸附」共 12 处，**没有一处定义「吸附到哪一拍」**：

| 待定的一步 | 规格现状 |
|---|---|
| 一个检测到的 downbeat（`plp` 脉冲）**对应哪一拍**？ | 「它对应的那一拍」（方案 §3.2）/「它对应的那一拍的时间」（schema）/「该 downbeat 对应的那一拍」（计划 §5.3）—— **都是循环定义，没有判定规则** |
| 判据是什么？ | **最近的一拍**？**容差内才吸附**？**按 bpm 理论位置反推**？—— 三种读法都讲得通，**规格一个字都没说** |
| 超出容差（漂移 > 50 ms）怎么办？ | 规格说漂移「**不自动改网格**」+「**不写进包**」，但**没说这个 downbeat 还要不要落包、落成什么** |

**为什么值得提**：两种读法对 **⑫** 的行为**完全相反** —— 而 ⑫ 恰恰是本项目用来兜「拍序号 = `beats[]` 下标」这条第一优先级不变式的检查：

| 读法 | 落包结果 | ⑫ 的行为 |
|---|---|---|
| **无条件吸附到最近的一拍** | 每个 downbeat 都落成某个 beat 的值 | ⑫ **永远不可能响**（写入侧再对，值也必然在 `beats[]` 里）→ **恒真断言**（实施方在两处明确写「**不是恒真断言**：写入侧写错就会响」—— 这句话只在「写入侧忘了吸附」这个**实现 bug** 情形下成立） |
| **容差内才吸附，超容差不吸附** | 漂移素材的 downbeat 落成**不在 `beats[]` 里的值** | ⑫ **会响** ✓（这是有意义的信号：该素材的拍网格与强拍不一致）—— 但这恰恰是 S3 想避免的「误报」形态，只是它此时**不是误报、是真信号** |

→ **同一份规格，两种读法，一个检查从「死代码」变成「真信号」** ——
**而实施方那句自评「⑫ 不是恒真断言」只在第二种读法下成立**。

**建议**（把「哪一拍」也写死，**一行**的事）：

- 在**方案 §3.2 + §5.5.2 + 计划 §5.3 + schema 的 `downbeats` description**里补一句：
  「**吸附规则 = 落到时间上最近的那一拍**（不设容差；漂移另由 ④ 的 50 ms 阈值单独判定并标红，**不改网格**、**不改变吸附结果**）」；
- **并据此明确 ⑫ 的地位**：若采纳「无条件吸附」→ ⑫ 只能靠**写入侧 bug** 触发，**就写明它是「写入侧的 sanity check」**（实施方已经这么写了 ✓，补上「它不会因规格歧义而响」即可）；
  若采纳「容差内才吸附」→ ⑫ 会在**漂移素材**上响（这是**想要的**信号），但要同时写明「**漂移素材的 downbeat 落成什么**」。
- **无论选哪种，都要写进 schema 的 description（唯一真相源）** —— 与 R2 立的「两个方向都要查」判据一致。
---

---

> **审计声明**：**本轮写入 `AUDIT.md`（全文重写为第二十一轮）**；
> **未修改「实施方案.md」、「AGENTS.md」、「后台工具实施计划.md」、「README.md」、
> 「packages/material/fixtures/README.md」、「schema/material.schema.json」、「scripts/check.mjs」**；
> **未新增任何代码或项目文件**（探针脚本写在系统临时目录，仓库内零新增）；**未改动任何项目代码 / schema / 文档**
> （§1.8 有实测）；**未推进 T04 及以后的任何实施工作**。
> 实施方的整改执行记录（**§0.7 / §0.8 / §0.9 / §0.10**）与第二十轮的发现原文（**附录 A**）**逐字保留**。
> 本轮**未执行任何整改** —— §5 的动作**待批准**；若采纳，涉及文档的条目须按 `AGENTS.md` §11 的顺序落文档，
> 代码条目可直接改。
>
> **结论：本轮没有新内容可审** —— 自第二十轮审计以来**无新提交、无工作树改动、无文件被改**
> （六项证据见 §0.2：提交历史 / 工作树 / 第二 worktree / 文件时间戳 / 三个落点定点复核 / 全 Desktop 扫描）。
> 第十九轮的 **S1 ~ S5** 经回归重测**维持闭环** ✓（无回退）；
> 第二十轮的 **T1 ~ T3** 三条**全部仍未整改** ✗（定点复核见 §1.5）；
> **本轮新发现 0 个 P0 / 0 个 P1 / 0 个 P2 / 0 个 P3**（没有新内容 → 没有新发现）。
> **T04 仍然可以开工**（T1 ~ T3 都不阻塞它；**T1 建议与 T04 同批做掉** —— 纯文档、零成本，
> 且赶在生成物首次入库前把三份「必填字段清单」副本对齐最省事）。
>
> **审计完成即暂停，等待下一步指示。**
---

> **审计声明**：**本轮写入 `AUDIT.md`（全文重写为第二十二轮）**；
> **未修改「实施方案.md」、「AGENTS.md」、「后台工具实施计划.md」、「README.md」、
> 「packages/material/fixtures/README.md」、「schema/material.schema.json」、「scripts/check.mjs」**；
> **未新增任何代码或项目文件**（探针脚本写在系统临时目录，仓库内零新增）；**未改动任何项目代码 / schema / 文档**
> （§1.7 有实测）；**未推进 T04 及以后的任何实施工作**。
> 实施方的整改执行记录（**§0.7 ~ §0.11**）与第二十轮的发现原文（**附录 A**）**逐字保留**。
> 本轮**未执行任何整改** —— §5 的动作**待批准**；若采纳，涉及文档的条目须按 `AGENTS.md` §11 的顺序落文档，
> 代码条目可直接改。
>
> **结论：第二十轮的 T1 ~ T3 验收通过**（逐条实测 6 项：三份「必填字段清单」副本**补齐 3/3** ✓、
> 「时间轴标红」这个悬空承诺**删干净**（实测 5 处命中**全是引述**）✓、时间轴清单**明确不含**漂移 ✓、
> 吸附规则**写死**为「落到时间上最近的那一拍」且**五处同批** ✓、⑫ 的地位写死为「写入侧的 sanity check」✓、
> **数据契约零变化**（schema 形状逐行一致 ✓）、红线一条未动 ✓、门禁链 17 步正常环境 10 / 7 / 0 ✓）。
> 本轮新发现 **0 个 P0 / 0 个 P1 / 0 个 P2 / 3 个 P3**：
> **U1**（计划 §5.3 第 1082 行的指针写成 §7.1，实际在 §7.3）、
> **U2**（T2 的替代载体「作业日志 / 导入时的提示」**没有落点**，且「导入时的提示」时序不成立）、
> **U3**（自检「grep「时间轴标红」→ 0 命中」与实测 5 命中不符 —— 实质结论对，断言不可复现）。
>
> **🚧 施工指令：可以开启下一阶段施工 —— T04**（写 `scripts/generate-types.ts` 与 `generate-models.py`，跑通并确认 CI diff 门禁生效）。
> 依据：① **schema 形状自第十九轮起一行未变** → **生成物首次生成即正确**；
> ② U1 ~ U3 三条 P3 **都不在 T04 的路径上**（一处括注指针 / 节拍侧载体措辞 / 自检措辞）→ **不改字段、不改解析器契约、不影响生成物**；
> ③ T04 落地时**照做附录 B 已登记的 M4 / M7**（npm 依赖加在**根** package.json；③ / ④ / ⑥ 三步从 skip **升级为 fail**）。
> U1 建议**与 T04 同批**做掉（一个词）；U2 与 **T12** 同批；U3 顺手更正。
>
> **审计完成即暂停，等待下一步指示。**
---

> **审计声明**：**本轮写入 `AUDIT.md`（全文重写为第二十三轮）**；
> **未修改「实施方案.md」、「AGENTS.md」、「后台工具实施计划.md」、「README.md」、
> 「packages/material/fixtures/README.md」、「schema/material.schema.json」、「scripts/check.mjs」、
> 「scripts/generate-types.ts」、「scripts/generate-models.py」及两个生成物**；
> **未新增任何代码或项目文件**（探针脚本写在系统临时目录，仓库内零新增）；**未改动任何项目代码 / schema / 文档**
> （§1.9 有实测）；**未推进 T05 及以后的任何实施工作**。
> 实施方的整改执行记录（**§0.7 ~ §0.11**）与第二十轮的发现原文（**附录 A**）**逐字保留**。
> 本轮**未执行任何整改** —— §5 的动作**待批准**；若采纳，涉及文档的条目须按 `AGENTS.md` §11 的顺序落文档，
> 代码条目可直接改（**V1 只改生成器，不改契约** → §11 不触发）。
>
> **结论：T04 判为「有条件通过」** —— 骨架、门禁（M7 三步转 fail ✓）、依赖落点（M4 ✓）、确定性、边界、契约零变化**全部合规** ✓；
> **Python 侧产物保真度很高**（15 条探针逐条符合预期 ✓）；
> **但 TS 侧产物有一处不可用类型**：`joint_names: never[]`（**V1**，P2）→
> 本轮新发现 **0 个 P0 / 0 个 P1 / 1 个 P2 / 2 个 P3**：
> **V1**（`joint_names: never[]` —— 不认 2020-12 的 `prefixItems`；**四道门禁全绿而产物是错的**；修法已验证）、
> **V2**（「19 个关节必须全部给出」在两套生成物里都丢了）、
> **V3**（**运行期由谁校验「包满足 schema」没写明** → schema 表达得了的约束可能**无人执行**）。
>
> **🚧 施工指令：先修 V1（一个 P2，改生成器 + 重新生成，不改契约、不触发 §11），再开 T05。**
> 理由：T05 的解析器与 T07 的 fixture 生成器都要用这些类型 —— `never[]` 会逼出 `as never[]` 强转，**类型从帮助变成误导**；
> 而 V1 的修法本轮**已由探针验证**（`prefixItems` + `items: false` → draft-07 的 `items: [...]` → 恰好 19 元组字面量、`any` 计数 0 ✓）。
> **V3 建议与 T05 的任务条目同批定**（解析器要不要先用 ajv 校验整包），**V2 随 V3 关闭**。
>
> **审计完成即暂停，等待下一步指示。**
