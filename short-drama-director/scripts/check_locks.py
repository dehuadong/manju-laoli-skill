#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""锁凭证机检 (check_locks.py) · V9.0.0-rev2

为什么存在这个脚本（2026-11-25 用户追责事故）：
    包规第 61/112/248 行写明「五道前置锁 + I 画风锁全部必须弹出让用户选」，
    但全套机检里没有任何一条断言「锁值来自用户」。
    audit_contract.py 的 CT1-P0A 只在契约表里声明、未写实现（幽灵项），
    于是「执行者自己写一张锁表 → 自己宣布 PASS」的自我认证路径完全畅通，
    连续三次出现「按默认值代填锁、把门停的『继续』当锁确认」。

本脚本的存在意义：把「锁必须由用户勾选」变成机器可判定的断言。
没有 src=user 的凭证行 = FAIL，代填在物理上过不了门。

用法：
    python check_locks.py <项目文件.md> [--multi-segment] [--self-test]
    python check_locks.py <项目文件.md> --format   # 打印台账模板

共用锁写在 00_全剧立项.md，00_分集立项.md 只记覆盖，旧单文件格式兼容：

    <!-- LOCK-LEDGER:BEGIN -->
    [LOCK] name=A | value=2.5 | src=user | ev=卡片勾选「① Seedance 2.5」 | ts=2026-11-25T14:20
    <!-- LOCK-LEDGER:END -->

必需项：市场 / 〇·1 素材来源 / A 模型 / B 画幅 / 板式 / 场景方案 / 故事板 / I 画风（C 交付形态已取消，交付 Markdown）
    D 段缝：多段任务（--multi-segment）必填；单段任务可省

判定项：
    L1 台账块在位（含 BEGIN/END 标记）
    L2 新分集单段 10 项 / 多段（--multi-segment）11 项必需锁齐全（D 段缝二选一：①换机位硬切首选 / ②首尾帧·末 0.5s 稳停定格）
    L3 每项 src=user —— 出现 default/agent/infer/preset 即 FAIL（这就是「代填」）
    L4 ev 为用户凭证（含「」/""/勾选/用户回 之一），且不含 默认/代填/推断/假设/推测
    L5 ts 为 YYYY-MM-DD 或 ISO 时间
    L6 值域合法（A ∈ 2.6/2.5/2.0；B ∈ 16:9/9:16/21:9；板式 四格/八格 二选一）
    L7 无重复锁项（同一锁写两行 = 后写覆盖前写，属静默改锁）
"""
import os
import re
import sys
import tempfile
import hashlib
from pathlib import Path

REQUIRED = [
    ("市场", ("市场", "发行市场", "合规轨", "发行市场与合规轨")),
    ("〇·1", ("〇·1", "〇1", "素材来源")),
    ("A", ("A", "A 模型", "模型版本")),
    ("B", ("B", "B 画幅", "画幅")),
    ("板式", ("板式", "角色资产板式")),
    ("场景方案", ("场景方案", "场景站位方案", "场景站位", "场景")),
    ("故事板", ("故事板", "纯黑白线稿故事板", "黑白线稿故事板", "黑白素描故事板", "素描故事板")),
    ("I", ("I", "I 画风", "画风锁")),
]
REQUIRED_MULTI = ("D", ("D", "D 段缝", "段缝衔接"))

BAD_SRC = ("default", "agent", "infer", "inferred", "preset", "auto", "assume")
# 只禁「以默认/推断充当凭证」的强信号词。不能把「默认」「代填」二字一律禁掉：
#   · 包规 Step4 的合法选项原文就叫「不叠加（默认）」；
#   · 弹卡 label 历史上写过「（当前代填值）」，照抄勾选项属合法凭证。
# 真正的判据是「有没有用户证据」= EVIDENCE_MARKS，两者同时满足才算过。
FORBIDDEN_EV = ("按默认走", "默认值走", "按默认执行", "自行判定", "未问用户", "未弹卡", "推断得出", "假设", "推测")
EVIDENCE_MARKS = ("「", "」", "\"", "勾选", "用户回", "用户原话", "用户指定", "用户确认")

BEGIN_MARK = "<!-- LOCK-LEDGER:BEGIN -->"
END_MARK = "<!-- LOCK-LEDGER:END -->"

TEMPLATE = """<!-- LOCK-LEDGER:BEGIN -->
[LOCK] name=时长策略 | value=按剧情自然估时 | src=user | ev=卡片勾选「按剧情自然估时」 | ts=YYYY-MM-DDTHH:MM
[LOCK] name=台词权限 | value=原文锁定 | src=user | ev=卡片勾选「原文锁定」 | ts=YYYY-MM-DDTHH:MM
[LOCK] name=市场 | value=①国内精品（12.1全量合规） | src=user | ev=卡片勾选「① 国内精品」 | ts=YYYY-MM-DDTHH:MM
[LOCK] name=〇·1 | value=③对标爆款 | src=user | ev=用户原话「（原句照抄）」 | ts=YYYY-MM-DDTHH:MM
[LOCK] name=A | value=2.5 | src=user | ev=卡片勾选「① Seedance 2.5」 | ts=YYYY-MM-DDTHH:MM
[LOCK] name=B | value=16:9 | src=user | ev=卡片勾选「① 16:9 横屏」 | ts=YYYY-MM-DDTHH:MM
[LOCK] name=D | value=①换机位硬切 | src=user | ev=卡片勾选「① 换机位硬切（首选推荐）」 | ts=YYYY-MM-DDTHH:MM
[LOCK] name=板式 | value=①16:9 四格纯图板 | src=user | ev=卡片勾选「① 16:9 四格纯图板」 | ts=YYYY-MM-DDTHH:MM
[LOCK] name=场景方案 | value=②五宫格加白模图（双图分开） | src=user | ev=卡片勾选「② 五宫格场景图 + 3D 彩棋白模图」 | ts=YYYY-MM-DDTHH:MM
[LOCK] name=故事板 | value=CLEAN_GRID；仅提示词；自动关联 | src=user | ev=卡片勾选「A、仅提示词、自动关联」 | ts=YYYY-MM-DDTHH:MM
[LOCK] name=I | value=13·都市冷暖电影感 | src=user | ev=卡片勾选「13 都市冷暖电影感」 | ts=YYYY-MM-DDTHH:MM
<!-- LOCK-LEDGER:END -->"""


def _parse_rows(block):
    """解析台账块内的 [LOCK] 行 → [{name, value, src, ev, ts}, ...]"""
    rows = []
    for line in block.splitlines():
        line = line.strip()
        if not line.startswith("[LOCK]"):
            continue
        body = line[len("[LOCK]"):]
        row = {}
        for part in body.split("|"):
            part = part.strip()
            if "=" not in part:
                continue
            k, v = part.split("=", 1)
            row[k.strip().lower()] = v.strip()
        if row:
            rows.append(row)
    return rows


def _match_name(row_name, aliases):
    n = (row_name or "").strip()
    for a in aliases:
        if n == a:
            return True
    for a in aliases:
        if a and a in n and len(a) >= 2:
            return True
    # A / B / C / D / I 这类单字母锁：只允许完全相等，避免子串误命中
    return False


def audit_text(text, multi_segment=False):
    """返回 (passed:list[str], fails:list[str], warns:list[str])"""
    passed, fails, warns = [], [], []

    # L1 台账块
    if BEGIN_MARK not in text or END_MARK not in text:
        fails.append(
            "L1 缺失锁台账块（须在 00_立项包 / 05_项目主档 内写 %s … %s）——" % (BEGIN_MARK, END_MARK)
            + "无台账 = 无法证明锁值来自用户 = 视为代填"
        )
        return passed, fails, warns
    start = text.index(BEGIN_MARK) + len(BEGIN_MARK)
    end = text.index(END_MARK)
    block = text[start:end]
    rows = _parse_rows(block)
    if not rows:
        fails.append("L1 台账块为空（BEGIN/END 之间没有任何 [LOCK] 行）")
        return passed, fails, warns

    try:
        _policy(rows)
        if any(r.get("name") in POLICY_KEYS for r in rows):
            passed.extend("L8 " + k + " 独立凭证在位" for k in POLICY_KEYS)
    except ValueError as exc:
        fails.append("L8 " + str(exc))
    # L7 重复锁项
    seen = {}
    for r in rows:
        nm = (r.get("name") or "").strip()
        if nm in seen:
            fails.append("L7 锁项重复：`%s` 出现两次以上（后写覆盖前写 = 静默改锁）" % nm)
        seen[nm] = seen.get(nm, 0) + 1

    need = list(REQUIRED) + ([REQUIRED_MULTI] if multi_segment else [])  # V9.0.0: 多段任务恢复 D 段缝二选一必填校验
    for canonical, aliases in need:
        hit = None
        for r in rows:
            if _match_name(r.get("name"), aliases):
                hit = r
                break
        if hit is None:
            tip = "（多段任务必填）" if canonical == "D" else ""
            fails.append("L2 缺失锁项 `%s`%s：台账里没有这一行" % (canonical, tip))
            continue

        src = (hit.get("src") or "").strip().lower()
        ev = (hit.get("ev") or "").strip()
        ts = (hit.get("ts") or "").strip()
        val = (hit.get("value") or "").strip()

        # L3 来源
        if src != "user":
            if any(b in src for b in BAD_SRC) or src == "":
                fails.append(
                    "L3 `%s` 来源不是用户（src=%s）——这就是「代填」。"
                    "锁值只能来自用户勾选或用户原话，禁止 default/agent/infer/preset" % (canonical, src or "空")
                )
            else:
                fails.append("L3 `%s` 来源非法（src=%s），唯一合法值 = user" % (canonical, src))
        else:
            passed.append("L3 `%s` src=user" % canonical)

        # L4 凭证
        if not ev:
            fails.append("L4 `%s` 缺用户凭证 ev（须照抄用户勾选/原话）" % canonical)
        else:
            bad = [t for t in FORBIDDEN_EV if t in ev]
            if bad:
                fails.append("L4 `%s` 凭证含代填词 %s（ev=%s）——凭证必须是用户原话或勾选项原文" % (canonical, bad, ev))
            elif not any(m in ev for m in EVIDENCE_MARKS):
                fails.append("L4 `%s` 凭证不像用户证据（ev=%s）：须含「」/\"\"/勾选/用户回 之一" % (canonical, ev))
            else:
                passed.append("L4 `%s` 凭证在位" % canonical)

        # L5 时间戳
        if not re.search(r"\d{4}-\d{2}-\d{2}", ts):
            fails.append("L5 `%s` 缺时间戳 ts（YYYY-MM-DD 或 ISO）" % canonical)

        # L6 值域（A/B 兼容带选项前缀或型号全名写法，但严禁同时出现两个值）
        if canonical == "A":
            a_hits = re.findall(r"(?<!\d)(2\.6|2\.5|2\.0)(?!\d)", val)
            if len(set(a_hits)) != 1:
                fails.append("L6 `A` 值非法（value=%s）：只允许唯一指定 2.6、2.5 或 2.0" % val)
        elif canonical == "B":
            b_hits = re.findall(r"(16:9|9:16|21:9)", val)
            if len(set(b_hits)) != 1:
                fails.append("L6 `B` 值非法（value=%s）：只允许唯一指定 16:9 / 9:16 / 21:9" % val)
        elif canonical == "板式":
            quad = "四格" in val
            octa = "八格" in val
            if quad == octa:
                fails.append("L6 `板式` 值非法（value=%s）：四格/八格必须二选一（互斥铁律）" % val)
        elif canonical == "市场":
            dom = any(k in val for k in ("国内", "domestic"))
            ovs = any(k in val for k in ("海外", "overseas", "出海"))
            if dom == ovs:
                fails.append("L6 `市场` 值非法（value=%s）：①国内精品 / ②海外发行 必须二选一（互斥铁律）" % val)
        elif canonical == "故事板":
            if re.fullmatch(r"CLEAN_GRID(?:\+黑白预演)?(?:\+技术标注)?；(?:仅提示词|提示词并出图)；(?:自动关联|仅资料)", val):
                pass
            elif re.fullmatch(r"(?:①?需要|②?暂?不需要|[①②])(?:（[^）]*）)?", val):
                warns.append("L6 旧故事板锁仅表示黑白预演开关，生产板按默认规则执行")
            else:
                fails.append("L6 故事板须确认 CLEAN_GRID，可依次追加 +黑白预演、+技术标注，再用分号分隔交付与关联方式")
        elif canonical == "场景方案":
            has_opt3 = any(k in val for k in ("融合", "二合一", "C++", "c++", "单张实景"))
            has_opt2 = (any(k in val for k in ("加白模", "+白模", "+ 3D", "双图", "C+", "c+", "模板图+白模"))
                        and not has_opt3)
            has_opt1 = (any(k in val for k in ("正常场景", "单场景", "不带白模", "纯场景", "纯五视图", "方案A"))
                        and not has_opt2 and not has_opt3)
            matched = int(has_opt1) + int(has_opt2) + int(has_opt3)
            conflict = (has_opt3 and any(k in val for k in ("双图", "不带白模"))) or (has_opt2 and "不带白模" in val)
            if conflict or matched != 1:
                fails.append("L6 `场景方案` 值非法（value=%s）：①正常单场景图（单张16:9无五宫格无白模） / ②五宫格加白模图（双图分开） / ③五宫格与白模融合图（单图） 必须三选一（互斥铁律）" % val)
        elif canonical == "D":
            if not re.search(r"[①②③④]", val) and not any(k in val for k in ("定格", "硬切", "空镜", "转场")):
                fails.append("L6 `D` 值非法（value=%s）：须为四选项之一" % val)
        elif canonical == "I":
            if not val:
                fails.append("L6 `I` 值为空：须写 影像基底 + 导演卡")
            elif not re.search(r"真人|3D|2D", val):
                warns.append("L6 `I` 未写影像基底（真人/3D/2D）——I 锁 Step1 必确认，建议补全")

    if not fails:
        passed.append("锁台账机检通过（%d 项锁 · 全部 src=user）" % (len(need) + sum(k in seen for k in POLICY_KEYS)))
    return passed, fails, warns


def _self_test():
    filled = TEMPLATE.replace("YYYY-MM-DDTHH:MM", "2026-11-25T14:20")
    ok_text = "前文\n" + filled + "\n后文"
    bad_text = "前文\n" + re.sub(r"(name=市场 [^\n]*?)src=user", r"\1src=default", filled, count=1) + "\n后文"
    no_block = "# 立项包\n| 锁 | 值 |\n|---|---|\n| A 模型 | Seedance 2.5（默认） |"

    p1, f1, _ = audit_text(ok_text, multi_segment=True)
    p2, f2, _ = audit_text(bad_text, multi_segment=True)
    p3, f3, _ = audit_text(no_block, multi_segment=True)

    checks = [
        ("正常台账应 PASS", not f1),
        ("src=default 应 FAIL", bool(f2) and any("L3" in x for x in f2)),
        ("无台账块应 FAIL", bool(f3) and any("L1" in x for x in f3)),
    ]
    for option, valid in (("+黑白预演", True), ("+技术标注", True), ("+黑白预演+技术标注", True),
                          ("+黑白预演+黑白预演", False), ("+暂不需要", False), ("+连续动作必出", False)):
        sample = ok_text.replace("CLEAN_GRID；仅提示词；自动关联", "CLEAN_GRID" + option + "；提示词并出图；仅资料")
        checks.append(("故事板选项" + option, bool(audit_text(sample)[1]) != valid))
    bad = [name for name, ok in checks if not ok]
    for name, ok in checks:
        print(("[+] " if ok else "[-] ") + name)
    if f2:
        print("    └ 捕获：" + f2[0][:110])
    return 0 if not bad else 1



PLAN = "00_分集立项.md"
SERIES = "00_全剧立项.md"


def _require(ok, message):
    if not ok:
        raise ValueError("立项检查失败：" + message)


def _field(text, name, optional=False):
    found = re.findall(r"^" + re.escape(name) + r"：(.+)$", text, re.M)
    if optional and not found:
        return ""
    _require(len(found) == 1, name + " 缺失或重复")
    return found[0].strip()



POLICY_KEYS = ("时长策略", "台词权限")


def _policy(rows):
    found = {r["name"]: r for r in rows if r.get("name") in POLICY_KEYS}
    if not found:
        return  # 历史台账不推断改词授权
    _require(len(found) == 2, "时长策略和台词权限须分别确认")
    for k, r in found.items():
        v, ev = r.get("value", ""), r.get("ev", "")
        _require(r.get("src") == "user" and r.get("ts") and any(x in ev for x in EVIDENCE_MARKS)
                 and not any(x in ev for x in FORBIDDEN_EV), k + " 缺确认凭证")
        if k == "时长策略":
            m = re.fullmatch(r"([1-9]\d*)(?:-([1-9]\d*))?秒", v)
            _require(v == "按剧情自然估时" or m and int(m[1]) <= int(m[2] or m[1]), "时长策略无效")
        else:
            _require(v in ("原文锁定", "轻度润色", "导演式影视化改编", "深度改编")
                     or re.fullmatch(r"自定义：\S.+", v), "台词权限无效")
        alias = {"按剧情自然估时": "按剧情估时", "原文锁定": "保留原台词"}
        _require(v in ev or alias.get(v, v) in ev, k + " 与凭证不符")


def _duration(strategy, seconds):
    if strategy and strategy != "按剧情自然估时":
        bounds = [int(x) for x in strategy[:-1].split("-")]
        _require(bounds[0] <= seconds <= bounds[-1], "时长超出目标，须回剧本协调，不能自动改词")


def script_lines(text):
    """场次、角色、对白。括号内的表演提示不参与逐字核对。"""
    scene, lines = "", []
    for line in text.splitlines():
        head = re.match(r"^(?:EP\d+-)?(SC\d+)\b", line)
        if head:
            scene = head[1]
        m = re.fullmatch(r"([\w·]+)(?:（[^）]*）)?：(?:（[^）]*）)?(.+)", line)
        if scene and m and m[1] not in ("人物", "场景", "时间", "地点"):
            lines.append((scene, m[1], m[2].strip()))
    return lines


def check_script(cfg, text, downstream=False):
    """审读稿和正式稿共享保护清单，确认后只接受已回签的版本。"""
    if not cfg.get("permission"):
        return []
    plan = cfg["plan"]
    lines = script_lines(text)
    duration = _field(text, "自然估时")
    _require(re.fullmatch(r"[1-9]\d*秒", duration), "缺按表演计算的自然估时")
    seconds = int(duration[:-1])
    _duration(cfg["strategy"], seconds)
    protections = cfg["protections"]
    _require(protections or _field(plan, "关键台词", True) == "无", "须登记保护行或显式注明无")
    original = _field(plan, "原始剧本", True)
    source = []
    if original and original != "原创":
        match = re.fullmatch(r"\[[^]]+\]\(([^)]+)\)", original)
        _require(match, "原始剧本链接无效")
        home = cfg["folder"]
        path = (home / match[1]).resolve()
        _require(path.is_relative_to(home.parent) or path.is_relative_to(home.parent.parent / "剧本材料"),
                 "原始剧本路径越界")
        source = script_lines(path.read_text(encoding="utf-8-sig"))
    _require(lines or "本集无对白" in text, "未识别到剧本对白，纯动作集请注明本集无对白")
    if cfg["permission"] in ("原文锁定", "轻度润色"):
        _require(source and [r[:2] for r in source] == [r[:2] for r in lines], "对白顺序、场次或说话人变化")
        if cfg["permission"] == "原文锁定":
            _require(lines == source, "原文锁定禁止改词")
    for kind, scene, role, phrase, reason in protections:
        def hits(pool):
            return sum(sc == scene and who == role and
                       (phrase == words if kind == "逐字" else phrase in words)
                       for sc, who, words in pool)
        _require(hits(lines) == 1 and (not source or hits(source) == 1),
                 f"{scene} {role} 保护内容缺失、重复或错位：{phrase}")
    if downstream:
        _require(_field(plan, "剧本状态") == "已确认", "剧本待确认，暂停下游同步")
        _require(re.fullmatch("用户确认「.+」", _field(plan, "剧本回签")) and
                 _field(plan, "剧本摘要") == hashlib.sha256(text.encode()).hexdigest(),
                 "回签缺失或正式剧本已变更")
        _require(not cfg["times"] or sum(cfg["times"]) == seconds, "分段合计与已确认估时不同")
    return [(who, words) for _, who, words in lines]


def check_spoken(cfg, body):
    if not cfg.get("permission"):
        return
    formal = cfg["folder"] / "01_polished/POLISHED_SCRIPT.md"
    expected = check_script(cfg, formal.read_text(encoding="utf-8-sig"), downstream=True)
    shots = "\n".join(l for l in body.splitlines() if re.search(r"\[(?:镜头|SH)\d+\]", l))
    roles = {token: actor for actor, token in re.findall(r"([\w·]+)参考(@chr-\d+-图\d+-[^\s@]+) ", body)}
    for token, actor in roles.items():
        shots = shots.replace(actor + token + " ", "@" + actor)
    actual = re.findall(r"(?:@|[\s<])([\w·]+)（[^）\n]+）：[“](.*?)[”]", shots)
    _require(actual == expected, "与已确认剧本的说话人、台词、顺序或次数不一致")


def _locks(text, local=False):
    _require(text.count(BEGIN_MARK) == text.count(END_MARK) == 1, "台账必须恰有一组起止标记")
    block = text.split(BEGIN_MARK)[1].partition(END_MARK)[0]
    lines = [line.strip() for line in block.splitlines() if line.strip()]
    _require(len(lines) == len(re.findall(r"^\s*\[LOCK\]", text, re.M)), "锁行格式或位置错误")
    rows = {}
    valid = {k for k, _ in REQUIRED + [REQUIRED_MULTI]} | set(POLICY_KEYS)
    for line in lines:
        parsed = _parse_rows(line)
        _require(len(parsed) == 1 and len(line.split("|")) == 5, "锁行字段错误")
        row = parsed[0]
        key = row.get("name")
        _require(key in valid and key not in rows, f"未知或重复锁 {key}")
        _require(not local or key not in ("市场", "〇·1"), f"禁止分集覆盖 {key}")
        _require(all(row.get(k) for k in ("value", "ts", "ev")) and row.get("src") == "user",
                 f"{key} 缺用户确认或原始凭证")
        rows[key] = row
    return rows


def _render(rows):
    return "\n".join([BEGIN_MARK, *("[LOCK] " + " | ".join(
        f"{k}={row[k]}" for k in ("name", "value", "src", "ev", "ts")) for row in rows.values()), END_MARK])


def episode_config(filename, *, multi=False, preview=False):
    """Only an episode's fixed sibling directory can supply its series ledger."""
    path = Path(filename).absolute()
    folder = path.parent
    if folder.name in ("01_polished", "故事板", "_内部"):
        folder = folder.parent
    plan = folder / PLAN
    root = folder.parent.resolve()
    series = root / "全剧管理" / SERIES
    if not plan.exists() and path.name != PLAN:
        if not (series.exists() and re.match(r"第\d+集", folder.name)):
            return None
    _require(plan.resolve() == root / folder.name / PLAN and series.resolve() == series,
             "立项路径越界或重定向")
    local = plan.read_text(encoding="utf-8-sig")
    shared = series.read_text(encoding="utf-8-sig")
    _require(_field(local, "继承") == "[全剧立项](../全剧管理/00_全剧立项.md)", "仅允许固定的全剧立项链接")
    common = _locks(shared)
    _require(set(POLICY_KEYS) <= common.keys(), "全剧须分别确认时长策略与台词权限，旧组合凭证按原意拆录")
    overrides = _locks(local, True)
    rows = {**common, **overrides}
    for key, row in rows.items():
        _require(re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:T\d\d:\d\d(?::\d\d)?(?:Z|[+-]\d\d:\d\d)?)?", row["ts"]),
                 f"{key} 时间戳无效")
        if key in ("A", "B"):
            pattern = r"2\.[056]" if key == "A" else r"16:9|9:16|21:9"
            evidence = re.findall(pattern, row["ev"])
            _require(not evidence or any(x in row["value"] for x in evidence), f"{key} 值与确认凭证不符")
    seconds = _field(local, "分段秒数", True)
    times = [float(x) for x in seconds.split("、")] if seconds else []
    unit_type = _field(local, "段落类型", True) or "编译时确定"
    declared_multi = multi if unit_type == "编译时确定" else unit_type == "多段"
    _require(not multi or declared_multi, "多段任务不能登记为单段")
    multi = declared_multi
    _require((unit_type in ("单段", "多段") or (unit_type == "编译时确定" and not times)) and
             (not times or (len(times) > 1) == multi), "段落类型与分段不一致")
    # 兼容旧凭证，只规范内存中的有效值，原始文件、证据与散列保持不变。
    for group in (common, rows):
        if "故事板" in group:
            item = group["故事板"]
            group["故事板"] = dict(item, value=item["value"].replace("CLEAN_GRID+连续动作必出", "CLEAN_GRID", 1))
        _, errors, _ = audit_text(_render(group), multi_segment=(multi and group is rows) or "D" in group)
        _require(not errors, " / ".join(errors))
    for key in overrides:
        _require(key not in common or overrides[key]["value"] != common[key]["value"],
                 f"{key} 与全剧相同，删除重复覆盖")
    values = {key: row["value"] for key, row in rows.items()}
    _require(values["故事板"].startswith(("CLEAN_GRID+", "CLEAN_GRID；")), "须补齐新版故事板交付及关联选项")
    model = re.search(r"2\.[056]", values["A"])[0]
    aspect = re.search(r"16:9|9:16|21:9", values["B"])[0]
    if times:
        from compile_episode_brief import MODEL_SPECS
        _require(all(0 < sec <= MODEL_SPECS[model]["max_seg"] for sec in times),
                 "分段秒数超出有效模型范围")
    seam = values.get("D", "硬切")
    _require(("硬切" in seam) != ("定格" in seam or "首尾帧" in seam), "段缝应明确硬切或首尾帧")
    style = re.match(r"(\d{1,2})(?!\d)", values["I"])
    spec = root / "全剧管理" / "01_全剧制作规范.md"
    _require(spec.resolve() == spec, "规范路径越界")
    rules = spec.read_text(encoding="utf-8-sig")
    revision = _field(shared, "配置版本")
    stamp = hashlib.sha256((shared + "\n" + rules).encode("utf-8")).hexdigest()[:16]
    version = revision + "@" + stamp
    if not preview:
        _require(_field(local, "已核对版本") == version, f"全剧配置已变更，请复核本集，当前 {version}")
    mode = _field(shared, "素材形态")
    _require(mode in ("M0", "M1", "M2"), "素材形态无效")
    strategy = values.get("时长策略")
    permission = values.get("台词权限")
    protections = []
    for line in local.splitlines():
        if re.match(r"^\|\s*保护\s*\|", line):
            fields = [v.strip() for v in line.strip("|").split("|")[1:]]
            _require(len(fields) == 5 and all(fields) and fields[0] in ("逐字", "语义", "时点")
                     and re.fullmatch(r"SC\d+", fields[1]), "关键台词保护行格式错误")
            _require(fields not in protections, "重复保护行")
            protections.append(fields)
    if strategy:
        if times and _field(local, "剧本状态", True) != "待确认":
            _duration(strategy, sum(times))
        if permission.startswith("自定义"):
            _require(_field(local, "自定义边界", True), "须明确自定义改编边界")
    return dict(strategy=strategy, permission=permission, folder=folder.resolve(), protections=protections,
                model=model, aspect=aspect, mode=mode, rows=rows, values=values, rules=rules,
                version=version, overrides=overrides, ledger=_render(rows), multi=multi,
                title=local.splitlines()[0].lstrip("# "), times=times, plan=local,
                market="domestic" if re.search("国内|domestic", values["市场"]) else "overseas",
                style=style[1].zfill(2) if style else "custom:" + values["I"],
                seam="hardcut" if "硬切" in seam else "freeze")


def feed_config(filename, text, model=None, aspect=None, mode=None):
    cfg = episode_config(filename, multi=text.count("## 【投喂单元") > 1)
    if not cfg:
        _require("锁台账见：" + PLAN not in text, "分集立项缺失")
        return None
    check_spoken(cfg, text)
    for key, arg in (("model", model), ("aspect", aspect), ("mode", mode)):
        _require(not arg or arg == "auto" or cfg[key] == arg, f"命令行 {key} 与立项冲突")
    _require("锁台账见：" + PLAN in text and BEGIN_MARK not in text, "P4 应仅引用分集台账")
    for key, label in (("model", "【模型版本】"), ("aspect", "【画幅】")):
        _require(_field(text, label) == cfg[key], f"{label} 与立项冲突")
    _require(re.findall(r"^> 素材形态：(M[012])", text, re.M) == [cfg["mode"]], "素材形态冲突")
    head = text.split("## P4 ·")[0]
    if cfg["multi"]:
        _require(("硬切" in head if cfg["seam"] == "hardcut" else
                  ("定格" in head or "首尾帧" in head) and "硬切" not in head), "段缝与立项冲突")
    _require(re.findall(r"^> 故事板投喂：(.*)$", text, re.M) == [cfg["values"]["故事板"].split("；")[-1]],
             "故事板关联与立项冲突")
    if cfg["times"]:
        durations = re.findall(r"^## 【投喂单元.*?·\s*([\d.]+)秒\s*$", text, re.M)
        _require([float(x) for x in durations] == cfg["times"], "分段时长与分集立项冲突")
    return cfg

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    if "--format" in flags:
        print(TEMPLATE)
        return 0
    if "--self-test" in flags:
        return _self_test()
    if not args:
        print("[!] 用法：python check_locks.py <项目文件.md> [--multi-segment] [--self-test]")
        return 2

    path = args[0]
    if not os.path.exists(path):
        print("[!] 文件不存在：%s" % path)
        return 2
    text = open(path, encoding="utf-8").read()
    multi = "--multi-segment" in flags
    if Path(path).name == PLAN:
        try:
            cfg = episode_config(path, multi=multi, preview="--preview" in flags)
        except (OSError, ValueError) as error:
            print("[-]", error)
            return 1
        text, multi = cfg["ledger"], cfg["multi"]
        print("配置版本", cfg["version"])
        if "--trace" in flags or "--preview" in flags:
            for key, row in cfg["rows"].items():
                source = PLAN if key in cfg["overrides"] else SERIES
                print(f"{key}={row['value']} ← {source} · {row['ts']} · {row['ev']}")
        if "--preview" in flags:
            print("预览仅供复核，不代表通过 P0")
            return 0
    passed, fails, warns = audit_text(text, multi_segment=multi)

    for p in passed:
        print("[+] " + p)
    for w in warns:
        print("[~] " + w)
    for f in fails:
        print("[-] " + f)

    print("\n=== 锁凭证机检：%s ===" % os.path.basename(path))
    print("PASS %d · WARN %d · FAIL %d" % (len(passed), len(warns), len(fails)))
    if fails:
        print("[-] FAILED —— 锁未取得用户凭证，禁止进入 P1（写剧本）及之后任何阶段")
        return 1
    print("[+] PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
