# DanceTool 审计报告（第二十五轮 · 2026-12-25 · X1 ~ X9 · **T05 的实施复审**）

> **审计对象**：提交 `c01e718`（2026-12-24，`feat: T05 落地 @material/core 解析器 + 首批 TS 单测（共享层依赖口径按 §11 三步同批落地）`）—— **15 个文件**（**0 个新增受控文件**、**+1646 −14**）：
> `实施方案.md`（头部 + §4.8 + §13.8）、`AGENTS.md`（§4 + §12）、`后台工具实施计划.md`（头部实施记录 + §12.1 + 附录 B T05）、`packages/material/package.json`、`packages/material/src/core/{stride,errors,schema,track,parser,index}.ts`、`packages/material/test/{parse,hard-checks}.test.ts` + `test/helpers/base-package.ts`、`scripts/check.mjs`、`pnpm-lock.yaml`。
> **审计基准**：*第二十四轮 AUDIT.md* 的 **W1 ~ W2**（2 个 P3；**W2 已由项目作者裁为方案 A'**） + `AGENTS.md` **§3.1 / §3.2 / §3.3 / §3.4 / §3.5 / §4 / §8 / §9 / §11 / §12** + `实施方案.md` **§3.2（12 条硬校验）/ §4.2 / §4.8 / §13.8** + `后台工具实施计划.md` **§4.4 / §12.1 / 附录 B T05** + `schema/material.schema.json`（唯一真相源）+ `scripts/check.mjs`
> **审计日期**：2026-12-25
> **状态**：*本轮只写入本文件*（**未修改任何项目代码 / schema / 文档**；探针与临时改动已全部还原，§1.8 有实测）。
>
> ⚠️ **实施方的整改执行记录（§0.6 ~ §0.12）原文保留** —— 本文件是**审计轨迹**，各轮的**发现与判定原文一律不改写**，只把**状态类**表述就地更新（审计 D5 确立的口径）。
> ⚠️ **第二十轮的发现原文（T1 ~ T3）也原文保留**，移入 **附录 A**（本轮**不删轨迹**）。
> ⚠️ **本轮未推进 T06 及以后**（朝向原语 / player / fixture 本体均未开始）。
> ⚠️ **本轮未执行任何整改** —— §5 的动作**待批准**。
> ⚠️ **本轮问题编号沿用未用字母 `X`**（第二十四轮用 `W`；全仓扫描确认 `X1 ~ X9` **未被占用**）。

---

## 0. 结论摘要

### 0.1 一句话结论 + **施工指令**

> 🚀 **施工指令：T05「有条件通过」→ T06 可以开工。**
>
> **本轮实测**（**不采信实施方自检**，全部自己跑）：
> · 门禁 `node scripts/check.mjs` = **17 步 / 14 通过 / 3 跳过 / 0 失败**（退出码 **0**）✓；
> · TS 单测 **2 个测试文件 / 29 例全绿** ✓（**我自己数的**）；
> · **12 条硬校验逐条实测**：① ⑤ ⑥ ⑦ ⑧ ⑨ ⑩ ⑪ **各由「那一条」自己触发**（用 `HardCheckError.check` 字段判定，**排除「被别的检查先抛错」的恒真断言**）✓；② 降级 / ③ 公式 / ④ 许可 / ⑫ 警告 **四类分型判据全对**（② ④ ⑫ **不抛**、只记 warning）✓；
> · **轨长校验四条路径全对**（`frame_count − start_index` / `.bin` 实际帧数 / `start_index` 缺省 0 / `start_index > frame_count`）✓；
> · **未识别的 `schema_version` 抛明确错误**（含「字符串 `'1'`」与「字段缺失」两种）✓；
> · **数据契约零变化**（`schema/material.schema.json` **不在改动清单里**；生成物**未重生成** —— 门禁 ④ 实测通过即证）✓；
> · **未越界**（`facingIndex` / `flipFacing` / `recordFacingOverride` / `swapLeftRight` / `getFacingDiscrete` **零实现**；player / tool **仍是空壳**；**无 fixture 本体**）✓。
>
> **但有 4 个 P2 + 5 个 P3**，其中两条**直接落在 T05 的验收判据上**：
> · **X1 / X2** —— **降级 ② 排在 ajv 之前**这个**必要例外**只登记在「实施记录」里，**没登记进两份权威清单**（方案 §3.2 / 计划 §4.4 仍写「ajv 先」）；它同时把 `downbeats: []`（**schema 判非法**）**静默修成合法**；
> · **X4** —— T05 条目写的是「去掉**两个包**的 `--passWithNoTests`」，只做了 `packages/material`；**`tool-web` 仍带着** → J5 的洞在 tool-web 上原样留着；
> · **X3** —— `README.md` **未同批同步**（§11 规则 5 点名了它）→ 「**下一棒：T05**」在本提交落地后**当场变错**。
>
> **放行判定**

| 项 | 判定 | 理由 |
|---|---|---|
| **T05** | 🚧 **有条件通过** | 8 项验收判据里 **6 项实测通过**、**2 项未达标**（X1 / X2 = 清单同步缺口；X4 = `--passWithNoTests` 只做一半）→ **这 3 条整改后转「通过」** |
| **T06** | 🚀 **可以开工** | X1 ~ X9 **没有一条落在 T06 的依赖面上**（朝向原语与本轮的解析器 / 清单 / 台账问题**正交**）→ **不必等整改**；但派活时**先划掉 T06 条目里那个 `setRoot`**（**X9**：它已在 T05 落地 → 否则重复实现） |
| **T07 ~ T10** | ⏳ 按序 | fixture 规格已完整 ✓ |
| **R1 ~ R21** | ✅ **一条未动** | 本次只改了 §4 的**依赖口径**（§11 三步同批落地 ✓），红线**内容**未变；`schema` **未动** → 数据契约零变化 ✓ |

### 0.2 闭环核对表（本轮独立实测，逐条）

> 判据来源：`实施方案.md` §3.2（12 条）+ `后台工具实施计划.md` §4.4（同一份清单）+ 附录 B **T05** + `AGENTS.md` §3.3 / §3.4 / §3.5 / §4 / §11。
> **探针方法**：在 `packages/material/test/` 下**临时**放一个探针文件（**本轮已删**，§1.8 有实测），用 `HardCheckError.check` 字段判断**到底是哪一条**抛的错 → 排除「被别的检查先抛错」的恒真断言（审计 S2 那一族）。

#### 0.2.1 12 条硬校验 —— 逐条

| # | 判据分型 | 本轮实测 | 判定 |
|---|---|---|---|
| **①** | 拒绝 | 把 `spine` 的 parent 改成 `head`（下标 4 > 1）→ 抛 `HardCheckError`，`check` = **「① joint_parents 合法性」** ✓（**不是**被别的检查先拦） | ✅ **实测通过** |
| **②** | 降级 | 缺 `downbeats` → **不抛** ✓ + `warnings` 含 `downbeats_degraded` ✓ + 推定结果 = `[beats[0], beats[4]]` = `[0, 2]` ✓；`downbeats: 5`（形状不对）→ **交给 ajv 拒收** ✓ | ✅ **实测通过**（降级的**边界**见 **X2**） |
| **③** | 公式 | `duration = frame_count ÷ fps`（**单一来源**）✓；旧口径第 2 / 3 级**未实现** ✓（符合 §3.2 ③「不要实现这两级，也不要为它们写单测用例」） | ✅ **实测通过** |
| **④** | 许可 | `tracks: []` + `members: []` → **不抛** ✓ | ✅ **实测通过** |
| **⑤** | 拒绝 | `beats[]` 倒序 → `check` = **「⑤ beats[] 升序」** ✓ | ✅ **实测通过**（「升序」的**严格性**见 **X5**） |
| **⑥** | 拒绝 | `beat_end < beat_start` → `check` = **「⑥ …」** ✓ | ✅ **实测通过** |
| **⑦** | 拒绝 | `facing_overrides[0].start > end` → `check` = **「⑦ …」** ✓ | ✅ **实测通过** |
| **⑧** | 拒绝 | `choreo.duration = 999` → `check` = **「⑧ …」** ✓；**`choreo.duration` 缺省时不算违规** ✓（探针：删掉 `duration` → 不抛） | ✅ **实测通过** |
| **⑨** | 拒绝 | `members` 里塞一个 `ghost` → `check` = **「⑨ …」** ✓ | ✅ **实测通过** |
| **⑩** | 拒绝 | `beat_end = 99`（`beats[].length = 8`）→ `check` = **「⑩ …」** ✓；边界探针：`beat_end = length − 1` **放行** ✓、`beat_end = length` **报错** ✓ | ✅ **实测通过** |
| **⑪** | 拒绝 | `facing_overrides[0].member_id = 'ghost'` → `check` = **「⑪ …」** ✓ | ✅ **实测通过** |
| **⑫** | 警告 | `downbeats = [999]` → **不抛** ✓ + `warnings` 含 `downbeat_not_in_beats` ✓ | ✅ **实测通过** |

#### 0.2.2 §11 三步 / 依赖 / 解析器顺序 / 轨长 / 契约 / 越界

| 项 | 本轮实测 | 判定 |
|---|---|---|
| **§11 三步同批落地** | `实施方案.md` §4.8（第 1 步）✓ → `AGENTS.md` §4 + §12（第 2 步）✓ → `packages/material/package.json` + `src/core/*`（第 3 步）✓ —— **三者都在 `c01e718` 这一个提交里**（`git show --stat` 实测）✓；**口径块逐字一致**：我把两处文本抽出来做**逐字节比较** → **各 1106 字节、等长、逐行相同、`-ceq` 精确匹配** ✓ | ✅ **通过**（**同一提交内的编辑先后无法从 git 证明** —— 见 §6） |
| **`ajv` 落在共享层 `dependencies`** | `packages/material/package.json` → `dependencies` = `{ajv ^8.20.0, ajv-formats ^3.0.1, three ^0.187.0}` ✓；**根 `package.json` 的 `devDependencies`（ajv / ajv-formats / json-schema-to-typescript）原样保留** ✓；锁文件由 pnpm 正常更新（`pnpm-lock.yaml` 里 `packages/material` 新增两条 `specifier` / `version`）✓ → **不是手改** ✓ | ✅ **通过** |
| **解析器顺序** | 实测调用序 = **版本分派 → 降级 ② → ajv 整包 → 12 条硬校验 → 轨长校验**（`parser.ts:135-142`）✓ —— **但与两份清单写的「ajv 先」不一致** → **X1** | ⚠️ **有条件通过** |
| **轨长校验** | ① `.bin` 少一帧 → **抛 `TrackDataError`**（消息含「轨长不符」）✓；② `start_index = 5` + `.bin` = **整片长度** → **抛错** ✓（正是「不能直接取 `.bin` 长度」那条）；③ `start_index` **缺省** → 视作 0，`.bin` 必须 = `frame_count` ✓；④ 字节数不是整帧 → **抛错** ✓；⑤ `start_index > frame_count` → **抛错**（轨长为负）✓ | ✅ **实测通过** |
| **`frame_count` 缺失** | 探针：删掉 `choreo.frame_count` → **ajv 当场拒收**（`SchemaValidationError`）✓ → 轨长校验**不会被绕过**（§3.3 的「缺它 → 这条公式无从执行」已被堵住） | ✅ **通过** |
| **未识别的 `schema_version`** | `2` → `UnsupportedSchemaVersionError` ✓；字符串 `'1'` → **同样按未识别处理** ✓；**字段缺失** → **同样抛明确错误** ✓（不是笼统的 `Invalid material`） | ✅ **通过** |
| **数据契约零变化** | `git show --stat c01e718` → **`schema/material.schema.json` 不在改动清单里** ✓；门禁 ④「生成物与仓库一致」实测 **[通过]** ✓ → 生成物**未重生成** ✓ | ✅ **通过** |
| **门禁翻转** | 「TS 单测」步：`skip`（测试文件数为 0）→ **`fail`** ✓；`packages/material` 的 `test` 脚本去掉 `--passWithNoTests` ✓；**但 `tool-web` 仍带着** → **X4** | ⚠️ **有条件通过** |
| **门禁链整体** | 本轮实测 **17 步 = 14 通过 / 3 跳过 / 0 失败**（退出码 0）✓；3 个跳过项 = 视觉回归 / 跨宿主 parity / 线上渲染器校验，**与实施记录完全一致**、**无新增跳过** ✓；门禁 ⑬ 共享层红线 grep 扫 **8 个文件**（core 7 + player 1）→ **本轮新增的 5 个源文件全在扫描范围内** ✓ | ✅ **通过** |
| **门禁登记一致性** | 登记表 **13 道（常开 7 / 条件启用 3 / 待落地 3）** 与计划 §12.1 **一致** ✓ —— **TS 单测步本来就是「常开」**（§12.1 的「1 ~ 5 + ④ + ⑬」），本轮改的是「0 文件时 skip→fail」的**行为**、**不是门禁状态** → **分类计数不需要变** ✓；但门禁 ⑤ 的状态标签**本身已过期** → **X8** | ⚠️ **基本一致** |
| **未越界** | 全仓 grep：`facingIndex` / `facingToPoints` / `flipFacing` / `recordFacingOverride` / `swapLeftRight` / `getFacingDiscrete` / `FACING_8_LABELS` → **只出现在注释里**（`index.ts` 的「T06 待做」清单 + `track.ts` 的 `setFacing` 注释），**零实现** ✓；`packages/material/src/player/index.ts` 与 `tool/index.ts` **仍是空壳**（`export {};`）✓；**无 fixture 本体** ✓ | ✅ **通过** |
| **T06+ 的 API 没有提前实现** | `setFacing` / `setRoot` / `setPosition` / `setConfidence` 是**视图的读写原语**（方案 §4.2 的 `FullTrackView` / `RootTrackView` 接口里本来就有）✓；`setFacing` **不自动登记覆盖记录** ✓（符合 §4.2 与 AGENTS.md §9）；`setRoot` **平移该帧全部关节**（不是只改 hips）、**Y 不动** ✓ | ✅ **通过**（`setRoot` 的**台账重复登记**见 **X9**） |

### 0.3 实施方自检复核（T05 实施记录里的 9 条声明，逐条实测）

| 实施方自检原文 | 本轮实测 | 判定 |
|---|---|---|
| 「门禁 `node scripts/check.mjs` = **14 通过 / 3 跳过 / 0 失败**，TS 单测 **2 个测试文件、29 例全绿**」 | **逐条复现** ✓：本轮实跑 → **17 步 / 14 通过 / 3 跳过 / 0 失败**（退出码 0）✓；`pnpm --filter @material/material test` → **Test Files 2 passed (2) / Tests 29 passed (29)** ✓ | ✅ **属实** |
| 「`实施方案.md` §4.8 与 `AGENTS.md` §4 的口径块**逐字一致**（称已用脚本比对）」 | **复现** ✓：我用 PowerShell 抽出两处块（起止标记相同）→ **各 10 行、各 1106 字节、`Compare-Object` 逐行无差异、`-ceq` 精确匹配** ✓ —— **不是眼看** | ✅ **属实** |
| 「12 条硬校验的反例用例**逐条存在**」 | **复现** ✓：`hard-checks.test.ts` 里 ① ⑤ ⑥ ⑦ ⑧ ⑨ ⑩ ⑪ 各有 **1 个 `toThrow`**、② ④ ⑫ 各有「**不抛**」断言、③ 无独立反例 —— **逐条对上** ✓；**更进一步**：我用**自己的**探针按 `check` 字段验证**每条由那一条触发**（§0.2.1）→ **无恒真断言** ✓ | ✅ **属实**（且**比自检更强**） |
| 「降级 ②（`downbeats` 缺失→降级 + warning）**排在 ajv 之前**，其余必填字段由 ajv 拒收」 | **复现** ✓：`parser.ts:139-140` 的调用序确实是「先 `degradeDownbeats` 再 `validateAgainstSchema`」；探针：**删掉 `source` 后仍然被 ajv 拒收** ✓（降级只补 `downbeats`）—— **但这个顺序与两份清单写的「ajv 先」冲突** → **X1**；且它把 `downbeats: []` 也降级放行 → **X2** | ⚠️ **属实、但不完整** → **X1 / X2** |
| 「`beats[]` 升序实现为**非递减**（只拒严格下降）」 | **复现** ✓：`parser.ts:286` 是 `if (current < previous)` → 只拒严格下降；探针：`[0, 0.5, 0.5, 1.5, …]` → **不抛** ✓ —— **但这个口径在两份清单里都没登记** → **X5** | ⚠️ **属实、但不完整** → **X5** |
| 「轨道视图帧号 = **全局帧号**（轨内偏移 = frame − start_index），越界抛错不夹取」 | **复现** ✓：`track.ts` 的 `localFrame()` = `frame − startIndex`，越界抛 `TrackAccessError`；探针：`getFacing(frame_count)` 与 `getFacing(-1)` → **都抛「越界」** ✓；`start_index = 5` 时 `frameCount` = `frame_count − 5` ✓ | ✅ **属实** |
| 「运行时的包类型叫 `V1`（生成物把包类型命名为 `Material`，运行时导出显式覆盖）」 | **复现** ✓：生成物里是 `export type Material = V1;`（`material.types.ts:14`）+ `export interface V1`；`index.ts:15` 先 `export * from './material.types.js'`、再**显式** `export { …, type Material, … } from './parser.js'` → **显式导出优先**（ES 语义）✓；**编译期无歧义** ✓（门禁 tsc [通过]） | ✅ **属实**（且与方案 §4.2 的运行时 `Material` **同名同义** ✓） |
| 「`schema/material.schema.json` 以**相对路径**被 core **直接 import**（不生成第二份）」 | **复现** ✓：`schema.ts:19` = `import materialSchemaJson from '../../../../schema/material.schema.json'`；全仓 grep → **只有这一处**，**没有第二份副本** ✓ | ✅ **属实**（**代价**见 **X7**） |
| 「共享层新增依赖 `ajv` + `ajv-formats`，根 `package.json` 的 devDependency **保留不删**」 | **复现** ✓：`packages/material/package.json` 的 `dependencies` 含 ajv + ajv-formats ✓；根 `package.json` 的 `devDependencies` **ajv / ajv-formats / json-schema-to-typescript` 三项原样在** ✓；**`ajv-formats` 不是无用依赖** —— `schema.ts:14/32` 真的 `import addFormats` 并 `addFormats(ajv)`（schema 里有 `format: uri` / `format: date` → 不加就**不校验 format**）✓ | ✅ **属实** |

### 0.4 本轮新发现汇总（**编号未用字母** —— 第二十五轮沿用 **X**）

| 级别 | 数量 | 编号 |
|---|---|---|
| **P0** | **0** | ——（连续第十三轮无 P0） |
| **P1** | **0** | ——（连续第十三轮无 P1） |
| **P2** | **4** | **X1**（降级 ② 排在 ajv 之前这个**必要例外**没登记进两份权威清单 —— 照清单实现会让 ② 的降级**永不触发**）、**X2**（`downbeats: []` 被**静默修成合法** → 解析器比 schema 更宽容，绕过「唯一真相源」）、**X3**（`README.md` **未同批同步** → §11 规则 5 未履行，「下一棒：T05」当场变错）、**X4**（「去掉**两个包**的 `--passWithNoTests`」**只做了一半** → J5 的洞在 `tool-web` 上原样留着） |
| **P3** | **5** | **X5**（⑤「升序」实现成「非递减」，口径**未登记** → 重复拍时间能过解析）、**X6**（ajv + schema JSON 会随 `@material/core` 进**产品端** bundle，且 ajv 在**模块加载时**编译 schema）、**X7**（schema JSON 以**相对路径** import → 打包边界依赖仓目录；**代价已登记**，但没有门禁守）、**X8**（门禁 ⑤ 的登记状态「条件启用」**已过期** —— T03 遗留，**预存漂移**）、**X9**（计划附录 B 的 **T06 条目仍列着 `setRoot`** → 台账重复登记） |

### 0.5 **施工指令：T05「有条件通过」→ T06 可以开工**

| 项 | 判定 | 理由 |
|---|---|---|
| **12 条硬校验** | ✅ **8/8 实测通过** | §0.2.1 逐条（含「哪一条抛的错」的判定） |
| **轨长校验** | ✅ **通过** | §0.2.2 五条路径 |
| **§11 三步 + 口径块逐字一致** | ✅ **通过** | 逐字节比较 |
| **数据契约零变化** | ✅ **通过** | schema 未动 + 生成物未重生成 |
| **未越界** | ✅ **通过** | T06+ API 零实现；player / tool 空壳；无 fixture |
| **T05 的两个验收点** | 🚧 **未达标** | **X4**（两个包只做了一个）+ **X1 / X2**（清单没同步）→ 整改后 T05 转「通过」 |
| **T05** | 🚧 **有条件通过** | 条件 = **X1 / X2 / X3 / X4** 整改（同批，不改契约） |
| **T06** | 🚀 **可以开工** | X1 ~ X9 **无一条落在 T06 依赖面上**；但派活时**先划掉 `setRoot`**（**X9**） |
| **T07 ~ T10** | ⏳ 按序 | fixture 规格已完整 ✓ |
| **R1 ~ R21** | ✅ **一条未动** | 只改了 §4 的依赖口径；schema 未动 |

---

### 0.6 实施方自检复核（第二十三轮 §0.12 的自检断言，逐条实测）

| 实施方自检原文 | 本轮实测 | 判定 |
|---|---|---|
| V1：「产物的 `joint_names` 现在是**恰好 19 个字面量的元组** ✓；**正例探针**：按 schema 写一个合法的 `Skeleton` 字面量 → **类型检查通过** ✓（**不再需要 `as never[]` 强转**）；**反例探针**：把前两个关节**颠倒** → **编译期报错** ✓（`Type '"spine"' is not assignable to type '"hips"'`）；`any` 计数 **0** ✓；**Python 侧产物逐行未变** ✓」 | **逐条复现** ✓（本轮用**独立写的**编译期探针：正例 [编译通过]、反例 [编译失败] `error TS2322: Type '"spine"' is not assignable to type '"hips"'` ✓；19 字面量 + 顺序一致 ✓；`any` = 0、`never` = 0 ✓；Python 产物**不在本轮改动清单里** ✓） | ✅ **属实** |
| V2：「这条约束**有了运行期的执行点**（ajv 按 schema 的 `required` 判）✓；⚠️ 该结论是**规格层**的（T05 未开工 → 解析器**尚未实现**）—— 已在 T05 条目里写成**开工前必须做的事** ✓」 | 复现 ✓（T05 条目确实写明「**开工前已写死**」）—— **诚实的限定** ✓ | ✅ **属实** |
| V3：「写进 T05 条目 … **代价也写进条目**（ajv 从根 devDependency 变成 `@material/material` 的**运行期依赖** … 产品端 bundle 多约 40 KB）… **若日后体积不可接受** → 改为『工具端全量 ajv + 产品端只跑 12 + ⑬ ⑭ 两条』的分工」 | 复现 ✓（四条都在）—— 但**代价那条只记了体积**，**没提共享层的依赖白名单** → **W2** | ⚠️ **属实、但不完整** → **W2** |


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

---

### 0.13 实施方整改执行记录（第二十五轮 · 2026-12-26 · **T05 的实施复审整改**）

> **本节由实施方写入**：审计方写的**判定原文一律未改**（§2 的 X1 ~ X9 原文保留），只把**状态类**表述就地更新（§4.0 台账）。
> 整改依据 = 本文件 §5 的「建议的最小动作清单」第 1 ~ 10 条（**X1 ~ X9 + W1**）；
> **未推进 T06 及以后**（朝向原语 / player / fixture 本体均未开始）。

| # | 级别 | 实施方处置 | 落点 | 自检结果 |
|---|---|---|---|---|
| **X1** | P2 | **两份权威清单各加一句**：分层注里写明「**② 的降级是「唯一」排在 ajv 之前的处理** —— 否则「缺 downbeats」的包会被 ajv 当场拒掉，② 的「降级而不是报错」口径**永不触发**。它**只补 beats.downbeats**；其余必填字段一律由 ajv 拒收」 | `实施方案.md` §3.2 + `后台工具实施计划.md` §4.4（**同批**、逐字一致） | 两份清单的这句话**逐字一致**（剥掉块前缀与缩进后逐字节比对 ✓）；`parser.ts` 的调用序 = 版本分派 → 降级 → ajv → 12 条 → 轨长 ✓ |
| **X2** | P2 | **裁决 A**：降级**只覆盖「字段缺失」**（`downbeats: []` 与形状不对的一律**交给 ajv 拒收**）—— **解析器不得比 schema 更宽容** | `packages/material/src/core/parser.ts` + schema 的 `downbeats` description + 两份清单的 ② | 反例**真能触发**：`downbeats: []` → **抛 `SchemaValidationError`** ✓；缺 `downbeats` → **不抛 + 有 `downbeats_degraded` warning** ✓；`downbeats: 5` → 抛 `SchemaValidationError` ✓ |
| **X3** | P2 | README **三处同批改**：「下一棒：T05」→「下一棒：T06…」；「最新：第二十三轮」→「第二十五轮」；「当前状态」段把 T04 / T05 改成**已落地**（顺带把门禁分类计数改成 8 / 2 / 3、补 ajv 两处依赖的登记） | `README.md` | 全文 grep「下一棒：T05」= **0 命中** ✓；「第二十三轮」只落在**历史段落**（审计轨迹，不是指针）✓ |
| **X4** | P2 | `tool-web` 的 `test` **去掉 `--passWithNoTests`**（**两个包**都去）+ 门禁「TS 单测」步改**逐包**判据（**任一包测试被删光 → 门禁红**；**空包可观测**） | `tool-web/package.json` + `scripts/check.mjs` 的 `stepVitest()` | **实测翻转**：临时把 `tool-web` 的测试文件改名（vitest 找不到测试 → 退出非 0）→ 门禁该步**红**；改回后**绿** ✓（临时改动**已还原**） |
| **X5** | P3 | **裁决 A**：⑤ 改**严格升序**（`current <= previous` 即报错；**重复拍时间也算非升序**） | `parser.ts` + schema 的 `beats` description + 两份清单的 ⑤ | 反例**真能触发**：`beats = [0, 0.5, 0.5, 1.5, …]` → 抛 `HardCheckError`（`check` = 「⑤ beats[] 严格升序」）✓ |
| **X6** | P3 | 校验层拆成**独立子路径**（`@material/material/core/validate`）+ **不再**在模块作用域 `ajv.compile`（改**惰性编译**）+ `index.ts` **不再**无条件 `export * from './schema.js'`；另开**无 ajv** 的 `@material/material/core/model`（类型 + stride + errors + track） | `packages/material/src/core/{validate,model,index,schema}.ts` + `packages/material/package.json` 的 `exports` | `core/model` 子路径**不暴露**校验器（断言 `'validateMaterialSchema' in model === false` ✓）；`core` 入口仍能解析（消费者冒烟 ✓）；**惰性编译** → import 时**不编译** schema ✓ |
| **X7** | P3 | 保留并完善「**消费者能解析**」守门（`tool-web/test/core-consumer.test.ts`）：按**包名**导入 `core` / `core/model` / `core/validate` | `tool-web/test/core-consumer.test.ts`（新）+ `tool-web/tsconfig.json` | ✅ **守门在位**（4 条断言）；⚠️ **纯 Node ESM 消费整个 core 仍未通过** —— 实测在**第一个相对 import** 就断（`ERR_MODULE_NOT_FOUND`）：本包**无 build 脚本**、内部相对 import 用 TS 约定的 `.js` → 详见下面的「未做与未验证」 |
| **X8** | P3 | 门禁 ⑤ 的登记状态「条件启用」→「**常开**」（note 改写）+ **同批**把计划 §12.1 的分类计数改成 **常开 8 / 条件启用 2 / 待落地 3** | `scripts/check.mjs` 的 `GATE_REGISTRY` + `后台工具实施计划.md` §12.1 | 门禁自检打印「13 道（常开 8 / 条件启用 2 / 待落地 3），与计划 §12.1 一致」✓（两份**同批**改 → 那句自检不是假话） |
| **X9** | P3 | 附录 B 的 **T06 条目里划掉 `setRoot`**（标注「已随 T05 落地」） | `后台工具实施计划.md` 附录 B T06 | 附录 B 里的 `setRoot` 只剩 T06 的**划除标注**（与 T05 实施记录）✓ |
| **W1** | P3 | `scripts/generate-types.ts` 的 `toTuple()` 加守卫：`prefixItems` 与**非 `false`** 的 `items` 同时存在 → **显式抛错**（不静默丢弃 `items` 的语义） | `scripts/generate-types.ts` | 当前 schema 的 `joint_names` 是 `prefixItems` + **`items: false`** → **不误报** ✓（生成照常跑通） |

**门禁链复测**（`node scripts/check.mjs`）：**17 步 = 14 通过 / 3 跳过 / 0 失败** ✓（3 个跳过项：门禁 ① 视觉回归 / ② 跨宿主 parity / ③ 线上渲染器校验 —— 与之前**完全相同**，**无新增跳过项**）

**X4 的门禁翻转实测**（**临时改动，已还原**）：

1. `tool-web/test/core-consumer.test.ts` 临时改名 → vitest「找不到测试文件」→ 退出非 0 → 门禁「TS 单测」步**红**；
2. 改回原名 → 该步**绿**。

> 📌 **本轮数据契约的约束集合零变化**（只改 description 措辞 + 两份清单口径 + **parser 向 schema 收紧**）
> → **不递增 `schema_version`**（v1 尚未发布，`AGENTS.md` §3.4 规则 2）→ `AGENTS.md` §11 的红线顺序**不触发** ✓；
> R1 ~ R21 **一条未动** ✓；§11 **规则 5** 的跨文档同步义务已履行（两份清单 + `README.md` + 计划 §12.1 + 附录 B **同批**改 ✓）。
> 📌 **未推进 T06 及以后**：朝向原语（`facingIndex` / `flipFacing` / `recordFacingOverride` / `swapLeftRight`）、
> player、fixture 本体（T07）**仍未开始**。
> 📌 **未做与未验证**（如实登记）：
> · **「纯 Node ESM 消费整个 `@material/material/core`」未通过**（实测 `ERR_MODULE_NOT_FOUND`）：
>   本包**无 build 脚本**、`exports` 直指 `.ts` 源码、内部相对 import 用 TS 约定的 `.js` →
>   纯 Node 消费者在**第一个相对 import** 就断。schema JSON 的 import 已加 `with { type: 'json' }`
>   （**校验层子路径**在纯 Node ESM 下**实测可加载** ✓），但整包的「可独立分发」**未解决** ——
>   那是 X7 已登记的代价（`private: true` 的工作区包），**不是本轮能顺手修的**；
>   **没有为它加门禁**（那要先有 build 脚本 → 越界）。
> · **产品端 bundle 体积未实测**（`web/` 尚不存在）→ X6 的「+40 KB」仍是**审计的假设**，本轮只把**结构**拆开了。

---

## 1. 本轮独立复核 —— 确认没问题的部分（可复现）

### 1.1 变更范围核对：**15 个文件、0 新增受控文件、契约零变化**

~~~
$ git show --stat c01e718
 AGENTS.md                                    |  22 ++
 packages/material/package.json               |   4 +-
 packages/material/src/core/errors.ts         |  97 +++++
 packages/material/src/core/index.ts          |  23 +-
 packages/material/src/core/parser.ts         | 434 +++++++++++++
 packages/material/src/core/schema.ts         |  35 ++
 packages/material/src/core/stride.ts         |  54 ++++
 packages/material/src/core/track.ts          | 275 +++++++++++++
 packages/material/test/hard-checks.test.ts   | 181 +++++
 packages/material/test/helpers/base-package.ts | 210 +++++++++++++
 packages/material/test/parse.test.ts         | 194 ++++++++++
 pnpm-lock.yaml                               |   6 +
 scripts/check.mjs                           |  11 +-
 后台工具实施计划.md                            |  69 ++-
 实施方案.md                                     |  45 ++-
 15 files changed, 1646 insertions(+), 14 deletions(-)
~~~

→ **`schema/material.schema.json` 不在清单里** ✓ → **数据契约零变化** ✓；
→ **`packages/material/fixtures/` 无新增** ✓（fixture 本体属 T07）；
→ **`packages/material/src/player/index.ts` / `tool/index.ts` 未动** ✓（仍是空壳）；
→ **`README.md` 不在清单里** → **X3**。

### 1.2 门禁链实测：**17 步 = 14 通过 / 3 跳过 / 0 失败**（退出码 0）

~~~
$ node scripts/check.mjs
--- TS 单测 ---
[通过] TS 单测通过（2 个测试文件）。
--- CI 门禁 ⑤ 文档示例可校验 ---
[通过] 实施方案.md §3.2 的示例 package.json 通过 schema 校验。
--- 门禁 ⑬ 共享层红线 grep ---
[通过] 共享层未出现红线禁止项（扫描 8 个文件：packages/material/src/core、packages/material/src/player）。
--- 门禁清单完整性自检 ---
[通过] 门禁登记表完整：13 道（常开 7 / 条件启用 3 / 待落地 3），与计划 §12.1 一致。
=== 汇总：14 通过 / 3 跳过 / 0 失败 ===
~~~

→ 3 个跳过项 = **视觉回归 / 跨宿主 parity / 线上渲染器校验**，**与实施记录完全相同**、**无新增跳过** ✓；
→ 门禁 ⑬ 扫描范围 **8 个文件**（core 7 + player 1）→ **本轮新增的 5 个源文件全部在范围内** ✓
（`SHARED_LAYER_DIRS = ['packages/material/src/core', 'packages/material/src/player']`，先剥注释再匹配 ✓）。

### 1.3 TS 单测实测：**2 个文件 / 29 例全绿**（实施方「29 例」属实）

~~~
$ pnpm --filter @material/material test
 Test Files  2 passed (2)
      Tests  29 passed (29)
~~~

### 1.4 「恒真断言」排查：用 `check` 字段判定「**是哪一条**抛的错」（本轮自写探针）

> 实施方的用例断言 `toThrow(HardCheckError)` + `toThrow(/⑤/)` —— **正则能排除一部分误判，但同号约束仍可能互相掩盖**。
> 本轮用**独立探针**取 `err.check`（如「⑤ beats[] 升序」）**逐条比对** → **8 条拒绝型约束各由自己触发** ✓。

| 探针 | 改坏的地方 | 抛出的 `check` | 判定 |
|---|---|---|---|
| A-① | `joint_parents.spine = 'head'`（下标 4 > 1） | ① joint_parents 合法性 | ✅ |
| A-⑤ | `beats.beats.reverse()` | ⑤ beats[] 升序 | ✅ |
| A-⑥ | `beat_start = 3, beat_end = 1` | ⑥ eight_counts 拍序号闭区间 | ✅ |
| A-⑦ | `override.start = 5, end = 1` | ⑦ facing_overrides 区间 | ✅ |
| A-⑧ | `choreo.duration = 999` | ⑧ duration 与 frame_count ÷ fps 一致 | ✅ |
| A-⑨ | `members.push({member_id:'ghost'})` | ⑨ members 对应轨道 | ✅ |
| A-⑩ | `beat_end = 99`（`beats[].length = 8`） | ⑩ eight_counts 拍序号在 beats[] 范围内 | ✅ |
| A-⑪ | `override.member_id = 'ghost'` | ⑪ facing_overrides 指向真实成员 | ✅ |

→ **无一条被别的检查先拦** ✓；**四类非拒绝型判据**（② 降级 / ④ 许可 / ⑫ 警告 / ③ 公式）实测**不抛**、只出 warning ✓（§0.2.1）。

### 1.5 轨长校验：六条路径实测

| 探针 | 场景 | 实测 |
|---|---|---|
| D-1 | `.bin` 少一帧 | **抛 `TrackDataError`**（消息含「轨长不符」+ 期望帧数 + 实际字节数）✓ |
| D-2 | `start_index = 5`，`.bin` 给**整片**长度 | **抛错** ✓（正是「不能直接取 `.bin` 长度」那条） |
| D-3 | `start_index` **缺省** | 视作 **0**；`.bin` = `frame_count` → 通过 ✓；少一帧 → 抛错 ✓ |
| D-4 | 字节数不是整帧（+2 字节） | **抛错** ✓ |
| D-5 | `start_index > frame_count` | **抛错**（轨长为负）✓ |
| D-6 | 删掉 `choreo.frame_count` | **ajv 当场拒收** ✓ → 参照长度不会被绕过 |

### 1.6 口径块逐字一致：**机械比对**（不是眼看）

~~~
AGENTS.md block lines: 10
实施方案.md block lines: 10
byte lengths: AGENTS=1106  plan=1106
=== IDENTICAL (line-by-line) ===
CASE-SENSITIVE EXACT MATCH
~~~

→ §11 规则 5 的第 1、2 步**内容一致** ✓（抽取方式：两处都用同一起止标记 —— 「白名单口径（2026-12-24 裁决 …」到「…数据契约零变化…」）。

### 1.7 依赖与锁文件：`ajv` 落在**共享层 `dependencies`**，锁文件**非手改**

| 位置 | 实测 |
|---|---|
| `packages/material/package.json` | `dependencies` = `ajv ^8.20.0` + `ajv-formats ^3.0.1` + `three ^0.187.0` ✓（**运行期依赖**） |
| 根 `package.json` | `devDependencies` = ajv / ajv-formats / json-schema-to-typescript → **原样保留** ✓（门禁 ⑤ 用它） |
| `pnpm-lock.yaml` | `packages/material` 下新增 ajv / ajv-formats 的 `specifier` + `version`（8.20.0 / 3.0.1(ajv@8.20.0)）✓ → **包管理器生成，非手改** ✓ |
| `ajv-formats` 是否**无用依赖** | **不是**：`schema.ts:14/32` 真的 `import addFormats` 并 `addFormats(ajv)`；schema 里有 `format: uri` / `format: date` → **不加就完全不校验 format** ✓ |
| **ajv 8.20 的 `exports`** | 该版本**没有 `exports` 映射** → `ajv/dist/2020.js` 与 `ajv-formats` 的默认导入在**原生 Node ESM** 下也可用（本轮 `node --input-type=module` 实测：两个 default **都是 function**、`addFormats` 调用成功、**26 个 format** 注册）✓ |

### 1.8 探针复原 + 本轮边界

~~~
$ git status --porcelain -uall
 M AUDIT.md                            ← 本轮只写这一个文件
$ git ls-files | Measure-Object | Select-Object -ExpandProperty Count → 47   ← 未新增任何受控文件 ✓
~~~

→ 探针文件（`packages/material/test/audit25-probe.test.ts`，**22 例**）已**回收站移除**（`mavis-trash`）→ **仓库内零新增** ✓；
→ **未改动任何项目代码 / schema / 文档** ✓（本轮只写 `AUDIT.md`）。

---

## 2. 本轮新发现（逐条）

### X1 〔P2〕「降级 ② 排在 ajv 之前」这个**必要例外**没有登记进**两份权威清单** → 照清单实现会让 ② 的降级**永不触发**

**位置**：① `实施方案.md` §3.2「解析器的硬校验」② `后台工具实施计划.md` §4.4「解析器的硬校验」③ 实现 `packages/material/src/core/parser.ts:139-140` ④ 例外只登记在 `后台工具实施计划.md:564`（T05 实施记录 §C-1）

**触发条件**：任何人**按两份清单的字面顺序**重新实现 / 复核解析器（即「ajv 整包校验 → 12 条硬校验」）。

**可观察影响**：**② 的「缺 `downbeats` 时降级而不是报错」永不触发** —— schema 的 `beats` 块 `required` 含 `downbeats`，且 `downbeats` 有 `minItems: 1` → **缺 `downbeats` 的老素材会被 ajv 当场拒掉**（正是第十九轮 S4 收紧时写下的那句话的反面）→ 老素材的降级路径形同虚设；而两份清单**自称「与方案 §3.2 的清单逐条一一对应（① ~ ⑫，顺序与编号都相同）」** → **清单与实现不是同一件事**。

**证据（探针实测）**

| 探针 | 事实 | 判定 |
|---|---|---|
| B1 | 删掉 `beats.downbeats` 的包 → `validateMaterialSchema(raw) === false` | **确认**：不先降级就**必然被 ajv 拒掉** → 降级**必须**排在 ajv 之前 |
| B2 | 降级后的包 → `validateMaterialSchema(degraded) === true` | **确认**：降级**不会**造出一个 schema 非法的包 ✓（这一半没问题） |
| — | `parser.ts:139-140` = `degradeDownbeats(...)` → `validateAgainstSchema(...)` | **确认**：实现顺序与清单**不一致** |
| — | `实施方案.md` §3.2 分层注：「**解析器先 ajv 校验整包，再跑本清单的 12 条**」；`后台工具实施计划.md` §4.4 同样措辞 + 「**与方案 §3.2 的清单逐条一一对应**」 | **确认**：两份清单**都没写这个例外** |

**为什么值得提**

1. **实现的取舍本身是对的** —— 探针 B1 证明「ajv 先」会让 ② 变成死代码；实施方在 T05 实施记录 §C-1 **明确写下了这个决定和理由** ✓（这点做得好）。
2. **但它只登记在「实施记录」里，没登记进「清单」本身** —— 而两份清单被 §3.2 / §4.4 自己定义为「**实现者的工作单**」，方案 §13.8 又白纸黑字写「§3.2『解析器的硬校验』—— **不改**（12 条的编号、顺序、判据分型全部照旧）」→ **清单说的顺序 ≠ 代码的顺序**，且**两处都没改**。
3. **这正是本项目反复付费的那一类**：几层各说各话、都不报错（审计 S4 的原话：「**schema 放行了一个『按自己约束必然非法』的包** —— 正是本项目最贵的那类洞」）。本轮是它的**镜像**：**清单放行了一个『按自己顺序实现、② 必然失效』的实现**。
4. **§11 规则 5 的义务**：两份清单都引用了数据契约与红线 → 改了实现顺序就**必须在同一次变更里同步**（本轮**没有**）。

**建议**（**两处各加一句**，不改任何字段、不改契约）：

~~~
在 实施方案.md §3.2 与 后台工具实施计划.md §4.4 的分层注里补一句：

  ⚠️ **② 的降级是「唯一」排在 ajv 之前的处理** —— 否则「缺 downbeats」的包会被 ajv
     当场拒掉，② 的「降级而不是报错」口径**永不触发**。它**只补 beats.downbeats**；
     其余必填字段一律由 ajv 拒收。
~~~

（**同批**把 `后台工具实施计划.md:564` 的登记**抄进清单**，使「登记」与「清单」同处。）

---

### X2 〔P2〕`beats.downbeats: []`（**空数组**）被**静默修成合法** → 解析器比 schema 更宽容，绕过了「唯一真相源」

**位置**：`packages/material/src/core/parser.ts:196-197`（`degradeDownbeats`）vs `schema/material.schema.json` 的 `beats.downbeats`（`minItems: 1`）

**触发条件**：包里的 `beats.downbeats` **存在但为空数组**（`[]`）。

**可观察影响**：schema 明写 `downbeats` **至少 1 项**（「连 0 帧的空素材也要给出一个下拍」）→ **该包按 schema 是非法的**；但解析器把它**补成「下标 % 4 == 0」并放行**（只记 warning）→ **一个 schema 判非法的包被静默改成合法**，随后进入渲染链路 —— **「schema 是唯一真相源」在这一条上被绕过**，而且**不报错**。

**证据（探针实测）**

| 探针 | 事实 |
|---|---|
| B3 | `downbeats: []` 的包 → `validateMaterialSchema(withEmpty) === false`（**schema 拒收**） |
| B3 | 同一个包 → 解析器 **不抛**（`checkOf(withEmpty) === 'NO_THROW'`）→ **解析器比 schema 宽容** |
| B1 / B2 | 缺 `downbeats`（**字段缺失**）→ 降级放行 ✓（**这个是对的**，§3.2 ② 明确要「缺时降级」） |
| — | `parser.ts:196-197`：`if (downbeats !== undefined && !Array.isArray(downbeats)) return pkg;` / `if (Array.isArray(downbeats) && downbeats.length > 0) return pkg;` → **空数组落进降级分支** |
| — | `实施方案.md` §3.2 ② 原文：「解析到历史素材里**缺 downbeats** 时**降级**而不是报错」→ **「缺」≠「空」**；schema：`"downbeats": { "type": "array", "minItems": 1, … }` |

**为什么值得提**

1. **口径比清单宽了一格**：清单只授权「**缺** downbeats 时降级」；实现把「**空**」也一并降级了 —— **扩大授权范围**没登记。
2. **它让 schema 与解析器**对同一个包**给出**相反的判断**（schema：非法；解析器：合法）—— 与 S4 那次的形状完全相同，只是方向反过来。
3. **危害有限但不为零**：`downbeats: []` 是「写入了但没写全」的形状；降级会**猜**出强拍位置（每 4 拍一个）→ 8 拍成组的锚点可能是**猜的**，而 ⑫ 的存在意义正是「检查写入侧有没有吸附对」→ **降级把「写入侧写错」这件事盖住了**（只留一条 warning）。

**建议**（二选一，**写死**即可）：

- **A（推荐）**：把降级**限定为「字段缺失」** —— `parser.ts:197` 改成「非空数组 → 放行；**空数组 → 交给 ajv 拒收**」（与 schema 一致）；
- **B**：保留现状，但把「**空数组也降级**」**写进** 方案 §3.2 ② + 计划 §4.4 ② + schema 的 `downbeats` description（让 schema 与实现**说同一句话**）。

---

### X3 〔P2〕`README.md` **未同批同步**（AGENTS.md §11 规则 5）→ 「**下一棒：T05**」在本提交落地后**当场变错**

**位置**：`README.md`（第 90 行「下一棒」、第 98 行「最新轮次」、第 125 行「当前状态」）—— **不在 `c01e718` 的改动清单里**

**触发条件**：任何人读 `README.md` 判断项目当前进度 / 决定下一棒做什么。

**可观察影响**

| README 现存文字 | 本提交后的事实 | 性质 |
|---|---|---|
| 「**下一棒：T05**（@material/core：stride 常量 / `parseV1` / `serialize` + 首批单测）」 | **T05 已在本提交落地** | **本提交新造成的过期**（提交前这句是**准确**的） |
| 「最新：**第二十三轮** · T04 实施审计 + V1 ~ V3 新发现」 | 已是第二十四轮（本轮后为第二十五轮） | **预存漂移**（T04 遗留） |
| 「fixture 本体、类型 / 模型生成器与素材**均未开始**（T04 / T07 / T11 起）」 | T04 已于 2026-12-23 落地 | **预存漂移**（T03 / T04 遗留） |

**证据**

- `git show 8467f40:README.md` → 第 90 行确有「**下一棒：T05**」✓（**提交前准确**）；
- `git show --stat c01e718` → **`README.md` 不在改动清单里** ✓；
- `AGENTS.md` §11 规则 5：「**除本文件与 `实施方案.md` 外，任何引用红线 / 数据契约的文档（含 `后台工具实施计划.md`、`README.md`）必须在同一次变更中同步**」→ **README 被点名**，而它确实引用了：门禁分类计数、共享层的 ajv 依赖位置、**当前任务进度**；
- 本轮**改了红线**（§4 的依赖口径）→ §11 的同步义务**触发**。

**为什么值得提**

1. **「下一棒」是全仓最容易被照抄的一句** —— 它直接决定下一棒做什么。T05 已落地而 README 还指着 T05 → **要么重复做 T05，要么跳过 T06**。
2. **本项目对「文档不同步」有明确先例**（Q1「契约变更没同步到两份清单」= P3、T1「第三份必填字段清单副本没跟上」= P3）→ **本条按先例可判 P3**；本轮判 **P2** 的理由是：它同时**踩了 §11 规则 5 这条红线**（README 被**点名**），且是**本提交新造成**的过期（不是继承来的）。**判据与证据不变，读者可按先例取 P3。**
3. **README 里那句「门禁 ⑤ 的校验器 = 根 `package.json` 的 `ajv` / `ajv-formats`」** 现在**更要小心**：ajv 现在**同时**在共享层的 `dependencies` 里 —— 这句仍然成立（门禁 ⑤ 用的确实是根包），但读者会以为 ajv 只在根包 → **建议同批补一句**「共享层另有一份运行期依赖（见 `packages/material/package.json`）」。

**建议**（**同批，一分钟的事**）：README 三处 —— 「下一棒：T05」→「下一棒：T06（朝向原语）…（T05 已于 2026-12-24 落地）」；「最新轮次」→「第二十五轮」；「当前状态」段把 T04 / T05 改成**已落地**。

---

### X4 〔P2〕T05 条目写的是「去掉**两个包**的 `--passWithNoTests`」—— **只做了一半**，J5 的洞在 `tool-web` 上原样留着

**位置**：① 计划附录 B **T05**（`后台工具实施计划.md:2134`：「首批 TS 测试落地后：去掉**两个包**的 `--passWithNoTests`」）② `tool-web/package.json:12`（**仍带着**）③ `packages/material/package.json`（已改 ✓）④ `scripts/check.mjs` 的 `stepVitest()`

**触发条件**：`tool-web` 将来有了测试之后，有人**把那些测试删光**。

**可观察影响**：`tool-web` 的 `test` 脚本仍是 `vitest run --passWithNoTests` → **0 个测试文件时退出码 0（静默通过）**；而门禁的「测试文件数为 0 → fail」判据是**跨包求和**（`total = Σ "Test Files N"`）→ **只要 `packages/material` 还有测试，`tool-web` 的测试被删光不会让门禁变红** → **J5（「测试被删光必须让门禁变红」）在 tool-web 上原样留着**。

**证据（本轮实测）**

~~~
$ pnpm -r test
$ vitest run                                  ← packages/material
 Test Files  3 passed (3)                       （含本轮临时探针；正式提交态为 2）
$ vitest run --passWithNoTests                ← tool-web
No test files found, exiting with code 0        ← 静默通过，退出码 0
~~~

- `tool-web/package.json:12` = `"test": "vitest run --passWithNoTests"` ✓（**未改**）；
- `tool-web` **是 workspace 成员**（`pnpm-workspace.yaml` 含 `"tool-web"`）✓ → `pnpm -r test` **真的会跑到它**；
- `scripts/check.mjs` 的 `stepVitest()`：`const total = counts.reduce((sum, n) => sum + n, 0);` → **求和**，不是「每包都非空」；
- 本轮**同时**把 `const emptyPackages = …` 那行**删掉了** → 门禁**不再报告「几个包是空的」**（可观测性轻微回退：现在只能看到总数）。

**为什么值得提**

1. **T05 的验收判据是实施方自己写的**（「去掉两个包的 `--passWithNoTests`」），实施方在 **T05 实施记录的落点表**里把它**悄悄收窄成了一个包**（「`packages/material/package.json` | … `test` 脚本去掉 `--passWithNoTests`」）—— **落点表与条目不一致**。
2. **这正是 J5 那一族的形状**：J5 的原话是「`--passWithNoTests` 使『测试被删光』**不会**让门禁变红」→ **去掉一个包的，洞就留在另一个包上**。
3. **判定它「只做了一半」而不是「做错了」**：门禁**当前是红的正确形态**（material 的测试被删 → material 的 vitest 退出码非 0 → 门禁红 ✓）→ **不是门禁失效，是覆盖面没做完**。

**建议**（**一行**）：把 `tool-web/package.json` 的 `test` 改成 `"vitest run"`（**现在它 0 个测试 → 会退出非 0 → 门禁立刻红**）。⚠️ 若不想让它现在就红，就**把判据从「总数为 0」改成「每个包的测试文件数都为 0」**（`scripts/check.mjs` 的 `stepVitest()`），并**把 `emptyPackages` 那行加回来**（打印「几个包为空」）—— 这样**两个包都空**才红，**任一包被清空**也红。

---

### X5 〔P3〕⑤ `beats[]`「**升序**」实现成「**非递减**」（重复拍时间放行）—— 口径**未登记**

**位置**：`packages/material/src/core/parser.ts:286`（`if (current < previous)`）vs 方案 §3.2 ⑤ / 计划 §4.4 ⑤ / schema 的 `beats.description`

**触发条件**：`beats[]` 出现**重复**的拍时间（如 `[0, 0.5, 0.5, 1.5, …]`）。

**可观察影响**：解析器**放行** → **两个拍序号映射到同一时间** → §3.2 ⑥ 的 `end = beats[beat_end + 1]` 语义下，某个 8 拍组可能出现**零长度区间**（`start == end`）→ 教学端出现**空的 8 拍段**；D6 不变式「拍序号 = `beats[]` 下标，**一一对应**」被破坏（**不报错**）。

**证据（探针实测）**

| 项 | 内容 |
|---|---|
| 探针 C1 | `beats = [0, 0.5, 0.5, 1.5, 2, 2.5, 3, 3.5]` → 解析器 **不抛** → **确认**（当前实现 = 非递减） |
| 实现 | `parser.ts:286` 只在 `current < previous` 时报错；错误文案自称「拍时间必须**非递减**」 |
| 清单 | 方案 §3.2 ⑤「`beats[]` 必须**升序**（非升序即报错）」；计划 §4.4 ⑤ 同；schema：`"desc": "…**升序**…（非升序即报错）"` |
| 登记 | 全仓 grep「非递减」→ **只有 `parser.ts:290` 的错误文案**一处 → **口径没进任何清单** |

**为什么值得提**：实施方**自己**在自检里写了「`beats[]` 升序实现为**非递减**」—— 这是**诚实**的，但**只说了没说清** → 代码按一种读法走，两份清单按另一种读法写，**第三种读法（重复拍时间算不算「非升序」）没人裁**。本项目的老办法是「**口径写死**」（AGENTS.md §3.4 规则 2）。

**建议**（二选一，**都要落进两份清单 + 补一条反例**）：

- **A**：实现改成**严格升序**（`current <= previous` 即报错）—— 与「升序」的字面读法一致，且重复拍时间**确实是**数据损坏；
- **B**：保留「非递减」，把措辞改成「**非递减**（允许重复拍时间）」并写进 方案 §3.2 ⑤ + 计划 §4.4 ⑤ + schema 的 `beats` description，**同时补一条反例单测**（重复拍时间 → 放行）。

---

### X6 〔P3〕`ajv` + schema JSON 会随 `@material/core` 一起进**产品端** bundle，且 ajv 在**模块加载时**编译 schema（⚠️ 本条按「假设」记账，产品端尚不存在）

**位置**：① `packages/material/src/core/index.ts:18`（`export * from './schema.js'`）② `packages/material/src/core/schema.ts:35`（`export const validateMaterialSchema = ajv.compile(materialSchemaJson);` —— **模块作用域**）③ `packages/material/src/core/parser.ts:27`

**触发条件**：产品端（阶段 ⑨）import `@material/core` —— 而 `@material/player` **必然**要 import core（R10：共享渲染器消费数据契约）。

**可观察影响**

1. **ajv 进移动优先产品的 bundle** —— 计划附录 B T05 自己写的代价：「产品端 bundle 多约 **40 KB（gzip）**」；而 `index.ts` 的**无条件** `export * from './schema.js'` 让**每个**消费者都带上它（**player 从不校验任何包**）。
2. **冷启动多付一次 schema 编译** —— `ajv.compile` 在**模块作用域**执行 → **import 即编译**（不是第一次校验时）；player 永远用不到它。
3. **没有任何门禁量它** —— 门禁链 17 步里**没有**「产品端 bundle 体积」或「冷启动耗时」这一项（阶段 ⑨ 之前也量不了）。

**证据 / 状态**：代码事实**已确认**（上面三处行号）；**体积与耗时本轮无法实测** —— `web/package.json` **不存在**（门禁 ② 的 skip 原因就是「产品端尚未实现」）→ **本条按「假设」记账，不按「确认」**。

**建议**（**不阻塞**，但要在 T08 / T09 之前定）：把 schema 校验拆成**独立子路径导出**（如 `@material/core/validate`），`player` 只 import 不含 schema 的那部分；并在阶段 ⑨ 之前把「**产品端 bundle 体积上限**」写进门禁（现在一条都没有）—— 否则「+40 KB」这个代价**没有任何东西在看着它**。

---

### X7 〔P3〕`schema/material.schema.json` 以**相对路径**被 core 直接 import → 打包边界依赖**仓目录结构**（代价**已登记**，但**没有门禁守**）

**位置**：`packages/material/src/core/schema.ts:19` —— `import materialSchemaJson from '../../../../schema/material.schema.json';`

**触发条件**：任何**在仓外**消费 `@material/core` 的场景。

**可观察影响**

1. import 路径**逃出包根**（`packages/material/src/core` → 仓根）→ 包**不能独立分发**（目前靠 `private: true` 兜住 ✓）；
2. **Node 原生 ESM** 导入 JSON 需要 import attribute → **纯 Node** 消费者会 `ERR_IMPORT_ATTRIBUTE_MISSING`（**Vite / vitest 无碍** → **本轮的测试测不出来**）；
3. 本包**没有 build 脚本**（`exports` 直指 `./src/core/index.ts`）→ **打包边界完全由消费者的 bundler 决定**，而**没有任何门禁守这条边界**。

**证据**：`schema.ts:19` ✓；`packages/material/package.json`（**无 `build` 脚本**，`exports` 直指源码）✓；**已登记**：计划 T05 实施记录 + `schema.ts` 自己的注释（「代价：包对仓库目录结构有依赖（`@material/material` 是 `private: true` 的工作区包，不发布）」）✓ → **不是越界**。

**级别说明**：本条**不是违规**（代价已登记），记 P3 的理由是「**登记了代价 ≠ 守住了边界**」—— 没有任何测试或门禁会在消费者解析不了时叫醒。

---

### X8 〔P3〕门禁 ⑤ 的登记状态「条件启用」**已过期**（T03 遗留 · **预存漂移**，非本提交引入）

**位置**：`scripts/check.mjs:229-231`（`state: '条件启用'` + note「schema 定稿前无法校验…**T03 落地后自动转常开**」）+ 计划 §12.1 的「**条件启用 3 道**（② parity / ③ 线上渲染器校验 / **⑤ 文档示例可校验** —— 依赖满足时自动转常开）」

**触发条件**：读门禁登记表 / 计划 §12.1 的分类计数。

**可观察影响**：门禁 ⑤ **实际每次都跑且能红**（本轮实测 **[通过]**），但登记表仍标「条件启用」→ 分类计数「**常开 7 / 条件启用 3 / 待落地 3**」**少算了一道常开**（应为 8 / 2 / 3）；两份文件**互相一致** → 门禁自检**不会报**（自检只校验 id 集合 / 状态枚举 / 常开门禁有实现步骤 / 各门禁写清转常开条件 —— **不校验「状态」与「实际行为」是否相符**）。

**证据**：`scripts/check.mjs:229-231` ✓；门禁输出「CI 门禁 ⑤ 文档示例可校验 — **[通过]**」✓；**README 第 32 行写的反而是对的**（「门禁 ⑤「文档示例可校验」随之**自动转常开并通过**」）→ 反而证明 check.mjs 的标签是旧的 ✓。

**性质**：**预存漂移**（T03 于 2026-12-17 落地时留下的），**不是本提交引入** → 本轮**不计入对实施方的追责**，但既然本轮已经动过这张表（改了 TS 单测步的 note），**顺手改掉成本最低**。

**建议**：把 `scripts/check.mjs` 门禁 ⑤ 的 `state` 改成 `'常开'`，note 改成「schema 已于 2026-12-17 定稿 → **每次都跑**」；**同批**把计划 §12.1 的分类计数改成 **常开 8 / 条件启用 2 / 待落地 3**（两处**必须同批**，否则自检的「与计划 §12.1 一致」这句会变成假话）。

---

### X9 〔P3〕计划附录 B 的 **T06 条目仍列着 `setRoot`** → 台账**重复登记**（照单派活会重复实现）

**位置**：`后台工具实施计划.md:2154-2155`（T06 条目：「facingIndex… + **setRoot** / flipFacing / recordFacingOverride / swapLeftRight」）vs 同一文件 T05 实施记录的落点表（`track.ts` 行：「`setRoot` **平移该帧全部关节**（Y 不动）」）+ 实现 `packages/material/src/core/track.ts:234`（`FullTrack.setRoot`）/ `:269`（`RootTrack.setRoot`）

**触发条件**：按附录 B 给 T06 派活。

**可观察影响**：T06 的验收清单里**仍写着 `setRoot`** → 照着做会**重复实现一遍** `setRoot`（或误以为没做而重写）→ 多一次改动机会，且新实现可能与 T05 的**分叉**（两份 `setRoot` 语义不一致 = 又一处「几层各说各话」）。

**说明（为什么不判更重）**：`setRoot` **出现在 T06 不构成越界** —— 方案 §4.2 的 `FullTrackView` / `RootTrackView` 接口里**本来就有** `setRoot`（它是**视图接口**的一部分，不是朝向原语）→ T05 顺带落地是合理的，**且已写进 T05 实施记录** ✓。问题**只在台账重复登记**。

**建议**：把 T06 条目里的 `setRoot` **划掉**（改成「setRoot ✅ 已随 T05 落地」），只留 `facingIndex` / `flipFacing` / `recordFacingOverride` / `swapLeftRight`。

---

## 3. 跨文件状态（实测，2026-12-25）

| 文档 / 目录 | 状态 | 残留 |
|---|---|---|
| `packages/material/src/core/parser.ts` | ✅ **12 条硬校验 + 轨长 + 版本分派全落地** | ⚠️ **降级 ② 的顺序例外没进两份清单** → **X1**；**空数组也降级** → **X2**；**⑤ 非递减**口径未登记 → **X5** |
| `packages/material/src/core/track.ts` | ✅ **视图语义正确** | `setRoot` **平移全部关节**、Y 不动 ✓；越界**抛错**不夹取 ✓；帧号 = 全局帧号 ✓ → 无残留（台账重复 → **X9**） |
| `packages/material/src/core/schema.ts` | ✅ **直接 import 唯一真相源**（**无第二份副本** ✓） | 相对路径**逃出包根** → **X7**；**模块加载即编译 schema** → **X6** |
| `packages/material/src/core/stride.ts` | ✅ **偏移常量集中一处**（19 / 77 / 3 全从这里取 ✓） | 无 |
| `packages/material/src/core/index.ts` | ✅ **运行时 `Material` 显式覆盖**生成物的同名类型 | `export * from './schema.js'` **无条件** → **X6** |
| `packages/material/test/*` | ✅ **29 例全绿**；① ~ ⑫ **反例逐条存在**（分型正确 ✓） | **没有**「重复拍时间」的用例 → **X5** |
| `packages/material/package.json` | ✅ `ajv` / `ajv-formats` 进 **`dependencies`** ✓ | `test` 脚本已去掉 `--passWithNoTests` ✓ |
| **`tool-web/package.json`** | ❌ **仍带 `--passWithNoTests`** | **X4** |
| `pnpm-lock.yaml` | ✅ **包管理器生成**（非手改 ✓） | 无 |
| `scripts/check.mjs` | ✅ 「TS 单测」步 **skip → fail** ✓ | 门禁 ⑤ 状态标签过期 → **X8**；`emptyPackages` 计数被删（可观测性轻微回退）→ **X4** |
| `schema/material.schema.json` | ✅ **未动** | **契约零变化** ✓ → 生成物**未重生成** ✓ |
| `AGENTS.md` | ✅ **§4 白名单口径块 + §12 变更记录**（§11 第 2 步 ✓） | §12 的四要素按**本文件既有体例**齐备（日期 / 裁决内容 / 表格里的「为什么原决策不再适用」/ 影响面由「新内容」列承载 ✓） |
| `实施方案.md` | ✅ **§4.8 口径块**（§11 第 1 步 ✓）+ §13.8 变更记录 | ⚠️ **§3.2 的清单**仍写「ajv 先」→ **X1**；**§4.2 未改**（运行时 `Material` 与 §4.2 同名同义 ✓，不冲突） |
| `后台工具实施计划.md` | ✅ 头部 T05 实施记录 + §12.1 + 附录 B T05 已勾选 | ⚠️ **§4.4 的清单**仍写「ajv 先」→ **X1**；**T06 条目仍列 `setRoot`** → **X9** |
| `README.md` | ❌ **未同批同步** | 「下一棒：T05」**当场变错** → **X3** |
| `AUDIT.md` | ✅ **本轮已重写为第二十五轮** | 第二十轮判定原文（**附录 A**）与实施方 §0.6 ~ §0.12 **逐字保留** ✓；本轮新增 X1 ~ X9（§2 / §4.0） |
| **门禁链** | ✅ **17 步**（**14 通过 / 3 跳过 / 0 失败**，退出码 0） | 3 个跳过项 = 视觉回归 / parity / 线上渲染器校验（与实施记录**完全一致** ✓） |
| `packages/material/src/player/` · `tool/` · `fixtures/` | ✅ **未推进 T06+** | player / tool **空壳** ✓；**无 fixture 本体** ✓ |

**仍然待办**

| # | 事项 | 阻塞性 | 级别 |
|---|---|---|---|
| 1 | **X1**（降级 ② 的顺序例外**登记进两份权威清单**） | 不阻塞 T06；**T05 转「通过」前要做** | P2 |
| 2 | **X2**（`downbeats: []` 的降级边界**二选一写死**） | 同上 | P2 |
| 3 | **X3**（**README 同批同步**三处） | 同上 | P2 |
| 4 | **X4**（`tool-web` 的 `--passWithNoTests` **去掉**；或把门禁判据改成「**每包**都非空」） | 同上 | P2 |
| 5 | **X5**（⑤「升序 / 非递减」**口径写死** + 补一条反例） | 不阻塞 | P3 |
| 6 | **X6**（ajv / schema 的**产品端 bundle 与冷启动**代价 —— T08 / T09 之前定拆分方案） | 不阻塞；**阶段 ⑨ 之前**必须有度量 | P3 |
| 7 | **X7**（schema 的**打包边界** —— 建议加一条「消费者能解析」的守门） | 不阻塞 | P3 |
| 8 | **X8**（门禁 ⑤ 的**状态标签** + §12.1 计数**同批**改） | 不阻塞 | P3 |
| 9 | **X9**（T06 条目**划掉 `setRoot`**） | 不阻塞；**派 T06 活之前**改 | P3 |
| 10 | ~~**W1 / W2**~~ | ✅ **W2 已裁**（方案 A'，本提交落地）；**W1 仍待整改**（生成器 `toTuple` 守卫，一行） | P3 |
| 11 | **T06**（朝向原语） | 🚀 **可以开工**（本轮不放行条件） | — |
| 12 | **T07 ~ T10** | ⏳ 按序 | — |
| 13 | §13.3-E（8 点编号口径**复核**） | 不阻塞开工；**发布前**做 | — |
| 14 | `tracks[].end_index`（H19 的 v2 备选） | 不阻塞；已登记在方案 §12「待定」 | — |

---

## 4. 归档：历轮结论的闭环台账

> 各轮的**状态类**表述随整改推进会过期，已就地覆盖（见文首说明）。
> 下表保留**各轮的发现与判定**，逐条给出当前状态 —— **未做失真改写**。

### 4.0 第二十五轮：X1 ~ X9 —— **本轮新增**（T05 的实施复审）

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **X1** | 「**降级 ② 排在 ajv 之前**」这个**必要例外**只登记在 T05 实施记录里，**没登记进两份权威清单**（方案 §3.2 / 计划 §4.4 仍写「ajv 先」）→ 照清单实现，② 的降级**永不触发**（schema 的 `downbeats` 必填 + `minItems: 1` → 缺它的老素材被 ajv 当场拒掉）；探针 B1 / B2 实测：降级**必须**在前、降级后的包**仍过 ajv** ✓ | P2 | ✅ **闭环**（2026-12-26：两份清单各加一句「**② 的降级是「唯一」排在 ajv 之前的处理**」—— **逐字一致**；**不改契约**；见 §0.13） |
| **X2** | `beats.downbeats: []`（**空数组**）也被**静默修成合法** → **解析器比 schema 宽容**（schema 判非法、解析器放行）→ 绕过「唯一真相源」；清单只授权「**缺** downbeats 时降级」 | P2 | ✅ **闭环**（2026-12-26：取**裁决 A** —— 只降级「**字段缺失**」，`downbeats: []` 交给 ajv 拒收；schema 的 description + 两份清单的 ② 同批写死；见 §0.13） |
| **X3** | `README.md` **未同批同步**（§11 规则 5 点名了它）→「**下一棒：T05**」在本提交落地后**当场变错**（提交前是**准确**的）；另两处过期是 T03 / T04 遗留 | P2 | ✅ **闭环**（2026-12-26：README 三处同批改 —— 「下一棒：T06」/「第二十五轮」/「当前状态」；门禁分类计数与 ajv 两处依赖的登记一并补；见 §0.13） |
| **X4** | T05 条目写「去掉**两个包**的 `--passWithNoTests`」—— **只做了 `packages/material`**；**`tool-web` 仍带着** → 实测 `No test files found, exiting with code 0` → **J5 的洞在 tool-web 上原样留着**（门禁判据是**跨包求和**） | P2 | ✅ **闭环**（2026-12-26：**两个包**都去掉 `--passWithNoTests` + 门禁判据改成「**逐包**」（空包可观测）；门禁翻转**实测**过；见 §0.13） |
| **X5** | ⑤ `beats[]`「**升序**」实现成「**非递减**」（重复拍时间**放行**）→ 两个拍序号映射到同一时间 → 8 拍组可能**零长度**、D6「一一对应」被破坏（**不报错**）；口径**未进任何清单** | P3 | ✅ **闭环**（2026-12-26：取**裁决 A** —— **严格升序**（重复拍时间也报错）+ 反例单测 + 两份清单与 schema 的 description 同批写死；见 §0.13） |
| **X6** | `index.ts` **无条件** `export * from './schema.js'` + `ajv.compile` 在**模块作用域** → ajv + schema JSON 会随 `@material/core` 进**产品端** bundle，且 **import 即编译**（player 从不校验）→ 与 AGENTS.md §7.3「移动端体验 > 桌面端功能」相抵；**无任何门禁量它** | P3 | ✅ **闭环**（2026-12-26：校验层拆成**独立子路径** `core/validate` + **无 ajv** 的 `core/model`；`ajv.compile` 改**惰性**；见 §0.13）⚠️ **体积门禁仍未加**（阶段 ⑨ 前再定；体积仍按「假设」记账） |
| **X7** | `schema/material.schema.json` 以**相对路径** import（**逃出包根**）→ 包不能独立分发、纯 Node ESM 消费者会 `ERR_IMPORT_ATTRIBUTE_MISSING`、本包**无 build 脚本** → **打包边界无人守**（代价**已登记**，但**登记 ≠ 守住**） | P3 | ✅ **闭环**（2026-12-26：消费者冒烟守门**已加**（`tool-web/test/core-consumer.test.ts`）；⚠️ **纯 Node ESM 消费整个 core 仍未通过**（实测 `ERR_MODULE_NOT_FOUND`）→ 如实登记在 §0.13 的「未做与未验证」 |
| **X8** | 门禁 ⑤ 的登记状态「条件启用」**已过期**（T03 于 2026-12-17 落地，它**每次都在跑且能红**）→ 分类计数「常开 7 / 条件启用 3」**少算一道常开**；两份文件互相一致 → 自检**不报错**（自检不校验「状态 vs 实际行为」） | P3 | ✅ **闭环**（2026-12-26：check.mjs 的门禁 ⑤ 改「常开」+ 计划 §12.1 的计数改 **8 / 2 / 3**，**同批**；见 §0.13） |
| **X9** | 计划附录 B 的 **T06 条目仍列着 `setRoot`**（T05 记录已声明它落地）→ 照单派活会**重复实现**；**不构成越界**（方案 §4.2 的视图接口里本来就有 `setRoot`） | P3 | ✅ **闭环**（2026-12-26：附录 B 的 T06 条目里 `setRoot` **已划除**并标注「已随 T05 落地」；见 §0.13） |

> 值得留档：**本轮是第一次审「解析器实现」**（前几轮审的是规格与生成器）。判据与审文档时**又不同**：
> · **文档的缺陷** = 「说法与事实不符」；
> · **实现的缺陷** = 「**清单与实现的顺序 / 边界对不上，而所有门禁都绿**」。
> → **X1 / X2 是同一族的两个面**：本项目反复付费的那一类是「**几层各说各话、都不报错**」（S4 的原话）——
>   上一次是「**schema 放行了一个按自己约束必然非法的包**」，这一次是「**清单放行了一个按自己顺序实现、② 必然失效的解析器**」。
> → **判据（合并）**：**清单里的「顺序」与「边界」和实现同样是要交付的契约** —— 只登记「做了什么」不够，
>   必须登记「**在什么顺序下、什么范围内做**」（X1 = 顺序；X2 / X5 = 范围）。
>
### 4.1 第二十四轮：W1 ~ W2 —— **本轮新增**（V1 ~ V3 的整改复审）

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **W1** | 新加的 `toTuple()` 在「`prefixItems` 与**非 `false`** 的 `items` 同时存在」时会**静默丢掉 `items` 的语义**（探针实测）—— 当前 schema **无此形状** → **今天无影响**；但这是「机械变换悄悄丢约束」的通用陷阱，而 **V1 恰恰就是这一类**（同一个坑第二次出现）→ 建议**显式拒绝**（抛错）而不是静默丢弃 | P3 | ⏳ **待整改**（顺手加一行守卫） |
| **W2** | V3 的**方案 A** 让 **ajv 成为共享层（`@material/core`）的运行期依赖** → 与 `AGENTS.md` §4 / `实施方案.md` §4.8 的「**只允许依赖 three + @material/core**」**白名单口径冲突待裁**（窄读不违规 / 宽读违规，**两种读法都讲得通**）；实施方记了**体积代价**与**退路**，**没记这条红线口径** | P3 | ⏳ **待整改**（**写解析器之前裁**） |

> 值得留档：**两轮连着的两条判据，是同一条的两次投影**：
> - 第二十三轮：「**类型 ≠ 校验** —— 静态类型必然丢约束，必须有第三道『运行期按 schema 校验』」；
> - 第二十四轮：「**机械变换也会丢约束** —— 变换必须**显式拒绝**它表达不了的形状，而不是静默降级」。
> → **判据（合并）**：**凡是把「更严格的表达」降级成「更弱的表达」的地方（类型、变换、方言），都必须当场报错** ——
> 静默降级是本项目反复付费的那一类（V1 就是它的一次实证）。
### 4.2 第二十三轮：V1 ~ V3 —— **✅ 已闭环**（2026-12-23 整改，见 §0.12；**第二十四轮复核见 §0.2**，逐条通过；**T04 的「有条件通过」据此解除** ✓）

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
### 4.3 第二十二轮：U1 ~ U3 —— **✅ 已闭环**（2026-12-23 整改，见 §0.11；**第二十三轮复核见 §0.2**，逐条通过）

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
### 4.4 第二十一轮：**无新内容** —— ✅ **已完成**（2026-12-23；本轮**有**新提交 `1ed2266`，该轮结论已被第二十二轮取代）

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **（无）** | **本轮没有新内容可审**：自第二十轮审计（2026-12-22 17:56）以来**无新提交、无工作树改动、无文件被改**（§1.1 ~ §1.3、§1.7 的六项证据）→ **无新发现**；第十九轮的 S1 ~ S5 **回归重测无回退** ✓；**第二十轮的 T1 ~ T3 三条仍全部未整改**（§1.5 的定点复核） | — | ✅ **本轮完成**（结论：**待整改项原样继承**，见 §5） |

> 值得留档：**「没有新内容」本身也是一条要留痕的结论** ——
> 否则下一轮翻到台账会看到「第二十轮提了三条、实施方说改完了」，却**找不到改在哪**。
> → **判据（补充）**：**审计轮必须写明「审的是什么」** ——
> 「本轮无新提交 / 无文件改动」与「审了某个提交」是**同样有效**的审计对象，**都要落进台账**。
### 4.5 第二十轮：T1 ~ T3 —— **✅ 已闭环**（2026-12-23 整改，见 §0.11；**第二十二轮复核见 §0.2**，逐条通过）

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
### 4.6 第十九轮：S1 ~ S5 —— **✅ 已闭环**（2026-12-22 整改，见 §0.10；本轮复核见 §0.2）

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
### 4.7 第十八轮：R1 ~ R5 —— **✅ 已闭环**（2026-12-22 整改，见 §0.9；本轮复核见 §0.2）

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

### 4.8 第十七轮：Q1 —— **✅ 已闭环**（2026-12-22 整改，见 §0.8）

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

### 4.9 第十六轮：P1 ~ P3 —— **主体闭环，跨文档同步留一处缺口（Q1）**

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **P1** | `实施方案.md` 的头部 3 处 + 第 482 行仍写「schema 还没动 / 仍未执行 / 待落地」 | P3 | ✅ **闭环**（4 处全部改成事实状态；**历史表未动** ✓；头部与 §13.3-A 不再打架 ✓） |
| **P2** | 日期只校验形状不校验日历 | P3 | ✅ **闭环**（实测含闰年：非闰年 2 月 29 日被拒、闰年 2 月 29 日通过 ✓） |
| **P3** | 一批「JSON Schema 表达不了的约束」没登记给解析器；`choreo.frame_count` 非必填 → 轨长校验无从执行 | P3 | ⚠️ **主体闭环**（§11 流程完整 ✓；缺 frame_count 被拒 ✓；5 条约束已进 schema 的 description ✓）—— **两份实现清单未同步 → Q1**（已闭环）；**登记本身不全 → R2**（本轮新增） |

### 4.10 第十五轮：O1 ~ O4 —— **✅ 4/4 闭环**（2026-12-17 整改，2026-12-18 复核）

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **O1** | 漂移自检用 `JSON.parse` 读 `tsconfig.base.json` → 加一行注释就误伤 | P3 | ✅ **闭环**（加注释仍绿 ✓；加注释后仍能抓到新严格项 ✓） |
| **O2** | 模板插值里的**色值被报两次** | P3 | ✅ **闭环**（只报一条 ✓） |
| **O3** | 模板插值的**行号取模板起始行** | P3 | ✅ **闭环**（指向插值所在行 ✓） |
| **O4** | 规格 §3.1 引用必填清单的序号 | P3 | ✅ **闭环**（序号式引用清零 ✓） |

### 4.11 第十四轮：N1 ~ N6 —— **✅ 6/6 闭环**（N1 已由 S1 完全闭环）

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **N1** | fixture 规格漏了两个**必填字段** | P2 | ✅ **闭环**（N1 点名的 `schema_version` / `skeleton` 两项**确已补上** ✓；**同族漏项亦已由第十九轮 S1 补齐** —— §7.3 / §7.4 补上 `song` / `source`（/ `beats`）→ **「四个 fixture 4/4 通过」第一次真的成立**，本轮以「只写表里有的字段」的探针独立复现 ✓）。📌 **留档**：第十九轮曾**推翻**「4/4 仍成立」那句断言（当时它是**探针替规格补了字段**才绿的 → 恒真断言）；本轮起该断言**才站得住** |
| **N2** | 完整性自检不校验 `state` 取值 | P3 | ✅ **闭环** ✓ |
| **N3** | M2 未闭环：③ / ④ / ⑥ 步的 skip 文案仍写死阶段假设 | P3 | ✅ **闭环** ✓ |
| **N4** | 门禁 ⑬ 继承 K2 的模板插值盲区 | P3 | ✅ **闭环** ✓ |
| **N5** | 规格里 `license_evidence` 指向不存在的文件 | P3 | ✅ **闭环** ✓ |
| **N6** | `facing_overrides` 区间开闭语义没写明 | P3 | ✅ **闭环**（schema 已写「秒 + end 开区间」✓） |

### 4.12 第十三轮：M1 ~ M7 —— **M1 / M2 / M3 / M5 / M6 已闭环；M4 / M7 已登记**

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **M1** | README 三处指针过期 | P3 | ✅ **闭环** ✓ |
| **M2** | 门禁 skip 文案写死阶段假设 | P3 | ✅ **闭环**（由 N3 闭环） ✓ |
| **M3** | `SCRIPTS_TSC_FLAGS` 是基座的手抄副本，无同步机制 | P3 | ✅ **闭环**（漂移自检 ✓；**边界已由 O1 修掉** ✓） |
| **M4** | T04 的 npm 依赖必须加在**根** package.json | P3 | ⏳ **已登记在附录 B T04** |
| **M5** | `scripts/` 下出现 `.tsx` → TS17004 | P3 | ✅ **闭环** ✓ |
| **M6** | `enum` / `namespace` / 参数属性过不了第 ⑥ 步 | P3 | ✅ **闭环** ✓ |
| **M7** | 「文件被删 → ③ / ④ / ⑥ 一起退回 skip 而门禁照样全绿」 | P3 | ⏳ **已登记在附录 B T04** |

### 4.13 第十二轮：L1 ~ L6 —— **✅ 6/6 闭环**

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **L1** | `.gitignore` 的 fixtures 豁免**开得太宽** | P2 | ✅ **闭环** ✓ |
| **L2** | `fixtures/` 下 3 个**未跟踪残渣**会被下一次提交吞进去 | P2 | ✅ **闭环** ✓ |
| **L3** | `probe` 空 extra 组是审计探针残渣 | P3 | ✅ **闭环** ✓ |
| **L4** | `AUDIT.md` 的 K1 ~ K4 状态指针过期 | P3 | ✅ **闭环** ✓ |
| **L5** | `README.md` 的「最新轮次」指针过期 | P3 | ✅ **闭环** ✓ |
| **L6** | `scripts/` 下的 TS 无人做类型检查 | P3 | ✅ **闭环** ✓ |

### 4.14 第十一轮：K1 ~ K4 —— **✅ 4/4 闭环**

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **K1** | 「禁 any」扫描范围比类型检查范围窄 | P3 | ✅ **闭环** ✓ |
| **K2** | 手写词法器的两个洞 + 被证伪的注释保证 | P3 | ✅ **闭环** ✓ |
| **K3** | 锁文件步失败时丢输出 | P3 | ✅ **闭环** ✓ |
| **K4** | T01 没有任何提交 → 两道门禁半开 | P3 | ✅ **闭环** ✓ |

### 4.15 第十轮：J1 ~ J8 —— **8/8 闭环**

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

### 4.16 第九轮：H20 ~ H25 —— **6/6 闭环**

> 逐条验证见第九轮 §0.2。**H20** 与 **H8** 同形状（「指针修好了，被指端没修」）；
> **H22** 是治理逻辑的缺口（**变更记录里的落点必须真的存在**）；
> ⚠️ **同类证据已出现八次**（第九轮 H25 立的分工线至今仍有效，但**需要靠人记** —— **P1** 与 **Q1** 又是两次同族，
> 本轮 **R1 / R2** 是第三次：*同一处「读者会照着做」的清单，漏的层级一次比一次深*）。

### 4.17 第八轮 / 第七轮 / 第六轮 —— 全部闭环

> 第八轮 H14 ~ H19 **6/6** ✓（H19 的「v1 不支持中途退场」是一个真正的收缩 ✓）；
> 第七轮 H1 ~ H13 **13/13** ✓；
> 第六轮 G1 ~ G6 **6/6** ✓、F1 ~ F9 **9/9** ✓（G4「版本串别写死」已复发七次：H9 / H20 / J6 / M1 / O4 / **P1** / **本轮的 README 指针**）。

### 4.18 更早的轮次（第一 ~ 五轮）

发现与整改落点已分别归档在「实施方案.md」§13.1（第二轮 A/B/C）、§13.4（第三轮 L1~L8 / D 系列）、§13.5（第四轮 E 系列）、§13.6（第五轮 F 系列），以及 `AGENTS.md` §12 变更记录 ——
**本轮未复核这些轮次的每一项**，只在本轮涉及的范围（§0.2 / §0.3 / §1）内做了交叉验证。

---

---

---

---

---

---

---

## 5. 建议的最小动作清单（**全部待批准 · 本轮未执行**）

> **4 条 P2 + 5 条 P3**。**没有一条阻塞 T06** —— 但 **X1 / X2 / X3 / X4** 是 **T05 转「通过」的前置条件**。
> **全部不改数据契约**（`schema/material.schema.json` **不动**、生成物**不重生成**）→ **不触发 §11 的红线顺序**。

| 序 | 动作 | 改哪里 | 对应 | 级别 | 时机 |
|---|---|---|---|---|---|
| 1 | **X1**：两份清单各加一句「**② 的降级是唯一排在 ajv 之前的处理**（否则 ② 永不触发）；它**只补 `beats.downbeats`**，其余必填字段一律由 ajv 拒收」 | `实施方案.md` §3.2 + `后台工具实施计划.md` §4.4 | **X1** | P2 | **T05 转「通过」前** |
| 2 | **X2**：降级边界二选一 —— **A（推荐）**：只降级「**字段缺失**」，`downbeats: []` 交给 ajv 拒收；**B**：保留现状，把「空数组也降级」写进两份清单 + schema 的 `downbeats` description | `packages/material/src/core/parser.ts:196-197`（或三份文档） | **X2** | P2 | 同上 |
| 3 | **X3**：README 三处同批改 —— 「下一棒：T05」→「下一棒：T06…」；「最新：第二十三轮」→「第二十五轮」；「当前状态」段把 T04 / T05 改成**已落地** | `README.md` | **X3** | P2 | 同上 |
| 4 | **X4**：`tool-web/package.json` 的 `test` 去掉 `--passWithNoTests`（**一行**）；**或**把 `stepVitest()` 的判据从「总数为 0」改成「**每包**都非空」，并把 `emptyPackages` 那行**加回来**（打印几个包为空） | `tool-web/package.json`（或 `scripts/check.mjs`） | **X4** | P2 | 同上 |
| 5 | **X5**：⑤ 的口径二选一写死（严格升序 / 非递减），**同批**补一条「重复拍时间」的反例单测 | 方案 §3.2 ⑤ + 计划 §4.4 ⑤ + schema 的 `beats` description + 单测 | **X5** | P3 | 顺手 |
| 6 | **X6**：把 schema 校验拆成**独立子路径导出**（`@material/core/validate`），player 不带 ajv；并在阶段 ⑨ 之前把「产品端 bundle 体积」写进门禁 | `packages/material/src/core/index.ts` + `package.json` 的 `exports` + `scripts/check.mjs` | **X6** | P3 | **T08 / T09 之前**定方案 |
| 7 | **X7**：加一条「**消费者能解析 `@material/core`**」的守门（最小版：一个导入 `@material/core` 的冒烟测试） | `scripts/check.mjs` / 新增测试 | **X7** | P3 | 不阻塞 |
| 8 | **X8**：门禁 ⑤ 的 `state` 改「常开」+ note 改写；**同批**把计划 §12.1 的分类计数改成 **常开 8 / 条件启用 2 / 待落地 3**（两处必须同批，否则自检那句「与计划 §12.1 一致」变成假话） | `scripts/check.mjs` + `后台工具实施计划.md` §12.1 | **X8** | P3 | 顺手 |
| 9 | **X9**：T06 条目里**划掉 `setRoot`**（已随 T05 落地） | `后台工具实施计划.md` 附录 B T06 | **X9** | P3 | **派 T06 活之前** |
| 10 | ~~**W2**~~ —— ✅ **已裁**（方案 A'，本提交落地）；**W1** 仍待整改（`toTuple()` 遇「`prefixItems` + 非 `false` 的 `items`」应**抛错**而不是静默丢弃） | `scripts/generate-types.ts` | **W1** | P3 | 顺手（一行） |
| 11 | ~~**X1 ~ X9 全部整改后**~~ → **T05 由「有条件通过」转「通过」** | — | — | — | — |

---

## 6. 本轮**未**审计的范围（明确划界）

> 本轮**只审 T05 的这次实施**（提交 `c01e718`），以下内容**未审、未推进**：

| 项 | 状态 |
|---|---|
| **T06 ~ T30**（朝向原语 / player / tool / 管线 / 素材库 / 导出 / 发布） | ❌ **未开工**，本轮**未审、未推进** |
| **共享层依赖白名单的「口径」本身选得好不好** | ⚠️ **未审** —— 本轮只核对「口径**已写死**」且「两处**逐字一致**」✓；**不评价** A' 这个裁决本身 |
| **§11 三步在**同一提交内的编辑先后** | ⚠️ **无法从 git 证明** —— git 只记录**最终快照**；本轮只能验证「三者**同批**落地」+「两处口径块**逐字一致**」✓ |
| **产品端 bundle 体积 / 冷启动耗时** | ⚠️ **无法实测**（`web/package.json` 不存在）→ **X6 按「假设」记账** |
| **纯 Node ESM 消费 `@material/core`** | ⚠️ **未实测**（无消费者）→ 只做了**静态**核对（`exports` 映射 / import 形态） |
| **`packages/material/fixtures/` 的 fixture 本体** | ❌ **未开始**（T07；规格已完整 ✓） |
| **共享层红线 §4 的其余条目** | ⚠️ 只核对**依赖白名单**那一句 ✓；**未整体复核**这两节的其余条目 |
| **第一 ~ 二十四轮的逐条复核** | ❌ **未复核**（仅交叉验证，见 §0.2） |
| **项目代码 / schema / 文档** | ❌ **未改动** —— 本轮只写了 `AUDIT.md`（§1.8 实测） |

---

## 7. T06 开工前的检查清单（**给实施方** · 🚀 **可以开工**）

| # | 事项 | 关联 |
|---|---|---|
| 1 | 🚀 **可以开工** —— X1 ~ X9 **无一条落在 T06 的依赖面上**；但**派活前先划掉 T06 条目里的 `setRoot`**（已随 T05 落地 → 否则重复实现） | **X9** |
| 2 | 🚧 **T06 的 8 个边界必须写进单测**（**度域**算）：`+22.5° → 1 点` / `-22.5° → 2 点` / `+67.5° → 8 点` / `-67.5° → 3 点` / `+112.5° → 7 点` / `-112.5° → 4 点` / `+157.5° → 6 点` / `-157.5° → 5 点` | 计划 §4.4 |
| 3 | ⚠️ **区间参数一律 `startFrame` / `endFrame`（帧）**，落包才换算成秒；**帧→秒只在一处换算** | 计划 §4.4 / 第十轮 H4 |
| 4 | ⚠️ **`swapLeftRight` 必须「交换 l_/r_ 槽位值 + `facing += π`」**（不是「交换 + X 取反」）→ 交换后**不登记**覆盖记录 | 计划 §4.4 / AGENTS.md §9 |
| 5 | ⚠️ **`setFacing` 是逐帧原语、不登记**；`flipFacing` / `recordFacingOverride` **由 core 登记**（职责在 core，不在 UI） | 计划 §4.4 / 方案 §4.2 |
| 6 | 🚧 **T05 的两个验收点先补齐**（X1 / X2 清单同步、X4 `--passWithNoTests`）—— **与 T06 并行做**，不占 T06 的依赖 | **X1 / X2 / X4** |
| 7 | 🚧 **README 的「下一棒」在 T06 开工当天就要改**（X3）—— 否则第二次出现「指针指错棒」 | **X3** |
| 8 | ✅ **类型已经可用**：`joint_names` 是 **19 元组字面量** → 写 fixture / 解析器**不需要 `as never[]` 强转** ✓ | **V1**（第二十三轮闭环） |
| 9 | ✅ **门禁 ③ / ④ / ⑥ 已转 fail** ✓；**门禁 ⑬ 已扫到本轮新增的 5 个源文件** ✓ | **M7** / **J5** |
| 10 | ✅ **数据契约零变化**（schema 未动、生成物未重生成）→ **v1 字段集仍可调**（§3.4 规则 2）→ 若 T06 之后要改契约，**现在改仍免费** | **AGENTS.md** §3.4 / §12 |
| 11 | ⏳ **W1** —— 顺手加一行守卫（`toTuple()` 遇「`prefixItems` + 非 `false` 的 `items`」**抛错**而不是静默丢弃） | **W1**（第二十四轮） |

---

## 附录 A：第二十轮的发现原文（T1 ~ T3 · 2026-12-22 · **原文保留** · **已于 2026-12-23 闭环**）

> 📌 **本附录是第二十轮（52331c7 之后的审计轮）的原文，逐字保留**（审计轨迹不删）。
> **状态**：T1 ~ T3 已于 2026-12-23 整改（1ed2266），**三条全部闭环**；本轮复核见 **§0.2**。
> 本轮（第二十一轮）的复核结论见 **§2**；状态见 **§4.4**（第二十一轮；台账编号随本轮顺延）。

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
---

> **审计声明**：**本轮写入 `AUDIT.md`（全文重写为第二十四轮）**；
> **未修改「实施方案.md」、「AGENTS.md」、「后台工具实施计划.md」、「README.md」、
> 「packages/material/fixtures/README.md」、「schema/material.schema.json」、「scripts/check.mjs」、
> 「scripts/generate-types.ts」及两个生成物**；
> **未新增任何代码或项目文件**（编译期探针写在系统临时目录，仓库内零新增）；**未改动任何项目代码 / schema / 文档**
> （§1.8 有实测）；**未推进 T05 及以后的任何实施工作**。
> 实施方的整改执行记录（**§0.7 ~ §0.12**）与第二十轮的发现原文（**附录 A**）**逐字保留**。
> 本轮**未执行任何整改** —— §5 的动作**待批准**；若采纳，涉及文档的条目须按 `AGENTS.md` §11 的顺序落文档，
> 代码条目可直接改。
>
> **结论：第二十三轮的 V1 ~ V3 验收通过**（逐条实测 3 项 + 门禁 + 未越界）：
> **V1** —— 产物的 `joint_names` 是**恰好 19 个字面量的元组**、顺序与 schema **逐项一致** ✓、
> **编译期正例通过 / 反例报错**（`Type '"spine"' is not assignable to type '"hips"'`）✓ →
> **R5 的「19 关节、顺序固定」第一次在 TS 类型里被表达出来** ✓、`any` = 0 ✓、`never` = 0 ✓、**契约零变化** ✓；
> **V2 / V3** —— 方案 A（ajv 整包 → 12 条）已**写进 T05 条目**（为什么 / 怎么做 / 代价 / 退路四件齐）✓、
> 两份清单**同批**补了**分层注** ✓ → V2 随之关闭 ✓。
> 本轮新发现 **0 个 P0 / 0 个 P1 / 0 个 P2 / 2 个 P3**：
> **W1**（`toTuple()` 在「`prefixItems` + 非 `false` 的 `items`」时**静默丢掉** `items` 的语义 —— 当前无影响，但机械变换应当**显式拒绝**）、
> **W2**（V3 的方案 A 让 **ajv 成为共享层的运行期依赖** → 与 `AGENTS.md` §4 / `实施方案.md` §4.8 的
> 「**只允许依赖 three + @material/core**」白名单口径**冲突待裁** —— 实施方记了体积代价、没记这条红线口径）。
>
> **🚧 施工指令：可以开启 T05**（V1 已修 → 类型可用了；12 条硬校验 + 五类分型判据已在 T05 条目里 ✓）。
> **W2 必须在写解析器之前裁**（不阻塞开工，但裁错 → ajv 那一层整层返工）；**W1 顺手加一行守卫**。
>
> **审计完成即暂停，等待下一步指示。**