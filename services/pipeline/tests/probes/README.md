# 跨层探针（**为什么放在这里**）

本目录是 **Python 测试树**里的**跨层探针**：它们用 **node** 直接加载**仓内**的
TypeScript 源码，去验证**跨层**的事实：

| 探针 | 加载谁 | 验证什么 |
|---|---|---|
| `core-read-probe.mjs` | `packages/material/src/core/index.ts`（共享层的真解析器 `parseMaterial`） | `services/pipeline` **组出来的**素材包**能被共享层读** → 「产物合法」是**实测**，不是承诺 |
| `camera-pose-probe.mjs` | `packages/material/src/player/camera.ts`（`resolveCameraPose`） | 守门断言 ⑥-a 的**渲染侧**那一段：「世界 +X 落在画面右侧」是**渲染器的事实** → 自己重算一遍 = 「用同一个式子自证」 |

## 为什么放在 `services/pipeline/tests/probes/`（而不是 `packages/material/` 或 `scripts/`）

1. **它服务的是「管线 → 共享层 / 渲染层」这条边界**：被测对象是 **`pipeline.assemble` 的产物**
   → 探针与**被测对象**同属一个测试树 → 「谁在用它、为什么用」一眼可见。
2. **它不是共享层的一部分**：探针**不受** `AGENTS.md` §4 的红线约束（共享层禁止事项）——
   它要读文件系统、跑子进程，**共享层不许做这些**。
3. **它不是门禁脚本**：`scripts/check.mjs` 是**仓级门禁**（跑的是产品级 / 渲染级检查），
   而这里是**单条断言**的证据（pytest 的一条用例）→ 两者**职责不同**，不该合并。
   ⚠️ 仓内先例：`scripts/check.mjs` 本身就是**裸 `node`** 导入 `.ts` 的
   （无任何实验性标志）→ 本目录**沿用同一条执行机制**，不引入第二种。

## 为什么**不用 vitest**（第四十九 / 五十轮的裁决）

- **vitest 属于 `packages/material`**：它测的是**共享层自己的单元**（跑在 `packages/` 的
  workspace 里）。把「管线产物 → 共享层解析器」的跨层探针放进去，等于让**产品端包的
  测试依赖 Python 侧产出的临时目录** → 两个包的测试生命周期被绑在一起。
- **要验的东西在 Python 侧**：断言是「**组包器**产出的包能被共享层读」→ 触发点、
  夹具、临时目录全在 pytest 里 → 用 vitest 跑就得**把产物从 Python 侧搬到 JS 侧**
  （多一道跨语言的文件搬运 = 多一个能坏的地方）。
- **依赖不越界**：`packages/material` 的依赖集合是 `{three, ajv, ajv-formats}`（`AGENTS.md` §4）；
  探针需要 `node:fs` / `node:path` / `node:module` → **放进共享层包**会让它
  变成「共享层的运行时依赖」→ 违反依赖口径。

## 为什么**不用 `--experimental-strip-types`**（第五十轮 **AW3** 整改）

node **≥ 22.18** 起**默认开启**类型剥离（仓库 `package.json` 的 `engines.node`
要求 `>=22.18`）→ 那个标志**冗余**，而且它是**实验性**的 → node 随时可能删掉它
→ 删掉后本目录的跨层用例会**因与业务无关的原因**硬失败。
→ 现在探针只依赖 `node:module` 的 `registerHooks`（**22.15 起的稳定 API**）。

⚠️ **最低 node 版本**：**22.18**（低于它需要显式加 `--experimental-strip-types`；
本仓**不再**依赖那个标志 → 低于 22.18 的 node **不支持**本目录的探针）。
