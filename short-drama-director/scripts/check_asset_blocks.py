#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_asset_blocks.py — 资产提示词结构自检（P2 出稿门禁）

背景（2026-10-19 实战回写）：
  实际交付中反复出现四类硬伤，全部是**结构性**的、机器可判的，却被人工目检漏掉：
    ① 跨条引用（"同规格""见母版""同图2""降级条款同图2"）——单条复制出去就是残缺指令；
    ② 角色同时写"立绘/全身完整入画"+"四格"——模型做加法，出成 5 格（正面被画两次）；
    ③ 九宫格缺模板字段（【场景定位】【九宫格内容分配】【参考场景锁定模式】）——
       出图后无法判断哪格是哪个机位，也约束不住建筑漂移；
    ④ 道具四格字段名不统一（"正面/45°侧视/顶部俯视" vs "正面视图/45°侧视图/顶部俯视图"），
       缺"道具设定图"标识 → 模型不知道该出设定板还是单张图。
  本脚本把这些做成可机械判定的门禁，**资产段写完必须跑一次，FAIL 清零再进分镜**。

用法：
  python scripts/check_asset_blocks.py <含资产提示词的 md>
      [--min-blocks 3] [--json]

判定单元：以 `#### 图N · 名称（类型）`（# 数不限，图N 开头）为块起点，到下一个同级或更高级标题为止。

规则码：
  A1 块内出现跨条引用（不自包含）              ERROR
  A2 块内未写明 16:9 整板比例                  ERROR
  A3 九宫格缺字段 / 缺 9 格声明 / 缺标注降级    ERROR
  A4 角色缺"全图共 4 格"/"五官 10 项锁定"/声纹/负向词   ERROR
  A5 角色块出现旧称"主图"（易出 5 格）          ERROR
  A6 道具缺四格字段名 / 缺"道具设定图" / 未禁手持  ERROR
  A7 块类型无法判定                          WARN
  A8 整份资产块数少于 --min-blocks            WARN

退出码：0 = 全 PASS（允许 WARN）· 1 = 有 ERROR · 2 = 用法/读取错误
"""

import json
import os
import re
import sys

BLOCK_RE = re.compile(r"^#{1,6}\s*(?:\*{0,2}\s*图\s*(\d+)\s*\*{0,2}\s*[·:：\-—]?\s*(.*)|([^\n]*?[（(]\s*图\s*(\d+)\s*[)）][^\n]*))$", re.M)
HEAD_RE = re.compile(r"^(#{1,6})\s", re.M)

# 跨条引用：单条提示词复制出去即断
CROSS_REF_PATTERNS = [
    (r"同上", "同上"),
    (r"同规格", "同规格"),
    (r"见母版", "见母版"),
    (r"同图\s*\d", "同图N"),
    (r"见第[一二三四五六七八九十0-9]+部分", "见第X部分"),
    (r"参见[^，。；\n]{0,12}", "参见…"),
    (r"按上述", "按上述"),
    (r"同前", "同前"),
    (r"沿用上文", "沿用上文"),
    (r"降级条款同", "降级条款同X"),
]

SCENE_GRID_FIELDS = ["【场景定位】", "【五宫格内容分配】", "【参考场景锁定模式】"]
SCENE_GRID_FIELDS_LEGACY = ["【场景定位】", "【九宫格内容分配】", "【参考场景锁定模式】"]
PROP_FIELDS = ["正面视图", "45° 侧视图", "顶部俯视图", "关键细节特写"]
PROP_FIELDS_ALT = ["正面视图", "45°侧视图", "顶部俯视图", "关键细节特写"]


def split_blocks(text):
    """按 `图N` 标题切块，返回 [(图号, 标题, 正文)]。

    块的右边界 = **下一个同级或更高级标题**，不是「下一个图N」。
    否则最后一个资产块会一路吞到文末（把分镜段、说明段全算进资产块，
    既漏判该块自身，又会把别处的「同上」误报成资产块的跨条引用）。
    """
    lines = text.split("\n")
    offsets, cursor = [], 0
    for line in lines:
        offsets.append(cursor)
        cursor += len(line) + 1

    heading_levels = []
    for line in lines:
        match = re.match(r"^(#{1,6})\s", line)
        heading_levels.append(len(match.group(1)) if match else 0)

    blocks = []
    for index, line in enumerate(lines):
        match = BLOCK_RE.match(line)
        if not match:
            continue
        level = heading_levels[index]
        end = len(text)
        for later in range(index + 1, len(lines)):
            if heading_levels[later] and heading_levels[later] <= level:
                end = offsets[later]
                break
        body = text[offsets[index]:end]
        blocks.append((match.group(1) or match.group(4), (match.group(2) if match.group(1) is not None else match.group(3)).strip(), body))
    return blocks


def check_asset_routes(text, blocks):
    """A10：清单决定是否出词，原有无处理列的文档仍走原检查。"""
    errors, rows, variants, reused = [], {}, set(), set()
    codes = set()
    if not re.search(r"\|\s*处理\s*\|\s*母版\s*\|", text):
        if "【变体母版】" in text or re.search(r"^\|图\d+\|@.*\|🔄沿用已有\|", text, re.M):
            errors.append("A10 复用或变体缺清单处理、母版列")
        return errors, set(), variants, reused
    for line in text.splitlines():
        fields = [v.strip() for v in line.strip().strip("|").split("|")]
        if not re.fullmatch(r"图\d+", fields[0]) or len(fields) < 2 or not fields[1].startswith("@"):
            continue
        n = int(fields[0][1:])
        code = re.fullmatch(r"@(chr|scn|prp|pos|stb|brg)-(\d{3,})", fields[1])
        if not code or fields[1] in codes or n in rows or len(fields) < 6:
            errors.append(f"A10 图{n} 清单编号重复或编码错误")
            continue
        codes.add(fields[1])
        kind = "白模" if "白模" in fields[3] else code[1]
        mode, src = fields[-2:]
        rows[n] = kind, mode, src
        if mode not in ("新建", "复用", "变体") or (mode == "复用") != ("沿用已有" in line):
            errors.append(f"A10 图{n} 处理方式与状态不符")
        if mode == "变体" and kind not in ("scn", "chr", "prp"):
            errors.append(f"A10 图{n} 站位图和故事板仍须按各自模板检查")
        if mode == "复用":
            reused.add(n)
        if mode == "变体":
            variants.add(n)
    if not rows:
        errors.append("A10 清单无有效资产")
    by_id = {}
    for num, title, body in blocks:
        n = int(num)
        if n in by_id or n not in rows:
            errors.append(f"A10 图{n} 提示词重复或未登记")
        by_id[n] = body
    for n, (kind, mode, src) in rows.items():
        tag = f"A10 图{n}"
        body = by_id.get(n, "")
        if mode == "新建":
            if src != "—" or not body or "【变体母版】" in body:
                errors.append(tag + " 新建须有独立完整提示词且母版填—")
            continue
        if not re.fullmatch(r"(?:本集|第0*[1-9]\d*集)图[1-9]\d*", src):
            errors.append(tag + " 须填写明确来源集和图号")
        elif src.startswith("本集"):
            parent = int(src.split("图")[1])
            if parent >= n or parent not in rows or rows[parent][0] != kind:
                errors.append(tag + " 本集母版须为已登记的前序同类资产")
        if mode == "复用" and body:
            errors.append(tag + " 复用不得另列出图块")
        if mode == "变体":
            lines = [v.strip() for v in body.splitlines()[1:] if v.strip() and not v.strip().startswith(chr(96)*3)]
            if (len(lines) != 2 or lines[0] != "【变体母版】" + src
                    or not re.fullmatch(r"【差异】\S.*", lines[1])
                    or re.search(r"同上|无变化|完全一致|五官\s*10\s*项|Voice Description|【道具设定图】|【五宫格内容分配】", lines[1])):
                errors.append(tag + " 变体须仅列匹配母版和具体差异")
    inherited = {kind for kind, mode, _ in rows.values() if mode != "新建"}
    inherited -= {kind for kind, mode, _ in rows.values() if mode == "新建"}
    return errors, inherited, variants, reused


def classify(title, body):
    """按标题关键词 + 必备字段判定块类型。

    判定顺序有讲究：**道具必须先判**——道具也是四格版式，正文里同样写「全图共 4 格」，
    若先判角色会把全部道具块误当角色，报出一串「缺五官/缺声纹」的假 FAIL。
    """
    if "【无文字故事板】" in body or "【跨段动作衔接故事板】" in body:
        return "跨段动作衔接故事板" if "【跨段动作衔接故事板】" in body else "无文字故事板"
    if any(k in title for k in ("场景母版", "正常单场景", "单场景母版", "单场景图")):
        return "场景母版"
    if "道具设定图" in body or "道具设定" in body or "道具" in title:
        return "道具"
    if "五宫格" in title or re.search(r"全图共\s*5\s*格", body):
        return "五宫格"
    if "白模轴测" in title or "轴测站位" in title or "白模轴测" in body or "轴测空间站位" in body:
        return "白模轴测站位图"
    if "九宫格" in title or re.search(r"全图共\s*9\s*格", body):
        return "九宫格"
    if ("八格拼版" in body or "八格拼版" in title or re.search(r"全图共\s*4\s*格", body) or "立绘" in body
            or "五官" in body or "声纹" in body
            or re.search(r"[SABC]\s*级|男主|女主|主角|反派", title)):
        return "角色"
    if re.search(r"四格|4\s*格", body) and re.search(r"视图|材质|尺寸参照|设定", body):
        return "道具"
    if "融合图" in title or "等轴测彩棋" in body or "彩棋单图" in body or "实景45°等轴测" in body:
        return "场景融合图"
    if (any(k in title for k in ("母版", "单场景", "正常场景", "场景"))
            or any(k in body for k in ("无人空镜", "单场景图", "正常单场景", "完整实拍空镜", "无人实拍", "场景母版"))):
        return "场景母版"
    return "未知"


def check_block(number, title, body, kind):
    errors, warns = [], []
    tag = f"图{number}"

    # A1 自包含
    for pattern, label in CROSS_REF_PATTERNS:
        if re.search(pattern, body):
            errors.append(f"A1 {tag} 出现跨条引用「{label}」——单条复制出去即断，必须把内容逐条写死")

    # A2 画幅：常规资产板固定 16:9；可选角色八格拼版允许 3:2 横版
    _is_char_8grid = (kind == "角色" and ("八格拼版" in body or "八格拼版" in title))
    if _is_char_8grid:
        if not re.search(r"3\s*[:：]\s*2", body):
            errors.append(f"A2 {tag} 角色八格拼版未写明「3:2」横版比例")
    elif kind == "场景母版":
        if not re.search(r"(?:16|21)\s*[:：]\s*9", body):
            errors.append(f"A2 {tag} 场景母版未写明「16:9」或「21:9」比例（室内横屏大空间优先 21:9；室外大场景/竖屏一律用 16:9）")
        if re.search(r"21\s*[:：]\s*9", body) and re.search(r"室外|户外|悬崖|广场|战场|山谷|山道|街道|天际|云海|荒漠|森林", title + body):
            errors.append(f"A2-OUTDOOR-219 {tag} 室外大场景母版禁用 21:9（切大远景时顶部缺失易刷出马赛克穿帮）——请改回 16:9；21:9 仅限室内空间")
        if not re.search(r"无人物|无人|空镜|no\s+people|no\s+characters", body, re.I):
            errors.append(f"A5 {tag} 场景母版缺「严格无人物/无人空镜」声明——易刷出路人或假人污染空间母版")
        _scn_pos = re.split(r"negative\s+prompt|负向|强制禁止|完全无人|严格无人物", body, maxsplit=1, flags=re.I)[0]
        if re.search(r"主角站在|人物站在|人影站在|手持|背对镜头", _scn_pos):
            errors.append(f"A5 {tag} 场景母版正向正文混入人物站位/动作词——无人物母版严禁出现角色描写")
    elif not re.search(r"16\s*[:：]\s*9", body):
        errors.append(f"A2 {tag} 未写明「16:9」整板比例（资产板固定 16:9，不随成片画幅变）")

    if kind == "白模轴测站位图":
        if not re.search(r"@[^\s]+母版|参考图\s*@|基于参考图|场景母版", body):
            errors.append(f"A8 {tag} 白模轴测站位图未预留「@场景母版」参考底图位——必须先出场景母版再垫图生成，防两图空间打架")

    if kind == "五宫格":
        for field in SCENE_GRID_FIELDS:
            if not re.search(re.escape(field[:-1]) + r"[^】]*】", body):
                errors.append(f"A3 {tag} 五宫格缺模板字段 {field}（八字段硬性，缺一即不合规）")
        if not re.search(r"全图共\s*5\s*格", body):
            errors.append(f"A3 {tag} 五宫格未显式声明「全图共 5 格」")
        if "仅允许摄影机移动" not in body and "允许按子区域切换机位" not in body and "关" not in body:
            errors.append(f"A3 {tag} 五宫格缺【参考场景锁定模式】正文（关 / 仅允许摄影机移动 / 允许按子区域切换机位）")
        labels = re.findall(r"【画面标注要求】[：:]?([^\n【]*)", body)
        rule = labels[0] if len(labels) == 1 else ""
        cells, _, legend = rule.partition("对照栏")
        pairs = re.compile(r"(\d+)\s*([\u4e00-\u9fff]+)")
        grid = pairs.findall(cells)
        if (not grid or grid[0] != ("1", "全景") or [n for n, _ in grid] != list("12345")
                or len({name for _, name in grid}) != 5 or pairs.findall(legend) != grid
                or re.search(r"降级|异常|改为|仅留|仅用|失败|乱码|1\s*[~～-]\s*5", rule)):
            errors.append(f"A3 {tag} 五宫格须从「1 全景」起逐格写序号和中文，底部对照栏同序同名，不写备选标注")
        if not re.search(r"同室|同一间|同一物理|EXACT SAME|交叉可定位|跨格地标互证|物理常量", body, re.I):
            errors.append(f"A3 {tag} 五宫格缺「五格同室物理常量硬锁 / 跨格地标互证」（易导致右侧 4 格与左侧主图结构、地砖或光影不一致）")
        # 拦截在正向描写中写“去天花板/切面鸟瞰”（负向约束里的“严禁去天花板/禁止切面”豁免）
        pos_body = re.split(r"【(?:画面纯净要求|负向约束|强制禁止项)", body)[0]
        if re.search(r"(?<!严禁)(?<!禁止)(?:去天花板|切面鸟瞰|齐腰剖面)", pos_body):
            errors.append(f"A3 {tag} 五宫格正向描写含「去天花板/切面鸟瞰/齐腰剖面」——会破坏左侧主图与右侧四格同室一致性，请改为「室内无剖面实拍高角全景」")

    if kind == "九宫格":
        for field in SCENE_GRID_FIELDS_LEGACY:
            # 字段名允许带后缀（如「【参考场景锁定模式 · 模式A 档 · 仅允许摄影机移动】」）
            if not re.search(re.escape(field[:-1]) + r"[^】]*】", body):
                errors.append(f"A3 {tag} 九宫格缺模板字段 {field}（八字段硬性，缺一即不合规）")
        if not re.search(r"全图共\s*9\s*格", body):
            errors.append(f"A3 {tag} 九宫格未显式声明「全图共 9 格」")
        if "仅允许摄影机移动" not in body and "允许按子区域切换机位" not in body:
            errors.append(f"A3 {tag} 九宫格缺【参考场景锁定模式】正文（模式A档或模式B档原文）")
        if not re.search(r"1\s*[~～-]\s*9", body) or "对照表" not in body:
            errors.append(f"A3 {tag} 九宫格缺标注降级条款（中文崩字 → 格内编号 1~9 + 图外对照表）")

    if kind == "角色":
        if _is_char_8grid:
            if "面部标记" not in body:
                errors.append(f"A4 {tag} 角色八格拼版缺必填唯一「面部标记」")
            if "声线锚定" not in body and "Voice Description" not in body:
                errors.append(f"A4 {tag} 角色八格拼版缺「声线锚定」")
        else:
            if not re.search(r"全图共\s*4\s*格", body):
                errors.append(f"A4 {tag} 角色未声明「全图共 4 格」——模型会做加法出成 5 格")
            if "五官 10 项锁定" not in body and "五官10项锁定" not in body:
                errors.append(f"A4 {tag} 角色缺「五官 10 项锁定」（模板字段名，勿改写）")
            if "声纹" not in body and "波形" not in body:
                errors.append(f"A4 {tag} 角色缺图底声纹锚（图底波形，非文字）")
            if "Voice Description" not in body and "音色速览" not in body:
                errors.append(f"A4 {tag} 角色缺「≤8 词音色速览标签」")
            if not re.search(r"fifth panel|extra panel|第\s*5\s*格", body, re.I):
                errors.append(f"A4 {tag} 角色负向词缺 fifth panel / extra panel（防第 5 格）")
            if not re.search(r"different face|second face|second recognizable face|第二张脸", body, re.I):
                errors.append(f"A4 {tag} 角色负向词缺「防第二张脸」（different face / second face）")
            _pos_body = re.split(r"negative\s+prompt|反漂移清单|禁2", body, maxsplit=1, flags=re.I)[0]
            if re.search(r"2\s*[×xX*]\s*2|左上.*右上.*左下.*右下", _pos_body) and not re.search(r"八格|8格|3:2", title + _pos_body):
                errors.append(f"A4-LAYOUT {tag} 16:9 角色四格纯图板必须为「横向并排（1×4）」，严禁写成 2×2 田字格压扁全身立绘")

    if kind == "道具":
        if "道具设定图" not in body:
            errors.append(f"A6 {tag} 道具缺「道具设定图」标识（模板标题字段）")
        missing = [f for f in PROP_FIELDS if f not in body and f.replace(" ", "") not in body.replace(" ", "")]
        is_single_prop = any(k in body for k in ("单体静物", "单张", "唯一一件", "唯一一柄", "单一物体"))
        if missing and not is_single_prop:
            errors.append(f"A6 {tag} 道具四格字段名不全，缺：{'、'.join(missing)}（须用模板原名）")
        if not re.search(r"禁止手持|不得手持|不出现手", body):
            errors.append(f"A6 {tag} 道具未禁手持（道具图必须无人、无手）")
        _prp_pos = re.split(r"negative\s+prompt|负向|强制禁止", body, maxsplit=1, flags=re.I)[0]
        if re.search(r"双道具|道具合板|两件兵器|两件道具|合图展示|上下分列两件", title + _prp_pos):
            errors.append(f"A6-ONE-PROP {tag} 道具违反「一物一图」铁律（检出双道具/合板）——请拆分为独立单张道具设定图，防视频兵器互串")

    if kind in ("无文字故事板", "跨段动作衔接故事板"):
        count = re.search(r"全图共\s*(\d+)\s*格", body)
        cells = re.findall(r"^第(\d+)格：\S", body, re.M)
        if not cells or not count or list(map(int, cells)) != list(range(1, int(count[1]) + 1)):
            errors.append(f"A9 {tag} 故事板格数与逐格说明不符")
        if kind == "跨段动作衔接故事板" and (len(cells) != 3 or
                re.findall(r"^第\d+格：(末态|起势|发展)", body, re.M) != ["末态", "起势", "发展"]):
            errors.append(f"A9 {tag} 跨段动作衔接板须包含末态、起势和发展三格")
        if "纯黑白线稿" not in body or "无文字" not in body:
            errors.append(f"A9 {tag} 故事板缺纯黑白线稿或无文字约束")
    if kind == "未知":
        message = (f"A7 {tag} 块类型无法判定——正文含分格表述，但缺少模板标识字段"
                   "（场景写「母版/全图共 9 格」、角色写「全图共 4 格」、道具写「道具设定图」）")
        if re.search(r"四格|五宫格|九宫格|\d\s*×\s*\d|全图共\s*\d+\s*格", body):
            errors.append(message)
        else:
            warns.append(message)

    return errors, warns


def self_test():
    """内置正反例（★P9 补：本脚本此前是全包唯一没有 --self-test 的门禁脚本，
    按惯例跑 `--self-test` 会掉进「无文件名 → 打印说明」分支，看起来像"不支持"，
    实际是**根本没实现**——自检三件套在这里少了一件，包级自检也发现不了。）"""
    ok = True

    # 1) classify 四类判定顺序（道具必须先于角色，否则四格道具被当角色要五官/声纹）
    cases = [
        ("图1 · 道具·旧怀表（道具设定图）", "全图共 4 格，①正面视图…禁止手持展示", "道具"),
        ("图2 · 场景·堂屋（场景母版）", "16:9 无人场景母版…", "场景母版"),
        ("图3 · 林风（角色四格立绘）", "全图共 4 格，①面部特写…五官…声纹…", "角色"),
        ("图4 · 堂屋九宫格", "全图共 9 格，九宫格摄影机矩阵…", "九宫格"),
    ]
    for title, body, want in cases:
        got = classify(title, body)
        if got != want:
            print(f"FAIL self-test: classify「{title[:20]}」应判 {want}，实判 {got}")
            ok = False

    # 2) 跨条引用必须被抓（单条复制出去就是残缺指令）
    _e, _w = check_block(1, "图1 · 林风（角色四格立绘）",
                         "全图共 4 格，同规格见图2，①面部特写…五官…声纹…", "角色")
    if not any("跨条引用" in x or "同图" in x or "见母版" in x for x in _e):
        print("FAIL self-test: 跨条引用「同规格见图2」应报错", _e)
        ok = False

    # 3) 角色同时写「立绘/全身完整入画」+「四格」→ 模型做加法出 5 格，必须拦
    _e2, _w2 = check_block(2, "图2 · 陈枭（角色四格立绘）",
                           "全图共 4 格，全身完整入画，①面部特写…五官…声纹…", "角色")
    if not _e2:
        print("FAIL self-test: 「四格 + 全身完整入画」应报错（会出成 5 格）")
        ok = False

    # 4) 九宫格缺三字段 → 必须报
    _e3, _w3 = check_block(4, "图4 · 堂屋九宫格", "全图共 9 格，随便画九张", "九宫格")
    if not _e3:
        print("FAIL self-test: 九宫格缺【场景定位】等字段应报错")
        ok = False

    _e_g5_bad, _ = check_block(
        5, "图5 · 议事大殿五宫格",
        "16:9 全图共 5 格 【场景定位】室内 【五宫格内容分配】模式A 【参考场景锁定模式】关 格1 去天花板遮挡 【画面标注要求】格内仅用数字，底部对照栏仅列数字",
        "五宫格",
    )
    if not any("同室" in e for e in _e_g5_bad) or not any("去天花板" in e for e in _e_g5_bad):
        print("FAIL self-test: 五宫格缺同室锁或含去天花板应双双报错", _e_g5_bad)
        ok = False
    _e_g5_ok, _ = check_block(
        6, "图6 · 议事大殿五宫格",
        "16:9 全图共 5 格 【场景定位】室内 【五格同室物理常量硬锁】EXACT SAME 同一间物理房间 【五宫格内容分配】模式A 【参考场景锁定模式】关 【画面标注要求】左侧主图左上角标「1 全景」，右列四格左上角从上到下依次标「2 北」「3 南」「4 东」「5 西」。五格下方独立对照栏从左到右逐字写「1 全景　2 北　3 南　4 东　5 西」。序号和中文同时清晰可读，字号一致，不遮挡地标。【负向约束】严禁去天花板",
        "五宫格",
    )
    if not any("序号和中文" in e for e in _e_g5_bad):
        print("FAIL self-test: 五宫格数字降级应报错")
        ok = False
    if _e_g5_ok:
        print("FAIL self-test: 合规五宫格不应误报", _e_g5_ok)
        ok = False

    header = "|图号|编码|名称|视图|状态|处理|母版|\n"
    row = "|图1|@prp-017|器物|静物|🔄沿用已有|复用|第01集图3|\n"
    variant = row.replace("🔄沿用已有|复用", "⏳待生成|变体")
    block = "### 图1 · 器物\n【变体母版】第01集图3\n【差异】盖子打开。\n"
    for sample, bad in [(row, False), (row + block, True), (variant + block, False),
                        (variant, True), (row.replace("第01集图3", "本集图1"), True),
                        (variant + block.replace("图3", "图4"), True), (variant + block + "追加完整模板", True)]:
        if bool(check_asset_routes(header + sample, split_blocks(sample))[0]) != bad:
            print("FAIL self-test: A10", sample)
            ok = False
    print("[+] check_asset_blocks self-test", "PASSED" if ok else "FAILED")
    return 0 if ok else 1


def main():
    argv = sys.argv[1:]
    if "--self-test" in argv:
        sys.exit(self_test())
    files = [a for a in argv if not a.startswith("-")]
    if not files:
        print(__doc__)
        sys.exit(2)
    path = files[0]
    if not os.path.exists(path):
        print(f"[-] 文件不存在：{path}")
        sys.exit(2)
    min_blocks = 3
    if "--min-blocks" in argv:
        try:
            min_blocks = int(argv[argv.index("--min-blocks") + 1])
        except (IndexError, ValueError):
            print("[-] --min-blocks 需要整数")
            sys.exit(2)
    try:
        with open(path, encoding="utf-8-sig") as handle:
            text = handle.read()
        if "[分集接线单](" in text or str(path).endswith(("02_素材接线单.md", "04_分镜投喂提示词.md")):
            try:
                from episode_assets import resolve_episode
                text = resolve_episode(path, text)
            except (ValueError, OSError) as error:
                print(f"[-] {error}")
                sys.exit(1)
    except (OSError, UnicodeDecodeError) as exc:
        print(f"[-] 读取失败：{exc}")
        sys.exit(2)

    blocks = split_blocks(text)
    route_errors, _, variants, reused = check_asset_routes(text, blocks)
    if not blocks and not reused:
        # ★P2：零资产块是**硬失败**，不是提示。旧文案只有一行「[!] 未识别到…」，
        #   读起来像"没东西可查"而不是"该有的东西没有"，实测被当成通过放行过。
        print("[-] FAIL: A0 零资产块——本稿一个「图N」资产提示词都没有。")
        print("    若这本来只该是投喂稿，请确认资产是否已另册交付，并在主稿写明「资产另册：{文件名}」；")
        print("    若资产根本没写，先回 P2 补齐（角色四格立绘 / 场景母版+九宫格 / 道具四格板），再进 P3。")
        print("    块标题形如 `## 图1 · 场景名（场景母版）`，1~6 级标题均可。")
        sys.exit(1)

    errors, warns, stats = route_errors, [], {}
    print(f"[i] 识别到 {len(blocks)} 个资产块（{os.path.basename(path)}）")
    for number, title, body in blocks:
        if int(number) in variants:
            stats["变体"] = stats.get("变体", 0) + 1
            continue
        kind = classify(title, body)
        stats[kind] = stats.get(kind, 0) + 1
        block_errors, block_warns = check_block(number, title, body, kind)
        errors.extend(block_errors)
        warns.extend(block_warns)
        state = "FAIL" if block_errors else "PASS"
        print(f"[{'x' if block_errors else '+'}] 图{number:<3} {kind:<5} {state}  {title[:40]}")

    if reused:
        print(f"[i] 直接复用 {len(reused)} 项，不计入出图块")
    if blocks and len(blocks) + len(reused) < min_blocks:
        warns.append(f"A8 资产块仅 {len(blocks)} 个，少于预期 {min_blocks} 个——若本册是单场景/单角色分册可忽略；若是全集资产册，核对是否有漏出的资产")

    # A9-BW-STORYBOARD：扫描纯黑白线稿故事板，防正向混入色彩词导致出成彩色图
    for _sb_i, _sb_m in enumerate(re.finditer(r"```[^\n]*\n(.*?)```", text, flags=re.S), 1):
        _sb_txt = _sb_m.group(1)
        if re.search(r"纯黑白线稿|黑白铅笔素描|CLEAN_GRID", _sb_txt):
            _sb_pos = re.split(r"negative\s+prompt|负向|零色彩|无色彩", _sb_txt, maxsplit=1, flags=re.I)[0]
            _color_hits = re.findall(r"暖金光|冷青色|血朱红|霓虹红|彩绘|彩色渲染|全彩", _sb_pos)
            if _color_hits:
                errors.append(f"A9-BW 故事板块#{_sb_i} 纯黑白线稿正向混入色彩渲染词（{'、'.join(sorted(set(_color_hits)))}）——纯黑白线稿严禁写色彩词")

    print("[i] 分类统计：" + " · ".join(f"{k}{v}" for k, v in sorted(stats.items())))
    for warning in warns:
        print("[!] WARN: " + warning)
    for error in errors:
        print("[-] FAIL: " + error)
    if "--json" in argv:
        print(json.dumps({"blocks": len(blocks), "stats": stats,
                          "errors": errors, "warnings": warns}, ensure_ascii=False, indent=2))
    print(f"[+] PASSED 资产块 {len(blocks)} · FAIL {len(errors)} · WARN {len(warns)}"
          if not errors else f"[-] {len(errors)} error(s)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
