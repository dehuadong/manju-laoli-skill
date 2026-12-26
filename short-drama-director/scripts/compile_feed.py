#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
compile_feed.py · P4 投喂提示词自动装配编译器（AI 写戏 · 脚本封装）
设计动机：
  在 P4 阶段让大模型手工拼装七段式，极易漏写「Voice 声线锁」「年龄锚/三件套」「CHAR_STATE 偏离替换语」
  「末镜接口余量 0.5s（D锁①） / 末 0.5s 稳停定格（D锁②）」或「M1 素材接线单」。
  本编译器读取 project_state.json，自动将结构化分镜编译为 100% 符合 C1~C30 与六道闸门的七段式投喂稿。
用法：
  python3 scripts/compile_feed.py --state project_state.json [--out feed.md]
  python3 scripts/compile_feed.py --self-test
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import sd_core


# ★P9 修（C33 缺口）：焦段是镜行**头**的元数据槽，不是镜行正文的「相机说明书废话」。
#   C20m 禁的是正文里写「焦平面死锁面部无漂移 / 浅景深阴影侧取景」这类理论废话；
#   C33 要求每个镜头标注焦段。两码作用域不同（头 vs 正文），此前编译器把两者混为一谈，
#   导致所有产物每镜必报 C33。本表照抄 `sd-storyboard-engine/references/short-drama-camera-system.md` §二。
_FOCAL_RULES = [
    # (匹配词, 兜底焦段) —— 按景别从紧到松匹配，先中近景再中景，避免「中景」吃掉「中近景」
    ("大特写", "100mm"), ("特写", "85mm"), ("中近景", "85mm"),
    ("近景", "85mm"), ("中景", "50mm"), ("全景", "35mm"),
    ("远景", "28mm"), ("大全景", "24mm"), ("空镜", "35mm"),
]
_FOCAL_RE = re.compile(r"\d{1,3}\s*(?:-\s*\d{1,3})?\s*mm|1\s*:\s*1|鱼眼|微距", re.I)


def _ensure_focal(spec, fallback="35mm"):
    """spec 缺焦段时按景别补齐，插入位置固定为「景别 · 焦段 · 角度 · 运镜」——
    焦段是景别的直接属性，插在末尾会读成运镜的修饰语。已有焦段则原样返回（尊重作者判断）。"""
    if not spec:
        spec = "中景 · 平视 · 固定"
    if _FOCAL_RE.search(spec):
        return spec
    fl = fallback
    for kw, f in _FOCAL_RULES:
        if kw in spec:
            fl = f
            break
    parts = [p.strip() for p in spec.split("·") if p.strip()]
    if parts:
        return " · ".join([parts[0], fl] + parts[1:])
    return f"中景 · {fl} · 平视 · 固定"


def _is_crowd_class_c(seg, seg_type=""):
    """C 类判定（crowd-behavior-direction.md §2.1）：密闭双人 / 打戏 / 纯特写 / 声明无人。
    C 类段必须显式写 `除 @XX 外无其他人物`，且机检只查这一句（C40d），不查群像事务。"""
    blob = f"{seg_type} {seg.get('type','')} {seg.get('note','')} {seg.get('sfx_summary','')}"
    if re.search(r"打斗|打戏|动作段|战斗|对决|格斗|冲突动作", blob):
        return True
    if re.search(r"四下无人|空无一人|无人|密室|密闭|独处", blob):
        return True
    shots = seg.get("shots", [])
    if shots and all(("特写" in (s.get("spec") or "")) for s in shots):
        return True
    # 密闭双人：仅两名角色且无群像字段
    chars = re.findall(r"@([^\s（(；;、,]+)", " ".join(seg.get("standing", [])))
    if len(set(chars)) == 2 and not seg.get("crowd"):
        return True
    return False


def _orientation_word(aspect):
    """画幅 → 朝向词。★P11 新增（2026-10-24）。

    病根：旧版把「横屏」写死在【画幅风格】模板里 —— `f"【画幅风格】{aspect} 横屏，…"`。
    于是选 9:16（竖屏短剧的主用画幅）编出来是 **「9:16 横屏」**：一条自相矛盾的指令，
    而且它出现在**每段第一行**，是模型读到的第一个画幅信号。
    （实测：`--aspect` 并不存在，画幅来自 `state["locks"]["aspect"]`，所以这个错误
     对每一个竖屏项目都成立，只是没人把产物读回来验一遍。）
    """
    try:
        w, h = [float(x) for x in re.split(r"\s*[:：]\s*", str(aspect))[:2]]
    except Exception:
        return "横屏"
    if h > w:
        return "竖屏"
    if w / h >= 2.2:
        return "宽银幕"
    return "横屏"


def visible_shots(shots):
    return [(num, start, stop, visible_action(line)) for num, start, stop, line in shots]


def visible_action(text):
    """只转换调度说明。发声拍、引号内原话、声音及背景保持原样。"""
    action, sep, tail = text.partition("背景：")
    action, sound, audio = action.partition("声音：")
    parts = re.split(r'(\{[^{}]*\}|“[^”]*”|"[^"]*")', action)
    distance = r"(?:\d+(?:\.\d+)?|[一二两三四五六七八九十]+)米半?"
    for i in range(0, len(parts), 2):
        s = re.sub(r"，?机位侧=[东西南北]+侧朝[东西南北]+；画框映射=[东西南北]+左[东西南北]+右。", "。", parts[i])
        s = re.sub("高出" + distance + "的", "较高处的", s)
        s = re.sub(r"(自画[左右][^，。]{0,6}?)向([左右])上坡", r"\1沿脚下的路向\2上坡", s)
        s = re.sub("以[东西南北]" + distance + "的", "附近的", s)
        parts[i] = re.sub(r"(在[\u4e00-\u9fff]{1,4}[东西南北])" + distance + "处", r"\1侧", s)
    return "".join(parts) + sound + audio + sep + tail


def inline_action(action, dialogue, duration):
    """预排多拍直接保留。独立的单句 dialogue 默认与本镜动作同时起声。"""
    dlg = (dialogue or "无").strip("。 ")
    if not dlg or dlg == "无":
        return action
    if "{" in action:
        raise ValueError("action 已含内联拍，不能重复传 dialogue")
    if dlg.startswith("台词："):
        dlg = dlg[3:].strip()
    if dlg.startswith("【") and dlg.endswith("】"):
        dlg = dlg[1:-1].strip()
    if dlg.startswith("{") and dlg.endswith("}"):
        dlg = dlg[1:-1].strip()
    if re.search(r"[{}]|】\s*【", dlg):
        raise ValueError("多句对白请在 action 内逐拍编排")
    prefix = "画面主体：" if action.startswith("画面主体：") else ""
    return f"{prefix}0-{duration:g}s{{{dlg}}} {action[len(prefix):]}"


def compile_project_to_feed(state):
    locks = state.get("locks", {})
    mode = locks.get("asset_mode", "M1").upper()
    aspect = locks.get("aspect")
    model = locks.get("model")
    seam = str(locks.get("seam", ""))
    if model not in ("2.0", "2.5", "2.6"):
        raise ValueError("编译器仅支持显式锁定 model=2.0/2.5/2.6")
    if not aspect or not re.fullmatch(r"[1-9]\d*[:：][1-9]\d*", str(aspect)):
        raise ValueError("必须显式锁定有效 aspect，例如 16:9")
    if seam not in ("1", "2", "3", "4"):
        raise ValueError("必须显式锁定 seam=1/2/3/4，不代选 D 锁")
    style_card = locks.get("style_card", "电影级写实质感")
    wa = state.get("world_anchor", {})
    era = wa.get("era_anchor", "现代")
    receipt = state.get("receipt", {})
    plugins = receipt.get("active_plugins", ["sd-storyboard-engine", "sd-feed-engine"])
    read_refs = receipt.get("read_refs", ["model-adapters.md", "segment-splicing.md"])
    fps = receipt.get("fingerprints", ["【默认镜头策略】"])

    out_lines = [
        f"> 模型锁：{model}；画幅锁：{aspect}；D 锁：{seam}",
        f"> 素材形态：{mode}",
        f"> 激活外挂：{' + '.join(plugins)}",
        f"> 已读子库：{' / '.join(read_refs)}",
        f"> 本段调用外挂指纹：{'｜'.join(fps)}",
        "",
    ]

    # ★P9 修（CT2 缺口）：M1/M2 形态下资产由 P2 另册交付，投喂稿只做接线。
    #   但 audit_contract.py 的 CT2-CHR/SCN/PRP 只认稿内写了「资产另册：…」才豁免，
    #   编译器此前从不写 → 它自己产的 M1 稿必然 CT2 三条 FAIL ——链在自己包的门口断掉。
    #   这里按素材形态自动补声明；文件名可由 receipt.asset_book 指定。
    _asset_book = receipt.get("asset_book", "")
    if not _asset_book and mode in ("M1", "M2"):
        _asset_book = "P2-资产提示词.md"
    if _asset_book:
        out_lines.insert(-1, f"> 资产另册：{_asset_book}（角色四格/场景母版+五宫格/道具四格由 P2 另册交付，本稿只做接线）")

    chars = state.get("characters", {})
    scenes = state.get("scenes", {})
    props = state.get("props", {})
    segments = state.get("segments", [])
    total_segs = max(len(segments), 1)
    def token(item, name):
        code = item.get("id", "").lower()
        if not re.fullmatch(r"(?:scn|chr|prp)-[0-9]+", code):
            raise ValueError(f"{name} 缺可解析的全剧素材编号")
        kind, serial = code.split("-")
        return f"@{kind}-{int(serial):03d}-图{item['fig_no']}-{name} "

    used_figs = []

    for idx, seg in enumerate(segments, 1):
        sid = seg.get("seg_id", f"段{idx}")
        seg_type = seg.get("segment_type", "对话戏")
        scn_name = seg.get("scene", "")
        scn = scenes.get(scn_name, {})
        scn_fig = scn.get("fig_no")
        if any(k in scn.get("view", "") for k in ("五宫格", "轴测", "俯视规划", "融合规划")):
            scn_fig = None
        if mode != "M0" and scn_fig:
            used_figs.append((scn_fig, f"场景·{scn_name}", "锁定空间几何、建筑材质与主光源方向", "不控制人物站位与动作"))
            scn_tag = f"参考{token(scn, scn_name)}锁定空间布局和材质。"
        else:
            scn_tag = f"{scn_name}（{scn.get('set_states', {}).get('default', '')}；{scn.get('media_layer', '')}）"
        # ★时段光影基准（2026-10-15 · model-adapters §5.0.5b）：场景资产立唯一光影基准，镜行只写增量
        _lt = scn.get("lighting", "")
        if _lt:
            scn_tag += f"；时段光影：{_lt}"

        # 组装【核心人物】（自动注入年龄锚 + 三件套 + Voice 声线锁 + CHAR_STATE 脱离替换语）
        cast_parts = []
        for cname, cinfo in chars.items():
            cfig = cinfo.get("fig_no")
            age = cinfo.get("age_anchor", "")
            body = cinfo.get("body_anchor", "")
            look = cinfo.get("look_3piece", "")
            vlock = cinfo.get("voice_lock", "")
            # 检查本段是否有 CHAR_STATE 脱离声明
            dev_clauses = []
            for _k, st_v in (cinfo.get("char_states") or {}).items():
                item = st_v.get("item", "")
                act = st_v.get("action", "")
                cons = st_v.get("consequence", "")
                if item:
                    dev_clauses.append(
                        f"⚠️资产状态偏离声明：本段{cname}{act}（{cons}），关于「{item}」的佩戴状态以本段提示词为准，覆盖角色参考图"
                    )
            dev_str = "；" + "；".join(dev_clauses) if dev_clauses else ""
            if mode != "M0" and cfig:
                used_figs.append((cfig, f"角色·{cname}", f"锁定{cname}面部五官、头身比与基础服装形制", "不控制本段动作姿态与已声明偏离的配饰状态"))
                cast_parts.append(
                    f"{cname}参考{token(cinfo, cname)}{look}（声线锁：{vlock}{dev_str}）"
                )
            else:
                cast_parts.append(
                    f"@{cname}：{age}，{body}，{look}（同一张脸跨镜锁定），声线锁：{vlock}{dev_str}"
                )

        # 组装道具锚点（如有）
        for pname, pinfo in props.items():
            pfig = pinfo.get("fig_no")
            mdesc = pinfo.get("material_desc", "")
            if mode != "M0" and pfig:
                used_figs.append((pfig, f"道具·{pname}", f"锁定{pname}外观形制与材质", "不控制持握人物与运动轨迹"))
                scn_tag += f"；参考{token(pinfo, pname)}锁定{mdesc or pname}形制。"
            else:
                scn_tag += f"；@PRP-{pname}（{mdesc}）"

        standing_str = "；".join(seg.get("standing", []))
        standing_str = re.sub(r"(?:^|[ |；\n]+)(?:机位侧|固定可见锚|画框映射)=[^|；\n]*", "", standing_str).strip(" ；|")
        if not standing_str and seg.get("standing"):
            raise ValueError("请提供首帧人物位置或空镜可见景物")
        # ★P9 修（C40d 缺口）：C 类段必须显式写「除 @X 外无其他人物」——
        #   crowd-behavior-direction.md §2.1 原文：C 类（密闭双人/打戏/纯特写/声明无人）
        #   「必须写」这句，且机检对 C 类只查这一句声明。此前编译器从不写，
        #   于是它自己产的每一段打戏稿都必然踩 C40d「群像开关沉默」。
        #   A/B 类反过来禁写（同一事务派了人又说没人 = 自相矛盾指令，模型二选一必崩一边）。
        _c_decl = ""
        if _is_crowd_class_c(seg, seg_type):
            _names = [n for n in re.findall(r"@([^\s（(；;、,]+)", standing_str)]
            if _names:
                _c_decl = f"；{('、'.join('@' + n for n in _names))} 之外无其他人物"
            else:
                _c_decl = "；画面内无其他人物"
        shots = seg.get("shots", [])
        shot_lines = []
        for s_i, sh in enumerate(shots):
            no = sh.get("no", s_i + 1)
            st_t = int(sh.get("start", 0))
            ed_t = int(sh.get("end", st_t + 4))
            t_str = f"{st_t // 60:02d}:{st_t % 60:02d}-{ed_t // 60:02d}:{ed_t % 60:02d}"
            spec = _ensure_focal(sh.get("spec", "中景 · 平视 · 固定"))
            act = sh.get("action", "").rstrip("。； ")
            act = inline_action(act, sh.get("dialogue"), ed_t - st_t)
            # 遵循 C20m 铁律：镜行正文严禁默认塞入「85mm F1.4极浅景深阴影侧取景（焦平面全程死锁面部无漂移）/ 10-15厘米 / 极细微规律呼吸式微动」等摄影机说明书废话，100% 留给人物与道具纯物理动作
            opt_lock = sh.get("optics_and_camera_lock", "").strip("。； ")
            if opt_lock and opt_lock not in act:
                act += f"；{opt_lock}"
            # 末镜按 D 锁收口：D锁①换机位硬切直接演满到末帧硬切（严禁写 0.5s 接口余量或定格防拖慢僵直）；仅 D锁②写末 0.5s 稳停定格
            if s_i == len(shots) - 1 and "空镜" not in act:
                if seam == "2" and "定格" not in act and "稳停" not in act:
                    settle_t = max(st_t, ed_t - 1.0)
                    act += f"；第 {settle_t:g} 秒起运动收束，末 0.5 秒全体人物保持姿态与站位、动作完全稳停定格"
            snd = sh.get("sound", "环境音").rstrip("。 ")
            act = visible_action(act)
            from audit_contract import check_visible_copy
            check_visible_copy("。".join((standing_str, scn_tag, spec, act)), f"镜{no}")
            shot_lines.append(f"{t_str} [镜头{no}] {spec}。{act}。声音：{snd}。")

        sfx_sum = seg.get("sfx_summary", "自然环境音，对白清晰置顶")
        # 遵循 C19 粉色大象效应铁律：不在【强制禁止项】里重复写具体道具名词（如「禁止同时出现两个眼镜」反会诱发双眼镜），全靠【核心人物】正向替换语锁死
        ban_extra = ""

        # ★P11 修（2026-10-24 · 编译器多段产物必被自家 C38 拦）：
        #   病根：P9 只用**单段** state 验过编译器，所以「段缝桥接」这件事从未被触发过。
        #   一旦编译 ≥2 段，`## 【投喂单元 2/N】` 与 ``` 之间什么都没有 → C38 报
        #   「段间缺桥接声明」。编译器自己的产物过不了自己包的门禁，与 P9 是同一类错。
        #   修法：第 2 段起自动在段缝说明区写桥接行（承接 + 声音先入 + 情绪递进），
        #   这三样都在 C38 的桥接词表内。桥接选择是**默认值**，不是替用户拍板——
        #   真要跳切，把这一行改成「硬切跳」即可（C38 同样认）。
        if mode != "M0":
            for name, item in sorted(chars.items(), key=lambda pair: -len(pair[0])):
                if item.get("fig_no"):
                    ref = name + token(item, name)
                    standing_str = re.sub("@"+re.escape(name)+r" *", lambda _: ref, standing_str)
                    _c_decl = re.sub("@"+re.escape(name)+r" *", lambda _: ref, _c_decl)
                    shot_lines = [re.sub("@"+re.escape(name)+r" *", lambda _: ref, line) for line in shot_lines]
        _bridge = []
        if idx > 1:
            bridge = seg.get("bridge", "").strip()
            if not bridge:
                raise ValueError(f"段{idx}缺少 bridge：须由上游提供真实段缝方案，不自动推断尾帧、换场或声音")
            _bridge = [f"> 段缝桥接（段{idx - 1}→段{idx}，D锁{seam}）：{bridge}"]
        out_lines.extend([
            f"## 【投喂单元 {idx}/{total_segs} · {sid}】",
            *_bridge,
            "```text",
            f"【画幅风格】{aspect} {_orientation_word(aspect)}，{era}，{style_card}，{seg_type}",
            f"【场景资产】{scn_tag}",
            f"【核心人物】{'；'.join(cast_parts)}",
            f"【站位声明】{standing_str}{_c_decl}",
            "【时间轴分镜】",
            *shot_lines,
            f"【音效】{sfx_sum}",
            # ★P11 修（2026-10-24 · 写法与权威口径脱节）：
            #   旧句「禁止角色面部变形或肢体穿模」是 P6.2 已废止的备用负面词库写法，
            #   权威口径（prompt-feeding-checklist.md §负向词 + model-adapters §5）是
            #   **段7 只写四项极简句**：「画面：禁字幕、禁水印（含 Logo）；音频：禁背景音乐、禁旁白」。
            #   理由：长负面清单有害——被禁词根即画面词，「禁止角色面部变形」等于把
            #   「面部变形」这个词喂给模型（粉色大象）。编译器却在每一段都写它。
            f"【强制禁止项】画面：禁字幕、禁水印（含 Logo）；音频：禁背景音乐、禁旁白{ban_extra}。",
            "```",
            "",
        ])

    # M1 模式下自动编译《素材接线单》
    if mode == "M1" and used_figs:
        seen_f = set()
        uniq_figs = []
        for item in used_figs:
            if item[0] not in seen_f:
                seen_f.add(item[0])
                uniq_figs.append(item)
        uniq_figs.sort(key=lambda x: x[0])
        out_lines.extend([
            "## 素材接线单（M1 编号占位必备 · 平台挂图指南）",
            "",
            "| 图号 | 对应资产 | 你该挂哪张 | 只控制什么 | 不控制什么 |",
            "|---|---|---|---|---|",
        ])
        for fno, aname, ctrl, no_ctrl in uniq_figs:
            out_lines.append(f"| 图{fno} | {aname} | 挂载 P2 产出的「{aname}」设定图 | {ctrl} | {no_ctrl} |")
        out_lines.append("")

    return "\n".join(out_lines)


def self_test():
    # ★P11 升级（2026-10-24 · P9 的漏网之鱼就是「只用单段自测」）：
    #   P9 拿 default_project_state() 的**单段**样例验编译器全绿，于是这两个问题
    #   一直没被测出来：① 多段产物段缝没有桥接声明 → 自家 C38 必报；
    #   ② 两段各双人 → C40c 把人数跨段累加（摆位 4 人）→ 自家 C40c 必报。
    #   自测的输入形态必须覆盖**真实生产形态**（3 分钟剧 ≈14 段），否则绿灯不成立。
    st = sd_core.default_project_state()
    import copy as _copy
    _seg2 = _copy.deepcopy(st["segments"][0])
    _seg2["seg_id"] = "段2"
    _seg2["bridge"] = "承接上段末镜；本例为同场示例，实际尾帧待生成后核验。"
    _seg2["shots"][0]["spec"] = "全景 · 35mm · 略仰 · 缓拉"   # 与段1 末镜同景别，排除 C18m 干扰
    # ★ 2026-12-09：样例原为「整段深拷贝」，段末与下段首镜天然同人开口，
    #   会被 C1b-CROSS-SEG-SAME 判成「同人硬接」——那是样例构造出的假阳性，
    #   不是真实两段稿的形态。改为下段首镜换对手方开口，样例回归「合法两段稿」语义。
    _seg2["shots"][0]["dialogue"] = "陈枭（冷声·克制）：“表，我戴了三年。”"
    st["segments"] = [st["segments"][0], _seg2]
    feed_md = compile_project_to_feed(st)
    assert "台词：" not in feed_md, "新稿不能再输出行尾台词栏"
    assert '{陈枭（冷声·克制）：“表，我戴了三年。”}' in feed_md

    # 0. 多段产物形态断言（P11 新增：把「编译器产物必须长什么样」写死）
    assert feed_md.count("【画幅风格】") == 2, \
        f"多段编译产物段数不对：{feed_md.count('【画幅风格】')} 段"
    assert "段缝桥接" in feed_md, "第 2 段未生成段缝桥接声明（C38 必报）"
    _asp = st["locks"].get("aspect", "16:9")
    assert f"【画幅风格】{_asp} {_orientation_word(_asp)}" in feed_md, \
        f"画幅朝向词与 aspect 不一致：{_asp} 应写「{_orientation_word(_asp)}」"
    assert "禁止角色面部变形或肢体穿模" not in feed_md, \
        "【强制禁止项】仍是废止的长负面清单（权威口径是四项极简句）"

    # 0b. 竖屏不得写成横屏（P11 修的 Bug，必须锁死防复发）
    _st9 = _copy.deepcopy(st)
    _st9["locks"]["aspect"] = "9:16"
    _md9 = compile_project_to_feed(_st9)
    assert "9:16 竖屏" in _md9, "竖屏画幅被写成非竖屏（P11 Bug 复发）"
    assert "9:16 横屏" not in _md9, "「9:16 横屏」自相矛盾文案复发"

    # 1. 对账校验
    iss_s, wrn_s = sd_core.verify_feed_against_state(feed_md, st)
    assert not iss_s and not wrn_s, f"state verify failed: {iss_s} / {wrn_s}"
    # 2. 跑 validate_prompt.py 与 gate_check.py 实测
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
        f.write(feed_md)
        tmp_path = f.name
    try:
        vp_script = os.path.join(SCRIPT_DIR, "validate_prompt.py")
        # 用 --model 2.5 直接调用 validate_prompt.py
        r1 = subprocess.run(
            [sys.executable, vp_script, tmp_path, "--model", "2.5"],
            capture_output=True,
            text=True,
        )
        assert r1.returncode == 0, f"validate_prompt failed on compiled feed: {r1.stdout}\n{r1.stderr}"
        # ★P9 修：旧断言只看 returncode==0，而 C17f/C33/C40d 全是 WARN ——
        #   自测全绿，产物却带 5 条 WARN 出厂。编译器承诺「编译出 100% 合规的七段式」，
        #   那就必须断言 WARN 也归零，否则这句承诺是空话。
        _vp_warns = [ln for ln in r1.stdout.splitlines() if ln.startswith("[!] WARN:")]
        assert not _vp_warns, (
            "编译产物带 WARN，编译器未履行「100% 合规」承诺：\n  "
            + "\n  ".join(_vp_warns[:10])
        )
        gc_script = os.path.join(os.path.dirname( os.path.dirname(SCRIPT_DIR) ), "sd-feed-engine", "scripts", "gate_check.py")
        r2 = subprocess.run(
            [sys.executable, gc_script, tmp_path, "--model", "2.5"],
            capture_output=True,
            text=True,
        )
        assert r2.returncode == 0, f"gate_check failed on compiled feed: {r2.stdout}\n{r2.stderr}"
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
    print("[+] compile_feed self-test PASSED (0 FAIL across validate_prompt & gate_check)")
    return 0



def build_g7_mount_table(segments_meta):
    """V9.0.0：为多段投喂稿自动生成《逐段参考图挂载表》（G7-MOUNT）"""
    if not segments_meta:
        return ""
    lines = [
        "",
        "## 逐段参考图挂载表（G7-MOUNT · 投喂平台逐段核对）",
        "",
        "| 段号 | 本段必挂参考图 | 资产就绪态 |",
        "| --- | --- | --- |",
    ]
    for seg_id, figs in segments_meta:
        fig_str = " + ".join(figs) if figs else "（纯文本/M0态）"
        lines.append(f"| 段{seg_id} | {fig_str} | ✅ 已就绪 |")
    return "\n".join(lines) + "\n"


def scene_format(text):
    return bool(re.search(r"^## SC\d+|\[SH\d+\]|^分镜版本：分场", text, re.M))


def read_scenes(text, script=""):
    """读取全集时钟，不读取任何模型、素材或投喂文件。"""
    from audit_contract import _require, check_visible_copy
    check_visible_copy(text, "P3")
    _require(not re.search(r"^## 段|\[镜头\d+\]|投喂单元|实际尾帧|段\d+动作衔接|@(?:chr|prp|scn|pos|stb)-\d|CLEAN_GRID|Seedance|分段秒数|格\d+对镜", text, re.M | re.I), "分场导演稿混入生成参数、局部镜号或接线")
    headers = list(re.finditer(r"^## (SC\d{3,}) .+$", text, re.M))
    ids = [m[1] for m in headers]
    _require(ids and len(set(ids)) == len(ids), "缺场次或场次重复")
    if script:
        expected = re.findall(r"^(?:EP\d+-)?(SC\d+)\s", script, re.M)
        _require(not expected or expected == ids, "场次与拍摄稿顺序不一致")
    shots = []
    cursor = 0
    for h, m in enumerate(headers):
        sc = m[1]
        body = text[m.end():headers[h+1].start() if h+1 < len(headers) else None].split("\n## ")[0]
        lines = re.findall(r"^- (\d+):([0-5]\d(?:\.\d{1,2})?)-(\d+):([0-5]\d(?:\.\d{1,2})?) \[(SH\d+)\] (.+)$", body, re.M)
        rows = re.findall(r"^\| *(SH\d+) *\|([^|\n]+)\|([^|\n]+)\|([^|\n]+)\|$", body, re.M)
        _require(lines and len(lines) == len(rows), sc+" 镜行与三态表不齐")
        first = len(shots)
        for (a,b,c,d,key,line), row in zip(lines, rows):
            start, end = round(int(a)*60+float(b),2), round(int(c)*60+float(d),2)
            _require(key == row[0] == f"SH{len(shots)+1:03d}" and start == cursor < end, key+" 全局镜号或时钟断裂")
            _require(re.fullmatch(r".+?[・·].+?mm\s*[・·].+?[・·].+?。画面主体：.+背景：.+声音：.+", line), key+" 缺摄影、表演、环境或声音")
            _require(all(v.strip() and not re.search("同上|待补|同前|沿用上镜|[{}]",v) for v in row[1:]), key+" 缺画面状态")
            for lo, hi in re.findall(r"([\d.]+)-([\d.]+)s\{", line):
                _require(0 <= float(lo) < float(hi) <= end-start+1e-6, key+" 对白拍越界")
            picture = line.split("声音：")[0]
            _require(not re.search(r"台词[：:]", picture) and
                     not re.search(r"@[\w·]+（[^）]+）：“", re.sub(r"[\d.]+-[\d.]+s\{[^{}]+\}", "", picture)),
                     key+" 画内发声须内联到动作拍")
            cursor = end
            shots.append(dict(sc=sc, key=key, start=start, end=end, line=line, states=row[1:], cut=""))
        local = {x["key"]:x for x in shots[first:]}
        for label in ("戏剧任务", "调度", "节拍"):
            _require(re.search("^"+label+r"：\S.+", body, re.M), sc+" 缺"+label)
        for key, reason in re.findall(r"^剪辑：(SH\d+) (.+)$", body, re.M):
            _require(key in local and not local[key]["cut"], sc+" 剪辑锚点错位或重复")
            local[key]["cut"] = reason
        def silent(s):
            return re.sub(r"\{[^{}]*\}", "", s["line"].partition("画面主体：")[2].partition("声音：")[0])
        for label in ("默片", "声画"):
            proof = re.findall("^"+label+r"审片：(SH\d+)「([^」]+)」→(SH\d+)「([^」]+)」 (.+)$", body, re.M)
            _require(len(proof)==1, sc+" 缺"+label+"审片证据")
            left, before, right, after, note = proof[0]
            _require(left in local and right in local and left <= right and
                     len(before.strip())>=2 and len(after.strip())>=2 and
                     ((before in silent(local[left]) and after in silent(local[right])) if label=="默片" else
                      (before in local[left]["line"].split("声音：")[-1] and after in local[right]["line"])), sc+" "+label+"审片未对应实镜")
        if h:
            prev, new = shots[first-1], shots[first]
            link = re.findall(r"^入场：(连续|省略|转场) (SH\d+)「([^」]+)」→(SH\d+)「([^」]+)」 (.+)$", body, re.M)
            _require(len(link)==1, sc+" 缺场间衔接证据")
            kind, left, before, right, after, reason = link[0]
            _require(left==prev["key"] and right==new["key"] and before in prev["states"][2]
                     and after in new["states"][0], sc+" 场间落点与起势不符")
            new["entry"] = (kind,reason)
    _require(len(shots)==text.count("[SH") and len(shots)==len(re.findall(r"^\| *SH\d+",text,re.M)), "存在未归场镜头或无效画面表")
    if script and expected:
        from check_locks import script_lines
        spoken = [(s["sc"],who,words) for s in shots for who,words in
                  re.findall(r"(?:@|[\s<])([\w·]+)（[^）\n]+）：“(.*?)”",s["line"])]
        _require(spoken==script_lines(script),"逐场台词或揭示时点与回签稿不一致")
    return shots


def preview_pages(shots):
    """预演随场分页，独立于视频模型。"""
    from itertools import groupby
    pages = []
    for _, items in groupby(shots, key=lambda s:s["sc"]):
        scene = list(items)
        pages.extend(scene[i:i+9] for i in range(0,len(scene),9))
    return pages


def plan_units(shots, limit):
    """整镜动态规划。保留场界与导演剪辑点，避免短尾和动作中断。"""
    best = {0:(0, [])}
    for j, last in enumerate(shots, 1):
        for i in range(j-1, -1, -1):
            length = round(last["end"]-shots[i]["start"],2)
            if length > limit:
                break
            if i not in best:
                continue
            penalty = 0 if i==0 or "entry" in shots[i] else (1 if shots[i-1]["cut"] else 5)
            score = best[i][0]+4+penalty+4*(1-length/limit)**2
            if j not in best or score < best[j][0]:
                best[j] = score, best[i][1]+[shots[i:j]]
        if j not in best:
            raise ValueError(last["key"]+" 单镜超过上限，请人工设计镜内续拍，禁止截断或改写分镜")
    return best[len(shots)][1]


def mapping_lines(groups):
    return [f"> 单元{n}镜号："+"、".join(f"镜{i}={s['sc']}/{s['key']}" for i,s in enumerate(group,1))
            for n,group in enumerate(groups,1)]


def local_units(groups, cards=None):
    """将全局镜行投影到既有 P4 编译和逐格检查接口。"""
    def stamp(t):
        ticks = round(100*t)
        return f"{ticks//6000:02d}:{ticks%6000/100:05.2f}".rstrip("0").rstrip(".")
    result = []
    for n, group in enumerate(groups,1):
        first = group[0]
        base = first["start"]
        lines = ["首镜起势："+first["states"][0]]
        if n>1:
            prev = groups[n-2][-1]
            kind, why = first.get("entry", ("连续", prev["cut"] or "按相邻镜头的取景变化切换视点"))
            if kind!="连续":
                cut = "非连续（"+why.replace("（","(").replace("）",")")+"）"
            elif prev["states"][2]==first["states"][0]:
                cut = "真实尾帧"
            else:
                cut = "换机位硬切"
                lines.append(f"> 段{n}换机位理由：{why}")
            lines.append(f"> 段{n}动作衔接：{cut}")
        if cards is not None:
            slots = [k for k,v in cards.items() if v["uid"].startswith("STB-") and v["fields"][4]==str(n)]
            if len(slots)!=1:
                raise ValueError(f"单元{n} 缺唯一逐镜板接线")
            lines.append(slots[0]+" · "+"、".join(f"格{i}对镜{i}" for i in range(1,len(group)+1))+"。")
        for i,s in enumerate(group,1):
            lines.append(f"- {stamp(s['start']-base)}-{stamp(s['end']-base)} [镜头{i}] "+s["line"])
            lines.append(f"|镜{i}|"+"|".join(s["states"])+"|")
        result.append((round(group[-1]["end"]-base,2),"\n".join(lines)))
    return result


def planned_groups(text, cfg, feed=None):
    import hashlib
    from compile_episode_brief import MODEL_SPECS
    from check_locks import _field, _duration, check_spoken
    from audit_contract import _require
    plan = cfg["plan"]
    _require(_field(plan,"分镜状态",True)=="已确认" and
             re.fullmatch("用户确认「.+」",_field(plan,"分镜回签",True) or "") and
             _field(plan,"分镜摘要",True)==hashlib.sha256(text.encode()).hexdigest(),
             "分镜待确认或已变更，暂停 P4")
    check_spoken(cfg,text)
    shots = read_scenes(text,(cfg["folder"]/"01_polished/POLISHED_SCRIPT.md").read_text(encoding="utf-8-sig"))
    _duration(cfg["strategy"], shots[-1]["end"])
    groups = plan_units(shots,MODEL_SPECS[cfg["model"]]["max_seg"])
    if feed is not None:
        _require(re.findall(r"^> 单元\d+镜号：.*$",feed,re.M)==mapping_lines(groups), "P4 全局镜号映射过期或缺失")
        times = re.findall(r"^## 【投喂单元.*?·\s*([\d.]+)秒\s*$",feed,re.M)
        _require([float(t) for t in times]==[d for d,_ in local_units(groups)],"P4 单元时长偏离镜号映射")
    return groups


def cut_plan(segment, n, archive=()):
    """读取 P4 映射切法或旧版分段稿。旧稿已退役的内部编号只读迁移。"""
    def field(label):
        values = re.findall(r"^" + label + r"：([^\n]*)$", segment, re.M)
        if len(values) > 1 or values and not values[0].strip():
            raise ValueError(f"段{n} {label}重复或为空")
        return values[0].strip() if values else ""
    kind = field(f"> 段{n}动作衔接")
    reason = field(f"> 段{n}换机位理由")
    if kind in archive:
        kind = "换机位硬切" if reason else "真实尾帧"
    if kind == "换机位硬切" and reason:
        return kind, reason
    if not reason and (kind == "真实尾帧" or
                       re.fullmatch(r"非连续（[^（）\n]+）", kind) and kind[4:-1].strip()):
        return kind, ""
    raise ValueError(f"段{n} 请登记真实尾帧、换机位硬切并注明理由，或非连续（原因）")


def check_cut(kind, before, after):
    if kind == "真实尾帧" and before[4] != after[2]:
        raise ValueError("真实尾帧接续前镜结束与后镜起始不同")
    if kind == "换机位硬切" and (before[1] == after[1] or before[4] == after[2]):
        raise ValueError("换机位硬切须实际改变取景并独立描述起势")


def shot_variants(wiring, n, head, total):
    """同段多造型按 P2 镜号分配，段首取镜1。"""
    roles = {}
    for actor, token, slot in re.findall(r"([\w·]+)参考(@chr-\d+-(图\d+)-[^\s@]+ )", head):
        roles.setdefault(actor, {})[slot] = actor + token
    result = {}
    for actor, options in roles.items():
        if len(options) < 2:
            continue
        rows = re.findall(rf"^- 造型绑定：段{n} {re.escape(actor)} (.+)$", wiring, re.M)
        if len(rows) != 1:
            raise ValueError(f"段{n} {actor} 需要唯一的 P2 造型绑定")
        assigned = {}
        for term in rows[0].split():
            match = re.fullmatch(r"镜(\d+)(?:-(\d+))?=(图\d+)", term)
            if not match or match[3] not in options:
                raise ValueError(f"段{n} {actor} 造型绑定不符 {term}")
            start, end = int(match[1]), int(match[2] or match[1])
            if not 1 <= start <= end <= total:
                raise ValueError(f"段{n} {actor} 造型镜号越界")
            for shot in range(start, end+1):
                if shot in assigned:
                    raise ValueError(f"段{n}镜{shot} {actor} 造型重复")
                assigned[shot] = options[match[3]]
        result[actor] = assigned
    return result


def bind_shot(line, shot, mapping, variants):
    if not mapping:
        return line
    pattern = "@(" + "|".join(map(re.escape, sorted(mapping, key=len, reverse=True))) + ")"
    def expand(m):
        actor = m[1]
        if actor not in variants:
            return mapping[actor]
        if shot not in variants[actor]:
            raise ValueError(f"镜{shot} {actor} 缺 P2 造型绑定")
        return variants[actor][shot]
    return re.sub(pattern, expand, line)


def compile_episode(home, template=None, plan_only=False):
    """分集增量编译。保留已审的非镜行字段，以 P3、接线和画面表重建镜行与故事板用途。"""
    from pathlib import Path
    from audit_contract import _segments, frame_rows, check_visible_copy, check_spatial_refs, check_board_refs
    from episode_assets import resolve_episode, archived_slots
    sys.path.insert(0, os.path.join(SCRIPT_DIR, "../../sd-feed-engine/scripts"))
    try:
        import gate_check as gate
    finally:
        sys.path.pop(0)
    home = Path(home)
    read = lambda name: (home / name).read_text(encoding="utf-8-sig")
    import check_locks
    source = read("03_导演分镜.md")
    groups = None
    if scene_format(source):
        cfg = check_locks.episode_config(home / check_locks.PLAN)
        groups = planned_groups(source,cfg)
        if plan_only:
            return "\n\n".join(f"## 【投喂单元 {n}/{len(groups)} · 段{n}】{group[0]['sc']} · {length:g}秒\n{mapping}\n{body}"
                               for n,(group,mapping,(length,body)) in enumerate(zip(groups,mapping_lines(groups),local_units(groups)),1))
    else:
        if plan_only:
            raise ValueError("请先将旧版分段分镜迁移为分场稿")
        segments = _segments(source)
    cards = {}
    wiring = home / "02_素材接线单.md"
    ledger = read(wiring.name)
    resolve_episode(wiring, ledger, cards=cards)
    for card in cards.values():
        if card["uid"].startswith("STB-"):
            check_board_refs(card["body"], cards, card["uid"])
    if groups:
        segments = local_units(groups,cards if cfg["mode"]!="M0" else None)
    base = Path(template) if template else home / "04_分镜投喂提示词.md"
    if not base.is_file():
        raise ValueError("--episode 为增量编译，缺少已审 P4 栏目底稿")
    text = base.read_text(encoding="utf-8-sig")
    if groups:
        planned_groups(source,cfg,text)
    units = gate.parse_units(text)
    if len(units) != len(segments):
        raise ValueError("P4 既有单元与 P3 段数不一致")
    import check_locks
    auto = check_locks.episode_config(home / check_locks.PLAN)["values"]["故事板"].endswith("自动关联")
    if auto != ("> 故事板投喂：自动关联" in text):
        raise ValueError("P4 故事板关联方式与立项不一致")
    archive = archived_slots(ledger)
    cuts, frames = {}, {}
    for n, (_, body) in enumerate(segments, 1):
        check_visible_copy(body, f"P3 段{n}")
        frames[n] = frame_rows(body, gate.parse_shots(body), n)
        if n > 1:
            kind, reason = cut_plan(body, n, archive)
            marker = f"> 段{n}动作衔接：{kind}"
            if reason:
                marker += f"\n> 段{n}换机位理由：{reason}"
            text, count = re.subn(rf"^> 段{n}动作衔接：.*(?:\n> 段{n}换机位理由：.*)?$", lambda _: marker, text, flags=re.M)
            if count != 1:
                raise ValueError(f"段{n} 缺唯一的切点登记行")
            check_cut(kind, frames[n-1][-1], frames[n][0])
            cuts[n] = kind

    def ref(slot):
        f = cards[slot]["fields"]
        return f"参考{f[1]}-{slot}-{f[2]} "

    for n, ((_, body), (_, old)) in enumerate(zip(segments, units), 1):
        head, timeline = old.split("【时间轴分镜】")
        tail = timeline.split("【音效】", 1)[1]
        mapping = {}
        variants = shot_variants(ledger, n, head, len(frames[n]))
        for actor, token in re.findall(r"([\w·]+)参考(@chr-\d+-图\d+-[^\s@]+ )", head):
            mapping[actor] = actor + token
        for token, name in re.findall(r"参考(@prp-\d+-图\d+-([^\s@]+) )", head):
            alias = next((name[i:] for i in range(len(name)-1) if "@"+name[i:] in body), name)
            if alias in mapping and mapping[alias] != token:
                raise ValueError(f"段{n} 素材简称冲突 {alias}")
            mapping[alias] = token
        opening = re.search(r"^首镜起势：(.+)$", body, re.M)
        if opening:
            pose = bind_shot(opening[1], 1, mapping, variants)
            head = head.partition("【站位声明】")[0] + "【站位声明】" + pose + "\n"
        shots = visible_shots(gate.parse_shots(body))
        lines = "\n".join(bind_shot(s[3], s[0], mapping, variants) for s in shots)
        if gate.parse_shots(gate.subject_text(head + "【时间轴分镜】\n" + lines, body)) != shots:
            raise ValueError(f"段{n} 镜行素材无法还原")
        if auto:
            slot = re.search(r"^(图\d+) · .*格1对镜1", body, re.M)[1]
            count = len(shots)
            use = ref(slot) + f"锁定逐镜构图，从左至右、逐行向下阅读，第1至{count}格依次对应镜1至{count}。"
            if cuts.get(n) == "真实尾帧":
                use += "第1格仅指镜1发展关键帧，起势以输入首帧为准。"
            scene = re.search(r"^【场景资产】.*$", head, re.M)[0]
            # 故事板用途集中在场景栏尾部，保留其后的时段光影。
            prefix = re.split(r"参考@stb-", scene, 1)[0]
            removed = scene[len(prefix):]
            if re.search(r"参考@(?!stb-)", removed):
                raise ValueError(f"段{n} 请先将非故事板引用排在故事板之前")
            lighting = "时段光影：" + removed.split("时段光影：", 1)[1] if "时段光影：" in removed else ""
            head = head.replace(scene, prefix + use + "全屏实拍。" + lighting)
        # 首帧插槽与故事板是否自动挂载无关，只进入接续段。
        head = re.sub(r"以〈段\d+实际尾帧〉作为镜1首帧，沿画中动作继续。", "", head)
        if cuts.get(n) == "真实尾帧":
            head = head.replace("【场景资产】", "【场景资产】" + gate.first_frame_slot(n), 1)
        unit = head + "【时间轴分镜】\n" + lines + "\n【音效】" + tail
        check_visible_copy(unit, f"P4 段{n}")
        check_spatial_refs(unit, cards, n)
        actual = set(gate.asset_refs(unit))
        expected = {(f[1], slot, f[2]) for slot, card in cards.items() for f in [card["fields"]]
                    if str(n) in re.findall(r"\d+", f[4]) and (auto or not card["uid"].startswith("STB-"))}
        if actual != expected:
            raise ValueError(f"段{n} P4 素材声明与 P2 不符 {actual ^ expected}")
        text = text.replace(old, unit, 1)
    errors, _ = gate.check_storyboards(text, [b for _, b in gate.parse_units(text)])
    if errors:
        raise ValueError(" / ".join(errors))
    return text


def main():
    ap = argparse.ArgumentParser(description="漫剧老李 V9.0.0 P4 投喂自动装配编译器")
    ap.add_argument("--plan-only",action="store_true",help="仅从回签分场稿与模型编排 P4 单元")
    ap.add_argument("--template",help="本轮审定的 P4 七栏底稿，可用于首次编译")
    ap.add_argument("--episode", help="分集目录，按P3重编现有P4镜行及故事板用途")
    ap.add_argument("--state", help="project_state.json 路径")
    ap.add_argument("--out", help="输出投喂稿 .md 路径（不指定则打印到标准输出）")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        sys.exit(self_test())
    if bool(args.episode) == bool(args.state):
        ap.error("请选择 --episode 或 --state")
    if args.episode:
        try:
            md = compile_episode(args.episode,args.template,args.plan_only)
        except (ValueError,OSError) as error:
            ap.error(str(error))
    else:
        md = compile_project_to_feed(json.load(open(args.state, encoding="utf-8")))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(md)
        print(f"[+] 已编译生成投喂稿：{args.out}")
    else:
        print(md)


if __name__ == "__main__":
    main()
