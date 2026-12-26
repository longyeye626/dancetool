# fixture 规格（v1）

> **本文件是 T02 的产出**（实施计划 附录 B：`定 fixture 规格 + 五道 CI 门禁`，**先于 schema 定稿**）。
> 上游依据：`实施方案.md` §9.2.1（fixture 规格）/ §9.2.2（五道 CI 门禁）、
> `AGENTS.md` §3（数据契约）/ §6（目录约定）/ §9（陷阱清单）。
> 执行细则见 `后台工具实施计划.md` §4.6 与 附录 B 的 **T07**（生成器与 4 个 fixture 的落地）。
> **唯一真相源** = `schema/material.schema.json`（v1 已于 2026-12-17 定稿，实施计划 **T03**）——
> 本规格与它**必须一致**：§7 的每个字段都要能过 schema 校验（门禁 ⑤ 的同一条校验链）。
>
> ⚠️ **fixture 是「格式契约的可执行文档」**：它比 schema 更早定稿 ——
> 写第一行 schema 之前必须先有它，否则每次改格式都会被自己的门禁卡住
> （`实施方案.md` §9.2.1 的原话）。

---

## 1. 为什么要 fixture

1. **门禁需要被守的对象**：五道 CI 门禁（§9.2.2）里有三道（视觉回归 / parity / 线上渲染器校验）
   以 fixture 为输入 —— 没有 fixture，这三道门禁无法验证「渲染结果没变」。
2. **契约需要可执行的样本**：19 个关节、stride 77 / 3、右手系、接地、不变式 ⑧……
   这些规则写在文档里没人会看，写成二进制才有单测能守。
3. **产品端可以先行**：产品端用 fixture 假素材包先做（`实施方案.md` §9.2），
   假素材包**故意做得难看**（关节乱、队形空），逼着渲染器做降级处理。

---

## 2. 目录布局

~~~text
packages/material/fixtures/
  README.md                  ← 本文件（规格）
  make-fixtures.ts           ← 确定性生成器（T07 落地；手写）
  v1-minimal/
    package.json             ← 素材包本体
    motion/solo.bin          ← full 轨二进制
    fixture-meta.json        ← 测试用的期望值（**不是素材包的一部分**，见 §6）
  v1-full/
    package.json
    motion/center.bin        ← full 轨
    motion/left.root.bin     ← root 轨
    motion/right.root.bin    ← root 轨
    fixture-meta.json
  v1-no-formation/
    package.json
    motion/solo.bin
    fixture-meta.json
  v1-empty/
    package.json             ← 0 成员 / 0 帧 → **没有 motion/ 目录**
    fixture-meta.json
  __snapshots__/             ← 视觉基线（T10 落地；*.png）
~~~

- **素材包本体 = `package.json` + 它引用的 `motion/*.bin`**（`AGENTS.md` §3.5 的必填字段清单 +
  `choreo.tracks[].data` 指向的文件）。
- ⚠️ **fixture 目录里不放音频、不放原始视频、不放渲染参数**（`AGENTS.md` §5.2 / §5.6 / R7 / R8）。
- ⚠️ **不放授权凭证实体**：`source.license_evidence` 只记**包内相对路径**
  （如 `license/authorization.eml`），实体在 `workspace/materials/<id>/license/`，**不随 CDN 分发**
  （`AGENTS.md` §5.4）。
- ⚠️ `derived` 里的 `landscape.mp4` / `portrait.mp4` / `formation.png` / `cover.jpg`
  是**导出 / 发布阶段才产生的分享物料**（`实施方案.md` §4.2：`derived?` 可选，「分享物料可能还没生成」），
  **fixture 不落地这些文件**，只填字段以验证「字段齐全」路径。
- `.gitignore` 只对 `packages/material/fixtures/**/*.bin` 反选（审计 L1 整改后）——
  二进制入库，媒体文件仍然全局忽略。
  ⚠️ **实测过**：`git status --ignored` 里 `.bin` **没有**出现在忽略清单 → `v1-full/motion/*.bin` 等**真的入库**
  （「登记表说入库、实际没入库」是本项目最贵的那类洞）。
- ✅ **生成器已落地**（T07）：`make-fixtures.ts`；命令 = **`pnpm -F @material/material fixtures`**
  （`packages/material/package.json` 的 npm 脚本）。**幂等**：连跑两次 `git diff` 必须为空。
  落地细节见 §11。

---

## 3. 二进制布局（`AGENTS.md` §3.3）

| 轨类型 | `kind` | `format` | `layout` | stride | 每帧字节 | 字节序 |
|---|---|---|---|---|---|---|
| 全身骨架 | `full` | `bin_f32_v1` | `xyz_conf_facing` | **77** = 19×3 + 19 + 1 | 308 B | little-endian float32 |
| 走位 + 朝向 | `root` | `bin_root_f32_v1` | `xz_facing` | **3** = x, z, facing | 12 B | little-endian float32 |

帧内偏移（**唯一真相源是 `packages/material/src/core/stride.ts`**，本表只作规格说明）：

~~~text
full 轨：joint j 的 x/y/z 在 [j*3, j*3+3)；conf 在 57 + j；facing 在 76
root 轨：x 在 0，z 在 1，facing 在 2
~~~

### 3.1 `skeleton` 块（**`kind == "full"` 的轨必填**）

`AGENTS.md` §3.5 的必填字段清单里有一项是**轨道级**的：`choreo.tracks[].skeleton` ——
**`kind == "full"` 的轨必填**（`kind == "root"` 的轨**不带**它）。

| 字段 | 值 | 来源 |
|---|---|---|
| `format` | `"bin_f32_v1"` | 常量 |
| `layout` | `"xyz_conf_facing"` | 常量（stride 77） |
| `joint_names` | **19 个，顺序固定** | **`实施方案.md` §3.2 示例里的 `skeleton.joint_names`**（同一份，**不要手抄**） |
| `joint_roles` | 19 个关节各一个角色（`head` / `torso` / `arm` / `hand` / `leg` / `foot`） | **`实施方案.md` §3.2 示例里的 `joint_roles`** |
| `joint_parents` | 19 个关节的父关节（`hips` 为 `null`） | **`实施方案.md` §3.2 示例里的 `joint_parents`** |

- ⚠️ **`skeleton` 必须在包内**（不得硬编码在渲染器里）—— 移动端小屏降级依赖语义
  （`AGENTS.md` §3.2 / 计划 §4.3 规则 7）。
- ⚠️ `joint_roles` / `joint_parents` 的**合法性**（父关节下标更小、无环）**无法用 JSON Schema 表达**
  → 由**解析器硬校验**（`实施方案.md` §13.3-A 的 **A-9**）。

**轨长（`AGENTS.md` §3.3 / 计划 §4.4）**：

~~~text
该成员轨道的帧数 = choreo.frame_count − tracks[].start_index
该成员轨道的字节数 = 帧数 × stride × 4
~~~

- ⚠️ `start_index` 是**全局帧序列的起始帧**（缺省 0），**不是成员序号**。
- ⚠️ **v1 不支持「中途退场」**：每条轨道必须延伸到 `choreo.frame_count`；
  帧数与 `.bin` 实际长度不一致 = **数据损坏 → 解析期报错**（不补帧、不兜底）。
- ⚠️ **关节坐标是世界坐标**（含走位与垂直起伏），`hips` **不在原点**；
  `root` = `hips` 在地面（Y = 0）上的投影点。

---

## 4. 坐标系与参考姿态（右手系，`AGENTS.md` §3.1）

~~~text
+Y = 向上      +Z = 角色正前方（facing = 0 时朝 +Z）      +X = 角色左手方向
右手系（X × Y = Z）；单位 = 米；地面 = Y = 0
~~~

### 4.1 参考姿态（`scale = 1.0` 时的站立人偶）

下表是**生成器的输入**：所有 fixture 的 full 轨都由它派生（转身 / 摆臂 / 走位都是它的变换）。
数值取「身高 1.70 m、头顶高 = 头顶 + 0.15 m 补偿」的人偶（`AGENTS.md` §9 身高归一化口径）。

| 关节 | x（左手 +） | y | z（前 +） | 说明 |
|---|---|---|---|---|
| `hips` | 0.00 | 0.95 | 0.00 | 髋部中心 |
| `spine` | 0.00 | 1.10 | 0.01 | |
| `chest` | 0.00 | 1.24 | 0.00 | |
| `neck` | 0.00 | 1.40 | -0.01 | |
| `head` | 0.00 | 1.55 | 0.00 | = MP **鼻尖** landmark 位（头顶高 = 1.55 + 0.15 = **1.70**） |
| `l_shoulder` | **+0.18** | 1.38 | 0.00 | 左手在 **+X** 侧（右手系） |
| `l_elbow` | +0.22 | 1.12 | 0.02 | |
| `l_wrist` | +0.20 | 0.88 | 0.05 | |
| `r_shoulder` | **-0.18** | 1.38 | 0.00 | 右手在 **-X** 侧 |
| `r_elbow` | -0.22 | 1.12 | 0.02 | |
| `r_wrist` | -0.20 | 0.88 | 0.05 | |
| `l_hip` | +0.10 | 0.90 | 0.00 | |
| `l_knee` | +0.11 | 0.50 | 0.01 | |
| `l_ankle` | +0.11 | 0.10 | 0.00 | |
| `l_toe` | +0.11 | **0.00** | +0.12 | **最低脚 = 0**（接地，见 §5.1） |
| `r_hip` | -0.10 | 0.90 | 0.00 | |
| `r_knee` | -0.11 | 0.50 | 0.01 | |
| `r_ankle` | -0.11 | 0.10 | 0.00 | |
| `r_toe` | -0.11 | **0.00** | +0.12 | |

### 4.2 不变式 ⑧（身体朝向 = `facing`）

每个 fixture 的**每一帧**都必须满足（`AGENTS.md` §3.1 / 方案 §5.5.1）：

~~~text
normalize(cross(l_shoulder − r_shoulder, up)) == (sin(facing), 0, cos(facing))
~~~

用 §4.1 的姿态验算：`l_shoulder − r_shoulder = (+0.36, 0, 0)` →
`cross((0.36,0,0), (0,1,0)) = (0, 0, 0.36)` → 归一化 `(0,0,1)` = `(sin 0, 0, cos 0)` ✓（`facing = 0`）。

- ⚠️ **参考姿态的 `l_shoulder` / `r_shoulder` 必须严格关于 YZ 平面对称**（同 y、同 z）——
  否则 `facing = 0` 与不变式 ⑧ 对不上，而**它不报错**。
- ⚠️ **例外**：`annotations.facing_overrides` 登记的区间**故意**不满足（人工覆盖 / 时序消歧）——
  单测 ⑧ 必须**按记录跳过**这些区间（`AGENTS.md` §9）。
- 姿态变换时（转身 / 摆臂）**必须同步改 `facing`**：绕 Y 轴旋转 θ 时
  `facing += θ`，且**整帧旋转**（每个关节 + root + facing，`AGENTS.md` §3.1 的 `stage_rotation` 口径）。

---

## 5. 每个 fixture 都必须满足的通用不变量

### 5.1 接地（脚着地假设）

~~~text
每帧：min(y(l_ankle), y(r_ankle), y(l_toe), y(r_toe)) ≥ −ε（ε = 1e-3 m）
      且至少有一帧 ≈ 0
~~~

- 接地参考点是**脚趾**（不是踝）；`hip_height(t)` 是**推导值**，不是写死的常量
  （`AGENTS.md` §3.1：写死会让个体比例一变就脚陷地下 / 整体浮空）。
- ⚠️ v1 的「接地一致性」自洽性检查是**空转**的（脚着地假设下最低脚恒在 y = 0）——
  有效的自洽性检查是「髋高帧间突变」与「腿部伸展率异常」（`AGENTS.md` §9）。

### 5.2 右手系（手性）

- `+X = 角色左手方向`；`l_` 关节的 x 为正、`r_` 关节的 x 为负（参考姿态即如此）。
- ⚠️ **手性一旦写进 `.bin` 与视觉基线，事后改 = 全量重做**（`实施方案.md` §9.1）——
  所以 fixture 入库前必须先过镜像守门测试（`AGENTS.md` §9「渲染画面与源视频帧左右叠加」）。
  ⚠️ **时序澄清（T07 落地时登记 · 审计 H14 的依赖倒置）**：这条守门的**断言对象是「渲染画面」**
  → 需要渲染器（T08 的 player + T09 的 `renderAt`）→ **T07 阶段无法执行**。
  **T07 的做法** = 交付**「正对镜头的假人偶」数据**（`v1-minimal`，见 §7.1）+ **数据级**的手性守门
  （`l_*` 在 +X / `r_*` 在 −X / 双肩严格关于 YZ 平面对称 / 不变式 ⑧）；
  **镜像守门 ① 的实现留在 T10**（那里顺序本来就正确）→ **不得**把「T07 已入库」当成「已过镜像守门」。
- ⚠️ **视觉回归发现不了镜像**：一张镜像的基线照样是绿的 → 镜像守门与视觉回归**两道都要有**，
  不能互相替代（`AGENTS.md` §9 / 计划 §4.7）。

### 5.3 `scale` 是整段常量，且必须被记录

- `scale` 是**整段常量**（不是逐帧）——逐帧缩放会伪装成「人在长高 / 变矮」（`AGENTS.md` §9）。
- ⚠️ **每个 full 轨的 fixture 必须在元数据里记录归一化后的 `scale`**（§6）——
  单测 ⑦ 直接比对那个值，**不**「测试与实现各算一次 P95」
  （百分位算法不同会差一个 ulp，按「数值相等」写会假红，审计 F4）。
- 本规格的合成 fixture 一律 `scale = 1.0`（姿态就是按 1.70 m 归一化后的身高写的）。

### 5.4 确定性

- 生成器 `make-fixtures.ts` **必须确定性**：自带 LCG 伪随机，**禁止 `Math.random`**
  （`AGENTS.md` §4 也禁止共享层用 `Math.random`）——同一命令产出**逐字节一致**的文件，
  否则 CI 的 diff 门禁每次都会红。
- 生成物**提交进仓库**（不能靠脚本临时生成）——否则门禁每次跑出来的都不一样
  （`实施方案.md` §9.2.1）。
- 重新生成必须**幂等** —— **两条判据都要过**（审计 AB1 · P1）：
  1. **内容判据**：`pnpm -F @material/material fixtures` 连跑两次 → `git diff --exit-code` **退出码 0**（内容不变）；
  2. **状态判据**：同一命令跑完后 `git status --porcelain` **为空**（工作树不脏）。
  ⚠️ **为什么两条都要**：只有内容判据时，Windows（`core.autocrlf=true`）上「内容一致但行尾不同」
     会让 `git status` 报出一串**假 M** → 团队的本能反应是「再生成一次并提交」或「把这一步跳过」
     → **fixture 基线（本项目最贵的东西）的门禁被稀释**；只有状态判据时，换一台机器 /
     换一个 `core.autocrlf` 设置就会**假红**。
- ⚠️ **状态判据的口径（审计 AC6 · 2026-12-26 写死 · AD3 · 2026-12-26 收紧）**：
  「工作树干净」**不只**指 fixture 路径 —— 门禁的第 1 步会**重新生成**
  `packages/material/src/core/material.types.ts` 与
  `services/pipeline/src/pipeline/generated/material_models.py` → **这两个生成物也在判据范围内**
  （跑完 `node scripts/check.mjs` 后 `git status --porcelain` **必须为空**）。
  → 修法：仓根 **`.gitattributes`** 把**两个生成物**也钉成 `text eol=lf`
  （+ `git add --renormalize`）→ **检出态 = 生成器产出** → 假 M 消失。
  → 契约由 `packages/material/test/line-endings.test.ts` 守住（删掉那两行 → **当场变红**）。
- ⚠️ **「状态判据为空」的适用范围（审计 AD3 · 2026-12-26 写死 · 必须知道才能不误判）**：
  1. **判据的对象 = 整棵工作树**（不是只有 fixture 路径），**且必须在「跑完门禁之后」判** ——
     门禁的第 1 步会**重新生成**两个生成物 → **跑门禁之前**看 `git status` 没有意义；
  2. **必须在一个「全新的检出」上成立** —— 旧工作树的 git **stat 缓存**可能「认识」一个行尾不对的文件
     → 报 clean；**一刷新索引 / 一换机器就现形**（审计 AD3 的实测：全新 clone 跑完门禁 → ` M` 一个假 M）；
  3. **前提是「生成器产出 = 属性要求 = 检出态」三处一致**：
     `scripts/generate-types.ts` 与 `scripts/generate-models.py` **都写 LF**（后者在生成后按字节**规范成 LF**），
     `.gitattributes` 把两个生成物钉成 `text eol=lf` → **三处一致** → 假 M 不可能出现；
  4. **契约测试**（`packages/material/test/line-endings.test.ts`）：
     「工作树副本**无 CR**」+「与**入库 blob 逐字节一致**」（`git show HEAD:<path>`）；
     Python 侧另有 `services/pipeline/tests/test_generated_line_endings.py` 守住**规范化函数本身**。
- ⚠️ **行尾必须钉死**（审计 AB1）：仓根的 **`.gitattributes`** 把 `packages/material/fixtures/**/*.json`
  钉成 `text eol=lf`、把 `*.bin` 钉成 `binary`（**生成物另见上面 AC6 那一段**）→ **检出态与生成器产出逐字节相同**，
  **Windows 与 Linux 的结论一致**。
  单测侧另有**行尾无关**的兜底（`fixtures.test.ts` 的「比对与行尾无关」用例）——
  **贡献者本机的 `core.autocrlf` 不可控** → **仓库内容不能依赖它**。
- ⚠️ **落地补充（T07）**：`Math.sin` / `Math.cos` **也**不能用 —— 它们的**末位**在不同 JS 引擎上可能差 1 ulp
  → 同一命令在两台机器上可能产出**差几个字节**的二进制 → CI 的 diff 门禁反复变红。
  → 生成器改用**只含四则运算的泰勒级数** `dsin` / `dcos`（归约到 `[-π/2, π/2]` 后取到 `x²¹` 项
  → 截断误差 < 1e-15）→ **逐平台逐位一致**；坐标写入前再**量化到 1e-4**（抹掉双精度末位噪声）。

---

## 6. fixture 元数据（`fixture-meta.json`）

**它不是素材包的一部分** —— 素材包 = `package.json` + 它引用的 `motion/*.bin`；
`fixture-meta.json` 是**测试用的期望值**，发布流程不收它。

~~~json
{
  "fixture": "v1-full",
  "generator": "make-fixtures.ts@2",
  "fps": 30,
  "frame_count": 120,
  "tracks": [
    {
      "member_id": "center",
      "kind": "full",
      "data": "motion/center.bin",
      "start_index": 0,
      "frames": 120,
      "stride": 77,
      "bytes": 36960,
      "scale": 1.0
    },
    {
      "member_id": "left",
      "kind": "root",
      "data": "motion/left.root.bin",
      "start_index": 0,
      "frames": 120,
      "stride": 3,
      "bytes": 1440
    }
  ]
}
~~~

- `bytes` = `frames × stride × 4`；单测 ④ 用它核对「`.bin` 实际长度 == 轨长」，
  不一致 = **数据损坏 → 解析期报错**。
- `scale` **只对 full 轨有意义**（root 轨没有关节，没有身高可归一化）。
- `generator` 在生成器的算法变更时递增 —— 它是「这批二进制是哪一版生成器产的」的标记。

---

## 7. 四个 fixture 的规格

> ⚠️ **验收本规格时，探针必须「只写各 fixture 自己的字段表里有的字段」**（**一个都不多补**）——
> **少一个必填字段就该红**（审计 S1）。
> ⚠️ 此前那句「四个 fixture 4/4 通过」是**探针替规格补上了规格没写的字段**才绿的 → **恒真断言**
> （\`AGENTS.md\` §9：「用同一个式子自证是恒真断言，永远不会红」）—— 同一个错误探针连绿了三轮。
> 现在 §7.1 ~ §7.4 的字段表**各自完整**（必填字段一个不缺）→ 「4/4」才**第一次**成立。

### 7.1 `v1-minimal` —— 最小可用包

| 项 | 值 |
|---|---|
| 覆盖什么 | **只有必填字段**：1 个成员、`kind == "full"`、最短时长、**缺所有可选字段** |
| 必须能验证 | 解析器在**缺所有可选字段**时仍能工作；老素材缺字段不得崩溃（`AGENTS.md` §3.4 规则 2） |
| `schema_version` | **`1`**（**必填** —— `AGENTS.md` §3.5 必填字段清单里的 `schema_version`；当前恒为 1） |
| `id` | `fixture_minimal__fancam__edit01` |
| `song` | **只给 `version_type: "fancam"`**（其余 song 字段全部缺省） |
| `source` | **只给 `kind` / `url` / `license`**（其余缺省） |
| `beats` | `bpm: 120`、`offset: 0`、`beats: [0.0, 0.5]`、`downbeats: [0.0]`、`eight_counts: []` |
| `choreo` | `fps: 30`、`frame_count: 3`、1 条 full 轨（`member_id: "solo"`、`start_index: 0`、**`skeleton`（必填 → §3.1）**） |
| **必须缺省** | `stage_rotation`、`choreo.duration`、`choreo.members`、`choreo.formation_events`、`annotations`、`derived` |

⚠️ **`stage_rotation` 必须缺省**（`实施方案.md` §9.2.1 明写）—— 验证「可选字段缺失不崩」。

📌 **它就是「正对镜头的假人偶」测试数据**（T07 落地时登记）：**站立、静态、`facing = 0`、身体朝 +Z**
（成员 `solo`）→ 供 **T10 的镜像守门 ①**（断言「解剖学左手出现在画面右侧」）当输入。
⚠️ **本 fixture 只提供*数据*** —— 镜像守门 ① 的**实现**在 **T10**（断言对象是渲染画面 → 需要 T08 / T09）。

⚠️ `choreo.members` **缺省**是刻意的：`members[]` 查不到 `member_id` 时，
渲染端显示 `member_id` 本身（计划 §4.3 规则 6）—— 这条降级路径要有样本。

### 7.2 `v1-full` —— 全字段路径

| 项 | 值 |
|---|---|
| 覆盖什么 | **所有字段齐全**：多成员（full + root 混合）、8 拍网格、段落、point part、队形变化点、`derived` 产物齐全 |
| 必须能验证 | 完整渲染；`resolvePresentation` / `resolveFraming` 的各分支 |
| `schema_version` | **`1`**（**必填**） |
| `id` | `fixture_full__music_show__edit01` |
| `stage_rotation` | **`0.0`（显式写出）**，`实施方案.md` §9.2.1 |
| `song` | 全字段（含 `title_ko: null`、`official_url`、`choreographer: null`、`release_date`、`tags`） |
| `source` | 全字段（含 `license_note: null`、`license_evidence: "license/authorization.eml"`、`contributor: null`、`reviewer`、`reviewed_at`、`captured_at`）—— ⚠️ `license_evidence` 是**形状占位**，见下方注 |
| `beats` | `bpm: 120`、`offset: 0.0`、`beats` = 8 个四分音符（0.0 → 3.5，步长 0.5）、`downbeats` = `[0.0, 2.0]`、**1 个 8 拍组**（`index: 1`、`start: 0.0`、`end: 4.0`、`beat_start: 0`、`beat_end: 7`、`label: "1"`） |
| `choreo` | `fps: 30`、`frame_count: 120`、`duration: 4.0`、**3 条轨**：`center`（full，**`skeleton` 必填 → §3.1**）+ `left`（root，**无** `skeleton`）+ `right`（root，**无** `skeleton`）；`members` 3 条（带 `name` / `role`）；`formation_events` 2 条 |
| `annotations` | `sections`（`chorus`）、`point_part`、`cues`、`facing_overrides` 各 ≥ 1 条 |
| `derived` | **4 个字段全填**（`landscape.mp4` / `portrait.mp4` / `formation.png` / `cover.jpg`） |

⚠️ **`license_evidence` 是「形状占位」** —— 路径 `license/authorization.eml` **不指向真实文件**：
fixture **不落地授权凭证实体**（§2 / `AGENTS.md` §5.4 —— 凭证实体在 `workspace/materials/<id>/license/`，
**不随 CDN 分发**）。
→ 将来任何「**包完整性 / 路径可达**」检查**必须把 fixture 排除** —— 否则这类失败看起来像
「fixture 坏了」，而不是「规格没交代」；
→ 另一个选项是**让 v1-full 不写这个可选字段**；本规格选「**保留字段 + 写明占位**」，
因为 v1-full 的目的正是走「字段齐全」路径。

**队形（舞台坐标，`+Z` 前 / `+X` 左手）**：

| 成员 | 轨类型 | 起止位置（x, z） | `facing` |
|---|---|---|---|
| `center` | full | (0.00, 0.40) → (0.00, 0.40)（不动） | 0（仅覆盖区间例外，见下） |
| `left` | root | (-0.60, 0.00) → (-0.40, 0.60) | 0 |
| `right` | root | (+0.60, 0.00) → (+0.40, 0.60) | 0 |

- 成员名 `left` / `right` 指**舞台方位**（`left` 在俯视队形图的**左**侧 = x < 0 = 3 点侧），
  **不是解剖学左右**（解剖学左右是 `l_` / `r_` 关节的前缀）。
- ⚠️ **`v1-full` 的多成员 root 轨是「手写数据」**：v1 的多成员队形本来就是**人工标注**的
  （`实施方案.md` §9.2.1）—— fixture 体现的是**最终格式**，不是生产方式。

**`facing_overrides` 的样本（不变式 ⑧ 的例外区间）**：

~~~json
[{ "member_id": "center", "start": 1.0, "end": 1.5, "reason": "manual_flip" }]
~~~

- 覆盖区间 = 第 30 ~ 44 帧（`t = frame / fps`）；这些帧的 `facing = π`，
  而**关节姿态不跟着转** → 该区间**故意**不满足不变式 ⑧ → 单测 ⑧ 必须**跳过**它
  （`AGENTS.md` §9「不变式单测要跳过被覆盖的区间」）。
- ⚠️ `member_id` **必填**、`reason` 区分**两种来源**（`manual_flip` / `manual_point` 人工覆盖、
  `temporal_disambig` 时序消歧）（审计 F2 / F3）。
- ⚠️ **区间语义（开区间）**：`start` / `end` 是**绝对秒**（不是帧），且 **`end` 是开区间** →
  覆盖的帧区间 = `[start × fps, end × fps)` = 第 **30 ~ 44** 帧
  （`end = 1.5` → 帧 45 **不**在覆盖区间内）。
  按**闭区间**实现会**多跳一帧**（帧 45 本该被检查）→ 不变式 ⑧ 的覆盖率悄悄变低，**而且不报错**
  （`实施方案.md` §5.5.1 警告的「白白跳过一个本该被检查的区间」）。
  帧↔秒换算**只在这一处发生**：帧 → 秒 = `frame / fps`（计划 §4.4）。
  → **T03 落地 A-12 时，schema 的 description 必须同步写明这条语义**（已登记在 附录 B **T03**）。

### 7.3 `v1-no-formation` —— 有骨架、无队形

| 项 | 值 |
|---|---|
| 覆盖什么 | 有全身骨架但**无队形数据**（**无 root 轨、无 `formation_events`**） |
| 必须能验证 | 「有 formation / 无 formation」是**两个合法状态**；俯视队形图要能**降级为「仅主体」**而不是报错 |
| `schema_version` | **`1`**（**必填**） |
| `id` | `fixture_no_formation__live__edit01` |
| `song` | **只给 `version_type: "live"`**（其余 song 字段全部缺省；与 id 的 `__live__` 段一致） |
| `source` | **只给 `kind` / `url` / `license`**（其余缺省） |
| `beats` | `bpm: 120`、`offset: 0`、`beats: [0.0]`、`downbeats: [0.0]`、`eight_counts: []` |
| `choreo` | `fps: 30`、`frame_count: 60`、**1 条 full 轨**（`member_id: "solo"`、**`skeleton` 必填 → §3.1**）；**`members` 有 1 条**（身份信息 ≠ 队形） |
| **必须缺省** | **root 轨**、**`formation_events`**、`stage_rotation`、`derived` |

- ⚠️ `members[]` **保留**：它只记身份（`member_id` / `name` / `role`），**不记位置**
  （计划 §4.3 规则 5 / 6）—— 「没有队形」指的是**没有走位数据**，不是「不知道有谁」。

### 7.4 `v1-empty` —— 空素材

| 项 | 值 |
|---|---|
| 覆盖什么 | 空素材（**0 成员 / 0 帧** / 空标注） |
| 必须能验证 | 解析器不崩；渲染器给出**空态 UI**（产品端素材库的空状态） |
| `schema_version` | **`1`**（**必填**） |
| `id` | `fixture_empty__other__edit01` |
| `song` | **只给 `version_type: "other"`**（其余 song 字段全部缺省；与 id 的 `__other__` 段一致） |
| `source` | **只给 `kind` / `url` / `license`**（其余缺省） |
| `beats` | `bpm: 120`、`offset: 0`、`beats: [0.0]`、`downbeats: [0.0]`、`eight_counts: []` |
| `choreo` | `fps: 30`、**`frame_count: 0`**、**`tracks: []`**、`members: []`、无 `formation_events` |
| `annotations` | `sections: []`、`cues: []`（`point_part` 缺省） |
| **没有** | **没有 `motion/` 目录**（0 帧 = 0 字节 = 没有二进制） |

⚠️ **没有 full 轨 → 就没有 `skeleton`**（`skeleton` 只在 `kind == "full"` 的轨上必填）；
但顶层 `schema_version` **仍然必填** —— 它是**格式版本号**，与有没有轨道无关
（`AGENTS.md` §3.5 必填字段清单里的 `schema_version`；解析器按它分派版本，缺了就无法分派）。

- ⚠️ **`choreo.tracks` 必须允许空数组**（`AGENTS.md` §3.3 / 方案 §13.3-A 的 **A-2**：
  `minItems` 由 1 放宽为 0）—— 否则这个 fixture 按现行 schema 根本过不了校验，也就无法验证「空态」。
- ⚠️ **`downbeats` 至少 1 个**（**A-3**：`minItems: 1`）→ 空素材也要给出一个下拍，
  否则过不了 schema。

---

## 8. 可选 fixture（非必需项）

| fixture | 作用 | 状态 |
|---|---|---|
| `v1-rotated` | `stage_rotation = π`（背面机位）—— 守住「**人偶身体**与 `facing` **同向**」的回归（审计 E2：只旋 root 与 facing → 「人」与「箭头」差 180°，**不报错**） | 可选，`实施方案.md` §9.2.1 明确「不属于四件套的必需项」 |
| `v1-real-001` | **回归样本**：素材发布后，把真实素材的 package + motion 保留下来（`AGENTS.md` §3.4 规则 6：「必须同时更新 fixture，并保留至少一个旧版本真实素材作为回归样本」） | v1 阶段先建**占位目录 + README 说明**，不放数据 |

---

## 9. 与五道 CI 门禁的关系

| 门禁（`实施方案.md` §9.2.2） | 消费哪些 fixture | 什么时候转常开 |
|---|---|---|
| ① **fixture 视觉回归** | 四个 fixture 的**首帧 / 中间帧 / 末帧**截图 → `__snapshots__/*.png`；比对用 `pixelmatch`（阈值：平均色差 < 0.1% 且最大差异像素占比 < 0.5%，计划 §4.7） | T07（造 fixture）+ T08/T09（渲染器）→ **T10** |
| ② **跨宿主 parity** | 同一 fixture 在「工具渲染页」与「产品渲染页」各截一张比对 | **阶段 ⑨**（产品端就位）—— 此前 `check.mjs` **显式 skip 并打印原因** |
| ③ **线上渲染器校验** | 用线上版本的渲染器跑新素材，确认老素材仍能读（`AGENTS.md` §3.4 规则 5） | **阶段 ⑨** + 线上发布就位 |
| ④ **类型 + 单测** | 不消费 fixture，但**单测**消费（解析往返、stride、接地、不变式 ⑧、`scale` 比对、**解析器拒绝路径**）—— ⚠️ **拒绝路径 = `实施方案.md` §3.2「解析器的硬校验」① ~ ⑫，每条至少一个反例**，但**判据必须分型**（审计 S2：把 `toThrow()` 套到**非拒绝型**约束上 = 写出与规格相反的用例）：**拒绝型 8 条**（① ⑤ ⑥ ⑦ ⑧ ⑨ ⑩ ⑪）各 1 个 `expect(() => parse(bad)).toThrow()`；**降级型 ②** / **警告型 ⑫** 断言「**不抛** + 有 warning」；**许可型 ④** 断言「空 `tracks` **不抛**」；**公式型 ③**（duration 的单源推导式）**无独立反例**（失败面由 ⑧ 覆盖）。反例**就地改字段**（把 `beats` 倒序 / 把 `member_id` 改成不存在的 / 把 `duration` 改错 / 把拍序号改越界）→ **不新增任何 fixture 文件**（审计 R3 / S2） | **常开**（T05 起有 TS 测试） |
| ⑤ **文档示例可校验** | `实施方案.md` §3.2 的示例 package.json → 过 `schema/material.schema.json` | **T03**（schema 定稿）—— 此前 **skip 并打印原因** |

⚠️ **门禁是先于代码定义的**（`实施方案.md` §9.2.2）：先定 fixture 与门禁，再写 schema，最后才写渲染器。
顺序反了的话，第一次改格式就会被自己的门禁卡住，然后所有人都会想「把门禁放宽一点」。

---

## 10. 与红线的对应（逐条自查）

| 红线 | 本规格的落地 |
|---|---|
| `AGENTS.md` §3.1 右手系（`+X` = 左手） | §4 参考姿态：`l_*` 在 +X、`r_*` 在 -X |
| `AGENTS.md` §3.1 脚着地假设（`hip_height(t)` 推导） | §5.1 接地不变量（最低脚 = 脚趾，y ≈ 0） |
| `AGENTS.md` §3.1 不变式 ⑧（身体朝向 = `facing`） | §4.2 + §7.2 的 `facing_overrides` 例外区间 |
| `AGENTS.md` §3.2 19 个关节、顺序固定 | §3 帧内偏移；`joint_names` / `joint_roles` / `joint_parents` 全部进包（不得硬编码在渲染器里） |
| `AGENTS.md` §3.3 stride 77 / 3、轨长公式 | §3 二进制布局表 |
| `AGENTS.md` §3.5 必填字段 | §7 每个 fixture 的字段表；`v1-minimal` 只给必填字段 |
| `AGENTS.md` §4 禁止 `Math.random` | §5.4 生成器用 LCG，禁用 `Math.random` |
| `AGENTS.md` §5.2 / §5.6 素材包不含音频 / 原视频 | §2 目录布局（只放 `package.json` + `motion/*.bin` + 元数据） |
| `AGENTS.md` §5.4 授权凭证实体不入包 | §2（`license_evidence` 只记相对路径，实体在 `workspace/`） |
| `AGENTS.md` §6 目录约定 | §2（`fixtures/` 下只有 4 个具名 fixture + 规格 + 生成器 + `__snapshots__/`） |
| `AGENTS.md` §9 陷阱清单 | §4.2 / §5.1 / §5.2 / §5.3（手性、接地、scale 记录、镜像守门不能被视觉回归替代） |

---

## 11. 实现落地记录（T07 · 2026-12-26）

> 本节登记**规格与实现之间需要对齐的事实** —— 目的是**不让规格与实现各说各话**。
> 落点清单与验收判据见 `后台工具实施计划.md` 的「✅ T07 实施记录」。

**A. 生成器**

| 项 | 事实 |
|---|---|
| 位置 / 命令 | `packages/material/fixtures/make-fixtures.ts`；**`pnpm -F @material/material fixtures`** |
| 确定性 | 自带 **LCG**（固定种子 + 固定遍历顺序 → 逐关节置信度可复现）；**禁止 `Math.random`**；**连 `Math.sin` / `Math.cos` 也不用** → 自实现**只含四则运算的泰勒级数** `dsin` / `dcos`（归约到 `[-π/2, π/2]` 后取到 `x²¹` 项 → 截断误差 < 1e-15）→ **逐平台逐位一致**；坐标写入前**量化到 1e-4** |
| 偏移常量 | 全部取自 **`core/stride.ts`**（本文件**不**硬编码 77 / 3 / 19 / 57 / 76） |
| ajv | **不引入**（只 import **无 ajv** 的 `core/stride.ts` + `core/material.types.ts` 的**类型**）→ **校验放在测试里**（`packages/material/test/fixtures.test.ts` 走带 ajv 的 `parseMaterial`） |
| 幂等 | 每次先清掉该 fixture 的 `motion/` → 连跑两次 `git diff` **为空**（实测） |
| 字节序 | **little-endian float32**（用 `DataView.setFloat32(..., true)` 显式写，**不**依赖平台字节序） |

**B. 四个 fixture 的「规格 → 实现」对齐点**

| fixture | 规格里的「刻意缺省」 | 实现 |
|---|---|---|
| `v1-minimal` | `stage_rotation` / `choreo.duration` / `choreo.members` / `choreo.formation_events` / `annotations` / `derived` | **全部缺省** ✓；3 帧；**静态站立**（摆臂 = 0）→ 它就是 §7.1 末尾登记的「正对镜头的假人偶」 |
| `v1-full` | —— | 全字段；`center` 轨**摆臂**（§4.1 的合法变换），`left` / `right` 是 root 轨（走位按 §7.2 的表）；覆盖区间 = 第 30 ~ 44 帧 |
| `v1-no-formation` | root 轨 / `formation_events` / `stage_rotation` / `derived` | **全部缺省** ✓；另**刻意缺省** `choreo.duration` 与 `annotations` —— §7.3 的字段表里**没有**这两项 → 按「**探针只写表里有的字段**」的规矩**不补**（补了 = 替规格补字段 = 恒真断言） |
| `v1-empty` | —— | `choreo.duration` 同样**不补**；`annotations` 只给 `sections: []` 与 `cues: []`（`point_part` 缺省）；**没有 `motion/` 目录** |

**C. 仍然开放的事项**

- **镜像守门 ① 未实现**（属 **T10**）—— 见 §5.2 的时序澄清；T07 只给**数据** + **数据级**的手性守门。
- **审计 AA1 的写入侧口径未动**（「点位在**落盘值**上算」+ 写入侧先量化 / 先吸附）→ **T08 开工前必须清**。
  本批只保证 fixture 的 `facing` 取**扇区中心**（0 与 π），且**写盘后仍离边界 ≥ 1e-3 弧度**。

**D. 行尾与幂等（审计 AB1 · 2026-12-26 整改）**

| 项 | 事实 |
|---|---|
| 行尾策略 | 仓根 **`.gitattributes`**：`*.bin binary` + `packages/material/fixtures/**/*.json text eol=lf` → **检出态与生成器产出逐字节相同**（Windows / Linux 一致） |
| 比对口径 | `fixtures.test.ts` 的内容指纹**先归一化行尾**（只对 `.json`；`.bin` 按原始字节）→ **比对与行尾无关** |
| 反例 | 「比对与行尾无关」用例：把 4 个 fixture 原样复制到临时目录并把 JSON 改成 **CRLF** → 指纹**仍与仓库里的完全一致**（= 行尾无关） |
| 幂等判据 | **两条**：`git diff --exit-code` 退出码 **0**（内容）**且** `git status --porcelain` **为空**（状态）｜⚠️ **状态判据的范围与前提见 §5.4 的「AD3」那一条**（跑完门禁之后 / 全新检出 / 生成器写 LF） |

**E. 确定性原语与髋高（审计 AB2 / AB5 · 2026-12-26 整改）**

| 项 | 事实 |
|---|---|
| `dsin` / `dcos` 的口径 | 泰勒级数（归约到 `[-π/2, π/2]` 后取到 `x²¹` 项）→ **截断 < 1e-18**；**实测**最大绝对误差 **≈ 2.5e-15**（`dsin` ≈ 7.8e-16）—— **主导项是「舍入」不是「截断」**（原文把舍入误记成截断，审计 AB2 更正） |
| 断言覆盖 | **特征点表**（0 / ±π/2 / ±π / ±3π/2 / ±2π / ±12.46）+ **归约不变式**（`dsin(x + 2π) ≡ dsin(x)`）+ **折叠不变式**（`dsin(π − a) ≡ dsin(a)`），阈值 **1e-15**（旧版的 32 点等距网格**一个特征点都没盖到** → 两个分支从未被断言触及） |
| 髋高 | **推导值**：参考姿态只描述**相对几何**（局部原点在髋部），绝对高度由 `deriveHipHeight` 推导（= `AGENTS.md` §3.1 的 `hip_height(t)` = −min(脚部 local_y)）→ **不再有写死的 0.95** |
| 生成器版本 | `make-fixtures.ts@1` → **`make-fixtures.ts@2`**（算法变更 → 递增）；**`.bin` 逐字节不变**（推导出的髋高恰等于旧写死值 → 产出对「参考姿态怎么表达」**不敏感**） |

