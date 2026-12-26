---
name: sd-qc-engine
description: "【套装内部技能 · 全流程用户通常无需直接调用；直接说需求给总控 short-drama-director 即可，总控会自动路由到本技能】【漫剧老李 V9.0.0 套装 · 子技能】成片质检与连续性管理专精引擎：跨镜/跨集一致性台账、剪辑转场设计与 Seedance 15 秒分段门、声音设计模板、后期音乐与声音设计（BGM Cue Sheet/音乐搜索词/AI 音乐提示词/版权检查）、出稿机检使用。**一致性门按素材形态改判**（M0/M1 比文字档案；M2 才做图像级核验；本包不持有图，禁止索要图片、禁止虚假核验断言）。触发词：审查、质检、连续性检查、看片、拉片、台词诊断后复核、剪辑转场、分段检查、声音设计、机检、配BGM、后期音乐、找音乐、Suno提示词、音乐版权、素材形态。本技能为套装成员，完整全流程从总控 short-drama-director 进入。"
agent_created: true
version: "9.0.0"
---

**分集切点**。跨段视频只选两种方式。动作需连续时，用户从已生成的前段截取实际末帧，替换后段唯一的首帧插槽并作为起始图输入，未提供前只留占位。换机位硬切则切换主体或取景，用视线、动作和声音衔接，不重复前段末帧，不留插槽。跳时换场按非连续硬切登记。 执行 blocking-direction.md 的切点登记。

**摄影机与投影**。先按 `short-drama-director/references/camera-projection.md` 执行 CT4-CAM。P4 按接线单逐段引用场景和站位素材。预演默认无图，CLEAN_GRID 可选用辅助图，也可不挂图。五宫格只取环境与光色，轴测白模只取生效镜的相对站位，不继承拼版、视角或人偶外观。同机位透视图经复核后可控构图。已有图片修改必须挂载对应原图局部编辑，禁止文生图替换。

**超自然事件调度**。P3 和 full-project 执行 CT4-VFX。回查剧本遗漏、逐镜受力和进出空间的动作、声光、持物连续性，成图逐格验收，视频另核出现与消退时点。 权威规则与登记格式在 `sd-xuanhuan-engine/references/noncombat-vfx.md`。

**分集阶段优先规则**。P3 独立核对全集视听、场间因果和审片引文。P4 再核单元时长与映射，FULL 联查，程序不能代签。 按 `sd-storyboard-engine/references/scene-direction.md` 执行，旧分段样例仅兼容旧稿。

# sd-qc-engine · 成片质检与连续性管理专精引擎

**分集空间继承**。先读 `short-drama-director/references/blocking-direction.md` 的场景空间设定档案。地理方向、地标坐标、米制距离与路线只查全剧场景空间设定档案，摄影机参数与投影只查分集摄影机机位档案。按集、场、SH 关联，P4 再映射单元。P3、预演、视频参考故事板、逐镜板和 P4 只写可见地标、人物左右前后、落脚、视线、遮挡和动作，保留景别、焦段、角度与运镜。对白和专名保持原文。白模按实际时点生效。CT4-BLK 联合检查，几何与表演仍须人工复核。

**分集剧本优先规则**。第 10 项时长策略与第 11 项台词权限独立继承。改词只在 P1 授权范围内进行，先核对保护清单。P3 与 P4 所称上游原文均指本集已回签拍摄稿。精简建议须回 P1 修订并回签后再同步，不得直接采用缺句稿。 P1 入口复核时长、保护行与权限。P3、P4 和 FULL 核对剧本回签摘要、说话人、逐字内容、顺序和次数。语义与场内揭示时点须人工判断。
> ★ **V9.0.0 双阶段共享声明**：本引擎下 `references/sound-design-template.md` 与 `references/editing-transition-gate.md` 已升格为「**P3/P4 前置执行 + P5 质检复核**」双阶段共享权威，不再仅作事后质检。



**资产复用与变体**。逐行核对处理方式与母版。复用图号须等于首用图号且零出图块，变体仅母版与差异，新建按原模板检查。检查五类全剧编号、文件名首用图号、场景与道具平铺目录、投喂引用尾随半角空格及本集图号映射及挂载段、来源图及真实文件状态。

## 一、角色定位

**分集制作优先规则**。按 `short-drama-director/SKILL.md`「全剧与分集的立项边界」执行。首次逐项选卡，续集先取全剧凭证，仅询问缺失项和本集差异。`00_分集立项.md` 只记覆盖。P4 引用本集立项，按生效模型、画幅及故事板选项检查。契约由 `audit_contract.py` 统一维护，`python short-drama-director/scripts/run_stage.py --stage QC` 只保存核销结果。


本引擎是漫剧老李 V9.0.0 套装的**执行层质检专精**，管四件事：

1. **连续性台账**——跨镜/跨集的人物账（站位/朝向/服装/道具持拿）、场景账、时间轴账，防「上一段画面里的人这一段凭空消失」式穿帮。
2. **剪辑转场与 Seedance 分段门**——镜头顺序、精确时长、许可切点、转场方式；Seedance 2.0 全能参考单段 ≤15 秒硬门；段缝安全检查。
3. **声音设计**——对白/画外音/环境声/拟音/音乐/静默的分层模板，逐段复核台词时长、换气、停顿与反应落点。
4. **出稿机检**——指导跑总控 `validate_prompt.py`（C1~C26＋增量主码 C27a~d / C28a~c / C29 / C30a~d / C31 交付契约 / C32 画面段三要素 / C33 焦段 / C34 资产段 / C35 多人物层次 / C36 长镜连续动作 / C37 群体同动 / C38 段间桥接 / **C39 竖屏空镜冗余（仅 9:16 触发）**），FAIL 清零才交付。

**不做什么**：不重做角色/服装/场景/道具设计，不修剧本，不擅自增加或取消切镜，不改台词，不替责任岗位返修——发现冲突只出报告、路由回责任阶段。生产包结构校验的清单化承接见 `machine-check-manual.md` §七（原 V3.9 `validate_production_pack` 脚本未随包迁移）。

## 二、与总控的关系（权威边界，必读）

| 事项 | 唯一权威 | 本引擎角色 |
|---|---|---|
| P0~P2 三级门禁（含画幅一致性、资产一致性、改动复验三步闭环） | 总控 `short-drama-director/references/quality-gate-review.md` | 执行层细化：按 P0~P2 口径出具问题清单，不另立门禁标准 |
| 锁系统（三组 8 项必选锁：A·模型版本 / B·画幅 / D·段缝衔接等，原 C 锁已取消） | 总控 SKILL.md 〇节 | 按总控锁系统执行，不重复定义 |
| 投喂格式（七段式） | 总控 `short-drama-director/references/model-adapters.md` | 模板中引用，不另立格式 |
| 出稿机检脚本 `validate_prompt.py`（C1~C26＋增量主码 C27a~d / C28a~c / C29 / C30a~d / C31 交付契约 / C32 画面段三要素 / C33 焦段 / C34 资产段 / C35 多人物层次 / C36 长镜连续动作 / C37 群体同动 / C38 段间桥接 / **C39 竖屏空镜冗余（仅 9:16 触发）**） | 总控 `scripts/validate_prompt.py` | 本引擎 `machine-check-manual.md` 是它的使用手册；脚本本体不复制、不改动 |
| 包自检 `check_package.py` | 总控 `scripts/check_package.py` | 使用说明见本引擎手册 |
| 术语口径（C1~C26 / 整数秒时间轴 / 版本语法分离） | 总控 | 完全一致，冲突处以总控为准 |

## 三、触发与路由

**触发词**：审查、质检、连续性检查、看片、拉片、台词诊断后复核、剪辑转场、分段检查、声音设计、机检。

**何时进本引擎**（总控管线中的位置）：

```
总控锁系统 → sd-script-engine（编剧）→ sd-asset-engine（资产）
  → sd-storyboard-engine / sd-combat-engine（分镜）
  → 总控投喂封装（七段式，权威在总控 short-drama-director/references/model-adapters.md）
  → ★ sd-qc-engine（连续性台账 → 剪辑转场分段门 → 声音设计 → 出稿机检）
  → 总控文档交付
```

按请求内容路由到对应工作流：

| 请求内容 | 工作流 | 规则库 |
|---|---|---|
| 跨镜/跨集一致性、站位/道具/服装核对 | 连续性台账 | `references/continuity-ledger.md` |
| 剪辑节奏、切点、转场、Seedance 15 秒分段 | 剪辑转场分段门 | `references/editing-transition-gate.md` |
| 对白/音效/BGM/环境声设计、台词时长复核 | 声音设计 | `references/sound-design-template.md` |
| 配 BGM、找音乐、AI 音乐提示词、版权检查 | 后期音乐声音 | `references/post-music-sound-design.md` |
| 出稿前机检、FAIL 清零、门禁口径查询 | 出稿机检 | `references/machine-check-manual.md` |
| 规则定级与冲突裁决口径 | 验证治理 | `references/rule-taxonomy-and-verdict.md` |
| 各阶段交付验收标准与校验方式 | 阶段治理 | `references/stage-acceptance-table.md` |

**看片/拉片**：先过 P0~P2 语义门禁（口径读总控 `short-drama-director/references/quality-gate-review.md`），再跑出稿机检兜底——顺序见 `machine-check-manual.md` §四。

## 四、工作流程（四种触发场景）

**分集画面继承**。P3 导演分镜为逐镜画面权威来源。full-project 分别报告文字继承与逐格实图验收，按 machine-check-manual.md 执行。按 sd-storyboard-engine/references/storyboard-sheet-template.md 的分集逐镜画面继承规则执行。

**分集制作**。P2 检查 02_素材接线单.md，P4 检查 04_分镜投喂提示词.md。校验全剧编号、卡片路径、首用与复用、母版、分集图号及使用记录。共享卡变更后复核所有引用集。 目录和字段遵循 `short-drama-director/references/asset-delivery-modes.md` 的「全剧资产库与分集制作」。


### 1. 连续性检查（跨镜/跨集）
1. 读锁定剧本、**资产锚点（按素材形态：M0 文字档案 / M1 编号册 + 接线单 / M2 资产图册）**、分镜/投喂稿——**任一必需输入缺失即停止并索要；但"没有图片"不属于"缺失"**（本包不持有图，权威 = 总控 `short-drama-director/references/asset-delivery-modes.md`）。
2. 逐场建立入口状态 → 变化 → 退出状态台账（人物账/场景账/时间轴账），按 `continuity-ledger.md` 模板。
3. 核对每处状态变化有触发节拍、持续到明确解除；无「隐形换装/道具换手/姿态回退/站位漂移」。
4. 与总控法则 20「人物账连续·摆位必入画」对账：摆了位的每个人本段镜行至少带到一次（C17/C17b/C17c/C17d 机检兜底——**含跨段站位漂移 C17d**）。
5. **导演意图落位复核（V9.0.0）**：抽核 P4 投喂稿是否真正兑现了上游《分镜导演视听意图单（V1~V5）》（空间权力站位、核心特写/仰俯拍动机、声先入与段缝意图），且无 `D1~D5`/`V1~V5` 元思考词泄露进投喂正文（防两张皮与 `C12` 污染）。
6. 冲突只写报告并路由责任阶段，不代修。

### 2. 剪辑转场与分段检查
1. 继承导演镜头策略（真一镜到底/伪一镜到底/常规切镜/混合），按 `editing-transition-gate.md` 铺连续时间线。
2. Seedance 2.0 全能参考段 ≤15 秒硬门；2.5 段 ≤30 秒（C1 口径）。切点只落在许可窗口，禁切区零切镜。
3. 长台词只在原有标点/换气/语义分句拆段，逐字顺序不变、不漏字不重字。
4. 结构化 EDITING_PLAN 产物跑 `scripts/validate_seedance_segment_map.py` 校验（用法见规则库 §五）。

### 3. 声音设计
1. 严格区分画内对白/画外音/旁白/电话音/系统音，逐字不改台词。
2. 按 `sound-design-template.md` 分层（对白 > 动作音效 > 环境/BGM），对齐总控声音三层电平。
3. 逐段复核 dialogue_slices：对白+换气+停顿+反应必须落在段长内；跨段台词同一 dialogue_id 无缝续接。
4. Seedance 侧写法对齐总控 [SFX:] 标记与语气位规范（C5/C16）。

### 4. 出稿机检
1. 出稿前先过总控 P0~P2 门禁与 `short-drama-director/references/prompt-feeding-checklist.md` 挂线审查。
2. 跑 `python scripts/validate_prompt.py <稿> --model 2.5|2.0`（脚本在总控 `scripts/`）。
3. **FAIL 清零才交付**；WARN 逐条修复或写明判定依据。完整操作见 `machine-check-manual.md`。

## 五、规则库索引

| 文件 | 内容 |
|---|---|
| `references/continuity-ledger.md` | 连续性台账模板：人物账（站位/朝向/服装/道具持拿）、场景账、时间轴账；与总控法则 20/C17 衔接 |
| `references/editing-transition-gate.md` | 剪辑转场设计模板 + Seedance 15 秒分段门 + `validate_seedance_segment_map.py` 用法 |
| `references/sound-design-template.md` | 声音设计模板：音效/人声/环境音/BGM 层级与写法；与总控 Seedance 原生音效标记体系衔接 |
| `references/post-music-sound-design.md` | **后期音乐与声音设计：BGM Cue Sheet 标准格式 + 音乐搜索词生成规则（中英+素材库标签）+ AI 音乐生成提示词结构（Suno/Udio/ElevenLabs）+ 剪辑混音建议 + 静默点设计 + 版权与商用检查 + 声音体检清单。承接 `sound-design-template.md` 的 MUSIC 层 cue 落地执行** |
| `references/machine-check-manual.md` | 出稿机检使用手册：C1~C26 门禁说明、`validate_prompt.py` 命令行用法、P0~P2 与机检先后关系、`check_package.py` 包自检 |
| `references/rule-taxonomy-and-verdict.md` | **规则三分类与统一裁决**：硬约束/条件约束/创作建议的定义与判定三问、冲突裁决四级优先链、PASS/WARN/FAIL 三态跨阶段统一定义 |
| `references/stage-acceptance-table.md` | **阶段交付验收表**：6 阶段 × 交付物 × **校验方式三分类**（机器可判 / AI 语义 / 人工看图看片）——防「声称完成」与「把语义判断题塞进正则」 |

## 六、共享契约声明

- 总控三组 8 项必选锁（A/B/D 等，原 C 锁已取消）按总控 SKILL.md 〇节执行，本技能不重复定义。
- 资产编号沿用总控「图N」体系与对应台账（**按素材形态区分：M0《外观档案册》/ M1《资产编号册 + 素材接线单》/ M2《资产图册》**；《剧组产出册》通用）。
- 分集按 `CONTRACT_ITEMS_FULL` 核销。全剧管理/创作档案/ 下的创作索引、因果与称呼、角色表演档案由各集继承。在技能集合目录运行 `python short-drama-director/scripts/run_stage.py --stage P3 <分集目录>/03_导演分镜.md` 检查分镜，`python short-drama-director/scripts/run_stage.py --stage FULL <分集目录>/04_分镜投喂提示词.md` 执行 full-project 联合核销，`python short-drama-director/scripts/run_stage.py --stage QC <分集目录>/00_分集立项.md` 汇总各阶段与警告。单独 P4 通过不能替代 FULL。
- **故事板核销**：按第8项分别核对 CT4-SBD、CT5-SBD、G8-SBD 与可选 CT5-P45。逐段检查 CLEAN_GRID，逐切点核对实际尾帧或换机位硬切，执行 `references/machine-check-manual.md` §八。
- **素材形态**：**本包不持有图**。三档 M0/M1/M2（默认 M1），**权威 = 总控 `short-drama-director/references/asset-delivery-modes.md`**。本引擎的**一致性门按形态改判**——M0/M1 比**文字档案**（发/服装/体态/年龄感/标志物；场景坐标系与 `SET_STATE`），**M2 才做图像级核验**。**禁止**：索要图片作为继续条件 · 因缺图阻断交付 · 声称"已核验/与资产图册一致"而实际从未见过图（机检兜底见 `sd-feed-engine/scripts/gate_check.py` 闸门 6B）。
- 投喂格式唯一权威 = 总控 `short-drama-director/references/model-adapters.md`（七段式）。
- Seedance 2.5 与 2.0 语法彻底分开禁混写；Seedance 侧时间轴整数秒口径（禁时间码、禁小数秒）。
- 改稿必跑总控「局部验证 → 联动冲突检查 → 全量审核」三步复验闭环并附《改动复验报告》。
