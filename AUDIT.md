# DanceTool 审计报告（第十三轮 · 2026-12-15 · M1 ~ M7）

> **审计对象**：提交 `52a5833`（2026-12-15 16:53）「fix: 完成第十二轮审计整改 L1 ~ L6
> （收窄 fixtures 豁免 / 清残渣 / 回退 probe extra / 补 scripts 类型检查门禁）」
> —— 涉及 **7 个文件**：`.gitignore` / `README.md` / 根 `pyproject.toml` / `uv.lock` /
> `scripts/check.mjs` / `后台工具实施计划.md` / `AUDIT.md`（**无新增文件、无新增依赖**）。
>
> **审计基准**：**第十二轮 AUDIT.md 的 L1 ~ L6**（逐条）+ `实施方案.md` **v1.6**（以其头部为准）+
> `AGENTS.md`（红线 / 数据契约）+ `后台工具实施计划.md` **v1.6**
> **审计日期**：2026-12-15（整改提交当日）
> **状态**：**本轮只写入本文件**；**未修改任何项目代码 / 源文件 / 配置**（验证用探针文件已全部删除并复原，§1.5 有实测）。
>
> ✅ **实施方的 §0.5「整改执行记录」原文保留**（§0.5）—— 审计方只**独立复核**，不改写其自检结论。
> ⚠️ **本文件已按授权重写为第十三轮**：第十二轮的**发现与判定原文压缩进 §4.1 的闭环台账**保留归档（未做失真改写），
> **状态列**已就地更新为「✅ 闭环」；历轮台账一并顺延（§4）。

---

## 0. 结论摘要

### 0.1 一句话结论

> **第十二轮的 L1 ~ L6 已 6/6 闭环，且每一条都是用探针实测复现的 —— 包括那道「新增的门禁第 ⑥ 步」，
> 它此前从未真正执行过（`scripts/` 下没有 TS 文件 → 一直 skip），本轮用 7 组探针把它逼出来跑了一遍：
> 合法文件 pass、类型错误 fail（门禁 exit=1）、7 个严格项逐条确认「咬得住」。**
>
> **本轮新发现 0 个 P0 / 0 个 P1 / 0 个 P2、7 个 P3**（全是留痕 / 边界 / 前瞻性提示，**不阻塞 T02**）。
> 整改本身**质量高**：`.gitignore` 的收窄**没有引入新豁免洞**（我逐类实测了 12 条路径），
> `check.mjs` 里那句「TS 7 报 TS5112」的技术断言**实测为真**（不是又一次「注释里的保证被证伪」）。
>
> **结论：第十二轮整改验收通过；T02 可以直接开工。**

### 0.2 逐条闭环核对（**每条都是独立实测**，非「读文档说通过」）

| # | 级别 | 第十二轮的结论 | 实施方的处置 | **本轮独立实测** | 判定 |
|---|---|---|---|---|---|
| **L1** | P2 | `.gitignore` 给 `packages/material/fixtures/` 的豁免**开得太宽** → `*.mp4` / `*.mp3` / `*.wav` 在 fixtures 下**不被忽略** → 红线禁入物一次 `git add -A` 即入库 | 豁免收窄为 `!packages/material/fixtures/**/*.bin` + 加 `__tmp/` / `tmp/` 忽略规则 | **造 12 个探针文件实测**（见 §1.3）：`.mp4` / `.mov` / `.wav` / `.mp3` **全部被忽略** ✓；`.bin`（根与子目录）与 `package.json` **仍可入库** ✓；`__tmp/` / `tmp/`（任意深度）**被忽略** ✓；`.env` **仍被忽略** ✓；**且没有引入新豁免洞**（见 §1.3 的「无回归」分析） | ✅ **闭环**（探针复现） |
| **L2** | P2 | `packages/material/fixtures/` 下 3 个未跟踪残渣（含 **0 字节** `v1-minimal/pose.bin`）会被下一次提交吞进去 | 删除 3 个残渣 + 加临时目录忽略规则 | `git status --porcelain -uall` **为空** ✓；`packages/material/fixtures/` 现为空目录 ✓；`git add --dry-run -A` **无任何 fixtures 条目** ✓ | ✅ **闭环** |
| **L3** | P3 | 提交 `930f707` 的 `probe` 空 extra 组是审计探针残渣 | 回退 `pyproject.toml` 末 3 行 + 重新 `uv lock` | 根 `pyproject.toml` 尾部**已无** `[project.optional-dependencies]` ✓；`uv.lock` diff **仅 1 行**（删 `provides-extras`）✓；`uv lock --check` **通过**（门禁第 ② 步实测）✓ | ✅ **闭环** |
| **L4** | P3 | `AUDIT.md` 的 K1 ~ K4 状态指针过期（实施方改了代码未更台账） | 同步台账状态（§3 / §4.0 / §5）；「改代码 → 必须同步更新台账」写进计划文档 §12.3 | `AUDIT.md` §3「仍然待办」6 行**全部改为 ✅ 已处置** ✓；§4.0 的 L1 ~ L6 状态列已覆盖 ✓；**判定原文未改** ✓；计划文档第 1495 行新增条款 ✓ | ✅ **闭环**（且**这次台账与代码同步了**） |
| **L5** | P3 | `README.md` 的「AUDIT.md 最新轮次」指针过期 | 文档表指针 → 第十二轮 + 「同步状态」补第十二轮段落 | `README.md` 第 36 行 → 「最新：**第十二轮**」✓；第 20 ~ 26 行新增第十二轮段落 ✓；「下一棒：T02」仍属实 ✓ | ✅ **闭环**（但**同表另两处指针仍旧** → **M1**） |
| **L6** | P3 | `scripts/` 下的 TS **无人做类型检查**（Node 类型剥离 ≠ 类型检查） | `check.mjs` 新增第 ⑥ 步「TS 类型检查（scripts/）」：命令行方式跑 `tsc`（不新增 tsconfig、不新增依赖） | **7 组探针实测**（见 §1.4）：合法文件 **pass**；类型错误 **fail**（`error TS2322`，门禁 **exit=1**）；严格项 TS2366 / TS2322 / TS6133 / TS2375 / TS1484 / TS7029 **逐条确认咬得住**；`node:fs` 可解析（`--types node` 生效）；注释里「TS 7 报 TS5112」的断言**实测为真** | ✅ **闭环**（探针复现） |

> **6/6 全部闭环**，**0 个 P0 / P1 / P2**。
> 这一轮特别值得肯定的是：**实施方没有只写「已处置」** ——
> `后台工具实施计划.md` 新增的「✅ 第十二轮整改记录」表里，**每条都写明了「本版处置」与「落在哪」**，
> `AUDIT.md` §0.5 的自检结论**逐条核对下来没有一句夸大**（§1.6）。

### 0.3 本轮新增发现汇总（**编号沿用字母序列 → M 系列**）

| 级别 | 数量 | 编号 |
|---|---|---|
| **P0** | **0** | —（连续第五轮无 P0） |
| **P1** | **0** | —（连续第五轮无 P1） |
| **P2** | **0** | —（**连续第二轮无 P2**；第十一轮起连续两轮零 P2） |
| **P3** | **7** | **M1**（`README.md` 同一张表里另有两处指针过期）；**M2**（门禁「跳过原因」文案里写死了阶段假设）；**M3**（`SCRIPTS_TSC_FLAGS` 是基座的**手抄副本**，会漂移）；**M4**（T04 的 npm 依赖必须加在**根** package.json —— 计划未写）；**M5**（`scripts/` 下出现 `.tsx` → 门禁报 TS17004，选项集不自洽）；**M6**（`enum` / `namespace` / 参数属性**过不了第 ⑥ 步** —— 与 Node 类型剥离的限制错位）；**M7**（「文件被删 → 门禁静默降级为 skip」**没有登记成任务**，J5 同族） |

### 0.4 下一步判定：**T02 可以开工**（M1 ~ M7 全部不阻塞）

| 项 | 判定 | 理由 |
|---|---|---|
| **第十二轮 L1 ~ L6** | ✅ **6/6 闭环** | §0.2 逐条探针实测复现 |
| **红线 / 数据契约** | ✅ **零变化** | 提交 `52a5833` **未触碰** `AGENTS.md` / `实施方案.md` / `schema/material.schema.json` ✓ → `AGENTS.md` §11 顺序**不触发** ✓ |
| **是否抢跑 T02** | ✅ **未抢跑** | 只改了 7 个文件、**未新增任何文件**（`git ls-files` 计数仍为 **33**）；`packages/material/fixtures/` 仍为空；`schema/material.schema.json` 仍是 399 行旧草案；core / player / tool 仍为空壳 ✓ |
| **门禁链** | ✅ **绿色** | **11 步 = 7 通过 / 4 跳过 / 0 失败**（本轮实测）；4 个跳过项**全部打印了原因** ✓ |
| **下一棒** | 🔧 **T02**（定 fixture 规格 + 五道 CI 门禁） | 附录 B 的下一项仍是 **T02**（**先于 schema 定稿**）✓；**M1 ~ M7 均不阻塞** |

> 📌 **开工前值得带上的三条**（都不阻塞，但会造成返工）：
> **M4**（T04 的依赖落点）→ 写 T04 之前先看一眼；
> **M6 / M7**（第 ⑥ 步的两个边界 + 「文件被删就变 skip」）→ **T04 落地时**一并处理，正好在附录 B T04 上加两行；
> **M1**（README 两处指针）→ 顺手改，1 分钟。

### 0.5 实施方整改执行记录（2026-12-15）

> **本节由实施方写入**：审计方写的**判定原文一律未改**，只把**状态列**就地更新为「✅ 闭环」。
> 整改依据 = 第十二轮 AUDIT.md §5 的「建议的最小动作清单」；**未推进 T02 及以后的任何实施工作**
> （`schema/material.schema.json` 仍是旧草案，`packages/material/fixtures/` 仍为空目录）。

| # | 级别 | 实施方处置 | 落点 | 自检结果 |
|---|---|---|---|---|
| **L1** | P2 | 豁免**收窄为只反选二进制载荷**：`!packages/material/fixtures/**/*.bin`；并加 `__tmp/` / `tmp/` 忽略规则 | `.gitignore` | `git check-ignore -v --no-index packages/material/fixtures/x.mp4` → 命中 **`.gitignore:25:*.mp4`**（**不再是反选**）；同目录的 `.bin` **仍不被忽略**（`git status` 实测显示为 `??`）✓ |
| **L2** | P2 | 删除 `__tmp/x.bin`、`__tmp/x.json`、`v1-minimal/pose.bin`（0 字节）及空目录 | 工作树 + `.gitignore` | `git status --porcelain -uall` **无任何 fixtures 残渣** ✓；`packages/material/fixtures/` 现为空目录（待 T07 造 4 个 fixture） |
| **L3** | P3 | 删除根 `pyproject.toml` 末尾的 `[project.optional-dependencies] probe = []` 并重新 `uv lock` | 根 `pyproject.toml` + `uv.lock` | `uv lock --check` **通过** ✓；锁文件 diff **仅 1 行**（`provides-extras` 删除）✓ |
| **L4** | P3 | 同步台账状态（本文件 §3 / §4.0 / §5） | `AUDIT.md` | 判定原文未改 ✓；「改代码 → 必须同步更新台账」已写入 `后台工具实施计划.md` §12.3 收尾约定 |
| **L5** | P3 | 文档表指针改为**第十二轮** + 「同步状态」补第十二轮段落 | `README.md` | 指针与本文件一致 ✓；「下一棒：T02」仍属实 ✓ |
| **L6** | P3 | 新增门禁第 ⑥ 步「**TS 类型检查（scripts/）**」：用与 `tsconfig.base.json` 同源的严格选项跑 `tsc`（**不新增 tsconfig 文件**、复用 `@material/material` 的 typescript → **不新增依赖、不动锁文件**） | `scripts/check.mjs` | 探针实测：干净文件 **pass**、类型错误 **fail**（`error TS2322`）；`scripts/` 暂无 TS 文件时 **skip 并打印原因**（T04 落地后自动转常开）✓ |

> 🔍 **审计方复核意见**：上表 6 条自检结论**逐条独立复核，未发现夸大或与实测不符之处**（详见 §1.3 / §1.4）。
> 唯一需要补充的是：L1 的自检只验了「`.mp4` 被忽略 + `.bin` 不被忽略」两点 ——
> 本轮**另外补验了 10 条路径**（`.mov` / `.wav` / `.mp3` / 子目录 `.mp4` / `__tmp/` 任意深度 / `tmp/` / `.env` / `package.json` / 根与子目录 `.bin`），**均符合预期且无回归**（§1.3）。
---

## 1. 本轮独立复核 —— 确认没问题的部分（可复现）

### 1.1 变更范围核对：**7 个文件，0 新增，红线零触碰**

```
$ git show 52a5833 --stat
 .gitignore                                         |  10 +-
 AUDIT.md                                           | 763 +++++++++++++--------
 README.md                                          |   9 +-
 pyproject.toml                                     |   3 -
 scripts/check.mjs                                  | 118 +++-
 uv.lock                                            |   1 -
 后台工具实施计划.md                                |  35 +-
 7 files changed, 631 insertions(+), 308 deletions(-)

$ git ls-files | Measure-Object | Select-Object -ExpandProperty Count
33                                    ← 与整改前一致：**没有新增任何受版本控制的文件**
```

| 变更 | 内容 | 是否越线 | 判定 |
|---|---|---|---|
| `.gitignore` | 豁免收窄 + 2 条临时目录规则 + 注释 | ❌ 不涉及 R1 ~ R21 | ✅ 合规（§1.3 实测） |
| 根 `pyproject.toml` + `uv.lock` | 回退 `probe` extra | ❌ 同上 | ✅ 合规（锁文件一致 ✓） |
| `scripts/check.mjs` | 新增第 ⑥ 步（11 步门禁链） | ❌ 同上 | ✅ 合规（§1.4 实测） |
| `README.md` / `后台工具实施计划.md` / `AUDIT.md` | 状态指针与整改记录 | ❌ 同上 | ✅ 合规（**两处指针仍旧 → M1**） |
| **`AGENTS.md` / `实施方案.md` / `schema/material.schema.json`** | **未出现在提交文件列表里** | — | ✅ **红线与数据契约零变化** → `AGENTS.md` §11 顺序**不触发** ✓ |

### 1.2 门禁链实测：**11 步 = 7 通过 / 4 跳过 / 0 失败**

```
$ node scripts/check.mjs
--- 环境准备（uv sync --all-packages --locked） ---  [通过]
--- 锁文件未漂移 ---                                [通过]
--- 生成类型 / 模型 ---                             [跳过]（生成脚本尚未实现 —— T04 落地）
--- 生成物与仓库一致 ---                             [跳过]（尚无生成物可比对 —— T04）
--- TS 类型检查（TS 包） ---                         [通过]
--- TS 类型检查（scripts/） ---                     [跳过]（scripts/ 下还没有 TypeScript 文件 —— T04 落地）
--- TS 禁 any 扫描 ---                              [通过]（扫描仓库内全部 6 个 TS / TSX 文件）
--- TS 单测 ---                                     [跳过]（当前没有任何 TS 测试文件 —— T05 升级为 fail）
--- Python 格式 ---                                 [通过]（4 files already formatted）
--- Python 静态检查 ---                              [通过]（All checks passed!）
--- Python 单测 ---                                 [通过]（1 passed）
=== 汇总：7 通过 / 4 跳过 / 0 失败 ===
```

**核对要点**：

1. **步数与编号自洽** ✓ —— `check.mjs` 头部的 ① ~ ⑪ 注释、`STEPS` 数组顺序、实际输出**三者一致**（新增的 ⑥ 插在 ⑤ 与「禁 any」之间，编号已整体后移，无重号 / 跳号）；
2. **4 个跳过项全部打印了原因** ✓（审计 H3 / H16）；归属任务已登记（③ ④ ⑥ → T04、⑧ → T05）✓（第九轮 H22）；
3. **「锁文件未漂移」仍为 pass** ✓（K4 的收益未被这次改 `uv.lock` 破坏）；
4. **禁 any 扫描范围未回退** ✓ —— 仍是全仓扫描（放探针后文件数 6 → 7，**新加的 `scripts/*.ts` 也在扫描范围内** ✓）。

### 1.3 L1 / L2 / L3 的探针实测（**12 条路径逐类验**）

在 `packages/material/fixtures/` 下造 12 个探针文件（0 字节 / 文本），跑 `git status` 与 `git check-ignore`：

```
=== git status --porcelain -uall（只有 ?? 出现的才是「会被入库」的）===
?? packages/material/fixtures/__audit_probe.bin
?? packages/material/fixtures/v1-minimal/package.json
?? packages/material/fixtures/v1-minimal/pose.bin

=== git check-ignore --no-index（只列真正被忽略的）===
packages/material/fixtures/__audit_probe.mp4
packages/material/fixtures/__audit_probe.wav
packages/material/fixtures/__audit_probe.mp3
packages/material/fixtures/v1-minimal/__audit_probe.mp4
packages/material/fixtures/__tmp/x.bin
packages/material/fixtures/__tmp/x.json
packages/material/fixtures/v1-minimal/__tmp/y.bin
packages/material/fixtures/tmp/z.bin
packages/material/fixtures/v1-minimal/.env
```

| 类别 | 路径 | 期望 | 实测 | 判定 |
|---|---|---|---|---|
| 原始视频 | `fixtures/x.mp4`、`fixtures/v1-minimal/x.mp4` | 被忽略 | **被忽略**（命中 `*.mp4`） | ✅ |
| 原始视频 | `fixtures/x.mov` | 被忽略 | **被忽略**（命中 `*.mov`） | ✅ |
| 音频 | `fixtures/x.wav`、`fixtures/x.mp3` | 被忽略 | **被忽略**（命中 `*.wav` / `*.mp3`） | ✅ |
| fixture 载荷 | `fixtures/x.bin`、`fixtures/v1-minimal/pose.bin` | **不被忽略**（可入库） | **未被忽略**（`??`） | ✅ |
| fixture 元数据 | `fixtures/v1-minimal/package.json` | 不被忽略 | **未被忽略**（`??`） | ✅ |
| 临时目录 | `fixtures/__tmp/x.bin`、`fixtures/__tmp/x.json`、`fixtures/v1-minimal/__tmp/y.bin`、`fixtures/tmp/z.bin` | 被忽略 | **全部被忽略** | ✅ |
| 密钥 | `fixtures/v1-minimal/.env` | 被忽略 | **被忽略**（命中 `.env`） | ✅ |

**「无回归」分析**（收窄豁免有没有伤到 fixture 真正需要的东西？）：

全局媒体 / 大文件忽略清单只有 7 条（`*.mp4` / `*.mov` / `*.mkv` / `*.wav` / `*.mp3` / `*.bin`）；
其中**只有 `*.bin` 是 fixture 合法需要的载荷**（`pose.bin` / `root.bin`）→ **已被反选放行** ✓；
其余 6 条恰好就是 `AGENTS.md` §5.2 / §5.6 **红线禁入**的类型 → **理应被忽略** ✓。
→ **收窄豁免没有让任何 fixture 必需的文件失去入库资格，也没有放过任何红线文件** ✓。

**L2 / L3 实测**：

```
$ git status --porcelain -uall
(空)                                       ← 无任何残渣；git add --dry-run -A 也无 fixtures 条目

$ (Get-Content -Raw -Encoding UTF8 pyproject.toml) -match 'optional-dependencies'
False                                      ← probe extra 已回退

$ git show 52a5833 -- uv.lock
 [package.metadata]
-provides-extras = ["probe"]             ← 锁文件 diff 仅此 1 行（删除）
```

### 1.4 L6 的新门禁第 ⑥ 步：**7 组探针实测**（此前从未真正执行过）

> ⚠️ **这一步在本轮之前一直是 skip**（`scripts/` 下没有 `.ts` 文件 → `files.length === 0` → skip）。
> 也就是说：**实施方写完这道门禁，它自己一次都没跑过** ——
> 这正是本项目反复吃过亏的形状（第十一轮 K1 / K2：「我写了一个扫描器」≠「我验证过这个扫描器」）。
> 本轮**把它逼出来跑了一遍**，逐条如下。

#### 探针 A —— 合法文件（含 Node 内置模块）→ 应 pass

```ts
// scripts/__audit_probe.ts
import { readFileSync } from 'node:fs';
export function readText(p: string): string { return readFileSync(p, 'utf8'); }
export const count: number = 42;
```

```
--- TS 类型检查（scripts/） ---
[通过] scripts/ 下的 TypeScript 类型检查通过（1 个文件）。
```

→ **`--types node` 生效**（`node:fs` 的类型解析得到）✓；`--ignoreConfig` 被 TS 7 接受 ✓。

#### 探针 B —— 类型错误 → 应 fail，且**门禁整体退出码为 1**

```ts
export const bad: number = 'not a number';
```

```
--- TS 类型检查（scripts/） ---
[失败] scripts/ 的 TS 类型检查未通过（见上方输出）。
../../scripts/__audit_probe.ts(1,14): error TS2322: Type 'string' is not assignable to type 'number'.
=== 汇总：7 通过 / 3 跳过 / 1 失败 ===
门禁退出码 = 1
```

→ **失败信息带出了 tsc 原始报错** ✓（K3 的教训被沿用：`result.output` 拼进 detail ✓）。

#### 探针 C / D —— 严格项是否**逐条咬得住**（与 `tsconfig.base.json` 的等价性）

| 探针 | 触发的严格项 | 期望错误码 | 实测 |
|---|---|---|---|
| C | `noImplicitReturns`（strict 蕴含） | TS2366 | ✅ `error TS2366: Function lacks ending return statement` |
| C | `noUncheckedIndexedAccess` | TS2322（`number` 或 `undefined`） | ✅ `error TS2322: Type 'number \| undefined' is not assignable to type 'number'` |
| C | `noUnusedLocals` | TS6133 | ✅ `error TS6133: 'unusedLocal' is declared but its value is never read` |
| C | `exactOptionalPropertyTypes` | TS2375 | ✅ `error TS2375: ... with 'exactOptionalPropertyTypes: true'` |
| D | `verbatimModuleSyntax` | TS1484 | ✅ `error TS1484: 'ProbeType' is a type and must be imported using a type-only import` |
| D | `noUnusedParameters` | TS6133 | ✅ `error TS6133: 'unused' is declared but its value is never read` |
| D | `noFallthroughCasesInSwitch` | TS7029 | ✅ `error TS7029: Fallthrough case in switch` |

→ **7 个严格项逐条生效** ✓（`--strict` 蕴含的 `noImplicitAny` / `noImplicitReturns` 均被覆盖）。

#### 探针 E —— 验证代码注释里的技术断言（「TS 7 报 TS5112」）

把 `--ignoreConfig` 去掉，直接跑同一条命令：

```
error TS5112: tsconfig.json is present but will not be loaded if files are specified on commandline.
               Use '--ignoreConfig' to skip this error.
Error: ERR_PNPM_RECURSIVE_EXEC_FIRST_FAIL
exit=1
```

→ **注释里的断言实测为真** ✓，且**错误信息本身就推荐 `--ignoreConfig`** ——
这不是「又一次被证伪的注释保证」（对照第十一轮 K2）✓。

#### 探针 F —— `scripts/` 的模块解析范围（→ **M4**）

```ts
import { Vector3 } from 'three';   // three 只装在 packages/material，根 package.json 无依赖
```

```
error TS2307: Cannot find module 'three' or its corresponding type declarations.
```

#### 探针 G —— `enum` 的三重行为（→ **M6**）

```ts
export enum Kind { A = 1, B }
```

| 场景 | 实测 |
|---|---|
| (a) 门禁第 ⑥ 步（类型检查） | ✅ **放行**（`enum` 是合法 TS，不是类型错误）→ 汇总 **8 通过 / 3 跳过 / 0 失败** |
| (b) `node scripts/__audit_probe.ts` | ❌ **当场崩溃**（exit 1，`triggerUncaughtException`）—— Node 的类型剥离拒绝 `enum` ✓ 与 `check.mjs` 第 ③ 步注释一致 |
| (c) `tsc --erasableSyntaxOnly` | `error TS1294: This syntax is not allowed when 'erasableSyntaxOnly' is enabled.` → **该选项在 TS 7 里可用** ✓ |

#### 探针 E' —— `.tsx` 落在 `scripts/` 下（→ **M5**）

```
error TS17004: Cannot use JSX unless the '--jsx' flag is provided.
error TS7026: JSX element implicitly has type 'any' because no interface 'JSX.IntrinsicElements' exists.
```

→ `collectTsFiles` 会收 `.tsx`，但选项集里**没有 `--jsx`** → 响亮失败（不是假绿）✓。

### 1.5 探针实验：清理后**仓库已完全复原**

本轮共造过：12 个 fixture 探针文件（`.mp4` / `.mov` / `.wav` / `.mp3` / `.bin` / `package.json` / `.env` /
`__tmp/` × 3 / `tmp/`）、7 个 `scripts/` 探针文件（A / B / C / D / E' / F / G）、2 个 `scripts/` 临时子目录。
**全部已删除**；清理后实测：

```
$ git status --porcelain -uall
(空)

$ git diff --exit-code HEAD --stat ; echo exit=$LASTEXITCODE
exit=0                                ← 无任何已跟踪文件被改动

$ Get-ChildItem scripts | ForEach-Object { $_.Name }
check.mjs                             ← scripts/ 下只剩 check.mjs
```

### 1.6 对实施方 §0.5 自检结论的逐条复核

| 实施方自检结论 | 审计方复核 | 判定 |
|---|---|---|
| L1：「`x.mp4` 命中 `.gitignore:25:*.mp4`（不再是反选）」 | 实测命中 `*.mp4` ✓ | ✅ **属实** |
| L1：「同目录的 `.bin` 仍不被忽略（`git status` 显示为 `??`）」 | 实测 `?? packages/material/fixtures/__audit_probe.bin` ✓ | ✅ **属实** |
| L2：「`git status` 无任何 fixtures 残渣」 | 实测为空 ✓ | ✅ **属实** |
| L3：「`uv lock --check` 通过；锁文件 diff 仅 1 行」 | 实测通过 ✓；diff 仅删 `provides-extras` ✓ | ✅ **属实** |
| L4：「判定原文未改」 | 实测 L1 ~ L6 的**结论列原文保留**，只动状态列 ✓ | ✅ **属实** |
| L5：「指针与本文件一致」 | 第 36 行 ✓（但同表另两处旧 → **M1**） | ✅ **属实**（但**不完整**） |
| L6：「干净文件 pass、类型错误 fail（`error TS2322`）」 | 实测一致 ✓ | ✅ **属实** |

> 📌 **值得留档**：这是**第一次**实施方的整改自检**逐条经得起独立复核**（前几轮的整改记录里出现过「落点写了但其实没做」的形状）。
> **「自检表 → 审计复核」这条双轨，开始真的跑通了。**
---

## 2. 本轮新发现（逐条）

### M1 〔P3〕`README.md` **同一张表里**另有两处指针过期 —— 实施方这次动的就是这张表

**位置**：`README.md` 第 5 行 / 第 37 行

```
 5: > **同步状态（2026-12-10）**：……          ← 段落内容已含第十二轮（2026-12-15），日期没改
...
36: | [AUDIT.md](./AUDIT.md) | 审计报告（最新：**第十二轮** · …） |   ← 本轮已改 ✓
37: | [后台工具实施计划.md](./后台工具实施计划.md) | 工具端实施步骤（…，并已按**第七 ~ 十轮**审计收尾；…） |  ← 仍停在第十轮
```

**为什么值得提**：

1. **第 36 行与第 37 行在同一个 Markdown 表格里** —— 实施方这次**恰好在动第 36 行**，却漏掉了紧挨着的第 37 行；
   「改了一半的表」比「整表没改」更容易骗过人（一眼扫过去只看到「指针已是第十二轮」）。
2. 第 37 行的「第七 ~ 十轮」**在整改前就已经旧了**（第十一轮那次也没改）→ **这是第二次在同一行漏改**；
   而该文件本身已经写到了第十二轮（头部 + 「✅ 第十二轮整改记录」表）→ **文档自相矛盾**。
3. 第 5 行的日期是「**同步状态**」这一整段的抬头 —— 段落里已经写了 2026-12-15 的内容，抬头却写 2026-12-10。

**形状**：与 **H20**（「指针修好了，被指端没修」）、**J6**、**L5** 同族 ——
本项目已第四次在这个形状上栽跟头（第九轮 H25 立的分工线：**审计动作造成的指针过期由审计方修，实施动作造成的由实施方修**）。

**建议**（3 行以内）：

```
第 5 行： > **同步状态（2026-12-15）**：
第 37 行：… 并已按**第七 ~ 十二轮**审计收尾；…
```

---

### M2 〔P3〕门禁的「**跳过原因**」文案里写死了**阶段假设**，阶段推进后会变成误导性文案

**位置**：`scripts/check.mjs` 第 ③ 步与第 ⑥ 步的 `skip` 文案

```
第 ③ 步：…—— 实施计划 T04 落地；**schema 定稿前**没有生成物可比对。
第 ⑥ 步：…（scripts/generate-types.ts 尚未实现 —— 实施计划 T04 落地）—— 本步暂不生效；T04 落地后自动转为常开。
```

**为什么值得提**：

1. **第 ③ 步的那半句会在 T03 之后失真** —— 实施顺序是 T02 → **T03（schema 定稿）** → T04（生成脚本），
   所以「**schema 定稿前**没有生成物可比对」这个**理由**在 T03 落地后就站不住了（schema 已定稿，
   而脚本还没写 —— 此时 skip 的真实理由变成了「T04 还没做」）。结论（skip）仍然对，**理由已经错了**。
2. **这两句是门禁输出里唯一每跑一次就会被读到的地方** —— 文案过期 = **天天读错信息**。
3. **形状**：与 H20 / H25 / J6 / L5 同族（**状态类表述会过期**），只不过这次过期的是**机器输出的文案**而不是文档。

**建议**：skip 文案只写「**条件 + 事实**」，不写「等哪个任务落地」——

```
第 ③ 步：'生成脚本尚未实现（scripts/generate-types.ts、scripts/generate-models.py）—— 本步暂不生效。'
第 ⑥ 步：'scripts/ 下还没有 TypeScript 文件 —— 本步暂不生效。'
```

> 阶段信息属于**计划文档**的职责（附录 B 已经写着 T04 该做什么），**不必在每次门禁输出里重复一遍**。

---

### M3 〔P3〕`SCRIPTS_TSC_FLAGS` 是 `tsconfig.base.json` 的**手抄副本** —— 两处会漂移（**K1 同族**）

**位置**：`scripts/check.mjs` 的 `SCRIPTS_TSC_FLAGS`（约 30 个选项）vs `tsconfig.base.json`

**当前状态**：**行为等价**（§1.4 探针 C / D 逐条实测，7 个严格项全部咬得住），
差异仅注释所述两处（`lib` 去掉 DOM、`--types node`）—— **实测无遗漏项** ✓。

**但没有任何机制保证它以后不漂移**：

- 往 `tsconfig.base.json` 加一条严格项（例如 `noPropertyAccessFromIndexSignature`、`erasableSyntaxOnly`）→
  **`scripts/` 下的代码不会被它管到**，而 `packages/*` 下的代码会被管到 → **同一仓库两套强度**；
- 这与第十一轮 **K1**（「手写的扫描 root 比 `tsconfig` 的 include **窄**」）是**完全同族**的病：
  **清单与实现对不上**，只是那次差的是**范围**，这次差的是**强度**。
- 第十一轮的教训是「新写的门禁同样要写探针」；本条是它的姊妹句：**「手抄的配置同样要有同步机制」**。

**建议**（二选一，都在 T04 之前做，成本都很低）：

1. **加一条自检断言**（约 10 行）：读 `tsconfig.base.json` 的 `compilerOptions`，
   取出全部布尔型严格项，与 `SCRIPTS_TSC_FLAGS` 里的对应项**比对集合**，**缺一个就 fail**
   —— 于是「基座加了、脚本没加」会**当场变红**，而不是等某个 TS 错误在某天以别的面目出现；
2. **接受风险，但写下来**：在附录 B T04 加一句「改 `tsconfig.base.json` 的严格项时，**必须同步改 `SCRIPTS_TSC_FLAGS`**」。

> 📌 **必须肯定的一点**：实施方**没有**为此新增 tsconfig 文件（避免了「为了绕开一个配置问题多一个文件」），
> 也**没有新增依赖**（复用 `@material/material` 的 typescript）—— 在「不新增项目文件」的约束下，
> 命令行选项是**合理取舍**；本条提的是**取舍的代价**，不是取舍本身。

---

### M4 〔P3〕T04 的 npm 依赖必须加在**根** `package.json` —— 计划文档没写这一条

**位置**：附录 B **T04**（「写 `scripts/generate-types.ts` 与 `generate-models.py`」）

**实测（探针 F）**：`scripts/` 下的文件 `import { Vector3 } from 'three'` →

```
error TS2307: Cannot find module 'three' or its corresponding type declarations.
```

**根因**：`scripts/` **不是任何 workspace 包** → 模块解析从 `scripts/` 往上找 →
只到**根** `node_modules`（而**根 `package.json` 目前零依赖**）；
装在 `packages/material` 里的依赖（`three` / `typescript` / `vitest`）**解析不到**。

**为什么值得提**：T04 要写「schema → TS 类型」的生成器，几乎必然要用一个 npm 库；
**加在 `packages/material` 里会直接 TS2307 报错**（响亮失败，不会假绿 ✓），但会白跑一轮。

**建议**（附录 B T04 加一行）：

```
T04 的 npm 依赖一律加在**根** package.json —— `scripts/` 不是包，
模块解析只到根 node_modules（装在 packages/* 里的依赖解析不到，审计 M4 实测 TS2307）。
```

> 顺带：依赖加在根 → `pnpm-lock.yaml` 会变 →「锁文件未漂移」门禁会自动兜住 ✓（第 ② 步已在跑 `uv lock --check` + `pnpm install --frozen-lockfile`）。

---

### M5 〔P3〕`scripts/` 下若出现 `.tsx`，门禁会以 **TS17004** 报错 —— 选项集与扫描范围不自洽

**位置**：`scripts/check.mjs` → `collectTsFiles(SCRIPTS_DIR)` 收 `.ts` **与** `.tsx`，
但 `SCRIPTS_TSC_FLAGS` 里**没有 `--jsx`**（也没有 `jsx` 的 `react-jsx` 之类）

**实测（探针 E'）**：

```
error TS17004: Cannot use JSX unless the '--jsx' flag is provided.
error TS7026: JSX element implicitly has type 'any' because no interface 'JSX.IntrinsicElements' exists.
```

- **方向**：这是**误报方向**（合法的 `.tsx` 被判失败）—— 与 M6 相反；
- **概率**：极低（`scripts/` 是生成器脚本，不是 UI）；
- **后果**：响亮失败，不会假绿 ✓；
- **修法**：二选一 —— 选项里加 `--jsx preserve`；或**让这一步只收 `.ts`**（`collectTsFiles` 加一个扩展名过滤）。

---

### M6 〔P3〕`enum` / `namespace` / 参数属性**过不了第 ⑥ 步** —— 与 Node 类型剥离的限制**错位**

**位置**：`scripts/check.mjs` 第 ⑥ 步 vs 第 ③ 步的注释（第 231 ~ 234 行）

第 ③ 步的注释**明写**了这条约束：

> 「`node <file>.ts` 依赖 **Node 的类型剥离（type stripping）**……
> 类型剥离**不支持** `enum` / `namespace` / 参数属性 —— 生成器里不要用这些语法」

**但第 ⑥ 步（类型检查）抓不到它们** —— 实测（探针 G）：

```ts
export enum Kind { A = 1, B }
```

```
(a) 第 ⑥ 步：✅ **放行**（汇总 8 通过 / 3 跳过 / 0 失败）—— tsc 认为 enum 是合法 TS
(b) node 直接跑：❌ 当场崩溃（exit 1）—— Node 的类型剥离拒绝它
(c) tsc --erasableSyntaxOnly：error TS1294 —— **该选项在 TS 7 里可用**
```

**边界在哪**：

- 第 ③ 步会**执行** `scripts/generate-types.ts` → 若它含 `enum`，**当场崩** ✓ → **主路径被兜住了**；
- 但**辅助脚本**（不被第 ③ 步执行、只被第 ⑥ 步检查）里的 `enum` → 第 ⑥ 步**放行** →
  **等到某天 node 去跑它时才炸**（且报错信息是 Node 的运行时异常，不是类型错误，定位成本更高）。

**建议**（一行，且**实测该选项存在**）：

```
在 SCRIPTS_TSC_FLAGS 里加 '--erasableSyntaxOnly'
```

→ 让第 ⑥ 步**精确对齐 Node 类型剥离的限制**（TS 5.8+ 专门为这个场景加的选项；TS 7 已支持，实测报 TS1294 ✓）。

---

### M7 〔P3〕「文件被删 → 门禁**静默降级**为 skip」这条路径**没有登记成任务**（**J5 同族**）

**位置**：`scripts/check.mjs` 第 ③ 步 / 第 ④ 步 / 第 ⑥ 步的 skip 分支 + 附录 B **T04 / T05**

**机制**：这三步都以「**文件存在**」为生效条件 ——
`stepGenerate` 看 `scripts/generate-types.ts` 在不在，`stepGitDiff` 看 `GENERATED_PATHS` 在不在，
`stepScriptsTypecheck` 看 `scripts/` 下有没有 `.ts`。文件**不存在 → skip**（并打印原因）。

**方向是对的**（现在是「文件还没有」→ skip，合理），但**反面没人管**：

> **T04 落地后，若有人把 `scripts/generate-types.ts` 删了 / 改名了 →
> 第 ③ 步、第 ④ 步、第 ⑥ 步会一起从「常开」退回「skip」，门禁**照样全绿**。**

**这正是第十轮 J5 的原样**：`--passWithNoTests` 让「**测试被删光**」不报错；
当时的裁决是「0 测试文件 → **skip**（并打印原因）」+「**T05 首批测试落地后，本步升级为 fail**」——
也就是说：**「skip 是临时的」这件事，必须在某个任务里被显式兑现**。

**实测缺口**：附录 B **T05** 里写的是 vitest 那一步的升级；
而 **T04** 只写了「写 `scripts/generate-types.ts` 与 `generate-models.py`，跑通并确认 CI diff 门禁生效」——
**没有任何任务负责把 ③ / ④ / ⑥ 从 skip 升级为 fail**。

**建议**（附录 B **T04** 加两行，与 T05 对 vitest 的写法保持一致）：

```
T04 落地后：把 check.mjs 的「生成类型 / 模型」「生成物与仓库一致」「TS 类型检查（scripts/）」
三步从 skip **升级为 fail**（与 T05 对 vitest 的处理一致）——
否则「生成脚本被删 / 改名」会让这三道门禁静默失效且门禁照样全绿（审计 M7，同 J5）。
```
---

## 3. 跨文件状态（实测，2026-12-15）

| 文档 / 目录 | 状态 | 残留 |
|---|---|---|
| `实施方案.md` | ✅ **v1.6**（**未动**，不在提交文件列表里） | 红线 / 数据契约零变化 ✓；头部「尚未开工」仍属实 ✓ |
| `AGENTS.md` | ✅ **未动** | R1 ~ R21 / §3 数据契约零变化 ✓；§11 顺序**不触发** ✓ |
| `后台工具实施计划.md` | ✅ **v1.6**（2026-12-15 改） | 「✅ 第十二轮整改记录」表**逐条对得上代码** ✓；§12.1 第 2 条已更新为「TS 包 + scripts/」✓；§12.3 新增「每次整改收尾 → 同步台账」条款 ✓；附录 B **T04** 已加第 ⑥ 步提示 ✓ —— 但 **T04 还缺 M4 / M7 两条**（见 §5） |
| `README.md` | ⚠️ **指针部分更新** | 第 36 行 → 第十二轮 ✓；**第 5 行日期与第 37 行仍旧** → **M1** |
| `AUDIT.md` | ✅ **本轮已重写为第十三轮** | L1 ~ L6 判定原文保留（§4.1）✓；实施方 §0.5 原文保留（§0.5）✓；本轮新增 M1 ~ M7（§2 / §4.0） |
| `schema/material.schema.json` | ❌ **仍未同步**（399 行旧草案，本轮**未动**） | §13.3-A 的 **A-1 ~ A-14** 待落地 → **T03 的活**（T02 之后） |
| **T01 代码基座** | ✅ **含第十 ~ 十三轮整改，验收通过** | 门禁链 **11 步 = 7 通过 / 4 跳过 / 0 失败** ✓；L1 ~ L6 逐条探针复现 ✓；新增第 ⑥ 步（**首次被实测执行** ✓） |
| `.gitignore` | ✅ **豁免已收窄并实测** | 只反选 `packages/material/fixtures/**/*.bin` ✓；媒体 / 音频 / 临时目录 / `.env` 均被忽略 ✓；**无回归** ✓ |
| 根 `pyproject.toml` + `uv.lock` | ✅ **`probe` 空 extra 已回退** | `uv lock --check` 通过 ✓；锁文件与清单一致 ✓ |
| `packages/material/fixtures/` | ✅ **已清空** | 3 个残渣已删；目录现为空 —— 真 fixture 从「目录不存在」开始生成（待 T07） |

**仍然待办**

| # | 事项 | 阻塞性 | 级别 |
|---|---|---|---|
| 1 | **M1**（README 两处指针） | 不阻塞；1 分钟 | P3 |
| 2 | **M2**（skip 文案去掉阶段假设） | 不阻塞 | P3 |
| 3 | **M3**（`SCRIPTS_TSC_FLAGS` 漂移机制） | 不阻塞；**T04 之前**做 | P3 |
| 4 | **M4**（T04 依赖落点写进附录 B） | 不阻塞；**写 T04 之前**看 | P3 |
| 5 | **M5**（`.tsx` 边界） | 不阻塞 | P3 |
| 6 | **M6**（加 `--erasableSyntaxOnly`） | 不阻塞；**T04 之前**做 | P3 |
| 7 | **M7**（T04 把 ③ / ④ / ⑥ 升级为 fail） | 不阻塞；**T04 落地时**做 | P3 |
| 8 | **T02**（fixture 规格 + 五道 CI 门禁） | ✅ **可以开工**（**先于 schema 定稿**） | — |
| 9 | **T03**（schema 14 条） | T02 之后 | — |
| 10 | §13.3-E（8 点编号口径**复核**） | 不阻塞开工；**发布前**做 | — |
| 11 | `tracks[].end_index`（H19 的 v2 备选） | 不阻塞；已登记在方案 §12「待定」 | — |

---

## 4. 归档：历轮结论的闭环台账

> 各轮的**状态类**表述随整改推进会过期，已就地覆盖（见文首说明）。
> 下表保留**各轮的发现与判定**，逐条给出当前状态 —— **未做失真改写**。

### 4.0 第十三轮：M1 ~ M7 —— **本轮新增，待批准**

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **M1** | `README.md` **同一张表**里另有两处指针过期：第 5 行「同步状态（2026-12-10）」的日期（段落内容已到 2026-12-15）、第 37 行「已按第七 ~ **十轮**审计收尾」（该文件已到第十二轮，且**这一行已漏改两次**） | P3 | ⏳ 待批准（实施方改） |
| **M2** | 门禁第 ③ / ⑥ 步的 **skip 文案写死了阶段假设**（「schema 定稿前…」「T04 落地后…」）→ 阶段推进后**理由失真**；而这是每次跑门禁**必读**的输出 | P3 | ⏳ 待批准 |
| **M3** | `SCRIPTS_TSC_FLAGS` 是 `tsconfig.base.json` 的**手抄副本**（当前实测**行为等价**、无遗漏），但**无同步机制** → 基座加了严格项、脚本没加 = 同仓库两套强度（**K1 同族**：清单与实现对不上） | P3 | ⏳ 待批准（**T04 之前**） |
| **M4** | `scripts/` **不是包** → npm 依赖只解析到**根** `node_modules`（根 package.json 现零依赖）；实测 `import 'three'` → **TS2307**。T04 的 schema→TS 库**必须加在根** package.json —— 计划未写 | P3 | ⏳ 待批准（写 T04 之前） |
| **M5** | `collectTsFiles` 会收 `.tsx`，但第 ⑥ 步选项**无 `--jsx`** → `scripts/` 下出现 `.tsx` 报 **TS17004**（响亮失败，误报方向，概率极低） | P3 | ⏳ 待批准 |
| **M6** | `enum` / `namespace` / 参数属性**过不了第 ⑥ 步**（tsc 视为合法 TS）→ 与第 ③ 步注释里「Node 类型剥离不支持这些语法」的约束**错位**；实测 `tsc --erasableSyntaxOnly` **可用**（TS1294） | P3 | ⏳ 待批准（**T04 之前**） |
| **M7** | 第 ③ / ④ / ⑥ 步都以「文件存在」为生效条件 → **T04 落地后若生成脚本被删 / 改名，三道门禁一起退回 skip 而门禁照样全绿**（**J5 同族**）；附录 B **T04 没有登记**「把三步升级为 fail」 | P3 | ⏳ 待批准（**T04 落地时**） |

> 值得留档：**M3 / M6 / M7 三条是同一件事的三个面** ——
> **新门禁第 ⑥ 步「写出来了」，但它与「Node 的运行约束」「基座的配置」「文件的存在性」三处**都没有接线**。
> 第十一轮的教训是「**新写的门禁同样要写探针**」；本轮把这句话**往前推了一步**：
> **光有探针还不够 —— 还要问「它守的到底是哪条约束」「它和旁边的配置是不是同一份」。**

### 4.1 第十二轮：L1 ~ L6 —— **✅ 6/6 闭环**（2026-12-15 整改，同日探针复现）

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **L1** | `.gitignore` 的 fixtures 豁免**开得太宽** → `*.mp4` / `*.mp3` / `*.wav` 在 `packages/material/fixtures/` 下**不被忽略** → §5.2 / §5.6 的红线禁入物一次 `git add -A` 即入库，且**不报错** | P2 | ✅ **闭环**（12 条路径逐类实测：媒体 / 音频 / 临时目录 / `.env` 全被忽略；`.bin` / `package.json` 仍可入库；**无回归** ✓） |
| **L2** | `packages/material/fixtures/` 下 3 个**未跟踪残渣**（含 **0 字节** `v1-minimal/pose.bin`）会被下一次提交吞进去；无任何门禁会拦 | P2 | ✅ **闭环**（已删；`git status` 空；`git add --dry-run -A` 无 fixtures 条目 ✓） |
| **L3** | 提交 `930f707` 的 `probe` 空 extra 组是**审计探针残渣**（功能无害，违反「不要为以后可能需要提前抽象」） | P3 | ✅ **闭环**（已回退；锁文件 diff 仅 1 行；`uv lock --check` 通过 ✓） |
| **L4** | `AUDIT.md` 的 K1 ~ K4 状态指针过期（实施方改了代码未更台账） | P3 | ✅ **闭环**（台账已同步；判定原文未改；「改代码→同步台账」已写进计划文档 §12.3 ✓） |
| **L5** | `README.md` 的「AUDIT.md 最新轮次」指针过期 | P3 | ✅ **闭环**（第 36 行 → 第十二轮 ✓；**但同表另两处仍旧 → M1**） |
| **L6** | `scripts/` 下的 TS **无人做类型检查**（Node 类型剥离 ≠ 类型检查） | P3 | ✅ **闭环**（第 ⑥ 步**首次被实测执行**：合法文件 pass、类型错误 fail + exit=1、7 个严格项逐条咬得住 ✓；**但选项集有两个边界 → M5 / M6**） |

> 值得留档：第十二轮整改的**质量是本项目迄今最高的一次** ——
> **不新增文件、不新增依赖、不改红线**，全部用最小改动达成；
> 实施方在计划文档里写明的「本版处置 / 落在哪」**逐条可核**（§1.6 全表复核通过）。
> 它也第一次把第十一轮 K4 的教训（「新写的门禁同样要写探针」）**真正落实到了自己身上** ——
> 尽管第 ⑥ 步**写完没跑过**（本轮补跑了 7 组探针），这条自省已经被写进制度（§12.3 的台账条款）。

### 4.2 第十一轮：K1 ~ K4 —— **✅ 4/4 闭环**（2026-12-10 整改，2026-12-15 探针复现）

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **K1** | 「禁 any」扫描范围（2 个 root）比类型检查范围（3 个 include）窄 → `fixtures/` 与 `test/` 漏扫 | P3 | ✅ **闭环**（探针复现 ✓） |
| **K2** | 手写词法器：正则字面量**误报** + 正则 / JSX 里的引号**漏报**；并**证伪**了「绝不会误报」这句注释 | P3 | ✅ **闭环**（探针 D / B / E 原样复现，3/3 符合预期 ✓） |
| **K3** | 锁文件步失败时丢掉了命令输出（与 `stepEnvSync` 不一致） | P3 | ✅ **闭环**（注入漂移实测 ✓） |
| **K4** | T01 至今**没有任何提交** → 锁文件步 / 生成物步都停在「半开」 | P3 | ✅ **闭环**（已提交；锁文件步由 skip 转 **pass** ✓） |

> 📌 **本轮追加确认**：第十二轮整改**没有回退** K1 ~ K4 ——
> 「禁 any」扫描仍是全仓（放探针后文件数 6 → 7，新加的 `scripts/*.ts` **在扫描范围内** ✓）；
> 锁文件步仍为 pass ✓。**整改没有「修一个坏一个」** ✓

### 4.3 第十轮：J1 ~ J8 —— **8/8 闭环**（2026-12-10 整改）

| # | 第十轮结论 | 级别 | 状态 |
|---|---|---|---|
| **J1** | 门禁 ② 对**未跟踪**生成物无效 → 首次生成假绿 | P2 | ✅ **闭环**（探针复现 ✓） |
| **J2** | 门禁 ④「禁 any」**零覆盖**，§12.1「已由 2~5 覆盖」是错的 | P2 | ✅ **闭环**（新增独立扫描步 + §12.1 已改写；覆盖缺口见 K1） |
| **J3** | ruff 作用范围意外覆盖 md（红线文档会被格式化器改写） | P3 | ✅ **闭环**（「9 files」→「4 files」✓） |
| **J4** | 门禁 ⑬ 共享层红线 grep **无任务落点** | P3 | ✅ **闭环**（已在附录 B **T02** 认领 ✓） |
| **J5** | `--passWithNoTests` 使「测试被删光」不报错 | P3 | ✅ **闭环**（0 测试文件 → **skip**；升级为 fail 已登记在 **T05** ✓；**同类形状见 M7**） |
| **J6** | README「当前状态」已过期 | P3 | ✅ **闭环**；**同类指针过期见 M1** |
| **J7** | uv sync 缺 `--locked`，检查过程可改写 uv.lock | P3 | ✅ **闭环**（跑完整 check 前后哈希未变 ✓） |
| **J8** | `node scripts/generate-types.ts` 有 Node 版本隐含前提 | P3 | ✅ **闭环**（`engines.node` → `>=22.18` ✓；**该前提的另一半（类型剥离语法限制）见 M6**） |

### 4.4 第九轮：H20 ~ H25 —— **6/6 闭环**（2026-12-09 执行）

> 逐条验证见第九轮 §0.2。值得留档的两点：
>
> - **H20** 与当年的 **H8** 是**同一形状**：「指针修好了，**被指端没修**」——
>   `AGENTS.md` 把版本指针改成「以其头部为准」，而 `实施方案.md` 的头部仍自称「第五轮整改版」。
>   → 教训：**凡是有「以某一端为准」的指针，两端必须同批改**；只改指针端 = 保护失效。
>   **本轮 M1 是这个形状的第四次复发**（且这次漏改的正是**同一张表的相邻两行**）。
> - **H22** 是治理逻辑的一个缺口：**变更记录里写的「落点」必须真的存在**。
>   上一版把 H19 记成「改了 §3 数据契约」，但 `AGENTS.md` §3 里**根本没有**那条约束 ——
>   它只活在 `实施方案.md` 与执行计划里 → **只读红线的人看不到它**。
>   → 教训：数据契约级约束必须**同时**落在 `AGENTS.md` 的**具体小节**（= §3.3）与方案里。
> - ⚠️ **同类证据已出现五次**：第九轮 H25 立的分工线（「审计动作造成的指针过期由审计修，实施动作造成的状态过期由实施方修」）
>   在第十轮 J6、第十一轮 —— 本轮 **M1** —— 连续被检验。**这条线依然有效，但需要靠人记** →
>   建议把「改完指针，把**同一份文档里**的其他指针一起扫一遍」写进 §12.3 收尾清单（**M1** 的直接修法）。

### 4.5 第八轮：H14 ~ H19 —— **6/6 闭环**（2026-12-09 执行）

> 逐条验证见第九轮 §0.2。补充两点：
>
> - **H19 的裁决「v1 不支持中途退场」是一个真正的收缩**：它把一个**会高估轨长、读过 .bin 末尾、且不报错**的漏洞
>   在**契约层**堵死（解析期报错），而不是靠实现者自觉。裁决理由（扩契约成本 > 收窄 v1 口径，且 v1 用不到）已写进 `AGENTS.md` §12 ✓；
> - **H8 的方案侧终于改完** → 「同一待办两个文件两个时点」的矛盾正式消除 ✓。

### 4.6 第七轮：H1 ~ H13 —— **13/13 闭环**（2026-12-08 / 2026-12-09 执行）

> 结论：**第七轮与第八轮的 19 项发现（H1~H19）至此全部闭环**，文档侧不再有未处置的审计发现。

### 4.7 第六轮：G1 ~ G6（文档级 6 项）—— **6/6 已执行**

| # | 第六轮结论 | 当前状态（2026-12-15） |
|---|---|---|
| **G1** | §13.3 的 B 表没跟上（B-15 仍是弧度域公式、B-16/B-17 缺失） | ✅ 已执行（B-15 改度域版 + B-16/B-17/B-18 已补） |
| **G2** | §4.2 残留算式（337.5/45 = 7.499999999999999） | ✅ 已执行（改成「**弧度域**才会抖；度域精确」） |
| **G3** | swapLeftRight **登记过度** | ✅ 已执行（选「不登记」）—— 数学复核其论证成立 ✓ |
| **G4** | 版本串别写死 | ✅ 已执行 —— H9 已闭环；**第九轮又暴露方案头部同类问题 → H20**；**第十轮 README 状态指针同类问题 → J6**；**本轮 M1 又一次** |
| **G5** | facingToPoints 的实现路径要唯一 | ✅ 已执行（并把 facingIndex 导出为公共 API） |
| **G6** | 行数口径只记「整改前实测值」 | ✅ 已执行（方案与红线均已改） |

### 4.8 第六轮：F1 ~ F9（复审第五轮）—— **9/9 闭环**

| # | 第六轮结论 | 当前状态（2026-12-15） |
|---|---|---|
| F1 | §4.2 的「floor 形式」没规定计算域与 normalize | ✅ 闭环 —— 度域 + floor 实算 8/8 ✓ |
| F2 | annotations.facing_overrides 没有 member_id | ✅ 闭环（方案已补；**schema 仍待落地** → A-12） |
| F3 | 不变式 ⑧ 的前提没写 | ✅ 闭环（§5.5 管线第 ⑧ 步 + §5.5.1 单测 ⑧ 两类跳过区间） |
| F4 | P95 百分位算法未定义 | ✅ 闭环（最近秩已写死 → B-16） |
| F5 | §13.2 / §13.3-C-3 写死「v1.3」 | ✅ 闭环（又旧了一次 → G4；H20；J6；**M1**） |
| F6 | §12 导出条目仍写「等一帧」 | ✅ 闭环（三处口径统一） |
| F7 | flipFacing / setFacing 非 UI 调用会静默破坏不变式 ⑧ | ✅ 闭环（core 维护登记 → B-17） |
| F8 | 执行计划失效标记「15 处」口径不一致 | ✅ 闭环（「17 处」，账目 8+7+2 自洽） |
| F9 | 单测 ② 的「head 关节」与「头顶高」措辞不统一 | ✅ 闭环（§5.5.1 术语回指） |

### 4.9 更早的轮次（第一 ~ 五轮）

发现与整改落点已分别归档在「实施方案.md」§13.1（第二轮 A/B/C）、§13.4（第三轮 L1~L8 / D 系列）、
§13.5（第四轮 E 系列）、§13.6（第五轮 F 系列），以及 `AGENTS.md` §12 变更记录 ——
**本轮未复核这些轮次的每一项**，只在本轮涉及的范围（§0.2 / §1）内做了交叉验证。
---

## 5. 建议的最小动作清单（**待批准**）

> 7 条里有 **5 条是一行级**（M1 两行、M2 两句、M5 一处、M6 一个选项），
> **3 条是 T04 之前 / 之中要处理的**（M3 / M4 / M7）。**全部不阻塞 T02。**

| 序 | 动作 | 改哪里 | 对应 | 级别 | 时机 |
|---|---|---|---|---|---|
| 1 | README 的**同表三处指针**一次改齐（第 5 行日期 → 2026-12-15；第 37 行 → 第七 ~ 十二轮） | `README.md` 第 5 / 37 行 | **M1** | P3 | 随时 |
| 2 | skip 文案去掉阶段假设，只留「条件 + 事实」 | `scripts/check.mjs` 第 ③ / ⑥ 步 | **M2** | P3 | 随时 |
| 3 | `SCRIPTS_TSC_FLAGS` 加 `--erasableSyntaxOnly`（实测该选项存在） | `scripts/check.mjs` | **M6** | P3 | **T04 之前** |
| 4 | 第 ⑥ 步只收 `.ts`（或加 `--jsx preserve`） | `scripts/check.mjs` | **M5** | P3 | 随时 |
| 5 | 加一条**自检断言**：`tsconfig.base.json` 的布尔严格项集合 ⊆ `SCRIPTS_TSC_FLAGS`（约 10 行） | `scripts/check.mjs` | **M3** | P3 | **T04 之前** |
| 6 | 附录 B **T04** 补：「npm 依赖一律加在**根** package.json（`scripts/` 不是包，解析不到子包依赖）」 | `后台工具实施计划.md` | **M4** | P3 | **写 T04 之前** |
| 7 | 附录 B **T04** 补：「T04 落地后把 ③ / ④ / ⑥ 三步从 skip **升级为 fail**」 | `后台工具实施计划.md` | **M7** | P3 | **T04 落地时** |

> 📌 **建议的顺序**：**1、2、4 随时做**（3 分钟）；**3、5、6 在写 T04 之前做**（T04 一落地，第 ⑥ 步就变成常开，
> 它的选项质量就正式生效了）；**7 在 T04 落地时做**（与 T05 对 vitest 的处理保持同一写法）。

---

## 6. 本轮**未**审计的范围（明确划界）

> 按用户指示「审计完成后及时暂停，不要擅自推进项目进度」，本轮**只审第十二轮 L1 ~ L6 的整改**（+ 对新门禁第 ⑥ 步的实测），
> 并明确以下内容**未审、未动**：

| 项 | 状态 |
|---|---|
| **T02 ~ T30**（fixture 规格、schema、core / player / tool 实现、管线、工具端、导出、发布） | ❌ **未开工**，本轮**未审、未推进** |
| `schema/material.schema.json`（§13.3-A 的 A-1 ~ A-14） | ❌ **仍未同步**（399 行旧草案），本轮**未审、未动** |
| `实施方案.md` / `AGENTS.md` 的**内容** | 本轮**未修改**；红线与数据契约**零变化** ✓ |
| **项目代码 / 源文件 / 配置** | ❌ **未改动** —— 探针文件造完即删，仓库已完全复原（§1.5 实测） |
| **M1 ~ M7 的实际执行** | ❌ **未执行** —— 只出结论与建议（§5） |
| 第一 ~ 十一轮的逐条复核 | ❌ **未复核**（仅交叉验证，见 §4.9） |
| **`README.md`** | ❌ **未修改** —— 用户指示「不要新增代码或者是项目文件」，本轮只写 `AUDIT.md`；README 的指针问题登记为 **M1** 待实施方更新 |

---

## 7. T02 开工前的检查清单（**给实施方，不阻塞开工**）

| # | 事项 | 关联 |
|---|---|---|
| 1 | **`.gitignore` 的 fixtures 豁免已收窄并实测无回归** —— T02 / T07 往 fixtures 里写文件时，**媒体 / 音频会被挡住、`.bin` 载荷能入库**，两条路都验过了 ✓ | **L1**（已闭环） |
| 2 | **fixtures 目录现在是空的** —— T02 / T07 从「目录不存在」开始生成真 fixture，不要留占位文件 | **L2**（已闭环） |
| 3 | **T02 要写的门禁 ⑬（共享层红线 grep）** 与「禁 any」扫描**是同一类工具** → **共用同一个词法器**（`stripCommentsAndStrings()`） | **K1 / K2**（已闭环，门禁 ⑬ 待 T02 落地） |
| 4 | 门禁 ⑬ 的红线词含 fetch / localStorage / Math.random / performance.now / Date.now —— **naive grep 必然在共享层的红线注释上误报**（实施方已在 T02 行写明 ✓），实现时记得用同一个剥注释逻辑 | **J4** |
| 5 | **T02 会第一次往 `packages/material/fixtures/` 里写真东西** —— 写完后跑一次 `git status --porcelain -uall` 确认：**该入库的（`.bin` / `package.json`）显示 `??`，不该入库的一个都不出现** | **L1** |
| 6 | **写 T04 之前**先看 §5 的第 3 / 5 / 6 条（`--erasableSyntaxOnly`、严格项同步断言、依赖落点）—— 第 ⑥ 步在 T04 落地那一刻**从 skip 变成常开**，它的选项质量即刻生效 | **M3 / M4 / M6** |
| 7 | **T04 落地时**别忘了把 ③ / ④ / ⑥ 三步从 skip **升级为 fail**（与 T05 对 vitest 的写法一致） | **M7** |

---

> **审计声明**：**本轮写入 `AUDIT.md`（全文重写为第十三轮）**；
> **未修改「实施方案.md」、「AGENTS.md」、「后台工具实施计划.md」、「README.md」、`.gitignore」、
> `pyproject.toml`、`uv.lock`、`scripts/check.mjs`、`schema/material.schema.json」**；
> **未新增任何代码或项目文件**；**未改动任何项目代码 / 源文件 / 配置**
> （验证用的探针文件已全部删除并复原，§1.5 有实测）；**未推进 T02 及以后的任何实施工作**。
> 本轮**未执行任何整改** —— §5 的 7 条动作**待批准**；若采纳，涉及文档的条目须按 `AGENTS.md` §11 的顺序落文档，
> 代码条目可直接改。
>
> **结论：第十二轮的 L1 ~ L6 全部闭环（6/6，逐条探针实测复现；新增的门禁第 ⑥ 步**首次被逼着跑了一遍**）；
> 本轮新发现 **0 个 P0 / 0 个 P1 / 0 个 P2、7 个 P3**，**全部不阻塞 T02**。**
>
> **审计完成即暂停，等待下一步指示。**