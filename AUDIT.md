# DanceTool 审计报告（第三十一轮 · 2026-12-26 · AD1 ~ AD8 · **T08 实施（`@material/player`）的复审**）

> ❌ **本轮结论：❌ 不通过 —— T09 暂不开工；先清 3 条阻塞项（AD1 / AD2 / AD5）**
>
> —— **T08 的主体站得住**：Transport（**纯计算 / 单一时钟路径**）、ViewState（**未设置 = `undefined`**）、
>   `resolvePresentation`（**用户 > 档位**）、`resolveFraming`（**表逐字**）、
>   **关节层级真的来自包内**（含**骨骼下标对齐**）、**`start_index > 0` 的入场可见性（本体）**、
>   **无 DOM / 无 WebGL 的环境口径**、**Overlay 协议与投影数学** —— **逐条实测达标**；
> —— **AC1 / AC5 / AC6 三条「可证伪」全部可证伪**：破坏 schema 的 `formation_event.type.enum` + `derived.properties`
>   → **恰 2 条红**；让读包路径**开始校验** `sections` → **恰 1 条红**；删掉 `.gitattributes` 两行 → **恰 1 条红**；
>   复原后 **51 例全绿**；
> —— **门禁**：主仓与**全新 CRLF clone** 都是 **19 步 = 16 通过 / 3 跳过 / 0 失败**；
>   TS 单测 **14 文件 / 261 例**（`@material/material` 13 / 254 + `tool-web` 1 / 7）= 基线；
>   **契约零变化**（schema / `AGENTS.md` diff **0 行**、两个生成物 **0 diff**、`schema_version` 仍 1、
>   运行期依赖集合仍 `{three, ajv}`、three 仍 **0.187.0**）；
> —— **本轮新发现 8 条：5 个 P2 + 3 个 P3**（AD1 ~ AD8）→ **其中 AD1 / AD2 / AD5 三条直接决定 T09 要出的画面**
>   （**照着实现就会出错、且不报错**）→ **列为 T09 的开工前置**；
> —— **实施方声明核对**：**23 条属实、2 条有条件属实、0 条不实**（见 §0.35）；
>   但**「跑完门禁后 `git status` 空」在全新 clone 上不成立**（→ **AD3**）。

📌 **本轮结论段全文见附录 F** · **判据核对表见 §0.34** · **实施方声明核对见 §0.35** · **新发现见 §2F（AD1 ~ AD8）**
· **跨文件状态见 §3F** · **落点台账见 §4.0F** · **最小动作清单见 §5F** · **未审范围见 §6F** · **T09 边界建议见 §7H**。

⚠️ **第二十五 ~ 第三十轮的头部与全部发现原文一律保留**（§0.2 ~ §0.32 / §2 / §2A ~ §2E / §3 ~ §3E / §4 ~ §4.0E /
§5 ~ §5E / §6 ~ §6E / §7 ~ §7F / 附录 A ~ 附录 E），**只更新状态类表述**。
⚠️ **本轮问题编号沿用未用字母段 `AD`**（第二十五轮 `X` / 第二十六轮 `Y` / 第二十七轮 `Z` /
第二十八轮 `AA` / 第二十九轮 `AB` / 第三十轮 `AC`；**全仓扫描确认 `AD1 ~ AD8` 未被占用** ——
`git grep -nE '\bAD[0-9]{1,2}\b'` 全仓命中 **0** 处）。

**审计对象**：提交 `cecd014`（2026-12-26，`feat: T08 落地 @material/player（Transport + ViewState + 场景 + 人偶剪影 + 呈现解析 + Overlay 挂载）`）
—— **30 个文件 / +3634 −25**（父提交 = `4abc672`，即第三十轮的审计报告）：
`packages/material/src/player/` **9 个新模块**（`transport` / `view-state` / `presentation` / `figure` / `scene` /
`overlay` / `player` / `errors` / `index`）+ **`packages/material/src/core/presentation.ts`**（**新**，78 行 · 调色板）；
core 侧：`model.ts`（+17 · AC2 注释）、`read.ts`（+8 · AC1）、`schema-limits.ts`（+15 · AC1）；
测试：`player-{transport,presentation,figure,player}.test.ts`（**新**，846 行）+ `line-endings.test.ts`（**新**，AC6）
+ `read-narrowing.test.ts`（+29，AC5）+ `schema-limits.test.ts`（+12，AC1）+ `test/helpers/player-package.ts`（**新**）；
另：`.gitattributes`（+8，AC6）、`packages/material/package.json`（+1 · devDep `@types/three`）、
`pnpm-lock.yaml`（+45）、`scripts/gate-baseline.json`（13 文件 / 254 例）、`实施方案.md`（+51 · **新增 §4.5.1**）、
`后台工具实施计划.md`（+134）、`README.md`、`packages/material/fixtures/README.md`、`AUDIT.md`。
**审计基准**：第三十轮 **§7F（T08 边界建议）** + `AGENTS.md` **§3.1 / §3.2 / §3.3 / §3.4 / §3.5 / §4 / §6 / §7.2 / §9 / §11**
+ `实施方案.md` **§4.5 / §4.6 / §4.7 / §4.8** + `后台工具实施计划.md` **§4.4 / §12.1 / 附录 B（T08 / T09 条目）**
+ `packages/material/fixtures/README.md` **§5.4 / §11（两条幂等判据）** + `schema/material.schema.json`（唯一真相源）+ `scripts/check.mjs`。
**审计日期**：2026-12-26
**状态**：*本轮只写入本文件* 与**因审计动作而过期的指针**（`后台工具实施计划.md` 头部一句 + 附录 B 的 T08 / T09 条目 + `README.md` 的两行）；
**未修改任何实现代码 / schema / 规格正文 / fixture 二进制 / `.gitattributes`**；探针与临时改动**已全部还原**（`git status` 干净，见 §3F）。

🔎 **本轮的一句话**：**这批代码的骨架是真的 —— 但有三处「照着实现就会出错、且不报错」的地方，
而它们恰好都在 T09 要出画的那一层**：
① **人偶形态切换只生效一半**（`figure='skeleton'` 仍然画出剪影的关节球 / 手脚小圆头 / 头）；
② **入场前的「幽灵地面投影」**（`start_index = 5` 的成员还没出场，舞台原点已经有一个淡圆盘）；
③ **`'auto'` 构图比例不随视口变化**（`setRenderSize` 之后仍是构造时的比例 → 竖屏手机上比例错、留白错）。
**本体之外**：**AC6 的修复只钉住了 TS 生成物**（生成器写 LF），**Python 生成物在 Windows 上写 CRLF**
→ **全新 clone 跑完门禁后工作树仍然脏**（`git status --porcelain` = 1 个假 M）→ 实施方那句「跑完门禁后 `git status` 空」
**只在旧工作树里成立**；以及**门禁 ⑬ 的色值扫描范围**被调色板搬家**稀释成了一条守不到任何东西的检查**
（共享层里唯一存在具体色值的地方 `core/presentation.ts` 实测 **18 处**命中，**却不在任何门禁的扫描范围内**）。

---

## 0.33 本轮结论摘要与**施工指令**（第三十一轮 · T08 实施复审）

### 0.33.1 一句话结论 + **施工指令**

> ❌ **不通过，阻塞项：AD1 / AD2 / AD5** —— **T09 暂不开工**；先落一个**整改批次**（三条 P2，全部在 T08 的装配层，
> 全部「照着实现就会出错、且不报错」），整改批次完成后 **T09 立即可以开工**（边界见 §7H）。

**为什么是「不通过」而不是「有条件通过」**：这三条 P2 **不是文档 / 措辞 / 留痕**问题，
它们**直接决定 T09 将要画出的画面**——
① 人偶形态切换只生效一半（`figure='skeleton'` 仍画出关节球 / 小圆头 / 头）；
② 未入场的成员在舞台上留下**幽灵地面投影**；
③ `'auto'` 构图比例**不随视口变化**（竖屏手机上比例错、留白错）。
若在 T09 之上直接出画，**T10 的视觉基线会把错的画面固化成「正确」**——那是本项目最贵的那类洞
（基线一旦建立，后面的镜像守门 ① / parity 全部对着错图判绿）。

**非阻塞、但同批要清**（不挡 T09 开工，但**必须在 T10 之前清完**，否则它们会污染 T10 的门禁 ①）：
**AD3**（行尾：全新 clone 跑完门禁工作树仍脏）、**AD4**（门禁 ⑬ 的色值扫描范围被稀释）、
**AD6**（插值两处真相源）、**AD7**（弱断言 / 缺反例）、**AD8**（类型与运行期版本错位）。

### 0.33.2 任务级结论

| 任务 | 结论 | 理由 | 下一棒 |
|---|---|---|---|
| **T08**（`@material/player` 第一棒） | ❌ **未达标**（主体达标，**3 条 P2** 待清） | 主体逐条实测达标（见 §0.34）；AD1 / AD2 / AD5 三条「照着实现就会出错、且不报错」 | **整改批次**（AD1 / AD2 / AD5 + AD3 / AD4 / AD6 / AD7 同批） |
| **T09**（`renderAt` 出画 + 相机 6 模式 + 深度线索多层 + 镜像语义） | 🚧 **未达标（依赖未就位）** | 依赖 T08 的装配层输出正确；T08 尚有 3 条 P2 会污染出画结果 | **整改批次完成后立即开工**（边界建议见 **§7H**） |
| **T10**（视觉基线 + 门禁 ① + 镜像守门 ①） | 🚧 **未达标（依赖未就位）** | 依赖 T09 的出画；**且**依赖 AD3（行尾判据）——否则门禁 ① 会在脏工作树上跑 | T09 之后 |

### 0.33.3 本轮**新发现的闭环状态**（上一轮的遗留 → 本轮实测）

| 上一轮结论 | 本轮实测 | 判定 |
|---|---|---|
| **AC1**（读包路径的 `formation_event.type` 与 `derived` 的判据是「内联手抄」的第二真相源） | 破坏 schema 的 `formation_event.type.enum` + `derived.properties` → **恰 2 条红**；`read.ts` 里**已无**内联手抄（只剩 `schema-limits.ts` 的镜像 + 生成物） | ✅ **真闭环** |
| **AC5**（`sections` / `point_part` / `cues` 三块「不保证」的许可型断言） | 让读包路径**开始校验** `sections` → **恰 1 条红**（"也放行"那条）；复原后绿 | ✅ **真闭环** |
| **AC6**（`.gitattributes` 只覆盖 fixture → 跑完门禁工作树不干净） | `.gitattributes` 覆盖两个生成物后，**删掉那两行 → 恰 1 条红**（属性行守住了）；**但「工作树干净」在全新 clone 上仍不成立**（Python 生成物在 Windows 上写 CRLF） | ⚠️ **主体闭环、实质未闭环** → **AD3** |

---

## 0.34 第三十一轮**判据核对表**（逐条实测 · **不采信实施方的「全部达成」**）

> 实测方法一律标注：**[自写探针]** = 本轮自造的探针（`packages/material/audit-probe/`，5 个文件 / 38 例，
> 跑完已删除）；**[变异探针]** = 故意破坏实现 → 看守门是否变红；**[破坏探针]** = 故意破坏判据源 → 看用例是否变红；
> **[门禁]** = `node scripts/check.mjs`；**[独立扫描]** = 本轮自写的扫描脚本（不复用门禁的实现）。

| # | 判据 | 实测方法 | 观察 | 判定 |
|---|---|---|---|---|
| 1 | Transport **纯计算**（同序列两次 → 逐位相同） | **[自写探针]** 两次跑 14 步调用序列，逐位 `Object.is` 比对 | 轨迹**逐位相同**（含 `time` 的浮点值） | ✅ |
| 2 | Transport **单一时钟路径** | **[独立扫描]** 剥注释扫源码 + **[自写探针]** 行为验证 | 源码无 `performance.now` / `Date.now` / `new Date` / `clock` / 定时器；`play()` 后 `time` **不变**；只有 `tick` / `advanceTo` 动时间 | ✅ |
| 3 | `duration` **单源**（`frame_count ÷ fps`） | **[自写探针]** | `transport.duration === 2 === 60/30`；core 侧 `read.ts:129` 正是 `frame_count / fps` 算出来 | ✅ |
| 4 | `frame = floor(time × fps)` 且夹到末帧 | **[自写探针]** | `0.5→15`、`0.51→15`、`2.0→59` | ✅ |
| 5 | `seek` / `step` / `setLoop` / `setRate` / `setInterpolation` 的边界 | **[自写探针]** | 越界夹取、snap 吸附、负步进、非整数步进抛 `PlayerError`、rate ≤ 0 / NaN / ∞ 抛错、循环区间非法抛错、循环 **end 开区间**回绕 —— **全部按预期** | ✅ |
| 6 | 「插值 none（定格到帧）」的语义落在 **frame 的取整**上 | **[自写探针]** | `interpolation` **完全不参与** `frame` 的计算（`none` 与 `linear` 同结果）→ 档位**只被持有、未被消费** | ⚠️ **AD6（P3）** |
| 7 | ViewState 四个可选项「未设置 = `undefined`」（不是 `false`） | **[自写探针]** | 四个字段均 `undefined` | ✅ |
| 8 | `set(patch)` 能**显式置回未设置**；不传该键 = 保持原值 | **[自写探针]** | `set({theme: undefined})` → 回到 `undefined`；`set({})` → 保持 | ✅ |
| 9 | `mirror` 的语义方向 + **镜像不换边** | **[自写探针]** | 默认 `false`；镜像前后 `colors.left/right` **逐位相同**；颜色仍由 `l_` / `r_` 前缀决定 | ✅ |
| 10 | `resolvePresentation` 逐字段「用户设置 > 档位默认」 | **[自写探针]** | 逐字段实测一致 | ✅ |
| 11 | 降级口径（只收紧 / `low` 强制关高亮） | **[自写探针]** + 落表 | `groundShadow` 关/开/开；`simplifiedFigure` 开/关/关；`omitLowConfidenceJoints` 开/开/关；`confidenceHighlight` **low 强制关**；`strokeWidthPx` 3/4/5；`figureRadiusM` 0.05/0.055/0.06 | ✅（**事实登记**：用户**可以**在 `low` 档放宽「主题 / 形态 / 背景 / 投影」四项 —— **规格 §4.5.1 明写允许**，非缺陷） |
| 12 | 玩家源码**零处**写死色值 / 线宽 | **[独立扫描]** | `player/` **0 命中** | ✅（但见 #13） |
| 13 | 门禁 ⑬ 的「硬编码色值」检查**守得住它要守的东西** | **[独立扫描]** | `player/` 0 命中；**`core/presentation.ts` 18 处命中**（共享层里唯一存在具体色值的地方）**却不在任何门禁的扫描范围内** | ❌ **AD4（P2）** |
| 14 | `colors` 随 `theme` 变；`strokeWidthPx` 是**绝对 px** | **[自写探针]** | 换主题 → 颜色整体变；线宽 3/4/5 且为整数 | ✅ |
| 15 | `resolveFraming` 构图表**逐字**对上 §4.6 | **[自写探针]** | 0.85 / 0.52 / 0.72；pad 关/开/关 —— 逐字一致 | ✅ |
| 16 | `'auto'` 的两条路径（给视口 / 不给视口） | **[自写探针]** | 390×844 → `9:16`；1280×720 → `16:9`；1000×1000 → `1:1`；不给视口 → low `9:16`、mid/high `16:9` | ✅ |
| 17 | 构图函数**只有一处实现** | **[独立扫描]** | 全仓仅 `packages/material/src/player/presentation.ts` 一处（另见 AD8 的计划内部不一致） | ✅ |
| 18 | **关节层级真的来自包内** | **[自写探针]** 把包内 `l_elbow` 的父改成 `spine` | 节点父关系**跟着变**（`jointNodes[6].parent === jointNodes[1]`），骨骼的父也跟着变 | ✅ |
| 19 | **骨骼与关节的下标对齐**（两个根 / 父在子之后会不会错位） | **[自写探针]** 造敌意骨架（`head` 为根、`hips` 的父在子之后、两个根） | 骨数组按**关节下标**对齐（`silhouetteBones[1]` 恒为 `hips` 那根），**不错位**；且读包路径对「父在子之后」**直接报错**（`HardCheckError` ①） | ✅ |
| 20 | **头是椭圆且随头旋转** | **[自写探针]** + **[变异探针]** | 三轴半径互不相等；帧 0 vs 帧 10 四元数不同；把 `setFromRotationMatrix` 去掉 → **2 条红** | ✅ |
| 21 | 姿态更新由 `t` 推导、**无累加** | **[自写探针]** | 同帧两次 → 逐位相同；跳到帧 17 再回帧 3 → **回到同一值** | ✅ |
| 22 | 左右配色（红=左 / 蓝=右，按 `l_`/`r_` 前缀），镜像不换边 | **[自写探针]** | `l_wrist` 球 = 红、`r_wrist` 球 = 蓝；镜像后不变 | ✅ |
| 23 | **`start_index > 0`：0~4 帧不显示、第 5 帧起显示** | **[自写探针]**（自造 `start_index = 5` 的 full 轨） | `present=false` + `group.visible=false`；第 5 帧 → `present=true` + `visible=true`；**可恢复**（无「永久不可见」） | ✅ |
| 24 | 同上：**入场前的地面投影** | **[自写探针]** | 成员还没入场（`present=false`），地面投影圆盘**已经可见**且停在舞台原点 | ❌ **AD2（P2）** |
| 25 | **人偶形态切换**（`silhouette` / `skeleton` / `both`） | **[自写探针]** | `figure='skeleton'`：剪影骨隐藏 ✓、细骨显示 ✓，**但关节球 / 手脚小圆头 / 头仍然可见** | ❌ **AD1（P2）** |
| 26 | `createPlayer`：**无 DOM / 无 WebGL** 也能创建 | **[自写探针]** | 创建成功；`renderAt` 可用 | ✅ |
| 27 | `getCanvas()` 的懒创建与**明确**的错误类型 | **[自写探针]**（含假 DOM） | 无 DOM → `PlayerError('no-dom')`；有 DOM 拿不到 WebGL → `PlayerError('webgl-unavailable')`；**不静默降级** | ✅ |
| 28 | `dispose()` 释放几何体 / 材质 / 事件订阅 | **[自写探针]** + 读码 | 5 个几何体 + 4 个材质 + 阴影几何被 dispose；DOM 监听被摘；`renderer.dispose()`；释放后再调用 → `PlayerError('disposed')` | ✅ |
| 29 | `renderAt` **只推进姿态层**（没偷偷做一半） | **[自写探针]** + 读码 | 相机未动、镜像未施加、深度线索未施加、**未创建 renderer** | ✅ |
| 30 | Overlay：只定协议与挂载机制、**不依赖** `@material/material/tool` | **[独立扫描]** | player 全部外部 import = `three` + `@material/material/core/model`；无 tool 依赖 | ✅ |
| 31 | `project` / `unproject` 的数学（`planeY` 语义） | **[自写探针]** | `project → unproject(planeY=0.9)` 往返误差 **< 0.02 m**；`planeY` 命中水平面正确 | ✅ |
| 32 | 红线自检（player + core **独立**扫描） | **[独立扫描]** | fetch / XHR / WebSocket / localStorage / sessionStorage / IndexedDB / Cookie / `Math.random` / `performance.now` / `Date.now` / `new Date()` / 自取时钟 / 工具端产品端判定 / 依赖 tool / 依赖带 ajv 的 core 入口 → **全部 0 命中** | ✅ |
| 33 | **AC1 可证伪** | **[破坏探针]** | 改 schema 的枚举 + `derived.properties` → **恰 2 条红**；复原 → 绿 | ✅ |
| 34 | **AC5 可证伪** | **[破坏探针]** | 读包路径开始校验 `sections` → **恰 1 条红**；复原 → 绿 | ✅ |
| 35 | **AC6 可证伪** | **[破坏探针]** | 删掉 `.gitattributes` 两行 → **恰 1 条红**；复原 → 绿 | ✅（但 #37 不通过） |
| 36 | 门禁 **19 步 = 16 / 3 / 0**（主仓 **+ 全新 CRLF clone**） | **[门禁]** ×2 | 主仓：16 通过 / 3 跳过 / 0 失败；全新 clone（`core.autocrlf=true` 检出态）：**同样 16 / 3 / 0**；3 个跳过项**都打印了原因** | ✅ |
| 37 | **跑完门禁后 `git status` 空** | **[门禁]** ×2 + **[独立扫描]** | 主仓：空 ✓；**全新 clone：` M services/pipeline/src/pipeline/generated/material_models.py`**（内容判据 `git diff --exit-code` = **0** → **假 M**）；把该文件改回 LF → 立刻为空（**因果已证**） | ❌ **AD3（P2）** |
| 38 | 基线 **13 / 254 + 1 / 7** = 实测 | **[门禁]** | `@material/material` 13 文件 / 254 例、`tool-web` 1 文件 / 7 例；合计 14 文件 / 261 例 | ✅ |
| 39 | **恒真断言**排查（把断言改成恒真 → 测试是否仍绿） | **[变异探针]** ×4 | 头不转 → 2 红；tick 守卫去掉 → 1 红；高亮忽略档位 → 1 红；**`pause()` 的幂等守卫去掉 → 17 条仍全绿** | ⚠️ **AD7（P3）** |
| 40 | 契约与 §11：schema / `AGENTS.md` **0 行 diff**、生成物未手改、`schema_version` 未递增、R1~R21 未动 | **[独立扫描]** | `git diff 4abc672..cecd014 -- schema/material.schema.json AGENTS.md` = **0 行**；两个生成物 **0 diff**；schema 未动 → 版本仍 1 | ✅ |
| 41 | 依赖集合：只加 **devDependency** | **[独立扫描]** | `package.json` 只 + `@types/three@^0.188.0`（dev）；锁文件里 **three 仍 0.187.0**；运行期集合仍 `{three, ajv}`（+ `ajv-formats`） | ✅（类型与运行期**版本错位** → 记 **AD8（P3）**） |

---

## 0.35 实施方声明 vs 本轮实测（**逐条核对 · 真达标 / 过度声称**）

| # | 实施方声明 | 本轮实测 | 判定 |
|---|---|---|---|
| 1 | player 9 个模块（transport / view-state / presentation / figure / scene / overlay / player / errors / index） | 全部存在，行为逐条实测（见 §0.34） | ✅ **属实** |
| 2 | 调色板与线宽住在 `core/presentation.ts` | 属实；**但**它把门禁 ⑬ 的扫描范围**稀释**了（#13 / **AD4**） | ⚠️ **有条件属实** |
| 3 | Transport **纯计算**：同序列两次 → 逐位相同 | 自写探针复现（14 步逐位） | ✅ **属实** |
| 4 | 单测直接扫源码（剥注释）断言无 `performance.now` / `Date.now` / `Math.random` | 属实（`player-transport.test.ts` 末尾两条）；本轮独立扫描再加 `new Date` / `clock` / 定时器 → 也 0 命中 | ✅ **属实** |
| 5 | `resolvePresentation`：用户显式设置 > 档位默认 | 逐字段实测一致 | ✅ **属实** |
| 6 | 降级只能收紧、不能放宽（唯一例外：`low` 强制关高亮） | 档位侧逐字段属实；**但**「用户可在 low 档放宽主题 / 形态 / 背景 / 投影」是**规格 §4.5.1 明写允许**的 → 声明与规格一致，非缺陷 | ✅ **属实**（事实已登记） |
| 7 | `strokeWidthPx` 为绝对 px（3 / 4 / 5） | 实测 3 / 4 / 5，整数 | ✅ **属实** |
| 8 | 深度线索**四层**（painter / stroke_width / brightness / back_dim） | `depthCues` 四层、**三档一致**；**只声明未施加**（T09 的活） | ✅ **属实** |
| 9 | `colors` 来自 `THEME_COLORS[theme]`（**不在 player 写死**） | 属实；换主题 → 颜色变 | ✅ **属实** |
| 10 | `resolveFraming`：表**逐字**对上 §4.6 | 0.85 / 0.52 / 0.72 + pad 关/开/关，逐字一致 | ✅ **属实** |
| 11 | `'auto'` → 最接近的一种 / 没给 → 档位默认 | 两条路径实测一致 | ✅ **属实** |
| 12 | 门禁 ⑭：player 全部外部 import = `core/model` + `three`；无 core / validate / ajv / schema JSON / tool | 独立扫描逐文件核对：完全属实 | ✅ **属实** |
| 13 | player 源码**零处** `.pkg` / `as V1` | 独立扫描：player 0 命中（只有 `core/parser.ts` 有，那是**导入路径**，合法） | ✅ **属实** |
| 14 | AC1 / AC5 / AC6 **各自可证伪** | 三个**破坏探针**全部按预期变红（2 / 1 / 1） | ✅ **属实** |
| 15 | 门禁 19 步 = 16 / 3 / 0；**CRLF 全新 clone 同样 16 / 3 / 0** | 主仓与全新 clone 均实测 16 / 3 / 0 | ✅ **属实** |
| 16 | **跑完门禁后 `git status` 空** | 主仓 ✅；**全新 clone ❌**（Python 生成物 → 1 个假 M） | ❌ **不成立** → **AD3** |
| 17 | 基线 `@material/material` 8 → 13 文件、183 → 254 用例；单测合计 14 文件 / 261 例 | 实测完全一致 | ✅ **属实** |
| 18 | **数据契约零变化**（schema 未动、生成物未手改、`schema_version` = 1） | schema / AGENTS.md **0 行 diff**；生成物 **0 diff** | ✅ **属实** |
| 19 | 运行期依赖集合仍 `{three, ajv}`（只加 devDep `@types/three`） | 属实（three 仍 0.187.0） | ✅ **属实** |
| 20 | T09 接缝：`renderAt` 只推进姿态层；相机 6 模式只登记档位；深度线索四层只声明；`mirror` 只作数据传递 | **逐条实测属实**；**但**该清单**漏了三条会污染出画的东西**（AD1 / AD2 / AD5） | ⚠️ **有条件属实** |
| 21 | 附录 B 的 T09 条目登记了「T08 留下的接缝与待办」 | 已登记 6 条；**漏 AD1 / AD2 / AD5**（见 §7H 的补充清单） | ⚠️ **有条件属实** |
| 22 | 「关节层级完全来自包内 `skeleton.joint_parents`」 | 属实（且**骨骼下标不错位**——这一点比声明更强） | ✅ **属实**（且优于声明） |
| 23 | 「头是椭圆且随头旋转」 | 属实（变异探针：去掉朝向更新 → 2 条红） | ✅ **属实** |
| 24 | 「关节世界坐标 = 轨道坐标」「同帧更新两次逐位相同」 | 属实 | ✅ **属实** |
| 25 | 「地面投影跟随走位」 | **跟随**属实；**但**「未入场成员也会画投影」**未登记**（→ AD2） | ⚠️ **有条件属实** |

> **结论**：**0 条不实**（声明与事实相反）；**3 条有条件属实**（#2 / #16 / #20 / #21 中的边界未登记部分）——
> 其中 **#16** 是**可复现的事实性偏差**（「跑完门禁后工作树干净」在全新 clone 上不成立）。

---

## 2F 第三十一轮新发现（逐条 · **AD1 ~ AD8** · 2026-12-26）

### AD1 〔P2〕人偶形态切换**只生效一半**：`figure='skeleton'` 仍然画出剪影的**关节球 / 手脚小圆头 / 头**

**触发条件**：宿主把 `ViewState.figure` 设为 `'skeleton'`（或 `'both'`）→ 任何一次 `renderAt` / `update()` 之后。

**观察（实测 · 自写探针）**：

```
FORM_SKELETON {"silhouetteBoneVisible":false,"skeletonBoneVisible":true,
               "jointBallVisible":true,"endCapVisible":true,"headVisible":true}
```

**病根**（`packages/material/src/player/figure.ts` 的 `update()`）：
`scene.ts` 的 `applyForm()` 正确地按形态设了可见性（剪影骨关、细骨开、关节球按形态、头按形态），
**但每帧的 `figure.update()` 又把三处可见性无条件覆写回去**：

- `ball.visible = !omitted;`（**没有与 `presentation.figure` 合取**）
- `cap.visible = !presentation.simplifiedFigure && !omitted;`（同样没有）
- `head.visible = !(presentation.omitLowConfidenceJoints && headConfidence < threshold);`（同样没有）

→ **形态切换只在「骨骼」上生效；关节球 / 小圆头 / 头**每一帧都被拉回来 → `'skeleton'` 形态实际渲染出
「**细骨架 + 关节球 + 手脚圆头 + 椭圆头**」的混合体。

**影响（照着这样写会产出什么错误数据 / 错误画面）**：
产品端若提供「纯骨架 / 极简剪影」切换，用户看到的不是两种形态，而是「剪影与骨架叠在一起」；
`'skeleton'` 本该是**省绘制**的降级形态（低端机），实际比 `'both'` 还多画一倍几何 → **移动端省不到性能**；
**且不报错**（没有一条断言守它 → 实施方的 13 条 figure 用例里**没有一条**覆盖形态切换）。

**证据**：
- 探针输出 `FORM_SKELETON`（见上）；断言 `expect(ball?.visible).toBe(false)` → **失败**（实测红）。
- `packages/material/src/player/figure.ts`：`update()` 内三处 `visible` 赋值（**没有形态合取**）；
  `packages/material/src/player/scene.ts`：`applyForm()` 正确设置了它们（**被每帧覆写**）。
- `packages/material/test/player-figure.test.ts`：**无**形态切换用例（只测了「少关节绘制」「简化人偶」两项**档位**降级）。

**落点**：
1. `packages/material/src/player/figure.ts` 的 `update()`：三处 `visible` 必须与 `presentation.figure` **合取**
   （例如关节球只在 `figure === 'silhouette' || figure === 'both'` 时可见）；
2. `packages/material/test/player-figure.test.ts`：**补一条反例**（`figure='skeleton'` → 关节球 / 小圆头 / 头 **均不可见**）；
3. `后台工具实施计划.md` 附录 B 的 **T09 条目**：把「形态切换只生效一半」写进「T08 留下的接缝」（现在**没写**）。

---

### AD2 〔P2〕**未入场的成员**在舞台上留下**幽灵地面投影**（`start_index > 0` 的成员还没出场，地面已经有圆盘）

**触发条件**：某个成员的 full 轨 `start_index > 0`（**schema 允许**，读包路径也允许）→ 宿主在
`[0, start_index)` 这些帧上渲染。

**观察（实测 · 自写探针）**：

```
SHADOW_BEFORE {"visible":true,"x":0,"z":0,"present":false}
SHADOW_AFTER  {"visible":true,"x":0.05,"z":0.5,"present":true}
```

**病根**（`packages/material/src/player/scene.ts`）：
地面投影圆盘是**独立于 `figure.group`** 的对象（挂在 `root` 下），它的可见性只由
`applyForm()` 的 `disc.visible = next.groundShadow` 决定，**从不与该成员的 `present` 合取**；
而它的位置**只在成员入场后才被更新**（`figure.update()` 在 `!inTrack` 时提前 `return`）→ 于是
**入场前**它既**可见**又停在**舞台原点 (0, 0)**。

**影响**：多成员素材里，一个「后入场」的成员在**出场前**就带着一个淡圆盘站在舞台中心 →
**地面上多一个不存在的成员**；出场后圆盘又「跳」到成员脚下 → **视觉上凭空多出 / 消失一个人**。
**且不报错**：没有任何断言覆盖「成员未入场」这一状态（见 **AD7**）。

**证据**：探针输出 `SHADOW_BEFORE`（`visible:true` 且 `present:false`）；
`packages/material/src/player/scene.ts` 的 `update()`（圆盘位置与可见性都没有 `figure.present` 的合取）；
`packages/material/src/player/figure.ts` 的 `update()`（`if (!inTrack) return;` → 位置不更新）。

**落点**：
1. `packages/material/src/player/scene.ts` 的 `update()`：`disc.visible = presentation.groundShadow && figure.present;`
   （或把圆盘移进 `figure.group`，随组一起隐藏）；
2. `packages/material/test/player-figure.test.ts`：**补一条反例**（`start_index = 5` → 第 0 帧**投影也不可见**）。

---

### AD3 〔P2〕**AC6 的修复只钉住了 TS 生成物** → **全新 clone 跑完门禁，工作树仍然脏**（Python 生成物在 Windows 上写 CRLF）

**触发条件**：Windows（`core.autocrlf=true`）+ **全新检出** → 跑 `node scripts/check.mjs`（门禁的「生成类型 / 模型」步会
**重新生成** `services/pipeline/src/pipeline/generated/material_models.py`）。

**观察（实测 · 全新 clone）**：

```
CLONE_CRLF_generated_ts=0                 ← TS 生成物：LF ✓（生成器写 LF）
--- gate ---  汇总：16 通过 / 3 跳过 / 0 失败
--- git status in clone ---
 M services/pipeline/src/pipeline/generated/material_models.py     ← ★ 脏
git diff --exit-code --quiet → 0                                     ← 内容一致（假 M）
git ls-files --eol → i/lf  w/crlf  attr/text eol=lf
```

**因果已证**：把该文件改回 **LF** → `git status --porcelain` **立刻为空**（本轮在 clone 里实测）。

**病根**：`.gitattributes`（本批新增）把**两个**生成物都钉成 `text eol=lf`，但**两个生成器的行尾口径不同**：
- `scripts/generate-types.ts` 写 **LF** → 与属性一致 ✓；
- `scripts/generate-models.py`（底层是 `datamodel-codegen`）在 Windows 上用 Python 的**默认换行翻译**写 **CRLF**
  → **与属性矛盾** → git 判定「工作树文件不是它要求的形态」→ 报**假 M**（内容判据 `git diff --exit-code` 仍为 0）。

**影响**：**每个新克隆仓库 / 每台新机器**在跑完一次门禁后，工作树都不干净；
`packages/material/fixtures/README.md` **§11 的两条幂等判据**里的**状态判据**（"同一命令跑完后 `git status --porcelain` **为空**"）
**在全新检出上不成立** → 实施方本轮声明的「**跑完门禁后 `git status` 空**」**只在旧工作树里成立**
（旧工作树里 git 的 stat 缓存已经「认识」这个 CRLF 文件 → 报 clean；**一刷新索引 / 一换机器就现形**）。
团队的本能反应会是「再生成一次并提交」或「跳过这一步」——**这正是 AB1 当初要治的病**。

**同时**：`packages/material/test/line-endings.test.ts` 的「Python 生成物：**归一化后没有混排行尾**」这条断言
**接受** CRLF（只要不混行就放过）→ **测试与属性互相打架**：测试守不住它声称守住的那条属性。

**证据**：见上（clone 实测 + 改回 LF 的因果实验）；`.gitattributes`（本批新增的 `text eol=lf` 两行）；
`scripts/generate-models.py`（`datamodel_code_generator` 子进程 → 默认换行翻译）；
`packages/material/test/line-endings.test.ts`（那条接受 CRLF 的断言）。

**落点（三选一，必须写死）**：
1. **让 Python 生成器写 LF**（与 TS 生成器同口径）—— 推荐：生成器输出 LF、属性要求 LF、检出态 LF，三处一致；
2. 或**撤回**该文件上的 `text eol=lf`，改成「允许 CRLF」并把**状态判据**改成「内容判据 + 不出现 *新的* 改动」；
3. 或把**状态判据**改成 `git status --porcelain` **过滤掉该文件**（**不推荐** —— 又是一条「例外清单」）。
另外 `packages/material/test/line-endings.test.ts` 必须补一条**与属性对齐**的断言
（生成器产出**逐字**等于 `text eol=lf` 的检出态），否则测试与属性会继续互相打架。

---

### AD4 〔P2〕门禁 ⑬ 的「硬编码色值」检查被**调色板搬家稀释成一条守不到任何东西的检查**

**触发条件**：任何人在 `core/`（或 player 以外）里新增一个**具体色值常量**，并让 player 直接 import 它。

**观察（实测 · 独立扫描，复用门禁 ⑬ 的四条规则）**：

```
COLOR_SCAN player=[]  core=[{"file":"presentation.ts","n":18}]
```

**病根**：门禁 ⑬ 的色值规则**只对 `file.includes('/player/')` 的文件生效**
（`scripts/check.mjs` 的 `isPlayer` 判定）→ 本批把调色板**搬进 `core/presentation.ts`** 之后，
**共享层里唯一存在具体色值的地方**（18 处十六进制色值）**落在了扫描范围之外** →
**「颜色必须来自 `resolvePresentation`」（R8 / `AGENTS.md` §4）这条红线，其唯一的数据源不再被任何门禁守着**。
同时门禁 ⑭ ② 只管**import 边界**（player 只准 import `core/model`）→ **从 core 导出一个色值常量是完全合规的**，
**两道门禁都会绿**。

**影响（照着这样写会产出什么错误数据）**：
明天有人在 `core/presentation.ts` 里加一行 `export const ACCENT = '#ff00ff';`，
player 里 `new THREE.MeshBasicMaterial({ color: ACCENT })` → **门禁 ⑬ 绿（player 无色值字面量）、
门禁 ⑭ 绿（import 的是 `core/model`）** → 但这个颜色**既不来自 `resolvePresentation`，也不在任何主题调色板里**
→ **红线被无声地绕开，且没有任何门禁会红**。
（**注**：这不是说「色值住在 core」这个决定本身错了 —— 颜色**仍然**只从 `resolvePresentation` 出去，
R8 的「包内不存渲染参数」也没被破坏；**错的是守门的位置**：守门被挪到了扫不到数据源的地方。）

**证据**：`scripts/check.mjs`（`const isPlayer = file.includes('/player/');` → 色值规则只在 `if (isPlayer)` 里跑）；
本轮独立扫描：`player/` 0 命中 / `core/presentation.ts` **18** 命中；
`packages/material/src/core/presentation.ts`（唯一色值所在地，**不在**任何门禁的扫描范围内）。

**落点（三选一）**：
1. **门禁 ⑬ 的色值扫描范围改为「共享层全量」**（core + player），对**已知的主题定义文件**给**显式豁免**
   （豁免清单必须**登记在门禁登记表里**，不得是隐式路径判定）—— 推荐；
2. 或**把调色板搬回 `player/`** 并给门禁 ⑬ 加「**唯一允许含色值的文件**」白名单（同样是登记制）；
3. 或**新增一道子判据**：`core/` 里除调色板文件外**禁止**出现色值字面量（同样是登记制）。
**同时**：`实施方案.md` §4.5.1 里那句「调色板住在 `core/presentation.ts`（不在 player）：门禁 ⑬ 的扫描只覆盖 `player/`」
**必须改写** —— 它把「门禁扫不到」写成了**理由**，等于**把红线检查的稀释合法化**了。

---

### AD5 〔P2〕`'auto'` 构图比例**不随视口变化** → 竖屏手机上比例错、留白错，且**不报错**

**触发条件**：宿主在竖屏设备（或任意与档位默认比例不同的视口）上 `setRenderSize(w, h)` →
T09 读 `player.getFraming()` 决定出画比例。

**观察（实测 · 自写探针）**：

```
FRAMING_INIT        {"framing":{"aspect":"16:9","figureHeightRatio":0.85,"portraitPad":false},"mode":"full"}
FRAMING_AFTER_RESIZE{"framing":{"aspect":"16:9","figureHeightRatio":0.85,"portraitPad":false},"mode":"full"}   ← 视口已变成 390×844
FRAMING_AFTER_SETVIEW{"framing":{"aspect":"9:16","figureHeightRatio":0.52,"portraitPad":true},"mode":"portrait_pad"} ← 只有碰过 setView 才重算
```

**病根**（`packages/material/src/player/player.ts`）：
- 构造时：`framing = resolveFraming(view.aspect, tier)` —— **不带视口** → 走「档位默认」分支；
- `setRenderSize()` **只改 `renderWidth/renderHeight` 与相机 aspect**，**不重新解析 framing**；
- 只有 `setView()` 会重算，**而且它用的是「内部默认视口 1280×720」或上一次的 renderWidth/Height**。

→ **同一个 Player 的构图取决于「有没有碰过 `setView`」**；竖屏手机上比例仍是 `16:9`（人偶撑满、上下不留白、
人被裁），而**规格 §4.6 / §4.5.1 明写**「`'auto'` 给了视口 → 取视口比例最接近的一种」。

**影响**：T09 出画时按 `getFraming()` 摆相机 → **竖屏手机上人偶被裁 / 留白反了**；
用户在手机上看不到全身与走位（**这正是 §4.6 竖屏留白要解决的问题**）→ **且不报错**（没有任何断言覆盖
「视口变了 → 构图要跟着变」）。

**证据**：探针输出（见上）；`packages/material/src/player/player.ts`（`setRenderSize` 不重算 framing；
构造时 `resolveFraming` 不传视口）。

**落点**：
1. `packages/material/src/player/player.ts`：`setRenderSize()` 里**重新解析** `resolveFraming(view.aspect, tier, {width, height})`
   （或把 framing 改成**惰性求值**——每次 `getFraming()` 现算）；
2. 构造时若有 `container`，应**用容器尺寸**作为初始视口；
3. `packages/material/test/player-player.test.ts`：**补一条反例**（`setRenderSize(390, 844)` → `getFraming().framing.aspect === '9:16'`）。

---

### AD6 〔P3〕「插值」有**两处真相源**：`resolvePresentation().interpolation` 是**恒定的 `'none'`**，运行期档位在 `Transport.interpolation`

**触发条件**：宿主调 `transport.setInterpolation('linear')`（T09 的「帧间插值」要用它）→ 任何一处读
`resolvedPresentation.interpolation` 的代码。

**观察（实测 · 自写探针）**：`interpolation` **完全不参与** `frame` 的计算（`none` 与 `linear` 结果相同）；
`resolvePresentation()` 的 `interpolation` 字段**不读任何输入**，恒为 `'none'`。

**影响**：**两处各说各话**——`Transport.interpolation = 'linear'`，而 `ResolvedPresentation.interpolation = 'none'`；
T09 若读了后者 → **用户选的插值档位被静默忽略**（规格 §4.5.1 已登记「运行期的档位由 Transport 持有」，
但**代码里没有任何一处把两者连起来**，`resolvePresentation` 的入参里也**没有** transport）。

**证据**：探针（`none` 与 `linear` 同结果）；`packages/material/src/player/presentation.ts`
（`interpolation: 'none'` 是字面量）；`packages/material/src/player/transport.ts`（`setInterpolation` 独立持有）。

**落点**：**T09 的接缝清单**里写死「**插值只读 `transport.interpolation`**」，或**删掉** `ResolvedPresentation.interpolation`
（避免第二个真相源）；并在 §7H 的验收判据里加一条。

---

### AD7 〔P3〕**「幂等」这条用例测不出幂等** + **「成员入场可见性」没有任何反例**（测试从来没被要求存在）

**触发条件**：任何人删掉 `pause()` 里的 `if (!playing) return;` 守卫；或改坏「未入场成员」的可见性。

**观察（实测 · 变异探针 ×4）**：

| 变异 | 结果 |
|---|---|
| 头的朝向不再更新（M1） | **2 条红** ✓ 有判别力 |
| `tick` 的「未播放不推进」守卫去掉（M2a） | **1 条红** ✓ 有判别力 |
| `resolvePresentation` 忽略「low 强制关高亮」（M3） | **1 条红** ✓ 有判别力 |
| **`pause()` 的幂等守卫去掉（M2b）** | **0 条红** —— **17 条 Transport 用例仍全绿** |

「play / pause / toggle 是**幂等**的状态切换」这条用例的名字声称验了幂等，
但它的断言只验**最终状态**（`playing === false`）→ **第二次 `pause()` 多广播一次 `'pause'` 事件**没有任何断言守着。
另外：**「成员入场可见性」这条硬约束在 player 层 0 条用例**（`start_index` 的用例只在 core 层测**轨长**）
→ 正是审计 J5 / M7 同族的形状：「**测试从来没被要求存在**」。

**影响**：`pause()` 的重复事件会**多跑一遍 Overlay / 宿主的 `pause` 回调**（不报错、不崩，只是多做一遍）；
而入场可见性这条**真正的硬约束**（成员不在场却画出了影子 —— **AD2**）**正因为没有反例**才漏了过去。

**证据**：变异探针输出（M2b：`Tests 17 passed (17)`）；`packages/material/test/player-transport.test.ts`
（「幂等」用例只断言最终状态）；全仓 `start_index` 用例只在 `packages/material/test/read-narrowing.test.ts` / core 侧（测轨长）。

**落点**：
1. `packages/material/test/player-transport.test.ts`：补一条**事件计数**断言（连按两次 `pause()` → `'pause'` 事件**只广播一次**）；
2. `packages/material/test/player-figure.test.ts`：补 **AD2** 的反例（`start_index = 5` → 第 0 帧**本体与投影都不可见**）。

---

### AD8 〔P3〕`@types/three@0.188.0` 与运行期 `three@0.187.0` **版本错位** → 类型检查放行「运行期不存在的方法」

**触发条件**：开发者在 player 里调用一个**只存在于 three 0.188** 的新增 API → `tsc` 放行 → 运行期炸。

**观察（实测 · 独立扫描）**：`packages/material/package.json` 的 devDependencies = `@types/three@^0.188.0`，
而 dependencies 的 `three` 仍是 `^0.187.0`（锁文件里解析为 **0.187.0**）→ **类型与运行期错了一个版本**。

**影响**：类型检查（门禁 ⑤ 之外的「TS 类型检查」步）**放行**运行期不存在的方法 → **运行期才炸**（不报错，直到运行）。
当前 player 尚未用到 0.188 的新增 API → **今天不产生错误数据**；但这道门已经**部分失效**。

**证据**：`packages/material/package.json`（devDep `@types/three@^0.188.0` vs dep `three@^0.187.0`）；
`pnpm-lock.yaml`（`three@0.187.0` + `@types/three@0.188.0` 并存）。

**落点**：devDependency 与运行期版本**对齐**（`@types/three@^0.187.0`）；或把运行期 three 升到 0.188 并**同批**登记（属依赖变更）。

---

## 3F 第三十一轮**跨文件状态**（实测 · 探针已全部还原）

| 文件 / 位置 | 本轮动作 | 结束状态 |
|---|---|---|
| `packages/material/src/player/*`（9 个模块） | **只读**；用探针调用其公开 API | **未改**（`git diff` = 0） |
| `packages/material/src/core/presentation.ts` | **只读** + 独立扫描 | **未改** |
| `packages/material/src/core/read.ts` | **[破坏探针]** 临时注入「开始校验 `sections`」 | **已 `git checkout` 还原**（AC5 那 1 条红） |
| `schema/material.schema.json` | **[破坏探针]** 临时改枚举 + 加 `derived.thumbnail` | **已 `git checkout` 还原**（AC1 那 2 条红；备份文件已删） |
| `.gitattributes` | **[破坏探针]** 临时删掉两行 | **已 `git checkout` 还原**（AC6 那 1 条红） |
| `packages/material/src/player/transport.ts` | **[变异探针]** ×2（tick 守卫 / pause 守卫） | **已还原**（脚本内 `writeFileSync(original)`） |
| `packages/material/src/player/figure.ts` | **[变异探针]** ×1（头的朝向） | **已还原** |
| `packages/material/src/player/presentation.ts` | **[变异探针]** ×1（高亮忽略档位） | **已还原** |
| `packages/material/audit-probe/`（**本轮自写探针** 5 个文件 / 38 例） | 全部跑完 | **已删除**（`rm` → 回收站） |
| `workspace/audit-tmp/`（本轮脚本 + 备份） | 全部用完 | **已删除** |
| `D:\dancetool-audit-clone`（**全新 CRLF clone**，门禁实测用） | 门禁跑完 + 因果实验 | **工作树已 `git clean -xfd`**；**目录本身被沙箱策略拦下未能删除**（在**工作区之外**的兄弟目录，**不影响仓库**） |
| **最终工作树** | `git status --porcelain` | **空** ✅（`git diff --stat` = 空） |

**本轮探针清单（自写 · 5 个文件 / 38 例）**：

| 文件 | 例数 | 覆盖 |
|---|---|---|
| `p1-transport.test.ts` | 7 | 纯计算（两遍 14 步逐位）、源码时钟扫描、`play()` 不推进、duration / frame 单源、边界、循环回绕、插值 |
| `p2-viewstate-presentation.test.ts` | 11 | 未设置语义、置回未设置、镜像语义、降级口径表（打印）、颜色随主题、构图表、auto 两路径、**色值扫描范围** |
| `p3-figure.test.ts` | 8 | **改包 → 装配跟着变**、读包路径拒绝「父在子之后」、**敌意骨架下的下标对齐**、无累加、头椭圆 / 旋转、左右配色、**入场可见性**、地面投影 |
| `p4-player-overlay.test.ts` | 8 | 无 DOM 创建、`no-dom`、`webgl-unavailable`、`disposed`、renderAt 接缝、**framing 随视口**、project/unproject 往返、visible 语义 |
| `p5-form-shadow.test.ts` | 4 | **形态切换**、幽灵投影、材质复用（无泄漏） |

---

## 4.0F 落点台账（第三十一轮 · AD1 ~ AD8）

| 编号 | 级别 | 问题 | 落在哪 | 状态 |
|---|---|---|---|---|
| **AD1** | **P2** | 人偶形态切换只生效一半（关节球 / 小圆头 / 头每帧被覆写） | `packages/material/src/player/figure.ts`（`update()` 三处 `visible`）+ `packages/material/test/player-figure.test.ts`（补反例） | ❌ **未整改 · 阻塞 T09** |
| **AD2** | **P2** | 未入场成员留下幽灵地面投影 | `packages/material/src/player/scene.ts`（`update()`：`disc.visible && figure.present`）+ 补反例 | ❌ **未整改 · 阻塞 T09** |
| **AD3** | **P2** | AC6 未覆盖 Python 生成物 → 全新 clone 跑完门禁工作树仍脏 | `scripts/generate-models.py`（写 LF）/ `.gitattributes` / `packages/material/test/line-endings.test.ts`（与属性对齐的断言）/ `packages/material/fixtures/README.md` §11（判据口径） | ❌ **未整改 · 非阻塞 T09，阻塞 T10** |
| **AD4** | **P2** | 门禁 ⑬ 的色值扫描范围被稀释（守不到唯一的数据源） | `scripts/check.mjs`（扫描范围 + 登记制豁免）/ `实施方案.md` §4.5.1（改写那句「理由」） | ❌ **未整改 · 非阻塞 T09** |
| **AD5** | **P2** | `'auto'` 构图比例不随视口变化 | `packages/material/src/player/player.ts`（`setRenderSize` 重算 / 惰性求值）+ 补反例 | ❌ **未整改 · 阻塞 T09** |
| **AD6** | P3 | 插值两处真相源 | `packages/material/src/player/presentation.ts`（删字段或联动）+ T09 接缝清单 | ❌ **未整改** |
| **AD7** | P3 | 「幂等」用例测不出幂等；入场可见性无反例 | `packages/material/test/player-transport.test.ts`（事件计数）+ `packages/material/test/player-figure.test.ts`（AD2 反例） | ❌ **未整改** |
| **AD8** | P3 | `@types/three@0.188.0` 与运行期 `three@0.187.0` **版本错位**（TS 放行运行期不存在的方法） | `packages/material/package.json`（devDep 对齐 `^0.187.0`） | ❌ **未整改（新增登记）** |

---

## 5F 最小动作清单（第三十一轮 · 实施方照此办理）

1. **AD1** —— `figure.ts` 的 `update()`：`ball.visible` / `cap.visible` / `head.visible` **必须与 `presentation.figure` 合取**；
   补反例（`figure='skeleton'` → 三者均不可见）。
2. **AD2** —— `scene.ts` 的 `update()`：`disc.visible = presentation.groundShadow && figure.present;`；补反例。
3. **AD5** —— `player.ts`：`setRenderSize()` 重算 framing（构造时若有容器则用容器尺寸）；补反例。
4. **AD3** —— **写死一个口径**（推荐：Python 生成器写 LF）；`line-endings.test.ts` 补一条「产出逐字等于 `eol=lf` 检出态」的断言；
   `fixtures/README.md` §11 的状态判据同步。
5. **AD4** —— 门禁 ⑬ 的色值扫描改**共享层全量 + 登记制豁免**（或把调色板搬回 player + 白名单）；
   **改写 `实施方案.md` §4.5.1** 里那句「因为门禁只扫 player，所以调色板只能住 core」—— 它把**稀释**写成了**理由**。
6. **AD6 / AD7 / AD8** —— 插值单一真相源；补「pause 幂等」的事件计数断言 + 入场可见性反例；`@types/three` 对齐 `^0.187.0`。
7. **同批更新** `scripts/gate-baseline.json`（新增用例 → 基线必须同步，否则门禁的「TS 单测」步会红 —— 审计 X4 / Y3 的老规矩）。
8. **同批把 `后台工具实施计划.md` 附录 B 的 T09 条目**补上 AD1 / AD2 / AD5 三条接缝（现在**没写**）。

---

## 6F 本轮**未审范围**（明确记账，不装作审过）

1. **真实 WebGL 出画**：本轮**没有**任何真实渲染（出画属 T09；T08 刻意把装配层与渲染器解耦）→
   「装配层正确」**不等于**「画面正确」。门禁 ① 视觉回归仍是 skip。
2. **镜像守门 ①（假人偶版）**：属 **T10**，本轮**未实现、未运行**。
3. **相机 6 模式 / 深度线索四层的施加 / 镜像的施加**：属 **T09**，本轮只确认「**没有**偷偷做一半」。
4. **产品端（`web/`）**：不存在 → 门禁 ⑭ 的产品端侧、门禁 ② parity 本轮无从验证。
5. **导出链路（T27）**：未开始 → 「同一个 `resolveFraming` 被两处调用」目前只有**一处**（全仓扫描已证唯一）。
6. **流水线（T11 ~ T18）**：未开始 → 包的 `start_index > 0` 的**真实产出频率**未知（AD2 的影响面按「schema 允许」记账）。
7. **`@types/three@0.188` 与 `three@0.187` 的错位是否真的会导致运行期不存在的方法被 TS 放行**：按**静态推断**记账（AD8），**未构造实例复现**。
8. **全局审计**：按用户要求，**项目全局审计在 T08 实施审计通过之后单独做** —— 本轮**不做**。

---

## 7H **T09 的边界建议**（整改批次完成后适用）

### 7H.1 该做什么

1. **出画**：`renderAt(t)` 的**出画侧** + 「**同 (t, material) 同结果**」的**出画侧**验证（纯函数的另一半）；
2. **相机 6 模式**：`front` / `back` / `side` / `top` / `free` / `follow` 的**摆位**（`back` 必须有：背面机位 + `stage_rotation` 整帧旋转）；
3. **深度线索四层的逐层施加**：画家算法排序 / 随深度变线宽 / 明度 / 背向压暗（**四层都要真的用上**）；
4. **镜像语义的施加**：翻转的施加 + 「**8 点方位文案不随镜像改变**」；
5. **线段骨架的绝对 px 线宽**：消费 `strokeWidthPx`（3 / 4 / 5，**绝对 px**，不是视口比例）；
6. **插值**：**只读 `transport.interpolation`**（AD6）。

### 7H.2 不得做什么

1. **不得**在 player 里 import `@material/material/core` / `core/validate` / 任何 `ajv` / schema JSON / `@material/material/tool`（门禁 ⑭ 守着）；
2. **不得**自己实现读包（只用 `readMaterial`，且 `Material.pkg` 是 `ReadPackage`，**不是 `V1`**）；
3. **不得**把「包内 presentation」加回来（R8：包内不存渲染参数）；
4. **不得**把 **T10** 的活（视觉基线 / 门禁 ① / 镜像守门 ①）顺手做了 —— **那会绕过「先定门禁 → 再写渲染器」的顺序**；
5. **不得**在 T09 里**重新实现** `resolvePresentation` / `resolveFraming`（**同一份函数**必须被两处调用，R10）。

### 7H.3 验收判据（逐条可测）

| # | 判据 | 怎么测 |
|---|---|---|
| 1 | `renderAt(t)` **出画**且**纯** | 同一 `(t, material)` 两次渲染 → 截图**逐像素相同** |
| 2 | 相机 **6 模式**都真的换了机位 | 每种模式截一张 → **互不相同**；`back` 与 `front` 的**左右相反** |
| 3 | 深度线索**四层**都在 | 逐层单独关掉 → **画面必须变**（否则那一层是假的） |
| 4 | 镜像**翻转**且**颜色不换边** | 镜像后：画面左右对调，**红色仍在解剖学左手**；8 点文案**不变** |
| 5 | 线宽是**绝对 px** | 视口放大 2 倍 → 线宽**不变** |
| 6 | `'auto'` 构图**跟着视口** | `setRenderSize(390, 844)` → `getFraming().aspect === '9:16'`（**AD5 的反例**） |
| 7 | **未入场成员不画任何东西** | `start_index = 5` → 第 0 帧：**本体、投影都不可见**（**AD2 的反例**） |
| 8 | **形态切换真的换几何** | `figure='skeleton'` → 关节球 / 小圆头 / 头**都不画**（**AD1 的反例**） |
| 9 | 门禁 ⑬ / ⑭ / ⑮ / ⑲ 仍绿；基线同步更新 | `node scripts/check.mjs` → **0 失败** |

### 7H.4 「T08 留下的接缝」**逐条清单**（计划附录 B 的 T09 条目 **+ 本轮补充**）

| # | 接缝 | 来源 | 状态 |
|---|---|---|---|
| 1 | `renderAt` 的**出画** + 出画侧纯函数验证 | T08 | 待 T09 |
| 2 | 相机 **6 模式**的摆位（含 `back`） | T08 | 待 T09 |
| 3 | 深度线索**四层**的逐层施加 | T08 | 待 T09 |
| 4 | **镜像语义**的施加 + 8 点文案不随镜像改变 | T08 | 待 T09 |
| 5 | 线段骨架的**绝对 px 线宽**（消费 `strokeWidthPx`） | T08 | 待 T09 |
| 6 | 指针 / 键盘转发（**无 DOM 环境未验证**） | T08 | 待 T09 / T22 |
| 7 | **⬚ 人偶形态切换只生效一半**（关节球 / 小圆头 / 头） | **AD1（本轮补充）** | **必须先清** |
| 8 | **⬚ 未入场成员的幽灵地面投影** | **AD2（本轮补充）** | **必须先清** |
| 9 | **⬚ `'auto'` 构图不随视口变化** | **AD5（本轮补充）** | **必须先清** |
| 10 | **⬚ 插值两处真相源**（读哪一边要写死） | **AD6（本轮补充）** | 待 T09 落定口径 |
| 11 | **⬚ 门禁 ⑬ 的色值扫描范围**（调色板搬家的后果） | **AD4（本轮补充）** | 整改批次 |

---

## 附录 F：**本报告结尾 · 施工指令**（第三十一轮）

> ❌ **不通过，阻塞项：AD1 / AD2 / AD5** —— **T09 暂不开工**。
>
> **实施方的动作（一个整改批次，顺序不限）**：
> 1. **AD1**（形态切换只生效一半）—— `packages/material/src/player/figure.ts` 的 `update()`：三处 `visible` 与 `presentation.figure` 合取；补反例；
> 2. **AD2**（幽灵地面投影）—— `packages/material/src/player/scene.ts` 的 `update()`：`disc.visible = groundShadow && figure.present;`；补反例；
> 3. **AD5**（构图不随视口）—— `packages/material/src/player/player.ts`：`setRenderSize()` 重算 framing；补反例；
> 4. **同批**：**AD3**（Python 生成器写 LF / 判据对齐）、**AD4**（门禁 ⑬ 扫描范围 + 改写 `实施方案.md` §4.5.1 的那句「理由」）、
>    **AD6**（插值单一真相源）、**AD7**（补「pause 幂等」事件计数 + 入场可见性反例）、**AD8**（`@types/three` 对齐）；
> 5. **同批更新** `scripts/gate-baseline.json`（新增用例 → 基线同步，否则门禁的「TS 单测」步会红）；
> 6. **同批把** `后台工具实施计划.md` 附录 B 的 **T09 条目**补上 AD1 / AD2 / AD5 三条接缝。
>
> **整改批次完成后**：
> - **T09 ✅ 可以开工**（边界建议见 **§7H**；**接缝清单 11 条**，其中 **7 / 8 / 9** 必须已清）；
> - **T10** 仍需等 T09 的出画 + **AD3** 清完（否则门禁 ① 会在脏工作树上跑，基线会把错画面固化成「正确」）。
>
> **本轮不改任何实现代码**（探针与临时改动已全部还原，`git status` 干净）；**只写**了 `AUDIT.md`
> 与**因审计动作而过期的指针**（计划头部 + 附录 B 的 T08 / T09 条目、README 的两行）。

---

⚠️ **以下为第三十轮的头部 · 原文保留**

# DanceTool 审计报告（第三十轮 · 2026-12-26 · AC1 ~ AC7 · **整改批次（Z1 / Z2 / AA1 ~ AA5 / AB1 ~ AB6）的复审**）

> ✅ **本轮结论：✅ 通过，允许进入下一棒：T08**
>
> —— **整改批次 ✅ 通过**：第二十九轮 §7D.1 的 **9 条**（**Z1 / Z2 / AA1 / AB1 ~ AB6**）**逐条实测全部闭环**
>   （**每一条都造了探针**，其中 **4 条另造了反向探针**证明「修复真的在起作用」）；
>   实施方一并落地的 **AA2 / AA4 / AA5** 也**真闭环**；**AA3** 的**实质**闭环、留 **AC2** 一处注释矛盾（P3）。
> —— **本轮新发现 7 条，全部 P3（AC1 ~ AC7），0 个 P0 / P1 / P2** → **不阻塞 T08**（落点见 **§5E**，均**不阻塞**下一棒）。
> —— **实施方「9 条全部闭环」的声明：成立**（逐条差异核对见 **§0.32**；**0 条过度声称**、**0 条未闭环**、**2 条有 P3 残留**）。
>
> 📌 **本轮结论段全文见附录 E** · **判据核对表见 §0.31** · **实施方声明核对见 §0.32** · **新发现见 §2E（AC1 ~ AC7）**
> · **跨文件状态见 §3E** · **落点台账见 §4.0E** · **最小动作清单见 §5E** · **未审范围见 §6E** · **T08 边界建议见 §7F**。
>
> ⚠️ **第二十五 ~ 第二十九轮的头部与全部发现原文一律保留**（§0.2 ~ §0.30 / §2 / §2A / §2B / §2C / §2D / §3 ~ §3D /
> §4 ~ §4.0D / §5 ~ §5D / §6 ~ §6D / §7 ~ §7E / 附录 A / 附录 B / 附录 C / 附录 D），**只更新状态类表述**。
> ⚠️ **本轮问题编号沿用未用字母段 `AC`**（第二十五轮 `X` / 第二十六轮 `Y` / 第二十七轮 `Z` /
> 第二十八轮 `AA` / 第二十九轮 `AB`；**全仓扫描确认 `AC1 ~ AC7` 未被占用** —— `git grep -nE '\bAC[0-9]'` 全仓命中 **0** 处）。
>
> **审计对象**：提交 `0fe31d5`（2026-12-26，`fix: 整改批次（Z1 / Z2 / AA1~AA5 / AB1~AB6）—— 读包路径收窄 + 类型不再过度承诺 + 行尾钉死`）
> —— **24 个文件 / +2053 −138**（父提交 = `e2fe407` 第二十九轮审计报告）：
> 仓根 **`.gitattributes`**（**新**）、`packages/material/src/core/schema-limits.ts`（**新** 136 行）、
> `packages/material/src/core/read.ts`（+488，**新增 `narrowV1`**）、`packages/material/src/core/runtime.ts`（+86，**新增 `ReadPackage`**）、
> `packages/material/src/core/model.ts`（+56，**改成显式导出清单**）、`packages/material/src/core/facing.ts`（+65，**新增 `snapFacingToSectorCenter`**）、
> `packages/material/test/read-narrowing.test.ts`（**新** 408 行）、`packages/material/test/schema-limits.test.ts`（**新** 155 行）、
> `packages/material/test/fixtures.test.ts`（+209）、`packages/material/test/facing.test.ts`（+114）、
> `packages/material/test/helpers/base-package.ts`（+4）、`packages/material/fixtures/make-fixtures.ts`（+104，**`deriveHipHeight` + `liftPose`**）、
> 4 个 fixture 的 `fixture-meta.json`（`generator` `@1` → `@2`）、`scripts/check.mjs`（+65，**门禁 ⑭ 的 CommonJS 硬规则**）、
> `scripts/gate-baseline.json`、`实施方案.md`（+57）、`后台工具实施计划.md`（+97）、`README.md`、`packages/material/fixtures/README.md`、`AUDIT.md`。
> **审计基准**：第二十九轮 **§7D.1（9 条）+ §7D.2（12 条验收判据）** + `AGENTS.md` **§3.1 / §3.3 / §3.4 / §3.5 / §4 / §7.2 / §9 / §11**
> + `实施方案.md` **§3.2 / §4.2** + `后台工具实施计划.md` **§4.4 / §12.1** + `packages/material/fixtures/README.md` **§5.4 / §6 / §11**
> + `schema/material.schema.json`（唯一真相源）+ `scripts/check.mjs`。
> **审计日期**：2026-12-26
> **状态**：*本轮只写入本文件* 与**因审计动作而过期的指针**（`后台工具实施计划.md` 头部一句 + `README.md` 的「下一棒」一行）；
> **未修改任何实现代码 / schema / 规格正文 / fixture 二进制 / `.gitattributes`**；探针与临时改动**已全部还原**（`git status` 干净），见 §3E。
>
> 🔎 **本轮的一句话**：**这批改的是最危险的东西，而它站得住** —— 我**自己 clone 了两次**（一次带 `.gitattributes`、一次把它删掉做反向探针）：
> 带 `.gitattributes` 的全新 clone **门禁 19 步 = 16 通过 / 3 跳过 / 0 失败**、**TS 单测 8 文件 / 183 例 + 1 文件 / 7 例全绿**；
> **删掉 `.gitattributes` 后跑一次生成器 → 工作树立刻又脏成 8 个假 M**（AB1 的原始症状原样复现）→ **这条修复真的在起作用，不是「恰好绿」**；
> **Z1 的 30 个非法值我逐条灌进读包路径 → 30/30 被拒（错误类型 + 字段路径）**，**两层口径对照 52 例只有 1 处分叉**（且是**已登记**的那一处）；
> **`Material.pkg` 的类型确实不再是 `V1`**（`const x: V1 = m.pkg` → **TS2375 编译失败**）；
> **`schema-limits.ts` 的「镜像」我逐项篡改 schema 反测 → 9 种篡改里 7 种当场变红、2 种不红**（→ **AC1**）；
> **AA1 我把吸附改成恒等 → 2 条用例当场变红**；**AB2 我把 `dsin` 的折叠分支写反 → 2 条变红且其中一条直接点名病根**；
> **AB5 我从 `.bin` 逐帧复算 → 每帧最低脚恒 = 0、髋高恒 = 0.95（推导值）**，且 **5 个 `.bin` blob 与 `d9152b4` 逐字节相同**。
> **本轮的问题只有 7 条 P3**，其中最值得记的是 **AC1**（镜像的**两处**判据没被契约测试守住 → 镜像在**那两处**退化成「手抄的第二份真相源」）与 **AC6**
> （`.gitattributes` 只覆盖 fixture → **跑一次门禁后工作树仍然不干净**，与刚写死的「状态判据」自相矛盾）。

---

⚠️ **以下为第二十九轮的头部 · 原文保留**

# DanceTool 审计报告（第二十九轮 · 2026-12-26 · AB1 ~ AB6 · **T07 实施（4 个 fixture + 确定性生成器）的复审**）

> ✅ **本轮结论：✅ 通过，允许进入下一棒：整改批次（清 Z1 / Z2 / AA1 + AB1 ~ AB6）—— 整改批次通过后进入 T08**
> —— **T07 ✅ 通过**（第二十八轮 §7C.2 的**六条验收判据**逐条实测达标；**4 个 fixture 的二进制我逐字节独立复算**：不变式⑧ / 接地 / 手性 / 覆盖区间帧范围**全部成立**；**5 个变异探针全部复现**；**门禁 19 步 = 16/3/0**；**契约零变化**）；
> **T08 仍被阻塞**（**Z1 / Z2 / AA1 仍未清** —— 本提交**未碰 `packages/material/src/core` 与 `scripts/check.mjs`**，实测仍在）→ **下一棒是「整改批次」，不是 T08**；
> 本轮新发现 **1 个 P1 + 5 个 P3**（AB1 ~ AB6）；**AB1 必须在整改批次里最先清** —— 在 Windows 上**全新检出** → 项目**自己的单测就红 1 条**（「生成器的产出与仓库里已入库的产物逐字节一致」）→ 门禁的「TS 单测」步**红**。
>
> 📌 **本轮结论段全文见 §0.28** · **判据核对表见 §0.29** · **实施方声明核对见 §0.30** · **新发现见 §2D（AB1 ~ AB6）** · **跨文件状态见 §3D** · **落点台账见 §4.0D** · **最小动作清单见 §5D** · **未审范围见 §6D** · **下一棒清单见 §7D** · **本报告结尾（施工指令）见附录 D**。
>
> ⚠️ **第二十八轮的头部与全部发现原文保留**（§0.23 ~ §0.27 / §2C / §3C / §4.0C / §5C / §6C / §7C / 附录 B / 附录 C），只更新**状态类**表述。
> ⚠️ **本轮问题编号沿用未用字母段 `AB`**（第二十五轮 `X` / 第二十六轮 `Y` / 第二十七轮 `Z` / 第二十八轮 `AA`；
> **全仓扫描确认 `AB1 ~ AB6` 未被占用** —— `git grep -E AB[0-9]` 全仓命中 **0** 处）。
>
> **审计对象**：提交 `d9152b4`（2026-12-26，`feat: T07 落地 4 个 fixture（右手系）+「正对镜头的假人偶」测试数据（确定性生成器 + 首批 fixture 单测 43 例）`）—— **23 个文件 / +2514 −12**（父提交 = `66ea6d2` 第二十八轮审计报告）：
> `packages/material/fixtures/make-fixtures.ts`（**新**，1074 行）、4 个 fixture 的 `package.json` + `fixture-meta.json` + `motion/*.bin`（**5 个 `.bin` 真入库**）、`packages/material/test/fixtures.test.ts`（**新**，43 例）、`packages/material/tsconfig.json`（+ `allowImportingTsExtensions`）、`packages/material/package.json`（+ `fixtures` 脚本）、`scripts/gate-baseline.json`（5 → 6 文件 / 81 → 124 用例）、`packages/material/fixtures/README.md`（+ §11 落地记录）、`后台工具实施计划.md`、`实施方案.md`、`README.md`、`AUDIT.md`。
> **审计基准**：第二十八轮 **§7C.2 的六条验收判据** + `AGENTS.md` **§3.1 / §3.3 / §3.5 / §4 / §9 / §11** + `实施方案.md` **§9.1 / §9.2.1 / §9.2.2** + `packages/material/fixtures/README.md` **§3 ~ §7（规格正文）** + `schema/material.schema.json`（唯一真相源）+ `scripts/check.mjs`。
> **审计日期**：2026-12-26
> **状态**：*本轮只写入本文件* 与**因审计动作而过期的指针**（`后台工具实施计划.md` 头部一句 + `README.md` 的「最新轮次」一行）；**未修改任何实现代码 / schema / 规格正文 / fixture 二进制**；探针与临时改动**已全部还原**（`git status` 干净），§3D 有实测。
>
> 🔎 **本轮的一句话**：**fixture 数据本身没问题** —— 我**从 `.bin` 逐字节独立复算**（不读生成器的报告）：不变式⑧（唯一违例 = `v1-full` center 的第 **30 ~ 44** 帧，**恰好就是登记的覆盖区间**）、接地（每帧最低脚**恒 = 0**）、手性（`l_*` 恒 +X / `r_*` 恒 −X / 双肩**严格同 y 同 z**）、字节数与 stride（full **77** / root **3**）—— **全部成立**；
> **问题在「判定口径」与「下一棒」**：**AB1**（生成器写 LF、仓内**无 `.gitattributes`** → Windows 上**全新检出**时「项目自己的单测」**红 1 条**；跑一次生成器后单测绿、但 `git status --porcelain` **报 8 个文件 modified**（而 `git diff` 为空）→ **同一个幂等判据在两个平台上给出两种答案**）、**AB3**（覆盖区间的**读侧**语义只活在测试的私有 helper 里，core 没有）、**AB5**（生成器把 `hip_height` **写死** 0.95 —— 与 `AGENTS.md` §3.1 的「推导值」口径相反）、**AB6**（假人偶**几何完全对称** → 镜像守门 ① 只能靠**颜色**抓镜像）。

---

⚠️ **以下为第二十八轮的头部 · 原文保留**

# DanceTool 审计报告（第二十八轮 · 2026-12-26 · AA1 ~ AA5 · **第二十七轮 T06 实施（朝向原语）的复审**）

> ✅ **本轮结论：✅ 通过，允许进入下一棒：T07**
> —— **T06 ✅ 通过**（第二十七轮 §7B 的**六条验收判据 + C1 / C2 逐条实测达标**）；
> **T07 🚀 可以开工**（带三条边界建议，见 **§7C**）；**T08 仍被阻塞**（**Z1 / Z2 未清** —— 本轮实测仍在 → 外加 **AA1** 必须在 T08 开工前清）。
>
> 📌 **本轮结论段全文见 §0.23** · **判据核对表见 §0.24** · **新发现见 §2C（AA1 ~ AA5）** · **下一棒清单见 §7C** · **本报告结尾（施工指令）见附录 B**。
>
> ⚠️ **第二十七轮的头部与全部发现原文保留**（§0.1 ~ §0.22 / §2B / §4.0B），只更新**状态类**表述。
> ⚠️ **本轮问题编号沿用未用字母段 `AA`**（第二十五轮 `X` / 第二十六轮 `Y` / 第二十七轮 `Z`；
> **全仓扫描确认 `AA1 ~ AA5` 未被占用** —— `grep "\bAA[0-9]{1,2}\b"` 全仓命中 **0** 处）。
>
> ---
>
> ⚠️ **以下为第二十七轮的头部 · 原文保留**

> **审计对象**：提交 `8d5a745`（2026-12-26，`fix: 第二十六轮整改（Y1 ~ Y8 · 门禁强度与 ajv-free 读包路径）`）—— **16 个文件 / +1787 −429**（父提交 = `ae49d05` 第二十六轮审计报告）：
> `AUDIT.md`（§0.13 落点补记 / §0.16 整改执行记录 / §3A / §4.0A）、`README.md`、
> `packages/material/src/core/{errors,index,model,parser,read,runtime}.ts`、`packages/material/src/player/index.ts`、
> `packages/material/test/{lazy-compile,read}.test.ts`、`scripts/check.mjs`、`scripts/gate-baseline.json`（**新**）、
> `tool-web/test/core-consumer.test.ts`、`实施方案.md`（§4.2 / §13.8 校正 / §13.10）、
> `后台工具实施计划.md`（§4.2 / §4.4 / §12.1 / 附录 B / 头部整改记录）。
> **审计基准**：*第二十六轮 AUDIT.md* 的 **Y1 ~ Y8**（§2A / §4.0A）+ `AGENTS.md` **§3.1 / §3.3 / §3.4 / §3.5 / §4 / §8 / §9 / §11** + `实施方案.md` **§3.2（12 条硬校验）/ §4.2** + `后台工具实施计划.md` **§4.2 / §4.4 / §12.1 / 附录 B** + `schema/material.schema.json`（唯一真相源）+ `scripts/check.mjs`
> **审计日期**：2026-12-26
> **状态**：*本轮只写入本文件* 与**因审计动作而过期的指针**（`后台工具实施计划.md` 头部一句 + `README.md` 的「最新轮次」一行）；**未修改任何实现代码 / schema / 规格正文**；探针与临时改动已全部还原（`git status` 干净），§3B 有实测。
>
> ⚠️ **实施方的整改执行记录（§0.7 ~ §0.16）原文保留** —— 本文件是**审计轨迹**，各轮的**发现与判定原文一律不改写**，只把**状态类**表述就地更新（审计 D5 确立的口径）。
> ⚠️ **第二十五 / 二十六轮的发现原文（X1 ~ X9 + W1 / Y1 ~ Y8）也原文保留**（§2 / §2A），只更新 §4.0A 台账的**状态列**。
> ⚠️ **第二十轮的发现原文（T1 ~ T3）也原文保留**（**附录 A**）。
> ⚠️ **本轮未推进 T06 及以后**（朝向原语 / player / fixture 本体均未开始）。
> ⚠️ **本轮未执行任何整改** —— §5B 的动作**待批准**。
> ⚠️ **本轮问题编号沿用未用字母 `Z`**（第二十五轮用 `X`、第二十六轮用 `Y`；**全仓扫描确认 `Z1 ~ Z9` 未被占用** —— `grep "\bZ[0-9]{1,2}\b"` 全仓命中 **0** 处）。
>
> 🔎 **本轮的一句话**：**Y1 / Y3 / Y4 / Y5 / Y6 / Y7 / Y8 = 真闭环**（我自己做的翻转探针全部按预期变红）；
> **Y2 的结构闭环、运行期也成立**（`core/model` 运行期 ajv 实例 **0**，正控 `core/index` 为 **9**）——
> 但**「读包路径保证什么」这份清单没有登记**（**Z1**），**门禁 ⑭ 漏掉 `require()` 风格**（**Z2**）。


---

## 0. 结论摘要

### 0.1 一句话结论 + **施工指令**

> 🚀 **施工指令：T05「有条件通过」→ ✅「通过」；T06 可以开工（带一条必须先写死的口径）；T08 开工前必须补两条门禁。**
>
> **本轮实测**（**不采信实施方 §0.13 的「✅ 闭环」标记**，全部自己跑）：
> · 门禁 `node scripts/check.mjs` = **17 步 / 14 通过 / 3 跳过 / 0 失败**（退出码 **0**）✓ —— **与实施方声明逐字一致**；3 个跳过项与前两轮**完全相同**、**每条都打印了原因** ✓；
> · **X1 ~ X9 + W1 逐条实测复现**：**X1 / X2 / X3 / X5 / X7 / X8 / X9 / W1 = 真闭环**；**X4 = 主体闭环、但留了一个「一行 json 就能关掉守门」的洞** → **Y1**；
> · **X6 = 结构拆开了、但「产品端不拖 ajv」这个目标在当前结构下**不可达** → **Y2**（本轮 **2 个新 P2** 之一）；
> · 数据契约**约束集合零变化** ✓（`git diff b91ff10 648bbd5 -- schema/material.schema.json` = **只有 description 措辞**；生成物**由生成器重生成** —— 门禁 ④ 实跑通过即证）；
> · **门禁翻转实测**（**我自己做的**）：`tool-web` 的测试文件被改名 → 门禁**红** ✓；`packages/material` 的一个测试文件被改名（还剩 1 个）→ 门禁**绿**（→ **Y3**）；**`tool-web/package.json` 删掉 `test` 脚本** → 门禁**绿**且 tool-web **根本没进测试**（→ **Y1**）。
>
> **但有 2 个 P2 + 6 个 P3**，其中两条**直接决定「下一棒能不能开工」**：
> · **Y1** —— 门禁的逐包判据**静默跳过「没有 `test` 脚本的包」** → **删一行 json** 就能让 X7 的「消费者能解析」守门**连同整个包一起消失**，门禁**照样全绿**；
> · **Y2** —— X6 的**无 ajv 入口（`core/model`）里没有解析器** → 产品端 / player 想「读一个包」**只能 import `core`** → **ajv 照样进移动端 bundle**；而这条边界**只写在注释里**，**没有任何门禁**会拦（T08 一开工就可能踩）。
>
> **放行判定**

| 项 | 判定 | 理由 |
|---|---|---|
| **T05** | ✅ **通过** | 附录 B **T05 的全部验收判据**（stride 常量 / 两种视图 / parseV1 / serialize 往返等价 / ① ~ ⑫ 反例分型 / 两个包去掉 `--passWithNoTests` / 先 ajv 后 12 条）**实测全部达标**；**X1 ~ X9 + W1 本轮复核**：**8 条真闭环 + 1 条（X4）主体闭环但留洞** → **不构成 T05 的交付缺口**（**Y1 是门禁强度问题，不是 T05 的产物**） |
| **T06** | 🚀 **可以开工**（**带一条必须先写死的口径**） | 本轮**没有一条 Y 落在 T06 的正确性上**；但 **Y2** 要求**开工前**把「朝向原语住在哪个子路径」写死 —— 否则 T06 把 `facingIndex` 放进 `core/index.ts` → **player 必须 import `core`** → **X6 的收益当场归零**（+40 KB gzip 进移动端，且**无人拦**） |
| **T07** | ⏳ 按序，可开工 | fixture 本体，与本轮问题**正交** |
| **T08 / T09** | 🚧 **必须先补两条门禁** | ① **导入边界门禁**（player / 产品端**不得** import `@material/material/core`）；② **逐包判据必须覆盖「没有 `test` 脚本的包」**（**Y1**）—— 否则 T08 的 player 会**在无人察觉的情况下**把 ajv 拖进移动端 |
| **R1 ~ R21** | ✅ **一条未动** | 本次只改了 §4 的**依赖口径**（§11 三步同批落地 ✓）+ 拆了子路径；红线**内容**未变；`schema` 的**约束集合零变化** ✓（只改 description） |


### 0.2 第二十五轮闭环核对表（独立实测，逐条 · **原文保留**）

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

### 0.3 第二十五轮：实施方自检复核（T05 实施记录里的 9 条声明，逐条实测 · **原文保留**）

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

### 0.4 第二十五轮新发现汇总（**编号未用字母** —— 第二十五轮沿用 **X** · **原文保留**）

| 级别 | 数量 | 编号 |
|---|---|---|
| **P0** | **0** | ——（连续第十三轮无 P0） |
| **P1** | **0** | ——（连续第十三轮无 P1） |
| **P2** | **4** | **X1**（降级 ② 排在 ajv 之前这个**必要例外**没登记进两份权威清单 —— 照清单实现会让 ② 的降级**永不触发**）、**X2**（`downbeats: []` 被**静默修成合法** → 解析器比 schema 更宽容，绕过「唯一真相源」）、**X3**（`README.md` **未同批同步** → §11 规则 5 未履行，「下一棒：T05」当场变错）、**X4**（「去掉**两个包**的 `--passWithNoTests`」**只做了一半** → J5 的洞在 `tool-web` 上原样留着） |
| **P3** | **5** | **X5**（⑤「升序」实现成「非递减」，口径**未登记** → 重复拍时间能过解析）、**X6**（ajv + schema JSON 会随 `@material/core` 进**产品端** bundle，且 ajv 在**模块加载时**编译 schema）、**X7**（schema JSON 以**相对路径** import → 打包边界依赖仓目录；**代价已登记**，但没有门禁守）、**X8**（门禁 ⑤ 的登记状态「条件启用」**已过期** —— T03 遗留，**预存漂移**）、**X9**（计划附录 B 的 **T06 条目仍列着 `setRoot`** → 台账重复登记） |

### 0.5 第二十五轮的**施工指令**（**T05「有条件通过」→ T06 可以开工** · **原文保留** —— 本轮的施工指令见 **§0.1**）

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

**⚠️ 落点补记（2026-12-26 · 第二十六轮审计 Y6 / Y7 校正）**

| # | 补记 |
|---|---|
| **Y6（口径校正）** | 本节此前把「两份清单**逐字一致**」写成了对 **X1 / X2 / X5** 三条的通则 —— **逐字一致只在 X1 的分层注成立**；**X2 / X5 是「口径一致」**（语义相同、段落划分与末尾括注不同）。**已改口径**，不再声称做不到的事（`后台工具实施计划.md` 第二十五轮整改记录的落点表**同批**改） |
| **Y7（登记补记）** | **本批的导出面变化此前无登记**：`core` 入口**不再导出校验器**（`validateMaterialSchema` / `materialSchemaErrors` 走 `core/validate`）→ 任何「import core 拿校验器」的用法会**当场编译报错**（不是静默失效，风险低）。**已登记**：导出面清单的唯一真相源 = `实施方案.md` §4.2 的「`@material/core` 的导出面清单」（哪条子路径带 ajv、哪条不带、谁用），实现侧对应关系见 `后台工具实施计划.md` §4.4 |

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

### 0.14 第二十六轮判据核对表（X1 ~ X9 + W1 · **逐条实测**，不采信 §0.13 的「✅ 闭环」标记）

> 判据来源：第二十五轮 AUDIT.md 的 **X1 ~ X9 + W1**（§2 / §4.0）+ `AGENTS.md` §3.1 / §3.3 / §3.4 / §3.5 / §4 / §9 / §11 + `实施方案.md` §3.2 / §4.2 + `后台工具实施计划.md` §4.4 / §12.1 / 附录 B。
> **探针方法**：① 解析器行为 → **自写探针**（`workspace/audit26/__audit26probe.test.ts`，跑完移出包目录）；② 门禁翻转 → **改文件后跑完整的 `node scripts/check.mjs`（17 步）**，跑完复原；③ 结构 → **静态 import 图 + Vite 解析器实测 + ajv 编译计数探针 + 惰性编译探针**。

| 判据 | 本轮实测（方法 / 观察） | 判定 |
|---|---|---|
| **X1**（降级 ② 排在 ajv 之前这个**必要例外**必须登记进**两份权威清单**） | **登记**：逐块比对 → 方案 §3.2 `710-712` 与计划 §4.4 `1065-1067` 的分层注**逐字一致 = true** ✓；**实现序**：`parser.ts:142-145` = `degradeDownbeats` → `validateAgainstSchema` → `runHardChecks` → `buildTracks`，前面还有 `readSchemaVersion` 分派 ✓；**顺序探针**（5 条）：① 版本 2 + 缺 downbeats + 拍时间重复 → `UnsupportedSchemaVersionError` ✓；② 缺 downbeats + 缺 `source` → `SchemaValidationError`（降级**没有**放行）✓；③ `downbeats: []` + 拍时间重复 → `SchemaValidationError`（ajv 先于 12 条）✓；④ 拍时间重复 + `.bin` 短一帧 → `HardCheckError`（12 条先于轨长）✓；⑤ `.bin` 短一帧 → `TrackDataError` ✓ | ✅ **真闭环** |
| **X2**（`downbeats: []` 被静默修成合法 → 解析器比 schema 更宽容） | **三态探针**：缺 `downbeats` → **不抛** + warning `downbeats_degraded` + 推定 `[0, 2]` ✓；`downbeats: []` → `SchemaValidationError` ✓；`downbeats: 5` → `SchemaValidationError` ✓。**差分探针**（10 个变异包：缺 source / 缺 id / 空 beats / 空 downbeats / 形状不对的 downbeats / 缺 frame_count / fps=0 / 未知字段 / 非法枚举 / 非法 id）：凡 ajv 判非法者，解析器**必须**也拒收 → **10/10 一致**（**解析器没有一处比 schema 宽容**）✓。**清单口径**：方案 §3.2 `663-666` 与计划 §4.4 `1027-1030` 的「『缺』≠『空』」块**语义一致** ✓；schema 的 `downbeats` description 也写死了 ✓ | ✅ **真闭环**（**逐字**只在 X1 成立 → 见 **Y6**） |
| **X3**（README 未同批同步） | 全仓 grep：「下一棒：T05」= **0 命中** ✓；README 的「下一棒」= **T06** ✓；「当前状态」段已把 T04 / T05 写成**已落地** ✓、门禁分类计数 = **8 / 2 / 3** ✓；「第二十三轮」只剩**历史段落**（审计轨迹，不是指针）✓ | ✅ **真闭环** |
| **X4**（`--passWithNoTests` 只做了一半 + 门禁判据跨包求和） | **两个包的 `test` 脚本都已是 `vitest run`** ✓（全仓 package.json **0 残留**）；**我自己做的门禁翻转**：① `tool-web/test/core-consumer.test.ts` 改名 → 「TS 单测」步**红**（`包 tool-web 的 TS 单测未通过`）→ 门禁 **EXIT=1** ✓；② `packages/material/test/parse.test.ts` 改名（该包还剩 1 个测试文件）→ 门禁 **EXIT=0**（→ **Y3**）；③ **`tool-web/package.json` 删掉 `test` 脚本** → 门禁 **EXIT=0**，该步打印「**1 个包**，共 2 个测试文件：@material/material 2」（tool-web **根本没进测试**）→ **Y1** | ⚠️ **主体闭环、留一个洞** → **Y1 / Y3** |
| **X5**（⑤「升序」实现成「非递减」） | 探针：`beats = [0, 0.5, 0.5, …]` → `HardCheckError`，`check` = **「⑤ beats[] 严格升序」** ✓；倒序 → 同一 `check` ✓；严格升序 → **放行** ✓；两份清单的 ⑤ 与 schema 的 `beats` description 均已写死「严格升序」✓ | ✅ **真闭环** |
| **X6**（ajv + schema JSON 随 core 进产品端 bundle + import 即编译） | **结构**（静态 import 图）：`core/model` 的可达集 = `material.types / stride / errors / track`，**外部依赖 = 0**，**不触达 ajv 与 schema JSON** ✓；`core/validate` → 触达 ajv + schema JSON ✓（符合预期）；`core`（index）→ 经 `parser.ts` 触达 ajv ✓；`player` → **零依赖** ✓。**惰性编译**（探针：先给 `Ajv2020.prototype.compile` 打计数补丁再 import）：**import 后 compile 调用 = 0**，**第一次校验后 = 1**，**第二次校验后 = 1** ✓（真惰性 + 真缓存）。**但**：产物级「产品端不拖 ajv」**在当前结构下不可达**（`core/model` **不含解析器**）→ **Y2** | ⚠️ **结构闭环、目标未达成** → **Y2** |
| **X7**（schema 以相对路径 import → 打包边界无人守） | **守门在位且有牙齿**：`tool-web/test/core-consumer.test.ts` 按包名导入 `core` / `core/model` / `core/validate` ✓；我**故意把 `exports["./core"]` 的 `types` 与 `default` 都指向不存在的文件** → **冷缓存**下该测试**红**（「Cannot find package `@material/material/core`」）✓；复原 → 绿 ✓。**边界如实登记**：纯 Node ESM 消费整个 `core` → **`ERR_MODULE_NOT_FOUND`**（第一个相对 import `model.js`）✓ —— §0.13 的「未做与未验证」**写的是实话** ✓（`core/validate` 在纯 Node ESM 下**实测可加载** ✓） | ✅ **真闭环**（**热缓存会掩盖** → **Y8**） |
| **X8**（门禁 ⑤ 的登记状态过期 + 分类计数） | 登记表逐条数过：13 道 = **常开 8 / 条件启用 2 / 待落地 3** ✓；计划 §12.1 `1997-1998` 写的是**同样的 8 / 2 / 3** ✓；门禁自检打印「13 道（常开 8 / 条件启用 2 / 待落地 3），与计划 §12.1 一致」✓。**但那句「一致」是硬编码的字面量**，自检**不读计划** → **Y4** | ✅ **真闭环**（机制弱 → **Y4**） |
| **X9**（附录 B 的 T06 条目重复登记 `setRoot`） | 计划 `2217` 行：`~~setRoot~~ ✅ **已随 T05 落地**` ✓ —— **已划除** ✓ | ✅ **真闭环** |
| **W1**（`toTuple()` 对「`prefixItems` + 非 `false` 的 `items`」应**显式抛错**） | **合成输入实测**（把生成器与合成 schema 复制到 `workspace/audit26/gen/` 跑，**不碰仓里的 schema**）：① `prefixItems` + `items: {type:'number'}` → **显式抛错** + 退出码 **1** ✓；② 对照 `prefixItems` + `items: false` → **不抛**、正常生成 ✓；③ **当前 schema**（全仓只有一处 `prefixItems`：`$defs.skeleton.properties.joint_names`，19 项 + `items: false`）→ **不误报** ✓（门禁 ③ 实跑通过即证） | ✅ **真闭环** |
| **数据契约零变化** | `git diff b91ff10 648bbd5 -- schema/material.schema.json` = **只有两处 `description` 措辞**（`beats` / `downbeats`），**无** minItems / required / enum / 字段增删 ✓；`material.types.ts` / `material_models.py` 的 diff **同样只有 description 镜像** ✓ → **由生成器重新生成**（门禁 ③ + ④ 实跑：重新生成后 `git diff --exit-code HEAD` 为空 ✓ → **不是手改**）✓；`schema_version` **未递增**（v1 未发布，§3.4 规则 2 ✓）✓ | ✅ **通过** |
| **门禁整体** | **17 步 / 14 通过 / 3 跳过 / 0 失败**，退出码 **0** ✓；3 个跳过项 = 视觉回归 / parity / 线上渲染器校验，**与前两轮完全相同**，**每条都打印了原因** ✓；门禁 ⑬ 共享层红线 grep **扫到 10 个文件**（core 9 + player 1 → 本批新增的 `model.ts` / `validate.ts` **都在范围内**）✓；全仓 package.json 里 `--passWithNoTests` **0 残留** ✓ | ✅ **通过** |
| **未越界** | 全仓 grep：`facingIndex` / `flipFacing` / `recordFacingOverride` / `swapLeftRight` / `getFacingDiscrete` → **零实现**（只在注释里）✓；`player/index.ts` / `tool/index.ts` 仍是 `export {};` 空壳 ✓；**无 fixture 本体** ✓ | ✅ **通过** |

### 0.15 实施方 §0.13 声明的核对结论（**真闭环 / 过度声称**）

> 实施方把 X1 ~ X9 全部标成「✅ 闭环」（§4.0 台账）并新增了 §0.13 的执行记录。本轮**逐条实测复核** —— **不采信标记本身**。

| §0.13 的声明 | 本轮实测 | 判定 |
|---|---|---|
| 「X1：两份清单**逐字一致**」 | 分层注（3 行）**逐字一致 = true** ✓ | ✅ **属实** |
| 「X2：反例真能触发（`[]` → 抛 / 缺 → 不抛 + warning / `5` → 抛）」 | **三条全部复现** ✓；另加 10 个变异的**差分探针**（解析器不得比 schema 宽容）→ **10/10 一致** ✓ | ✅ **属实**（且**比自检更强**） |
| 「X3：README 三处同批改」 | 三处**逐处核对** ✓；全仓无第二处过期指针 ✓ | ✅ **属实** |
| 「X4：实测翻转（改名 → 红；改回 → 绿）」 | **我自己重做了**：改名 → 红 ✓。**但**自检**只做了「改名」这一种扰动** —— 「**删掉 `test` 脚本**」这一种同样能让门禁**保持全绿**（→ **Y1**） | ⚠️ **属实但不完整** → **Y1 / Y3** |
| 「X5：重复拍时间 → 抛（`check` = 「⑤ beats[] 严格升序」）」 | **复现** ✓（连 `check` 字段逐字一致） | ✅ **属实** |
| 「X6：`core/model` 不暴露校验器 / 惰性编译（import 时不编译）」 | **复现** ✓（编译计数探针：import 后 = 0）；**但**「产品端不拖 ajv」这个**目标**在当前结构下**不可达**（`core/model` **没有解析器**）→ **Y2** | ⚠️ **属实、但不完整** → **Y2** |
| 「X7：守门在位；**纯 Node ESM 消费整个 core 仍未通过**」 | 守门**有牙齿**（冷缓存下破坏 `exports` → 红 ✓）；纯 Node ESM 失败**如实登记**在 §0.13 的「未做与未验证」✓ —— **没有**被写成「已解决」 ✓ | ✅ **属实**（**热缓存会掩盖** → **Y8**） |
| 「X8：门禁自检打印「…与计划 §12.1 一致」→ **那份自检不是假话**」 | **今天的数字确实一致**（8 / 2 / 3，两处逐条数过 ✓）。**但**自检是**硬编码的字面量**，它**不读计划** → 明天改计划不改登记表，**照样**打印「一致」 | ⚠️ **今天属实、机制不足** → **Y4** |
| 「X9：附录 B 的 `setRoot` 已划除」 | **复现** ✓ | ✅ **属实** |
| 「W1：当前 schema 不误报」 | **合成输入实测**：抛错 ✓ / 不误报 ✓ / 当前 schema ✓ | ✅ **属实** |
| 「两份清单**逐字一致**（X1 / X2 / X5）」 | **逐字一致只在 X1 成立**；X2 的「『缺』≠『空』」块**断行位置与末尾括注不同**，X5 的 ⑤ 方案版**多一句**「—— JSON Schema 表达不了 → 必须在 parser 校验。」 | ⚠️ **过度声称**（**语义一致 ✓**）→ **Y6** |
| 「数据契约的**约束集合零变化** → 不递增 `schema_version`」 | **diff 实测**：只有 description ✓ | ✅ **属实** |
| 「**未推进 T06 及以后**」 | 全仓 grep + 空壳检查 ✓ | ✅ **属实** |

### 0.16 实施方整改执行记录（第二十六轮 · 2026-12-26 · **Y1 ~ Y8 的整改**）

> **本节由实施方写入**：审计方写的**判定原文一律未改**（§2A 的 Y1 ~ Y8 原文保留），只把**状态类**表述就地更新（§4.0A 台账）。
> 整改依据 = 本文件 §5A 的动作清单第 1 ~ 8 条；**未推进 T06 及以后**（朝向原语 / player / fixture 本体均未开始）。
>
> ⚠️ **本轮不动数据契约的字段集** → **不递增 `schema_version`**（v1 尚未发布，`AGENTS.md` §3.4 规则 2）→ §11 的红线顺序**不触发**。
> 判据：本轮**只新增「读取路径」与「门禁」**，**没有新增 / 删除 / 改语义任何包内字段**（`schema/material.schema.json` **未动**，生成物**未重生成**）。

| # | 级别 | 实施方处置 | 落点 | 自检结果（**实测**） |
|---|---|---|---|---|
| **Y1** | P2 | 判据从「**谁碰巧有 `test` 脚本**」改成「**谁必须被测**」：**新增** `scripts/gate-baseline.json` 登记（必须带测试的包 + 每包预期规模）；登记了的包**没有 `test` 脚本** → **红**；workspace 里出现**未登记**的包 → **红** | `scripts/check.mjs` 的 `stepVitest()` + **新** `scripts/gate-baseline.json` | **翻转实测**：删掉 `tool-web/package.json` 的 `test` 脚本 → 门禁 **EXIT=1**（「包 tool-web **没有 `test` 脚本** —— 该包的测试（连同 X7 的消费者守门）已经整体消失」）；复原 → **绿** |
| **Y2** | P2 | ① **ajv-free 的读包路径**：**新** `core/read.ts`（`readMaterial` = 版本分派 → 降级 → 12 条硬校验 → 轨长校验 → 组装，**无 ajv**）+ **新** `core/runtime.ts`（运行时 `Material` 类型，**唯一一份**）；导入路径与读包路径**共用**降级 / 12 条 / 轨长 / 组装的实现；② **新门禁 ⑭「共享层导入边界」**（静态 import 图：`core/model` 的可达集不含 ajv / schema JSON；player / 产品端只准 import `core/model`；朝向原语必须有无 ajv 的家）；③ ajv **仍不在模块作用域编译**（惰性，复核通过） | `packages/material/src/core/{read,runtime,parser,model,index}.ts` + `scripts/check.mjs`（**新门禁 ⑭**）+ `后台工具实施计划.md` §4.4 / 附录 B **T06** | **翻转实测**：让 `player/index.ts` import `@material/material/core` → 门禁 **EXIT=1**（「共享层 / 产品端 import 了**带 ajv 的入口**」）；把 `facingIndex` 放进 `core/index.ts` → 门禁 **红**（「朝向原语只住在**带 ajv 的入口**上」）；复原 → **绿**。**读包路径的单测**（**新** `test/read.test.ts` 9 例）：与 `parseMaterial` 产物**逐字段一致**、轨长不符 / 硬校验不过 / 形状不对**都抛错**、schema 违例**不拦**（边界本身） |
| **Y3** | P3 | 每包登记**预期测试文件数 / 用例数**，门禁**逐条比对**（少了 = 被删 → 红；多了 = 基线过期 → 红） | `scripts/gate-baseline.json` + `stepVitest()` | **翻转实测**：把 `packages/material/test/hard-checks.test.ts` 移出包 → 门禁 **EXIT=1**（「实际 2 个测试文件 / 25 个用例，基线是 3 个测试文件 / 40 个用例 —— **少了 = 测试被删**」）；复原 → **绿** |
| **Y4** | P3 | 自检**真读** `后台工具实施计划.md` §12.1：清单条目数 + **机器可读**的分类计数行都要对得上；**读不到 / 解析失败 → 红** | `scripts/check.mjs` 的 `stepGateRegistry()` + **新** `readPlanGateSection()`；`后台工具实施计划.md` §12.1 | **翻转实测**：把计划里的「常开 10」改成「常开 9」→ 门禁 **EXIT=1**（「计划 §12.1 的**机器可读计数行**与登记表对不上：常开 9 ≠ 10」）；复原 → **绿** |
| **Y5** | P3 | `core/schema.ts` 的角色改成「**deprecated 兼容别名**；ajv 实例在 `core/validate.ts`」；文件表补齐 `core/model.ts` / `core/validate.ts` / `core/read.ts` / `core/runtime.ts` / `core/errors.ts`（并把清单里的 `parse.ts` + `serialize.ts` 更正为实际的 `parser.ts`） | `后台工具实施计划.md` §4.2 的文件表 + §4.4 + T05 实施记录那一行 | 同一份文档内**不再自相矛盾**（旧行标为「T05 当时的落点记录」，并指向 §4.2 的文件表） |
| **Y6** | P3 | 「两份清单**逐字一致**（X1 / X2 / X5）」改成「**口径一致**（**逐字**只在 X1 的分层注成立；X2 / X5 语义一致、段落划分不同）」 | `AUDIT.md` §0.13 的落点补记 + `后台工具实施计划.md` 第二十五轮整改记录 | 两处口径**同批**改；**不再留做不到的声明** |
| **Y7** | P3 | 登记 **`core` 的导出面清单**（哪条子路径带 ajv、哪条不带、谁用）+ 「`core` 入口不再导出校验器（校验器走 `core/validate`）」的补记 | `实施方案.md` §4.2（**唯一真相源**）+ `后台工具实施计划.md` §4.4 + 本文件 §0.13 的落点补记 | 两处**一处是真相源、一处是指针**（不重复列同一张表 → 不会分叉） |
| **Y8** | P3 | ① **新门禁 ⑮「包 exports 映射完整性」**（**静态**核对 `exports` 的每个目标文件存在 → **与缓存无关**）；② vitest 步用**本次运行专属**的缓存目录 + 删掉该包的**默认** fs 模块缓存目录 → 消费者守门**永远冷启动** | `scripts/check.mjs`（**新门禁 ⑮** + `stepVitest()` 的冷缓存） | **翻转实测**：把 `exports["./core/model"]` 指向不存在的文件 → 门禁 **EXIT=1**（**三处**红：TS 单测步 + 类型检查步 + 门禁 ⑮）；**关键**：消费者守门**这次是真的红**（此前实测到 `pnpm` 在 cmd.exe 下会多传一个 `--` → 缓存参数**没生效** → 热缓存 → **假绿**；已改成 `test --flag` 并加删默认缓存目录两道保险）；复原 → **绿** |

**门禁链复测**（`node scripts/check.mjs`）：**19 步 = 16 通过 / 3 跳过 / 0 失败** ✓（3 个跳过项：门禁 ① 视觉回归 / ② 跨宿主 parity / ③ 线上渲染器校验 —— 与之前**完全相同**，**无新增跳过项**）。

> 📌 **未推进 T06 及以后**：朝向原语（`facingIndex` / `flipFacing` / `recordFacingOverride` / `swapLeftRight`）、
> player、fixture 本体（T07）**仍未开始**。
> 📌 **未做与未验证**（如实登记）：
> · **产品端 bundle 体积仍未实测**（`web/` 尚不存在）→ 「ajv 不进移动端」目前是**结构保证**（门禁 ⑭ 的静态 import 图 + 白名单），
>   **不是**体积实测（X6 的「+40 KB」仍是审计的假设）；
> · **「纯 Node ESM 消费整个 `@material/material/core`」仍未通过**（X7 已登记的代价，本轮未动）；
> · **读包路径不做 ajv 校验** → 它的正确性依赖「包入库前已校验」这个**流程前提**（工具端 `parseMaterial` 是唯一入口）；
>   本轮**没有**为「绕过工具端直接入库」的路径加门禁（那是发布流程 T28 的范围）；
> · **朝向原语尚未实现**（T06）→ 门禁 ⑭ 的第 ③ 条子判据当前是**空跑**（它守的是「不许只住在带 ajv 的入口」这条口径）。

---

### 0.17 第二十七轮判据核对表（Y1 ~ Y8 + 本批新引入面 · **逐条实测**，不采信 §0.16 的「✅ 闭环」标记）

> **方法**：**自己造探针翻转**（改坏 → 必须红 → 复原 → 必须绿），不读实施方的自检结论。
> 探针脚本与临时改动全部在 `workspace/`（已 gitignore）与**临时测试文件**里，**结束前已删除并还原**（§3B 有 `git status` 证据）。
> ⚠️ **注意**：本轮**重新实现了门禁的「只跑某一步」的探针副本**（`workspace/probe/check-probe.mjs`，由 `scripts/check.mjs` 派生）——
> 因为门禁自检**要求「常开」门禁必须有实现步骤**（`stepGateRegistry` 的 paperGates 检查）→ 抽掉别的步骤会让自检**假红**（探针自身的事故，非被审对象的事故）。

| 判据 | 实测方法 | 观察 | 判定 |
|---|---|---|---|
| **Y1「谁必须被测」** | 6 个自翻转探针 | A1 删 `@material/material` 的 `test` 脚本 → **红**（「没有 `test` 脚本」）；A2 从 `gate-baseline.json` 删掉该包 → **红**（「没有登记」）；A3 把包改名 → **红**；A4 workspace 里新增未登记包 → **红**；F1 把基线文件改名 → **红**（「读不到门禁基线登记」）；F2 把 `test` 脚本换成空跑 → **红** | ✅ **真闭环** |
| **Y3「每包预期多少测试」** | B1 / B2 / B3 / F3 | B1 删一个测试文件 → **红**（3 文件 / 32 例 ≠ 基线 4 / 41）；B2 多一个测试文件 → **红**（5 / 42 ≠ 4 / 41）；**B3 把基线同步改成 3 / 32 → 门禁全绿**（基线本身是仓内可改的台账 → **Z6**）；F3 把一个用例改成 `.skip` → 41 → **40 passed** → **红**（跳过用例也算「少」） | ✅ **判据闭环**（台账性质见 **Z6**） |
| **Y4「自检真读计划」** | 5 个自翻转探针 | C1 改 **§12.1 内**的机器可读计数行 → **红**；C4 删掉 §12.1 清单的第 15 条 → **红**（14 ≠ 15）；C3 破坏 §12.1 的 `~~~text` 块 → **红**；C2 把计划文件改名 → **红**（「读不到 …不得静默通过」）；**改「另一份副本」（`:662`）→ 门禁全绿**（→ **Z5**） | ✅ **真闭环**（副本漂移见 **Z5**） |
| **Y5 `core/schema.ts` 降级** | 读文件 + 全仓 grep | `schema.ts` 只剩 `export { materialSchemaErrors, validateMaterialSchema } from './validate.js'` → **无第二份 Ajv 实例**；`new Ajv2020` 全仓**只有一处**（`validate.ts`）；计划 `:540/:598/:932` 与 `实施方案.md:3197` 的措辞**已改成「deprecated 兼容别名；ajv 实例在 `core/validate.ts`」** | ✅ **闭环**（附带：**仓内无任何代码 import 它** → 死代码，见 **Z9**） |
| **Y6 措辞收窄** | 读计划 `:594` | 「两份清单**口径一致**（**逐字**只在 **X1** 的分层注成立；**X2 / X5 语义一致、段落划分与末尾括注不同**）」 | ✅ **闭环** |
| **Y7 导出面清单** | 读 `实施方案.md:971-989` | 5 行清单（哪条子路径**带** ajv / **不带** ajv / 谁用）+「**独立子路径 ≠ 不带 ajv**」+「朝向原语必须住在 `core/model`」 | ✅ **闭环**（清单**未覆盖** `core/model` 的**实际**导出面 → **Z9**） |
| **Y8「exports 完整性 + 冷缓存」** | 破坏 `exports["./core/model"]` | **热缓存**（工作区根 `node_modules/.vitest-cache`）下消费者测试 **7 / 7 全绿、exit 0（假绿复现 ✓）**；**冷缓存**（本次运行专属目录）下 → **1 failed、exit 1（红 ✓）**；静态门禁 ⑮ 同样 **红** → **机制真实且承重** | ✅ **机制闭环**（**归因错** → **Z8**） |
| **Y2「ajv-free 读包路径」** | 静态 import 图 + **运行期探针（含正控）** | `core/model.ts` 可达集 **6 个模块**、**0 个 ajv / 0 个 JSON**；运行期 `import core/model` → **ajv 实例 0 / 编译 0**；**正控** `import core/index` → **实例 9**（证明探针确实能看见 ajv 被加载）；`core/model` 不导出 `validateMaterialSchema` | ✅ **结构与运行期都成立** |
| **门禁 ⑭ 三条子判据** | 5 个自翻转探针 | ① `import … from 'ajv'` → **红**；`import('ajv/dist/2020.js')` → **红**；② player `import '@material/material/core'` → **红**；③ 把 `facingIndex` / `flipFacing` 放进 `core/index.ts` → **红**（→ **第 ③ 条不是空跑，它有真触发器**） | ✅ **已武装**（**`require()` 风格 → 绿** → **Z2**） |
| **门禁 ⑮** | 破坏 exports | 静态核对 → **红** ✓ | ✅ **生效**（覆盖面窄 → **Z4**） |
| **门禁整体** | **自己跑** `node scripts/check.mjs` | **19 步 / 16 通过 / 3 跳过 / 0 失败 / exit 0**；3 个跳过项 = 视觉回归 / parity / 线上渲染器校验，**每条都打印了原因** ✓；门禁 ⑬ **扫 12 个文件**（本批新增的 `read.ts` / `runtime.ts` / `model.ts` **都在范围内**）✓ | ✅ **与实施方声明逐字一致** |
| **登记一致性** | **自己数** | `GATE_REGISTRY` **15 道**（常开 10 / 条件启用 2 / 待落地 3）= `EXPECTED_GATE_IDS` 15 = 计划 §12.1 清单 **15 条** + 机器可读计数行 `常开 10 / 条件启用 2 / 待落地 3 / 合计 15` | ✅ **一致**（副本漂移见 **Z5**） |
| **契约与 §11** | `git diff ae49d05..8d5a745` | `schema/material.schema.json` **0 行改动** ✓；生成物（`material.types.ts` / `material_models.py`）**未出现在改动清单里**，且门禁 ④「生成物与仓库一致」**重生成后仍一致** → **未手改** ✓；`schema_version` **未递增** ✓；`AGENTS.md` **未动** → **R1 ~ R21 一条未动** ✓ | ✅ **通过** |
| **`--passWithNoTests` 残留** | 全仓 `package.json` grep + F4 | **0 残留** ✓；F4 实测：即使把它加回来，**基线比对仍会红**（测试文件数 / 用例数对不上）→ 该守门已**不依赖**这个开关 | ✅ **通过** |

### 0.18 实施方「Y1 ~ Y8 全部闭环」声明 vs 本轮实测（**真闭环 / 过度声称**）

| 实施方声明（§0.16 / 提交信息） | 本轮实测 | 判定 |
|---|---|---|
| 「门禁从 17 步扩到 **19 步 = 16 通过 / 3 跳过 / 0 失败**」 | **逐字复现** ✓（我自己跑的，exit 0；3 个跳过项**都打印了原因**） | ✅ **属实** |
| 「门禁登记表 **13 → 15 道**（⑭ 导入边界 + ⑮ exports），计划 §12.1 同批登记并新增**机器可读计数行**」 | 15 / 15 / 计数行**逐项对得上** ✓ | ✅ **属实** |
| 「**Y1**：登记了的包没有 `test` 脚本 → 红；workspace 里出现未登记的包 → 红」 | 6 个翻转探针**全红** ✓ | ✅ **属实** |
| 「**Y2**：ajv 只在 `parseMaterial`；门禁 ⑭ 静态守三件事」 | ajv **确实**只在 `validate.ts`（`parseMaterial` 经它调用）✓；⑭ 三条**都实测能红** ✓；`core/model` 运行期 **ajv 实例 0** ✓ | ✅ **属实**（**但「读包路径保证什么」没登记** → **Z1**；**⑭ 漏 `require()`** → **Z2**） |
| 「**Y3**：每包登记预期测试文件数 / 用例数，门禁逐条比对」 | ✓（B1 / B2 / F3 全红） | ✅ **属实** |
| 「**Y4**：自检**实读**计划 §12.1（条目数 + 机器可读计数行），读不到 / 解析失败 → 红」 | ✓（C1 / C2 / C3 / C4 全红） | ✅ **属实**（**另一份副本没人看** → **Z5**） |
| 「**Y5** / **Y6** / **Y7**」 | ✓ 三处措辞 / 清单均已落到文档 | ✅ **属实** |
| 「**Y8**：新门禁 ⑮ + vitest 步冷缓存；并修掉『pnpm 在 cmd.exe 下多传一个 `--` → 缓存参数失效 → 热缓存 → 假绿』」 | **冷缓存确实承重**（热缓存假绿已复现、冷缓存变红）✓；但「pnpm 多传一个 `--`」这半个归因**在本机复现不出来** —— 两种写法（`test --fsModuleCachePath=…` 与 `test -- --fsModuleCachePath=…`）**都**把参数送到了 vitest（两个缓存目录各 18 个条目、内容 hash 完全相同） | ⚠️ **结论对、归因错** → **Z8** |
| 「数据契约**字段集零变化** → 不递增 `schema_version`、§11 红线顺序不触发」 | ✓（git diff 空 + 门禁 ④ 重生成一致） | ✅ **属实** |
| 「测试 48 例（`@material/material` 4 文件 / 41 例 + `tool-web` 1 文件 / 7 例）」 | ✓ **逐字复现** | ✅ **属实** |
| （隐含）**本批只做整改，没有引入新的洞** | **有 2 个新 P2**：**Z1**（读包路径的收窄子集未登记 + `Material.pkg` 的类型**承诺了运行期没有的东西**）、**Z2**（门禁 ⑭ 的静态分析**不认识 `require()`** → 「core/model 无 ajv」可被一行代码绕过） | ❌ **不成立**（不是「声明了没有洞」，而是**本批新增的守门与新 API 各自留了一个洞**） |

### 0.19 第二十七轮新发现汇总（**编号沿用未用字母 `Z`**）

| 级别 | 数量 | 编号 |
|---|---|---|
| **P0** | **0** | ——（连续第十四轮无 P0） |
| **P1** | **0** | ——（连续第十四轮无 P1） |
| **P2** | **2** | **Z1**（读包路径的「运行期收窄」是 schema 的一份**更弱的第二契约**，而 `Material.pkg` 仍被类型成 `V1` → **32 个 schema-illegal 值里 30 个静默穿过**，类型系统**承诺了运行期没有强制的东西**）、**Z2**（门禁 ⑭ 的静态 import 图**不认识 `require()` 风格** → 「`core/model` 的可达集不含 ajv」这条保证**可以被一行代码绕过**且**门禁照样绿**） |
| **P3** | **7** | **Z3**（门禁 ⑭ ① **不跨包**追依赖）、**Z4**（门禁 ⑮ **只覆盖 `packages/material`**、且只核对「已登记的目标文件存在」→ **漏一个子路径 = 一个洞**）、**Z5**（计划的「机器可读计数行」有**两份副本**，门禁**只查一份**）、**Z6**（`gate-baseline.json` 是**仓内可改的台账** —— 删测试 + 改基线 = 门禁全绿）、**Z7**（测试基包 `makeBasePackage()` 的 `joint_names` 是**共享常量引用** → 就地改它会**污染同一文件里的后续用例**）、**Z8**（Y8 的「pnpm `--` 陷阱」归因**复现不出来**；**承重的是冷缓存本身**）、**Z9**（`core/model` 对外导出了**内部流水线零件**（可绕过收窄）+ §4.2 的导出面清单**与实际导出面不一致**） |

### 0.20 读包路径的**非法值穿透清单**（本轮最关键的新问题 · **实测矩阵** · 逐条可复现）

> **判据来源**：`AGENTS.md` §3.1 / §3.2 / §3.3 / §3.4 规则 7 + `schema/material.schema.json`（唯一真相源）。
> **方法**：自写探针（`packages/material/test/` 下的临时用例，**已删**）对**基包的深拷贝**逐个改字段 → 调 `readMaterial` → 记录「抛错 / 静默穿过」；**每个用例独立深拷贝**（否则见 **Z7**）。

**A 组 —— 读包路径**确实**拦住的（21 / 21 ✓）**：`schema_version` 缺失 / `2` / `"1"` / `1.5` → `UnsupportedSchemaVersionError`（**§3.4 规则 7 守住** ✓）；`beats.beats` 空 / 非数字 → `PackageShapeError`；`choreo.fps ≤ 0` / `frame_count` 非非负整数 → `PackageShapeError`；`joint_names` 长度 ≠ 19 / 元素非字符串 → `PackageShapeError`；`track.kind` 非法 / `start_index` 负 → `PackageShapeError`；`beats[]` 非严格升序 → 硬校验 **⑤**；`eight_counts` 拍序号越界 → **⑩**；孤立成员 → **⑨**；覆盖记录指向不存在成员 → **⑪**；覆盖区间倒置 → **⑦**；`choreo.duration` 与 `frame_count ÷ fps` 不符 → **⑧**；`.bin` 长度不符 → `TrackDataError`（**§3.3 轨长公式守住** ✓）。

**B 组 —— schema 判非法、读包路径**静默穿过**（30 / 32 穿过）**：

| # | 非法值（schema 判非法） | 读包路径 | 下游会怎样（**不报错**） |
|---|---|---|---|
| B1 | `song` = `{}`（缺 `version_type`） | **穿过** | 产品端取 `song.version_type` → `undefined` → 版本徽章 / 文案空白 |
| B2 | `song.version_type` = `"bogus"`（不在 enum） | **穿过** | 枚举分支落空 → **默认分支**静默生效 |
| B3 | `source.license` = `"public-domain"`（不在 enum） | **穿过** | **权属状态显示错**（AGENTS §5.4「今天不记两年后补不上」） |
| B4 | `source.kind` = `"pirated"`（不在 enum） | **穿过** | 同上，来源类型错 |
| B5 | `source.url` = `"not a uri"`（不是 URI） | **穿过** | 链接不可点 / 指向别处 |
| B6 | `id` = `"not a valid id"`（不合 `^[a-z0-9_]+__…__edit[0-9]{2,}$`） | **穿过** | 素材名 / 缓存键 / 路由参数全错 |
| B7 | 未知顶层字段 | **穿过** | 无害（但 `additionalProperties: false` 的意图落空） |
| B8 | `joint_names` = **19 个任意名字**（如全是 `left_leg`） | **穿过** | **渲染器画出错的人**（关节名 → 索引的映射全乱） |
| B9 | `joint_names` **顺序颠倒**（hips ↔ spine）+ `joint_parents` = `{}` | **穿过** | 同上（**只有 `joint_parents` 在场时**才会被 ① 顺带发现） |
| B10 | `joint_names` **全是 `hips`**（重复） | **穿过** | 同上 |
| B11 | `joint_roles` **整个缺失** | **穿过** | **移动端小屏降级丢错关节**（AGENTS §3.2「降级依赖语义」） |
| B12 | `joint_roles.head` = `"leg"`（角色错） | **穿过** | 同上，**头部被当腿** → 降级裁错 |
| B13 | `joint_parents` = `{}`（空） | **穿过** | 父子关系丢失 → 骨架无层级 |
| B14 | `eight_counts[0]` **缺 `beat_start` / `beat_end`** | **穿过** | **8 拍编号 = `undefined` / NaN**（D6「拍序号 = `beats[]` 下标」失守） |
| B15 | `eight_counts` = `[{}]`（整条空） | **穿过** | 同上 |
| B16 | `eight_counts[0].index` = `0`（schema 要 ≥ 1） | **穿过** | **8 拍编号从 0 起** → 与教学口径（1 起）**整体错一位** |
| B17 | `eight_counts[0].start/end` = `"abc"`（字符串） | **穿过** | 区间文案 = `abc` |
| B18 | `beats.bpm` = `0`（schema 要 > 0） | **穿过** | **拍网格与声明 bpm 矛盾** → 节拍↔时间映射错 |
| B19 | `beats.bpm` = `-5` | **穿过** | 同上（更糟：负 bpm） |
| B20 | `beats.offset` = `-3`（schema 要 ≥ 0） | **穿过** | **拍时间整体前移** → 8 拍编号错位 |
| B21 | `beats[]` 含**负时间** | **穿过** | 同上 |
| B22 | `choreo.fps` = `30.5`（schema 要整数） | **穿过** | `duration` = 1.967…（非整帧） |
| B23 | `choreo.fps` = `100000`（schema 上限 240） | **穿过** | **`duration` = 0.0006 s → 播放器几乎立刻结束 → 画面全空** |
| B24 | `choreo.duration` = `"abc"`（字符串） | **穿过** | `Material.duration` 对（按 fps 算），但 **`pkg.choreo.duration` 是字符串** → 谁读它谁 NaN |
| B25 | `stage_rotation` = `"abc"`（非数字） | **穿过** | **`Material.stageRotation` = `"abc"`**（类型声明是 `number`）→ 溯源 / 换算 NaN |
| B26 | `track.data` = `"../../evil.bin"`（路径穿越）**并提供对应 buffer** | **穿过** | **包外路径被原样接受** → 取到包外的字节（由取数层决定要不要拼 URL） |
| B27 | `track.data` = `"https://evil.example/x.bin"`（绝对 URL） | **穿过**（无 buffer 时才被 `TrackDataError` 顺带挡住） | 同上 |
| B28 | `facing_overrides[0].reason` = `"bogus"`（不在 enum） | **穿过** | **T06 的覆盖记录类型失真**（`manual_flip` / `manual_point` / `temporal_disambig` 三态分不开） |
| B29 | `facing_overrides[0]` **缺 `start` / `end`** | **穿过** | **不变式 ⑧「按记录跳过被覆盖区间」的区间是 `undefined`** → **该跳的帧没跳 / 跳错** |
| B30 | `choreo.members[0].name` = `5`（非字符串） | **穿过** | 队形图上的名字 = `5` |
| B31 | `choreo.formation_events[0].t` = `"x"` | **穿过** | 队形变化点时间排序乱 |

> **诚实登记（重要）**：B 组的**全部**取值**都会被导入边界的 ajv 拒收**（`parseMaterial` → `SchemaValidationError`）——
> 我逐条对照了 `schema/material.schema.json` 的对应约束（enum / `minimum` / `exclusiveMinimum` / `pattern` / `required` / `prefixItems`）。
> → **「产品端从 CDN 读到一个**没走过导入边界**的包」是这套设计的前提**（`read.ts` 文件头也这么写）。
> **但前提一旦不成立（手改包 / CDN 被改 / 旧工具产出 / 产品端自己按 URL 读包），后果是「错误数据 + 不报错」**，
> 而**类型系统此时还告诉下游「这是一个合法的 v1 包」**（`Material.pkg: V1`）→ 这就是 **Z1**。

### 0.21 第二十七轮的**施工指令**（**本轮结论段**）

> ## ✅ 通过，允许进入下一棒：**T06**
>
> **理由**：本批 **Y1 / Y3 / Y4 / Y5 / Y6 / Y7 / Y8 = 真闭环**（我自己翻转探针全红）；**Y2 的结构与运行期都成立**
> （`core/model` 运行期 ajv 实例 **0**，正控 `core/index` 为 **9**）；**契约零变化**（schema 未动 / 生成物未手改 / `schema_version` 未递增）；
> **门禁 19 步 = 16 通过 / 3 跳过 / 0 失败**，与声明**逐字一致**；**T06 的派活口径已写死且可执行**（计划 §4.4 `:1018-1023` + 附录 B **T06** `:2316-2322`，
> 门禁 ⑭ 第 ③ 条**实测能红**）。
>
> **不阻塞 T06，但必须在 T08 开工前清掉的 2 个 P2**（**T08 = player / 产品端真正消费 `readMaterial` 的那一棒**）：
> **Z1**（读包路径的收窄子集未登记 + `Material.pkg` 的类型承诺）· **Z2**（门禁 ⑭ 漏 `require()` 风格）—— 落点见 **§5B**。
>
> **T06 的两条验收条件**（**开工即可，验收前必须满足**）：见 **§7B**。

| 项 | 判定 | 理由 |
|---|---|---|
| **T05** | ✅ **通过** | 本批是**整改批**，未触碰 T05 的交付面（stride 常量 / 两种视图 / `parseV1` / 往返等价 / ① ~ ⑫ 反例分型 / 先 ajv 后 12 条）；**12 条硬校验与轨长校验仍只有一份实现**（`read.ts` 的 `runHardChecks` / `buildTracks`，`parser.ts` **无副本** ✓）；T05 的验收判据**未被回退** |
| **T06** | 🚧 **有条件通过（可以开工）** | 条件 **C1 / C2**（§7B）。C1 = **朝向原语必须住在 `core/model`**（口径**已写死**、门禁**已实测能红**）；C2 = `recordFacingOverride` 写出的覆盖记录**字段必须齐全**（读包路径只查 ⑦⑪，**不查** `reason` 枚举与 `start`/`end` 是否存在 → **Z1** 的 B28 / B29） |
| **T07** | 🚧 **有条件通过（按序可开工）** | 本轮**无一条 Z 落在 T07 面上**；条件 = fixture 必须**经导入边界（`parseMaterial`）校验入库**（T07 既有判据），且**不得**用「读包路径能读」当作「包合法」的证据（**Z1**） |
| **T08 / T09** | 🚧 **必须先清 Z1 / Z2**（另加 Z3 / Z4 / Z9 的登记） | T08 是**真正消费 `readMaterial` 的那一棒** → **Z1 的收窄子集必须先登记并补齐**；T08 之后 ajv 才会真的进移动端 bundle → **Z2 的 `require()` 漏检必须先补** |
| **R1 ~ R21** | ✅ **一条未动** | `AGENTS.md` **未出现在本提交的改动清单里**；`schema/material.schema.json` **0 行改动** → 契约的**约束集合零变化**；`schema_version` 未递增（v1 未发布，§3.4 规则 2 允许） |

### 0.22 实施方实施记录（第二十七轮 · 2026-12-26 · **T06 的实施**）

> **本节由实施方写入**：审计方写的**判定原文一律未改**（§2B 的 **Z1 ~ Z9** 原文保留；§4.0B 台账的
> **状态列也未改** —— 「T06 🚧 有条件通过」是**审计方的判定**，**不是实施方能自己改成「✅ 通过」的东西**）。
> 实施依据 = 本文件 **§7B**（派活口径 + 验收判据）；**只推进 T06**，**未推进 T07 及以后**。
>
> ⚠️ **本轮不动数据契约的字段集** → **不递增 `schema_version`**（v1 尚未发布，`AGENTS.md` §3.4 规则 2）
> → **§11 的红线顺序不触发**（既未改 R1 ~ R21，也未改 §3 的字段集）。
> 判据：本轮**只新增「朝向原语」与「覆盖记录登记口」**，**没有新增 / 删除 / 改语义任何包内字段**
> （`schema/material.schema.json` **未动**，生成物**未重生成**）。

| # | 条件 / 判据 | 实施方落点 | 自检结果（**实测**） |
|---|---|---|---|
| **C1** | 朝向原语必须住在**无 ajv 的子路径** | **新** `packages/material/src/core/facing.ts`（7 个原语 + 区间操作）+ **`core/model.ts`** 加 `export * from './facing.js'` | 门禁 ⑭ ③ 实测**绿**：「朝向原语都有无 ajv 的家」；`core/model` 的可达集 = **7 个模块**（新增 `core/facing.ts`），**不含 ajv / schema JSON** ✓。**注意口径**：口径是「**不得只**住在带 ajv 的入口」→ `core/index.ts` 仍 `export * from './model.js'`（名字顺带出现**不是**问题） |
| **C2** | `recordFacingOverride` 写出的覆盖记录**字段必须齐全** | `core/read.ts` 的 `buildAnnotations()`（登记口 = **包内 `annotations.facing_overrides` 的同一个数组对象**）+ `core/facing.ts` 的 `appendFacingOverride()`（**帧 → 秒的换算只在这一处**） | **四条反例各一条**：缺 `start` / 缺 `end` / `reason` 不在 enum / 缺 `member_id` → **在 `parseMaterial` 上被 ajv 拒收**（`SchemaValidationError`，断言**错误类型 + 字段路径 + 消息片段**，不是「抛了就算」）；另加「`recordFacingOverride` 写出的记录**四字段齐全**」的正例断言 |
| **判据 ②** | 8 个扇区边界各一条单测，断言**具体点位** | `packages/material/test/facing.test.ts`（**8 条**，各断言**具体点位** + 序号） | **翻转实测**：把 `facingIndex` 改成「**弧度域 + naive round**」→ **5 条变红**（4 个边界 + 「8 个边界各不相同」）→ 证明这批用例**真的能证伪** |
| **判据 ③** | 登记能被 `readMaterial` 读回且**在包内可识别** | 同上 | 单测断言 `material.pkg.annotations.facing_overrides` 里查得到 `member_id` / `start`（秒）/ `end`（秒）/ `reason` ✓ |
| **判据 ④** | `swapLeftRight` 断言**右手系手性** + **没有**新增覆盖记录 | 单测：造一份「**左右标签认反**」的 full 轨（`l_` 槽位存真右、`r_` 槽位存真左、朝向 π）→ 交换后断言 `r_wrist.x < 0` / `l_wrist.x > 0` / `facing ≈ 0`，并断言**不变式 ⑧**（`cross(l_shoulder − r_shoulder, up) == (sin f, 0, cos f)`）**仍成立** | **翻转实测 2 条**：不同步 `facing += π` → **2 条变红**；多登记一条覆盖记录 → **1 条变红** ✓ |
| **判据 ⑤** | ⚠️ **新增测试后必须同步 `scripts/gate-baseline.json`** | 基线更新：`@material/material` **4 → 5** 个测试文件、**41 → 81** 个用例（`tool-web` 不变：1 文件 / 7 用例） | 门禁「TS 单测」步实测**绿**（「2 个包，共 6 个测试文件 / 88 个用例，**与基线一致**」）✓。**这条耦合已写进计划附录 B 的 T06 条目**，后续批次照办 |
| **判据 ⑥** | **数据契约零变化** | `schema/material.schema.json` **未动**、生成物**未重生成**、`schema_version` **未递增** | 门禁 ④「生成物与仓库一致」**通过**（实跑即证）✓；**§11 红线顺序不触发** ✓ |
| **门禁** | 19 步全绿 | — | **19 步 = 16 通过 / 3 跳过 / 0 失败** ✓（3 个跳过项与之前**完全相同**：门禁 ① 视觉回归 / ② 跨宿主 parity / ③ 线上渲染器校验；**无新增跳过项**） |

**新增的台账耦合（写给下一棒）**

| # | 耦合 | 说明 |
|---|---|---|
| 1 | **新增 TS 测试 → 必须同批更新 `scripts/gate-baseline.json`** | 基线是**逐包**比「测试文件数 + 用例数」：少了 = 测试被删（红），多了 = 基线过期（红）→ **任何新测试文件都要同批登记** |
| 2 | **朝向原语必须是 `core/model` 可达集里的**顶层导出名** | 门禁 ⑭ ③ 按**顶层导出名**核对 → 只写在**接口里的方法名**静态扫描**看不见** → 这 7 个原语在 `facing.ts` 里是**顶层自由函数**，视图上的同名方法是**薄委托** |
| 3 | **`RootTrackView` 也要有 `recordFacingOverride`** | root 轨的 `flipFacing` **同样要自动登记**（覆盖记录**按成员**）→ 登记能力必须在 root 轨上（`实施方案.md` §4.2 已同批补上） |

> 📌 **未推进 T07 及以后**：fixture 本体（T07）/ player（T08）/ `renderAt`（T09）/ 视觉基线（T10）**均未开始**。
>
> 📌 **未做与未验证**（如实登记）：
> · **审计 Z1 / Z2 本轮未清**（第二十七轮的 2 个 P2）—— **Z2**（门禁 ⑭ 不认识 `require()` 风格）那条洞**仍在**，
>   本轮**没有**用 `require()`；**Z1**（读包路径的收窄子集未登记 + `Material.pkg` 的类型承诺）同样未清
>   → **T08 开工前必须清**（§5B）；
> · **产品端 bundle 体积仍未实测**（`web/` 尚不存在）→ 「ajv 不进移动端」仍是**结构保证**，**不是**体积实测；
> · **不变式 ⑧ 的「按覆盖记录跳过被覆盖区间」那一半尚未实现**（属 T08 / T10）—— 本轮只保证
>   「**交换不破坏它**」与「**覆盖能被登记**」；
> · `normalizeFacing` 的**极端大角度**（如 1e9 弧度）**未做专门测试**（边界值 ±π 已由单测守住）。

### 0.23 第二十八轮的**结论与施工指令**（**本轮结论段**）

> ## ✅ 通过，允许进入下一棒：**T07**
>
> **本轮审计对象**：提交 `69fcafe`（2026-12-26，`feat: T06 落地 @material/core 朝向原语`）—— **11 个文件 / +1112 −22**（父提交 = `35ac073` 第二十七轮审计报告）。
> **审计基准**：第二十七轮 `AUDIT.md` 的 **§7B**（派活口径 + 六条验收判据 + C1 / C2）+ `AGENTS.md` **§3.1 / §3.3 / §3.4 / §3.5 / §4 / §8 / §9 / §11** + `实施方案.md` **§3.2 / §4.2** + `后台工具实施计划.md` **§4.4 / 附录 B** + `schema/material.schema.json` + `scripts/check.mjs`。
> **审计日期**：2026-12-26 · **状态**：只写入本文件 + **因审计动作而过期的指针**（README 的「最新轮次」一行）；**未改任何实现代码 / schema / 规格正文**；探针与临时改动**已全部还原**（§3C 有实测）。

| 任务 | 结论 | 依据 |
|---|---|---|
| **T06** | ✅ **通过** | 六条验收判据 + C1 / C2 **逐条实测达标**（§0.24.1）；4 个变异探针**全部按预期变红**（§0.24.2）；契约零变化**实测 0 行 diff**（schema / 两个生成物 / `AGENTS.md`）；**新发现 1 个 P2 + 4 个 P3**（AA1 ~ AA5），**无一条落在 T06 的交付面上** —— AA1 是**规格层的无条件断言**（§4.2）在本批第一次变成运行期代码时暴露，**不构成 T06 的交付缺口**，但**必须在 T08 开工前清** |
| **T07** | 🚀 **可以开工**（带边界建议，§7C） | 本轮**无一条 AA 落在 fixture 本体上**；fixture 规格 §7.2 钉的 facing = 0 / π 都是**扇区中心**（浮点安全 ✓）；条件 = **必须经导入边界（`parseMaterial`）校验入库** + **新增测试必须同步 `scripts/gate-baseline.json`**（本批新增的耦合，已写进附录 B 的 T06 条目 ✓） |
| **T08 / T09** | 🚧 **仍被阻塞** | **Z1 / Z2 本轮实测仍在**（Z2：门禁 ⑭ 仍不认识 `require()` 风格；Z1：读包路径的收窄子集仍未登记）→ **T08 = 真正消费 `readMaterial` 的那一棒**，前置未清；**外加 AA1**（T08 正是「写 8 点离散覆盖 UI」的那一批 → 精度口径必须在它之前钉死） |

**本轮新发现汇总（AA1 ~ AA5）**：

| # | 级别 | 一句话 | 阻塞？ |
|---|---|---|---|
| **AA1** | **P2** | `facingIndex` 的「8 个边界全部命中」**只在双精度输入上成立** —— `.bin` 的 **float32 落盘**让 **4/8** 个边界落进相邻扇区（**不报错**） | **不阻塞 T07**（fixture 的 facing 是扇区中心）；**必须在 T08 开工前清** |
| **AA2** | P3 | 运行时 `annotations` **恒存在**（空数组）→ 导出的 `package.json` **凭空多一个 `annotations` 块**（「数据契约零变化」在**形状**层不成立） | 不阻塞 |
| **AA3** | P3 | 本批把 **4 个内部辅助**导出成公共 API（`normalizeFacing` / `checkFacingFrameRange` / `appendFacingOverride` / `FacingOverrideReason`），**未登记**进 §4.2 的导出面清单（**Z9 同族，且扩大了那个面**） | 不阻塞 |
| **AA4** | P3 | `TrackContext` 让**帧率**与**登记口**变成调用方可任意指定的**公开构造参数** → 登记可落进**脱离包**的数组（包内不可识别，**不报错**） | 不阻塞 |
| **AA5** | P3 | `checkFacingFrameRange` 允许**零长度区间**（`start == end`）→ 登记一条**什么都不覆盖**的记录 | 不阻塞 |

> **0 个 P0 / 0 个 P1 / 1 个 P2 / 4 个 P3**。**没有一条阻塞 T06 转正，也没有一条阻塞 T07 开工。**

### 0.24 第二十八轮**判据核对表**（逐条实测 · **不采信实施方的「全部达成」**）

#### 0.24.1 第二十七轮 §7B 的**六条验收判据 + C1 / C2**（实施方声称「全部达成」）

| # | 判据（原文口径） | 我的实测方法 | 观察 | 判定 |
|---|---|---|---|---|
| **①** | 门禁 **19 步全绿** | `node scripts/check.mjs`（我自己跑） | **19 步 = 16 通过 / 3 跳过 / 0 失败**，`EXIT=0`；3 个跳过项**都打印了原因**（① 视觉回归 / ② parity / ③ 线上渲染器 —— 都是「尚未落地」的条件门禁） | ✅ **通过** |
| **②** | `facingIndex` 的 **8 个边界各一条单测**，断言**具体点位** | 读 `facing.test.ts:107-132` + 自己重算 8 个边界 | 单测 8 条 + 「8 个点位各不相同」1 条 = **9 条**；断言的是**具体点位**（不是「≠ undefined」）✓；我独立重算（双精度）**8/8 命中** | ⚠️ **有条件通过**（**双精度**输入 8/8 ✓；**落盘 float32** 输入 **4/8 翻转** → **AA1**） |
| **③** | `flipFacing` / `recordFacingOverride` 的登记**能被 `readMaterial` 读回**且**在包内可识别** | 探针 P3.2 | 登记后 `pkg.annotations.facing_overrides` = `annotations.facing_overrides` = **同一个数组对象** ✓；入参包**未被就地改写** ✓；秒值 × fps **精确还原**帧区间（10 → 0.3333…、20 → 0.6666…）✓ | ✅ **通过** |
| **④** | `swapLeftRight` 的单测断言 `r_wrist.x < 0` / `l_wrist.x > 0` / `facing ≈ 0` | 读单测 + 探针 P7.1 | 手性断言**在单测里** ✓；我的探针另验**置信度也跟着换**（0.9/0.1 → 0.1/0.9）✓、**facing 同步**（π → ~0）✓、**不登记** ✓、**不变式 ⑧ 仍成立** ✓ | ✅ **通过** |
| **⑤** | 新增测试后**必须同步** `scripts/gate-baseline.json` | 读基线 + 跑门禁 | 基线 = `@material/material` **5 文件 / 81 例**、`tool-web` **1 文件 / 7 例**；门禁实测「**与基线一致**」✓；**耦合已写进计划附录 B 的 T06 条目** ✓（「⚠️ **新增测试必须同批更新 `scripts/gate-baseline.json`** … **这是本批新增的耦合，后续批次照此办理**」） | ✅ **通过** |
| **⑥** | **数据契约零变化**（schema 不动 / 生成物不重生成 / `schema_version` 不递增） | `git diff 35ac073..69fcafe --stat -- schema/ 生成物/ AGENTS.md` | **0 行 diff**（schema / `material.types.ts` / `material_models.py` / `AGENTS.md` 全部未动）✓；`schema_version` 未递增 ✓；§11 红线顺序不触发 ✓ | ✅ **通过**（**但见 AA2**：**导出物的形状**变了 → 判据 ⑥ 的**措辞**被窄读时会有歧义） |
| **C1** | 朝向原语**必须住在无 ajv 的子路径**（`core/model`） | **翻转探针**：把 `facingIndex` 从 `core/model.ts` 摘掉、只从 `core/index.ts` 导出 → 跑门禁 | 门禁 **红**：`[失败] 朝向原语只住在**带 ajv 的入口**（packages/material/src/core/index.ts）上：facingIndex` ✓，`EXIT=1` ✓；**口径一致**：判据是「**不得只**住在带 ajv 的入口」，**不是**「名字不许出现在 `core/index.ts`」—— 当前 `core/index.ts` 的 `export * from './model.js'` 让 8 个名字**顺带出现**，门禁**不报** ✓ | ✅ **通过**（口径与判据**一致**，无「判据写歪」） |
| **C2** | `recordFacingOverride` 写出的记录**四字段齐全**；缺 `start`/`end`/`member_id`/`reason` 不在 enum → **被拒** | **独立复核**（探针 P5，不复用实施方的用例）：四条反例各跑一次 `parseMaterial` | 四条**全部** `SchemaValidationError`，且**字段路径精确**：`/annotations/facing_overrides/0/start :: must have required property 'start'` / `…/end` / `…/member_id` / `…/reason :: must be equal to one of the allowed values` ✓；**不是「抛了就算」** ✓；正例侧：`recordFacingOverride` 写出的记录 = `{member_id, start, end, reason}` **四字段齐全**、`start`/`end` 是**秒** ✓ | ✅ **通过** |

#### 0.24.2 本轮**必查清单**（逐条实测）

| # | 必查项 | 实测方法 | 观察 | 判定 |
|---|---|---|---|---|
| 1 | `facingIndex` 的**计算域**与**边界归属** | 纯数值探针（node）+ 对照 §4.2 的 8 个边界期望值 | **度域 + floor**（非 naive round、非弧度域）✓；双精度 8/8 命中 ✓；**落盘 float32 后 4/8 翻转** → **AA1** | ⚠️ **有洞（AA1）** |
| 2 | **舞者口径**（0°→1 点 / +90°→7 点 / −90°→3 点 / 180°→5 点） | 数值探针 + 单测 | 全部命中 ✓；`FACING_8_LABELS` = `['1点'…'8点']`，**顺时针递增**、**idx 0 → 1 点** ✓；标签表与 §4.2 的方位表（3 点 = 右手 / 7 点 = 左手）**一致** ✓ | ✅ **通过** |
| 3 | `facingToPoints` 的**唯一实现路径**（G5） | 全仓 grep（ts / tsx / js / mjs / py） | 全仓**只有一处**角度→文案实现（`facing.ts:76-84`）✓；`facingToPoints(r) === FACING_8_LABELS[facingIndex(r)]` 在 **100000** 个随机角上 **0 违反** ✓；player / tool 仍是**空壳**（无第二条路径）✓ | ✅ **通过** |
| 4 | `flipFacing`：区间内 `+= π` 且归一化到 (−π, π]、关节坐标不动、**自动登记**、区间外不动、**开区间** | 单测 + 探针 P6.1 | 区间内翻转 ✓、坐标不动 ✓、自动登记 `manual_flip` ✓、**第 20 帧未翻转**（开区间）✓、记录秒值 × fps **精确**还原 ✓ | ✅ **通过** |
| 5 | `recordFacingOverride`：四字段齐全、`start`/`end` 是秒、`member_id` 对应真实成员、`reason` 只用三值、**按成员** | 单测 + 探针 P4.1 | 四字段齐全 ✓、秒 ✓；`reason` 类型**从生成物推导**（`FacingOverride['reason']` → `"manual_flip" | "manual_point" | "temporal_disambig"`）→ **与 schema 同源** ✓（不是两处各写一份）；**多成员不串**（center 的记录是 center、left 的是 left ✓）✓ | ✅ **通过** |
| 6 | 登记**能读回**且**包内可识别**；**输入包不被就地改写** | 探针 P3.1 / P3.2 | `pkg.annotations === annotations`（同一对象）✓；**入参对象前后 JSON 相同**（`false` = 未被改）✓ | ✅ **通过** |
| 7 | `swapLeftRight` 三件事：交换**槽位值**（含置信度）、同步 `facing += π`、**不登记**；手性断言；不变式 ⑧ 仍成立 | 探针 P7.1 | 坐标交换 ✓、**置信度交换** ✓、facing 同步 ✓、**新增登记数 = 0** ✓、手性（`r_wrist.x < 0`、`l_wrist.x > 0`、`facing ≈ 0`）✓、不变式 ⑧ ✓ | ✅ **通过** |
| 8 | `setFacing` **不自动登记**；8 点离散覆盖 = 逐帧 `setFacing` + **一次** `recordFacingOverride(…,'manual_point')` | 单测 + 读实现 | `setFacing` 不登记 ✓；离散覆盖形态 = 逐帧 + 一次登记（**只登记一条**）✓；口径与计划 **H12** 的统一措辞**一致** ✓ | ✅ **通过** |
| 9 | **C2 的两条反例**（缺 `start` / 缺 `end` / `reason` 不在 enum / 缺 `member_id`）→ 在 `parseMaterial` 上被拒（**类型 + 精确字段路径**） | 探针 P5 | 4/4 被拒，类型 = `SchemaValidationError`，路径**精确到字段** ✓（另补测：`start` 为负 → ajv `must be >= 0` ✓；`member_id` 指向不存在的成员 → `HardCheckError`（⑪）✓） | ✅ **通过** |
| 10 | 门禁 ⑭ ③ **真的守住 C1**，且**判据与口径一致** | 翻转探针（把 `facingIndex` 只放进 `core/index.ts`） | 门禁**红** + 报错文案**正是**「只住在带 ajv 的入口」✓；正常态（名字**顺带**出现在 `core/index.ts`）**不报** ✓ → 判据**没写歪** | ✅ **通过** |
| 11 | 门禁与基线：自己跑 19 步；核对 5/81 与 1/7；**新增测试同步基线**这条耦合**有没有写进附录 B 的 T06 条目** | 跑门禁 + 读基线 + 读附录 B | 19 步 = 16/3/0 ✓；基线 5/81 + 1/7 与实测**一致** ✓；耦合**已写进**附录 B 的 T06 条目 ✓ | ✅ **通过** |
| 12 | 契约与 §11：schema **0 行** diff、生成物**未**手改、`schema_version` 未递增、R1~R21 未动、`AGENTS.md` 未改 | `git diff 35ac073..69fcafe --stat` | schema / 两个生成物 / `AGENTS.md` **全部 0 行** ✓；R1~R21 **未动** ✓；§11 顺序不触发 ✓ | ✅ **通过** |
| 13 | 本批**新引入**的问题面 | 见 §0.26 / §0.27 / §2C | `TrackContext` → **AA4**；`annotations` 恒存在 → **AA2**；登记口**与别的成员串** → **未串** ✓（探针 P4.1）；内部辅助**导出成公共 API** → **AA3**；`FacingOverrideReason` 与 schema enum **同源** ✓（从生成物推导） | ⚠️ **3 条 P3（AA2 ~ AA4）+ 1 条 P2（AA1）** |

### 0.25 实施方声明 vs 本轮实测（**真达标 / 过度声称**）

| 实施方声明（`AUDIT.md` §0.22） | 本轮实测 | 结论 |
|---|---|---|
| 「新增 `facing.ts`：7 个原语 + 区间操作」 | 实际导出 **12 个名字**（含 `normalizeFacing` / `checkFacingFrameRange` / `appendFacingOverride` / `FacingOverrideReason`） | ⚠️ **过度声称**（对外导出面**比说的多 4 个**）→ **AA3** |
| 「`core/model.ts` 加 `export * from './facing.js'` → **7 个原语落在无 ajv 子路径**（条件 C1）」 | 门禁 ⑭ ③ 绿 ✓；翻转探针**能红** ✓；可达集 = **7 个模块**、不含 ajv / schema JSON ✓ | ✅ **真达标** |
| 「`facingIndex` = 度域 + floor（**8 个扇区边界实测 8/8 命中**）」 | 双精度 **8/8** ✓；**落盘 float32 后 4/8 翻转** | ⚠️ **过度声称**（**漏了「输入是双精度」这个前提**）→ **AA1** |
| 「8 点方位 = 舞者口径（3 点 = 右手 / 7 点 = 左手）」 | 0°→1 点 / +90°→7 点 / −90°→3 点 / 180°→5 点 **全中** ✓ | ✅ **真达标** |
| 「`flipFacing` 自动登记 `manual_flip`」；「`recordFacingOverride` 四字段齐全（帧→秒换算只在一处）」；「`swapLeftRight` = 交换 l_/r_ 槽位值 + facing += π，不登记」 | 逐条实测**全中** ✓（秒值 × fps 精确还原 ✓、置信度也换 ✓、不登记 ✓） | ✅ **真达标** |
| 「登记口 = 包内 `annotations.facing_overrides` 的**同一个数组对象**（复制一份，**不就地改写输入包**）」 | 同一对象 ✓；**入参未被改写** ✓ | ✅ **真达标** |
| 「新增 40 例；合计 **5 文件 / 81 例**；`tool-web` **1 文件 / 7 例**」 | 5 文件 / 81 例 ✓、1 / 7 ✓（门禁实测「与基线一致」） | ✅ **真达标** |
| 「4 个变异探针各自让单测变红」 | **M1** 弧度域 naive round → **5 条红** ✓；**M2** 不同步 `facing += π` → **2 条红** ✓；**M3** 不登记 → **2 条红** ✓；**M4** 多登记 → **3 条红** ✓ | ✅ **真达标**（四个**都**复现） |
| 「**数据契约零变化** → schema 未动、生成物未重生成、`schema_version` 未递增」 | schema / 生成物 / `AGENTS.md` **0 行 diff** ✓；但**导出物的形状**变了（`annotations` 恒存在 → 凭空多一个块） | ⚠️ **窄真宽假**（**schema 层**成立；**包形状层**不成立）→ **AA2** |
| 「§7B 的**六条验收判据 + C1 / C2 全部达成**」 | 6 条中 **5 条完全达成**、**判据 ② 有条件达成**（AA1）；C1 / C2 **完全达成** ✓ | ⚠️ **过度声称 1 处**（判据 ② 的「8/8 命中」是**有条件**的） |

### 0.26 **角度域核查**（facing 域 vs θ_cw 域：代码 / 注释 / 规格三处）

| 位置 | 用的是哪个域 | 是否一致 |
|---|---|---|
| **代码** `facing.ts:61-64` | `deg = facing*180/π`（**弧度→度**）→ `tcw = ((-deg%360)+360)%360`（**顺时针角 θ_cw**）→ `floor((tcw+22.5)/45)%8` | ✅ **一致**（两行相邻、域切换**就地**发生，注释写明「顺时针角，落在 [0, 360)」） |
| **注释** `facing.ts` 的 `facingIndex` 文档 | `@param facing 朝向角（**弧度**，绕 Y 轴；0 = +Z，正值 = **俯视逆时针**）` | ✅ **一致**（**没有**把 θ_cw 的「顺时针」写成 facing 的属性） |
| **注释** `facing.ts:170-176` `appendFacingOverride` / `checkFacingFrameRange` | 只谈**帧 ↔ 秒**与**开区间**，不涉及角度域 | ✅ **无混写** |
| **规格** `实施方案.md` §4.2「扇区归属」 | 区间写在 **θ_cw** 上（1 点 `[-22.5°, +22.5°)` …），并**显式**给出 `θ_cw = normalize(−facing)` + **facing 域**的 8 个边界期望值 | ✅ **一致**（两域**都**写出来了，且**推导**在案 → 实施者不会读反） |
| **规格** `实施方案.md` §4.2「方位表」 | 用**世界方向**（+Z / −X / +X …）与**图上位置**描述，与 facing 域**不冲突** | ✅ **一致** |
| **单测** `facing.test.ts:107-132` | 用 **facing 域**表达 8 个边界（+22.5° → 1 点 / −22.5° → 2 点 …） | ✅ **与 §4.2 的 facing 域期望值逐字一致** |

> **结论：代码 / 注释 / 规格 / 单测四处**没有把两个域**混着写** ✓ —— **本项无发现**。
> ⚠️ **唯一需要盯住的不是「混写」，而是「同一个值在两个域里的边界归属是镜像的」**：θ_cw 的 `337.5°`（= facing `+22.5°`）属于 **1 点**，而 θ_cw 的 `22.5°`（= facing `−22.5°`）属于 **2 点** —— 这**不是**同一个边界，**方向相反**。§4.2 已把两个符号各自的期望值写进断言 ✓，本轮实测**没有**把某条边界判反。

### 0.27 **序列化往返等价** 与 **导出物形状**（本轮实测）

| 探针 | 结果 | 判定 |
|---|---|---|
| **P2.2** `parseMaterial(serializeMaterial(m).pkg, …)` 的 `pkg` 与 `m.pkg` **JSON 相同** | `true` | ✅ **T05 的往返等价仍成立** |
| **P2.1** 原包**没有** `annotations` → 序列化后 | **凭空多出** `annotations: {"facing_overrides": []}`；原包与序列化结果 **JSON 逐字相同 = false** | ⚠️ **AA2** |
| **P2.3** 序列化产物**重新导入** | **不抛**（schema 的 `facing_overrides` **无 `minItems`** → 空数组合法） | ✅ **不是 P1**（不产出非法包） |
| **P2.4** 原包**有** `annotations` → 序列化后 | JSON 逐字相同 = `true` | ✅ 增量场景无损 |
| **P3.1 / P3.2** 输入包**被就地改写**？ | `false`（读包后、登记后都**未改**） | ✅ **不脏输入** |

> **一句话**：**「往返等价」这条 T05 的验收点仍成立** ✓；但「数据契约零变化」这句话**在包的形状层不成立** —— 读包之后 `annotations` **恒存在**，导出的 `package.json` 永远多一个 `annotations` 块（**P3**）。

### 0.28 第二十九轮的**结论与施工指令**（**本轮结论段**）

> ✅ **施工指令：T07「✅ 通过」；下一棒 = 「整改批次」（清 Z1 / Z2 / AA1 + AB1 ~ AB6）；整改批次通过并经复审后 → T08 可以开工。**
>
> **本轮实测**（**不采信实施方「✅ T07 实施记录」里的任何 ✅ 标记**，全部自己跑）：
> · **产物真实性**：4 个 fixture 的 `package.json` / `fixture-meta.json` / `motion/*.bin` **我自己从仓里读**；`git ls-files` 可见 **5 个 `.bin`**；`git check-ignore -v` **不命中**（退出码 1）→ **真入库** ✓；
> · **字节层复算**（我自己写的独立分析器，**不 import 项目代码**、只按 fixtures README §3 的布局解）：`bytes == frames × stride × 4` **5/5 成立**（924 / 36 960 / 1 440 / 1 440 / 18 480）；full 轨 stride **77**、root 轨 stride **3** ✓；little-endian float32 解出的值合理（髋高 0.95 / 脚尖 0.00 / `l_shoulder.x` = +0.18）→ **字节序正确** ✓；
> · **手性**：`l_*` 的 x **恒 > 0**、`r_*` 的 x **恒 < 0**、双肩**严格同 y 同 z** —— **0 例外** ✓；`hips` **从不在原点**（`v1-full` center 的 `hips.z` = 0.40 → 走位进了世界坐标）✓；
> · **接地**：逐帧 `min(y(l_ankle), y(r_ankle), y(l_toe), y(r_toe))` = **0.000000**，且 **min = max**（不只是「至少一帧 ≈ 0」）✓；
> · **不变式 ⑧**：逐帧 `normalize(cross(l_shoulder − r_shoulder, up))` vs `(sin(facing), 0, cos(facing))` —— **违例帧恰为 `v1-full` center 的第 30 ~ 44 帧（共 15 帧）**，其余 **105 帧全部成立** ✓；覆盖区间 `[start×fps, end×fps)` = `[1.0×30, 1.5×30)` = **第 30 ~ 44 帧**（**帧 45 不在内**）✓；
> · **帧 29 / 45 必被检查**：把生成器的覆盖区间改成**闭区间** → 重生成 → 跑单测 → **2 条变红**（覆盖率 105 → 104 / 帧 45 被误跳）✓；
> · **`facing` 不落边界**：落盘值只有 `0` 与 `π`，到扇区边界的距离 **22.5° = 0.3927 rad**（离 1e-3 阈值差 **392 倍**）✓；
> · **确定性**：`pnpm -F @material/material fixtures` **连跑两次** → `git status --porcelain` 与 `git diff --stat` **均空** ✓；重新生成的 5 个 `.bin` 与**已入库 blob** 的 `git hash-object` **逐一相同** ✓（另抽样 3 个 `package.json` + 1 个 `fixture-meta.json`）；
> · **两条读包路径**：我自己写的探针逐字段比对 `pkg` / `song` / `source` / `beats` / `choreo` / `annotations` / `derived` / `warnings` / `duration` / 每条轨 → **4/4 一致** ✓；
> · **反例**：我自己跑 4 条（删必填字段）→ 报错**带字段路径**（`/beats/beats` / `/choreo/frame_count` / `/choreo/tracks` / `/beats`）✓；`choreo.duration` 改错 → `HardCheckError` + 路径 `choreo.duration` + 清单编号 ⑧ ✓；
> · **门禁**：`node scripts/check.mjs` = **19 步 / 16 通过 / 3 跳过 / 0 失败**（退出码 0）✓；基线 **6 文件 / 124 用例** + tool-web **1 文件 / 7 用例** = **实测一致** ✓；
> · **契约**：`git diff 66ea6d2..d9152b4 -- schema/material.schema.json` = **0 行**；`AGENTS.md` / `scripts/generate-types.ts` / `scripts/generate-models.py` **0 行**；`schema_version` **未递增** ✓。
>
> **但有 1 个 P1 + 5 个 P3**，其中一条**决定「下一棒是整改批次而不是 T08」**：
> · **Z1 / Z2 / AA1 仍未清** —— 本提交**未碰 `packages/material/src/core` 与 `scripts/check.mjs`** → T08 仍被阻塞（与第二十八轮同）；
> · **AB1（P1）** —— fixture 的**行尾**与 git 的工作树判定**在 Windows 上打架**（详见 §2D）：**全新检出**（CRLF 工作树）→ **项目自己的单测红 1 条**（「逐字节一致」那条）；跑一次生成器（写 LF）→ 单测绿、但 `git status --porcelain` **报 8 个 M**（`git diff` 为空）；
> · **AB2 ~ AB6（P3）** —— 三角函数的**归约分支没被测到** / 覆盖区间**读侧语义不在 core** / `hip_height` **被写死** / `Date` 别名**其实无害（实施方过度声称）** / 假人偶**几何对称 → 镜像只能靠颜色**。

**放行判定**

| 项 | 判定 | 理由 |
|---|---|---|
| **T07** | ✅ **通过** | §7C.2 的**六条验收判据逐条实测达标**；**二进制逐字节独立复算全部成立**；**5 个变异探针全部复现**（8 / 3 / 3 / 2 红，我跑出的测试名与实施方的分解逐条对应）；**契约零变化**；**未越界**（未动 `src/core` / schema / 规格正文 / 视觉基线 / player） |
| **T08** | 🚧 **仍被阻塞** | **Z1 / Z2 / AA1 未清**（本提交未碰 `src/core` 与 `scripts/check.mjs`）→ **下一棒不是 T08** |
| **下一棒** | 🛠 **整改批次** | 范围与验收判据见 **§7D**（含 **AB1** —— 它必须在「CI diff 门禁 / 视觉基线」落地前清） |
| **R1 ~ R21** | ✅ **一条未动** | 本轮既未改红线条目，也未改 §3 的字段集（schema 0 行 diff、`schema_version` 未递增） |

### 0.29 第二十九轮**判据核对表**（逐条实测 · **不采信实施方的「✅ 全部达成」**）

| # | 判据 | 实测方法（**我自己跑**） | 观察 | 判定 |
|---|---|---|---|---|
| 1 | `.bin` **真入库** | `git ls-files` + `git check-ignore -v` + `git status --ignored` | 索引里 **5 个 `.bin`**；`check-ignore` **退出码 1**（不命中）；ignored 清单里无 `.bin` | ✅ |
| 2 | `bytes == frames × stride × 4` | 独立分析器逐文件核对 | 924 / 36 960 / 1 440 / 1 440 / 18 480 —— **5/5 成立** | ✅ |
| 3 | stride **77 / 3** | 同上 + 对照 `core/stride.ts` | full 轨全 77、root 轨全 3 | ✅ |
| 4 | little-endian float32 | `DataView.getFloat32(..., true)` 解码 | 髋高 0.95 / 脚尖 0.00 / `l_shoulder.x` = +0.18（大端会得到天文数字） | ✅ |
| 5 | meta 记 `scale`，且**只有 full 轨有** | 逐条比对 `meta.tracks` | full 轨 `scale: 1`；root 轨**无** `scale` 键 | ✅ |
| 6 | 确定性（连跑两次） | `pnpm -F @material/material fixtures` ×2 → `git status --porcelain` / `git diff --stat` | 两次**都空** | ⚠️ 见 **AB1**（判据口径） |
| 7 | 与**已入库 blob** 逐字节一致 | `git hash-object` vs `git rev-parse HEAD:<path>` | 抽样 9 个文件**全同** | ✅ |
| 8 | 生成器**无 `Math.random`** | 读源码 | 只有 LCG（`state = (state × A + C) mod 2^32`） | ✅ |
| 9 | 「**连 `Math.sin` 也不用**」的合理性 | 200 万点稠密网格比对 `dsin`/`dcos` 与 `Math.sin`/`Math.cos` | dsin 最大 **7.8e-16**、dcos 最大 **2.5e-15**；±π/2 / ±π / ±3π/2 / ±2π 处 **≤ 2.5e-16** → **无精度塌陷**；且 JS 规范对 `+ - * /`、`Math.floor`、`Math.round` 给**精确定义**（只有 `Math.sin` 一类才是实现相关的）→ 逐位一致**有理论保证** | ✅ 决定成立（注释口径 → **AB2**） |
| 10 | 手性：`l_*` x > 0 / `r_*` x < 0 | 逐帧逐关节 | **0 例外** | ✅ |
| 11 | 双肩**严格**关于 YZ 平面对称 | 逐帧比 y、z | asymY = **0**、asymZ = **0** | ✅ |
| 12 | `hips` **不在原点** + 关节坐标是**世界坐标** | 逐帧检查 `hips` | 从未在原点；`v1-full` center `hips.z` = 0.40（走位已进坐标） | ✅ |
| 13 | 接地：脚趾参考点、**恒 y = 0** | 逐帧 min / max | min = max = **0.000000** | ✅ |
| 14 | 不变式 ⑧ 逐帧 | 逐帧算 cross 与 facing | 违例帧**恰为** `v1-full` center 第 **30 ~ 44** 帧（15 帧）；其余 **105 帧**成立 | ✅ |
| 15 | 覆盖区间帧范围 = `[start×fps, end×fps)` | 由 `annotations.facing_overrides` 换算 + 逐帧对照 | `[1.0×30, 1.5×30)` = 第 **30 ~ 44** 帧；**帧 45 不在内** | ✅ |
| 16 | **帧 29 / 45 必被检查** | 把生成器覆盖区间改成闭区间 → 重生成 → 跑单测 | **2 条变红** | ✅ |
| 17 | `facing` 不落扇区边界 | 落盘值 + 度域边界距离 | 只有 `0` 与 `π`；到边界 **22.5° = 0.3927 rad** | ✅ |
| 18 | 字段表 vs 规格 §7.1 ~ §7.4 | 逐 fixture 对字段表 + 独立探针 | 4 个 fixture 的**必填项齐全**、**刻意缺省项**（v1-minimal 6 项 / v1-no-formation 6 项 / v1-empty 缺 `point_part`）**全部符合**；**没有「规格没有的字段」**（探针未替规格补字段） | ✅ |
| 19 | `license_evidence` 是**形状占位**、凭证实体**不入包** | 读包 + `git ls-files` | 路径 `license/authorization.eml`（ASCII）；**无** `license/` 目录入库 | ✅ |
| 20 | 两条读包路径**逐字段一致** | 自己的探针 | **4/4 一致** | ✅ |
| 21 | 反例**带字段路径** + 不替规格补字段 | 自己的探针（只删 fixture 自己字段表里有的字段） | 4 条路径全对；`duration` 改错 → `HardCheckError` + `choreo.duration` + ⑧ | ✅ |
| 22 | 空态语义 | `parseMaterial(v1-empty)` | 0 成员 / 0 帧 / **无 `motion/` 目录**；`beats.beats` 1 项、`downbeats` 1 项；解析期**不崩**、0 warning | ✅ |
| 23 | 门禁 19 步 + 基线 | `node scripts/check.mjs` + `pnpm test` | **16 / 3 / 0**；跳过项与之前**完全相同**且**每条打印原因**；基线 6/124 + 1/7 = 实测 | ✅ |
| 24 | 门禁 ① skip 是否合理 | 查 `packages/material/fixtures/__snapshots__/` | 目录不存在 → skip 原因打印正确（属 **T10**） | ✅ |
| 25 | 契约零变化 | `git diff 66ea6d2..d9152b4 -- schema/material.schema.json AGENTS.md scripts/generate-*` | **0 行**；`schema_version` 未递增 | ✅ |
| 26 | 「正对镜头的假人偶」够 T10 用 | 数据评估（几何 vs 颜色） | 3 帧静态、面朝镜头、`facing=0`、`+X` = 角色左手 → 相机在 +Z 时**左手必在画面右** ✓；但**几何完全对称** → 镜像**只能靠颜色** | ⚠️ **AB6** |
| 27 | `allowImportingTsExtensions` 是否掩盖类型问题 | 在 `src/core/stride.ts` 与 `fixtures/make-fixtures.ts` 各故意写错一处类型 → `tsc --noEmit` | 两次都**红**（退出码 1）→ **不掩盖**（该选项只放开「import 路径可带 `.ts` 后缀」） | ✅ |
| 28 | `release_date` 的 `Date` 类型 | 读生成物 + 编译探针 | 生成物里 `export type Date = string;` → `release_date?: Date` **就是 string**；`.getFullYear()` **编译期就红** → 类型与运行期**一致** | ⚠️ **非缺陷**（**AB4**） |
| 29 | 生成器 1074 行 + 自实现三角函数 = 过度设计？ | 评审 | **不是过度设计**（见第 9 行：JS 规范层面有理论保证）；复杂度**可接受**；缺的只是**断言覆盖**与**口径写实** | ✅（**AB2**） |
| 30 | 幂等判据在 **Windows** 上的表现 | ① 保持检出态（CRLF）→ `pnpm -F @material/material test`；② 跑一次生成器（LF）→ `git status --porcelain` / `git diff --exit-code` | ① **单测红 1 条**（「生成器的产出与仓库里已入库的产物逐字节一致」→ sha256 不等）；② `git status` 报 **8 个 M**、`git diff` **退出码 0** | ❌ **AB1（P1）** |

### 0.30 实施方声明 vs 本轮实测（**真达标 / 过度声称**）

| 实施方的声明（`后台工具实施计划.md`「✅ T07 实施记录」 / 附录 C） | 本轮实测 | 判定 |
|---|---|---|
| 生成器自带 LCG、**不用 `Math.random`**、**连 `Math.sin`/`Math.cos` 也不用** | 源码确认无 `Math.random`；稠密网格实测误差 ≤ 2.5e-15、**无塌陷**；决定有**规范层面的依据** | ✅ **真达标**（注释里的「截断误差 < 1e-15」口径要改 → **AB2**） |
| 4 个 fixture 全部落地 + `fixture-meta.json` + `.bin` **真入库** | `git ls-files` 5 个 `.bin`；`check-ignore` 不命中；字节数 / stride / 字节序全对 | ✅ **真达标** |
| 单测 **43 例**；`@material/material` **6 文件 / 124 例**；tool-web **1 文件 / 7 例** | 实测 **124 + 7**，与基线一致 | ✅ **真达标** |
| 不变式⑧ 逐帧成立（v1-full center 跳过 **[30,45)** → **105 帧**真被检查；帧 29 / 45 显式断言 | **我从 `.bin` 独立复算**：违例帧**恰为 30 ~ 44**（15 帧），其余 105 帧成立；闭区间实现 → **2 条变红** | ✅ **真达标** |
| 接地（脚趾参考点、**恒 y = 0**） | 每帧 min = max = **0** | ✅ **真达标** |
| 手性（`l_*` > 0 / `r_*` < 0、双肩**同 y 同 z**） | **0 例外** | ✅ **真达标** |
| **确定性**：连跑两次 `git diff --stat` 为空；生成器产出与入库二进制 **sha256 逐字节一致** | 内容 diff 与 blob 比对**都成立** ✓；但**全新 Windows 检出**上**项目自己的单测红 1 条**，跑一次生成器后工作树又**变脏**（8 个 M） | ⚠️ **过度声称 + 门禁假红** → **AB1（P1）** |
| 反例**带字段路径**；探针**没有替规格补字段** | 我的独立探针复现 4 条路径 + 1 条硬校验 | ✅ **真达标** |
| **5 个变异探针**（8 / 3 / 3 / 2 红） | **全部复现**（我跑出的 8 条测试名与实施方的分解逐条对应） | ✅ **真达标** |
| 门禁 **19 步 / 16 通过 / 3 跳过 / 0 失败**；基线 6/124 + 1/7 | 实测**逐字一致** | ✅ **真达标** |
| **数据契约零变化** | schema / 生成物 / `AGENTS.md` **0 行 diff**；`schema_version` 未递增 | ✅ **真达标** |
| **镜像守门 ① 未实现**（属 T10），只交付数据 + 数据级手性守门 | 如实登记；`fixtures/README.md` §5.2 与 `实施方案.md` §9.2.1 都写了时序澄清 | ✅ **如实登记**（不是过度声称） |
| 「`core/material.types.ts` 的 `release_date` 类型是 `Date`（生成器把 `format: date` 映射成 `Date`），运行期值实为字符串」= 待登记缺陷 | 生成物里 `Date` 是 **`string` 的别名** → 类型与运行期**一致** → **踩不到坑** | ⚠️ **过度声称** → **AB4**（登记为「非缺陷」即可） |

### 0.31 第三十轮**判据核对表**（第二十九轮 §7D.1 的 9 条 + §7D.2 的 12 条验收判据 · **逐条实测**，不采信实施方的「✅ 全部闭环」标记）

> **方法**：**每一条都自己造探针**；**4 条另造「反向探针」**（把修复拆掉 → 确认判据会红 → 证明这条修复**真的在起作用**，不是「恰好绿」）。
> **探针全部落在 `workspace/`（已 gitignore）**：两个 clone（`audit30-clone` / `audit30-nogitattr`）+ 5 个临时测试文件，**收尾前已删除**。

#### 0.31.1 §7D.1 的 **9 条**（逐条 · 含反向探针）

| # | 编号 | 实测方法 | 观察 | 判定 |
|---|---|---|---|---|
| 1 | **Z1**（P2） | 自写**独立探针**（不复用实施方的用例表）：把 §0.20 的 **B 组 31 项** + **我自加的 14 项**逐个灌进 `readMaterial`（每个用例独立深拷贝） | **B1 ~ B11、B13 ~ B31（30 项）全部抛 `PackageShapeError` 且报出精确字段路径**（例：B8 → `/choreo/tracks[0]/skeleton/joint_names[0]`）；**B12 放行**（= 登记的「不保证」）；**自加的 14 项也全部被拒**（含 `formation_events[].type` 非法、root 轨带骨架、`joint_parents.hips` 指向 `head`、`members[].member_id` 孤立 → 后者由硬校验 ⑨ 拦） | **✅ 闭环** |
| 2 | **Z1**（类型层） | 编译期探针：`const x: V1 = m.pkg`（无 `@ts-expect-error`） | **TS2375** `Type 'ReadPackage' is not assignable to type 'V1'`；传给 `takesV1(m.pkg)` → **TS2379**；而**加上** `@ts-expect-error` 后 `tsc --noEmit` **退出码 0** → 指令**被消费**（= 断言**非恒真**） | **✅ 闭环** |
| 3 | **Z1**（两层口径） | **52 例**对照表：同一份变异包分别喂 `parseMaterial`（ajv 导入路径）与 `readMaterial`（读包路径） | **只有 1 处分叉**：**嵌套未知字段**（`song.zzz`）→ ajv 拒 / read 放行 —— **正是已登记的「不保证」**；**没有任何一例「read 更严」**（= 实施方对 B12 的处置逻辑**站得住**：读包路径没有比导入路径严 → 没有两层分叉） | **✅ 闭环** |
| 4 | **Z2**（P2） | **反向探针**：往**运行期可达**的模块（`read.ts` / `stride.ts` / `errors.ts`）注入 **7 种形态**，逐次跑 `node scripts/check.mjs` | `require('ajv')` → **红**（点名文件）；`require('node:path')` → **红**；`createRequire(import.meta.url)('ajv')` → **红**；`createRequire` 存进变量再调 → **红**；**动态 `import('ajv')`** → **红**（走 ajv 包检查，消息不同）；`const s='ajv'; await import(s)` → **绿**（→ **AC4**）；`const r = require; r('ajv')` → **绿**（但 ESM 里 `require` **未定义** → 运行期**直接崩**，自防御） | **✅ 闭环**（§7D.2 第 3 条判据全绿）+ **AC4 残留（P3）** |
| 5 | **AA1**（P2） | **反向探针**：把 `snapFacingToSectorCenter` 改成恒等（不吸附） | `facing.test.ts` **2 条当场变红**（8/8 边界那条 + 离边界足够远那条）；8 个边界角在 float32 下**全部命中**；「不吸附则 4/8 翻面」的对照用例也**在场** | **✅ 闭环** |
| 6 | **AB1**（P1） | **自己 clone 两次**：① 带 `.gitattributes` 的全新 clone → `node scripts/check.mjs` → **19 步 = 16 通过 / 3 跳过 / 0 失败**（退出码 0），TS 单测 **8 文件 / 183 例 + 1 文件 / 7 例**全绿；② **删掉 `.gitattributes` 后再 clone** → 跑一次生成器 → 工作树**又脏成 8 个假 M** | `git ls-files --eol`：fixture 的 JSON = **`i/lf w/lf attr/text eol=lf`**、`.bin` = **`i/-text w/-text attr/-text`**（**attr 列不是 `unspecified`**）；手工把某个 fixture 的 JSON 改成 **CRLF** → 单测**仍绿**（183 例）；跑生成器后 `git status --porcelain` **空** + `git diff --exit-code` **0**（两条幂等判据都过） | **✅ 闭环** |
| 7 | **AB2**（P3） | **反向探针**：把 `dsin` 的折叠分支写反（`a = PI - a` → `a = PI + a`） | `fixtures.test.ts` **2 条变红**，其中一条**直接点名病根**（「折叠不变式：dsin(π − a) ≡ dsin(a)」），另一条是字节一致；特征点表 + 归约/折叠不变式**在场** | **✅ 闭环** |
| 8 | **AB3**（P3） | 自写探针调 `coveredFrameRanges` | 读侧原语**在 core** 且**从 `core/model` 导出**；`[44, 45)` → **帧 44 在内、帧 45 不在外**（半开） | **✅ 闭环** |
| 9 | **AB4**（P3） | 读台账 | T07 记录里该条**已划掉**并写明「`Date` 是 `string` 的别名 → 类型与运行期一致 → 无风险」 | **✅ 闭环** |
| 10 | **AB5**（P3） | **自己从 `.bin` 逐帧复算**（不读生成器的报告） | 3 条 full 轨**每帧最低脚恒 = 0.000000**、**髋高恒 = 0.95**（= `-min(局部脚 y)`，推导值）；**5 个 `.bin` blob 与 `d9152b4` 逐字节相同**（`git rev-parse` 比对）；4 个 `fixture-meta.json` 的 `generator` = **`make-fixtures.ts@2`** | **✅ 闭环** |
| 11 | **AB6**（P3） | 读计划 T10 条目 | 条目里出现**「颜色（解剖学左右）+ 几何（非对称特征）双证据」**原文，且写明「**不得只依赖几何**」 | **✅ 闭环** |

#### 0.31.2 实施方**一并落地**的四条（AA2 / AA3 / AA4 / AA5）

| # | 编号 | 实测方法 | 观察 | 判定 |
|---|---|---|---|---|
| 12 | **AA2** | 读文档 | `实施方案.md` §3.2 与计划 §4.4 **都**登记了「读包后 `annotations` 恒存在 → 导出**原样带出**（含空的 `facing_overrides`）」 | **✅ 闭环** |
| 13 | **AA3** | **枚举** `core/model` 的实际导出面（`Object.keys(model)` = **31 个**）+ 与 `实施方案.md` §4.2 的清单**逐名比对** | §4.2 的清单**与实际一致**（含 `normalizeFacing`）；但 **`core/model.ts` 自己的注释**把 `normalizeFacing` 列为「内部管线零件，不导出」而导出清单里**有它**（→ **AC2**） | **🚧 有条件**（实质闭环，注释矛盾 P3） |
| 14 | **AA4** | 探针断言 `core/model` 的导出名里**没有** `FullTrack` / `RootTrack` / `TrackContext` / `checkFacingFrameRange` / `appendFacingOverride` / `narrowV1` / `runHardChecks` / `buildTracks` / `finalizeMaterial` | **全部拿不到**（外部**无法自造轨道**、**无法把登记口指到包外**） | **✅ 闭环** |
| 15 | **AA5** | 读用例 | `flipFacing(5,5)` / `recordFacingOverride(5,5)` **均抛 `TrackAccessError`**，且包内**没有**多出那条「什么都不覆盖」的记录 | **✅ 闭环** |

#### 0.31.3 §7D.2 的 **12 条验收判据** + 契约 / 门禁 / 依赖

| # | 判据 | 实测 | 判定 |
|---|---|---|---|
| 16 | **契约零变化** | `git diff e2fe407..0fe31d5 -- schema/material.schema.json AGENTS.md` = **0 行**；两个生成物**未手改**（diff 为空）；`schema_version` **未递增**（schema 的 `required` 与描述原样） | **✅** |
| 17 | **Z1** 30 个非法值 | **30/30 被拒**（见 §0.31.1 第 1 行）+ 类型不再是 `V1` | **✅** |
| 18 | **Z2** | 门禁 ⑭ 对 `require()` 风格**实测能红**（并**点名文件**） | **✅** |
| 19 | **AA1** | float32 路径用例**在场**，8 个边界**全部命中**，附「不吸附则 4/8 翻面」对照 | **✅** |
| 20 | **AB1** | 全新检出 → 单测**全绿**；跑生成器 → `git status --porcelain` **空** **且** `git diff --exit-code` **0**；Windows 检出态（`core.autocrlf=true`）结论一致 | **✅**（+ **AC6** 残留） |
| 21 | **AB2** | 把 `dsin` 折叠分支写反 → 单测**红**且**点名病根** | **✅** |
| 22 | **AB3** | 读侧区间实现存在且**半开**；core 导出面清单**同步** | **✅** |
| 23 | **AB4** | 台账该条**已划掉** | **✅** |
| 24 | **AB5** | 髋高**由脚推导**；4 个 fixture **已重生成**；`generator` **已递增**（`@2`）；接地断言**仍绿**；**`.bin` 逐字节未变** | **✅** |
| 25 | **AB6** | T10 条目里出现「颜色 + 几何」双证据判据原文 | **✅** |
| 26 | **门禁与基线** | 全新 clone：`node scripts/check.mjs` = **16 通过 / 3 跳过 / 0 失败**（退出码 **0**），每条 skip **都打印了原因**；`scripts/gate-baseline.json` = **8 文件 / 183 例 + 1 文件 / 7 例** = **实测一致** | **✅** |
| 27 | **回归** | 已入库 fixture 的不变式⑧ / 接地 / 手性 / 覆盖区间断言**仍全绿**（我从 `.bin` 独立复算：接地每帧恒 0、`l_*` 在 +X 侧、唯一不变式⑧ 违例区间 = 已登记的覆盖区间） | **✅** |
| 28 | **门禁登记表** | 门禁 ⑲ **实读** `后台工具实施计划.md` §12.1 → **15 道**（常开 10 / 条件启用 2 / 待落地 3），与 `GATE_REGISTRY` **一致**；**未增未删** | **✅** |
| 29 | **门禁 ⑬** | 共享层红线 grep **扫描 14 个文件**（core 13 + player 1）→ **新增的 `schema-limits.ts` / `read.ts` 都在内** → **通过**；两者**均无** `Math.random` / `fetch` / `localStorage` / `performance.now` | **✅** |
| 30 | **依赖口径（AGENTS.md §4）** | `core/model` 的**运行期可达集 = 8 个模块**（`model` / `material.types` / `stride` / `errors` / `track` / `facing` / `read` / `schema-limits`）→ **不含 ajv / schema JSON**；`schema-limits.ts` **只 import 类型**；依赖集合仍是 **`{three, ajv}`**（`ajv-formats` 随 ajv 一并引入，仅在 `core/validate` 一侧） | **✅** |

### 0.32 实施方「**9 条全部闭环**」声明 vs 本轮实测（**真闭环 / 过度声称**）

> 实施方原话（提交信息）：「**第二十九轮审计 §7D 的 12 条发现全部落地**」+ 任务书转述的「**9 条未闭环发现全部清掉**」。
> 口径差异说明：§7D.1 的清单是 **9 行**（Z1 / Z2 / AA1 / AB1 ~ AB6），而实施方**一并落地**了 §7D.1 之外的 **AA2 / AA3 / AA4 / AA5**（共 **13 条**）→ 本表**逐条覆盖 13 条**。

| 实施方声明 | 实测结论 | 差异 |
|---|---|---|
| **Z1**：30 条拒收 + 类型不再是 `V1` + B12 登记为不保证 | **✅ 真闭环** | 无。**30/30** 实测被拒；`tsc` **TS2375**；B12 的 ajv 对照**证实两层一致**（ajv 也放行） |
| **Z2**：门禁 ⑭ 认识 `require()` / `createRequire()` + 硬规则 | **✅ 真闭环**（主判据） | **AC4（P3）残留**：`await import(<非字面量>)` 仍能绕过 → **不是** §7D.2 第 3 条的判据，但**记为新发现** |
| **AA1**：写入侧原语 + 口径写死 + float32 用例 | **✅ 真闭环** | 无。**反向探针**（改成恒等）→ **2 条当场变红** |
| **AA2**：落包口径登记 | **✅ 真闭环** | 无 |
| **AA3**：导出面改显式清单 + §4.2 同步 | **✅ 真闭环（实质）** | **AC2（P3）**：`core/model.ts` **自己的注释**与导出清单**自相矛盾**（`normalizeFacing`） |
| **AA4**：`TrackContext` / 轨道构造器不导出 | **✅ 真闭环** | 无。**外部确实拿不到** |
| **AA5**：`start >= end` 即拒 | **✅ 真闭环** | 无 |
| **AB1**：`.gitattributes` + 行尾无关指纹 + 幂等两条判据 | **✅ 真闭环** | **AC6（P3）残留**：`.gitattributes` **只覆盖 fixture** → 跑一次门禁后**生成物**仍产生**假 M** → 与刚写死的「状态判据」矛盾 |
| **AB2**：特征点表 + 归约/折叠不变式 | **✅ 真闭环** | 无。**反向探针** → **2 条变红**且点名病根 |
| **AB3**：读侧原语 `coveredFrameRanges` | **✅ 真闭环** | 无。**帧 44 在内 / 帧 45 不在外** |
| **AB4**：台账划掉 | **✅ 真闭环** | 无 |
| **AB5**：髋高改推导 + 重生成 + `generator@2` | **✅ 真闭环** | 无。**`.bin` 逐字节未变**、逐帧复算通过 |
| **AB6**：T10 条目写死「颜色 + 几何」 | **✅ 真闭环** | 无 |
| **门禁 19 步 = 16 / 3 / 0** | **✅ 属实**（全新 clone 实测） | 无 |
| **TS 单测 9 文件 / 190 例** | **✅ 属实**（8/183 + 1/7 = 9 文件 / 190 例） | 无 |
| **数据契约零变化** | **✅ 属实**（schema / AGENTS.md diff = **0 行**，生成物未手改，`schema_version` 未递增） | 无 |

> 📌 **核对结论**：实施方「**9 条全部闭环**」的声明 **成立** —— **0 条过度声称、0 条未闭环**；
> **2 条有 P3 级残留**（**AC4** / **AC6**），**另有 4 条 P3 新发现**（**AC1 / AC2 / AC3 / AC5 / AC7**）——
> **全部是「口径登记 / 注释一致 / 断言密度」类**，**不产生错误数据、不报错**，**不阻塞 T08**。

## 1. 第二十五轮独立复核 —— 确认没问题的部分（可复现 · **原文保留**）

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

## 2. 第二十五轮新发现（逐条 · **原文保留** · 2026-12-25）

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

## 2A. 第二十六轮新发现（逐条 · **Y1 ~ Y8** · 2026-12-26）

> 本轮**只审提交 `648bbd5` 这一批整改**（X1 ~ X9 + W1）。
> **没有一条是「新功能写错了」** —— 全部落在**门禁强度**与**结构可达性**上：**照这样写会产出什么错误** = 「守门可以在无声中失效」「拆分的目标拿不到」。
> 级别沿用项目口径：**P2 = 照着实现就会出错、且不报错**；P3 = 措辞 / 留痕 / 可维护性。

### Y1 〔P2〕门禁「TS 单测」**静默跳过「没有 `test` 脚本的包」** → **删一行 json** 就能让 X7 的守门连同整个包一起消失，门禁**照样全绿**

**位置**：`scripts/check.mjs:1094`（`if (manifest.scripts?.test === undefined) continue;`）+ `:1097`（只有「**所有**包都没有 `test` 脚本」才 fail）

**触发条件**：把 `tool-web/package.json` 的 `"test": "vitest run"` 删掉（或把 `tool-web/test/` 整个删掉 + 删掉脚本）。

**观察（已复现）**：
- 门禁 17 步 = **14 通过 / 3 跳过 / 0 失败**，**退出码 0** ✓；
- 「TS 单测」步打印：「TS 单测通过（**1 个包**，共 2 个测试文件）：@material/material 2。」→ **tool-web 根本没进测试**；
- **再叠一层**：在同一状态下把 `packages/material/package.json` 的 `exports["./core"]` 指向**不存在的文件**（=「包名导入解析不了」）→ 门禁**仍然全绿**（EXIT=0）→ **X7 的守门彻底没有牙齿**。

**可观察影响**：X4 的结论「任一包测试被删光 → 门禁红」**只在「包还留着 `test` 脚本」时成立**；而「包还在不在、脚本还在不在」**本身没有任何门禁** → 这正是 **J5 / M7 那一族**（不是「测试被删」，而是「**测试从来没被要求存在**」）。附录 B 的 T05 条目自己就写着这句警告（「『登记了』≠『会被做』，『会被做』≠『会被验』」）—— **本条是它在上层的同族**：T08 之后新增的包（player / fixture 生成器 / 产品端）**默认不会被测**，而且**没有任何输出会提示**。

**证据**：`scripts/check.mjs:1094`；门禁日志 `workspace/audit26/expC3_toolweb_no_test_script.log`（「TS 单测通过（1 个包…）」+「=== 汇总：14 通过 / 3 跳过 / 0 失败 ===」）；`workspace/audit26/expF_broken_exports_no_guard.log`（**exports 已坏**仍全绿）。

**整改落点**：`scripts/check.mjs` 的 `stepVitest()` —— ① 把「没有 `test` 脚本的包」从**静默 `continue`** 改成**记 fail**（或**记 skip 并打印包名**）；② 或者引入**「必须带测试的包」登记表**（少了即红），把 `tool-web` 与未来的 `web/` 登记进去。**判据必须是「谁必须被测」，而不是「谁碰巧有 test 脚本」。**

### Y2 〔P2〕X6 的「无 ajv 入口」**拿不到解析器** → 产品端 / player 想「读一个包」**只能 import `core`** → **ajv 照样进移动端 bundle**，且这条边界**只写在注释里**，**没有任何门禁**会拦

**位置**：`packages/material/src/core/model.ts:15-18`（只导出 material.types / stride / errors / track）、`packages/material/src/core/parser.ts:142-145` 与 `:402`（`parseMaterial` / `buildTracks`（**轨长校验**）在 `core` 里）、`packages/material/src/core/index.ts:20,24-32`、`packages/material/src/player/index.ts:12-16`（边界只写在**注释**里）

**触发条件**：T08 开始写 player —— player 要拿到 `TrackView` 才能渲染 → 只能 `import { … } from '@material/material/core'` → ajv（≈ +40 KB gzip）+ schema JSON 一起进移动端 bundle；**或者**产品端自己 `new FullTrack(...)` → **轨长校验（`AGENTS.md` §3.3 的硬要求）失去唯一执行者** → 两份真相源。

**观察（已复现）**：
- `core/model` 的运行期导出 = `FullTrack, RootTrack, strideOf, *_OFFSET, *_STRIDE, *_FORMAT, *_LAYOUT, JOINT_COUNT, *Error` —— **没有 `parseMaterial` / `serializeMaterial`**（探针输出 `workspace/audit26/exports.txt`）；
- `core` 的导出**含** `parseMaterial`、**不含** `validateMaterialSchema`（本批去掉了 `export * from './schema.js'`）；
- 静态 import 图：`core` → parser → validate → ajv + schema JSON（**必然**）；`core/model` → **零外部依赖** ✓；
- **全仓 grep**：`scripts/check.mjs` 里**零条**关于导入边界的检查 → 「**登记了 ≠ 会被做 ≠ 会被验**」。

**可观察影响**：X6 被记成「✅ 闭环」，但**结构上并未达成**「产品端不拖 ajv」这个目标 —— 拆出来的 `core/model` 只解决了「**类型与轨道类**」，没解决「**读一个包**」。而 `AGENTS.md` §7.3 明写「移动端体验 > 桌面端功能」→ 这是一条**被静默牺牲**的红线。

**整改落点**：① `后台工具实施计划.md` §4.4 / 附录 B **T06 / T08** 条目**写死**「朝向原语与轨道构造住在哪个子路径」；② 把「读包」拆成**ajv 无关**的一段（构造轨道 + **轨长校验**）放进 `core/model`（或新开 `core/read`），把「ajv 整包校验」留在 `core/validate`；③ `scripts/check.mjs` 加一条门禁：`packages/material/src/player/**`（与未来的 `web/**`）**不得 import `@material/material/core`**。

### Y3 〔P3〕逐包判据只要求「**每包 ≥ 1 个测试文件**」→ 删掉一个包里的**一半**测试，门禁照样绿

**位置**：`scripts/check.mjs:1118`（`if (files === 0) emptyPackages.push(name);`）

**触发条件**：把 `packages/material/test/parse.test.ts` 改名（该包还剩 `hard-checks.test.ts` 一个文件）。

**观察（已复现）**：门禁 **EXIT=0**（14 通过 / 3 跳过 / 0 失败）；「TS 单测」步打印「@material/material 2」（本轮探针文件也在其中）→ **判据只挡「删光」，不挡「删一半」**。

**可观察影响**：「删一半」往往正是「某个模块被重构后测试被顺手删掉」的样子 → **无人察觉**，覆盖率悄悄塌陷。

**整改落点**：`scripts/check.mjs` —— 要么登记「每包的测试文件数下限」，要么在门禁里比对「测试文件数相对 HEAD **不得减少**」（减少即红）。

### Y4 〔P3〕门禁自检那句「与计划 §12.1 一致」是**硬编码的字面量** → 自检**不读计划**，计划改了计数它**照旧**说「一致」

**位置**：`scripts/check.mjs` 的 `stepGateRegistry()`（计数只在自己内部对账；输出串「与计划 §12.1 一致」是写死的字面量）

**观察**：本轮**人工**核对 —— 登记表 13 道 = **常开 8 / 条件启用 2 / 待落地 3**（`GATE_REGISTRY` 逐条数过），计划 §12.1 `1997-1998` 写的是**同样的 8 / 2 / 3** ✓ → **今天的数字是对的**；**但机制不能发现明天的不一致**。

**可观察影响**：改计划的人**不必**改登记表，也不会被拦 → 「登记了 ≠ 会被验」的又一处。

**整改落点**：`scripts/check.mjs` —— 把期望计数写成**硬编码期望值**（8 / 2 / 3）并对不上即红；或让自检**真的去读**计划 §12.1 的那一行。

### Y5 〔P3〕计划 §4.4 的文件清单**仍把 `core/schema.ts` 写成「ajv 实例」** → **同一份文档自相矛盾**

**位置**：`后台工具实施计划.md:534`（「`packages/material/src/core/schema.ts` | ajv 2020-12 实例（`allErrors` + `strictRequired: false`，与门禁 ⑤ 同款）+ **直接 import 仓里的唯一真相源** `schema/material.schema.json`」）**vs** 同文件 `:592`（本轮的「✅ 第二十五轮整改记录」：「`core/schema.ts` | 改为对 `validate.js` 的**兼容别名**」）

**触发条件**：有人照 §4.4 的文件清单实现 / 复核。

**可观察影响**：清单说的那个角色**已经不存在**（该文件现在只有一行 deprecated 再导出），照清单走 → **把 ajv 实例放回 `schema.ts`** → 与 `validate.ts` 形成**两个真相源**（正是 X6 想避免的）；且 `schema.ts` **根本不在 `package.json` 的 `exports` 里**（外部不可达）→ 清单登记的是一个**死文件**。

**整改落点**：`后台工具实施计划.md` §4.4 `:534` 那一行改成「**兼容别名**（→ `validate.js`）；**ajv 实例在 `core/validate.ts`**」，并把 `core/model.ts` / `core/validate.ts` 两行补进 §4.4 的文件表（现在只在整改记录里）。

### Y6 〔P3〕实施方 §0.13 的「两份清单**逐字一致**（X1 / X2 / X5）」**只在 X1 成立** → **过度声称**

**位置**：`AUDIT.md` §0.13 的 X1 / X2 / X5 行；`后台工具实施计划.md:588`

**观察（逐块比对实测）**：X1 的分层注（3 行）**逐字一致 = true** ✓；X2 的「『缺』≠『空』」块**断行位置与末尾括注不同**（方案 3 行 / 计划 2 行）；X5 的 ⑤ **方案版多一句**「—— JSON Schema 表达不了 → 必须在 parser 校验。」。

**可观察影响**：**口径没有分叉**（语义一致 ✓，实现与清单对得上 ✓）→ 影响很小；但「逐字一致」这个**自我描述**被高估 → 按它去核对会以为两份文件应当**字节相同**，实际不是（也不必是）。

**整改落点**：把 §0.13 与计划 `:588` 的措辞改成「**口径一致**（X1 的分层注**逐字**一致；X2 / X5 语义一致、段落划分不同）」。

### Y7 〔P3〕`@material/material/core` 的**导出面**本批悄悄变了（**不再导出校验器**）→ **没有任何登记**

**位置**：`packages/material/src/core/index.ts:20,24-32`（本批去掉 `export * from './schema.js'`）

**观察**：`core` 的运行期导出**不含** `validateMaterialSchema` / `materialSchemaErrors`（`workspace/audit26/exports.txt`）；上一提交**是含的**。

**可观察影响**：任何「import core 拿校验器」的用法会**当场编译报错**（不是静默失效）→ **风险低**；但 §0.13 只登记了「数据契约零变化」，**API 导出面变了却没写进落点表** → 与本项目「几层各说各话」的教训同族（低烈度）。

**整改落点**：`AUDIT.md` §0.13 的落点表补一行「`core` 入口不再导出校验器（校验器走 `core/validate`）」。

### Y8 〔P3〕X7 的守门在**热 fs 模块缓存**下会被**掩盖** → 本地门禁可能给出**假绿**

**位置**：`node_modules/.vitest-cache`（vitest 的 `--fsModuleCachePath` 默认目录，`--fsModuleCache` 默认开）

**触发条件**：先跑过一次工具端测试（缓存已热），再把 `packages/material/package.json` 的 `exports["./core"]` 指向不存在的文件，然后跑 `pnpm --filter tool-web test`。

**观察（已复现）**：**热缓存**下该测试**照样绿**（EXIT=0）；**冷缓存**（`--fsModuleCachePath` 指向新目录）下**红**（「Cannot find package `@material/material/core`」）✓。

**可观察影响**：本地开发者把 `exports` 映射改坏 → 门禁**可能**给绿 → 坏映射随提交进仓（CI 冷缓存会红，但本地已经失去了预警）。

**整改落点**：`scripts/check.mjs` —— 加一条**静态**检查（逐条核对 `exports` 的每个目标文件**存在**），它与缓存无关；或让门禁的 vitest 步用**一次性缓存目录**。

## 2B. 第二十七轮新发现（逐条 · **Z1 ~ Z9** · 2026-12-26）

### Z1 〔P2〕读包路径的「运行期收窄」是 schema 的一份**更弱的第二契约**，而 `Material.pkg` 仍被类型成 `V1` → **30 个非法值静默穿过**（照这样写会产出错误数据且不报错）

**位置**：① `packages/material/src/core/read.ts` 的 `narrowV1()`（收窄）与其末尾 `return root as unknown as V1;`（**类型断言**）
② `packages/material/src/core/runtime.ts` 的 `Material.pkg: V1`（**运行时对象把包类型原样声明出去**）
③ `packages/material/src/core/material.types.ts:14`（生成物 `export type Material = V1;`）与 `:256`（`joint_names` = **19 个字面量的元组**）
④ `实施方案.md` §3.2 / 计划 §4.4（**只说「其余约束交给 ajv」，没登记「读包路径到底保证什么」**）

**触发条件**：产品端 / player 用 `readMaterial` 读到一个**没走过导入边界**的包 —— 手改过的包、CDN 上被改过的包、
旧工具产出的包，或**产品端自己「按 URL 读一个包」**的流程（该流程一旦落地，就是 §0.20 B 组 31 个值的入口）。

**可观察影响（**实测，不是推断**）**：§0.20 的 **32 个 schema-illegal 变体里 30 个静默穿过**，其中会造成**错误数据且不报错**的：
- `joint_names` 不是规范 19 名 / 顺序颠倒 / 重复 → **渲染器画出错的人**（B8 / B9 / B10）；
- `joint_roles` 缺失或角色错 → **移动端小屏降级丢错关节**（B11 / B12）；
- `eight_counts` 缺 `beat_start` / `beat_end`、`index` = 0 → **8 拍编号 = `undefined` / 整体错一位**（B14 ~ B16）；
- `choreo.fps` = 100000 → **`duration` = 0.0006 s** → 播放器几乎立刻结束 → **画面全空**（B23）；
- `beats.bpm` = 0 / `offset` 负 / 拍时间含负值 → **拍网格与声明矛盾、8 拍编号错位**（B18 ~ B21）；
- `track.data` = `"../../evil.bin"` → **包外路径被原样接受**（B26）；
- `facing_overrides` 缺 `start`/`end`、`reason` 不在 enum → **不变式 ⑧ 的「按记录跳过区间」区间是 `undefined`**（B28 / B29）；
- `stage_rotation` = `"abc"` → **`Material.stageRotation` 是字符串**（类型声明是 `number`）（B25）；
- `choreo.duration` = `"abc"` → `pkg.choreo.duration` 是字符串 → 读它的人算 NaN（B24）。

**为什么会「不报错」**：`narrowV1` 的**最后一行是 `return root as unknown as V1;`** —— 一个**跨过整份 schema 的断言**。
于是 `Material.pkg` 的静态类型是 `V1`（= 生成物对 schema 的投影），而运行期只检查了
「版本号 / 几个容器在不在 / 几个基本类型 / `joint_names` 的**长度** / `kind` / `start_index`」——
**类型系统因此向所有下游承诺了一份运行期没有强制的东西**。这正是本项目反复处罚的形状：
「几层各说各话、都不报错」（对照 **X2**：「解析器不得比 schema 更宽容」；**X1**：清单与实现对不上）。

**证据**：
- 探针矩阵（§0.20）：**A 组 21/21 拦下**，**B 组 30/32 静默穿过**（唯二被拦的是「顺序颠倒」（靠 ① **顺带**发现）与
  「绝对 URL」（靠「没有对应 buffer」**顺带**发现）—— **两个都不是对字段本身的检查**）；
- `packages/material/src/core/read.ts`：`narrowV1` 只查 `schema_version` / `id` / `song` / `source`（**只查「是对象」**）/
  `beats.beats`（非空 + 数字）/ `beats.downbeats`（数字数组）/ `beats.eight_counts`（**只查「是数组」**）/
  `choreo.fps`（> 0）/ `choreo.frame_count`（非负整数）/ `tracks[].{member_id,kind,data,start_index}` /
  `skeleton.joint_names`（**长度 = 19 + 元素是字符串**）—— **其余一律不查**；
- `packages/material/src/core/runtime.ts`：`readonly pkg: V1;`；
- `packages/material/src/core/material.types.ts:256`：`joint_names` 是 **19 个 `const` 字面量的元组** → **类型说「只能是这 19 个、这个顺序」，运行期只查了「19 个字符串」**。

**整改落点**（**三选一，或组合** —— 实施方决定，但必须落进 `实施方案.md` §3.2 / 计划 §4.4）：
1. **登记 + 收窄类型**（最小）：把「读包路径保证的子集」**逐字段写进** `实施方案.md` §3.2 与计划 §4.4；
   并把 `Material.pkg` 的类型从 `V1` 改成**显式表示「已收窄但未过 schema」**的类型（如 `ReadPackage`），
   让下游**编译期就知道**哪些字段的取值范围**没有被验证过**；
2. **补齐收窄**：把**读包路径会透传给下游**的字段（`joint_names` 的**规范 19 名 + 顺序**、`joint_roles` 的存在与角色枚举、
   `eight_counts[]` 的元素形状、`fps` 的整数与上限、`bpm`/`offset` 的范围、`beat_start`/`beat_end` 的存在与整数、
   `data` 的 `relative_path` 形状、几个 `enum` 值）**纳入 `narrowV1`**（**用与 schema 同源的判据**，别手抄第二份 —— 见 **Z9**）；
3. **把前提变成可执行的约束**：让「包已过导入边界」成为**可校验的事实**（例如发布时带校验戳 / 产品端只接受工具端签发的包），
   而不是**写在文件头的注释**。

> ⚠️ **不建议**的修法：把 ajv 塞回读包路径 —— 那会让 **X6 的收益当场归零**（Y2 的全部意义就在这里）。

### Z2 〔P2〕门禁 ⑭ 的静态 import 图**不认识 `require()` 风格** → 「`core/model` 的可达集不含 ajv」**可以被一行代码绕过**，门禁**照样绿**

**位置**：`scripts/check.mjs` 的 `collectModuleDependencies()`（只识别 `import … from` / `import 'x'` / `import('x')` 三种语法）
与 `stepImportBoundary()` 的第 ① 条子判据。

**触发条件**：在 `core/model.ts` **可达**的任一模块里写
`require('ajv')`（或 `createRequire(import.meta.url)('ajv')` —— **Node ESM 里合法**，且 `@types/node` 让它在 TS 里**类型检查通过**）。

**可观察影响**：ajv **进移动端 bundle**（≈ +40 KB gzip）→ **X6 / Y2 的收益当场归零**；
而**门禁 ⑭ 仍然报「导入边界合规」** → **没有任何东西会变红**。这与 **Y1** 是同一族形状：
「**登记了 ≠ 会被做 ≠ 会被验**」—— 这里断在最后一环。

**证据**（**实测翻转**，每个都是改 `core/stride.ts`（`core/model` 可达）后跑门禁 ⑭，随后 `git checkout` 复原）：

| 注入方式 | 门禁 ⑭ 的判定 | 是否该红 |
|---|---|---|
| `import Ajv2020 from 'ajv/dist/2020.js';` | **[失败]**「可达模块里出现了 ajv（来自 …/stride.ts）」 | ✅ 红 |
| `export const p = async () => (await import('ajv/dist/2020.js')).default;`（**动态**） | **[失败]**（同上） | ✅ 红 |
| `declare const require: (id: string) => unknown; export const p = require('ajv');` | **[通过]**「导入边界合规 … 不含 ajv / schema JSON」 | ❌ **绿（洞）** |
| `import { createRequire } from 'node:module'; const r = createRequire(import.meta.url); export const p = r('ajv');` | **[通过]**（同上） | ❌ **绿（洞）** |

**整改落点**：
- `scripts/check.mjs` 的 `collectModuleDependencies()`：**补 `require('…')` 与 `createRequire(...)` 两种写法**的识别；
- **或**（更严、更省事）：在门禁 ⑭ ① 里加一条**硬规则** ——
  「`core/model` 的可达模块里**禁止出现 `require` / `createRequire`**」（本仓是纯 ESM，这两种写法在本仓**没有合法用途**），
  并给这条规则配一条**反例用例**（否则又是一条「没人证明在拦」的约束）。

### Z3 〔P3〕门禁 ⑭ ① **只在本包内**追模块图 —— **跨包**的传递依赖不在守门范围（边界**未登记**）

**位置**：`scripts/check.mjs` 的 `collectReachableModules()` / `collectModuleDependencies()`（裸包名**只记名字，不进包**）。

**触发条件**：`core/model.ts` 的可达模块 import 了一个**别的 workspace 包**，而那个包自己 import 了 ajv。

**可观察影响**：门禁 ⑭ **照样绿** —— 「产品端不拖 ajv」这条保证**只对「本包内可达的文件」成立**。
当前仓里只有 3 个包、只有 `@material/material` 带 ajv，所以**今天没有实际暴露**；但 **产品端 `web/` 落地后**，
这个口子会变成「一个包名就能把 ajv 拖进移动端」。

**证据**：探针 —— 在 `core/stride.ts` 里 `import { x } from 'dancetool';`（根包，其 `devDependencies` 含 ajv）→ 门禁 ⑭ **[通过]**。

**整改落点**：`scripts/check.mjs` 的门禁 ⑭ ① 扩成「**本包 + 直接依赖的 workspace 包**」的可达集分析；
**或**（最小）把这条边界**如实写进** `GATE_REGISTRY` 的 `note` 与 `实施方案.md` §4.2 的导出面清单（**别让「保证」大于「实际守住的」**）。

### Z4 〔P3〕门禁 ⑮ **只覆盖 `packages/material`**，且只核对「**已登记的**目标文件存在」→ **漏一个子路径 = 一个洞**

**位置**：`scripts/check.mjs` 的 `stepExportsMap()`（`const pkgRoot = 'packages/material';` 写死；只遍历 `manifest.exports` 里**已登记**的子路径）。

**触发条件**：① 将来某个包（产品端 `web/` / 新增包）也带 `exports` 映射 → ⑮ **不查**；
② 新增一个子路径（如 `@material/material/core/facing`）**忘了登记进 `exports`** → ⑮ **不报**（它只查「登记了的」）；
③ 把某个子路径指到一个**存在但错误**的文件（如 `./core/model` → `./src/core/stride.ts`）→ ⑮ **不报**（它只查「存在」）。

**可观察影响**：坏映射**要等到消费者 import 时才炸**（而且是在**别的包**的测试里炸，不在 ⑮ 里）——
**正是 Y8 想堵的那一类**，只是换了条路径。

**证据**：探针 —— `exports["./core/model"]` 指向 `./src/core/stride.ts`（**存在**）→ 门禁 ⑮ **[通过]**。

**整改落点**：`scripts/check.mjs` 的 `stepExportsMap()`：
① 扫**全部 workspace 包**的 `exports`（不是写死 `packages/material`）；
② **反向**核对「`src/` 下每个可作为子路径的入口文件**都已在 `exports` 里登记**」（或至少登记一份「子路径 ↔ 文件」的清单）；
③ （可选）核对「每个子路径指向的文件**导出了该子路径被期望导出的名字**」。

### Z5 〔P3〕计划的「机器可读计数行」有**两份副本**，门禁 ⑲ **只查其中一份** → 另一份会**静默漂移**

**位置**：`后台工具实施计划.md` **`:662`**（整改记录里的「§12.1 的清单与**机器可读计数行**（`常开 10 / 条件启用 2 / 待落地 3 / 合计 15`）**同批**更新」）
与 **`:2087`**（§12.1 内的**那一行**）。

**触发条件**：将来门禁增减一道 → 只改 §12.1（门禁会红，逼你改）→ 顺手改 `:662` 或忘了改。

**可观察影响**：`:662` 那份**永远没人看** → **计划自己跟自己不一致**，而门禁 ⑲ 报「**已实读**…一致」→
**「与计划一致」这句话只对一半计划成立**（与 **Y6**「不许留一个做不到的声明」是同一族）。

**证据**：探针 —— 改 **`:2087`**（§12.1 内）→ 门禁 **[失败]**「常开 11 ≠ 10、合计 16 ≠ 15」；
改 **`:662`**（§12.1 外）→ 门禁 **[通过]**「已实读 … 一致」。

**整改落点**：把 `:662` 的计数串改成**引用**（如「计数行见 §12.1」），**不重复写数字**；
**或**把门禁 ⑲ 的核对范围扩到「计划里出现的**每一处**机器可读计数行」。

### Z6 〔P3〕`scripts/gate-baseline.json` 是**仓内可改的台账** —— 「删测试 + 改基线」= 门禁全绿（**事实登记，非缺陷**）

**事实**：门禁守的是「**实际规模 相对于 基线 的漂移**」，**不是**「测试不许少」。
基线文件本身**在仓内、任何人可改**，且**没有第二份参照物**（没有「基线的基线」）。

**证据**：探针 B3 —— 删掉 `packages/material/test/read.test.ts` **并**把基线改成 `3 文件 / 32 例` → 门禁 **[通过]**
「TS 单测通过（2 个包，共 4 个测试文件 / 39 个用例，与基线一致）」。

**为什么仍然算「真闭环」**：本仓的**控制点不是门禁本身，而是**「基线变更必须进**提交**」——
`git diff` / 评审 / `AGENTS.md` §7.2 的提交前检查（§7.2「提交前跑：类型检查 + 单测 + fixture 渲染检查」）
**能看见基线被改过**；而 Y1 之前那种「**删一行 json 就让整个包的守门消失**」现在会**当场变红**（A2 / F1 实测）——
**这是量级上的改善**。

**整改落点**（**建议，不阻塞**）：
- 在 `scripts/gate-baseline.json` 的 `$comment` 与本文件 §4.0B **如实登记**这一事实（「基线 = 仓内可改的受控台账」）；
- 若要更硬：把基线的期望值与**另一条独立口径**交叉核对（例如「每个登记包必须**有** `test` 脚本**且**该脚本必须真的跑 vitest」——
  F2 探针已证明「空跑脚本」会红，这条**已经成立**，可以写进基线的 `note` 作为**第二道**交叉）。

### Z7 〔P3〕测试基包 `makeBasePackage()` 的 `joint_names` 是**共享常量引用**（不是副本）→ 就地改它会**污染同一文件里的后续用例**

**位置**：`packages/material/test/helpers/base-package.ts` 的 `makeBasePackage()` —— `joint_names: JOINT_NAMES`（**未复制**），
而 `joint_roles: { ...JOINT_ROLES }` / `joint_parents: { ...JOINT_PARENTS }`（**明确复制了**）。

**触发条件**：任何测试**就地修改** `pkg.choreo.tracks[0].skeleton.joint_names` 的**元素**（而不是整体替换数组）。

**可观察影响**：该文件里**后续所有用例**都用被污染的数组 → **大面积假红**（错误信息指向 `joint_names[0]`，与真实被测字段无关）→
**测试变成噪声**。helper 的注释写着「每次调用都返回**全新的对象**（测试就地改字段，**互不污染**）」—— **这一句对 `joint_names` 不成立**。

**证据**：我自己的探针**被它坑过一次** —— 把 `joint_names[0]` 改成 `5` 之后，同一文件里**后续 25 个用例**全部抛
「`/choreo/tracks[0]/skeleton/joint_names[0]` 必须是字符串，实际 number」→ **第一次跑出来的矩阵整片失真**（改用深拷贝后才拿到正确结果）。

**整改落点**：`packages/material/test/helpers/base-package.ts` 的 `makeBasePackage()` → `joint_names: [...JOINT_NAMES]`
（并把注释里「互不污染」这句**改成真的**）。

### Z8 〔P3〕Y8 的「pnpm 在 cmd.exe 下多传一个 `--` → 缓存参数失效」这半个归因**在本机复现不出来** —— **承重的是冷缓存本身**

**实测**：本机（pnpm 12.28.0 / vitest 5.1.2）两种写法**都**把参数送到了 vitest：

| 命令写法 | 缓存目录 | 结果 |
|---|---|---|
| `pnpm --filter @material/material test --fsModuleCachePath=…/cacheA` | `cacheA` | **18 个条目** ✓ |
| `pnpm --filter @material/material test -- --fsModuleCachePath=…/cacheB` | `cacheB` | **18 个条目**（**内容 hash 与 cacheA 完全相同**）✓ |

**而「冷缓存」确实是承重的那一半**（这才是 Y8 的真内容，本轮**已复现**）：

| 场景（`exports["./core/model"]` 被破坏） | 结果 |
|---|---|
| **热缓存**（工作区根 `node_modules/.vitest-cache`） | 消费者测试 **7 / 7 全绿、exit 0** → **假绿复现 ✓** |
| **冷缓存**（本次运行专属目录） | **1 failed、exit 1** → **红 ✓** |
| 静态门禁 ⑮ | **红 ✓** |

**影响**：整改**结论对**（冷缓存 + 静态门禁真的堵住了假绿），但**归因写错** → 将来若有人「按这个理由」去改回 `test -- --flag`，
**理由会指向一个不存在的失效点**；而且**真正承重的那一半（冷缓存）**在门禁注释里**没有留下可复现的证据**。

**整改落点**：`scripts/check.mjs` 的 `stepVitest()` 注释与计划 §12.1 的 Y8 说明：
把「pnpm 多传一个 `--`」的表述改成「**每次运行用专属的冷缓存目录**（+ 删默认 fs 模块缓存目录）→ **热缓存会让坏 exports 假绿**（复现步骤见 AUDIT.md §0.18 / §2B Z8）」，
并把**本报告里的复现步骤**（破坏 exports → 热缓存绿 / 冷缓存红）写进注释——**让下一个人能自己复现**。

### Z9 〔P3〕`core/model` 对外导出了**内部流水线零件**（可绕过收窄）+ `实施方案.md` §4.2 的导出面清单**与实际导出面不一致**

**位置**：① `packages/material/src/core/model.ts:25`（`export * from './read.js';`）
—— `read.ts` 里的 `finalizeMaterial` / `runHardChecks` / `buildTracks` / `degradeDownbeats` / `readSchemaVersion` **全部**被 `export *` 带出去；
② `实施方案.md` §4.2 的导出面清单（`:976` 写的是「类型 + stride + errors + track + **读包路径 `readMaterial`**」）。

**触发条件**：下游（或将来的 T08 实现者）直接调 `finalizeMaterial(v1, motion, warnings)` —— 它**不跑 `narrowV1`** →
**Z1 的收窄被整段跳过**；或者读 `pkg` 时以为它是「已校验的 v1 包」。

**证据**：运行期探针打印 `core/model` 的**实际导出清单**（28 个名字）→
含 `buildTracks,degradeDownbeats,finalizeMaterial,readSchemaVersion,runHardChecks` —— **§4.2 的清单里一个都没有**。
（另：**`core/schema.ts` 在仓内**无任何代码 import**、也不在 `exports` 里 → **不可达的死代码**；
「保留是为了不打断旧路径的 import」这条理由在**本仓不成立**（包从未发布），可一并处置。）

**整改落点**：
- 把内部件从 `core/model` 的**导出面**里收起来（改成 `read.ts` 内部用 + 只在 `read.ts` 内部引用），**或**
- 在 §4.2 的导出面清单里**补齐**这 5 个名字，并**写明「它们是内部件，不得绕过 `readMaterial`」**；
- `core/schema.ts`：删除（**Y5 的意图已由「ajv 实例在 `validate.ts`」实现**，别名无人引用）或在注释里写明「**无人引用**」。
## 2C. 第二十八轮新发现（逐条 · **AA1 ~ AA5** · 2026-12-26）

> 📌 **本轮只推进 T06 的实施复审**；**未推进 T07 及以后**（fixture 本体 / player / `renderAt` / 视觉基线**均未开始** ✓ 实测 `packages/material/src/player/index.ts` 与 `tool/index.ts` 仍是空壳、`packages/material/fixtures/` 无 fixture 本体）。
> 📌 **编号沿用未用字母段 `AA`**（`X` → `Y` → `Z` → **`AA`**；全仓扫描确认未占用）。

### AA1 〔P2〕`facingIndex` 的「8 个边界全部命中」**只在双精度输入上成立** —— `.bin` 的 **float32 落盘**让 **4/8** 个边界落进相邻扇区（**不报错**）

**位置**：`packages/material/src/core/facing.ts:61-64`（`facingIndex` 的公式）+ `实施方案.md` §4.2「8 点方位的扇区归属」（**那句无条件断言**）

**事实**：§4.2 写死「**唯一允许的实现**」= 度域 + floor，并断言「度域里 22.5 / 45 / 337.5 / 360 全是可精确表示的二进制小数 → 8 个边界的加法与除法**精确**，**没有浮点抖动** → 8 个边界**全部命中** ✓」。
**这句话漏了一个前提：`facing` 的输入值必须是「恰好等于边界角的**双精度**数」。**
而**包里存的是 float32**（`bin_f32_v1` / `bin_root_f32_v1`：`facing` 在 float32 轨的最后一个槽位；`read.ts` 用 `new Float32Array(buffer)` 读出）—— **落盘的那一步就把边界角量化掉了**，于是 §4.2 的「半开区间取下界侧」把**被量化后的一侧**判给了相邻扇区。

**触发条件**：某个 `facing` 值**恰好落在扇区边界**（±22.5° / ±67.5° / ±112.5° / ±157.5°）—— 规格**专门为这种值立法**（边界归属规则就是为它写的）—— 且该值经 `.bin` 落盘后被读回。

**可观察影响**：同一帧的 **8 点方位标签差一整个扇区（45°）**；用户按「面向 X 点」学的方位**错 45°**；**全程不报错**（没有任何一处抛错、没有任何 warning）。更麻烦的是**两侧可能不一致**：管线侧（T15）算出的 facing 是**双精度**，落盘后是 float32 —— 「管线认为的点位」与「包里算出的点位」在边界上**可以不同**。

**证据（本轮实测 · 探针 P1）**：

| 输入（facing 域） | 落盘 float32 | 落盘后的 deg | tcw | **实际点位** | §4.2 期望 | |
|---|---|---|---|---|---|---|
| **+22.5°** | `0.39269909262657166` | `22.50000062611954` | `337.4999993738805` | **8 点** | 1 点 | ❌ |
| −22.5° | `-0.39269909262657166` | `-22.50000062611954` | `22.500000626119515` | 2 点 | 2 点 | ✓ |
| **+67.5°** | `1.1780972480773926` | `67.50000017081133` | `292.49999982918865` | **7 点** | 8 点 | ❌ |
| −67.5° | `-1.1780972480773926` | `-67.50000017081133` | `67.50000017081135` | 3 点 | 3 点 | ✓ |
| +112.5° | `1.9634953737258911` | `112.49999800795584` | `247.50000199204416` | 7 点 | 7 点 | ✓ |
| **−112.5°** | `-1.9634953737258911` | `-112.49999800795584` | `112.49999800795581` | **3 点** | 4 点 | ❌ |
| +157.5° | `2.7488934993743896` | `157.49999584510033` | `202.50000415489967` | 6 点 | 6 点 | ✓ |
| **−157.5°** | `-2.7488934993743896` | `-157.49999584510033` | `157.49999584510033` | **4 点** | 5 点 | ❌ |

→ **不一致数 = 4/8**。探针走的是**真实数据路径**（造 float32 轨 → `readMaterial` → `getFacingDiscrete`），不是纯数值函数。

**为什么现有单测照不到**：`facing.test.ts:107-132` 的 8 个边界用例用 `deg(22.5)` 这种**双精度**弧度直接调 `facingIndex` —— **它测的是「函数对双精度输入的行为」，不是「包里那个值的点位」**。这正是本项目反复出现的那一族：**「测过了」≠「测的是真路径」**（与审计 X4 / Y1 / M7 同族）。

**建议（整改落点）**：

1. **`实施方案.md` §4.2** —— 把「8 个边界**全部命中** ✓」改成**有条件**表述，并**写死精度口径**：「点位必须在**落盘值**（float32）上算」+「**写入侧**在写 facing 之前必须**先量化到 float32**（或**吸附到扇区中心**）」；
2. **`packages/material/test/facing.test.ts`** —— 增加一条「**经 float32 落盘**」的边界用例（当前用例**照抄不到**真实路径）；
3. **计划 T07 / T15 / 后续 UI 的离散覆盖** —— 派活口径里写死「**写 facing 前先量化 / 先吸附**」（**T08 的 UI 会写离散方位** → 那正是最容易踩的一条）；
4. **不改公式** —— 公式与 §4.2 **逐字一致**（本轮实测：`facing.ts:61-64` 与 §4.2 的代码块**同一个式子**），**错的不是实现，是那句无条件断言**。

> **级别判定**：**P2**（照着实现就会出错、且**不报错**）。
> **不阻塞 T07**（fixture 规格 §7.2 钉的 facing = **0** 与 **π** —— 都是**扇区中心**，浮点安全 ✓；实测 float32(π) → 仍是 5 点）。
> **必须在 T08 开工前清** —— T08 正是「写 8 点离散覆盖 UI」的那一批（用户选「2 点」→ 写角度 → 落盘 → 读回 → **可能显示成 1 点**）。

### AA2 〔P3〕运行时 `annotations` **恒存在**（空数组）→ 导出的 `package.json` **凭空多出一个 `annotations` 块**

**位置**：`packages/material/src/core/read.ts` 的 `buildAnnotations()` / `finalizeMaterial()`

**触发条件**：导入一个**没有 `annotations` 块**的包 → `buildAnnotations()` 造一个 `{ facing_overrides: [] }` → `finalizeMaterial` 把它放进 `pkg` → `serializeMaterial` 原样写出。

**可观察影响**：导出物与原包 JSON **不再逐字相同**（多一个 `annotations: {"facing_overrides": []}`）；**schema 仍合法**（`facing_overrides` **没有 `minItems`** → 空数组合法）→ **不是非法包**，**不报错**；但实施方声明的「**数据契约零变化**」在**包的形状层**不成立。

**证据（探针 P2）**：P2.1「原包有 annotations 吗 = **false** / 序列化后有 annotations 吗 = **true** → `{"facing_overrides":[]}` / 原包与序列化结果 JSON 逐字相同 = **false**」；P2.3「重新导入序列化产物 → **（没抛）**」✓；P2.2「`parse(serialize(m)).pkg` 与 `m.pkg` JSON 相同 = **true**」→ **T05 的「往返等价」仍成立** ✓；P2.4「原包**有** annotations 时逐字相同 = **true**」。

**建议（整改落点）**：`()实施方案.md` §3.2 / 计划 §4.4` —— 登记「**读包后 `annotations` 恒存在**」这条运行期事实，并写死**导出落包口径**（导出时**保不保留**空 `annotations`）；或让 `buildAnnotations` 在**原包没有 `annotations` 时也不造**（登记口另置，序列化时再合并）。

### AA3 〔P3〕本批把 **4 个内部辅助**导出成了公共 API，**未登记**进 `实施方案.md` §4.2 的导出面清单（**Z9 同族，且扩大了那个面**）

**位置**：`packages/material/src/core/facing.ts`（12 个 `export`）vs `实施方案.md:981` 的导出面清单（**8 个名字**）

**事实**：清单写「`@material/material/core/model` 导出 … **朝向原语**（`facingIndex` / `facingToPoints` / `FACING_8_LABELS` / `Facing8` / `getFacingDiscrete` / `flipFacing` / `recordFacingOverride` / `swapLeftRight`）」；
**实际导出 12 个** —— 多出 `FacingOverrideReason`（:47）、`normalizeFacing`（:94）、`checkFacingFrameRange`（:114）、`appendFacingOverride`（:152）。

**可观察影响**：清单与实际**不一致** → 下一棒（与将来的实现者）**按清单核对会漏 4 个名字**；后两个是**内部管线零件**（拿到它们就能**绕过「帧→秒只在一处」的封装**直接往包里写记录）→ **Y9 同族**（内部零件被导出成公共 API）。

**建议（整改落点）**：`实施方案.md` §4.2 的导出面清单**补齐**；或把 `checkFacingFrameRange` / `appendFacingOverride` **改为不导出**（只在 `core/model` 内部用）—— 顺带把 **Z9**（清单与实际不一致）一并收口。

### AA4 〔P3〕`TrackContext` 让**帧率**与**登记口**变成调用方可任意指定的**公开构造参数** → 登记可以落进一个**脱离包**的数组（**不报错**）

**位置**：`packages/material/src/core/track.ts` 的 `TrackContext`（**本批新增**的公开 interface）+ `FullTrack` / `RootTrack` 的构造参数

**事实**：`git show 69fcafe -- packages/material/src/core/track.ts` 显示 `+export interface TrackContext` 与 `+context: TrackContext`（构造参数）—— **在 T06 之前，轨道的构造器不接受 fps / 登记口**。

**触发条件**：外部代码 `new FullTrack(..., { fps: 999, facingOverrides: [] })`（三个名字都在 `core/model` 的**公开**导出面上）。

**可观察影响**：① 登记的 `start` / `end` 按**错误的 fps** 换算 → 与包内 `choreo.fps` 不符 → 将来「按记录跳过区间」时**跳错帧**；② 登记口是一个**脱离包**的数组 → 记录**不落进包** → 包内**不可识别** → 不变式 ⑧ 的「按记录跳过」匹配不到 → **假红**。**两者都不报错**。

**说明（正常路径是干净的）**：`buildTracks()` 传的 fps **只**取 `v1.choreo.fps`（**单源** ✓），登记口**只**由 `buildAnnotations()` 造 ✓ → **正常读包路径没有第二个真相源**。

**建议（整改落点）**：把 `TrackContext` **改为不导出**（或由 core 内部从包派生 fps / 登记口，**不给外部覆盖**）；若要保留公开，**必须**在 `实施方案.md` §4.2 的导出面清单里**登记**并写明「公开构造器**只**用于 core 内部 / 测试替身」。

### AA5 〔P3〕`checkFacingFrameRange` 允许**零长度区间**（`start == end`）→ 登记一条**什么都不覆盖**的记录

**位置**：`packages/material/src/core/facing.ts` 的 `checkFacingFrameRange()`（只挡 `start > end`）

**触发条件**：`recordFacingOverride(5, 5, 'manual_point')` 或 `flipFacing(5, 5)`。

**可观察影响**：包里多一条**什么都不覆盖**的覆盖记录（schema 合法：`start ≤ end`）→ 「一段被覆盖的区间」这条语义被稀释；将来按记录统计人工覆盖率时这类记录是**噪声**；且它**不报错**。

**证据（探针 P6.2）**：「零长度区间 → 允许；记录 = `{"member_id":"center","start":0.16666666666666666,"end":0.16666666666666666,"reason":"manual_point"}`」。

**建议（整改落点）**：`checkFacingFrameRange` 改成 `start >= end` 即拒（或明确「零长度 = **不登记**」）；落点 `facing.ts` + 计划 §4.4。

## 2D. 第二十九轮新发现（逐条 · **AB1 ~ AB6** · 2026-12-26）

> ⚠️ **本节只写本轮新发现**；第二十五 ~ 第二十八轮（X / Y / Z / AA）的**发现原文一律保留**，只更新**状态类**表述。

### AB1 〔P1〕fixture 的**行尾没钉死** → Windows 上**全新检出**时**项目自己的单测红 1 条**；跑一次生成器后工作树又**变脏**（8 个 M）—— 两条路走哪条都不对

**触发条件**：Windows + `core.autocrlf=true`（本机实测）+ 仓根**没有 `.gitattributes`** + 生成器写 **LF**（`packages/material/fixtures/make-fixtures.ts:1029` 的 `toJson` → `JSON.stringify(..., null, 2) + '\n'`，`:1050` 的 `writeFileSync(..., 'utf8')`）+ 全新检出（工作树被 git 写成 **CRLF**）。

**观察（实测）**：
1. `git checkout -- packages/material/fixtures` → 工作树的 4 个 `package.json` + 4 个 `fixture-meta.json` 变成 **CRLF**（索引记录的 size = **2 509**，工作树 **2 406**）；
2. `pnpm -F @material/material fixtures` → 生成器把 8 个 JSON **重写成 LF**；
3. `git status --porcelain` → **8 个 `M`**（`git diff-files --name-only` 同样列 8 个）；
4. `git diff --exit-code --quiet` → **退出码 0**（内容**完全一致**，git 的 clean 过滤器把 CRLF 归一化后与 blob 相同）；
5. `git update-index --refresh` → 8 个文件全部报 `needs update`。

**影响**：**数据没坏**（blob 未变、`.bin` 逐字节一致）；门禁的「锁文件 / 生成物」两步**照常绿**（它们用的是 `git diff --exit-code HEAD -- <path>`，`scripts/check.mjs:604` / `:679`）。**但「TS 单测」这一步在 Windows 上是红的**：

> ⚠️ **实测（本轮收尾时的工作树就是检出态）**：`pnpm -F @material/material test` → **1 条红** —— 「生成器的产出与仓库里已入库的产物**逐字节一致**」（`v1-minimal/package.json` 的 sha256：检出态 `43e9e266…` ≠ 生成器产出 `27245004…`）→ **门禁的「TS 单测」步红** → `node scripts/check.mjs` **退出码 1**（实测：**15 通过 / 3 跳过 / 1 失败**）。

坏的是**判定口径**：
· 规格与落地记录写的幂等判据只有一种 ——「连跑两次 `git diff` 必须为空」（`packages/material/fixtures/README.md:215` / `:450`）；
· 而**任何人**写 CI 的「工作树必须干净」都会用 `git status --porcelain` → 在 Windows 上**必红**（8 个假阳性）→ 团队的本能反应是「再生成一次并提交」或「把这一步跳过」→ **fixture 基线（本项目最贵的东西）的门禁被稀释**；
· 更糟的一条：**同一个命令在两个平台上给出两种答案**，而 fixture 的全部价值就是「逐字节可复现」——这条**跨平台口径没钉死**。

**证据**：`git status --porcelain` = 8 个 `M` vs `git diff --exit-code` = 0（见 §0.29 第 30 行）；`git ls-files --debug` 显示索引 size 2 509 / 工作树 2 406。

**整改落点**：
· **新增仓根 `.gitattributes`**：`*.bin binary` + `packages/material/fixtures/**/*.json text eol=lf`（把 fixture 的行尾**钉死**，让检出与生成器产出**逐字节相同**）；
· `packages/material/fixtures/README.md` §5.4 / §11：把幂等判据**写死为两条**——「`git diff --exit-code` **为空**」**且**「`git status --porcelain` **为空**」；
· `scripts/check.mjs`（T10 的视觉基线步落地时）：加一步「跑生成器 → 工作树仍干净」（**内容判据 + 状态判据都要**，否则在 Windows 上要么假红、要么只能靠 `core.autocrlf` 的隐式行为）。

---

### AB2 〔P3〕`dsin` / `dcos` 的**归约与折叠分支没有任何断言覆盖**，且注释里的误差口径与**实测**不符

**触发条件**：把 `dsin` 的折叠分支写反（例如 `sin(π − a)` 写成 `sin(π + a)`）→ 只改摆臂角度 → 坐标量化到 1e-4 后**仍然合法** → **没有任何断言会红**。

**观察**：
· 单测的 dsin/dcos 断言用的是网格 `x = -3 + 0.2k`（k = 0..31，`packages/material/test/fixtures.test.ts:630` 附近）—— 我实测：该网格**一个特征点都没盖到**（0 / ±π/2 / ±π / ±3π/2 / ±2π 共 12 个特征点里，只有 `0` 落在网格上）→ **归约（`[-π, π)`）与折叠（`±π/2`）两个分支从未被断言触及**；
· 误差实测（200 万点稠密网格，`[-20, 20]`）：`dsin` 最大绝对误差 **7.77e-16**、`dcos` 最大 **2.46e-15**（出现在 x ≈ 17.18）；特征点处 **≤ 2.45e-16** → **没有精度塌陷**（实施方的担心不成立）；
· 但生成器注释与实施记录写的是「**截断误差 < 1e-15**」→ 实测的 **2.46e-15** 已经**略高于**这句话；真实成因是**舍入**（`dcos(x) = dsin(x + π/2)` 在大 x 上先丢一位），**不是截断**（截断项在 x = π/2 处约 1.3e-18）。

**影响**：**不产生错误数据**（当前 fixture 的摆臂参数域到 12.46 rad，归约分支**在数据里确实被走到**，且「与入库产物逐字节一致」那条测试会红）；但**红线的自证口径失真**：注释把「舍入误差」写成「截断误差」，下一个人按这句话去核对会得出错误结论；而**折叠分支写反时，报告的会是「字节不一致」而不是「三角函数写反」**——定位成本高。

**证据**：`packages/material/test/fixtures.test.ts:630`（网格）、`packages/material/fixtures/make-fixtures.ts:243`（`dsin` 及其注释）、本轮稠密网格实测（§0.29 第 9 行）。

**整改落点**：
· `packages/material/test/fixtures.test.ts`：dsin/dcos 断言从「32 点网格」改成「**特征点表**」（0 / ±π/2 / ±π / ±3π/2 / ±2π / ±12.46）+ **归约不变式**（`dsin(x + 2π) === dsin(x)`、`dsin(π − a) === dsin(a)`）+ 阈值写成 1e-15；
· `packages/material/fixtures/make-fixtures.ts:243` 的注释与 `后台工具实施计划.md` 的 T07 记录：把「截断误差 < 1e-15」改成「**截断 < 1e-18；实测最大绝对误差 ≈ 2.5e-15（舍入主导）**」。

> 📌 **同时给实施方一个正面结论**：**「不用 `Math.sin` / `Math.cos`」这个决定是对的，不是过度设计** —— JS 规范只保证 `Math.sin` 的**正确舍入**（允许实现间差 1 ulp），而 `+ - * /`、`Math.floor`、`Math.round` 的语义是**精确定义**的 → 只用四则运算的泰勒实现**跨引擎逐位一致有理论保证**（无需实测即可接受）。缺的只是**断言覆盖**与**口径写实**（本条）。

---

### AB3 〔P3〕覆盖区间的**读侧**语义（秒 → 帧、半开）只活在**测试文件的私有 helper** 里，core **没有**读侧原语

**触发条件**：产品端 / player 将来要按 `annotations.facing_overrides` **跳过**某段区间（例如渲染时标注「此处朝向被人工覆盖」）→ 需要一个「这一帧被覆盖了吗」的查询 → **core 里没有** → **再实现一遍**。

**观察**：
· **写侧**在 core：`packages/material/src/core/facing.ts` 的 `appendFacingOverride`（帧 → 秒、半开）✓；
· **读侧**在**测试里**：`packages/material/test/fixtures.test.ts:170` 的 `coveredFrames`（秒 → 帧、半开）—— **core 里没有任何一个函数读 `facing_overrides`**；
· 而 `packages/material/fixtures/README.md:349` 写的是「**帧↔秒换算只在这一处发生**：帧 → 秒 = `frame / fps`」→ **两处换算**（写侧一、读侧一）与这句话**不一致**；
· **实测的脆弱性**：把测试里的跳过逻辑改成**闭区间** → **只有 1 条**红（覆盖率 105 → 104）；那条「帧 45 必须被检查」的断言**不依赖跳过逻辑 → 不红**。也就是说：**只要有人把读侧实现成闭区间，只有计数断言抓得住**，而计数断言的失败信息是「105 ≠ 104」，**指不到病根**。

**影响**：**不报错**（当前实现是对的，且有 105 的计数断言兜底）；但「区间语义」这条**契约只写在两处注释与一个测试 helper 里**，**core 不知道它** → 下一棒（player / 产品端）**必然要再实现一遍** → 闭区间实现不会被任何门禁抓住 → **不变式⑧ 的覆盖率悄悄变低**（`实施方案.md` §5.5.1 点名的「白白跳过一个本该被检查的区间」）。

**证据**：`packages/material/test/fixtures.test.ts:170`（读侧唯一实现）、`packages/material/src/core/facing.ts` 的 `appendFacingOverride`（写侧）、本轮闭区间探针（1 条红 vs 生成器侧闭区间 2 条红）。

**整改落点**：
· `packages/material/src/core/facing.ts` 增加**读侧**原语（如 `coveredFrameRanges(records, fps, memberId)` → 返回半开的帧区间，**唯一实现**），并从 `core/model.ts` 导出；
· `packages/material/test/fixtures.test.ts:170` 的 `coveredFrames` 改为**调用**该原语（测试不再自带一份实现）；
· `实施方案.md` §4.2 的导出面清单 + `packages/material/fixtures/README.md:349` 的口径同步（「帧↔秒换算」改成「**换算与区间语义各只有一处实现：写侧 `appendFacingOverride`、读侧 `coveredFrameRanges`**」）。

---

### AB4 〔P3〕实施方自己登记的「`release_date` 的类型是 `Date`、运行期值实为字符串」**不构成缺陷**（**过度声称**）

**触发条件**：照生成的类型写代码 —— `song.release_date` 被声明成 `Date`。

**观察**：生成物 `packages/material/src/core/material.types.ts:18` 是 `export type Date = string;`（`json-schema-to-typescript` 对 `format: date` 的映射）→ `song.release_date?: Date` **就是 `string`** → 照它写 `release_date.getFullYear()` **编译期就红**（我实测：故意写错类型 → `tsc --noEmit` 退出码 **1**）→ **类型与运行期值一致**，**没有踩坑的路径**。

**影响**：**无功能影响**。剩下的只是**命名歧义**（`Date` 这个名字会被读成 JS 的 `Date`）与**台账噪音**（一条被当成「待登记缺陷」挂着，会让人以为有坑）。

**证据**：`packages/material/src/core/material.types.ts:18`；本轮类型检查探针（两处故意写错类型 → 均红，退出码 1）；`scripts/generate-types.ts`（`compile()` 的默认映射）。

**整改落点（二选一）**：
· **登记为「非缺陷」**：在 `后台工具实施计划.md` 的 T07 记录里把这句改成「**已核实：生成物里 `Date` 是 `string` 的别名 → 类型与运行期一致 → 无风险**」；
· **改名消歧**（可选）：`scripts/generate-types.ts` 给 `compile()` 传 `aliasMap`，把 `$defs.date` 的别名改成 `IsoDate` → **只改生成器，不改数据契约**（`schema` 字段集零变化）。

---

### AB5 〔P3〕生成器把 `hip_height` **写死**成 0.95 —— 与 `AGENTS.md` §3.1 的「**推导值**」口径相反

**触发条件**：将来改参考姿态的脚（例如把脚尖 y 从 0.00 改成 0.02）→ 生成器**照样**把髋高写成 0.95 → 产出「脚陷地下 / 整体浮空」的 fixture → **只有单测会红**（接地断言），而**生成器自己毫不知情**。

**观察**：`packages/material/fixtures/make-fixtures.ts:196-197` 的 `REFERENCE_POSE` 里 `hips: [0.0, 0.95, 0.0]` 是**写死的常量**；而 `AGENTS.md` §3.1 明写「`hip_height(t)` = −min(local_y(l_ankle, r_ankle, l_toe, r_toe))（**脚着地假设**）… `hip_height(t)` 是**推导值**，不是写死的常量」。当前数据**恰好自洽**（最低脚恒 0 → 髋高 0.95），所以**没有错数据**。

**影响**：**不产生错误数据**（接地断言逐帧兜底）；但**生成器示范了与红线相反的写法** —— fixture 是「格式契约的可执行文档」（`实施方案.md` §9.2.1），它教出来的写法正是红线**点名要避免**的那种（写死髋高 → 个体比例一变就脚陷地下 / 整体浮空 5~12 cm，**不报错**）。

**证据**：`packages/material/fixtures/make-fixtures.ts:196-197`；`AGENTS.md` §3.1 的 `hip_height(t)` 定义；本轮实测「每帧最低脚 = 0」成立（数据对，但**靠巧合成立**）。

**整改落点**：`packages/material/fixtures/make-fixtures.ts` —— 把 `REFERENCE_POSE` 的 `hips.y` 改成**由脚推导**（`hipHeight = −min(脚部 y)`，摆臂/平移之后仍由「最低脚」决定），并在注释里指回 `AGENTS.md` §3.1；**改完必须重生成 4 个 fixture**（二进制会变 → `fixture-meta.json` 的 `generator` 版本号**必须递增** —— `packages/material/fixtures/README.md` §6 已登记这条规矩）。

> 📌 **注意**：这条整改会**改写已入库的 fixture 二进制** → 属于「基线重做」，**必须与实施方的其它改动同批提交**，且要同步 `fixture-meta.json` 的 `generator` 字段（`make-fixtures.ts@1` → `@2`）与 `scripts/gate-baseline.json`（若用例数变）。**本轮不建议单独动它**（当前数据是对的）—— 建议并入整改批次。

---

### AB6 〔P3〕「正对镜头的假人偶」**几何完全对称** → 镜像守门 ① 只能靠**颜色**抓镜像（下一棒 T10 必须带走）

**触发条件**：渲染器某天不用「左红右蓝」的解剖学配色（`AGENTS.md` §9 的默认口径）→ **水平翻转后的画面与原画面逐像素相同** → 镜像守门 ① **抓不到**，而**视觉基线照样是绿的**（`AGENTS.md` §9 原话：「视觉回归发现不了镜像」）。

**观察**：`v1-minimal` 的参考姿态里 `l_wrist` (+0.20, 0.88, 0.05) 与 `r_wrist` (−0.20, 0.88, 0.05) **关于 YZ 平面对称**，双脚同高同 z → **几何上左右完全一样**；`+X` = 角色左手 ✓（我独立复算：相机在 +Z 看向 −Z 时，屏幕右 = +X → **左手必在画面右** ✓，与 `AGENTS.md` §9 的期望一致）。

**影响**：**T07 无缺陷**（`fixtures/README.md` §7.1 明写这个 fixture 就是「站立、静态、`facing = 0`」）；但**下一棒（T10）的镜像守门 ① 若只依赖几何 → 抓不到镜像**，而它的断言对象是**渲染画面**、落地时又没有「与源视频叠加」的天然参照 → **判据必须写死成「颜色 + 几何」双证据**（颜色标记解剖学左右这一点**必须**被写进判据，而不是留给渲染器的默认行为）。

**证据**：`packages/material/fixtures/README.md` §4.1（参考姿态表）+ §5.2 + §7.1；本轮实测的 `l_*` / `r_*` 对称性（asymY = asymZ = 0）。

**整改落点（下一棒 T10 的开工前置）**：
· `后台工具实施计划.md` 的 **T10 条目**：把镜像守门 ① 的判据写死为「**颜色（解剖学左右）+ 几何（非对称特征）双证据**」，并写明「**不得只依赖几何**」；
· 或：给 `v1-minimal` 增加一个**非对称姿态**变体（例如一臂抬起）→ **会重生成 fixture**（同 AB5 的基线重做注意事项）+ `generator` 版本号递增；**本轮不建议**（§7.1 的「静态站立」是规格明文）。

## 2E. 第三十轮新发现（逐条 · **AC1 ~ AC7** · 2026-12-26）

> ⚠️ **本节只写本轮新发现**；第二十五 ~ 第二十九轮（X / Y / Z / AA / AB）的**发现原文一律保留**，只更新**状态类**表述。
> 📌 **本轮 0 个 P0 / 0 个 P1 / 0 个 P2**（连续第十五轮无 P0、第十四轮无 P1、第十三轮无 P2）→ **不阻塞 T08**。

| 级别 | 数量 | 编号 |
|---|---|---|
| **P0** | **0** | ——（连续第十五轮无 P0） |
| **P1** | **0** | ——（连续第十四轮无 P1） |
| **P2** | **0** | ——（连续第十三轮无 P2） |
| **P3** | **7** | **AC1**（`schema-limits.ts` 这个「schema 的镜像」有**两处判据没被契约测试守住** → 镜像在**那两处**退化成「手抄的第二份真相源」）、**AC2**（`core/model.ts` 的**注释**与**自己的导出清单**自相矛盾）、**AC3**（读包路径的 **URI 判据比 ajv 松**（空格 / 非 ASCII 主机名）→ **口径差未登记**）、**AC4**（门禁 ⑭ 的 CommonJS 硬规则**漏掉「动态 import 的说明符不是字面量」**这一形态）、**AC5**（「**不保证**」的三块在 `read-narrowing.test.ts` 里**断言是空的** → 那个承诺**没有任何断言在守**）、**AC6**（`.gitattributes` **只覆盖 fixture** → **跑一次门禁后工作树仍然不干净**，与刚写死的「状态判据」自相矛盾）、**AC7**（「读包路径保证的子集」表**漏登记**实现里**更严**的一条：`beats.beats[]` 必须**非空**） |

### AC1 〔P3〕`schema-limits.ts` 这个「schema 的镜像」有**两处判据没被契约测试守住** → 镜像在**那两处**退化成「**手抄的第二份真相源**」

**触发条件**：改 `schema/material.schema.json` 的 **`$defs.formation_event.properties.type.enum`**（加一个事件类型）或 **`$defs.derived.properties`**（加 / 删一个派生资产）→ **契约测试不红** → 读包路径按**旧判据**判 → 与导入路径（ajv 按**新** schema 判）**各说各话，且都不报错**。

**观察（实测 · 我逐项篡改 schema 反测）**：在**全新 clone** 里把 schema 改了 **9 种**，逐次跑 `packages/material/test/schema-limits.test.ts`：

| 篡改 | 契约测试 | 篡改 | 契约测试 |
|---|---|---|---|
| `song.version_type.enum` 加一项 | **🔴 红** | `joint_names.prefixItems` 交换前两项 | **🔴 红** |
| `v1.properties.id.pattern` 改写 | **🔴 红** | `joint_roles.additionalProperties.enum` 加一项 | **🔴 红** |
| `choreo.fps.maximum` 改 999 | **🔴 红** | `track.root_format.const` 改写 | **🔴 红** |
| `v1.properties` 加一个顶层键 | **🔴 红** | **`formation_event.properties.type.enum` 加一项** | **🟢 绿（漏）** |
| | | **`derived.properties` 加一个键** | **🟢 绿（漏）** |

→ **7/9 被守住，2/9 漏**。根因（静态可查）：
· `packages/material/src/core/schema-limits.ts:69` 导出了 `FORMATION_EVENT_TYPES = ['formation_change']` —— **全仓 grep 只有这一处出现**（**导出了但没人用**）；
· 真正被读包路径用的是 **`packages/material/src/core/read.ts:681` 的内联字面量** `requireEnum(event['type'], `${path}/type`, ['formation_change'])`；
· `packages/material/src/core/read.ts:711` 同样用**内联字面量** `['landscape_video','portrait_video','formation_image','cover']` 列举 `derived` 的键；
· `packages/material/test/schema-limits.test.ts` 的 import 列表里**没有** `FORMATION_EVENT_TYPES`，也**没有** `derived` 的键集合 → **契约测试压根不查这两处**。

**影响**：**当前数据没错**（两处与 schema 现值一致）→ **不产生错误数据、不报错**；但这正是本项目反复处罚的形状（「**几层各说各话、都不报错**」）：
· schema 给 `formation_event.type` 加一个类型 → **读包路径会误拒**一个 **schema 合法**的包（**响亮的错**，但与导入路径分叉）；
· schema 从 `derived` 删掉一个键 → **读包路径仍按旧键校验**（**静默**）；
· schema 给 `derived` 加一个键 → **读包路径不校验它**（落到「嵌套未知字段不保证」那一格，**已登记**，但**分叉**仍在）。

**证据**：本轮篡改矩阵（9 种 → 7 红 2 绿）；`git grep -n 'FORMATION_EVENT_TYPES'` **全仓 1 处命中**（定义处）；`read.ts:681` / `read.ts:711` 的内联字面量；`schema-limits.test.ts` 的 import 列表。

**整改落点**：
· `packages/material/src/core/read.ts:681` → 改用 `FORMATION_EVENT_TYPES`（删掉内联字面量）；
· `packages/material/src/core/read.ts:711` → `derived` 的键集合提到 `core/schema-limits.ts`（新增 `DERIVED_ASSET_KEYS`，并在注释里指回 schema 的 `$defs.derived.properties`）；
· `packages/material/test/schema-limits.test.ts` → **把这两条加进契约断言**（枚举逐项比对 + 键集合逐项比对）→ **schema 一改，当场变红**。

### AC2 〔P3〕`core/model.ts` 的**注释**与**它自己的导出清单**自相矛盾（`normalizeFacing` 被同时写成「不导出」和「已导出」）

**触发条件**：读 `packages/material/src/core/model.ts` 的文件头注释（想知道「哪些是内部件」）→ 注释说 `normalizeFacing` **不导出** → 下一个人据此以为 `core/model` 没导它，或据此**再加一个同名导出** → **两处各说各话**。

**观察（实测）**：`core/model.ts:19-20` 的注释：

    · 朝向原语：只导**公共 API**（`normalizeFacing` / `checkFacingFrameRange` / `appendFacingOverride`
      是**内部管线零件**，不导出）；

而**同一个文件**的导出清单（`core/model.ts:44-58`）里**有** `normalizeFacing`（第 54 行）。我的探针枚举了实际导出面（**31 个名字**）：
**`normalizeFacing` 在其中**，而 `checkFacingFrameRange` / `appendFacingOverride` **不在**（这两个与注释一致）。

**影响**：**无功能影响**（`normalizeFacing` 本身是合理的公共 API，`实施方案.md` §4.2 的清单**也列了它** → **§4.2 与实际一致**，只有 `model.ts` 的**注释**过期）；但它是 **AA3 同族**（「清单与实际导出面各说各话」）的**残留** —— 本批刚把导出面改成**显式清单**，清单旁边的说明文字**当场就与清单不一致** → 下一个人照注释改代码，会把一个**公共 API 当内部件删掉**（或反过来）。

**证据**：`core/model.ts:19-20`（注释）vs `core/model.ts:44-58`（导出清单）；本轮探针的 31 个导出名清单（§0.31.2 第 13 行）。

**整改落点**：`packages/material/src/core/model.ts:19-20` —— 把 `normalizeFacing` 从「内部管线零件，不导出」那一句里**移出**（它**是**公共 API，§4.2 已登记），只留 `checkFacingFrameRange` / `appendFacingOverride` 两个；**或者**从导出清单里删掉它 —— 二选一，但**注释与清单必须一致**。

### AC3 〔P3〕读包路径的 **URI 判据比 ajv 松**（WHATWG `new URL` 接受空格并百分号编码、接受非 ASCII 主机名）→ **口径差未登记**

**触发条件**：`source.url`（或 `song.official_url`）里带**空格**或**非 ASCII 主机名**（IDN）→ **ajv 拒 / 读包路径放行** → 两层**分叉**（读包路径更松）→ 而 `实施方案.md` §3.2 的「读包路径保证的子集」表把这一行写成「可解析的**绝对 URI**」，**读起来像是与 schema 同口径**。

**观察（实测 · 5 个 URI 变体，两层对照）**：

| `source.url` 取值 | ajv 导入路径 | 读包路径 |
|---|---|---|
| `"https://example.com/a b"`（**含空格**） | **拒**（SchemaValidationError） | **放行**（WHATWG `new URL` → `https://example.com/a%20b`） |
| `"https://例え.テスト/"`（**非 ASCII 主机名**） | **拒**（ajv-formats 的 `uri` 正则只认 ASCII） | **放行**（`new URL` 接受） |
| `"not a uri"` | 拒 | 拒（PackageShapeError） |
| `"//evil.example/x"` | 拒 | 拒 |
| `"foo:bar"` | 放行 | 放行 |

**影响**：**不产生错误数据**（读包路径**更松**，不是更严 → 不会误拒合法包）；但：
· **「schema 是唯一真相源」的口径在 URI 这一格上**对不上**（两层判定不同）；
· `source.url` 是**权属记录**（`AGENTS.md` §5.4「今天不记两年后补不上」）→ 一个**带空格**的 URL 会**静默**进入产品端；
· 该口径差**没有登记**在「读包路径保证的子集」表里 → 下一个实现者可能**照表收紧**（→ 变成比 ajv 更严 → **分叉**）或**照表放行**（→ 继续不一致）。

**证据**：本轮 5 个 URI 变体的两层对照（§0.31.2 之后的 URI 边界实测）；`packages/material/src/core/read.ts` 的 `requireUri`（用 `new URL(text)` 纯解析，不发网络）；`实施方案.md` §3.2 的「读包路径保证的子集」表「`source.url` / `song.official_url`」那一行。

**整改落点（二选一）**：
· **登记**：在 `实施方案.md` §3.2 的表里把那一行改成「**可解析的绝对 URI（WHATWG `new URL` 口径 —— 比 schema 的 `format: uri` 略松：接受空格与非 ASCII 主机名）**」；
· **收紧**：`read.ts` 的 `requireUri` 改成与 ajv-formats 同口径（拒绝空白字符 + 只接受 ASCII 主机名）→ 但**要确认不会比 ajv 更严**（否则又是分叉）。

### AC4 〔P3〕门禁 ⑭ 的 CommonJS 硬规则**漏掉「动态 import 的说明符不是字面量」**这一形态

**触发条件**：在 `core/model` 的**运行期可达**模块里写 `const spec = 'ajv'; const mod = await import(spec);` → **门禁 ⑭ 绿**（实测）→ 「`core/model` 的可达集不含 ajv」这条保证**仍可被绕过** → ajv 进移动端 bundle（**X6 的收益当场归零**），而**门禁照样绿**。

**观察（实测 · 7 种形态）**：`require('ajv')` / `require('node:path')` / `createRequire(...)(...)` / `createRequire` 存变量再调 / **动态 `import('ajv')`** → **全部红**；
**`const s = 'ajv'; await import(s)` → 🟢 绿**；`const r = require; r('ajv')` → 🟢 绿（但 ESM 里 `require` **未定义** → 运行期**直接崩**，自防御，不算洞）。

**影响**：**与 Z2 同族**，但**触发面窄得多**（要写成「非字面量说明符的动态 import」）→ **不阻塞**；不过实施方自己的论证（「本仓是纯 ESM，这两种写法**没有合法用途**」）**同样适用于动态 import** → 补一条禁令成本极低。

**证据**：本轮 7 形态矩阵（§0.31.1 第 4 行）；`scripts/check.mjs` 的 `collectModuleDependencies` 只用 `/\bimport\s*\(\s*['"]([^'"]+)['"]\s*\)/g` 匹配**字面量**说明符；`findCommonJsLoaders` 只查 `require` / `createRequire`。

**整改落点**：`scripts/check.mjs` 的 `findCommonJsLoaders`（或 ① 的 ajv 检查）**加一条**：可达模块里禁止「**动态 import 且说明符不是字符串字面量**」（正则 `/\bimport\s*\(\s*(?!['"])/`）。

### AC5 〔P3〕「**不保证**」的三块在 `read-narrowing.test.ts` 里**断言是空的** → 那个承诺**没有任何断言在守**

**触发条件**：将来有人给读包路径**加上** `annotations.sections` 的校验（或者反过来：把它**删掉**、让读包路径开始**拒收**脏的 `sections`）→ **测试全绿** → 「不保证」这条**承诺**（它同时是**类型承诺**：`ReadAnnotations.sections` 是 `unknown`）**无人看守**。

**观察**：`packages/material/test/read-narrowing.test.ts` 的「不保证」用例只断言了

    expect(material.annotations?.sections).toBeUndefined();
    expect(material.annotations?.point_part).toBeUndefined();
    expect(material.annotations?.cues).toBeUndefined();

—— 这是「**基包里本来就没有这三块**」，**不是**「这三块**乱填也不校验**」；**没有任何一条断言**注入脏值再验证**仍被放行**。

**影响**：**当前行为是对的**（我实测：读包路径对 `sections` / `point_part` / `cues` **确实不校验**）→ **不产生错误数据**；但这三条**正是「不保证」登记的**全部内容**，而它们**没有测试在守** → 一条「**登记了 ≠ 会被做 ≠ 会被验**」的缝（本项目的核心教训）。

**证据**：`packages/material/test/read-narrowing.test.ts` 的「读包路径**不保证**教学标注」用例（本轮实读）；我的探针实测读包路径**放行**任意 `sections` 值。

**整改落点**：`packages/material/test/read-narrowing.test.ts` → 加**三条许可型断言**：往 `annotations.sections` / `point_part` / `cues` 各注入一个**类型完全错误**的值（如 `sections: 12345`）→ 断言 `readMaterial` **仍不抛错**、且 `material.annotations?.sections` **原样透传**（= 「不校验」的承诺被守住）。

### AC6 〔P3〕`.gitattributes` **只覆盖 fixture** → **跑一次门禁后工作树仍然不干净**，与刚写死的「状态判据」自相矛盾

**触发条件**：Windows + `core.autocrlf=true`（本机实测）→ 全新 clone → 跑 `node scripts/check.mjs`（门禁的「生成类型 / 模型」步会**重新生成** `packages/material/src/core/material.types.ts`）→ 生成器写 **LF**，而检出态是 **CRLF** → `git status --porcelain` 报 **` M packages/material/src/core/material.types.ts`**（**假 M**）。

**观察（实测 · 全新 clone）**：
1. 跑完门禁 → `git status --porcelain` = **` M packages/material/src/core/material.types.ts`**（**非空**）；
2. `git diff --exit-code` = **0**、`git hash-object` **==** 索引 blob（**内容逐字节一致**）→ **确认是「假 M」**，与 AB1 修掉的那 8 个**同一种病**；
3. `git update-index --refresh` → 该文件报 `needs update`；
4. `git ls-files --eol` → **`i/lf w/lf attr/`** —— **没有属性覆盖它**（`.gitattributes` 只写了 `*.bin binary` 与 `packages/material/fixtures/**/*.json text eol=lf`）；
5. 而 `packages/material/fixtures/README.md` **§5.4 刚写死**的「状态判据」是：「同一命令跑完后 `git status --porcelain` **为空**（工作树不脏）」——**那条判据按仓内口径**（跑门禁之后）**不成立**。

**影响**：**不产生错误数据**（内容没变、`git diff` 为空、门禁照常绿）；但：
· **「工作树必须干净」这条最容易被 CI 用的口径，在 Windows 上仍然给出假红** → 团队的本能反应（再生成一次并提交 / 把这一步跳过）**正是 AB1 点名的那个坑**，只是换了个文件；
· **AB1 的落点只写到了 fixture**（「跑生成器 → 工作树仍干净」），而**门禁自己会生成另一个文件** → **修复面比病症面小**。

**证据**：本轮全新 clone 的门禁前后 `git status --porcelain` 对比（§3E）；`git ls-files --eol packages/material/src/core/material.types.ts` = `i/lf w/lf attr/`；`packages/material/fixtures/README.md:216-217`（两条幂等判据原文）；根 `.gitattributes`（14 行，只覆盖 `*.bin` 与 fixture 的 JSON）。

**整改落点**：
· 根 `.gitattributes` **加一行**：`packages/material/src/core/material.types.ts text eol=lf`（**生成物与 fixture 同理**：检出态 = 生成器产出 → 假 M 消失）；
· 或：把 `packages/material/fixtures/README.md` §5.4 的「状态判据」**限定到 fixture 路径**（`git status --porcelain -- packages/material/fixtures`）并**另写一条**门禁步（「跑生成器 → fixture 路径的工作树仍干净」，AB1 原本的落点，**目前仍挂在 T10**）。

### AC7 〔P3〕「读包路径保证的子集」表**漏登记**实现里**更严**的一条：`beats.beats[]` 必须**非空**

**触发条件**：照 `实施方案.md` §3.2 的「读包路径保证的子集」表**另写一个读包路径**（或照表**评审**一个实现）→ 表里 `beats.beats[]` 那一行只写「每项 `≥ 0`」→ **空网格**这条**漏掉** → 一个 `beats: []` 的包**被读进来** → 下游算节拍映射时**除零 / NaN**，且**不报错**。

**观察（实测）**：实现里 `read.ts:531-535` **明确拒收**空拍网格（`/beats/beats` → 「拍网格不能为空」）；而 **§3.2 的表**该行只写「每项 `≥ 0`」→ **表比实现松**。
（**两层一致性没问题**：schema 的 `beats.beats` 有 `minItems: 1` → ajv 也拒 → 我的对照表里 `X10 beats空` 一项 **ajv 拒 / read 拒** ✓。）

**影响**：**当前实现没有洞**（比表严）；但本项目的规矩是「**文档说的比实现严 = 假话；实现比文档松 = 洞**」——这里是**文档比实现松** → **照表实现就会漏** → 与 `AGENTS.md` §3.5 的「`beats.beats[]` 与 `beats.downbeats[]` 各至少 1 项」（审计 S4）**也不同口径**。

**证据**：`packages/material/src/core/read.ts:531-535`（实现的拒收）；`实施方案.md` §3.2「读包路径保证的子集」表的 `beats.beats[]` 那一行；`AGENTS.md` §3.5 的必填表；本轮 ajv/read 两层对照（`X10` 两层都拒）。

**整改落点**：`实施方案.md` §3.2「读包路径保证的子集」表 → `beats.beats[]` / `downbeats[]` 那一行改成「**每项 `≥ 0`；且数组**非空**（`minItems: 1`，审计 S4）**」。

## 3. 跨文件状态（实测，2026-12-25 · 第二十五轮）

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

## 3A. 跨文件状态（实测，2026-12-26 · 第二十六轮）

| 文档 / 目录 | 状态 | 残留 |
|---|---|---|
| `packages/material/src/core/parser.ts` | ✅ **12 条硬校验 + 轨长 + 版本分派全落地**；**降级只覆盖「字段缺失」** ✓；⑤ **严格升序** ✓；调用序 = **版本分派 → 降级 → ajv → 12 条 → 轨长** ✓（探针 5/5） | **解析器比 schema 更宽容**的缝**已堵死**（差分探针 10/10 ✓） |
| `packages/material/src/core/model.ts` | ✅ **新建**：静态 import 图 = **零外部依赖**、**不触达 ajv / schema JSON** ✓ | **没有解析器** → 产品端读包仍要 import `core` → **Y2** |
| `packages/material/src/core/validate.ts` | ✅ **新建**：ajv 实例 + **惰性编译**（import 后 compile = **0** 次 ✓） | 纯 Node ESM 下**可加载** ✓；**整包 core** 仍 **ERR_MODULE_NOT_FOUND**（已如实登记 ✓） |
| `packages/material/src/core/schema.ts` | ⚠️ **降级为 deprecated 别名**（→ `validate.js`） | **不在 `exports` 里**（外部不可达）→ 计划 §4.4 `:534` 仍把它写成「ajv 实例」→ **Y5** |
| `packages/material/src/core/index.ts` | ✅ **不再**无条件 `export * from './schema.js'` ✓ | **导出面变了**（不再导出校验器）→ **Y7** |
| `packages/material/src/player/index.ts` | ✅ 仍是空壳；**边界写进了注释** | 边界**无门禁** → **Y2** |
| `packages/material/test/*` | ✅ **31 例全绿**（本轮实测：`@material/material` 3 文件 / 43 例 = **原 31 例 + 本轮探针 12 例**；`tool-web` 1 文件 / 4 例 ✓） | 逐包判据**只要求 ≥1 文件** → **Y3**；**没有 test 脚本的包被静默跳过** → **Y1** |
| `packages/material/package.json` | ✅ `exports` 增 `./core/model` 与 `./core/validate`；`ajv` / `ajv-formats` 在 `dependencies` ✓ | 映射坏了**只能靠消费端发现**（且**热缓存会掩盖**）→ **Y8** |
| `tool-web/package.json` | ✅ `test` = `vitest run`（**--passWithNoTests 已去掉** ✓） | **删掉这一行 → 整包静默消失**（门禁仍绿）→ **Y1** |
| `tool-web/test/core-consumer.test.ts` | ✅ **新建**：按包名导入 `core` / `core/model` / `core/validate`；**冷缓存下确实能挡住 exports 坏掉** ✓ | **热缓存会掩盖** → **Y8**；包一旦没有 `test` 脚本 → **Y1** |
| `scripts/check.mjs` | ✅ 「TS 单测」步改**逐包**；门禁 ⑤ 登记状态改「常开」✓ | **静默跳过无 test 脚本的包** → **Y1**；**≥1 文件阈值** → **Y3**；「与计划 §12.1 一致」是**硬编码** → **Y4** |
| `scripts/generate-types.ts` | ✅ `toTuple()` 对「`prefixItems` + 非 `false` 的 `items`」**显式抛错**（合成输入实测 ✓）；当前 schema **不误报** ✓ | 无 |
| `schema/material.schema.json` | ✅ **约束集合零变化**（**只改两处 description** ✓）；`schema_version` 未递增 ✓ | 无 |
| `实施方案.md` | ✅ §3.2 的 ② / ⑤ + 分层注**已登记**（X1 的分层注**逐字一致** ✓）；§13.9 整改记录已加 | X2 / X5 的块**语义一致、字面不同** → **Y6** |
| `后台工具实施计划.md` | ✅ §4.4 的 ② / ⑤ + 分层注**已登记**；§12.1 计数 = **8 / 2 / 3**（与登记表**逐条一致** ✓）；附录 B 的 `setRoot` **已划除** ✓ | `:534` 的 `schema.ts` 行**过期** → **Y5**；`:588` 的「逐字一致」**过度声称** → **Y6** |
| `README.md` | ✅ 「下一棒：T06」✓、「当前状态」已更新 ✓、门禁计数 **8 / 2 / 3** ✓ | 「第二十三轮」只在**历史段落**（轨迹，不是指针）✓ |
| `AUDIT.md` | ✅ **本轮重写为第二十六轮**；X1 ~ X9 的**原文保留**（§2）；实施方 §0.6 ~ §0.13 **逐字保留** ✓ | 新增 Y1 ~ Y8（§2A / §4.0A） |
| **门禁链** | ✅ **17 步**（**14 通过 / 3 跳过 / 0 失败**，退出码 0）；3 个跳过项与前两轮**完全一致**，**每条都打印原因** ✓；门禁 ⑬ 扫到 **10 个文件**（含本批新增的 `model.ts` / `validate.ts`）✓ | 无 |
| `packages/material/src/player/` · `tool/` · `fixtures/` | ✅ **未推进 T06+**（player / tool **空壳** ✓；**无 fixture 本体** ✓） | 无 |

**实施方于同日（2026-12-26）的整改**：**Y1 ~ Y8 已闭环** → 门禁链由 17 步变为 **19 步（16 通过 / 3 跳过 / 0 失败）**；
上表里标 **Y1 / Y3 / Y4** 的「残留」已由 **`scripts/gate-baseline.json`（基线登记）+ 门禁 ⑭「共享层导入边界」+ 门禁 ⑮「exports 映射完整性」**
**堵死**（逐条翻转实测见 **§0.16**）；**Y2** 的「无 ajv 入口里没有解析器」已由**无 ajv 的读包路径**（`readMaterial`）+
**门禁 ⑭** 解决（详见 §0.16 与 §4.0A）。

**探针与临时改动的复原（实测）**：本轮的探针文件（`__audit26probe.test.ts` / `__audit26exports.test.ts` / `__audit26-resolve.mjs`）**全部移出仓库目录**（存 `workspace/audit26/`）；被临时改动的文件（`tool-web/package.json`、`packages/material/package.json`、两个测试文件）**全部复原** → `git status --short` **为空** ✓（见 §1 的复原记录）。

**本轮**未**改动任何实现代码 / schema / 规格正文** —— 只写了 `AUDIT.md` 与**因审计动作而过期的指针**（计划头部一句 + README 的「最新轮次」一行）。

## 3B. 跨文件状态（实测，2026-12-26 · 第二十七轮）

| 项 | 本轮实测 | 判定 |
|---|---|---|
| **`schema/material.schema.json`** | `git diff ae49d05..8d5a745 -- schema/material.schema.json` = **空**（一行未动）✓ | ✅ |
| **生成物**（`material.types.ts` / `material_models.py`） | **不在**本提交的改动清单里；门禁 ④「生成物与仓库一致」**重生成后 `git diff` 仍为空** → **未手改** ✓ | ✅ |
| **`schema_version`** | **未递增** ✓（schema 未动 → `AGENTS.md` §3.4 规则 2 不触发；v1 尚未发布） | ✅ |
| **`AGENTS.md`（R1 ~ R21）** | **不在**本提交的改动清单里 → 红线**一条未动** ✓ | ✅ |
| **`packages/material/package.json`** | `exports` **5 条**子路径（`./core` / `./core/model` / `./core/validate` / `./player` / `./tool`）；`test` = `vitest run`（**无** `--passWithNoTests`）；`dependencies` = `{ajv, ajv-formats, three}` ✓ | ✅ |
| **`packages/material/src/core/`** | 新增 `read.ts` / `runtime.ts`；`parser.ts` 由 374 行缩到 ~150 行 —— **12 条硬校验 / 轨长校验只剩一份实现**（`read.ts` 的 `runHardChecks` / `buildTracks`；`parser.ts` **零副本** ✓） | ✅ |
| **`core/model.ts` 的可达集** | **6 个模块**（`material.types` / `stride` / `errors` / `track` / `read` / `runtime`）—— **0 个 ajv / 0 个 JSON** ✓；**运行期** ajv 实例 **0**、编译 **0**（正控 `core/index` → **9**）✓ | ✅ |
| **`core/schema.ts`** | **无第二份 Ajv 实例** ✓（只 `export … from './validate.js'`）；但仓内**无任何代码 import**它 → **不可达的死代码**（→ **Z9**） | ⚠️ |
| **`scripts/check.mjs`** | **19 步**；`GATE_REGISTRY` **15 道**（常开 10 / 条件启用 2 / 待落地 3）；门禁 ⑬ 扫 **12 个文件**（新文件在内）；门禁 ⑭ 可达集 6 个模块 | ✅ |
| **`scripts/gate-baseline.json`（新）** | 2 个包 / 5 个测试文件 / 48 个用例 —— 与实测**一致** ✓；**本身是仓内可改的台账**（→ **Z6**） | ⚠️ |
| **`packages/material/test/`** | **4 文件 / 41 例**（新增 `read.test.ts` 9 例 + `lazy-compile.test.ts` 1 例）；基包的 `joint_names` 是**共享引用**（→ **Z7**） | ⚠️ |
| **`tool-web/test/core-consumer.test.ts`** | 7 例 ✓；但它在**热 fs 模块缓存**下**会假绿**（破坏 exports 仍 7/7 绿 —— 本轮**已复现**）→ 这正是 Y8 要堵的（→ **Z8**） | ⚠️ |
| **全仓 `--passWithNoTests`** | **0 残留** ✓（且 F4 实测：即使加回来，基线比对仍会红） | ✅ |
| **探针复原** | 临时测试文件已删（`mavis-trash`）、`packages/material/package.json` / `core/*.ts` / 计划 / 基线全部 `git checkout` 复原 → **`git status` 干净** ✓ | ✅ |
## 3C. 跨文件状态（实测，2026-12-26 · **第二十八轮**）

**变更范围核对**：`git diff 35ac073..69fcafe --stat` = **11 个文件 / +1112 −22**：

| 文件 | 本轮实测状态 | 判定 |
|---|---|---|
| `packages/material/src/core/facing.ts` | **新**（277 行）· 12 个导出 · **无 ajv** ✓ | ✅ |
| `packages/material/src/core/model.ts` | 加 `export * from './facing.js'` → **无 ajv 子路径** ✓ | ✅ |
| `packages/material/src/core/index.ts` | 仍 `export * from './model.js'`（口径 =「**不得只**住在带 ajv 的入口」✓） | ✅ |
| `packages/material/src/core/track.ts` | 加 `TrackContext` + 4 个视图方法（+148 行） | ⚠️ **AA4**（公开构造参数） |
| `packages/material/src/core/read.ts` | `buildAnnotations()` = **登记口**（+59 行） | ⚠️ **AA2**（`annotations` 恒存在） |
| `packages/material/test/facing.test.ts` | **新** · **40 例** | ✅ |
| `scripts/gate-baseline.json` | `@material/material` **4→5** 文件 / **41→81** 例；`tool-web` **1/7** 不变 | ✅ |
| `AUDIT.md`（§0.22 实施记录）/ `README.md` / `实施方案.md` / `后台工具实施计划.md` | 指针与登记同步 | ✅ |
| `schema/material.schema.json` | **0 行 diff** ✓ | ✅ |
| `packages/material/src/core/material.types.ts` · `services/pipeline/src/pipeline/generated/material_models.py` | **0 行 diff** ✓（**生成物未重生成 / 未手改**） | ✅ |
| `AGENTS.md` | **0 行 diff** ✓（R1~R21 未动） | ✅ |

**门禁实测**：`node scripts/check.mjs` → **19 步 = 16 通过 / 3 跳过 / 0 失败**，`EXIT=0`；3 个跳过项**都打印了原因**（① 视觉回归 / ② parity / ③ 线上渲染器 —— 均为「尚未落地」的条件门禁，**不得删**）。

**单测实测**：`@material/material` **5 文件 / 81 例全绿**；`tool-web` **1 文件 / 7 例**；门禁「与基线一致」✓。

**探针与还原**：本轮共造 **13 个运行时探针 + 4 个变异探针 + 1 个门禁翻转探针**；探针文件写在 `packages/material/test/zz-audit-probe.test.ts`（**已删除**）与 `workspace/audit-probe/`（**已 gitignore**）；变异与门禁探针改动的 3 个源文件**已逐字还原**（`git diff --stat` 为空、`git status` 干净 —— §3C 的还原核对见本轮交付记录）。

**未推进**：T07 及以后**均未开始**（player / tool **空壳** ✓、**无 fixture 本体** ✓）。

## 3D. 跨文件状态（实测 · 2026-12-26 · **第二十九轮**）

| 项 | 实测 |
|---|---|
| **提交范围** | `git show --stat d9152b4` → **23 个文件 / +2514 −12**（父提交 = `66ea6d2`）✓ |
| **契约零变化** | `git diff 66ea6d2..d9152b4 -- schema/material.schema.json` → **0 行**；`AGENTS.md` / `scripts/generate-types.ts` / `scripts/generate-models.py` → **0 行**；`schema_version` 仍为 1 ✓ |
| **`src/core` 未动** | `git diff 66ea6d2..d9152b4 --stat -- packages/material/src` → **空** → **Z1 / Z2 / AA1 仍未清**（第二十八轮的 P2 依旧在） |
| **`.bin` 入库** | `git ls-files packages/material/fixtures` → **5 个 `.bin`**；`git check-ignore -v` → **退出码 1**（不命中）；`git status --ignored` 里无 `.bin` ✓ |
| **确定性** | 生成器**连跑两次** → `git status --porcelain` 空、`git diff --stat` 空；重生成 vs 已入库 blob 的 `git hash-object` —— 抽样 9 个文件**全同** ✓ |
| **门禁** | `node scripts/check.mjs` → **19 步 / 16 通过 / 3 跳过 / 0 失败**，退出码 **0**；跳过项 = 视觉回归 / 跨宿主 parity / 线上渲染器校验（**每条打印原因**）✓ |
| **探针复原** | 4 次 fixture 变异 + 2 次类型检查变异 + 1 次闭区间探针，全部 `git checkout --` 还原；收尾 `git status --porcelain` **空**、`git diff --stat` **空** ✓ |
| **临时文件位置** | 全部在 `workspace/audit-t07/`（**已 gitignore**）；唯一进过仓内的临时探针文件 `packages/material/test/zz-audit-probe.test.ts` 已**移出**到 `workspace/audit-t07/`（仓内已无残留）✓ |
| **收尾时的**工作树**状态** | 探针全部还原后，fixture 的 JSON 回到 **`git checkout` 出来的 CRLF 态**（= **全新 Windows 检出的真实状态**）→ 此时 `pnpm test` **红 1 条**、门禁退出码 **1**（= **AB1** 的现场）；跑一次 `pnpm -F @material/material fixtures` 即绿、但工作树随即**变脏**（8 个 M）。**审计不替实施方选状态** → 落点见 **AB1**。 |
| **门禁（收尾复跑）** | **检出态**（CRLF）：`node scripts/check.mjs` → **15 通过 / 3 跳过 / 1 失败**（失败步 = 「TS 单测」，因 AB1）；**生成态**（LF）：**16 / 3 / 0**、退出码 **0** ✓ —— **两个状态都实测过** |
| **未推进** | **T08 及以后全部未开始**（player / `renderAt` / 视觉基线 / 镜像守门 ① / 导出 / 产品端）—— 与实施方的记录一致 ✓ |

## 3E. 跨文件状态（实测 · 2026-12-26 · **第三十轮**）

| 项 | 实测 |
|---|---|
| **提交范围** | `git show --stat 0fe31d5` → **24 个文件 / +2053 −138**（父提交 = `e2fe407`）✓ |
| **契约零变化** | `git diff e2fe407..0fe31d5 -- schema/material.schema.json AGENTS.md` → **0 行** ✓；两个生成物（`material.types.ts` / `material_models.py`）**未出现在改动清单里**（未手改）✓；`schema_version` 仍为 1 ✓ |
| **红线未动** | `AGENTS.md` **不在**改动清单里 → **R1 ~ R21 一条未动** ✓（§11 的三步**不触发**） |
| **依赖口径（AGENTS.md §4）** | `packages/material/package.json` 的 `dependencies` = `{ajv, ajv-formats, three}` ✓（`ajv-formats` 随 `ajv` 一并引入，**只在 `core/validate` 一侧**）；**`core/model` 的运行期可达集 = 8 个模块**（`model` / `material.types` / `stride` / `errors` / `track` / `facing` / `read` / `schema-limits`）→ **0 个 ajv / 0 个 schema JSON** ✓；`schema-limits.ts` **只 import 类型** ✓；`runtime.ts` 只被**类型导出**引用 → **不进入运行期图**（因此注入 `require()` 到它**不会**触发门禁 ⑭ 的硬规则 —— 这是**正确**的：它被 `verbatimModuleSyntax` 整条擦除） |
| **门禁（全新 clone）** | `node scripts/check.mjs` → **19 步 = 16 通过 / 3 跳过 / 0 失败**，退出码 **0** ✓；3 个跳过项**都打印了原因**（① 视觉回归 / ② 跨宿主 parity / ③ 线上渲染器校验）✓ |
| **门禁（CRLF 检出态）** | 同一 clone（`core.autocrlf=true` → 检出态 CRLF，但 fixture JSON 被 `.gitattributes` 钉成 LF）→ **同样 16 / 3 / 0** ✓ |
| **门禁登记表** | 门禁 ⑲ **实读** `后台工具实施计划.md` §12.1 → **15 道**（常开 10 / 条件启用 2 / 待落地 3）= `GATE_REGISTRY` ✓ **未增未删** |
| **门禁 ⑬** | 共享层红线 grep **扫 14 个文件**（core 13 + player 1）→ **新增的 `schema-limits.ts` / `read.ts` 都在内** → 通过 ✓（两者均无 `Math.random` / `fetch` / `localStorage` / `performance.now`） |
| **门禁 ⑭（反向实测）** | 注入 `require('ajv')` / `require('node:path')` / `createRequire(...)(...)` / `createRequire` 存变量 / 动态 `import('ajv')` → **五种全红**（并**点名文件**）；`await import(<非字面量>)` → **绿**（→ **AC4**）；`const r = require` → 绿但 ESM 里 `require` **未定义** → 运行期**直接崩**（自防御） |
| **单测** | `@material/material` **8 文件 / 183 例**、`tool-web` **1 文件 / 7 例** = **9 文件 / 190 例**，与 `scripts/gate-baseline.json` **逐项一致** ✓ |
| **fixture 二进制** | **5 个 `.bin` 的 blob 与 `d9152b4` 逐字节相同**（`git rev-parse` 比对）✓；4 个 `fixture-meta.json` 的 `generator` = **`make-fixtures.ts@2`** ✓；**从 `.bin` 逐帧复算**：3 条 full 轨**每帧最低脚恒 = 0.000000**、**髋高恒 = 0.95** ✓ |
| **行尾（AB1）** | `git ls-files --eol packages/material/fixtures` → fixture 的 JSON = **`i/lf w/lf attr/text eol=lf`**、`.bin` = **`i/-text w/-text attr/-text`**（**attr 列不是 `unspecified`** ✓）；手工把某个 fixture 的 JSON 改成 CRLF → 单测**仍绿**（183 例）✓；跑生成器 → `git status --porcelain` **空** + `git diff --exit-code` **0**（**两条幂等判据都过**）✓ |
| **导出面** | `core/model` 的实际导出 = **31 个名字**（探针 `Object.keys`）；`FullTrack` / `RootTrack` / `TrackContext` / `checkFacingFrameRange` / `appendFacingOverride` / `narrowV1` / `runHardChecks` / `buildTracks` / `finalizeMaterial` **全部拿不到** ✓；`normalizeFacing` **在**（→ **AC2**） |
| **探针与还原** | 探针共 **5 个临时测试文件 + 3 个 node 脚本**，全部落在 `workspace/audit30-clone` 与 `workspace/audit30-nogitattr`（**已 gitignore**）；**对源文件的所有临时改动都用 `git checkout --` 还原**；收尾 `git status --porcelain` **空**、`git diff --exit-code` **0** ✓ |
| **未推进** | **T08 及以后全部未开始**（player / `renderAt` / 视觉基线 / 镜像守门 ① / 导出 / 产品端）—— 与实施方的记录一致 ✓ |

> ⚠️ **本轮的一次自曝**：审计过程中我**误用**了「脚本的工作目录」，让一个**破坏 schema 的脚本**在**真实仓**上跑了一次 → `schema/material.schema.json` 被改写（+ `packages/material/fixtures/v1-minimal/package.json` 的行尾变化）→ **已用 `git checkout --` 逐字还原**（`git status --porcelain` 空、`git diff --exit-code` = 0、`git ls-files --eol` 与 HEAD 一致）→ **未入库、未影响任何结论**（该次篡改发生在**取证之后**，且 §0.31.1 的篡改矩阵是在 **clone** 里重跑出来的）。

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
### 4.0A 第二十六轮：Y1 ~ Y8 —— **本轮新增**（X1 ~ X9 + W1 的整改复审 · 2026-12-26）

| # | 发现 | 级别 | 状态 |
|---|---|---|---|
| **Y1** | 门禁「TS 单测」**静默跳过没有 `test` 脚本的包** → 删一行 json 就能让 X7 的守门连同整个包一起消失，门禁**全绿** | P2 | ✅ **闭环**（2026-12-26：新增 `scripts/gate-baseline.json`「**谁必须被测**」登记 —— 登记了的包**没有 `test` 脚本** → 红；未登记的包 → 红；翻转实测 EXIT=1 ✓；见 §0.16） |
| **Y2** | X6 的「无 ajv 入口」**不含解析器** → 产品端 / player 读包只能 import `core` → **ajv 照样进移动端**；边界**只写在注释里**，**无门禁** | P2 | ✅ **闭环**（2026-12-26：新增**无 ajv 的读包路径** `readMaterial`（在 `core/model` 里）+ **新门禁 ⑭「共享层导入边界」**；朝向原语口径已写进计划 §4.4 / 附录 B **T06**；见 §0.16） |
| **Y3** | 逐包判据只要求「每包 ≥ 1 个测试文件」→ 删掉**一半**测试，门禁照样绿 | P3 | ✅ **闭环**（2026-12-26：每包登记**预期测试文件数 / 用例数**，门禁**逐条比对**；翻转实测 EXIT=1 ✓；见 §0.16） |
| **Y4** | 门禁自检那句「与计划 §12.1 一致」是**硬编码字面量**，不读计划 → 计划改了计数它照旧说「一致」 | P3 | ✅ **闭环**（2026-12-26：自检**真读**计划 §12.1（清单条目数 + **机器可读**计数行），读不到即红；翻转实测 EXIT=1 ✓；见 §0.16） |
| **Y5** | 计划 §4.4 `:534` 仍把 `core/schema.ts` 写成「ajv 实例」→ **同文档自相矛盾**（`:592` 说它已改成兼容别名） | P3 | ✅ **闭环**（2026-12-26：文件表补齐 `core/model.ts` / `core/validate.ts` 等 + 旧行改为「T05 当时的落点记录」；见 §0.16） |
| **Y6** | §0.13 的「两份清单**逐字一致**（X1 / X2 / X5）」**只在 X1 成立** → **过度声称**（语义一致 ✓） | P3 | ✅ **闭环**（2026-12-26：措辞改成「**口径一致**（逐字只在 X1 的分层注成立）」，两处**同批**改；见 §0.16） |
| **Y7** | `@material/material/core` 的**导出面**本批变了（不再导出校验器）→ **无登记**（低风险：编译期报错，不是静默） | P3 | ✅ **闭环**（2026-12-26：导出面清单登记在 `实施方案.md` §4.2（唯一真相源）+ 计划 §4.4 + 本文件 §0.13 的落点补记；见 §0.16） |
| **Y8** | X7 的守门在**热 fs 模块缓存**下被**掩盖**（破坏 `exports` 仍绿）→ 本地门禁可能给假绿 | P3 | ✅ **闭环**（2026-12-26：**新门禁 ⑮「exports 映射完整性」**（静态、与缓存无关）+ vitest 步**冷缓存**；翻转实测 EXIT=1 ✓ —— 并修掉了「pnpm 多传一个 `--` → 缓存参数失效 → 假绿」；见 §0.16） |

> **X1 ~ X9 + W1 的状态（本轮复核，见 §0.14 / §0.15）**：X1 / X2 / X3 / X5 / X7 / X8 / X9 / W1 = ✅ **真闭环**；**X4 = ⚠️ 主体闭环、留一个洞**（**Y1 / Y3**）。
> **X6 = ⚠️ 结构闭环、目标未达成**（**Y2**）→ §4.0 的「✅ 闭环」在**结构**上成立、在**「产品端不拖 ajv」这个目标**上**尚未成立**（本轮不改写原判定原文，只在此登记状态）。
> **2026-12-26 更新**：**Y2 已闭环** —— 新增**无 ajv 的读包路径**（`readMaterial`，住在 `core/model`）+ **新门禁 ⑭「共享层导入边界」**（静态 import 图 + 白名单）→ 「产品端不拖 ajv」现在**有路径、也有门禁**（见 §0.16）。
>
> **2026-12-26（第二十七轮复核）**：**Y1 / Y3 / Y4 / Y5 / Y6 / Y7 / Y8 = ✅ 真闭环**（本轮**自翻转探针**逐条实测全红，见 §0.17）；
> **Y2 = ✅ 结构与运行期闭环**（`core/model` 运行期 ajv 实例 **0**、正控 `core/index` 为 **9**）**+ ⚠️ 边界未登记 / 守门留洞**（**Z1** 读包路径的收窄子集未登记 + `Material.pkg` 的类型**承诺了运行期没有的东西**；**Z2** 门禁 ⑭ **漏 `require()` 风格**）→ **T08 开工前必须清**。
> （本表**不改写**原判定原文，只在此登记状态 —— 审计 D5 的口径。）

### 4.0B 第二十七轮：Z1 ~ Z9 —— **本轮新增**（Y1 ~ Y8 的整改复审 · 2026-12-26）

| # | 发现 | 级别 | 落点 | 状态 |
|---|---|---|---|---|
| **Z1** | 读包路径的「运行期收窄」是 schema 的一份**更弱的第二契约**，而 `Material.pkg` 仍被类型成 `V1` → **32 个 schema-illegal 值里 30 个静默穿过**（类型系统承诺了运行期没有的东西） | **P2** | `packages/material/src/core/read.ts`（`narrowV1` + `return root as unknown as V1;`）+ `core/runtime.ts`（`pkg: V1`）+ **`实施方案.md` §3.2 / 计划 §4.4 增「读包路径保证的子集」登记** | ✅ **闭环**（2026-12-26 整改批次：`narrowV1` **30/30 拒收** + `ReadPackage`（**不再是 `V1`**）+ §3.2 / §4.4 的「读包路径保证的子集」**已登记**；**第三十轮独立实测复核通过** —— 见 §0.31 / §0.32） |
| **Z2** | 门禁 ⑭ 的静态 import 图**不认识 `require()` 风格** → 「`core/model` 无 ajv」可被一行代码绕过且门禁照样绿 | **P2** | `scripts/check.mjs` 的 `collectModuleDependencies()`（补 `require` / `createRequire`）**或**门禁 ⑭ ① 加「可达模块禁止 `require`」硬规则 + **反例用例** | ✅ **闭环**（2026-12-26 整改批次：`collectModuleDependencies` 认识 `require()` / `createRequire()` + 门禁 ⑭ ① 的「**可达模块禁止 CommonJS 加载**」**硬规则**；**第三十轮反向探针实测能红并点名文件** —— 见 §0.31 / §0.32；残留 **AC4**） |
| **Z3** | 门禁 ⑭ ① **不跨包**追依赖 → 跨包传递依赖不在守门范围（边界未登记） | P3 | `scripts/check.mjs` 门禁 ⑭ ① 扩到「本包 + 直接依赖的 workspace 包」，**或**把边界**如实登记**进 `GATE_REGISTRY.note` 与 `实施方案.md` §4.2 | ⏳ **仍未闭环**（**不在本批范围** —— §7D.1 只点了 Z1 / Z2 / AA1 / AB1 ~ AB6；P3，**不阻塞 T08**） |
| **Z4** | 门禁 ⑮ **只覆盖 `packages/material`**，且只核对「已登记的目标文件存在」→ **漏一个子路径 = 一个洞** | P3 | `scripts/check.mjs` 的 `stepExportsMap()`：扫**全部 workspace 包** + **反向**核对「入口文件都已在 `exports` 登记」 | ⏳ **仍未闭环**（**不在本批范围**；P3，**不阻塞 T08**） |
| **Z5** | 计划的「机器可读计数行」有**两份副本**（`:662` / `:2087`），门禁 ⑲ **只查一份** | P3 | `后台工具实施计划.md:662` 改成**引用**「计数行见 §12.1」；**或**门禁 ⑲ 核对**每一处**计数行 | ⏳ **仍未闭环**（**不在本批范围**；P3，**不阻塞 T08**） |
| **Z6** | `gate-baseline.json` 是**仓内可改的台账**（删测试 + 改基线 = 门禁全绿）—— **事实登记，非缺陷** | P3 | `scripts/gate-baseline.json` 的 `$comment` + 本文件 **如实登记**；可加「脚本必须真的跑 vitest」作为第二道交叉（F2 已证其成立） | 🆕 **登记** |
| **Z7** | 测试基包 `makeBasePackage()` 的 `joint_names` 是**共享常量引用** → 就地改它会**污染同文件后续用例** | P3 | `packages/material/test/helpers/base-package.ts` → `joint_names: [...JOINT_NAMES]` | ✅ **闭环**（2026-12-26 整改批次：`joint_names` / `joint_roles` / `joint_parents` **各建一份**；**第三十轮独立探针**实测「就地改 A → B 不受影响」—— 见 §0.31） |
| **Z8** | Y8 的「pnpm 多传一个 `--` → 缓存参数失效」**复现不出来**；**承重的是冷缓存本身**（热缓存假绿已复现） | P3 | `scripts/check.mjs` 的 `stepVitest()` 注释 + 计划 §12.1 的 Y8 说明：改成「冷缓存承重」并**写上可复现步骤** | ⏳ **仍未闭环**（**不在本批范围**；措辞类，P3，**不阻塞 T08**） |
| **Z9** | `core/model` 对外导出**内部流水线零件**（可绕过收窄）+ §4.2 的导出面清单**与实际导出面不一致**；`core/schema.ts` 是**不可达死代码** | P3 | `core/model.ts` 的 `export * from './read.js'`（收窄导出面）**或** §4.2 补齐清单并写明「内部件」；`core/schema.ts` 删除或注明「无人引用」 | 🚧 **主体闭环**（2026-12-26 整改批次：**导出面改成显式清单**（内部件不导出）+ §4.2 清单同步 = 本条前半段已闭环；残留：**`core/schema.ts` 仍是不可达死代码** + `core/model.ts` 的**注释**与导出清单矛盾 → **AC2**；P3，**不阻塞 T08**） |
### 4.0C 第二十八轮：AA1 ~ AA5 —— **本轮新增**（T06 的实施复审 · 2026-12-26）

| # | 结论 | 级别 | 状态 |
|---|---|---|---|
| **AA1** | 「8 个边界全部命中」**只在双精度输入上成立** → **float32 落盘**让 **4/8** 个边界落进相邻扇区（**不报错**） | **P2** | ✅ **闭环**（2026-12-26 整改批次：新增写入侧原语 `snapFacingToSectorCenter` + `实施方案.md` §4.2 写死**写入侧口径** + **float32 路径用例**（8/8 命中 + 「不吸附则 4/8 翻面」对照）；**第三十轮反向探针**（把吸附改成恒等）→ **2 条当场变红** —— 见 §0.31 / §0.32） |
| **AA2** | 运行时 `annotations` **恒存在**（空数组）→ 导出物**凭空多一个 `annotations` 块**（「数据契约零变化」在**形状**层不成立） | P3 | ✅ **闭环**（2026-12-26 整改批次：`实施方案.md` §3.2 / 计划 §4.4 **已登记**「读包后 `annotations` 恒存在 → 导出**原样带出**（含空的 `facing_overrides`）」；第三十轮复核通过） |
| **AA3** | 本批把 **4 个内部辅助**导出成公共 API，**未登记**进 §4.2 的导出面清单（**Z9 同族，且扩大了那个面**） | P3 | 🚧 **实质闭环**（2026-12-26 整改批次：`core/model.ts` 改成**显式导出清单**（内部件不导出）+ `实施方案.md` §4.2 的清单**逐名同步**（第三十轮实测 31 个导出名一致）；残留：**`core/model.ts` 自己的注释**与导出清单矛盾 → **AC2**；P3，**不阻塞 T08**） |
| **AA4** | `TrackContext` 让**帧率**与**登记口**变成**公开可指定**的构造参数 → 登记可落进**脱离包**的数组（**不报错**） | P3 | ✅ **闭环**（2026-12-26 整改批次：`TrackContext` / `FullTrack` / `RootTrack` **不导出**（只导接口）；**第三十轮探针实测外部确实拿不到**） |
| **AA5** | `checkFacingFrameRange` 允许**零长度区间** → 登记一条**什么都不覆盖**的记录 | P3 | ✅ **闭环**（2026-12-26 整改批次：`checkFacingFrameRange` 改成 `start >= end` 即拒；`flipFacing(5,5)` / `recordFacingOverride(5,5)` **均抛错**，包内**不多出**那条记录） |

### 4.0D 第二十九轮：AB1 ~ AB6 —— **本轮新增**（T07 实施复审 · 2026-12-26）

| 编号 | 级别 | 一句话 | 落点 | 状态 |
|---|---|---|---|---|
| **AB1** | **P1** | fixture 的**行尾没钉死** → Windows 上**全新检出**时**项目自己的单测红 1 条**；跑一次生成器后工作树**变脏**（8 个 M） | 仓根 **新增 `.gitattributes`** + `fixtures/README.md` §5.4 / §11（幂等判据写死为两条）+ T10 的门禁步（内容 + 状态双判据） | ✅ **闭环**（2026-12-26 整改批次：仓根 **新增 `.gitattributes`** + 比对**行尾无关** + CRLF 检出态反例 + §5.4 的**两条幂等判据**；**第三十轮全新 clone 实测 19 步全绿** + **反向探针**（删掉 `.gitattributes` → 8 个假 M 原样复现）—— 见 §0.31 / §0.32；残留 **AC6**） |
| **AB2** | P3 | `dsin`/`dcos` 的**归约与折叠分支从未被断言覆盖**；注释的「截断误差 < 1e-15」与实测（**2.46e-15**，舍入主导）不符 | `test/fixtures.test.ts`（特征点表 + 归约不变式）+ `make-fixtures.ts:243` 注释 | ✅ **闭环**（2026-12-26 整改批次：**特征点表** + 归约/折叠不变式 + 注释口径更正（截断 < 1e-18；实测 ≈ 2.5e-15，**舍入主导**）；**第三十轮反向探针**（折叠分支写反）→ **2 条变红**且**点名病根**） |
| **AB3** | P3 | 覆盖区间的**读侧**语义（秒 → 帧、半开）只在**测试的私有 helper** 里，core **没有**读侧原语 | `src/core/facing.ts`（新增 `coveredFrameRanges`）+ `test/fixtures.test.ts:170` 改调用 + `实施方案.md` §4.2 导出面 + `fixtures/README.md:349` | ✅ **闭环**（2026-12-26 整改批次：`core/facing.ts` 新增**读侧**原语 `coveredFrameRanges` 并从 `core/model` 导出 + 测试改调用 + 文档同步；**第三十轮探针实测帧 44 在内 / 帧 45 不在外**） |
| **AB4** | P3 | 「`release_date` 是 `Date`」**不构成缺陷**（`Date` = `string` 的别名）—— **过度声称** | `后台工具实施计划.md` T07 记录（登记为非缺陷）**或** `scripts/generate-types.ts`（别名改 `IsoDate`） | ✅ **闭环**（2026-12-26 整改批次：T07 记录里**已划掉**并写明「`Date` 是 `string` 的别名 → 类型与运行期一致 → 无风险」；第三十轮复核通过） |
| **AB5** | P3 | 生成器把 `hip_height` **写死** 0.95 —— 与 `AGENTS.md` §3.1 的「推导值」口径相反 | `make-fixtures.ts:196-197`（改为由脚推导）+ **重生成 4 个 fixture** + `fixture-meta.json` 的 `generator` 版本递增 | ✅ **闭环**（2026-12-26 整改批次：`REFERENCE_POSE.hips` 改**局部坐标** + 新原语 `deriveHipHeight` + `liftPose` 接地 + **重生成 4 个 fixture** + `generator` → **`@2`**；**第三十轮从 `.bin` 逐帧复算**：每帧最低脚恒 = 0、髋高恒 = 0.95，且 **5 个 `.bin` blob 与 `d9152b4` 逐字节相同**） |
| **AB6** | P3 | 假人偶**几何完全对称** → 镜像守门 ① 只能靠**颜色**抓镜像 | 计划 **T10 条目**（判据写死为「颜色 + 几何」双证据）**或** 增加非对称姿态变体（会重生成基线） | ✅ **闭环**（2026-12-26 整改批次：计划 **T10 条目**里已写死「**颜色（解剖学左右）+ 几何（非对称特征）双证据**」且注明「**不得只依赖几何**」；第三十轮复核通过） |

### 4.0E 第三十轮：AC1 ~ AC7 —— **本轮新增**（整改批次的复审 · 2026-12-26）

| # | 发现 | 级别 | 落点 | 状态 |
|---|---|---|---|---|
| **AC1** | `schema-limits.ts` 这个「schema 的镜像」有**两处判据没被契约测试守住**（`formation_event.type` 的枚举 + `derived` 的键集合 —— 前者**在 `read.ts` 里是内联字面量**、`FORMATION_EVENT_TYPES` **导出了但没人用**）→ schema 一改，**契约测试不红** → 镜像在**那两处**退化成「**手抄的第二份真相源**」 | P3 | `packages/material/src/core/read.ts:681` / `:711`（内联字面量 → 改用 `core/schema-limits.ts`）+ `packages/material/test/schema-limits.test.ts`（**把这两条加进契约断言**） | 🔧 **实施方已于 T08 同批落地**（2026-12-26；落点见 §7G）—— **闭环判定归审计方**（本轮未复核） |
| **AC2** | `core/model.ts` 的**注释**（第 19-20 行）与**它自己的导出清单**（第 54 行）自相矛盾：`normalizeFacing` 被同时写成「内部管线零件，不导出」和「已导出」 | P3 | `packages/material/src/core/model.ts:19-20`（注释二选一：移出 `normalizeFacing` 或从导出清单删掉） | 🔧 **实施方已在 T08 同批修正**（2026-12-26；注释改为「`normalizeFacing` 是公共 API；`checkFacingFrameRange` / `appendFacingOverride` 是内部管线零件」→ 与导出清单**逐字一致**；**导出面本身未动**）—— **闭环判定归审计方**（本轮未复核） |
| **AC3** | 读包路径的 **URI 判据比 ajv 松**（WHATWG `new URL` 接受**空格**（百分号编码）与**非 ASCII 主机名**；ajv-formats 的 `format: uri` 两者都拒）→ **两层分叉**且**口径差未登记** | P3 | `实施方案.md` §3.2「读包路径保证的子集」表那一行**登记口径差**（或 `read.ts` 的 `requireUri` 收紧到与 ajv 同口径 —— 但**不得比 ajv 更严**） | 🆕 **待整改**（**不阻塞 T08**） |
| **AC4** | 门禁 ⑭ 的 CommonJS 硬规则**漏掉「动态 import 的说明符不是字面量」**这一形态（`const s='ajv'; await import(s)` → 门禁**绿**） | P3 | `scripts/check.mjs` 的 `findCommonJsLoaders`（或 ①）**加一条**：可达模块里禁止「**动态 import 且说明符不是字符串字面量**」 | 🆕 **待整改**（**不阻塞 T08**） |
| **AC5** | 「**不保证**」的三块（`annotations.sections` / `point_part` / `cues`）在 `read-narrowing.test.ts` 里**断言是空的**（只断言「基包里本来就没有」）→ 「不校验 → 放行」这个承诺**没有任何断言在守** | P3 | `packages/material/test/read-narrowing.test.ts` → 加**三条许可型断言**（注入**类型完全错误**的值 → 断言**仍放行**且**原样透传**） | 🔧 **实施方已于 T08 同批落地**（2026-12-26；落点见 §7G）—— **闭环判定归审计方**（本轮未复核） |
| **AC6** | `.gitattributes` **只覆盖 fixture** → **跑一次门禁后工作树仍然不干净**（生成物 `packages/material/src/core/material.types.ts` 产生**假 M**，内容逐字节一致）→ 与 `fixtures/README.md` §5.4 **刚写死的「状态判据」自相矛盾** | P3 | 根 `.gitattributes` **加一行** `packages/material/src/core/material.types.ts text eol=lf`（**或**把 §5.4 的状态判据**限定到 fixture 路径** + 另立 T10 的门禁步） | 🔧 **实施方已于 T08 同批落地**（2026-12-26；落点见 §7G）—— **闭环判定归审计方**（本轮未复核） |
| **AC7** | 「读包路径保证的子集」表**漏登记**实现里**更严**的一条：`beats.beats[]` 必须**非空**（实现抛 `/beats/beats`；表里只写「每项 ≥ 0」）→ **文档比实现松** → 照表实现就会漏 | P3 | `实施方案.md` §3.2 的表 → `beats.beats[]` / `downbeats[]` 那一行改成「**每项 ≥ 0；且数组非空（`minItems: 1`，审计 S4）**」 | 🆕 **待整改**（**不阻塞 T08**） |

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

## 5. 建议的最小动作清单（**第二十五轮 · 已于 2026-12-26 落地 · 本轮未执行**）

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

## 5A. 建议的最小动作清单（**第二十六轮 · 全部待批准 · 本轮未执行**）

> **2 个 P2 + 6 个 P3**。**没有一条阻塞 T05 的交付**（T05 的验收判据全部达标 → **T05 转「通过」**）；
> **Y1 / Y2 必须在 T08 开工前处理**（否则 player 会在无人察觉的情况下把 ajv 拖进移动端）。
> **全部不改数据契约**（`schema/material.schema.json` **不动**、生成物**不重生成**）→ **不触发 §11 的红线顺序**。

| 序 | 动作 | 改哪里 | 对应 | 级别 | 时机 |
|---|---|---|---|---|---|
| 1 | **Y1**：把「**没有 `test` 脚本的包**」从**静默 `continue`** 改成**记 fail**（或记 skip 并打印包名）；或者引入「**必须带测试的包**」登记表（少了即红） | `scripts/check.mjs` 的 `stepVitest()`（`:1094`） | **Y1** | P2 | **T08 开工前** |
| 2 | **Y2**：① 把「**读包 + 轨长校验**」拆成 **ajv 无关**的一段放进 `core/model`（或新开 `core/read`）；② 计划 §4.4 + 附录 B **T06 / T08** 写死「朝向原语与轨道构造住在哪个子路径」；③ `scripts/check.mjs` 加一条**导入边界门禁**（player / 产品端**不得** import `@material/material/core`） | `packages/material/src/core/{model,parser}.ts` + 计划 §4.4 / 附录 B + `scripts/check.mjs` | **Y2** | P2 | **T06 派活前写死口径**；**T08 前加门禁** |
| 3 | **Y3**：逐包判据从「≥1 个测试文件」加严到「**不得少于上次**」或登记每包下限 | `scripts/check.mjs`（`:1118`） | **Y3** | P3 | 顺手 |
| 4 | **Y4**：把「常开 / 条件启用 / 待落地」的期望计数写成**硬编码期望值**（8 / 2 / 3），对不上即红；或让自检**真的去读**计划 §12.1 | `scripts/check.mjs` 的 `stepGateRegistry()` | **Y4** | P3 | 顺手 |
| 5 | **Y5**：§4.4 `:534` 那一行改成「**兼容别名**（→ `validate.js`）；ajv 实例在 `core/validate.ts`」，并把 `core/model.ts` / `core/validate.ts` 补进 §4.4 的文件表 | `后台工具实施计划.md` §4.4 | **Y5** | P3 | 顺手 |
| 6 | **Y6**：把「两份清单**逐字一致**（X1 / X2 / X5）」改成「**口径一致**（X1 的分层注**逐字**一致；X2 / X5 语义一致、段落划分不同）」 | `AUDIT.md` §0.13 + `后台工具实施计划.md` `:588` | **Y6** | P3 | 顺手（措辞） |
| 7 | **Y7**：§0.13 的落点表补一行「`core` 入口不再导出校验器（校验器走 `core/validate`）」 | `AUDIT.md` §0.13 | **Y7** | P3 | 顺手（登记） |
| 8 | **Y8**：门禁加一条**静态**检查（逐条核对 `exports` 的每个目标文件**存在**）—— 与缓存无关；或让门禁的 vitest 步用一次性缓存目录 | `scripts/check.mjs` | **Y8** | P3 | 顺手 |
| 9 | ~~**X1 ~ X9 + W1 全部整改后**~~ → **T05 由「有条件通过」转「✅ 通过」** | — | — | — | ✅ **本轮已完成复核** |

## 5B. 建议的最小动作清单（**第二十七轮 · 全部待批准 · 本轮未执行**）

> **不阻塞 T06 开工**；**Z1 / Z2 必须在 T08 开工前清掉**（T08 = 真正消费 `readMaterial` 的那一棒）。

| # | 动作 | 文件 / 节 | 关联 | 级别 | 阻塞谁 |
|---|---|---|---|---|---|
| 1 | **把「读包路径保证的子集」逐字段登记**进 `实施方案.md` §3.2 + 计划 §4.4；并把 `Material.pkg` 的类型从 `V1` 改成**显式表示「已收窄但未过 schema」**的类型（**或**按 Z1 的落点 2 补齐 `narrowV1`） | `core/read.ts` + `core/runtime.ts` + 方案 §3.2 + 计划 §4.4 | **Z1** | **P2** | **T08** |
| 2 | `collectModuleDependencies()` **补 `require('…')` 与 `createRequire(...)`**；**或**门禁 ⑭ ① 加「`core/model` 可达模块**禁止 `require`**」硬规则 **+ 一条反例用例** | `scripts/check.mjs` | **Z2** | **P2** | **T08** |
| 3 | 门禁 ⑭ ① 扩到「本包 + 直接依赖的 workspace 包」，**或**把「不跨包」这条边界**如实登记**进 `GATE_REGISTRY.note` 与方案 §4.2 | `scripts/check.mjs` + 方案 §4.2 | **Z3** | P3 | T08 |
| 4 | `stepExportsMap()` 扫**全部 workspace 包** + **反向**核对「入口文件都已在 `exports` 登记」 | `scripts/check.mjs` | **Z4** | P3 | T08 |
| 5 | 计划 `:662` 的计数串改成**引用**「计数行见 §12.1」（不重复写数字） | `后台工具实施计划.md:662` | **Z5** | P3 | —— |
| 6 | 在 `scripts/gate-baseline.json` 的 `$comment` 与 §4.0B **如实登记**「基线 = 仓内可改的受控台账」；可加「`test` 脚本必须真的跑 vitest」作为第二道交叉（F2 已证其成立） | `scripts/gate-baseline.json` | **Z6** | P3 | —— |
| 7 | `makeBasePackage()` 的 `joint_names: [...JOINT_NAMES]`（修掉共享引用） | `packages/material/test/helpers/base-package.ts` | **Z7** | P3 | —— |
| 8 | `stepVitest()` 注释 + 计划 §12.1 的 Y8 说明：改成「**冷缓存承重**」并**写上可复现步骤**（破坏 exports → 热缓存绿 / 冷缓存红） | `scripts/check.mjs` + 计划 §12.1 | **Z8** | P3 | —— |
| 9 | `core/model.ts` 收窄导出面（**或**方案 §4.2 补齐清单并注明「内部件，不得绕过 `readMaterial`」）；`core/schema.ts` 删除或注明「无人引用」 | `core/model.ts` + `core/schema.ts` + 方案 §4.2 | **Z9** | P3 | —— |

> **建议顺序**：**Z1 / Z2 先做**（它们决定 **T08 的验收判据怎么写**）；Z3 ~ Z9 可与 T06 同批。

## 5C. 建议的最小动作清单（**第二十八轮 · 待批准 · 本轮未执行**）

| # | 动作 | 落点 | 级别 | 何时 |
|---|---|---|---|---|
| 1 | **把「8 个边界全部命中」改成有条件表述**，并写死精度口径：「点位在**落盘值**（float32）上算」+「**写入侧**先量化 / 先吸附到扇区中心」 | `实施方案.md` §4.2 | **P2** | **T08 开工前**（T07 可并行） |
| 2 | **加一条「经 float32 落盘」的边界用例**（当前用例走的是双精度路径，**照抄不到真实路径**） | `packages/material/test/facing.test.ts` | **P2** | 随 1 同批 |
| 3 | 登记「**读包后 `annotations` 恒存在**」+ 导出落包口径（导出保不保留空 `annotations`） | `实施方案.md` §3.2 / 计划 §4.4 | P3 | 不急 |
| 4 | 导出面清单**补齐 4 个名字**（`FacingOverrideReason` / `normalizeFacing` / `checkFacingFrameRange` / `appendFacingOverride`），或把后两个**改为不导出**（顺带收口 **Z9**） | `实施方案.md` §4.2 + `core/facing.ts` | P3 | 不急 |
| 5 | `TrackContext` **改为不导出**（或 fps / 登记口**只**由 core 从包派生）；若保留公开，**必须**登记进导出面清单 | `core/track.ts` + `实施方案.md` §4.2 | P3 | 不急 |
| 6 | `checkFacingFrameRange` 拒**零长度区间**（或明确「零长度 = 不登记」） | `core/facing.ts` + 计划 §4.4 | P3 | 不急 |

> **本轮未执行任何整改** —— 审计方**不改实现代码**；以上 6 条**待实施方整改**。

## 5D. 建议的最小动作清单（**第二十九轮 · 待批准 · 本轮未执行**）

| 编号 | 动作 | 落点 | 验收判据（可执行） |
|---|---|---|---|
| **AB1** | 钉死 fixture 的**行尾**与**幂等判据** | 仓根 **新增 `.gitattributes`**（`*.bin binary` + `packages/material/fixtures/**/*.json text eol=lf`）；`packages/material/fixtures/README.md` §5.4 / §11 | ① 全新检出后跑一次 `pnpm -F @material/material fixtures` → **`git status --porcelain` 空**且 **`git diff --exit-code` 退出码 0**；② Windows 与 Linux 各跑一次，结论一致 |
| **AB2** | 补 `dsin`/`dcos` 的**分支覆盖**并把误差口径写实 | `packages/material/test/fixtures.test.ts`（特征点表 0 / ±π/2 / ±π / ±3π/2 / ±2π / ±12.46 + `dsin(x+2π) === dsin(x)` 等归约不变式）；`make-fixtures.ts:243` 注释 | ① 把折叠分支写反 → 单测**红**（当前不会红）；② 注释里的误差数字 = 实测值（1e-18 截断 / 2.5e-15 实测） |
| **AB3** | 把覆盖区间的**读侧**语义搬进 core | `src/core/facing.ts` 新增读侧原语（半开）+ 从 `core/model.ts` 导出；`test/fixtures.test.ts:170` 改为调用 | ① 读侧实现改成闭区间 → 单测**红**且报出**病根**；② `实施方案.md` §4.2 的导出面清单同步 |
| **AB4** | 把「`release_date` 的 `Date`」这条**从待办里划掉**（或改名消歧） | `后台工具实施计划.md` T07 记录；可选：`scripts/generate-types.ts` 的别名映射 | 台账里**不再有**这条待登记缺陷；改名方案下 `schema` **0 行 diff** |
| **AB5** | 生成器**从脚推导** `hip_height` | `make-fixtures.ts:196-197` + **重生成 4 个 fixture** + `fixture-meta.json` 的 `generator` → `@2` | ① 改参考姿态的脚 y → 髋高**自动跟随**；② 重生成后**接地断言仍绿**、**字节变更已提交**、`generator` 版本号已递增 |
| **AB6** | 把镜像守门 ① 的判据**写死成「颜色 + 几何」双证据** | 计划 **T10 条目** | T10 的条目里出现该判据原文；**不得**只依赖几何 |

## 5E. 建议的最小动作清单（**第三十轮 · 全部不阻塞 T08 · 待批准 · 本轮未执行**）

> ⚠️ **本轮未执行任何整改**（审计方**不改实现代码**）；下列 7 条**全部是 P3**，**没有一条阻塞 T08**。
> **建议**：**AC1 / AC5 / AC6** 与 T08 **同批**做（它们各自只改 1 ~ 2 个文件，且都涉及「刚写死的口径」→ 趁热修）；
> **AC2 / AC3 / AC4 / AC7** 可并入下一次「措辞与口径」批次。

| # | 事项 | 落点 | 阻塞性 |
|---|---|---|---|
| 1 | **AC1**（镜像的**两处**判据没被契约测试守住） | `read.ts:681` / `:711` → `core/schema-limits.ts`；`schema-limits.test.ts` 补两条契约断言 | 不阻塞 T08 |
| 2 | **AC2**（`core/model.ts` 注释与导出清单矛盾） | `core/model.ts:19-20` | 不阻塞 T08 |
| 3 | **AC3**（URI 口径差未登记） | `实施方案.md` §3.2 的表（或 `read.ts` 的 `requireUri`） | 不阻塞 T08 |
| 4 | **AC4**（动态 import 的非字面量说明符绕过门禁） | `scripts/check.mjs` 的 `findCommonJsLoaders` | 不阻塞 T08 |
| 5 | **AC5**（「不保证」三块的断言是空的） | `read-narrowing.test.ts` 加三条许可型断言 | 不阻塞 T08 |
| 6 | **AC6**（生成物的**假 M** → 与「状态判据」矛盾） | 根 `.gitattributes` 加一行（或限定 §5.4 的判据范围） | 不阻塞 T08 |
| 7 | **AC7**（「保证的子集」表漏了「拍网格非空」） | `实施方案.md` §3.2 的表 | 不阻塞 T08 |

## 6. 本轮**未**审计的范围（明确划界 · **第二十五轮**）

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

## 6A. 本轮**未**审计的范围（明确划界 · 第二十六轮）

> 本轮**只审提交 `648bbd5` 这一批整改**（X1 ~ X9 + W1），以下内容**未审、未推进**：

| 项 | 状态 |
|---|---|
| **T06 ~ T30**（朝向原语 / player / tool / 管线 / 素材库 / 导出 / 发布） | ❌ **未开工**，本轮**未审、未推进** |
| **项目全局审计**（跨模块的全局一致性） | ❌ **不在本轮范围**（那是全局审计方的职责） |
| **产品端 bundle 体积 / 冷启动耗时** | ⚠️ **无法实测**（`web/` 不存在）→ **X6 的「+40 KB」仍是审计的假设**；本轮只核对了**结构**（import 图 + 惰性编译） |
| **「ajv 不进移动端」这个目标的**最终**达成 | ⚠️ **无法实测**（产品端不存在）→ 本轮只判定**结构上不可达**（**Y2**） |
| **纯 Node ESM 消费整个 `@material/material/core`** | ⚠️ **实测失败**（`ERR_MODULE_NOT_FOUND`）—— 但**这不在本轮整改范围**（X7 已登记的代价）；本轮只确认**如实登记**在 §0.13 ✓ |
| **`packages/material/fixtures/` 的 fixture 本体** | ❌ **未开始**（T07；规格已完整 ✓） |
| **第一 ~ 二十五轮的逐条复核** | ❌ **未复核**（本轮只复核 X1 ~ X9 + W1；**第二十五轮的发现原文未改写**） |
| **§11 三步在**同一提交内的编辑先后** | ⚠️ **无法从 git 证明**（git 只记录最终快照） |
| **实施代码 / schema / 规格正文** | ❌ **未改动** —— 本轮只写了 `AUDIT.md` 与**因审计动作而过期的指针**（计划头部一句 + README 的「最新轮次」一行） |

## 6B. 本轮**未**审计的范围（明确划界 · **第二十七轮**）

- **未审 T06 / T07 / T08 的实现** —— 本批**只做整改**，朝向原语 / player / fixture 本体**仍未开始**（全仓 grep：`facingIndex` / `flipFacing` / `recordFacingOverride` / `swapLeftRight` / `getFacingDiscrete` / `FACING_8_LABELS` → **只在注释与计划里出现，零实现** ✓）。
- **未审产品端 `web/`**（阶段 ⑨，**尚不存在**）→ 门禁 ⑭ 的「产品端侧」子判据**当前无源码可扫**（实测：只扫了 **1 个文件** = player）—— **该子判据要到 `web/` 落地才真正承重**。
- **未验三条 skip 的内容**：门禁 ①（fixture 视觉回归）、②（跨宿主 parity）、③（线上渲染器校验）—— 依赖尚未就位，**本轮只确认它们「显式 skip 且打印了原因」**。
- **未实测移动端 bundle 的字节数** —— 「ajv ≈ +40 KB gzip」是**引用既有登记**（X6 / Y2），本轮**没有**做真实打包测量。
- **未审 CI 环境**（本仓**无** CI 配置文件 → 本地 `scripts/check.mjs` 是**唯一**门禁执行点；「本地绿 ≠ CI 绿」这一层**在本仓不存在**，也**未验证**将来接入 CI 后的行为）。
- **未审 Python 侧实质逻辑**（`services/`）—— 本轮只跑门禁 ⑨⑩⑪（ruff / pytest **通过**）。
- **未做「读包路径在真实 CDN 包上的行为」**（`web/` 不存在；也没有真实素材包 —— fixtures 属 T07）。
- **未审 `实施方案.md` §13.8 / §13.10 的正文改动**（本轮只核了 §4.2 的导出面清单 = **Y7** 的落点）。
## 6C. 本轮**未**审计的范围（明确划界 · **第二十八轮**）

| 项 | 状态 |
|---|---|
| **T07 及以后的实施内容**（fixture 本体 / player / `renderAt` / 导出 / 发布 / 素材库） | ❌ **未审**（本轮只审 T06 的朝向原语）；**未推进**（player / tool 仍空壳 ✓、无 fixture 本体 ✓） |
| **产品端 bundle 体积实测** | ❌ **未实测**（`web/` 尚不存在）→「ajv 不进移动端」仍是**结构保证**，**不是**体积实测 |
| **不变式 ⑧ 的「按覆盖记录跳过被覆盖区间」那一半** | ❌ **未实现**（属 T08 / T10）—— 本轮只保证「**交换不破坏它**」与「**覆盖能被登记**」 |
| **管线侧（T15 facing.py / T17 stage_rotation.py）** | ❌ **未审**（尚未开工）—— **AA1 的写入侧口径**要在那里落地 |
| **Z1 / Z2 的整改** | ❌ **本轮未清**（Z2 的 `require()` 漏检**仍在**；Z1 的收窄子集仍未登记）→ **T08 开工前必须清** |
| **项目全局审计** | ❌ **不在本轮范围**（那是全局审计方的职责） |

## 6D. 本轮**未**审计的范围（明确划界 · **第二十九轮**）

- **未审 T08 及以后**：`@material/player`、`renderAt`、视觉基线（`__snapshots__`）、镜像守门 ① 的**实现**、导出、产品端 —— **均未开始**，本轮**不为其背书**；
- **未审真实管线**：MediaPipe 落地、P95 归一化、脚着地假设的**生产侧**实现（属 T13 ~ T17）—— 本轮只审「**fixture 作为契约样本**」这一层；
- **未做跨引擎实测**：本机只有一套 JS 引擎（Node 26.13）→ **「跨引擎逐位一致」属未验证项**；结论依据是**规范层面**的推理（`+ - * /`、`Math.floor`、`Math.round` 的语义被精确定义，而 `Math.sin` 一类不是），见 §0.29 第 9 行；
- **未做跨主机实测**：只有一台 Windows 机 → **AB1 的 Linux 侧属推断**（Linux 上 `core.autocrlf=false` → 检出与生成器都是 LF → 工作树自然干净）；
- **未审 CI 接线**：仓内**没有** `.github/workflows`（实测无 `.yml`/`.yaml`）→ 门禁目前只由本地 `scripts/check.mjs` 承担，**CI 上的实际行为未验证**；
- **未审 fixture 的**视觉**表现**：渲染器尚不存在 → 「手性对不对」本轮只有**数据级**证据（`AGENTS.md` §9 的「与源视频左右叠加」守门仍待 T10 / T18）；
- **未审** `tool-web` / `services/`（本提交未触及）；
- **不做项目全局审计**（本轮只复审 T07 这一个已完成的实施）。

## 6E. 本轮**未**审计的范围（明确划界 · **第三十轮**）

- **未做跨引擎实测**：只跑 **Windows / Node 26.13**；「跨引擎逐位一致」依赖的是**规格层面**的推理（`+ - * /`、`Math.floor`、`Math.round` 的语义被精确定义），**未在另一台引擎上验证**；
- **未做 Linux 检出态实测**：只实测了 **Windows + `core.autocrlf=true`** 的检出态；Linux（`autocrlf=false`）的检出态与生成器产出**都是 LF** → 工作树自然干净 → **本轮未跑**（**推断**，非实测）；
- **未审 CI 接线**：仓库**没有** `.github/workflows`（实测无 `.yml` / `.yaml`）→ 门禁目前只由本地 `scripts/check.mjs` 承担，**CI 上的实际行为未验证**；
- **未审 fixture 的视觉表现**：快照器尚不存在 → 只做**数据线**证据；`AGENTS.md` §9 的「与源视频左右叠加」守门测试**仍需 T10 / T18**；
- **未审 `tool-web` / `services/`**（本提交未触及）；
- **未审 `core/index.ts`（ajv 入口）的导出面**（本批未动它；§4.0A 的 Y7 已闭环）；
- **不做项目全局审计**：本轮只复审**整改批次**这一个已完成的实施；
- **未审「未来」的 player / 产品端实现**（T08 及以后**均未开始**）→ 本轮对 T08 的结论是**边界建议**，不是验收。

## 7. T06 开工前的检查清单（**给实施方** · 第二十六轮复核）

| # | 事项 | 关联 |
|---|---|---|
| 1 | 🚀 **可以开工** —— 本轮**没有一条 Y 落在 T06 的正确性上**（Y1 / Y2 是**门禁强度**与**子路径归属**问题） | — |
| 2 | 🚧 **开工前必须写死一条口径（Y2）**：**朝向原语（`facingIndex` / `getFacingDiscrete` / `FACING_8_LABELS`）必须落在**无 ajv 的子路径**（`core/model` 或新开 `core/facing`）**，**不得**放进 `core/index.ts`** —— 否则 player 为了读 `facingIndex` 必须 import `core` → **ajv 进移动端 bundle** → **X6 的收益当场归零**，且**没有任何门禁**会拦 | **Y2** |
| 3 | 🚧 **T08 开工前必须补两条门禁**：① **导入边界**（player / 产品端**不得** import `@material/material/core`）；② **逐包判据必须覆盖「没有 `test` 脚本的包」**（否则 X7 的守门可以被一行 json 关掉） | **Y1 / Y2** |
| 4 | 🚧 **T06 的 8 个边界必须写进单测**（**度域**算）：`+22.5° → 1 点` / `-22.5° → 2 点` / `+67.5° → 8 点` / `-67.5° → 3 点` / `+112.5° → 7 点` / `-112.5° → 4 点` / `+157.5° → 6 点` / `-157.5° → 5 点` | 计划 §4.4 |
| 5 | ⚠️ **区间参数一律 `startFrame` / `endFrame`（帧）**，落包才换算成秒；**帧→秒只在一处换算** | 计划 §4.4 / 第十轮 H4 |
| 6 | ⚠️ **`swapLeftRight` 必须「交换 l_/r_ 槽位值 + `facing += π`」**（不是「交换 + X 取反」）→ 交换后**不登记**覆盖记录 | 计划 §4.4 / AGENTS.md §9 |
| 7 | ⚠️ **`setFacing` 是逐帧原语、不登记**；`flipFacing` / `recordFacingOverride` **由 core 登记**（职责在 core，不在 UI） | 计划 §4.4 / 方案 §4.2 |
| 8 | ✅ **T05 的验收判据已全部达标**（X1 ~ X9 + W1 本轮复核：8 条真闭环 + X4 主体闭环）→ **T05 转「✅ 通过」** | §0.14 / §0.15 |
| 9 | ✅ **类型已经可用**：`joint_names` 是 **19 元组字面量** → 写 fixture / 解析器**不需要 `as never[]` 强转** ✓ | **V1**（第二十三轮闭环） |
| 10 | ✅ **门禁 ③ / ④ / ⑥ 已转 fail** ✓；门禁 ⑬ 已扫到本批新增的 **`model.ts` / `validate.ts`** ✓（共 10 个文件） | **M7** / **J5** |
| 11 | ✅ **数据契约零变化**（schema 的**约束集合**未动、只改 description）→ **v1 字段集仍可调**（§3.4 规则 2）→ 若 T06 之后要改契约，**现在改仍免费** | **AGENTS.md** §3.4 / §12 |
| 12 | ⏳ **W1 已闭环**（`toTuple()` 对「`prefixItems` + 非 `false` 的 `items`」**显式抛错** —— 合成输入实测 ✓） | **W1**（第二十四轮） |
| 13 | ⏳ **本轮新增的 Y1 ~ Y8**：按 §5A 的动作清单处理（**Y1 / Y2 在 T08 之前**） | **Y1 ~ Y8** |

---


## 7B. T06 开工前的检查清单（**给实施方** · **第二十七轮复核**）

> ✅ **本轮结论：T06 可以开工**（§0.21）。下面是**派活口径**与**验收判据** —— 实施方可**直接照单派活**。

### 7B.1 两条**必须写进 T06 条目**的条件

| # | 条件 | 为什么（**本轮实测**） | 谁守 |
|---|---|---|---|
| **C1** | **朝向原语必须住在无 ajv 的子路径（`core/model`）** —— 计划 §4.4 `:1018-1023` + 附录 B **T06** `:2316-2322` **已写死**；门禁 ⑭ 第 ③ 条**实测能红**（把 `facingIndex` / `flipFacing` 放进 `core/index.ts` → **[失败]**「朝向原语只住在带 ajv 的入口上」）✓ | **Y2 的派活口径**（不写死 → ajv 随 player 进移动端，X6 的收益归零） | **门禁 ⑭ ③** |
| **C2** | **`recordFacingOverride` 写出的 `facing_overrides` 记录必须字段齐全**（`member_id` / `start` / `end` / `reason` 四个都在、值合法）—— T06 的单测必须给「**缺 `start`/`end`**」「**`reason` 不在 enum**」各一条**反例** | 读包路径**只查 ⑦⑪**（区间序 + 成员存在），**不查** `reason` 枚举、**不查** `start`/`end` 是否存在 → **Z1 的 B28 / B29**（实测：两种都**静默穿过**） | T06 单测 |

### 7B.2 T06 的**任务边界建议**（实现方该做什么 / 不得做什么）

**该做**（计划 §4.4 已登记 `packages/material/src/core/facing.ts`，**必须从 `core/model.ts` 可达**）：
① `facingIndex` —— **度域**算（`deg = facing*180/π` → `tcw = ((-deg % 360)+360)%360` → `idx = floor((tcw+22.5)/45)%8`，idx 0 → 1 点）；**弧度域不行**（`π/8` / `π/4` 不是二进制精确值，naive `round` 在扇区边界**差一整个扇区**且**不报错** —— AGENTS §9）；
② `facingToPoints` / `FACING_8_LABELS` —— **舞者口径**：1 正前 / 2 前右 / 3 右 / 4 后右 / 5 后 / 6 后左 / 7 左 / 8 前左（**3 点 = 角色右手 / 7 点 = 角色左手**）；
③ `getFacingDiscrete`；④ `flipFacing`（**自动登记** `manual_flip`）；⑤ `recordFacingOverride`（**按成员**、区分 `manual_flip` / `manual_point` / `temporal_disambig`、**由 core 维护登记**）；⑥ `swapLeftRight`（= **交换 l_/r_ 关节的槽位值 + `facing += π`**，**不是**「交换 + X 取反」）；⑦ 区间参数一律**帧**；⑧ 单测：**8 个边界各一条**（断言**哪一点**，不是「≠ undefined」）。

**不得做**：
① **不得**只把朝向原语放进 `core/index.ts`（门禁 ⑭ ③ 会红）；② **不得**在 `core/model` 的可达链里引入 ajv / schema JSON（门禁 ⑭ ① 会红）；③ **不得**用 `require()` 引入依赖（**门禁不会拦** —— **Z2**）；④ **不得**把 8 点方位改成「观众视角」（§3.1 的 R12 澄清）；⑤ **不得**擅自递增 `schema_version`（本批契约零变化 → T06 **也应零变化**，除非确实新增了包内字段）。

### 7B.3 T06 的**验收判据**（可直接照抄进条目）

1. 门禁 **19 步全绿**（含新门禁 ⑭ / ⑮ 与基线比对）。
2. `facingIndex` 的 **8 个边界各一条单测**，断言**具体点位**（1 / 2 / 3 / 4 / 5 / 6 / 7 / 8）。
3. `flipFacing` / `recordFacingOverride` 的登记**能被 `readMaterial` 读回**，且**在包内可识别**（`annotations.facing_overrides`）。
4. `swapLeftRight` 的单测断言 `r_wrist.x < 0` / `l_wrist.x > 0` / `facing ≈ 0`（AGENTS §9 的手性断言）。
5. ⚠️ **新增测试后必须同步更新 `scripts/gate-baseline.json` 的 `testFiles` / `testCases`** —— **否则门禁的「TS 单测」步会红**（本批新增的耦合，**务必写进条目**）。
6. **数据契约零变化** → `schema/material.schema.json` 不动、生成物不重生成、`schema_version` 不递增（则 §11 红线顺序不触发）。
## 7C. T07 开工前的检查清单（**给实施方** · **第二十八轮**）

> ✅ **本轮结论：T07 可以开工**（§0.23）。下面是**派活口径**与**验收判据** —— 可**直接照单派活**。

### 7C.1 T07 的**任务边界建议**

**该做**（T07 = 造 4 个 fixture（右手系）+ 造出「正对镜头的假人偶」**测试数据**）：

1. **4 个 fixture**（`v1-minimal` / `v1-full` / `v1-no-formation` / `v1-empty`）**按 `packages/material/fixtures/README.md` §7 的字段表逐字段造** —— **探针只写表里有的字段，一个都不多补**；
2. **必须经导入边界校验入库**：每个 fixture 都要**过 `parseMaterial`**（ajv 整包校验 → 12 条硬校验 → 轨长校验）—— **「`readMaterial` 能读」不等于「包合法」**（**Z1**）；
3. **`facing` 的取值必须是**扇区中心**（0 / ±45° / ±90° / ±135° / π）** —— **不要取扇区边界**（±22.5° / ±67.5° / ±112.5° / ±157.5°）：落盘 float32 后边界值会**落到相邻扇区**（**AA1**，4/8 实测翻转）→ fixture 会把一个**说不清**的点位**冻进基线**；
4. **新增测试必须同批更新 `scripts/gate-baseline.json`**（`testFiles` / `testCases`）—— 本批新增的耦合（已写进附录 B 的 T06 条目）；
5. 遵守 `AGENTS.md` §6：fixture **不得**提交 `workspace/`、**不得**带音频 / 原始视频 / 真人画面；授权凭证**只**写**包内相对路径**（实体不进包）。

**不得做**：

1. **不得**实现**镜像守门 ①**（它的断言对象是「渲染画面」→ 需要 T08 的 player 与 T09 的 `renderAt`；**实现**在 T10，审计 H14）；
2. **不得**动 `packages/material/src/player/**`（属 T08）与 `core/**`（除非本清单明确要求）；
3. **不得**改 `schema/material.schema.json`（本批**契约零变化**）—— 真要改，走 `AGENTS.md` §11 的顺序（**先改 `实施方案.md` → 再改红线并写明理由 → 最后改代码**）；
4. **不得**把 `core/model` 的可达链里引入 ajv / schema JSON（**门禁 ⑭ ① 会红**）、**不得**用 `require()` 引入依赖（**门禁不会拦** —— **Z2**，T08 前必须补）；
5. **不得**把 8 点方位改成「观众视角」（`AGENTS.md` §3.1 的 R12 澄清）。

### 7C.2 T07 的**验收判据**（可直接照抄进条目）

1. **4 个 fixture 全部通过 `parseMaterial`**（ajv 整包校验 + 12 条硬校验 + 轨长校验），且**反例探针**各一条（删掉必填字段 → **被拒**且**报出字段路径**）；
2. **`readMaterial` 与 `parseMaterial` 的产物逐字段一致**（两条路径共用实现，不分叉）；
3. **不变式 ⑧ 在 fixture 上成立**，且**按 `annotations.facing_overrides` 跳过**被覆盖区间（开区间语义：`[start×fps, end×fps)`）；
4. **`facing_overrides` 的记录四字段齐全**、`member_id` 指向**真实成员**、`start ≤ end`、`reason` 在 enum 内；
5. **门禁 19 步仍绿**（**0 失败**；条件门禁照旧打印 skip 原因），**基线同步**（`testFiles` / `testCases` 与实际一致）；
6. **fixture 的 `facing` 不落在扇区边界**（否则必须在本批把 **AA1** 的精度口径一并钉死 —— 二选一，不许「先造了再说」）。

## 7D. 下一棒的检查清单（**给实施方** · 第二十九轮）

> ⚠️ **下一棒不是 T08** —— **T08 仍被 Z1 / Z2 / AA1 阻塞**（本轮实测：本提交未碰 `packages/material/src/core` 与 `scripts/check.mjs`）→ **下一棒 = 「整改批次」**；
> 整改批次**通过并经复审**后 → **T08 可以开工**（派活口径沿用第二十八轮 §7C 的「不得做」清单）。

### 7D.1 整改批次的**范围**（逐条，含前几轮的存量 P2）

| # | 编号 | 要做什么 | 落点 |
|---|---|---|---|
| 1 | **Z1**（P2 · 第二十七轮） | 读包路径的「运行期收窄」是 schema 的一份**更弱的第二契约**，而 `Material.pkg` 仍被类型成 `V1` → **30 个非法值静默穿过** | `packages/material/src/core/read.ts` + `runtime.ts`：`Material.pkg` **不再被类型成 `V1`**（改成收窄后的类型或 `unknown` + 显式收窄口），并把「读包路径保证什么」**登记成清单**（写进 `实施方案.md` §3.2 / 计划 §4.4） |
| 2 | **Z2**（P2 · 第二十七轮） | 门禁 ⑭ 的静态 import 图**不认识 `require()` 风格** → 「`core/model` 的可达集不含 ajv」**可以被一行代码绕过**，门禁照样绿 | `scripts/check.mjs` 的门禁 ⑭：识别 `require()` 调用（**实测**：加一行 `require` → 门禁**红**） |
| 3 | **AA1**（P2 · 第二十八轮） | `facingIndex` 的「8 个边界全部命中」**只在双精度输入上成立** → `.bin` 的 **float32 落盘**让 **4/8** 个边界落进相邻扇区（**不报错**） | `实施方案.md` §4.2（写死「点位在**落盘值**上算」+ 写入侧**先量化 / 先吸附**）+ `packages/material/test/facing.test.ts`（加一条 **float32 路径**用例） |
| 4 | **AB1**（P1 · 本轮） | fixture 的**行尾没钉死** → Windows 上**全新检出**时**项目自己的单测红 1 条**；跑一次生成器后工作树**变脏** | 仓根**新增 `.gitattributes`** + `packages/material/fixtures/README.md` §5.4 / §11（幂等判据写死为**两条**）+ T10 门禁步（内容 + 状态双判据） |
| 5 | **AB2**（P3） | `dsin`/`dcos` 的**归约与折叠分支没被断言覆盖** + 误差口径与实测不符 | `packages/material/test/fixtures.test.ts` + `make-fixtures.ts:243` 注释 |
| 6 | **AB3**（P3） | 覆盖区间的**读侧**语义不在 core | `src/core/facing.ts`（新增读侧原语）+ `test/fixtures.test.ts:170` + `实施方案.md` §4.2 导出面 |
| 7 | **AB4**（P3） | 「`release_date` 是 `Date`」= **非缺陷** → 台账里划掉（或别名改 `IsoDate`） | `后台工具实施计划.md` T07 记录 / `scripts/generate-types.ts` |
| 8 | **AB5**（P3） | 生成器把 `hip_height` **写死** | `make-fixtures.ts:196-197` + **重生成 4 个 fixture** + `fixture-meta.json` 的 `generator` → `@2` |
| 9 | **AB6**（P3） | 镜像守门 ① 只能靠**颜色**抓镜像 | 计划 **T10 条目**（判据写死为「**颜色 + 几何**」双证据） |

### 7D.2 整改批次的**验收判据**（可直接照抄进条目）

1. **契约零变化**：`git diff <上一提交>..<本提交> -- schema/material.schema.json` = **0 行**；`schema_version` **未递增**；`AGENTS.md` 未改（若要改 → 走 `AGENTS.md` §11 的三步顺序）；
2. **Z1**：读包路径对 **30 个非法值**（按 §2B 的穿透清单）**逐个不再静默穿过** —— 单测**逐条**断言（抛错或显式收窄），且 `Material.pkg` 的类型**不再是 `V1`**；
3. **Z2**：门禁 ⑭ 对 `require()` 风格**实测能红**（自己加一行 `require` → 门禁红 → 还原）；
4. **AA1**：`facingIndex` 在 **float32 落盘值**上算（或写入侧先量化 / 先吸附）→ 单测新增 **float32 路径**用例，且 **8 个边界**在 float32 下**全部命中**；
5. **AB1**：**全新检出**（不改任何文件）→ `pnpm -F @material/material test` **全绿**（当前在 Windows 上红 1 条）；再跑一次 `pnpm -F @material/material fixtures` → **`git status --porcelain` 空** **且** **`git diff --exit-code` 退出码 0**；Windows 与 Linux 结论**一致**；
6. **AB2**：把 `dsin` 的折叠分支写反 → 单测**红**（当前不会红）；dsin/dcos 断言覆盖 **±π/2 / ±π / ±3π/2 / ±2π**；
7. **AB3**：把读侧区间实现改成**闭区间** → 单测**红**且报出**病根**（不是只报「105 ≠ 104」）；core 导出面清单**同步**；
8. **AB4**：台账里该条**已划掉**或**已改名**；
9. **AB5**：改参考姿态的脚 y → 髋高**自动跟随**（生成器推导）；**重生成后的 4 个 fixture 已提交**、`fixture-meta.json` 的 `generator` 版本号**已递增**、接地断言**仍绿**；
10. **AB6**：计划 **T10 条目**里出现「颜色 + 几何」双证据的判据原文；
11. **门禁与基线**：`node scripts/check.mjs` **0 失败**（跳过项与之前相同、每条打印原因）；**新增测试同批更新 `scripts/gate-baseline.json`**；
12. **回归**：本轮已入库的 fixture 的**不变式⑧ / 接地 / 手性**断言**仍全绿**（若因 AB5 重生成而变字节 → 断言**必须仍绿**，并**提交**新二进制）。

### 7D.3 边界建议（**该做 / 不得做**）

- **该做**：清 Z1 / Z2 / AA1 + AB1 ~ AB6；补 `.gitattributes`；补读侧原语与分支覆盖断言；把 `hip_height` 改成推导值并**同批重生成 fixture**；更新台账与计划条目。
- **不得做**：**不得**改 `schema/material.schema.json` 的字段集（要改 → 走 `AGENTS.md` §11 三步）；**不得**改 `schema_version`；**不得**顺手实现 **T08**（player）或 **T10**（视觉基线 / 镜像守门 ①）的**实现**（AB6 只要求**把判据写进 T10 条目**）；**不得**手改 `packages/material/src/core/material.types.ts`（生成物）；**不得**把 fixture 的二进制**只改一半**（AB5 的重生成必须 4 个 fixture **同批**提交）。

## 7E. 实施方整改执行记录（第二十九轮整改批次 · 2026-12-26）

> ⚠️ **本节是「实施方」的执行记录**，**不是审计判定** —— §2B / §2C / §2D 的**发现原文一律保留**，
> **是否闭环由审计方判定**（本节**不**改任何发现的状态类表述）。
> 落点清单与验收判据见 `后台工具实施计划.md` 的「✅ 整改批次实施记录」。

**本批范围**：**Z1 / Z2 / AA1 ~ AA5 / AB1 ~ AB6**（12 条）—— 对应 §7D.1 的整改批次清单。

| 发现 | 实施方做了什么（落点） | 实施方自测 |
|---|---|---|
| **Z1** | 新增 `packages/material/src/core/schema-limits.ts`（schema 的**镜像**）+ `core/read.ts` 的**运行期收窄**（`narrowV1`）+ `core/runtime.ts` 的 **`ReadPackage`**（`Material.pkg` **不再是 `V1`**）+ 新增 `test/read-narrowing.test.ts`（**31 条逐条反例**）+ 新增 `test/schema-limits.test.ts`（**镜像 ↔ schema 同源契约**） | 30 条**拒收**（错误类型 + 字段路径）+ **B12** 登记为「不保证」；类型层断言 `ReadPackage` **不能**被当成 `V1` |
| **Z2** | `scripts/check.mjs`：`collectModuleDependencies` 识别 `require('x')` / `createRequire(...)(...)`；门禁 ⑭ ① 加**硬规则**（可达模块里禁止 `require` / `createRequire`） | **实测**：注入 `require('ajv')` → 门禁 ⑭ **红**并点名文件；复原 → 绿 |
| **AA1** | `core/facing.ts` 新增 **`snapFacingToSectorCenter`**（写入侧吸附）+ `实施方案.md` §4.2 写死**写入侧口径** + `facing.test.ts` 增 **float32 路径**用例 | 8 个边界在 float32 下**全部命中**；附「不吸附则 **4/8** 翻面」对照用例 |
| **AA2** | `实施方案.md` §3.2 / 计划 §4.4 登记**落包口径**（读包后 `annotations` 恒存在 → 导出**原样带出**） | 登记（**不**改数据契约） |
| **AA3** | `core/model.ts` 改成**显式导出清单** + `实施方案.md` §4.2 清单同步 | 清单与实际导出面**一致** |
| **AA4** | `core/model.ts` **不导出** `FullTrack` / `RootTrack` / **`TrackContext`**（只导接口） | 外部**无法**自造轨道 / 把登记口指到包外 |
| **AA5** | `checkFacingFrameRange` 改成 `start >= end` 即拒 | 反例用例（`flipFacing(5,5)` / `recordFacingOverride(5,5)` 均抛错） |
| **AB1** | 仓根 **`.gitattributes`** + `fixtures.test.ts` 的**行尾无关**指纹 + **CRLF 检出态反例** + `fixtures/README.md` §5.4 的**两条幂等判据** | 生成器跑完后 `git status --porcelain` **空** + `git diff --exit-code` **0**；CRLF 工作树**指纹一致** |
| **AB2** | `fixtures.test.ts` 的**特征点表** + **归约 / 折叠不变式**；`make-fixtures.ts` 的误差口径更正 | 阈值 1e-15；两个分支**都被断言触及** |
| **AB3** | `core/facing.ts` 新增**读侧原语 `coveredFrameRanges`**（从 `core/model` 导出）+ `fixtures.test.ts` 改为调用它 + 文档口径同步 | 半开语义（帧 44 在区间内、帧 45 不在） |
| **AB4** | T07 实施记录里那条**划掉**并写明「**已核实：`Date` 是 `string` 的别名 → 类型与运行期一致 → 无风险**」 | 登记（非缺陷） |
| **AB5** | `make-fixtures.ts`：参考姿态改**局部坐标** + **新原语 `deriveHipHeight`** + `liftPose` 接地 + **重生成 4 个 fixture** + `generator` **递增** | `.bin` 逐字节**不变**（推导值恰等于旧写死值）；逐帧「髋高 ≡ 髋 y − min(脚 y)」**绿** |
| **AB6** | 计划附录 B 的 **T10 条目**：判据写死为「**颜色（解剖学左右）+ 几何（非对称特征）双证据**」 | 只写判据，**不实现**镜像守门 |

**本批的边界**（如实登记）：

- **数据契约零变化**：`schema/material.schema.json` **0 行改动**、两个生成物**未重生成**、`schema_version` **未递增** → `AGENTS.md` §11 的红线顺序**不触发**；**`AGENTS.md` 未出现在改动清单里**。
- **未推进 T08 及以后**：player（T08）/ `renderAt`（T09）/ 视觉基线 + **镜像守门 ①**（T10）/ 导出（T27）**均未开始**。
- **未新增 / 未删除门禁道数**（`GATE_REGISTRY` 仍是 15 道；计划 §12.1 的机器可读计数行不变）—— 本批只在**既有门禁内加严**。

---

## 7F. **T08 开工前的检查清单**（**给实施方** · 第三十轮）

> ✅ **T08 可以开工**（整改批次已通过并经本轮复审；**Z1 / Z2 / AA1** 三条 P2 **全部闭环** —— 逐条实测见 §0.31）。
> 本节给的是**任务边界建议**（**不是**验收结论 —— 验收在 T08 做完之后）。

### 7F.1 T08 的**任务边界建议**

**该做**（T08 的范围 = `@material/player`）：

1. **Transport**（宿主注入时钟）：`transport.tick(dt)` / `advanceTo(t)`；**读包路径只用 `readMaterial`**（`@material/material/core/model`）；
2. **ViewState**（用户设置 > deviceTier 默认）：`resolvePresentation`、`resolveFraming`；
3. **场景 + 人偶剪影**（`AGENTS.md` §9 的默认口径：**左红右蓝**，颜色**始终标记解剖学左右**）；
4. **不得引入**任何**读时钟**（`performance.now()` / `Date.now()`）或**随机数**（`Math.random()`）—— 时钟与随机**由宿主注入**；
5. **不得**把渲染参数写进包（R8）—— 主题 / 形态 / 背景 / 地面投影一律由渲染器按「用户显式设置 > deviceTier 默认」决定。

**不得做**（T08 的硬边界）：

| # | 不得 | 原因 / 判据 |
|---|---|---|
| 1 | **player 只能 import `@material/material/core/model`** —— **不得** import `@material/material/core`（含解析器 → **含 ajv**）、`@material/material/core/validate`、或**任何** `ajv` / `ajv-formats` / schema JSON | 门禁 ⑭ ①（**常开**，实测能红）；**ajv ≈ +40 KB gzip 进移动端 bundle** → X6 的收益当场归零（`AGENTS.md` §7.3「移动端体验 > 桌面端功能」） |
| 2 | **不得** import `@material/material/tool`（工具端专用：`JointHandle` / `MarkerHandle`） | `AGENTS.md` §4「只有工具端才用的分支一律放 `@material/tool`」 |
| 3 | **不得**在 player 里**自己实现**「读包」的第二套解析 | 读包路径**唯一**实现是 `readMaterial`；判据取自 `core/schema-limits.ts`（schema 的**镜像**，由契约测试守住） |
| 4 | **不得**把 `Material.pkg` 当成 `V1` 用（**不得** `as V1`） | `Material.pkg` 的类型是 **`ReadPackage`**（**不是 `V1`**）→ `annotations.sections` / `point_part` / `cues` 是 `unknown` → **下游必须自己收窄**（`tsc` 会红：TS2375） |
| 5 | **不得**自己实现「哪些字段被验证过」的判断 | 「读包路径保证的子集」**已登记**在 `实施方案.md` §3.2 / 计划 §4.4 → **照它写**，不要另抄一份 |
| 6 | **不得**在本棒实现 `renderAt`（**T09**）、**视觉基线 / 镜像守门 ①**（**T10**）、导出（**T27**） | 流程顺序（`AGENTS.md` §7.1）；T10 的判据已写死为「**颜色 + 几何**双证据」 |
| 7 | **不得**读时钟 / 写死色值线宽字号 | `AGENTS.md` §4 + §9（色值与线宽必须来自 `resolvePresentation`；线宽是**绝对 px**） |
| 8 | **不得**把「8 点离散覆盖」的朝向**直接落盘**（未吸附） | 必须先走 `snapFacingToSectorCenter`（**先吸附到扇区中心再落盘**）—— 否则 float32 量化后 **4/8** 的扇区边界会**翻面**（**不报错**） |

### 7F.2 T08 的**验收判据**（可直接照抄进条目）

1. **边界**：player 源码里**只**出现 `@material/material/core/model` 的 import（门禁 ⑭ ② **实测能红**）；
2. **依赖**：`packages/material/package.json` 的 `dependencies` **仍是** `{ajv, ajv-formats, three}`（**不新增**）；`@material/player` 的**可达集不含 ajv**（门禁 ⑭ ① 绿）；
3. **纯函数**：`renderAt` 的**骨架**在 T09 落地，但 T08 就要把 **Transport 不读时钟**这条钉住 —— 单测里**断言**「同一个 `t` 两次调用结果**逐位相同**」；
4. **共享层红线**：门禁 ⑬ 绿（无 `Math.random` / `fetch` / `localStorage` / `performance.now` / 写死色值）；
5. **基线**：新增测试**同批**更新 `scripts/gate-baseline.json`（少了 = 测试被删 → 红；多了 = 基线过期 → 红）；
6. **门禁**：`node scripts/check.mjs` → **0 失败**，跳过项**每条打印原因**；
7. **契约**：T08 **不得**改 `schema/material.schema.json`、**不得**递增 `schema_version`、**不得**手改生成物；
8. **文档**：`实施方案.md` §4.2 的**导出面清单**与 `core/model.ts` 的**实际导出面**（**逐个名字**）一致（AA3 的口径）—— 若 T08 需要新增导出，**同批**登记。

## 7G. 实施方执行记录（**T08 同批** · 2026-12-26 · 第三十轮 **AC1 / AC5 / AC6**）

> ⚠️ **本节是实施方的执行记录**（`AGENTS.md` §11 规则 5：实施动作造成的状态过期由**实施方**修）。
> → **本节不改写第三十轮的原文**，也**不代替审计方下闭环判定**；
>   §4.0E 里那三条的**状态指针**已就地更新为「🔧 实施方已落地 · **闭环判定归审计方**」。

**为什么同批做**：第三十轮 §5E / 附录 E 建议 **AC1 / AC5 / AC6** 与 T08 **同批**做
（三条各改 1 ~ 2 个文件，且都涉及「刚写死的口径」→ 趁热修最省事）。

| 条 | 落点 | 实施方做了什么 |
|---|---|---|
| **AC1** | `packages/material/src/core/read.ts`（`formation_event.type` 与 `derived` 的键集合）+ `packages/material/src/core/schema-limits.ts`（新增 `DERIVED_ASSET_KEYS`） | 两处**内联字面量** → 改用 `core/schema-limits.ts` 的**镜像常量**；`FORMATION_EVENT_TYPES` 从「导出了但没人用」变成**真在用** |
| **AC1** | `packages/material/test/schema-limits.test.ts` | 新增**两条契约断言**（`formation_event.type` 的枚举逐项比对 + `derived.properties` 的键集合逐项比对）→ schema 一改**当场变红** |
| **AC5** | `packages/material/test/read-narrowing.test.ts` | 新增**三条许可型断言**：`annotations.sections` / `point_part` / `cues` 各注入一个**类型完全错误**的值 → 断言 `readMaterial` **不抛错**且**原样透传**（= 「不校验」的承诺被守住） |
| **AC6** | 根 `.gitattributes` | 两个**生成物**也钉成 `text eol=lf`：`packages/material/src/core/material.types.ts` 与 `services/pipeline/src/pipeline/generated/material_models.py`（+ `git add --renormalize` + 重新检出） |
| **AC6** | `packages/material/fixtures/README.md` §5.4 | **状态判据的口径写死**：「工作树干净」**不只**指 fixture 路径 —— 门禁第 1 步会**重新生成**那两个文件 → **也在判据范围内** |
| **AC6** | `packages/material/test/line-endings.test.ts`（**新**） | 契约测试：`.gitattributes` 的**那两行**必须在（删掉 → **当场变红**）+ TS 生成物的工作树副本**没有 CRLF** + Python 生成物**归一化后没有混排行尾** |

**实施方的自查（非审计判定）**：三条的落点都**能自己破坏 → 用例变红 → 复原 → 绿**：

| 条 | 自查手法 | 预期 |
|---|---|---|
| **AC1** | 把 `schema/material.schema.json` 的 `formation_event.type.enum` 加一项 / 给 `derived.properties` 加一个键 | `schema-limits.test.ts` 的**两条新断言**变红 |
| **AC5** | 把 `read.ts` 的「不校验」改成「校验」 | 三条许可型断言变红（放行变成抛错） |
| **AC6** | 删掉 `.gitattributes` 里那两行 | `line-endings.test.ts` 的**两条**断言变红 |

⚠️ **本批未做**：**AC3 / AC4 / AC7**（第三十轮的其余三条 P3）—— **不在本批范围**。
⚠️ **顺带修正（零行为变更）**：**AC2** 的**注释**矛盾 —— `core/model.ts` 的文件头注释原把 `normalizeFacing` 写成
  「内部管线零件、不导出」，而它**就在导出清单里** → T08 改 `core/model.ts` 的导出面时**一并**改成
  「`normalizeFacing` 是公共 API；`checkFacingFrameRange` / `appendFacingOverride` 是内部管线零件」
  → 注释与清单**逐字一致**（**导出面本身未动**）。
⚠️ **闭环判定**：仍**归审计方**（本节只是实施方的执行记录 + 状态指针）。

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

---

## 附录 B：第二十八轮**结论段**（**施工指令** · 本报告结尾）

> ## ✅ 通过，允许进入下一棒：**T07**
>
> **一句话**：T06 的交付面**逐条实测达标** —— 六条验收判据 + C1 / C2 全部达成（判据 ② 有条件成立，见 AA1）、4 个变异探针**全部按预期变红**、门禁 **19 步 = 16 通过 / 3 跳过 / 0 失败**、**契约零变化（schema / 两个生成物 / `AGENTS.md` 全部 0 行 diff）**、**未越界**（player / tool 仍空壳、无 fixture 本体）。
> **本轮新发现 1 个 P2 + 4 个 P3（AA1 ~ AA5）**，**无一条落在 T06 的交付面上**，**无一条阻塞 T07 开工**。

| 任务 | 结论 |
|---|---|
| **T06** | ✅ **通过**（AA1 是**规格层**的无条件断言在本批第一次变成运行期代码时暴露 —— **不是 T06 的交付缺口**） |
| **T07** | 🚀 **可以开工**（派活口径与验收判据见 **§7C**） |
| **T08** | 🚧 **仍被阻塞** —— **Z1 / Z2 未清**（本轮实测仍在）+ **AA1 必须在 T08 开工前清**（T08 正是「写 8 点离散覆盖 UI」的那一批） |

**下一棒（T07）的边界建议**（摘要，完整版见 §7C）：**该做** = 4 个 fixture 按字段表逐字段造、**必须过 `parseMaterial`**（读包能读 ≠ 包合法）、**`facing` 取扇区中心不取边界**、**新增测试同批同步 `scripts/gate-baseline.json`**；**不得做** = **不得实现镜像守门 ①**（属 T10）、不得动 player（属 T08）、不得改 schema（除非走 §11）、不得往 `core/model` 的可达链里塞 ajv / schema JSON、不得把 8 点方位改成「观众视角」。

**阻塞项（本轮新增，供下一棒登记）**：

- **AA1（P2）** —— 「8 个边界全部命中」**只在双精度输入上成立**；**float32 落盘**让 **4/8** 个边界落进相邻扇区（**不报错**）。落点：`实施方案.md` §4.2（写死「点位在**落盘值**上算」+ 写入侧先量化 / 先吸附）+ `packages/material/test/facing.test.ts`（加一条 float32 路径用例）。**T08 开工前必须清**。
- **AA2 ~ AA5（P3）** —— 导出物形状（`annotations` 恒存在）/ 导出面清单（Z9 同族）/ `TrackContext` 公开可指定 / 零长度区间登记。**不阻塞**，落点见 §5C。

> **本轮未执行任何整改**（审计方**不改实现代码**）；**只写入 `AUDIT.md`** + 因审计动作而过期的指针（`README.md` 的「最新轮次」一行）；探针与临时改动**已全部还原**（`git status` 干净）。
>
> **审计完成即暂停，等待下一步指示。**

---

## 附录 C：实施方执行记录（**T07** · 2026-12-26）

> ⚠️ **本节是实施方的执行记录，不是审计判定** —— 第二十八轮（AA1 ~ AA5）的**发现原文一律不改写**，
> **AA1 ~ AA5 也没有被标成闭环**。本节只登记「因实施动作而过期的状态指针」与「实施方的自检结果」，供下一轮审计复核。

**A. T07 已落地**（派活口径与验收判据 = 本文件 **§7C**）：

- **生成器**：`packages/material/fixtures/make-fixtures.ts`（命令 = `pnpm -F @material/material fixtures`）——
  自带 **LCG**、**禁止 `Math.random`**；**连 `Math.sin` / `Math.cos` 也不用** → 自实现**只含四则运算的泰勒级数**
  `dsin` / `dcos` → **逐平台逐位一致**；**不引入 ajv**（校验放在测试里）。
- **4 个 fixture**：`v1-minimal` / `v1-full` / `v1-no-formation` / `v1-empty`（各含 `package.json` + `fixture-meta.json`；
  有轨的另含 `motion/*.bin`，**little-endian float32**、stride **77 / 3**、偏移取自 `core/stride.ts`）。
- **首批 fixture 单测 43 例**（`packages/material/test/fixtures.test.ts`）——
  ⚠️ **`scripts/gate-baseline.json` 已同批更新**（`@material/material` **5 → 6** 个测试文件、**81 → 124** 个用例）。

**B. §7C.2 六条判据的实施方自检**：

| # | 判据 | 自检结果 |
|---|---|---|
| 1 | 4 个 fixture 全过 `parseMaterial` + **每个一条反例**（报出**字段路径**） | ✅ 4/4 过；反例分别报出 `/beats/beats` / `/choreo/frame_count` / `/choreo/tracks` / `/beats`（断言**错误类型 + 路径**） |
| 2 | `readMaterial` ≡ `parseMaterial`（逐字段） | ✅ 4 个 fixture 各一条 |
| 3 | 不变式 ⑧ 成立 + 按 `facing_overrides` **跳过**（开区间 `[start×fps, end×fps)`） | ✅ v1-full 的 center **跳过第 30 ~ 44 帧**（**105 帧真被检查**）；**帧 29 / 45 显式断言必被检查** |
| 4 | 覆盖记录四字段齐全 / `member_id` 指向真实成员 / `start ≤ end` / `reason` 在 enum 内 | ✅ 四键逐个断言 |
| 5 | 门禁 19 步绿 + 基线同步 | ✅ **19 步 = 16 通过 / 3 跳过 / 0 失败**（3 个跳过项与之前**完全相同**，每条都打印原因）；基线 **6 文件 / 124 用例** = 实际 ✓ |
| 6 | `facing` **不落扇区边界** | ✅ 逐帧断言 `facingIndex(v ± 1e-3)` 与 `facingIndex(v)` 同值；**变异探针**（改成 `π/8`）实测 **3 条变红** |

**C. 因实施动作而过期的状态指针（本批已同批修）**

| 指针 | 处理 |
|---|---|
| `README.md` 的「下一棒」 | ✅ 改成 **T08**（并写明 **Z1 / Z2 / AA1 未清**）；「当前状态」里的「fixture 本体未开始」✅ 已改成「T07 已落地」 |
| `后台工具实施计划.md` 头部 + §4.6 + 附录 B 的 T07 条目 | ✅ 头部补「✅ T07 实施记录」；§4.6 补落地说明；附录 B **T07 已勾选**（含「⚠️ 新增测试须同步 `gate-baseline.json`」与「⚠️ 二进制入库需确认未被 gitignore」两条新耦合） |
| `packages/material/fixtures/README.md` | ✅ 追加 §11 落地记录；§2 / §5.2 / §5.4 / §7.1 的指针同步（**镜像守门 ① 的时序澄清**、**生成器不用 `Math.sin`**、**`v1-minimal` = 正对镜头的假人偶**） |
| `实施方案.md` §9.2.1 | ✅ 「基线入库前必须先过镜像守门」那句**加时序澄清**（断言对象是渲染画面 → T07 无法执行 → **实现在 T10**）；**其余正文未动** |

**D. 仍然开放（实施方**没有**动，也**不得**自行标成闭环）**

- **AA1（P2）未清** —— 本批只保证 fixture 的 `facing` 取**扇区中心**（0 与 π），**写入侧**口径
  （「点位在**落盘值**上算」+ 写入侧先量化 / 先吸附）**未落地** → **T08 开工前必须清**。
- **AA2 ~ AA5（P3）未动**。
- **Z1 / Z2（P2）未清**（第二十七轮）→ **T08 开工前必须清**。
- **镜像守门 ① 未实现**（属 **T10**）—— T07 只交付**数据** + **数据级**的手性守门。
- **契约零变化**：`schema/material.schema.json` **未动**、生成物**未重生成**、`schema_version` **未递增**
  → **§11 的红线顺序不触发**（本批既未改 R1 ~ R21，也未改 §3 的字段集）。
## 附录 D：第二十九轮**结论段**（**施工指令** · 本报告结尾）

> ✅ **本轮结论：✅ 通过，允许进入下一棒：整改批次（清 Z1 / Z2 / AA1 + AB1 ~ AB6）**
> —— **T07 ✅ 通过**（第二十八轮 §7C.2 的**六条验收判据逐条实测达标**；**4 个 fixture 的二进制我逐字节独立复算**：不变式⑧ / 接地 / 手性 / 覆盖区间帧范围**全部成立**；**5 个变异探针全部复现**；**门禁 19 步 = 16 / 3 / 0**；**契约零变化**）；
> —— **T08 🚧 仍被阻塞**（**Z1 / Z2 / AA1 未清** —— 本提交**未碰 `src/core` 与 `scripts/check.mjs`**）→ **下一棒不是 T08**；
> —— 本轮新发现 **1 个 P1 + 5 个 P3**（**AB1 ~ AB6**），逐条见 **§2D**，落点见 **§5D**，下一棒清单见 **§7D**。

| 项 | 判定 | 条件 / 理由 |
|---|---|---|
| **T07** | ✅ **通过** | 六条验收判据逐条实测达标；**二进制逐字节独立复算全部成立**；**5 个变异探针全部复现**；**契约零变化**；**未越界**（⚠️ 唯一例外：**Windows 全新检出**时的 1 条红 = **AB1** 的行尾问题 → 归整改批次，**不影响 T07 的数据判定**） |
| **T08** | 🚧 **仍被阻塞** | **Z1 / Z2 / AA1** 三个 P2 未清 → **不得开工** |
| **下一棒** | 🛠 **整改批次** | 范围 = **Z1 / Z2 / AA1 + AB1 ~ AB6**（§7D.1 的 9 条）；验收判据 = §7D.2 的 12 条 |
| **R1 ~ R21** | ✅ **一条未动** | schema 0 行 diff、`schema_version` 未递增、`AGENTS.md` 未改 |

**阻塞项（逐条 + 落点，供下一棒登记）**：

- **Z1（P2 · 第二十七轮）** —— 读包路径的运行期收窄是 schema 的**更弱第二契约**，而 `Material.pkg` 仍被类型成 `V1` → **30 个非法值静默穿过**。落点：`packages/material/src/core/read.ts` + `runtime.ts` + `实施方案.md` §3.2 / 计划 §4.4。
- **Z2（P2 · 第二十七轮）** —— 门禁 ⑭ 的静态 import 图**不认识 `require()`** → 一行代码即可绕过，门禁照样绿。落点：`scripts/check.mjs` 门禁 ⑭。
- **AA1（P2 · 第二十八轮）** —— `facingIndex` 的「8 个边界全部命中」**只在双精度输入上成立**；**float32 落盘**让 **4/8** 个边界翻到相邻扇区（**不报错**）。落点：`实施方案.md` §4.2 + `packages/material/test/facing.test.ts`。
- **AB1（P1 · 本轮）** —— fixture 的**行尾没钉死** → Windows 上**全新检出**时**项目自己的单测红 1 条**（门禁的「TS 单测」步红）；跑一次生成器后工作树**变脏**（8 个 M）。落点：仓根 **新增 `.gitattributes`** + `packages/material/fixtures/README.md` §5.4 / §11 + T10 的门禁步。
- **AB2 ~ AB6（P3 · 本轮）** —— 三角函数**分支覆盖** / 覆盖区间**读侧语义** / `Date` **非缺陷** / `hip_height` **写死** / 假人偶**几何对称**。落点见 §5D。

> 📌 **本轮未执行任何整改**（审计方**不改实现代码**）；**只写入 `AUDIT.md`** + 因审计动作而过期的指针（`后台工具实施计划.md` 头部一句 + `README.md` 的「最新轮次」一行）；探针与临时改动**已全部还原**（`git status` 干净）。
>
> 📌 **fixture 不需要重做** —— 我逐字节复算过：**手性、接地、不变式⑧、覆盖区间帧范围、stride、字节序**全部成立，**没有一条需要推倒重来**。
>
> **审计完成即暂停，等待下一步指示。**
---

## 附录 E：第三十轮**结论段**（**施工指令** · 本报告结尾）

> ## ✅ 通过，允许进入下一棒：**T08**
>
> **理由**（**全部为本轮独立实测**，不采信实施方的「✅ 全部闭环」标记）：
>
> · **整改批次 = 真闭环**：第二十九轮 §7D.1 的 **9 条**（**Z1 / Z2 / AA1 / AB1 ~ AB6**）**逐条实测通过**；
>   实施方一并落地的 **AA2 / AA4 / AA5** 也**真闭环**，**AA3** 的**实质**闭环（留 **AC2** 一处注释矛盾）。
>   其中 **4 条我造了「反向探针」**（把修复拆掉 → 确认判据会红）：
>   **AB1**（删掉 `.gitattributes` → 8 个假 M 原样复现）、**AA1**（把吸附改成恒等 → 2 条变红）、
>   **AB2**（把 `dsin` 折叠分支写反 → 2 条变红且点名病根）、**Z2**（注入 `require('ajv')` → 门禁红并点名文件）。
> · **Z1 的 30 个非法值**：我用**自写探针**（不复用实施方的用例表）逐个灌进读包路径 → **30/30 被拒**（错误类型 + 精确字段路径）；
>   **两层口径对照 52 例只有 1 处分叉**，且**正是已登记的「嵌套未知字段不保证」** → **读包路径没有比导入路径更严** → **B12 的处置逻辑站得住**。
> · **类型不再过度承诺**：`const x: V1 = m.pkg` → **TS2375 编译失败**（`@ts-expect-error` 被消费 → 断言**非恒真**）。
> · **门禁与基线**：**全新 clone**（`core.autocrlf=true` 的 Windows 检出态）→ `node scripts/check.mjs` **19 步 = 16 通过 / 3 跳过 / 0 失败**（退出码 0）；
>   TS 单测 **9 文件 / 190 例**（8/183 + 1/7）= `gate-baseline.json` **实测一致**；门禁 ⑲ **实读**计划 §12.1 → **15 道**（**未增未删**）。
> · **契约零变化**：`git diff e2fe407..0fe31d5 -- schema/material.schema.json AGENTS.md` = **0 行**；两个生成物**未手改**；`schema_version` **未递增**；**R1 ~ R21 未动**。
> · **AB5**：从 `.bin` **逐帧复算** → 每帧最低脚**恒 = 0**、髋高**恒 = 0.95**（推导值）；**5 个 `.bin` blob 与 `d9152b4` 逐字节相同**。
> · **本轮新发现 7 条，全部 P3（AC1 ~ AC7）**，**0 个 P0 / P1 / P2** → **没有一条阻塞 T08**（落点见 **§5E**）。
>
> ### 9 条发现的**闭环状态**（逐条）
>
> | # | 发现 | 级别 | 状态 |
> |---|---|---|---|
> | 1 | **Z1** | P2 | **✅ 闭环**（30/30 拒收 + 类型不再是 `V1` + 「保证的子集」已登记；B12 登记为「不保证」且与 ajv **实测一致**） |
> | 2 | **Z2** | P2 | **✅ 闭环**（`require()` / `createRequire()` **实测能红**并点名文件；残留 **AC4** P3） |
> | 3 | **AA1** | P2 | **✅ 闭环**（写入侧原语 + 口径写死 + float32 路径用例；**反向探针**通过） |
> | 4 | **AB1** | **P1** | **✅ 闭环**（全新 clone 全绿 + **反向探针**（删 `.gitattributes` → 假 M 复现）；残留 **AC6** P3） |
> | 5 | **AB2** | P3 | **✅ 闭环**（特征点表 + 归约/折叠不变式；**反向探针**通过） |
> | 6 | **AB3** | P3 | **✅ 闭环**（读侧原语 `coveredFrameRanges` 在 core 且导出；帧 44 在 / 45 不在） |
> | 7 | **AB4** | P3 | **✅ 闭环**（台账已划掉，注明「非缺陷」） |
> | 8 | **AB5** | P3 | **✅ 闭环**（髋高改推导 + 重生成 + `generator@2`；`.bin` 逐字节未变） |
> | 9 | **AB6** | P3 | **✅ 闭环**（T10 条目写死「颜色 + 几何」双证据） |
>
> > 📌 **诚实登记**：第二十七 ~ 二十九轮**累计 20 条**未闭环发现里，**Z3 / Z4 / Z5 / Z8**（4 条 P3）**本批不在范围内**（§7D.1 的 9 行只点了 Z1 / Z2 / AA1 / AB1 ~ AB6）→ **台账上仍是「待整改」**（本轮**如实保留**，未替实施方改判）。
> > **Z9** 为**主体闭环**（导出面已改显式清单 + §4.2 同步）；残留 `core/schema.ts` 死代码 + **AC2**。
> > **实施方没有过度声称**（它的提交信息明确列了范围 = §7D 的 12 条）→ **「9 条全部闭环」的声明成立**。
>
> ### 三个任务级结论
>
> | 任务 | 结论 | 说明 |
> |---|---|---|
> | **T08**（`@material/player`：Transport + ViewState + 场景 + 人偶剪影 + `resolvePresentation` + `resolveFraming`） | 🚧 **有条件通过 → 可以开工** | **开工前置已清**（Z1 / Z2 / AA1 三条 P2 **全部闭环**）；**边界见 §7F** —— **player 只能 import `@material/material/core/model`**（**不得** import `core` / `core/validate` / 任何 `ajv`）、**不得**把 `Material.pkg` 当 `V1`、**不得**自己实现读包、**不得**在本棒做 T09 / T10 |
> | **T09**（`renderAt(t)` 纯函数 + 相机 6 模式 + 深度线索多层 + 镜像语义） | ⏳ **未开工**（**排在 T08 之后**） | 派活口径沿用 `实施方案.md` §7.1 的顺序（① 骨架 + 渲染闭环 → … → ⑨ 产品端）；T09 的**纯函数**判据（R9）与「`renderAt` 必须是 `schema_version` 的纯函数」（§3.4 规则 4）**本轮未审**（尚无实现） |
> | **T10**（视觉基线 + 门禁 ① 视觉回归 + **镜像守门 ①**） | ⏳ **未开工**（**排在 T09 之后**） | **判据已写死**：「**颜色（解剖学左右）+ 几何（非对称特征）双证据**」（AB6）+ 「**不得只依赖几何**」；另**AB1 的原落点**（「跑生成器 → 工作树仍干净」的**内容 + 状态双判据」）**仍挂在 T10** → 建议与 **AC6** 一并做 |
>
> ### 下一棒能不能开工
>
> **✅ 能。** T08 **可以立即开工**（**无阻塞项**）。建议**同批**带上 **AC1 / AC5 / AC6** 三条 P3（各改 1 ~ 2 个文件，都涉及「刚写死的口径」→ 趁热修最省事）；
> **AC2 / AC3 / AC4 / AC7** 并入下一次「措辞与口径」批次即可。
>
> ### 本轮的动作边界（**审计方不改实现代码**）
>
> · **未修改**任何实现代码 / schema / 规格正文 / fixture 二进制 / `.gitattributes`；
> · **只写入** `AUDIT.md` + **因审计动作而过期的指针**（`后台工具实施计划.md` 头部一句 + `README.md` 的「下一棒」一行）；
> · 探针与临时改动**全部还原**（`git status --porcelain` **空**、`git diff --exit-code` **0**）；自己的 clone 与临时脚本**已删除**（或在 `workspace/` 内，已 gitignore）。



## 附录 F.1：实施方执行记录（第三十一轮整改批次 · 2026-12-26）

> ⚠️ **本节只登记「实施方做了什么」** —— **AD1 ~ AD8 的闭环判定归审计方**。
> 第三十一轮的**原文**（§2F / §4.0F / §5F / §6F / §7H / 附录 F）**一字未改**；
> §4.0F 落点台账的**状态列也未由实施方改动**（那是审计方的动作）。
> → **复审入口**：`后台工具实施计划.md` 头部的「✅ 第三十一轮整改记录」（落点 / 实测 / 复核 / 未做项）。

**执行结果一览**

| 编号 | 实施方落点 | 可证伪实测（破坏 → 变红 → 复原 → 绿） |
|---|---|---|
| **AD1** | `player/figure.ts`（新增 `resolveFigureForm()`；`update()` 三处 `visible` 与形态合取）+ `player/scene.ts`（`applyForm()` 用同一份口径；**头属剪影几何**） | 去掉形态合取 → `player-figure.test.ts` **2 红** → 复原 **18 绿** |
| **AD2** | `player/scene.ts`（`disc.visible = groundShadow && figure.present`）+ `player/figure.ts`（`present` 初值 = `start_index === 0`） | 去掉 `&& figure.present` → **1 红** → 复原 **18 绿** |
| **AD3** | `scripts/generate-models.py`（新增 `normalize_to_lf()`，按字节规范成 LF）+ `test/line-endings.test.ts`（无 CR + 与入库 blob 逐字节一致）+ `services/pipeline/tests/test_generated_line_endings.py`（规范化函数本身）+ `fixtures/README.md` §5.4（状态判据的适用范围） | 撤回规范化 → 产物 **492 处 CRLF** + `git status` 报**假 M**（`git diff --exit-code` 仍 = 0）→ 行尾契约 **2 红** → 复原 **CRLF 0 / status 空 / 6 绿** |
| **AD4** | `scripts/check.mjs`（⑬ 的**色值 / 线宽扫描范围 → 共享层全量**（core + player + tool）+ **显式豁免登记表**（默认不豁免、范围限定到声明块内）+ 新增「写死线宽」规则）+ `实施方案.md` §4.2 / §4.5.1（**作废**那句把「稀释」写成「理由」的措辞） | `core/model.ts` 塞一个色值 + `core/presentation.ts` 在**调色板声明块之外**塞一个 → 门禁 ⑬ **红**（点名两处文件与行号）→ 复原 **绿** |
| **AD5** | `player/player.ts`（`getFraming()` 改为**惰性求值**；`setRenderSize()` 标记「视口已知」；构造时**有容器则用容器尺寸**；显式比例不受视口影响） | `setRenderSize()` 不标记视口 → `player-player.test.ts` **1 红** → 复原 **15 绿** |
| **AD6** | `player/presentation.ts`（**删掉** `ResolvedPresentation.interpolation` → 单一真相源 = `Transport.interpolation`）+ `实施方案.md` §4.5.1 / §4.7 | 单测断言 `'interpolation' in presentation === false` → 重新加回去即红 |
| **AD7** | `test/player-transport.test.ts`（「幂等」改成**事件序列**断言）+ `test/player-figure.test.ts`（**入场可见性**反例：本体 + 地面投影） | 删掉 `pause()` 的幂等守卫 → 事件序列断言**变红**（旧用例只验末态 → 删了守卫仍全绿） |
| **AD8** | `packages/material/package.json`（`@types/three` **对齐** `^0.187.0`）+ `pnpm-lock.yaml` + `test/dependency-versions.test.ts`（读**装在磁盘上的**两个版本号 → 断言相等） | 把 devDep 改回 `^0.188.0` → 版本一致性断言**变红** |

**整改批次的自测结果**

    门禁 19 步 = 16 通过 / 3 跳过 / 0 失败（跳过：① 视觉回归 / ② parity / ③ 线上渲染器校验 —— 各自原因已打印）
    TS 单测：@material/material 14 文件 / 266 用例 + tool-web 1 文件 / 7 用例（基线同批更新：13 → 14 文件、254 → 266 用例）
    Python 单测：pytest -q → 4 例（新增 3 例）
    **全新 clone（CRLF 检出态）**：跑完 19 步后 `git status --porcelain` **为空**（AD3 的核心判据）

**数据契约**：**零变化** —— `schema/material.schema.json` 未动、生成物未手改、`schema_version` 仍为 **1**；
**运行期依赖集合不变**（`{ajv, ajv-formats, three}`；只把 **devDependency** `@types/three` **对齐**到运行期版本 —— 是**对齐**，不是新增依赖）。

⚠️ **实施方发现但未改（范围外，登记给下一棒）**：`packages/material/test/helpers/player-package.ts` 的 `JOINTS`
顺序与基包的**规范 19 名顺序**在第 12 ~ 18 位**不一致** → 那几帧的二进制关节数据与 `joint_names` **错位**；
不影响本批断言（新增用例只涉**可见性 / 入场 / 构图**，不用那几位的几何），但 **T09 出画前应当更正**。

