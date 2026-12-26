#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
audit_contract.py — 漫剧老李 Short-Drama Director Suite 全流程交付契约与权威源核销器 (V7.5.0-SLIM · 沿革见 CHANGELOG)

分集目录使用 CONTRACT_ITEMS_FULL 声明检查范围、依据和处理函数。
  --init --delivery full-project  查看完整契约
  03_导演分镜.md --delivery p3  检查导演稿及生产板，已有 P4 时逐镜比对
  04_分镜投喂提示词.md --delivery full-project  联合读取全剧与本集证据
  --self-test  校验契约和兼容模式
单文件历史稿保留 --mode auto|full|board-lite 的结构检查。
"""

import argparse
import os
import re
import sys
from pathlib import Path
from typing import NamedTuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(SCRIPT_DIR)
SUITE_DIR = os.path.dirname(BASE_DIR)

# 24 张影调卡的旧稿识别词（与 style-bible/director-param-library.md & style-prefix-blocks.md 同源）
CANONICAL_DIRECTOR_CARDS = {
    "01": {"name": "清俊古风国漫3D", "keywords": ('清俊', '天青', '月白', '次表面散射', '3D半写实', '轻烟')},
    "02": {"name": "东方奇幻仙侠国漫3D", "keywords": ('奇幻', '青绿', '赤金', '云海', '体积光', 'PBR')},
    "03": {"name": "暗黑诡修国漫3D", "keywords": ('暗黑', '玄黑', '冷钢青', '战损', '灰烬', '高反差')},
    "04": {"name": "国潮赛博机甲国漫3D", "keywords": ('赛博', '机甲', '硬表面', '冷钢灰', '霓虹', '电弧')},
    "05": {"name": "日系清新治愈2D", "keywords": ('日系', '赛璐璐', '晴空蓝', '细线稿', '暖阳', '光晕')},
    "06": {"name": "唯美古风2.5D半厚涂", "keywords": ('2.5D', '半厚涂', '浅暖白', '冷灰暗部', '窗纱', '浮尘')},
    "07": {"name": "暗黑热血硬派2D", "keywords": ('硬派', '墨线', '重阴影', '猩红', '手绘', '气浪')},
    "08": {"name": "东方水墨青绿写意", "keywords": ('水墨', '宣纸', '飞白', '松烟墨', '石青', '朱砂')},
    "09": {"name": "冷峻暗黑武侠实拍", "keywords": ('武侠', '青灰', '玄黑', '火把暖橙', '冷雨', '钢刀')},
    "10": {"name": "厚重权谋古装实拍", "keywords": ('权谋', '绛红', '暗金', '烛火', '织锦', '沉香')},
    "11": {"name": "清雅宋明古偶实拍", "keywords": ('清雅', '藕荷', '月白', '天青', '纱幔', '自然天光')},
    "12": {"name": "80/90年代怀旧实拍", "keywords": ('年代', '暖黄', '复古胶片', '搪瓷', '炊烟', '质朴')},
    "13": {"name": "都市轻喜明快实拍", "keywords": ('明快', '通透', '暖白', '莫兰迪', '低反差', '现代都市')},
    "14": {"name": "韩系唯美都市豪门实拍", "keywords": ('韩系', '奶油光', '香槟暖金', '高级灰', '散景', '落地窗')},
    "15": {"name": "港风复古暖黄霓虹实拍", "keywords": ('港风', '胶片颗粒', '钨丝暖黄', '霓虹青绿', '光晕', '潮湿反光')},
    "16": {"name": "现实主义市井烟火实拍", "keywords": ('市井', '烟火', '纪实', '实用光', '生活纹理', '自然原色')},
    "17": {"name": "现代冷青刑侦悬疑实拍", "keywords": ('刑侦', '悬疑', '冷青', '钢灰', '单源实用光', '硬阴影')},
    "18": {"name": "低照度规则怪谈实拍", "keywords": ('规则怪谈', '低照度', '惨绿', '应急红光', '霉斑', '压抑')},
    "19": {"name": "硬核冷调科幻废土实拍", "keywords": ('科幻', '废土', '冷青', '沙尘锈橙', '工业磨损', '体积光')},
    "20": {"name": "赛博朋克雨夜霓虹实拍", "keywords": ('赛博朋克', '雨夜', '霓虹', '蓝紫青红', '镜面反光', '蒸汽')},
    "21": {"name": "3D盲盒潮玩手办", "keywords": ('盲盒', '潮玩', '哑光PVC', '马卡龙', '棚拍柔光', 'Q版')},
    "22": {"name": "温暖3D动画电影", "keywords": ('3D动画', '黄金时刻', '毛绒纤维', '次表面散射', '童话', '温暖')},
    "23": {"name": "定格粘土毛毡微缩", "keywords": ('定格', '粘土', '毛毡', '微缩', '手工指纹', '复古手工艺')},
    "24": {"name": "美漫波普强对比", "keywords": ('美漫', '波普', '半调网点', '高饱和撞色', '硬阴影', '轮廓光')},
}


class Contract(NamedTuple):
    code: str
    title: str
    authority: str
    requirement: str
    scopes: tuple
    check: object


FULL = ("full-project",)
DRAW = FULL + ("p3",)
BUNDLE = FULL + ("agent-bundle",)
FEED = BUNDLE + ("feed-only",)
ALL = FEED + ("p3",)


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _source(root, rel):
    path = root / rel
    _require(not Path(rel).is_absolute() and path.resolve() == path and path.is_relative_to(root) and ".." not in Path(rel).parts,
             f"引用越界 {rel}")
    _require(path.is_file(), f"文件缺失 {rel}")
    data = path.read_text(encoding="utf-8-sig")
    _require(data.strip(), f"空文件 {rel}")
    return data


def _table(text, start, columns):
    rows = []
    for line in text.splitlines():
        if re.match(r"^\|\s*" + start, line):
            row = [v.strip() for v in line.strip("|").split("|")]
            _require(len(row) == columns and all(v and v not in ("待填", "…", "—") for v in row),
                     "表格列缺失 " + line[:36])
            rows.append(row)
    return rows


def _segments(text):
    rows = list(re.finditer(r"^## 段(\d+)\s+(.+?) · ([\d.]+)[–-]([\d.]+)秒\s*$", text, re.M))
    _require(rows, "导演稿缺分段标题与起止秒")
    result = []
    end = 0
    for n, m in enumerate(rows, 1):
        _require(int(m[1]) == n and float(m[3]) == end and float(m[4]) > end,
                 f"导演段{n} 编号或时钟不连续")
        body = text[m.end():rows[n].start() if n < len(rows) else len(text)]
        result.append((float(m[4]) - end, body.split("\n## ")[0]))
        end = float(m[4])
    return result


def _p0(c):
    return f"生效版本 {c.cfg['version']}，已核对 {len(c.cfg['rows'])} 项原始凭证"


def _emotion(c):
    if getattr(c, "shots", None):
        return f"{len(set(s['sc'] for s in c.shots))} 场，逐场核对戏剧任务、节拍和调度"
    rows = _table(c.director, r"节拍\s*\d+", 6)
    _require([r[0] for r in rows] == [f"节拍{i}" for i in range(1, len(c.segments)+1)]
             and all(re.fullmatch(r"E(?:0[1-9]|1[0-5])", r[3]) for r in rows),
             "情绪锚点表须逐段登记节拍、情绪、触发动作、情境、机位与雷区处理")
    _require(all(k in c.director for k in ("80%", "15%", "5%", "A类", "B类")), "缺主辅机位与构图边界")
    return f"{len(rows)} 段情绪与机位选择"


def _world(c):
    # Only these two sibling trees may supply source materials.
    book = _source(c.root, "全剧管理/创作档案/创作索引.md")
    for key in ("世界依据", "人物依据"):
        links = re.findall(r"^" + key + r"：\[[^\]]+\]\(([^)]+)\)$", book, re.M)
        _require(len(links) == 1, f"缺失或重复的{key}链接")
        rel = links[0]
        if rel.startswith("../../../剧本材料/"):
            source = _source(c.root.parent, rel[len("../../../"):])
        else:
            source = _source(c.root, Path("全剧管理/创作档案") / rel)
        _require(len(source.strip()) >= 20, f"{key}无有效正文")
    _require(all(re.search(r"^"+k+r"：\S+", book, re.M) for k in ("时代与地域", "必现", "禁用")),
             "创作索引缺年代地域或美术边界")
    _require(c.script.strip(), "本集缺剧本")
    return "世界与人物原始材料可读，本集剧本及时代边界在位"


def _relation(c):
    book = _source(c.root, "全剧管理/创作档案/因果与称呼.md")
    rows = _table(book, re.escape(c.ep) + r"\s*\|", 7)
    _require(rows, "缺本集关系前后态、因果与称呼边界")
    for row in rows:
        _require(row[2] != row[4] and row[5] in c.script, f"{row[1]} 缺关系变化或剧本中的称呼证据")
    return f"{len(rows)} 条本集因果与称呼记录"


def _acting(c):
    if not c.roles:
        return None
    archive = _source(c.root, "全剧管理/创作档案/角色表演档案.md")
    rows = _table(archive, r"CHR-\d+", 7)
    roles = {r[0]: r for r in rows}
    _require(len(roles) == len(rows), "表演档案重复编号")
    for key in c.roles:
        _require(key in roles, f"{key} 缺基础表演档案")
        row = roles[key]
        _require(row[1] in c.script and row[1] in c.director, f"{key} 身份与本集剧本或导演分镜不符")
        for slot, card in c.cards.items():
            if card["base_id"] == key:
                pattern = re.escape(card["fields"][1]) + "-" + re.escape(slot + "-" + card["fields"][2]) + r" [^。@\n]*?声线锁：([^。@\n]+)"
                voices = re.findall(pattern, c.feed)
                token = f"参考{card['fields'][1]}-{slot}-{card['fields'][2]} "
                _require(len(voices) == c.feed.count(token) == c.feed.count(row[1] + token),
                         f"{key} {slot} 缺角色名、声线或引用错绑")
                _require(all(row[3] == voice.strip() for voice in voices), f"{key} {slot} 声线与档案不符")
        _require(re.search(r"[A-Za-z]{3}", row[3]) and "然而" in row[-1],
                 f"{key} 缺声线或失态条件")
    return f"继承 {len(c.roles)} 个基础角色的表演档案"


def _inventory(c):
    _require(c.cards, "未解析到接线记录")
    for slot, card in c.cards.items():
        fields = card["fields"]
        _require(all(fields[i] for i in (4, 5, 6, 7)), f"{slot} 缺引用段落、控制边界或状态")
        if c.scope in DRAW:
            refs = [int(x) for x in re.findall(r"\d+", fields[4])]
            _require(refs and all(1 <= n <= len(c.segments) for n in refs), f"{slot} 段号越界")
    return f"{len(c.cards)} 个本集图号已关联全剧索引、控制范围与状态"


def _routes(c):
    import check_asset_blocks as assets
    failures, _, _, _ = assets.check_asset_routes(c.text, assets.split_blocks(c.text))
    _require(not failures, " / ".join(failures))
    return "新建、复用、变体来源及差异核对完成"


def _asset(c, prefix):
    import check_asset_blocks as assets
    cards = [v for v in c.cards.values() if v["uid"].split("-")[0] in prefix]
    if not cards:
        return None
    for v in cards:
        base = v["base"]
        title = base.splitlines()[0]
        prompt = base.partition("```text")[2].partition("```")[0]
        _require(prompt.strip(), v["uid"] + " 母版无生图正文")
        kind = assets.classify(title, prompt)
        failures, _ = assets.check_block(v["fields"][0][1:], title, base, kind)
        _require(not failures, v["uid"] + " " + " / ".join(failures))
        if v["uid"].startswith("CHR-"):
            layout = "八格" if "八格" in c.cfg["values"]["板式"] else "四格"
            _require(layout in title, v["uid"] + " 与角色板式锁不符")
    return f"{len(cards)} 项含复用源与变体基础卡"


def _scene(c):
    result = _asset(c, ("SCN", "POS"))
    if result:
        plan = c.cfg["values"]["场景方案"]
        views = [v["fields"][3] for v in c.cards.values() if v["uid"].startswith("SCN-")
                 and v["fields"][3] != "特效形态参考" and "透视" not in v["fields"][3]]
        if re.search("融合|二合一|单张实景", plan):
            _require(views and all(re.search("融合|彩棋", v) for v in views), "缺融合场景")
        elif re.search("双图|加白模|[+] 3D|[+]白模", plan):
            _require(views and all("五宫格" in v for v in views)
                     and any(v["uid"].startswith("POS-") for v in c.cards.values()), "缺五宫格或独立站位白模")
        else:
            _require(views and all(not re.search("五宫格|融合", v) for v in views), "单场景版式不符")
    return result


def _style(c):
    from compile_episode_brief import extract_style_card
    style = c.cfg["style"]
    if c.chosen:
        _require(c.chosen in (style, style.lstrip("0"), CANONICAL_DIRECTOR_CARDS.get(style, {}).get("name")),
                 "指定影调与有效 I 锁冲突")
    title, raw = extract_style_card(style)
    core = [v.strip() for v in raw.splitlines() if v.strip() and not v.startswith(("```", "【STYLE"))]
    for n, body in enumerate(c.units, 1):
        match = re.search(r"【STYLE[^】]*】(.*?)【场景资产】", body, re.S)
        essentials = [x for x in core if x.startswith(("成像底层：", "色彩区间："))]
        _require(match and core and all(x in match[1] for x in (essentials if len(essentials)==2 else core)), f"段{n} 影调字段与 I 锁 {style} 不一致")
    return title



def frame_rows(body, shots, n):
    """P3 镜行提供摄影与环境，画面表提供三个独立的可见瞬间。"""
    rows = _table(body, r"镜\d+\s*\|", 4)
    _require(shots and len(rows) == len(shots), f"段{n} 起始、关键帧、结束记录数量不符")
    result = []
    for i, (row, (num, _, _, line)) in enumerate(zip(rows, shots), 1):
        tag = f"段{n}镜{i}"
        _require(row[0] == f"镜{i}" and num == i and not re.search(r"同上|待补|同前|沿用上镜|[{}]", "".join(row)),
                 tag + " 画面记录错位或缺可见状态")
        spec = re.split(r"[\]】］]\s*", line.split("画面主体：")[0])[-1].rstrip("。 ")
        parts = re.split(r"\s*[・·]\s*", spec)
        bg = line.partition("背景：")[2].partition("声音：")[0].partition("；后续光变：")[0].strip(" 。")
        _require(len(parts) >= 4 and bg, tag + " 缺摄影或环境")
        camera = "，".join([*parts, bg]) + "。"
        result.append((parts[0], camera, *row[1:]))
    return result


def frame_cells(frames, *, preview=False):
    return [(f"〔镜{i} {f[0]}〕" if preview else "") + f[1] + f[3] for i, f in enumerate(frames, 1)]


def check_cells(text, expected, tag):
    actual = re.findall(r"^\s*第\s*(\d+)\s*格\s*[：:]\s*([^\n]+)", text, re.M)
    _require(len(actual) == len(expected), tag + " 格数与 P3 不符")
    for i, (cell, target) in enumerate(zip(actual, expected), 1):
        _require(cell == (str(i), target), f"{tag}第{i}格与 P3 摄影、环境或画面状态不一致")


def check_preview_frames(text, frames):
    sections = list(re.finditer(r"^##\s+段\s*(\d+)\b.*$", text, re.M))
    _require(len(sections) == len(frames), "预演段数与 P3 不符")
    for i, m in enumerate(sections, 1):
        _require(int(m[1]) == i, "预演段序错误")
        body = text[m.end():sections[i].start() if i < len(sections) else None]
        check_cells(body, frame_cells(frames[i-1], preview=True), f"预演段{i}")


def _visual(c):
    """逐格人工签验，文本交付可待图。签验与图文件及整板预期绑定。"""
    import hashlib
    boards = {}
    for n, frames in enumerate(getattr(c,"pages",c.frames), 1):
        if "+黑白预演" in c.board:
            boards[f"预演段{n}"] = frame_cells(frames, preview=True)
    for slot, card in c.cards.items():
        if card["uid"].startswith("STB-"):
            boards[slot] = re.findall(r"^第\d+格：(.+)$", card["body"], re.M)
    if not boards:
        return None
    file = "_内部/故事板逐格验收.md"
    records = _table(_source(c.home, file), r"(?:图|预演段)\d+\s*\|", 6)
    expected = {(name, f"格{i}") for name, cells in boards.items() for i in range(1, len(cells)+1)}
    signed, images, states = 0, {}, {}
    for name, cell, state, rel, digest, note in records:
        if name in getattr(c, "archive", ()):
            continue
        tag = name + cell
        _require((name, cell) in expected, tag + " 重复或多余")
        expected.remove((name, cell))
        _require(states.setdefault(name, state) == state, tag + " 同板不能部分签验")
        delivery = name in c.cards and ((c.auto and c.cfg["mode"] == "M2") or
                    re.search(r"✅|已生成|已验收|已挂载|已就绪", c.cards[name]["fields"][7]))
        if state in ("待生成", "旧样待复核"):
            _require(not delivery and rel == digest == "无", tag + " 正式挂图缺逐格签验")
            continue
        _require(state == "通过" and note not in ("无", "通过", "待核"), tag + " 未通过或缺人工画面观察")
        path = (c.home / rel).resolve()
        _require(not Path(rel).is_absolute() and c.root in path.parents and path.is_file() and path.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"),
                 tag + " 缺验收图片")
        if name not in images:
            _require(path.stat().st_size and all(p != path for p, _ in images.values()), tag + " 图片为空或跨板混用")
            # 机位改动使同一旧图的投影签验失效。
            archive = c.home / "摄影机机位档案.md"
            pose_data = archive.read_bytes().replace(b"\r\n", b"\n") if archive.exists() else b""
            images[name] = path, hashlib.sha256(pose_data + path.read_bytes() + b"\0" + "\n".join(boards[name]).encode()).hexdigest()
        _require(images[name] == (path, digest), tag + " 图或画面说明变更，须复验")
        signed += 1
    _require(not expected, f"缺逐格验收记录 {sorted(expected)[:3]}")
    return f"逐格验收记录通过 {signed} 格，未验收 {len(records)-signed} 格。文本通过不代表图面通过"


def _space_points(raw, label):
    points = {}
    number = r"-?\d+(?:\.\d+)?"
    for part in raw.split("；"):
        m = re.fullmatch(r"([^()；,]+)\((" + number + r"),(" + number + r"),(" + number + r")\)", part)
        _require(m and m[1] not in points, label + " 地标重复或坐标无效 " + part)
        points[m[1]] = tuple(map(float, m.groups()[1:]))
    _require(len(points) >= 2, label + " 缺地标互证")
    return points


def _space_projection(camera):
    compass = "北 东北 东 东南 南 西南 西 西北".split()
    m = re.fullmatch(r"([东西南北]+)侧朝([东西南北]+)", camera)
    _require(m and m[1] in compass and m[2] in compass, "机位方向无效 " + camera)
    i = compass.index(m[2])
    return compass[i-2] + "左" + compass[(i+2) % 8] + "右"


def _planning(card):
    return card["uid"].startswith(("SCN-", "POS-")) and any(
        x in card["fields"][3] for x in ("五宫格", "轴测", "俯视规划", "融合规划"))


def check_spatial_refs(unit, cards, n):
    """按接线单核对本段场景和站位引用，版式不决定是否接线。"""
    scene = unit.partition("【场景资产】")[2].split("【")[0]
    for slot, card in cards.items():
        f = card["fields"]
        if not card["uid"].startswith(("SCN-", "POS-")) or str(n) not in re.findall(r"\d+", f[4]):
            continue
        ref = f"参考{f[1]}-{slot}-{f[2]} "
        _require(scene.count(ref) == 1, f"段{n} 场景资产缺失或重复 {ref}")
        use = scene.split(ref)[1].split("参考@")[0].strip()
        _require(use and use[0] not in "，。；、", ref + "缺具体用途")
        if _planning(card):
            _require("禁挂视频" not in f[7], ref + "接线状态冲突")
            if card["uid"].startswith("POS-"):
                _require(re.match(r"镜\d+(?:起|到位后|末|关键帧)锁定人物空间站位，其中.+?色人偶对应", use),
                         ref + "缺生效镜或人偶绑定")


def check_board_refs(body, cards, uid):
    """制板依赖使用本集接线单，禁止裸图号和错集名称。"""
    _require(not re.search(r"@图\d|@//|(?<!-)图\d+只在镜", body), uid + " 旧式图号引用")
    refs = re.findall(r"参考(@(?:chr|scn|pos|prp|stb)-\d{3,})-(图\d+)-([^\s@，。；、]+) ", body)
    _require(len(refs) == body.count("@"), uid + " 须用参考@编码-本集图号-名称 后留空格")
    for code, slot, name in refs:
        card = cards.get(slot)
        _require(card and tuple(card["fields"][1:3]) == (code, name) and card["uid"] != uid,
                 f"{uid} 依赖与本集接线单不符 {code}-{slot}-{name}")


def _project(pose, side, lens, aspect, points):
    """世界东、北、高，向上俯仰为正。画幅长边按 36mm 等效，返回未裁切百分坐标。"""
    import math
    x, y, z, pitch = pose
    w, h = map(float, aspect.split(":"))
    _require(w > 0 and h > 0 and lens > 0 and -90 < pitch < 90
             and all(math.isfinite(v) for v in pose), "摄影参数越界")
    _space_projection(side)
    az = "北 东北 东 东南 南 西南 西 西北".split().index(side.split("朝")[1]) * 45
    a, b = map(math.radians, (az, pitch))
    sw, sh = 36*w/max(w,h), 36*h/max(w,h)
    fov = math.degrees(2*math.atan(sw/(2*lens)))
    out = [f"方位{az}° 水平视场{fov:.1f}° 地平线{50+100*lens*math.tan(b)/sh:.1f}%"]
    for name, (east, north, high) in points.items():
        r = (east-x)*math.cos(a)-(north-y)*math.sin(a)
        f = (east-x)*math.sin(a)+(north-y)*math.cos(a)
        depth = f*math.cos(b)+(high-z)*math.sin(b)
        up = (high-z)*math.cos(b)-f*math.sin(b)
        if depth < 0.01:
            out.append(name+"在机后或镜面")
            continue
        u, v = 50+100*lens*r/(sw*depth), 50-100*lens*up/(sh*depth)
        out.append(f"{name}({u:.1f},{v:.1f})" + ("出框" if not (0<=u<=100 and 0<=v<=100) else ""))
    return " ".join(out)


def _check_layout(text, aspect, count, tag):
    from fractions import Fraction
    match = re.findall(r"单格(\d+:\d+)，净画区(\d+:\d+)，(\d+)列(\d+)行", text)
    _require(len(match) == 1, tag + " 缺单格画幅与净画区")
    frame, sheet, cols, rows = match[0]
    w, h = map(int, aspect.split(":"))
    cols, rows = int(cols), int(rows)
    _require(cols > 0 and rows > 0 and cols*(rows-1) < count <= cols*rows, tag+" 排版与镜数不符")
    ratio = Fraction(w*cols, h*rows)
    _require(frame == aspect and sheet == f"{ratio.numerator}:{ratio.denominator}", tag+" 单格画幅或净画区错误")


def check_visible_copy(text, label):
    """档案的参数与表头不随分镜和故事板下发。对白、片名和焦段照常保留。"""
    prose = re.sub(r'“[^”]*”|"[^"]*"|\]\([^)]+\)', '', text)
    bad = re.search(r"空间路线[:：]|空间衔接[:：]|(?:切点|段\d+)逐格投影|CAM-\d+|镜序机位|"
                    r"(?:机位侧|固定可见锚|画框映射|上段末镜可见锚|本段首镜可见锚)=|轴线锁定[:：]|"
                    r"(?:朝|向|面朝|面向|正对)[东西南北]{1,2}(?!京|宋|方美学)(?:侧|方|看|走|拍|移动|转|[，。、；\s]|$)|"
                    r"(?:[东西南北]侧(?:架机|机位|光源|冷月|夕阳)|[东西南北]低[东西南北]高)|"
                    r"(?:相机|摄影机|机位|地标|投影)坐标|(?:方位角|标高|纵坡|高差)[:：=]?[+-]?\d|"
                    r"\d+(?:\.\d+)?\s*米(?!饭|粉|色|粒)|水平视场|地平线\d|[东西南北]{1,2}侧朝[东西南北]|[东西南北]左[东西南北]右|"
                    r"(?:高差[+-]?|相距|间隔|距.{0,8}|偏[东西南北]|[东西南北]侧?|领先|高出|低于|前方|后方)"
                    r"(?:\d+(?:\.\d+)?|[一二两三四五六七八九十半]+)米", prose)
    _require(not bad, f"{label} 混入档案参数 {bad[0] if bad else ''}")


def _camera(c):
    if not c.segments:
        return None
    _require(not re.search(r"镜序机位|CAM-\d{3,}|(?:-?\d+(?:\.\d+)?/){3}-?\d+(?:\.\d+)?\s+(?:-?\d+(?:\.\d+)?/){3}", c.director),
             "P3 重复机位数据，请按段号、镜号关联摄影机机位档案")
    doc = _source(c.home, "摄影机机位档案.md")
    space = _source(c.root, "全剧管理/场景空间设定档案.md")
    bases = {uid: _space_points(coords, uid) for uid, _, _, coords in
             _table(space, r"(?:SCN-\d+|文字场\d+)\s*\|", 4)}
    routes = _table(space, re.escape(c.home.name) + r"\s*\|", 11)
    cards = {v["uid"]: v for v in c.cards.values()}
    for card in c.cards.values():
        if card["uid"].startswith("STB-"):
            check_board_refs(card["body"], c.cards, card["uid"])
    rows = _table(doc, r"CAM-\d+\s*\|", 10)
    _require(len(rows) == sum(map(len, c.frames)), "摄影机档案镜数不符")
    preview = _source(c.home, "故事板/预演故事板.md") if "+黑白预演" in c.board else ""
    board = _source(c.home, "故事板/视频参考故事板.md")
    check_visible_copy(c.director, "P3")
    check_visible_copy(preview, "预演")
    check_visible_copy(board, "视频参考故事板")
    for unit in c.units:
        check_visible_copy(unit, "P4")
    if preview and hasattr(c,"pages"):
        for i, page in enumerate(c.pages,1):
            part = re.search(rf"^## 段{i}\s.*?(?=^## 段|\Z)",preview,re.M | re.S)
            _require(part, f"预演页{i}缺失")
            _check_layout(part[0],c.cfg["aspect"],len(page),f"预演页{i}")
        preview = ""
    number = 0
    matched = {}
    for n, frames in enumerate(c.frames, 1):
        if preview:
            part = re.search(rf"^## 段{n}\s.*?(?=^## 段|\Z)",preview,re.M | re.S)
            _require(part, f"预演段{n}缺失")
            _check_layout(part[0], c.cfg["aspect"], len(frames), f"预演段{n}")
        grid = []
        for i, (_, camera, _, cell, _) in enumerate(frames, 1):
            uid, shot, scene, aspect, raw, optics, refs, projected, subject, detail = rows[number]
            number += 1
            tag = f"段{n}镜{i}"
            _require(uid == f"CAM-{number:03d}" and shot == (c.shots[number-1]["key"] if getattr(c,"shots",None) else tag) and aspect == c.cfg["aspect"],
                     tag + " 机位编号、镜号或画幅错误")
            route = [r for r in routes if r[1] == f"段{n}" and int(r[2].split("-")[0]) <= i <= int(r[2].split("-")[1])]
            _require(len(route) == 1 and route[0][3] == scene, tag + " 机位场地错误")
            base = cards[scene]["base_id"] if scene in cards else scene
            parts = camera.split("，")
            _require(len(parts) >= 4 and optics == "，".join([*parts[:2], "机位在"+route[0][4], *parts[2:4]]),
                     tag + " 景别、机位侧、镜头或运镜错配")
            pose = tuple(map(float, raw.split(",")))
            _require(len(pose)==4 and base in bases and re.fullmatch(r"\d+(?:\.\d+)?mm",parts[1]), tag+" 机位参数错误")
            pitch = pose[3]
            _require(("平视" not in parts[2] or pitch == 0) and ("俯" not in parts[2] or pitch < 0)
                     and ("仰" not in parts[2] or pitch > 0), tag+" 俯仰与分镜不符")
            keys = refs.split("、")
            _require(len(set(keys)) >= 2 and all(k in bases[base] for k in keys), tag+" 地标不足或错场")
            projection = _project(pose,route[0][4],float(parts[1][:-2]),aspect,{k:bases[base][k] for k in keys})
            _require(projection == projected and subject == cell, tag+" 地标投影或人物关键帧改变")
            _require("占高" in detail and "脚点" in detail and "遮挡" in detail, tag+" 缺主体投影约束")
            grid.append(f"{uid} {aspect} {raw} {optics} {projection} {detail}")
        for card in cards.values():
            uid, spans = card["uid"], card["fields"][4]
            if uid.startswith("STB-") and spans == str(n):
                _check_layout(card["body"], c.cfg["aspect"], len(frames), uid)
                check_visible_copy(card["body"], uid)
        for slot, card in c.cards.items():
            if not card["uid"].startswith(("SCN-", "POS-")) or _planning(card) or card["fields"][3] == "特效形态参考":
                continue
            if str(n) not in re.findall(r"\d+",card["fields"][4]):
                continue
            ids = [i for i, entry in enumerate(grid,1) if entry in card["body"].splitlines()]
            _require(ids, slot+" 缺同机位透视投影行")
            for i in ids:
                shot = f"段{n}镜{i}"
                source = rows[number-len(grid)+i-1][2]
                if card["uid"].startswith("SCN-"):
                    _require(card["base_id"] == cards[source]["base_id"], shot+" 透视场景跨地形")
                matched.setdefault(shot,set()).add(card["uid"][:3])
                if c.units:
                    ref = f"参考{card['fields'][1]}-{slot}-{card['fields'][2]} "
                    use = c.units[n-1].partition(ref)[2].split("参考@")[0].split("。")[0]
                    _require(re.search(rf"镜{i}(?!\d)",use), slot+" 透视图未注明生效镜")
            if c.cfg["mode"] == "M2":
                _require("投影已验" in card["fields"][7], slot+" 透视图未验收")
    for shot, kinds in matched.items():
        _require("POS" not in kinds or "SCN" in kinds, shot+" 透视白模缺同镜实景")
    return f"{number} 镜机位、地标投影、分镜与逐格继承一致，实图需另验"


def _space_archive(c):
    doc = _source(c.root, "全剧管理/场景空间设定档案.md")
    bases = {}
    for uid, evidence, terrain, coords in _table(doc, r"(?:SCN-\d+|文字场\d+)\s*\|", 4):
        _require(uid not in bases and "原点" in terrain and "高差" in terrain, uid + " 重复或缺原点、高差")
        bases[uid] = (_space_points(coords, uid), terrain + "地标坐标（东,北,高，米）：" + coords + "。")
    cards = {v["uid"]: (slot, v) for slot, v in c.cards.items()}
    for uid, (_, v) in cards.items():
        if uid.startswith("SCN-"):
            if v["fields"][3] == "特效形态参考":
                _require("【独立特效】" in v["base"], uid + " 缺独立特效母版标识")
                continue
            key = v["base_id"]
            _require(key in bases and bases[key][1] in v["base"], uid + " 母版地形或地标坐标与档案不符")
    rows = _table(doc, re.escape(c.home.name) + r"\s*\|", 11)
    plans, used = {}, set()
    for _, seg, span, scene, cam, axis, path, action, pos, phase, cast in rows:
        label = seg + "镜" + span
        _require(re.fullmatch(r"段[1-9]\d*", seg) and re.fullmatch(r"\d+-\d+", span), label + " 范围格式错误")
        n = int(seg[1:])
        start, stop = map(int, span.split("-"))
        _require(1 <= n <= len(c.frames) and 1 <= start <= stop <= len(c.frames[n-1]), label + " 镜号越界")
        _require(axis == _space_projection(cam), label + " 机位投影错误")
        base = scene
        if c.cfg["mode"] != "M0":
            _require(scene in cards and scene.startswith("SCN-"), label + " 场景未接线")
            slot, sc = cards[scene]
            _require(sc["fields"][3] != "特效形态参考", label + " 独立特效不能代替场地")
            base = sc["base_id"]
            _require(not c.units or f"参考@{scene.lower()}-{slot}-{sc['fields'][2]} " in c.units[n-1], label + " P4缺场景")
        _require(base in bases, label + " 未登记空间")
        points, geometry = bases[base]
        stops = path.split("→")
        _require(all(p in points for p in stops), label + " 路线脱离地标")
        delta = round(points[stops[-1]][2] - points[stops[0]][2], 3)
        _require(not (("上坡" in action and "下坡" not in action and delta <= 0) or
                      ("下坡" in action and "上坡" not in action and delta >= 0)), label + " 路线与坡向相反")
        _require(start == plans.get(n, 0) + 1, label + " 路线重叠或缺镜")
        plans[n] = stop
        if pos == "无":
            _require(phase == cast == "无", label + " 无白模时不可绑定")
            continue
        _require(pos.startswith("POS-") and pos in cards, label + " 白模缺失")
        used.add(pos)
        fig, v = cards[pos]
        m = re.fullmatch(r"镜(\d+)(起|到位后|关键帧|末)", phase)
        _require(m and start <= int(m[1]) <= stop, label + " 白模生效镜越界")
        binding = f"参考@{pos.lower()}-{fig}-{v['fields'][2]} {phase}锁定人物空间站位，其中{cast}。"
        _require(geometry in v["body"] and "基于参考图 @" + slot + " " in v["body"]
                 and f"{phase}，{cam}，{axis}。" in v["body"], pos + " 白模底图、地形或生效视角不符")
        pairs = [p.split("色人偶对应") for p in cast.split("，")]
        _require(all(len(p) == 2 and all(p) for p in pairs)
                 and all(len(set(col)) == len(pairs) for col in zip(*pairs)), pos + " 人偶绑定重复或缺失")
        pose = re.search(r"【核心区域初始站位】([^\n]+)", v["body"])
        _require(pose and "【纯色绑定】" + cast + "。" in v["body"]
                 and sorted(re.findall(r"(?:^|。)([^。，]+?)位于", pose[1])) ==
                 sorted(color + name for color, name in pairs), pos + " 白模角色不符")
        if m[2] in ("到位后", "关键帧"):
            frame = c.frames[n-1][int(m[1])-1][3]
            _require(all(name in frame for _, name in pairs), pos + " 到位人偶未在P3关键帧逐一具名")
        if _planning(v):
            _require(f"{label} {pos} {binding}" in _source(c.home, "摄影机机位档案.md"), pos + " 规划站位与机位档案不符")
            if c.units:
                shot = c.gate.parse_shots(c.gate.subject_text(c.units[n-1]))[int(m[1])-1][3]
                visible = shot if m[2] != "起" or m[1] != "1" else c.units[n-1].partition("【站位声明】")[2].partition("【时间轴分镜】")[0]
                _require(all(name in visible for _, name in pairs), pos+" 视频对应时点缺人物")
        if c.units:
            _require(c.units[n-1].count(binding) == 1 and c.units[n-1].count(f"参考@{pos.lower()}-{fig}-") == 1,
                     pos + " P4生效时点或角色绑定不一致")
        if m[2] in ("到位后", "关键帧"):
            for grid in c.cards.values():
                if grid["uid"].startswith("STB-") and grid["fields"][4] == str(n):
                    if f"参考@{pos.lower()}-{fig}-" not in grid["body"]:
                        continue
                    _require(f"参考@{pos.lower()}-{fig}-{v['fields'][2]} 只在{phase}参考。" in grid["body"], pos + " 逐镜板白模时点不符")
    _require(used == {uid for uid in cards if uid.startswith("POS-") and "透视" not in cards[uid][1]["fields"][3]}, "白模与空间档案未逐项对应")
    for n, frames in enumerate(c.frames, 1):
        _require(plans.get(n) == len(frames), f"段{n} 空间路线不完整")
    return len(rows)


def _feed_shots(c, body):
    from compile_feed import visible_shots
    return visible_shots(c.gate.parse_shots(body))


def _blocking(c):
    if getattr(c,"shots",None) and not c.units:
        return f"{len(c.shots)} 镜，全集时钟与三态表已核对"
    rows = _table(c.director, r"调度\d+", 4)
    _require(getattr(c,"shots",None) or [r[0] for r in rows] == [f"调度{i}" for i in range(1, len(c.segments)+1)],
             "缺逐段主动权、空间位移与道具交接")
    count = 0
    for n, (duration, body) in enumerate(c.segments, 1):
        check_visible_copy(body, f"P3 段{n}")
        opening = re.findall(r"^首镜起势：(.+)$", body, re.M)
        _require(len(opening) <= 1, f"段{n} 首镜起势重复")
        if opening and c.units:
            shown = c.gate.subject_text(c.units[n-1], body).partition("【站位声明】")[2].partition("【时间轴分镜】")[0]
            _require(shown.strip() == opening[0], f"段{n} P4站位偏离P3首镜起势")
        shots = c.gate.parse_shots(body)
        _require(shots, f"段{n} 无时间轴镜头")
        cursor = 0
        for i, (num, start, stop, line) in enumerate(shots, 1):
            tag = f"段{n}镜{i}"
            _require(i == num and start == cursor and stop > start,
                     tag + " 镜号重复、时钟重叠或断档")
            _require(all(field in line for field in ("画面主体：", "背景：", "声音："))
                     and len(re.split(r"[・·]", line.split("画面主体：")[0])) >= 4,
                     tag + " 缺景别、焦段、机位、运镜或画声内容")
            cursor = stop
        _require(cursor == duration, f"段{n} 镜头时钟与段长不符")
        if c.units:
            _require(_feed_shots(c, body) == c.gate.parse_shots(c.gate.subject_text(c.units[n-1], body)), f"段{n} 导演镜行与投喂镜行不一致")
        count += len(shots)
    return f"{len(c.segments)} 单元 {count} 镜，时钟、机位、调度和道具记录，空间档案 {_space_archive(c)} 条路线"


def _effects(c):
    """核对导演登记的可见证据。原文语义、镜头受力和成图仍需人工判断。"""
    if not c.segments and not getattr(c,"shots",None):
        return None
    script = c.script
    if not script and (c.home / "01_polished/POLISHED_SCRIPT.md").is_file():
        script = _source(c.home, "01_polished/POLISHED_SCRIPT.md")
    events = _table(c.director, r"异象\d+\s*\|", 5)
    beats = _table(c.director, r"异象\d+\.\d+\s*\|", 7)
    marked = re.findall(r"^\|\s*异象\d", c.director, re.M)
    _require(len(marked) == len(events) + len(beats), "特效事件或镜号登记格式错误")
    _require(not beats or events, "特效镜缺事件登记")
    cues = [row for row in script.splitlines() if re.search(
        r"^\s*△.*(?:显形|附身|托梦|遁入|化作|凭空(?:消失|出现)|结界|卷走|卷远|凌空消散|瞬移|魂魄离体|隔空移物|穿入画中)", row)]
    c.effect_review = [row[:48] for row in cues if not any(event[1] in row for event in events)]
    if not events:
        _require("【超自然事件】" not in c.director, "已标注超自然事件，缺特效登记")
        return None
    keys = {r[0] for r in events}
    _require(len(keys) == len(events) and all(r[0].split(".")[0] in keys for r in beats),
             "特效事件重复或镜头归属不明")
    shots = {(n, i): line for n, (_, body) in enumerate(c.segments, 1)
             for i, _, _, line in c.gate.parse_shots(body)}
    if getattr(c,"shots",None) and c.scope=="p3":
        shots = {(1,i):s["line"] for i,s in enumerate(c.shots,1)}
    phases = "征兆 出现 发展 作用 结果 收束".split()
    for key, cue, kind, look, ref in events:
        _require(any(cue in line for line in script.splitlines()) and len(cue) >= 2, key + " 缺正式剧本原句依据")
        _require(kind in ("本地", "跨空间"), key + " 类型须为本地或跨空间")
        for field in ("来源", "形态", "材质色光", "尺度", "运动", "对象", "环境反馈"):
            values = re.findall(rf"(?:^|；){field}=([^；]+)", look)
            _require(len(values) == 1 and values[0].strip() not in ("", "无", "待填", "同上", "…", "—"),
                     key + " 缺少或重复" + field)
        rows = [r for r in beats if r[0].startswith(key + ".")]
        seen, cuts, last, exit_at = [], [], (0, 0), None
        segments = set()
        for idx, (tag, loc, phase, action, still, sound, cut) in enumerate(rows, 1):
            m = re.fullmatch(r"段([1-9]\d*)镜([1-9]\d*)", loc)
            if getattr(c, "shots", None):
                by_id = {s["key"]:(j,k) for j,group in enumerate(c.groups,1) for k,s in enumerate(group,1)}
                _require(loc in by_id and tag == f"{key}.{idx}", tag+" 缺全局镜号")
                n, i = pos = by_id[loc]
            else:
                _require(m and tag == f"{key}.{idx}", tag + " 镜头登记序号或位置错误")
                n, i = pos = tuple(map(int, m.groups()))
            _require(pos in shots and pos > last, tag + " 镜头缺失、重复或逆序")
            last = pos
            segments.add(n)
            seen.extend(phase.split("、"))
            line = shots[pos]
            if getattr(c,"shots",None) and c.scope=="p3":
                start,cell,end = c.shots[i-1]["states"]
            else:
                _, _, start, cell, end = c.frames[n-1][i-1]
            picture, _, audio = line.partition("声音：")
            for label, phrase, source in (("动作", action, picture.partition("画面主体：")[2].split("背景：")[0]),
                                          ("关键帧", still, cell), ("声音", sound, audio)):
                _require(len(phrase) >= 2 and phrase in source, f"{tag} {loc} {label}证据不符")
            if cut != "无":
                edge, _, anchor = cut.partition("=")
                _require(kind == "跨空间" and edge in ("出口", "入口") and len(anchor) >= 2
                         and anchor in (end if edge == "出口" else start) and anchor in picture,
                         f"{tag} {loc} 过界依据与镜行、起止状态不符")
                if edge == "出口":
                    exit_at = (n, i+1) if (n, i+1) in shots else (n+1, 1)
                else:
                    _require(pos == exit_at, tag + " 入口须紧接出口")
                cuts.append(edge)
        _require(list(dict.fromkeys(seen)) == phases and
                 seen == sorted(seen, key=phases.index), key + " 特效阶段漏项或倒序")
        _require(cuts == (["出口", "入口"] if kind == "跨空间" else []), key + " 缺跨空间出入镜")
        if ref != "文字" and not (getattr(c,"shots",None) and c.scope=="p3"):
            card = c.cards.get(ref)
            _require(card and card["uid"].startswith("SCN-"), key + " 特效场景图未接线")
            for n in segments:
                token = f"参考{card['fields'][1]}-{ref}-{card['fields'][2]} "
                _require(str(n) in re.findall(r"\d+", card["fields"][4]) and
                         (not c.units or token in c.units[n-1]), f"{key} 段{n} 缺特效参考图或用途")
    return f"{len(events)} 个超自然事件，{len(beats)} 个特效镜已对照动作、关键帧、声音及出入镜"


def _boards(c):
    if c.cfg["mode"] == "M0":
        _require(not c.auto, "M0 无图不能自动挂载故事板")
    board = _source(c.home, "故事板/视频参考故事板.md")
    grids = set()
    for n, (_, body) in enumerate(c.segments, 1):
        total = len(c.gate.parse_shots(body))
        match = re.search(r"^(图\d+) · (.*格\d+对镜\d+.*)$", body, re.M)
        _require(match and (match[0] in board or (getattr(c,"shots",None) and any(x.startswith(match[1]+" · ") and x.endswith(match[2]) for x in board.splitlines()))), f"段{n} 导演稿与参考板缺相同格镜映射")
        slot = match[1]
        mapping = re.findall(r"格(\d+)对镜(\d+)", match[2])
        _require(mapping == [(str(i), str(i)) for i in range(1, total+1)], f"段{n} 格镜错位")
        if c.cfg["mode"] == "M0":
            _require(slot not in grids, "逐镜板编号重复")
            grids.add(slot)
            continue
        card = c.cards.get(slot)
        _require(slot not in grids and card and card["uid"].startswith("STB-")
                 and card["fields"][4] == str(n) and card["uid"] in board,
                 f"段{n} 逐镜板接线错误 {slot}")
        grids.add(slot)
        _require("【无文字故事板】" in card["body"] and
                 re.findall(r"第(\d+)格[：:]", card["body"]) == [str(i) for i in range(1, total+1)],
                 f"段{n} {slot} 资产卡格数、顺序或类型错误")
        check_cells(card["body"], frame_cells(c.frames[n-1]), f"段{n}{slot}")
        if c.units and c.auto:
            _require(f"参考@{card['uid'].lower()}-{slot}-{card['fields'][2]} " in c.units[n-1], f"段{n} P4 未挂载 {slot}")
    _require(c.cfg["mode"] == "M0" or grids == {s for s, v in c.cards.items() if v["uid"].startswith("STB-")}, "逐镜板有多余记录")
    from compile_feed import cut_plan, check_cut
    archive = getattr(c, "archive", ())
    plans = {n: cut_plan(body, n, archive) for n, (_, body) in enumerate(c.segments, 1) if n > 1}
    for n, (kind, _) in plans.items():
        check_cut(kind, c.frames[n-2][-1], c.frames[n-1][0])
    if c.feed:
        expected = [(str(n), kind) for n, (kind, _) in plans.items()]
        actual = re.findall(r"^> 段(\d+)动作衔接：(.*)$", c.feed, re.M)
        _require(actual == expected, "视频衔接方式与 P3 切点不符")
        reasons = [(str(n), reason) for n, (_, reason) in plans.items() if reason]
        _require(re.findall(r"^> 段(\d+)换机位理由：(.+)$", c.feed, re.M) == reasons, "换机位理由与 P3 不符")
        errors, _ = c.gate.check_storyboards(c.feed, c.units)
        _require(not errors, " / ".join(errors))
    if "+技术标注" in c.board:
        _require("TECHNICAL_ANNOTATED" in board, "缺选定的技术标注版")
    return f"{len(grids)} 张逐镜板、{len(plans)} 个视频切点"


def _feed(c):
    for n, unit in enumerate(c.units, 1):
        if c.segments:
            _require(c.gate.parse_shots(c.gate.subject_text(unit, c.segments[n-1][1])) == _feed_shots(c, c.segments[n-1][1]), f"段{n} 投喂镜行偏离 P3")
        labels = ("画幅风格", "场景资产", "核心人物", "站位声明", "时间轴分镜", "音效", "强制禁止项")
        fields = re.findall(r"^【(" + "|".join(labels) + r")】", unit, re.M)
        _require(tuple(fields) == labels and c.gate.parse_shots(unit), f"段{n} 七段式缺失、重复或无镜头")
    return f"{len(c.units)} 组七段式投喂单元"


def _previs(c):
    if "+黑白预演" not in c.board:
        return None
    _require("[预演故事板](故事板/预演故事板.md)" in c.feed, "P4 缺预演附件链接")
    _require("本段要验" in _source(c.home, "故事板/预演故事板.md"), "预演缺验收要点")
    if c.segments:
        check_preview_frames(_source(c.home, "故事板/预演故事板.md"), getattr(c,"pages",c.frames))
    return "黑白预演已关联，逐段检查由 P45 执行"


def _reference(c):
    errors, _ = c.gate.check_storyboards(c.feed, c.units)
    _require(not errors, " / ".join(errors))
    return "投喂方式、逐镜用途及切点关联"


def _wiring(c):
    if c.cfg["mode"] == "M0":
        return None
    for n, body in enumerate(c.units, 1):
        from compile_feed import shot_variants
        shots = c.gate.parse_shots(body)
        head = body.partition("【时间轴分镜】")[0]
        bindings = shot_variants(_source(c.home, "02_素材接线单.md"), n, head, len(shots))
        for actor, assigned in bindings.items():
            for num, line in [(1, head.partition("【站位声明】")[2])] + [(s[0], s[3]) for s in shots]:
                tokens = re.findall(re.escape(actor) + r"@chr-\d+-图\d+-[^\s@]+ ", line)
                _require(all(token == assigned.get(num) for token in tokens), f"段{n}镜{num} {actor} 与P2造型不符")
        check_spatial_refs(body, c.cards, n)
        refs = c.gate.asset_refs(body)
        expected = {slot for slot, card in c.cards.items()
                    if str(n) in re.findall(r"\d+", card["fields"][4])
                    and (c.auto or not card["uid"].startswith("STB-"))}
        for code, slot, name in refs:
            card = c.cards.get(slot)
            _require(card and card["fields"][1] == code and name == card["fields"][2]
                     and slot in expected, f"段{n} {code} 与{slot}、名称或登记段落不符")
        _require({slot for _, slot, _ in refs} == expected, f"段{n} 缺少已接线的素材引用")
    return "五类全剧编码、本集图号与引用段落"


def _continuity(c):
    log = _source(c.home, "_内部/连续性复核.md")
    series = _source(c.root, "全剧管理/02_全剧连续性台账.md")
    number = re.search(r"\d+", c.ep)[0]
    _require(c.ep in series or re.search(rf"(?<!\d){number}\s*→|→\s*{number}(?!\d)", series),
             "全剧台账缺本集交接")
    for n in range(1, len(c.segments)+1):
        record = re.search(rf"^### 段{n}\s*\n(.*?)(?=^##|\Z)", log, re.S | re.M)
        _require(record, f"段{n} 缺环境复核")
        for state in ("环境起点", "环境落点"):
            _require(re.search(state + r"：时间=.+；光影=.+；天气=.+；声音=.+", record[1]),
                     f"段{n} 缺{state}")
    if len(c.units) > 1:
        states = lambda s: re.findall(r"^> 段\d+表演(?:起点|落点|转场)：.+$", s, re.M)
        _require(states(log) and states(log) == states(c.feed), "表演交接与投喂稿不一致")
        errors, _ = c.gate.check_performance(c.feed, c.units)
        _require(not errors, " / ".join(errors))
    return "跨集交接、逐段环境与动作状态"



def _narrative(c):
    if not getattr(c,"shots",None):
        return None
    return f"{len(c.shots)} 镜，{c.shots[-1]['end']:g} 秒，场间起落、默片与声画引文匹配。叙事效果须导演审读，回签后进入 P4"


CONTRACT_ITEMS_FULL = [
    Contract("CT4-NAR", "分场导演审片", "sd-storyboard-engine/references/scene-direction.md", "核对全局镜序、三态、场间证据和双遍审片", DRAW, _narrative),
    Contract("CT1-P0A", "立项凭证", "short-drama-director/SKILL.md", "全剧配置、时长策略、台词权限、本集覆盖及已核对版本", ALL, _p0),
    Contract("CT1-P0B", "导演决策", "sd-decision-engine/references/emotion-anchor-table.md", "分场节拍与调度，旧稿按段兼容", DRAW, _emotion),
    Contract("CT1-P1A", "世界与人物依据", "sd-script-engine/references/story-bible-and-ip.md", "全剧创作索引、原始材料、分集剧本回签与保护清单", FULL, _world),
    Contract("CT1-P1B", "因果与称呼", "sd-script-engine/references/dialogue-naturalization.md", "关系前后态、触发原因、称呼和禁称", FULL, _relation),
    Contract("CT1-P1C", "角色表演档案", "short-drama-director/references/acting-direction.md", "按基础角色编号继承驱动、声线、动作、眼神和失态条件", FULL, _acting),
    Contract("CT2-M0", "无图模式", "short-drama-director/references/asset-delivery-modes.md", "M0 不挂图", ALL, lambda c: "无图" if c.cfg["mode"] == "M0" else None),
    Contract("CT2-P2L", "资产登记与状态", "sd-asset-engine/references/three-list-extraction.md", "全剧索引与分集接线单，按需分类", DRAW + ("agent-bundle",), _inventory),
    Contract("CT2-REF", "素材来源", "short-drama-director/references/asset-delivery-modes.md", "新建完整、复用只接线、变体回查母版", ALL, _routes),
    Contract("CT2-CHR", "角色定妆", "sd-asset-engine/references/character-portrait-templates.md", "按锁定四格或八格检查基础卡", BUNDLE, lambda c: _asset(c, ("CHR",))),
    Contract("CT2-SCN", "场景及站位", "sd-asset-engine/references/scene-grid-template.md", "按锁核对单场景、五宫格加白模或融合图", DRAW + ("agent-bundle",), _scene),
    Contract("CT2-PRP", "道具形制", "sd-asset-engine/references/prop-template.md", "单体静物或按需多视图", BUNDLE, lambda c: _asset(c, ("PRP",))),
    Contract("CT3-STY", "有效影调", "short-drama-director/references/style-bible/style-prefix-blocks.md", "逐段比对现行影调卡或自定义画风", BUNDLE, _style),
    Contract("CT4-BLK", "导演分镜与场面调度", "short-drama-director/references/blocking-direction.md", "镜号、时钟、构图、主动权、持物与空间档案逐镜继承", DRAW, _blocking),
    Contract("CT4-CAM", "摄影机机位档案与投影一致性", "short-drama-director/references/camera-projection.md", "逐镜核对机位、视场、地标投影、板格与素材用途", DRAW + ("agent-bundle",), _camera),
    Contract("CT4-VFX", "超自然事件与特效调度", "sd-xuanhuan-engine/references/noncombat-vfx.md", "按需核对特效阶段、逐镜画声、参考图和跨空间出入镜", DRAW + ("agent-bundle",), _effects),
    Contract("CT4-SBD", "无文字逐镜板与视频切点", "sd-storyboard-engine/references/storyboard-sheet-template.md", "按 P3 逐格比对关键帧、接线及首帧或硬切", DRAW, _boards),
    Contract("CT4-VIS", "故事板逐格视觉验收", "sd-qc-engine/references/machine-check-manual.md", "分集逐格登记，正式挂图核对图片与画面版本及人工结论", FULL, _visual),
    Contract("CT5-P4F", "七段式投喂稿", "short-drama-director/references/model-adapters.md", "逐段核对七栏与时间轴，内部回执不计入七栏", FEED, _feed),
    Contract("CT5-SBD", "视频参考图用途", "sd-feed-engine/references/feed-mode-and-gates.md", "按关联方式核对逐镜板、切点前后格及用途", FEED, _reference),
    Contract("CT5-P45", "黑白预演", "sd-storyboard-engine/references/p45-previs-storyboard.md", "已选时读取故事板/预演故事板.md，QC 另执行 P45", FEED, _previs),
    Contract("CT6-WIR", "分集挂载", "sd-feed-engine/references/asset-mapping-and-rules.md", "逐段核对引用类型、图号与接线单", FEED, _wiring),
    Contract("CT6-LED", "全剧及分集连续性", "sd-qc-engine/references/continuity-ledger.md", "全剧交接和分集环境、表演起落点", FULL, _continuity),
]


def contracts(scope):
    return [item for item in CONTRACT_ITEMS_FULL if scope in item.scopes]


def contract_errors(items):
    errors = []
    seen = set()
    for item in items:
        if item.code in seen or not re.fullmatch(r"CT[1-6]-[A-Z0-9]+", item.code):
            errors.append("契约码重复或非法 " + item.code)
        seen.add(item.code)
        if not callable(item.check) or "full-project" not in item.scopes or set(item.scopes) - set(ALL):
            errors.append("缺实现或范围错误 " + item.code)
        if not (Path(SUITE_DIR) / item.authority).is_file():
            errors.append("权威文件缺失 " + item.code)
    return errors


def audit_series(folder, scope, director=None, feed_text=None):
    """Read the source for each stage separately. Never use a previous report as evidence."""
    from types import SimpleNamespace
    import check_locks
    from episode_assets import resolve_episode
    sys.path.insert(0, str(Path(SUITE_DIR) / "sd-feed-engine/scripts"))
    try:
        import gate_check
    finally:
        sys.path.pop(0)
    home = Path(folder).resolve()
    c = SimpleNamespace(home=home, root=home.parent, scope=scope, gate=gate_check, cards={},
                        chosen=director, units=[], feed="", segments=[], script="", roles=set())
    try:
        _require(scope in ALL, "未知项目检查范围")
        c.cfg = check_locks.episode_config(home / check_locks.PLAN)
        ep = re.match(r"第\d+集", home.name)
        _require(ep, "目录缺集号")
        c.ep = ep[0]
        c.board = c.cfg["values"]["故事板"]
        c.auto = c.board.endswith("自动关联")
        from compile_feed import scene_format, read_scenes, planned_groups, local_units, preview_pages
        source = _source(home,"03_导演分镜.md") if (home/"03_导演分镜.md").is_file() else ""
        scene_mode = scene_format(source)
        if scope != "p3" or (not scene_mode and (home / "04_分镜投喂提示词.md").exists()):
            c.feed = _source(home, "04_分镜投喂提示词.md") if feed_text is None else feed_text
            if "## P2 ·" in c.feed and "## P4 ·" in c.feed:
                # validate_prompt may have joined the asset cards in memory.
                c.feed = c.feed.partition("## P2 ·")[0] + "## P4 ·" + c.feed.partition("## P4 ·")[2]
            check_locks.feed_config(home / "04_分镜投喂提示词.md", c.feed)
            c.units = [body for _, body in gate_check.parse_units(c.feed)]
            _require(c.units, "投喂单元为空")
    except (OSError, ValueError) as error:
        return ["CT1-P0A " + str(error)], [], []
    try:
        if scene_mode and scope=="p3":
            c.text = ""
        elif c.cfg["mode"] != "M0":
            from episode_assets import archived_slots
            wiring = _source(home, "02_素材接线单.md")
            c.archive = archived_slots(wiring)
            if c.feed:
                _require("[分集接线单](02_素材接线单.md)" in c.feed, "接线单引用缺失")
            c.text = resolve_episode(home / "02_素材接线单.md", wiring, cards=c.cards)
            c.roles = {v["base_id"] for v in c.cards.values() if v["uid"].startswith("CHR-")}
        else:
            _require(not c.gate.asset_refs(c.feed), "M0 禁止挂图")
            c.text = ""
    except (ValueError, OSError) as error:
        return ["CT2-REF " + str(error)], [], []
    if scope in DRAW or (home / "03_导演分镜.md").is_file():
        try:
            c.director = _source(home, "03_导演分镜.md")
            check_locks.check_spoken(c.cfg, c.director)
            if scene_mode:
                c.script = _source(home,"01_polished/POLISHED_SCRIPT.md")
                c.shots = read_scenes(c.director,c.script)
                check_locks._duration(c.cfg["strategy"],c.shots[-1]["end"])
                if scope=="p3":
                    c.groups = [c.shots]  # 特效登记按全局镜号直查，不编排单元或预演页。
                else:
                    c.pages = [frame_rows(body,c.gate.parse_shots(body),n)
                               for n,(_,body) in enumerate(local_units(preview_pages(c.shots)),1)]
                    c.groups = planned_groups(c.director,c.cfg,c.feed)
                    c.segments = local_units(c.groups,c.cards if c.cfg["mode"]!="M0" else None)
            else:
                c.segments = _segments(c.director)
            c.frames = [frame_rows(body, c.gate.parse_shots(body), n)
                        for n, (_, body) in enumerate(c.segments, 1)]
            _require(not c.units or len(c.segments) == len(c.units), "导演稿与 P4 段数不同")
            _require(scene_mode or not c.cfg["times"] or [d for d,_ in c.segments] == c.cfg["times"], "导演稿段长与立项不符")
        except (ValueError, OSError) as error:
            return ["CT4-BLK " + str(error)], [], []
    if scope == "full-project":
        try:
            c.script = _source(home, "01_polished/POLISHED_SCRIPT.md")
        except (OSError, ValueError) as error:
            return ["CT1-P1A " + str(error)], [], []
    failed, passed, notes = [], [], []
    for item in contracts(scope):
        if scene_mode and scope=="p3" and item.code not in ("CT1-P0A","CT1-P0B","CT4-BLK","CT4-VFX","CT4-NAR"):
            continue
        try:
            if c.cfg["mode"] == "M0" and item.code.startswith("CT2-") and item.code != "CT2-M0":
                result = None
            else:
                result = item.check(c)
            if item.code == "CT4-VFX" and getattr(c, "effect_review", False):
                notes.extend("CT4-VFX 疑似未登记事件，请人工复核 " + row for row in c.effect_review)
                if result is None:
                    continue
            if result is None:
                notes.append(item.code + " 不适用")
            else:
                passed.append(f"{item.code} {result}")
        except (ValueError, OSError) as error:
            failed.append(f"{item.code} {error}")
    return failed, notes, passed


def print_init_checklist(mode="full", director=None, delivery=None):
    print("# 📋 Short-Drama Director 全流程交付契约核销表（通用定义 · 按需查看）")
    print("")
    print("> **铁律**：`validate_prompt.py` 报 `PASSED` 只代表「P4 投喂块语法合格」，**绝不代表全流程交付完成**！")
    print("> 按本集适用范围对照「权威源文件路径」与「必现结构指纹」记录结果，分集不复制空表。")
    print("> 交付前必须跑 `python3 short-drama-director/scripts/audit_contract.py <分集目录>/04_分镜投喂提示词.md --delivery full-project` 并完成人工复核。")
    print("")
    print(f"> 检查范围：{delivery or mode}。分集按各文件核验，旧合稿只检查可见结构。\n")
    print("| 状态 | 契约码 | 阶段交付物 | 唯一权威源文件（必须回读，禁凭印象手搓） | 必现结构指纹（机检核销项） |")
    print("| :--- | :--- | :--- | :--- | :--- |")
    for item in contracts(delivery or "full-project"):
        if not delivery and mode == "board-lite" and item.code in ("CT1-P0B", "CT1-P1B", "CT4-BLK"):
            continue
        print(f"| 适用时检查 | {item.code} | {item.title} | {item.authority} | {item.requirement} |")
    if director:
        print("\n## 🎨 指定导演卡正主参数提取指引（严禁凭常识手搓）")
        d_key = str(director).strip().zfill(2) if str(director).strip().isdigit() else str(director).strip()
        matched = None
        for k, v in CANONICAL_DIRECTOR_CARDS.items():
            if d_key == k or d_key in v["name"] or v["name"] in d_key:
                matched = (k, v)
                break
        if matched:
            k, v = matched
            print(f"- **锁定卡号**：`{k} {v['name']}`")
            print(f"- **权威源位置**：`short-drama-director/references/style-bible/director-param-library.md` + `style-prefix-blocks.md`")
            print(f"- **旧稿识别词（分集逐段比对有效影调卡）**：`{' / '.join(v['keywords'])}`")
            print(f"- **自动提取命令**：`python3 short-drama-director/scripts/style-lock-ladder.py --card {k}`")
        else:
            print(f"- 请运行 `python3 short-drama-director/scripts/style-lock-recommend.py` 或查阅 `style-bible/style-prefix-blocks.md` 提取 `{director}` 的正主槽位。")


# 以下为旧合稿的另册声明兼容逻辑。分集通过接线单回查全剧资产。
#   只有在主稿显式声明"资产已另册"时才免核 CT2——否则"另册"和"根本没写"在文字上无法区分。
ASSET_ELSEWHERE_RE = re.compile(
    r"资产另册|资产提示词见|资产提示词分|人物立绘提示词|场景提示词\.md|人物与场景提示词")


def _asset_elsewhere(text):
    return bool(ASSET_ELSEWHERE_RE.search(text or ""))


def _audit_p0a_locks(text, mode="full", base_dir=None, locks=None):
    """CT1-P0A 实现（2026-11-25 补 · 原为仅声明无实现的幽灵项）。

    核销口径：P0A 锁台账必须存在，且每项锁 src=user（用户勾选/用户原话凭证）。
    代填（src=default/agent/infer/preset）、无凭证、值域非法 → FAIL。
    board-lite 模式（单文件看板稿）降级为 WARN，不阻断历史短稿。

    单一事实源：台账只写一份（00_立项包）。主档/其它分册写「锁台账见：00_立项包.md」
    即可按路径解析，避免同一份锁表抄两处、抄出两个口径（SKILL.md L533 记录的
    摘要层漂移事故，就是副本层先被读到导致规则失效）。
    """
    try:
        if SCRIPT_DIR not in sys.path:
            sys.path.insert(0, SCRIPT_DIR)
        import check_locks
    except Exception as exc:  # pragma: no cover
        return [], ["CT1-P0A 无法加载 check_locks.py（%s）——锁凭证核销不可用" % exc], []

    ledger_text = text or ""
    if base_dir and "锁台账见：" + check_locks.PLAN in text:
        try:
            cfg = check_locks.episode_config(os.path.join(base_dir, check_locks.PLAN))
            ledger_text = cfg["ledger"] + "\n" + text
        except (ValueError, OSError) as error:
            return [], [f"CT1-P0A {error}"], []
    if "<!-- LOCK-LEDGER:BEGIN -->" not in ledger_text:
        ref = re.search(r"锁台账见[:：]\s*([^\s|，,（）()」]+)", ledger_text)
        if ref and base_dir:
            cand_raw = ref.group(1)
            base_real = os.path.realpath(base_dir)
            if os.path.isabs(cand_raw):
                return [], [f"CT1-P0A 锁台账路径越界（禁止绝对路径：{cand_raw}）"], []
            cand_real = os.path.realpath(os.path.join(base_real, cand_raw))
            if os.path.commonpath([base_real, cand_real]) != base_real:
                return [], [f"CT1-P0A 锁台账路径越界（禁止跳出项目目录：{cand_raw}）"], []
            if os.path.isfile(cand_real):
                try:
                    ledger_text += "\n" + open(cand_real, encoding="utf-8").read()
                except Exception:
                    pass

    multi = bool(
        re.search(r"投喂单元\s*[2-9]", ledger_text)
        or re.search(r"段\s*[2-9]\s*[·:：]", ledger_text)
        or re.search(r"段\s*[2-9]\s*\(", ledger_text)
    )
    if locks is not None:
        locks["故事板"] = _extract_lock_value(ledger_text, ("故事板",))
    ok, fails, warns = check_locks.audit_text(ledger_text, multi_segment=multi)

    passed, issues, out_warns = [], [], []
    for w in warns:
        out_warns.append("CT1-P0A " + w)

    if not fails:
        lock_cnt = sum(1 for x in ok if x.startswith("L3 "))
        passed.append("CT1-P0A P0A 锁台账凭证核销通过（%d 项锁全部 src=user）" % lock_cnt)
        return passed, issues, out_warns

    if mode == "board-lite":
        for f in fails:
            out_warns.append("CT1-P0A（board-lite 降级告警）" + f)
    else:
        for f in fails:
            issues.append("CT1-P0A " + f)
    return passed, issues, out_warns


def _extract_lock_value(text, aliases):
    """从文本的 [LOCK] 台账行提取指定锁的值（未命中返回空字符串）。"""
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith("[LOCK]"):
            continue
        row = {}
        for part in s[len("[LOCK]"):].split("|"):
            if "=" in part:
                k, v = part.split("=", 1)
                row[k.strip().lower()] = v.strip()
        nm = row.get("name", "")
        if any(nm == a or (len(a) >= 2 and a in nm) for a in aliases):
            return row.get("value", "")
    return ""


def audit_markdown(text, mode="auto", director=None, delivery=None, base_dir=None):
    """仅检查结构指纹；不证明内容正确、逐项完整或语义核销。"""
    if delivery not in (None, "full-project", "agent-bundle", "feed-only"):
        raise ValueError(f"未知交付范围：{delivery}")
    if mode not in ("auto", "full", "board-lite"):
        raise ValueError(f"未知审计模式：{mode}")
    if base_dir and delivery in ("full-project", "agent-bundle", "feed-only") and (
            (Path(base_dir) / "00_分集立项.md").is_file() or "锁台账见：00_分集立项.md" in text):
        return audit_series(base_dir, delivery, director, feed_text=text)
    if delivery == "full-project":
        mode = "full"
    issues = []
    warns = []
    passed = []

    if mode == "auto":
        # Detect whether this is a board-lite single-file doc or a full production archive
        # 2026-10-14 修复（P1 级 · 实测《北境隐王》回归发现）：满配生产档案同样含 P2.5——
        # 旧逻辑「见 P2.5 即 board-lite」会静默跳过 CT1-P0B/P1A/P1B/P1C、CT4-BLK/SBD、CT6-LED 六项，
        # 恰好放走「漏 P1/P3/P5」这类最典型的漏项。改为：检出任一满配阶段标记即按 full 审计，
        # 仅当全文缺失所有满配标记且含 P2.5/看板标记时才降级 board-lite（宁可多查，不可静默漏查）。
        _full_markers = (
            "世界锚卡", "人物锚卡", "表演主档案", "故事板图",
            "连续性台账", "场面调度", "空间坐标系", "场景坐标系",
        )
        _has_full_marker = any(m in text for m in _full_markers) or bool(
            re.search(r"^##\s*P[135]\b", text, re.M) or re.search(r"^###\s*P3-", text, re.M)
        )
        if not _has_full_marker and ("P2.5" in text or ("导演参考块" in text and "【时间轴分镜】" in text)):
            mode = "board-lite"
        else:
            mode = "full"

    # 1. CT1: P0 & P1 anchors and acting profiles
    # ★ 2026-11-25 补实现：CT1-P0A 原为「幽灵项」——契约表第 1 条声明 P0A 有效立项与凭证，
    #   但全文件只有声明、没有一行实现代码，于是「执行者自己写一张锁表就 PASS」。
    #   用户连续三次追责「强制锁未弹卡、按默认值代填」的根因即在于此。现改由 check_locks.py 硬核销。
    locks = {}
    _p0a_p, _p0a_i, _p0a_w = _audit_p0a_locks(text, mode, base_dir, locks)
    board = locks.get("故事板", "")
    passed.extend(_p0a_p)
    issues.extend(_p0a_i)
    warns.extend(_p0a_w)

    if mode == "full":
        if "情绪锚点表" in text and re.search(r"E0[1-9]|E1[0-5]", text) and "80%" in text:
            passed.append("CT1-P0B P0B《情绪锚点表》（含情境ID与80/15/5机位锁）在位")
        else:
            issues.append("CT1-P0B 缺失 P0B《情绪锚点表》（须含情境 ID E01~E15 与 80/15/5 机位锁，权威见 sd-decision-engine）")

        if "世界锚卡" in text and "人物锚卡" in text and "身份外观三件套" in text:
            passed.append("CT1-P1A P1《世界锚卡》与《人物锚卡》（含身份外观三件套）在位")
        else:
            issues.append("CT1-P1A 缺失 P1《世界锚卡》或《人物锚卡》（须含年龄锚/体型锚/身份外观三件套，权威见 story-bible-and-ip.md §1.11）")

        if ("角色表演" in text or "表演主档案" in text or "表演档案" in text) and "然而，当" in text:
            passed.append("CT1-P1C 《角色表演主档案》（含 Voice 声线锁与「然而，当…」破功句）在位")
        else:
            issues.append("CT1-P1C 缺失《角色表演主档案》或漏写「然而，当…」破功句（权威见 acting-direction.md）")

    # 2. CT2: P2 / P2.5 Asset Prompts — strictly block sketchy 1-line summaries!
    # 2026-10-14 修复（P2 级）：指纹匹配统一做空白归一化（_tn=去全半角空白 / _tnl=再转小写），
    # 「全图共 4 格 / 3×3 九宫格 / 45° 侧视图 / Voice Description」等空格与大小写变体不再误杀，
    # 与 CHR 检查原有的双变体口径对齐（SCN/PRP 此前只认单一带空格写法，口径不一）。
    _tn = re.sub(r"[\s\u3000]+", "", text)
    _tnl = _tn.lower()
    _is_m0_pure = bool(re.search(r"素材形态\s*[:：]\s*M0\b", text)) and not re.search(r"图\s*\d+", text)
    if _is_m0_pure:
        passed.append("CT2-M0 纯提示词形态（M0 · 无图号）豁免资产出图提示词")
    else:
      inherited = set()
      if re.search(r"\|\s*处理\s*\|\s*母版\s*\|", text):
          import check_asset_blocks as assets
          failures, inherited, _, _ = assets.check_asset_routes(text, assets.split_blocks(text))
          issues.extend("CT2-REF " + msg for msg in failures)
      has_chr_template = (
          (
              "全图共4格" in _tn
              and ("无脸全身" in _tn or "featurelessface" in _tnl)
              and "五官10项" in _tn
              and ("voicedescription" in _tnl or "图底音色速览标签" in _tn)
          )
          or (
              "八格拼版" in _tn
              and ("面部标记" in _tn or "五官10项" in _tn)
              and ("声线锚定" in _tn or "voicedescription" in _tnl)
          )
      )
      if "chr" in inherited:
          passed.append("CT2-CHR 按复用与变体清单核对，无新建模板")
      elif has_chr_template:
          passed.append("CT2-CHR 角色四格无脸立绘提示词命中结构指纹（4格/无脸全身/五官10项/Voice标签；不证明模板完整性）")
      else:
          issues.append(
              "CT2-CHR 角色资产提示词未按权威模板展开（疑似简笔糊弄版！）——必须回读 "
              "`sd-asset-engine/references/character-portrait-templates.md`，写出「全图共 4 格 + ①面部特写唯一清晰脸 + "
              "②③④无脸全身(featureless face,含头含鞋) + 身份外观三件套 + 五官10项锁定 + 图底声纹锚 + Voice Description 英文标签 + 负向词」"
              "；若资产已拆册交付，请在本稿写明「资产另册：{文件名}」"
          )

      _scn_lock = _extract_lock_value(text, ("场景方案", "场景站位方案", "场景站位"))
      _is_scn_single_lock = any(k in _scn_lock for k in ("正常单场景", "正常场景", "单场景", "不带白模", "纯场景"))
      _is_scn_fused_lock = any(k in _scn_lock for k in ("融合", "二合一", "C++", "单张实景"))

      has_scn_grid = (
          ("场景母版" in _tn or "无人空镜基准图" in _tn or "五宫格" in _tn)
          and (
              "五宫格摄影机矩阵" in _tn
              or ("五宫格" in _tn and "参考场景锁定模式" in _tn)
              or "九宫格摄影机矩阵" in _tn
              or ("3×3九宫格" in _tn and "参考场景锁定模式" in _tn)
          )
          and ("标注降级条款" in _tn or "画面纯净要求" in _tn or "对照表" in _tn)
      )
      has_scn_single = (
          ("正常单场景" in _tn or "单场景图" in _tn or "实拍空镜" in _tn or "场景母版" in _tn or "无人空镜基准图" in _tn)
          and ("16:9" in _tn)
          and ("空镜" in _tn or "无人" in _tn or "实拍" in _tn)
      )
      has_scn_fused = (
          ("融合图" in _tn or "等轴测彩棋" in _tn or "彩棋单图" in _tn or "实景45°等轴测" in _tn)
          and ("16:9" in _tn)
      )

      if _is_scn_single_lock:
          has_scn_template = has_scn_single
          _scn_pass_msg = "CT2-SCN 场景资产按锁 7「① 正常单场景图」命中 16:9 完整实拍空镜指纹"
      elif _is_scn_fused_lock:
          has_scn_template = has_scn_fused or has_scn_grid
          _scn_pass_msg = "CT2-SCN 场景资产按锁 7「③ 五宫格与白模融合图」命中结构指纹"
      else:
          has_scn_template = has_scn_grid or has_scn_single or has_scn_fused
          _scn_pass_msg = "CT2-SCN 场景资产提示词命中权威模板结构指纹（不证明模板完整性）"

      if "scn" in inherited:
          passed.append("CT2-SCN 按复用与变体清单核对，无新建模板")
      elif has_scn_template:
          passed.append(_scn_pass_msg)
      else:
          issues.append(
              "CT2-SCN 场景资产提示词未按锁 7 选定方案的权威模板展开——请回读 "
              "`sd-asset-engine/references/scene-grid-template.md`："
              "①正常单场景图按 §10.0 输出单张 16:9 完整实拍空镜；"
              "②五宫格+白模输出五宫格 8 字段+3D彩棋白模；"
              "③融合图输出 16:9 实景45°等轴测彩棋单图。"
              "若资产已拆册交付，请在本稿写明「资产另册：{文件名}」"
          )

      has_prp_template = (
          ("道具设定图" in _tn or "道具提示词" in _tn or "道具四格" in _tn or "道具设定板" in _tn)
          and ("单体静物" in _tn or "单张" in _tn or "正面视图" in _tn and "45°侧视图" in _tn and "俯视图" in _tn)
          and ("禁止手持" in _tn or "不出现人物、人手" in _tn)
      )
      if "prp" in inherited:
          passed.append("CT2-PRP 按复用与变体清单核对，无新建模板")
      elif has_prp_template:
          passed.append("CT2-PRP 道具设定图提示词命中结构指纹（默认单张单体静物或按需4格；不证明模板完整性）")
      else:
          issues.append(
              "CT2-PRP 道具资产提示词未按权威模板展开（疑似简笔糊弄版或缺失！）——必须回读 "
              "`sd-asset-engine/references/prop-template.md`，写出「道具设定图 + 16:9 单张纯净单体静物（一物一图·默认）或复杂机关4格（正面/45°侧/俯视/特写）+ 禁止手持展示 + negative prompt」"
              "；若资产已拆册交付，请在本稿写明「资产另册：{文件名}」"
          )

    # 3. CT3: Style-Bible canonical verification
    detected_card = director
    if not detected_card:
        m_card = re.search(r"(?:导演卡|风格卡|I\s*锁)[^\n]{0,30}?\b(0[1-9]|1[0-9]|2[0-4])\b", text)
        if m_card:
            detected_card = m_card.group(1)
        else:
            for k, v in CANONICAL_DIRECTOR_CARDS.items():
                if v["name"] in text:
                    detected_card = k
                    break
    if detected_card:
        d_key = str(detected_card).strip().zfill(2) if str(detected_card).strip().isdigit() else str(detected_card).strip()
        for k, v in CANONICAL_DIRECTOR_CARDS.items():
            if d_key == k or d_key in v["name"] or v["name"] in d_key:
                hits = [kw for kw in v["keywords"] if kw in text]
                if len(hits) >= 2:
                    passed.append(f"CT3-STY I 锁画风命中 style-bible 结构指纹（非语义核销） [{k} {v['name']}] 正主槽位词 {hits[:4]}")
                else:
                    issues.append(
                        f"CT3-STY I 锁画风疑似手搓近似词：检测到导演卡 [{k} {v['name']}]，但正文未命中 style-bible 正主槽位指纹词 "
                        f"{v['keywords']}（仅命中 {hits}）——严禁凭常识手搓风格词，必须从 `director-param-library.md` / `style-prefix-blocks.md` 取正主！"
                    )
                break

    # 4. CT4: P3 Blocking, Storyboard Sheet CLEAN_GRID & Graphical Delivery Checklist
    if mode == "full":
        if any(key in text for key in ("场景空间设定档案", "场景坐标系", "空间坐标系")) and "权力几何" in text:
            passed.append("CT4-BLK P3 场面调度层（空间依据 + 权力几何）在位")
        else:
            issues.append("CT4-BLK 缺失 P3 场面调度层（须关联场景空间设定档案并记录权力几何，权威见 blocking-direction.md）")

        if ("【无文字故事板】" in text and "图形化交付清单" in text
                and re.search(r"第\s*1\s*格[：:]", text)):
            passed.append("CT4-SBD P3 无文字故事板与图形化交付清单在位")
        else:
            issues.append("CT4-SBD 缺 P3 CLEAN_GRID 无文字故事板逐格提示词或图形化交付清单")
        if "+技术标注" in board and "TECHNICAL_ANNOTATED" not in text:
            issues.append("CT4-SBD 缺已选技术标注版")

    # 5. CT5: P4 Feed blocks & segment boundary table
    if "【时间轴分镜】" in text and "【站位声明】" in text:
        passed.append("CT5-P4F P4 七段式投喂提示词主体在位")
    else:
        issues.append("CT5-P4F 缺失 P4 七段式投喂提示词主体")

    # 5b. 预演独立核销，旧二选一只控制预演。
    if "+黑白预演" in board or board.startswith(("①", "需要")):
        attached = "预演故事板" in text and "本段要验" in text
        if base_dir and "[预演故事板](故事板/预演故事板.md)" in text:
            target = os.path.join(base_dir, "故事板", "预演故事板.md")
            if os.path.isfile(target) and os.path.realpath(target) == os.path.join(os.path.realpath(base_dir), "故事板", "预演故事板.md"):
                with open(target, encoding="utf-8") as f:
                    attached |= "本段要验" in f.read()
        if base_dir:
            for name in re.findall(r"^([^/\\:\r\n]+-预演故事板\.md)$", text, re.M):
                path = os.path.join(base_dir, name)
                if os.path.isfile(path) and not os.path.islink(path):
                    try:
                        with open(path, encoding="utf-8") as f:
                            attached |= "本段要验" in f.read()
                    except (OSError, UnicodeError):
                        issues.append("CT5-P45 无法读取预演附件")
        if attached:
            passed.append("CT5-P45 已附所选黑白预演")
        else:
            issues.append("CT5-P45 缺已选黑白预演内容或同目录附件")
    if board.startswith("CLEAN_GRID"):
        if re.findall(r"^> 故事板投喂：(.*)$", text, re.M) != [board.split("；")[-1]]:
            issues.append("CT5-SBD 故事板投喂方式缺失或与第8项不一致")
        count = text.count("【时间轴分镜】")
        cuts = re.findall(r"^> 段(\d+)动作衔接：(真实尾帧|换机位硬切|非连续（[^（）\n]+）)$", text, re.M)
        if sorted(int(n) for n, _ in cuts) != list(range(2, count+1)):
            issues.append("CT5-SBD 每个切点须登记一次视频切法")
        if delivery != "feed-only":
            if text.count("【无文字故事板】") != count or not count:
                issues.append("CT5-SBD 每段须有一张 CLEAN_GRID")

    # 6. CT6: P5 M1 Wiring Table & Continuity Ledger
    # 2026-10-14 修复（P2 级）：「只控制什么」放宽为「控制什么+不控制什么」等价变体
    # （「只控制什么」是「控制什么」的超集串，权威正主写法仍优先命中，不再因少一个「只」字误杀）。
    if "素材接线单" in text and "控制什么" in text and "不控制什么" in text:
        passed.append("CT6-WIR M1《素材接线单》（含只控制什么/不控制什么）在位")
    elif "M0" not in text[:400]:
        issues.append("CT6-WIR 缺失 M1《素材接线单》（须含图号、引用段落、只控制什么、不控制什么，权威见 asset-delivery-modes.md）")

    if mode == "full":
        if ("连续性台账" in text or "Continuity Ledger" in text) and "SET_STATE" in text:
            passed.append("CT6-LED P5《跨镜连续性台账（Continuity Ledger）》在位")
        else:
            issues.append("CT6-LED 缺失 P5《跨镜连续性台账（Continuity Ledger）》（须逐段登记 SET_STATE / CHAR_STATE / 道具落点 / 出口帧，权威见 continuity-ledger.md）")

    # 精简交付只核对其承诺范围，不要求 P0/P1/P3/P5 全项目档案。
    if delivery in ("feed-only", "agent-bundle"):
        prefixes = tuple(item.code for item in contracts(delivery) if item.code != "CT1-P0A")   # CT5- 前缀已含 CT5-P4F 与 CT5-P45
        if delivery == "feed-only" and not _asset_elsewhere(text):
            # ★P2：投喂单元的正文按 SKILL L141 必须含资产提示词；未声明"资产另册"就照核 CT2。
            #   旧行为把 CT2 一并过滤 → 「只交投喂稿」永远 PASS（2026-10-22 实测漏出资产层）。
            prefixes += ("CT2-",)
        if "锁台账见：00_分集立项.md" in text:
            prefixes += ("CT1-P0A",)
        issues = [item for item in issues if item.startswith(prefixes)]
        warns = [item for item in warns if item.startswith(prefixes)]
        passed = [item for item in passed if item.startswith(prefixes)]
    return issues, warns, passed


def _self_test():
    assert _space_projection("西侧朝东") == "北左南右"
    assert _space_projection("东北侧朝西南") == "东南左西北右"
    assert _space_points("甲(0,0,0)；乙(1,-1,0.5)", "测试")["乙"][2] == 0.5
    for bad in ("甲(0,0,0)；甲(1,1,1)", "甲(0,0)；乙(1,1,1)"):
        try:
            _space_points(bad, "测试")
        except ValueError:
            continue
        raise AssertionError(bad)
    assert not contract_errors(CONTRACT_ITEMS_FULL), contract_errors(CONTRACT_ITEMS_FULL)
    # 1. Verify init checklist generation works
    from io import StringIO
    old_stdout = sys.stdout
    buf = StringIO()
    sys.stdout = buf
    try:
        print_init_checklist("full", "09")
    finally:
        sys.stdout = old_stdout
    out = buf.getvalue()
    assert "CT2-CHR" in out and "冷峻暗黑武侠实拍" in out, "init checklist self-test failed"

    # 2. Verify full compliant sample passes 0 issues
    #    ★ 2026-11-25：compliant 样本必须带锁台账，否则 CT1-P0A 会（正确地）判 FAIL
    if SCRIPT_DIR not in sys.path:
        sys.path.insert(0, SCRIPT_DIR)
    import check_locks as _cl
    _ledger = "\n" + _cl.TEMPLATE.replace("YYYY-MM-DDTHH:MM", "2026-11-25T14:20") + "\n"
    compliant_sample = (
        "素材形态：M1\n情绪锚点表 E04 80%\n世界锚卡 人物锚卡 身份外观三件套\n"
        "角色表演主档案 然而，当\n"
        "全图共 4 格 无脸全身 featureless face 五官 10 项 Voice Description\n"
        "场景母版 九宫格摄影机矩阵 3×3 九宫格 参考场景锁定模式 标注降级条款\n"
        "道具设定图 正面视图 45° 侧视图 俯视图 禁止手持\n"
        "场景坐标系 权力几何 故事板图 【无文字故事板】第1格：起势 图形化交付清单\n> 故事板投喂：自动关联\n"
        "【站位声明】 【时间轴分镜】\n"
        "素材接线单 只控制什么 不控制什么 连续性台账 SET_STATE\n"
        + _ledger
    )
    iss, _, pas = audit_markdown(compliant_sample, mode="full")
    assert not iss and len(pas) >= 8, f"compliant sample should pass, got {iss}"

    for value, code in (("CLEAN_GRID+黑白预演；", "CT5-P45"), ("CLEAN_GRID+技术标注；", "CT4-SBD")):
        case = compliant_sample.replace("CLEAN_GRID；", value)
        assert any(x.startswith(code) for x in audit_markdown(case, mode="full")[0])
    legacy = compliant_sample.replace("CLEAN_GRID；仅提示词；自动关联", "②暂不需要")
    assert any(x.startswith("CT4-SBD") for x in audit_markdown(legacy.replace("【无文字故事板】", ""), mode="full")[0])
    assert not audit_markdown(legacy, mode="full")[0]

    # 3. Verify sketchy / incomplete sample is caught on CT1, CT2, CT3, CT4, CT6
    sketchy_sample = (
        "# 某剧分镜看板\n"
        "影调美术卡：09 冷峻暗黑武侠实拍\n"
        "## P2.5 资产提示词\n- 霍擎：50岁，穿绯袍。\n"
        "【站位声明】@霍擎（画面左）\n【时间轴分镜】\n"
    )
    iss2, _, _ = audit_markdown(sketchy_sample, mode="full", director="09")
    codes = " ".join(iss2)
    for req_code in ("CT1-P0B", "CT2-CHR", "CT2-SCN", "CT2-PRP", "CT3-STY", "CT4-SBD", "CT6-WIR", "CT6-LED"):
        assert req_code in codes, f"sketchy sample should trigger {req_code}, got {iss2}"

    print("[+] audit_contract.py self-test PASSED")
    return 0


def main():
    ap = argparse.ArgumentParser(description="全流程交付契约与权威源核销器")
    ap.add_argument("file", nargs="?", help="待核销的 Markdown 稿件路径")
    ap.add_argument("--init", action="store_true", help="查看通用契约定义")
    ap.add_argument("--mode", default="auto", choices=["auto", "full", "board-lite"], help="交付模式")
    ap.add_argument("--director", default=None, help="锁定的导演卡编号或姓名（01 至 24 或当前影调卡名）")
    ap.add_argument("--delivery", choices=["full-project", "agent-bundle", "feed-only", "p3"],
                    help="结构指纹范围：全项目 / 资产加投喂与接线 / 仅投喂与接线；省略保留旧模式")
    ap.add_argument("--self-test", action="store_true", help="运行内置自测")
    args = ap.parse_args()

    if args.self_test:
        sys.exit(_self_test())

    if args.init or not args.file:
        print_init_checklist(mode="full" if args.mode == "auto" or args.delivery == "full-project" else args.mode,
                             director=args.director, delivery=args.delivery)
        sys.exit(0)

    if not os.path.isfile(args.file):
        print(f"[-] 文件不存在: {args.file}", file=sys.stderr)
        sys.exit(2)

    target = Path(args.file).absolute()
    if args.delivery == "full-project" and target.with_name("00_分集立项.md").exists() and target.name != "04_分镜投喂提示词.md":
        ap.error("分集 full-project 须指定 04_分镜投喂提示词.md")
    if args.delivery == "p3":
        if target.name != "03_导演分镜.md":
            ap.error("P3 须指定 03_导演分镜.md")
        issues, warns, passed = audit_series(target.parent, "p3")
    elif target.name == "04_分镜投喂提示词.md" and (target.with_name("00_分集立项.md").exists()
            or "锁台账见：00_分集立项.md" in target.read_text(encoding="utf-8-sig")):
        args.delivery = args.delivery or "agent-bundle"
        issues, warns, passed = audit_series(target.parent, args.delivery, args.director)
    else:
        with open(args.file, "r", encoding="utf-8") as f:
            txt = f.read()
        if "[分集接线单](" in txt or str(args.file).endswith(("02_素材接线单.md", "04_分镜投喂提示词.md")):
            try:
                from check_locks import feed_config
                feed_config(args.file, txt)
                from episode_assets import resolve_episode
                txt = resolve_episode(args.file, txt)
            except (ValueError, OSError) as error:
                print(f"[-] {error}")
                sys.exit(1)

        # ★审计补丁P1/V9.0.0：CLI 自动识别「投喂单元」与「干净交付主档（agent-bundle）」
        #   1) 剔除「资产另册：...」声明行后再检测正文中是否真含资产模板段，防止「资产另册：03_资产提示词.md」误触发 full-project；
        #   2) 若稿件按 C·补 规范只含「资产提示词 + 投喂提示词」而不含内部工作档案（世界锚卡/情绪锚点表/表演主档案），
        #      自动按 agent-bundle 核销，避免与「内部档案不进交付主档」规则互相打架。
        _txt_no_sidecar = re.sub(r"(?m)^.*资产另册[：:].*$", "", txt)
        if args.delivery is None and (txt.count("【画幅风格】") >= 1):
            _has_asset_sec = bool(re.search(
                r"资产提示词|角色四格板|八格拼版|场景母版|单场景图|五宫格提示词|九宫格提示词", _txt_no_sidecar))
            _has_internal_sec = bool(re.search(r"世界锚卡|人物锚卡|情绪锚点表|角色表演主档案", _txt_no_sidecar))
            if not _has_asset_sec:
                args.delivery = "feed-only"
                print("[i] 识别为「投喂单元」（≥1 组七段式、正文无资产模板段）→ 按 feed-only 核销（核 CT5-/CT6-WIR；"
                      "已写「资产另册」自动豁免 CT2）；要做全项目核销请显式加 --delivery full-project")
            elif not _has_internal_sec:
                args.delivery = "agent-bundle"
                print("[i] 识别为「标准交付主档（资产+投喂，不含内部工作档案）」→ 按 agent-bundle 核销（核 CT2/CT5/CT6-WIR）；"
                      "要做全项目内部档案核销请显式加 --delivery full-project")
        issues, warns, passed = audit_markdown(txt, mode=args.mode, director=args.director, delivery=args.delivery,
                                               base_dir=os.path.dirname(os.path.abspath(args.file)))
    print(f"=== 📋 全流程交付契约核销报告 ({os.path.basename(args.file)} | scope={args.delivery or args.mode}) ===")
    for p in passed:
        print(f"  [PASS] {p}")
    for w in warns:
        print(f"  [SKIP] {w}" if w.endswith(" 不适用") else f"  [WARN] {w}")
    for i in issues:
        print(f"  [FAIL] {i}")
    if issues:
        print(f"\n[-] 交付契约未通过：共 {len(issues)} 项契约/权威源缺失！严禁把 validate_prompt 格式全绿当成任务完成！")
        sys.exit(1)
    print(f"\n[+] 交付契约结构指纹检查通过（共 {len(passed)} 项；不代表语义核销、模板完整或全流程完成）")
    sys.exit(0)


if __name__ == "__main__":
    main()
