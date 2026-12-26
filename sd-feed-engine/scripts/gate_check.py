# -*- coding: utf-8 -*-
"""
gate_check.py · 投喂层闸门校验器（P14 判据级去重版）

用法：python gate_check.py <投喂稿.md> [--model 2.6|2.5|2.0] [--assets N] [--mode M0|M1|M2|auto]
                          [--tol 0.8] [--syntax auto|on|off] [--aspect 16:9]
设计依据：sd-feed-engine/references/feed-mode-and-gates.md §二（闸门分工表）

★P14 判据级去重（用户裁定：同一内容不反复检查）
  病灶：本脚本此前把 C 系已经实现的判据又写了一遍，注释里直接标着「（C16b）」「C11」——
        同一个语气位缺失、同一份镜长雷同、同一套七段式字段，出一次稿要查两遍。
  处置：**一条判据只留一处实现**。
    ① 本脚本**只管 C 系没有的四类投喂层判据**（见下「保留清单」）；
    ② 与 C 系重复的判据**整段摘除**，改由 `--syntax` 一次性调用总控机检引擎覆盖，
       等级不变（原 FAIL 项在 C 系里仍是 FAIL 级），不会因去重而放松任何红线；
    ③ 独装本子技能、找不到总控引擎时，自动降级为「只跑本层闸门」并明确提示加跑机检。

  保留清单（C 系无对应实现 · 已逐条实查）：
    闸门0  【】配对闭合 + 镜号连续性（C7 只管七段缺栏、C11 只管接续状态残留，**都不管这两项**）
    闸门1  节奏档位     长段只有 1~2 镜（C1b 管段长区间、C2 管镜数下限，均不等价）
    闸门2  台词时长     字数÷语速+停顿 vs 镜长（语速档解算，C16 系只管语气位有无/质量）
    闸门3  段级字数     单段 2.0 ≤2900/3000、2.5 ≤3600/4000、2.6 ≤4800/5500（C4 是**篇级**字符兜底）
    闸门4  交接话术     「以下是/希望对你有帮助」类 AI 对话残余 + 代码框内外参数位置
    闸门5  图片上限     单段引用图号数按模型分档（2.6→50 / 2.5→30 / 2.0→9）
    闸门6A 图号越库     稿内图号 ∉ 项目资产库图数
    闸门6B 素材形态     M0/M1/M2 声明一致性 + 接线单双向一致 + 虚假核验断言

  已移交 C 系（本脚本不再重复实现）：
    闸门0·七段式缺字段 → C7；闸门0·【接续状态】残留 → C11
    闸门1b 镜长雷同（同段 ≥4 镜、同值占比 ≥70%）→ C13
    闸门2 台词缺语气位 → C16b

闸门 6 扩展（素材形态一致性 · 权威 = 总控 references/asset-delivery-modes.md）：
  本包**不持有图**——图由用户在外部平台生成并持有。素材形态三档 M0/M1/M2（默认 M1）。
  闸门 6 = 6A 编号一致性 + 6B 素材形态一致性：
    未声明形态 → WARN；M0 稿内出现图号 → FAIL（形态违约）；
    M1 有图号但无《素材接线单》→ WARN；稿内图号 ∉ 接线单图号 → FAIL；
    出现"已核验/核对一致"类断言而形态非 M2 → FAIL（虚假核验）。
"""
import re, sys, io, os, argparse, subprocess

if __name__ == '__main__' and hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

# ---------- 语速表 ----------
# 只有"节奏维"词才真正决定语速档；"压着嗓子/嘶哑/沉声"是音质力度描述，不必然慢。
SPEED_BANDS = [
    (r'耳语|气声|一字一顿|一字一停|一字一句|拖长|断续|哽咽|抽气', 2.5, 3.5, '慢速重音（节奏维慢）'),
    (r'低语|低声|压抑|嘶哑|沉声|沉冷|宣判|喃喃|放缓', 3.5, 4.5, '偏慢'),
    (r'争吵|吼|喊|嚷|咆哮|抢话|慌乱|急促|连珠|语速快', 5.0, 7.0, '快速/争吵/抢话'),
]
SPEED_DEFAULT = (3.5, 7.0, '标准~高速（判定按 7 字/秒）')

PAUSE = [('，', 0.2), ('、', 0.2), ('。', 0.4), ('？', 0.4), ('！', 0.4), ('…', 0.8), ('——', 0.6)]

# ---------- 闸门5 单组图片上限（★2026-10-17 分档修复）----------
# 病根：原实现写死 `if len(figs) > 9`，**不读 --model**，与文档闸门5（2.0≤9 / 2.5≤30 / 2.0 单图）
# 脱节 → 双向误判：2.5 挂 10~30 张被误杀（文档允许 30），2.0 挂 2~9 张被漏放。
# 2.0 取值依据：官方参考图槽为「单参考图锁形象、无首尾帧」，但粉丝实测（2026-10-17）
#   平台侧多锚点上传 3~4 张资产图可跑通 → 机检暂取保守值 9，避免既压死实测工作流又放过滥用。
# 权威 = sd-feed-engine/references/feed-mode-and-gates.md 闸门5 与
#        short-drama-director/references/asset-delivery-modes.md 数量上限段。
IMG_LIMIT_BY_MODEL = {'2.6': 50, '2.5': 30, '2.0': 9, 'jimeng': 9}
IMG_LIMIT_DEFAULT = 9


def img_limit(model, override=0):
    """闸门5 上限解算：显式覆盖优先，否则按 A 锁模型分档。"""
    return override if override else IMG_LIMIT_BY_MODEL.get(model, IMG_LIMIT_DEFAULT)


def img_gate_check(nfig, model, override=0):
    """闸门5 判定：返回 (是否超限, 上限)。★2026-10-17 抽出为纯函数，供 self-test 双向验证。"""
    lim = img_limit(model, override)
    return (nfig > lim, lim)


_REF = re.compile(r"(@(?:chr|scn|prp|pos|stb)-\d{3,})-(图[1-9]\d*)-([^\s@，。；【】（）]+) (?=\S)")


def asset_refs(body):
    """校验原稿。头部声明来源，站位、镜行和发声拍复用同一完整绑定。"""
    refs = _REF.findall(body)
    if "@//" in body or len(refs) != len(re.findall(r"@[a-zA-Z]{3}-", body)):
        raise ValueError("素材须写 @编码-本集图号-名称，末尾留一个半角空格")
    head, _, tail = body.partition("【站位声明】")
    declared = set(re.findall("参考" + _REF.pattern, head))
    if set(_REF.findall(head)) != declared or any(r not in declared for r in _REF.findall(tail)):
        raise ValueError("素材须在头部用参考声明，行内沿用相同编码、图号和名称")
    roles = {code: actor for actor, code in re.findall(r"([\w·]+)参考(@chr-\d+)-", head)}
    for m in _REF.finditer(head):
        if m[1].startswith("@chr-") and m[1] not in roles:
            raise ValueError("核心人物须写 角色名参考@编码-图号-名称")
    for m in _REF.finditer(tail):
        if m[1].startswith("@chr-") and not tail[:m.start()].endswith(roles[m[1]]):
            raise ValueError(f"站位、动作及发声人须写 {roles[m[1]]}{m[0]}")
    if refs and "@" in _REF.sub("", body):
        raise ValueError("分集投喂禁止 @人名、@道具名等短引用")
    return refs


def subject_text(body, director=""):
    """仅供语义比对，原稿仍用于接线、空格和长度检查。"""
    roles = {code: actor for actor, code in re.findall(r"([\w·]+)参考(@chr-\d+)-", body)}
    for code, actor in roles.items():
        body = body.replace(actor + code + "-", code + "-")
    def subject(m):
        code, _, name = m.groups()
        if code.startswith("@prp-") and director:
            name = next((name[i:] for i in range(len(name)-1) if "@"+name[i:] in director), name)
        return "@" + roles.get(code, name)
    body = re.sub(r"(?<!参考)" + _REF.pattern, subject, body)
    if " ・ " in director:
        body = re.sub(r"(\[镜头\d+\][^。\n]+)(?=。画面主体)", lambda m: re.sub(r" *・ *", " ・ ", m[1]), body)
    return body


def parse_units(text):
    """切分投喂单元，返回 [(标题, 代码框正文)]，兼容 ## 【投喂单元...】 / ### 段N... / ### 第N段... / 代码框内含【画幅风格】"""
    unit_hdr_re = re.compile(r'^(?:##\s*【投喂单元[^\n]*|###+\s*(?:第\s*\d+\s*段|段\s*\d+)[^\n]*)', re.M)
    matches = list(unit_hdr_re.finditer(text))
    units = []
    if matches:
        for i, m in enumerate(matches):
            title = m.group(0).lstrip('#').strip()
            start = m.end()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
            chunk = text[start:end]
            fm = re.search(r'```(?:text|prompt)?\s*\n(.*?)```', chunk, re.S)
            if fm and '【画幅风格】' in fm.group(1):
                units.append((title, fm.group(1)))
            elif '【画幅风格】' in chunk and '【时间轴分镜】' in chunk:
                units.append((title, chunk.strip()))
    if not units:
        # 兜底：直接扫描所有包含【画幅风格】与【时间轴分镜】的代码框或段落
        for idx, fm in enumerate(re.finditer(r'```(?:text|prompt)?\s*\n(.*?)```', text, re.S), 1):
            if '【画幅风格】' in fm.group(1) and '【时间轴分镜】' in fm.group(1):
                units.append((f'段{idx}', fm.group(1)))
    return units


# 兼容三形态时码（MM:SS-MM:SS / Xs-Ys / N-N秒）与全半角【镜头N】及「镜号在前/时码在前」双语序
GC_TIME_RE = re.compile(
    r'(\d{1,2}):(\d{2})(?:[.:](\d{1,2}))?\s*[-~～→]\s*(\d{1,2}):(\d{2})(?:[.:](\d{1,2}))?'
    r'|(\d+(?:\.\d+)?)\s*s\s*[-~～→]\s*(\d+(?:\.\d+)?)\s*s'
    r'|(?:\A|(?<=[\s\[【\]】]))\s*([0-9]|[1-5]\d)(?:\.\d+)?\s*[-~～→]\s*([0-9]|[1-5]\d)(?:\.\d+)?秒',
    re.I)
GC_SHOT_NO_RE = re.compile(r'[\[【]?\s*镜头\s*(\d+)\s*[\]】]?')


def frac_to_sec(frac):
    """秒的小数位 → 秒值（★2026-10-14 Agent 修复：统一小数秒口径）。

    `5`→0.5 · `50`→0.5 · `05`→0.05 —— **按位数换算，不写死 ÷100**。
    原实现写 `fr / 100.0`，把 1 位小数 `.5` 算成 0.05：`00:03.5` → 3.05s。
    闸门 2（字数÷7 对镜长）靠这里的秒值判定，口径错会让边缘稿误放行/误拦截。
    本口径须与总控 `scripts/sd_core.frac_to_sec`、`validate_prompt._frac_to_sec` 三处一致。
    """
    if not frac:
        return 0.0
    return int(frac) / (10 ** len(frac))


def parse_shots(body):
    """解析镜行，返回 [(镜号, 起秒, 止秒, 全行)]，兼容 MM:SS(.s) / Xs-Ys / N-N秒 与全半角镜号。"""
    shots = []
    auto_no = 0
    for line in body.splitlines():
        tm = GC_TIME_RE.search(line)
        if not tm:
            continue
        if tm.group(1) is not None:
            s = int(tm.group(1)) * 60 + int(tm.group(2)) + frac_to_sec(tm.group(3))
            e = int(tm.group(4)) * 60 + int(tm.group(5)) + frac_to_sec(tm.group(6))
        elif tm.group(7) is not None:
            s, e = float(tm.group(7)), float(tm.group(8))
        else:
            s, e = float(tm.group(9)), float(tm.group(10))
        sm = GC_SHOT_NO_RE.search(line)
        auto_no += 1
        no = int(sm.group(1)) if sm else auto_no
        shots.append((no, s, e, line))
    return shots


# 内联拍与旧字段共用四元组，供闸门 2 和 script_feed_diff.py 直接调用。
_SPEECH = (r'[ \t]*([^{}【】（(:：\n\r]+?)[ \t]*(?:[（(]([^）)\r\n]*)[）)])?'
           r'[ \t]*[:：][ \t]*["“]([^{}\n\r]*?)["”][ \t]*')
DLG_BEAT_RE = re.compile(r'\{' + _SPEECH + r'\}')
_TIME = re.compile(r'(\d+(?:\.\d+)?)\s*[-–~]\s*(\d+(?:\.\d+)?)\s*[s秒]\s*[:：]?\s*$')


def parse_lines(body):
    """按出现顺序解析内联拍及旧字段，返回 [(角色, 语气, 台词, 匹配原文)]"""
    out = []
    # 修正：引号定界改非贪婪 `(.*?)"】` —— 台词内嵌引号（如「先认一句"我做得够好了"」）
    # 会把旧的 `[^"]*` 截断或整句漏检（静默失检）。新式以「"】」为唯一收尾锚点。
    # 兼容两种历史行尾字段，新增的内联拍由 DLG_BEAT_RE 解析
    pattern_br = r'【([^【】（(:：\n]+?)(?:[（(]([^）)\n]*)[）)])?\s*[:：]\s*["“](.*?)["”]\s*】'
    pattern_plain = r'台词[：:]\s*(?!无(?:[。\s]|$))([^【】（(:：\n]+?)(?:[（(]([^）)\n]*)[）)])?\s*[:：]\s*["“]([^"”\n]+)["”]'
    matches = list(re.finditer(pattern_br, body))
    matches.extend(re.finditer(pattern_plain, body))
    matches.extend(DLG_BEAT_RE.finditer(body))
    # 混合来稿保持发声顺序，已匹配台词中的引语不重复计数。
    end = 0
    for m in sorted(matches, key=lambda match: match.start()):
        if m.start() >= end:
            out.append((m.group(1).strip(), (m.group(2) or '').strip(), m.group(3), m.group(0)))
            end = m.end()
    return out


def beat_errors(line, duration=None):
    """只传入单镜。分拍用镜内相对秒，首拍也允许省略时码。"""
    if not ('{' in line or '}' in line):
        return []
    pic, _, sound = line.partition('声音：')
    if '{' in sound or '}' in sound:
        return ['声音段不得使用内联拍，OS/VO 只写画外声']
    clean = DLG_BEAT_RE.sub('', pic)
    if '{' in clean or '}' in clean:
        return ['内联台词拍格式错误或 {} 未闭合，须在同一行写完整']
    if re.search('台词[：:]', clean + sound):
        return ['内联拍与行尾台词字段混用']
    errors = []
    end = 0
    for m in DLG_BEAT_RE.finditer(pic):
        if not m[1].strip() or not (m[2] or '').strip() or not m[3].strip():
            errors.append('内联拍缺角色、语气或台词')
        if re.search(r'画外|旁白|独白|\b(?:OS|VO)\b', m[1]+(m[2] or ''), re.I):
            errors.append('画外声应放在声音段')
        action = re.split(r'[；;。{}\n]|背景[：:]|光线[：:]|\d+(?:\.\d+)?\s*[-–~]\s*\d+(?:\.\d+)?[s秒]', pic[m.end():], 1)[0]
        if not action.strip(' \t，,、：:'):
            errors.append('内联台词后须紧跟同拍动作')
        tm = _TIME.search(pic[:m.start()])
        if not tm and pic.count('{') > 1:
            errors.append('同镜多句必须逐句标注镜内时码')
        if tm:
            a, b = map(float, tm.groups())
            if a < end or b <= a or (duration is not None and b > duration + 1e-6):
                errors.append('对白拍时码重叠、倒置或超出本镜')
            elif len(re.findall(r'[\u4e00-\u9fff]', m[3])) > 6*(b-a)+1e-6:
                errors.append('对白拍超过每秒6字，请延长该拍或重排动作')
            end = b
    return errors


# ---------- 闸门 6B · 素材形态（权威 = 总控 references/asset-delivery-modes.md） ----------
MODE_DECL = re.compile(r'素材形态[：:]\s*[（(]?\s*(M[012])')
# ★审计补丁P1：放宽标题前缀——「## 五·补 A｜素材接线单」「### 素材接线单（M1 必备）」同为合规写法，
#   旧正则只认「## 素材接线单」开头，导致带章节序号的稿被判「未附接线单」（实测假告警）。
WIRING_HEAD = re.compile(r'^#{2,3}\s*[^\n]{0,12}素材接线单[^\n]*\n', re.M)
# "已核验/核对一致"类虚假核验断言（排除否定与禁止语境）
FAKE_VERIFY = re.compile(r'(?<![未不])已核验|(?<![未不])核对一致|(?<![未不])核验通过|已与《?资产图册》?一致')
NEG_CTX = re.compile(r'未|不|禁止|不得|没有|无核验|仅适用|非')


def split_wiring(text):
    """把整份交付拆成 (提示词正文, 接线单段)。接线单段不计入稿内图号判定。"""
    m = WIRING_HEAD.search(text)
    if not m:
        return text, ''
    rest = text[m.end():]
    nxt = re.search(r'^##\s', rest, re.M)
    end = m.end() + nxt.start() if nxt else len(text)
    return text[:m.start()] + text[end:], text[m.start():end]


def check_asset_mode(text, mode_arg, fails, warns):
    """闸门 6B：素材形态一致性。返回实际生效形态。"""
    decl = MODE_DECL.search(text)
    if mode_arg in (None, '', 'auto'):
        if decl:
            mode = decl.group(1)
        else:
            mode = 'M1'
            warns.append('闸门6B 未声明素材形态（首行应写「素材形态：M0/M1/M2」）——'
                         '形态未定，本次按默认 M1 判定；未声明不得交付')
    else:
        mode = mode_arg.upper()
        if not decl:
            warns.append(f'闸门6B 未声明素材形态，本次按命令行 --mode {mode} 判定——'
                         '交付稿首行仍须补声明')
        elif decl.group(1) != mode:
            warns.append(f'闸门6B 声明形态 {decl.group(1)} 与 --mode {mode} 不一致，'
                         f'按声明 {decl.group(1)} 判定——请核对')
            mode = decl.group(1)

    prompt_text, wiring_text = split_wiring(text)
    figs_prompt = sorted(set(int(x) for x in re.findall(r'图(\d+)', prompt_text)))
    figs_wiring = sorted(set(int(x) for x in re.findall(r'图(\d+)', wiring_text)))

    if mode == 'M0' and figs_prompt:
        fails.append(f'闸门6B 形态违约：声明 M0（纯提示词）却出现图号 {figs_prompt}'
                     '——图号槽位与 M0 互斥，须删净或改声明 M1')
    if mode == 'M1' and figs_prompt:
        if not wiring_text:
            warns.append(f'闸门6B 形态违约：M1 稿件引用图号 {figs_prompt} 但未附《素材接线单》'
                         '——接线单是 M1 交付必备件（§ 素材接线单）')
        else:
            oob = [f for f in figs_prompt if f not in figs_wiring]
            if oob:
                fails.append(f'闸门6B 稿内图号 {oob} 不在《素材接线单》内'
                             '——用户会去挂一张不存在的图')
            if '不控制' not in wiring_text:
                warns.append('闸门6B 接线单缺少「不控制什么」列/说明'
                             '——一张图被当多张用是主要污染源')
    if mode in ('M0', 'M1'):
        for i, line in enumerate(text.split('\n'), 1):
            if FAKE_VERIFY.search(line) and not NEG_CTX.search(line):
                fails.append(f'闸门6B 虚假核验断言（第 {i} 行，形态 {mode}）'
                             '——本包看不到图，不得声称已核验/与资产图册一致')
                break
    return mode


def speech_seconds(line, tone):
    """估算台词秒数 → (最快可行, 最慢舒适, 字数, lo, hi)
    need_fast = n/hi + pause  ← ★判定基准（V9.0.0：hi 通常 = 7 字/秒）
    need_slow = n/lo + pause  ← 舒适参考
    """
    lo, hi = SPEED_DEFAULT[0], SPEED_DEFAULT[1]
    for pat, a, b, _ in SPEED_BANDS:
        if re.search(pat, tone):
            lo, hi = a, b
            break
    n = len(re.findall(r'[\u4e00-\u9fff\w]', line))
    pause = sum(line.count(c) * p for c, p in PAUSE)
    return n / hi + pause, n / lo + pause, n, lo, hi


def self_test():
    """闸门自身解析自检（★2026-10-14 Agent 新增）。

    锁两类「静默失效」：① 小数秒解算（`.5` 曾被算成 0.05s）；② 投喂单元切分。
    这两类一旦失手，闸门会照打 PASS——假 PASS 比假 FAIL 危险一个量级。
    """
    ok = 0
    for view, valid in (("西侧朝东；画框映射=北左南右", True), ("西侧朝东；画框映射=南左北右", False)):
        errors, _ = check_g7_g8_v76("机位侧=" + view)
        if bool(errors) == valid:
            print("FAIL self-test: G8-PROJECTION", view); ok = 1
    if frac_to_sec('5') != 0.5 or frac_to_sec('50') != 0.5 or frac_to_sec('05') != 0.05 \
       or frac_to_sec(None) != 0.0:
        print('FAIL self-test: frac_to_sec 位数换算错误（.5 应为 0.5s，.05 应为 0.05s）'); ok = 1
    sh = parse_shots('【时间轴分镜】\n'
                     '00:00-00:04 [镜头1] 中景。甲。\n'
                     '00:04-00:08 [镜头2] 近景。甲。\n'
                     '00:08-00:10.5 [镜头3] 特写。甲。\n'
                     '00:10.5-00:15 [镜头4] 全景。甲。')
    if len(sh) != 4:
        print(f'FAIL self-test: parse_shots 应解析 4 镜，实得 {len(sh)}（丢镜即本用例拦截目标）'); ok = 1
    elif abs(sh[2][2] - 10.5) > 1e-9 or abs(sh[3][1] - 10.5) > 1e-9:
        print(f'FAIL self-test: 00:10.5 应解为 10.5s（旧缺陷为 10.05s），实得 {sh[2][2]}'); ok = 1
    unit_md = ('## 【投喂单元 1/1 · 段1】\n'
               '```text\n【画幅风格】16:9 横屏\n【时间轴分镜】\n'
               '00:00-00:04 [镜头1] 中景 · 平视 · 固定。甲开口。声音：无。台词：【甲：“你好。”】\n'
               '```\n')
    us = parse_units(unit_md)
    if len(us) != 1 or '【画幅风格】' not in us[0][1]:
        print(f'FAIL self-test: parse_units 应切出 1 个投喂单元，实得 {len(us)}'); ok = 1
    # ★2026-10-17 闸门5 分档双向用例（原实现写死 >9，两向都会判错）
    #   误杀向：2.5 挂 12 张，文档允许 30 → 必须判合规（旧实现 FAIL）
    if img_gate_check(12, '2.5')[0]:
        print('FAIL self-test: 闸门5 在 model=2.5 挂 12 图应合规（上限 30），旧写死 9 会误杀'); ok = 1
    elif not img_gate_check(31, '2.5')[0]:
        print('FAIL self-test: 闸门5 在 model=2.5 挂 31 图应超限（上限 30），实判合规'); ok = 1
    #   漏放向：2.0 挂 12 张，上限 9 → 必须判超限（旧实现只到 >9 才拦，2~9 张全放过）
    if not img_gate_check(12, '2.0')[0]:
        print('FAIL self-test: 闸门5 在 model=2.0 挂 12 图应超限（上限 9），实判合规'); ok = 1
    elif img_gate_check(5, '2.0')[0]:
        print('FAIL self-test: 闸门5 在 model=2.0 挂 5 图应合规（粉丝实测 ≥3 可跑通），实判超限'); ok = 1
    elif not img_gate_check(10, '2.0')[0]:
        print('FAIL self-test: 闸门5 在 model=2.0 挂 10 图应超限（上限 9），实判合规'); ok = 1
    elif img_gate_check(40, '2.5', 40)[0]:
        print('FAIL self-test: 闸门5 --img-limit 覆盖失效（40 应放行 40 图）'); ok = 1
    sample = "【场景资产】参考@pos-102-图2-初始站位 "
    binding = "镜1起锁定人物空间站位，其中蓝色人偶对应角色甲。"
    if (not check_g7_g8_v76(sample)[0] or check_g7_g8_v76(sample + binding)[0]
            or not check_g7_g8_v76(sample + binding.replace("锁定", "参考图2的"))[0]
            or not check_g7_g8_v76(sample + binding + "再看图2。")[0]):
        print("FAIL self-test: G8-MANNEQUIN"); ok = 1
    bare = "【场景资产】参考@prp-013-图3-测试道具 "
    if not check_g7_g8_v76(bare)[0] or check_g7_g8_v76(bare + "用作道具参考，角色甲右手持握。")[0]:
        print("FAIL self-test: G8-ASSET-USE"); ok = 1
    base = "【站位声明】画左靠墙\n【场景资产】参考@scn-021-图1-空间甲 用作过渡场景参考。\n"
    env = "时间=白昼；光影=西侧柔光；天气=晴；声音=虫鸣"
    left, right = base + "环境落点：" + env, base + "环境起点：" + env
    fig = "；过渡场景图=沿用"
    cases = [(left, right, False), (left + fig, right + fig, False),
             (left + fig, right, True), (left + fig, right.replace("scn-021", "scn-022") + fig, True), (left + fig, right.replace("图1", "图2") + fig, True),
             (left, right.replace("晴", "阴") + "\n环境转场：原因=次日；声音=虫鸣切断", False),
             (left, right + "\n环境转场：原因=换场", True)]
    for value in ("白昼", "西侧柔光", "晴", "虫鸣"):
        cases.extend([(left, right.replace(value, ""), True), (left, right.replace(value, "变化"), True)])
    for a, b, expected in cases:
        if bool(check_g7_g8_v76("", [("甲", a), ("乙", b)])[0]) != expected:
            print("FAIL self-test: G8-ENV", b); ok = 1
    row = "角色甲；姿态=站立；表情=微笑；视线=门口；左手=托盘；右手=空手；动作=刚停步"
    pair = "> 段1表演落点：" + row + "\n> 段2表演起点："
    for value in ("站立", "微笑", "门口", "托盘", "空手", "刚停步"):
        if not check_performance(pair + row.replace(value, "变化"), ["", ""])[0]:
            print("FAIL self-test: G8-ACT", value); ok = 1
    jump = pair + row.replace("站立", "落座") + "\n> 段2表演转场：抵达后入座"
    for text, body, expected in [(pair + row, "", False), (pair, "", True),
                                 (pair + row, "【站位声明】@角色乙（画面左）", True),
                                 (jump, "", True), (jump, "环境转场：原因=换场；声音=脚步止", False)]:
        if bool(check_performance(text, ["", body])[0]) != expected:
            print("FAIL self-test: G8-ACT"); ok = 1
    mode = "> 故事板投喂：自动关联"
    linked = mode + "\n> 段2动作衔接：真实尾帧"
    grid = "【场景资产】参考@stb-101-图1-逐镜板 锁构图，从左至右、逐行向下阅读，第1至1格依次对应镜1至1。"
    shot = "\n【时间轴分镜】\n0s-2s [镜头1] 转身。"
    a = grid + shot
    b = grid.replace("101", "102").replace("图1", "图2") + shot
    actual = b.replace("参考@", first_frame_slot(2) + "参考@").replace(shot, "第1格仅指镜1发展关键帧，起势以输入首帧为准。" + shot)
    swap = linked.replace("真实尾帧", "换机位硬切") + "\n> 段2换机位理由：反打"
    for plan, parts, bad in [(linked,[a,actual],False),(linked,[a,b],True),
                             (linked,[a,actual.replace("段01","段02")],True),
                             (linked,[a+"参考@xxx-001-图3-无效 ",actual],True),
                             (swap,[a,b],False),(swap,[a,actual],True),
                             (mode.replace("自动关联","仅资料"),[a],True),
                             (linked.replace("真实尾帧","非连续（跳时）"),[a,b],False)]:
        if bool(check_storyboards(plan, parts)[0]) != bad:
            print("FAIL self-test: G8-SBD", plan); ok = 1
    if not ok:
        print('[+] gate_check self-test PASSED')
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('path', nargs='?')
    ap.add_argument('--model', default=None)
    ap.add_argument('--assets', type=int, default=None, help='项目资产库总图数（默认读取清单，无清单时为9）')
    ap.add_argument('--img-limit', type=int, default=0, dest='img_limit',
                    help='闸门5 单组图片上限手动覆盖（0=按 --model 分档：2.6→50 / 2.5→30 / 2.0→9 ）。'
                         '2026-10-17 新增：原实现写死 9，不读模型')
    ap.add_argument('--mode', default='auto', choices=['auto', 'M0', 'M1', 'M2', 'm0', 'm1', 'm2'],
                    help='素材形态（V9.0.0）：auto=按交付稿首行「素材形态：Mx」声明判定，'
                         '未声明时按默认 M1 并告警。权威 = references/asset-delivery-modes.md')
    ap.add_argument('--tol', type=float, default=0.8,
                    help='闸门2 判定容差(s)：V9.0.0 以最快档 7 字/秒为判定基准，'
                         '仅当「字数÷7 + 停顿 > 镜长 + tol」才判真念不完。默认 0.8')
    ap.add_argument('--legacy-dialogue', action='store_true', help='只读检查历史行尾台词稿')
    ap.add_argument('--syntax', default='auto', choices=['auto', 'on', 'off'],
                    help='P14 判据级去重：auto=检测到总控机检引擎就一次性拉取 C 系判据'
                         '（取代本脚本原先重复实现的闸门0/1b/2语气位）；on=强制必须有引擎；'
                         'off=只跑投喂层闸门。')
    ap.add_argument('--aspect', default=None, help='画幅（传给机检引擎做 C6b 三处互校）')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()

    if a.self_test:
        sys.exit(self_test())
    if not a.path:
        ap.print_help(); sys.exit(2)

    with open(a.path, encoding='utf-8') as source:
        text = source.read()
    if "[分集接线单](" in text or os.path.basename(a.path) == "04_分镜投喂提示词.md":
        engine = _find_engine()
        if not engine:
            sys.exit("分集接线单需要总控脚本目录中的 episode_assets.py")
        sys.path.insert(0, os.path.dirname(engine))
        try:
            from check_locks import feed_config
            cfg = feed_config(a.path, text, a.model, a.aspect, a.mode.upper() if a.mode != "auto" else None)
            if cfg:
                a.model, a.aspect, a.mode = cfg["model"], cfg["aspect"], cfg["mode"]
            from episode_assets import resolve_episode
            text = resolve_episode(a.path, text)
            director = os.path.join(os.path.dirname(a.path), "03_导演分镜.md")
            if os.path.isfile(director):
                from audit_contract import _segments, frame_rows
                from compile_feed import visible_shots, scene_format, planned_groups, local_units
                with open(director, encoding="utf-8-sig") as source:
                    script = source.read()
                segments = local_units(planned_groups(script,cfg,text)) if scene_format(script) else _segments(script)
                bodies = parse_units(text)
                if len(segments) != len(bodies):
                    raise ValueError("P3 与投喂段数不符")
                for i, ((_, body), (_, unit)) in enumerate(zip(segments, bodies), 1):
                    shots = parse_shots(body)
                    frame_rows(body, shots, i)
                    if visible_shots(shots) != parse_shots(subject_text(unit, body)):
                        raise ValueError(f"段{i} 投喂镜行与 P3 不符")
        except (OSError, ValueError) as error:
            sys.exit(str(error))
        finally:
            sys.path.pop(0)
    a.model = a.model or "2.5"
    catalog = {int(n): (code, name.strip()) for n, code, name in re.findall(
        r"^\s*\|\s*图(\d+)\s*\|\s*(@(?:chr|scn|prp|pos|stb)-\d{3,})\s*\|([^|\n]+)\|", text, re.M)}
    if a.assets is None:
        a.assets = max(catalog, default=9)
    units = parse_units(text)
    if not units:
        print('未找到投喂单元（## 【投喂单元 N/M】格式）'); sys.exit(2)

    print(f'=== 投喂层闸门 + C 系机检（一次跑完）· {os.path.basename(a.path)} · model={a.model} ===')

    warns, fails, infos = [], [], []
    mode = check_asset_mode(text, a.mode, fails, warns)

    print(f'投喂单元：{len(units)} 段  |  闸门2 判定基准：最快档 7 字/秒（V9.0.0）'
          f'  |  素材形态：{mode}（闸门6B · V9.0.0）\n')

    # ---- 闸门 0 · 结构完整性（P14 逐条核对后的保留项）----
    #   ⚠️ 去重必须逐条核对，不能按名字匹配：本节四项经实查，
    #      · 【】闭合 —— C 系无任何配对判据 → **保留在本层**
    #      · 镜号连续 —— C 系只「识别」镜号用于解析，从不校验连续性 → **保留在本层**
    #      · 七段式缺字段 —— 已由 C7 实现 → 摘除
    #      · 【接续状态】残留 —— 已由 C11 实现（FAIL 级）→ 摘除
    previous_no = None
    for ui, (title, body) in enumerate(units, 1):
        for m in re.finditer(r'【[^】\n]*$', body, re.M):
            fails.append(f'闸门0 段{ui}：【 未闭合（行尾缺 】）→ {m.group(0)[:40]}')
        if body.count('【') != body.count('】'):
            fails.append(f'闸门0 段{ui}：【/】数量不等（{body.count("【")} vs {body.count("】")}）')
        for m in re.finditer(r'台词：【[^】\n]*\n', body):
            fails.append(f'闸门0 段{ui}：台词行未见 】 收尾 → {m.group(0)[:40]}')
        nums = [int(x) for x in GC_SHOT_NO_RE.findall(body)]
        if nums:
            if (nums != list(range(nums[0], nums[0] + len(nums))) or nums[0] < 1
                    or (previous_no is not None and nums[0] not in (1, previous_no + 1))):
                fails.append(f'闸门0 段{ui}：镜号不连续 {nums}')
            previous_no = nums[-1]
        # 七段式缺字段 → C7；【接续状态】残留 → C11（P14 摘除，不重复报）

    for ui, (title, body) in enumerate(units, 1):
        shots = parse_shots(body)
        if '【时间轴分镜】' in body:
            timeline = body.split('【时间轴分镜】', 1)[1].split('【音效】', 1)[0]
            for line in timeline.splitlines():
                if not parse_shots(line) and ('{' in line or '}' in line or
                        (not a.legacy_dialogue and re.match(r'\s*台词[：:]', line))):
                    fails.append(f'闸门0 段{ui}：台词不可脱离镜行或跨行')
        for no, start, end, shot in shots:
            for error in beat_errors(shot, end - start):
                fails.append(f'闸门0 段{ui} 镜头{no}：{error}')
            if not a.legacy_dialogue and re.search(r'台词[：:]\s*(?!无(?:[。\s]|$))\S', shot):
                fails.append(f'闸门4 段{ui} 镜头{no}：新稿须将台词内联到动作拍，历史稿可用 --legacy-dialogue')
        dur = (shots[-1][2] - shots[0][1]) if shots else 0
        chars = len(body)
        figs = sorted(set(int(x) for x in re.findall(r'图(\d+)', body)))
        print(f'--- 段{ui}: {title}')
        print(f'    镜数={len(shots)}  段长={dur}s  字数={chars}  引用图号={figs}')

        # 闸门1 节奏档位：10s 以上只有 1-2 镜
        if dur >= 10 and len(shots) <= 2:
            warns.append(f'闸门1 段{ui}：{dur}s 只有 {len(shots)} 镜，需慢节奏白名单或补标点镜')
        # 闸门1b 镜长雷同 —— P14 摘除：与机检 C13 同一判据（≥4 镜、同值占比 ≥70%），由 C13 负责

        # 闸门2 台词时长（以最快档 7 字/秒为判定基准）
        #   P14：原此处的「台词缺语气位 → FAIL（C16b）」已整段摘除——C16b 是同一判据的权威实现
        for index, (no, s, e, shot_text) in enumerate(shots):
            dialogue = parse_lines(shot_text)
            if not dialogue:
                continue
            needs = [speech_seconds(line, tone) for _, tone, line, _ in dialogue]
            need_fast = sum(item[0] for item in needs)
            mid = sum((item[0] + item[1]) / 2 for item in needs)
            # 只有末镜显式声明定格时扣减；否定定格和普通收尾不扣秒。
            freeze = re.search(r'(?:末|最后)\s*([0-9]+(?:\.[0-9]+)?|一)\s*秒\s*(?:硬)?定格', shot_text)
            reserve = 0.0
            if index == len(shots) - 1 and freeze and not re.search(
                    r'不|非|无|禁止|取消', shot_text[max(0, freeze.start() - 4):freeze.start()]):
                reserve = 1.0 if freeze.group(1) == '一' else float(freeze.group(1))
            budget = max(0.0, e - s - reserve)
            if need_fast > budget + a.tol:
                warns.append(f'闸门2 段{ui} 镜头{no}：{len(dialogue)} 句累计最快需 '
                             f'{need_fast:.1f}s，可用仅 {budget}s → 真念不完')
            elif mid > budget + a.tol:
                infos.append(f'闸门2 段{ui} 镜头{no}：累计最快 {need_fast:.1f}s，'
                             f'标准档需 {mid:.1f}s，可用 {budget}s → 需快念（非缺陷）')

        # 闸门3 字数（★ 2026-10-13：按模型分档 —— 2.5 可吃更长提示词）
        w_soft, w_hard = (4800, 5500) if a.model == '2.6' else ((3600, 4000) if a.model == '2.5' else (2900, 3000))
        if chars > w_hard:
            fails.append(f'闸门3 段{ui}：字数 {chars} > {w_hard}（model={a.model} 硬上限），必须压缩')
        elif chars > w_soft:
            warns.append(f'闸门3 段{ui}：字数 {chars} 落在 {w_soft + 1}~{w_hard}（model={a.model}），建议压一轮')

        # 闸门4 可投喂语义
        for bad in ['接下一大分镜', '接下一段', '接分镜', '承接上一段', '接上段']:
            if bad in body:
                fails.append(f'闸门4 段{ui}：含交接话术「{bad}」')
        # 参数行应在代码框外
        # ★P9 修（2026-10-24 全流程自检发现）：旧写法用 `(?<!【画幅风格】)…?aspect_ratio`
        #   做负向后顾——但七段式**法定写法**是 `【画幅风格】16:9 横屏 (aspect_ratio=16:9)`，
        #   `aspect_ratio` 前面隔着「16:9 横屏 (」，后顾永远不成立 →
        #   **每一份合规稿都被判「参数留在代码框内」**。这是条永远亮红灯的死规则。
        #   原意是「参数漏到正文里」才报，故改为：先剥离【画幅风格】整行，再看正文有没有残留。
        _body_wo_aspect = re.sub(r"^【画幅风格】[^\n]*$", "", body, flags=re.M)
        for bad in ('分辨率', 'aspect_ratio'):
            if bad in _body_wo_aspect:
                warns.append(f'闸门4 段{ui}：参数「{bad}」疑似留在代码框内')

        # 闸门5 单组图片数（★2026-10-17 改为按 A 锁模型分档，原写死 9 会误杀 2.5）
        over, img_lim = img_gate_check(len(figs), a.model, a.img_limit)
        if over:
            fails.append(f'闸门5 段{ui}：单段引用 {len(figs)} 个图号 > {img_lim}（model={a.model} 上限）')
        elif len(figs) > 9 and a.model in ('2.5', '2.6'):
            infos.append(f'闸门5 段{ui}：单段引用 {len(figs)} 个图号（{a.model} 上限 {img_lim}，合规）'
                         f'——超过 9 张时请确认每张都有明确职责，多余图位会稀释一致性')

        # 闸门6A 编号一致性（图号是否在资产库范围内）
        oob = [f for f in figs if f > a.assets or (catalog and f not in catalog)]
        try:
            refs = asset_refs(body)
        except ValueError as error:
            fails.append(f"闸门6A 段{ui}：{error}")
            refs = []
        if catalog:
            for code, slot, name in refs:
                entry = catalog.get(int(slot[1:]))
                if not entry or entry[0] != code or name != entry[1]:
                    fails.append(f"闸门6A 段{ui}：{code} 与本集{slot}或名称不匹配")
            if re.search(r"第\d+集图\d+|【变体母版】|【差异】", body):
                fails.append(f"闸门6A 段{ui}：母版来源及变体制作说明须放在视频正文外")
        if oob:
            fails.append(f'闸门6A 段{ui}：引用图号 {oob} 超出资产库（共 {a.assets} 图）')

    print()
    print('=== 投喂层闸门结果 ===')
    _g_fails, _g_warns = check_g7_g8_v76(text, units=units)
    fails.extend(_g_fails)
    warns.extend(_g_warns)

    if fails:
        print(f'FAIL {len(fails)} 条：')
        for x in fails:
            print('  ✗', x)
    if warns:
        print(f'WARN {len(warns)} 条：')
        for x in warns:
            print('  !', x)
    if infos:
        print(f'INFO {len(infos)} 条（非缺陷，仅提示需快念）：')
        for x in infos:
            print('  i', x)
    if not fails and not warns:
        print('  本层闸门全过（0 FAIL 0 WARN）')

    # ---- P14：C 系判据一次性覆盖（取代原先在本脚本里重复实现的闸门0 / 1b / 2语气位）----
    syntax_fail, syntax_warn, syntax_note = run_syntax_engine(
        a.path, a.model, a.aspect, a.syntax)
    if syntax_note:
        print(f'\n=== 机检引擎（C 系）===')
        print(f'  {syntax_note}')
    if syntax_fail or syntax_warn:
        print(f'  机检 FAIL={syntax_fail}  WARN={syntax_warn}（明细见上方 C 系段落）')

    print(f'\n汇总：投喂层 FAIL={len(fails)}  WARN={len(warns)}  |  '
          f'机检 FAIL={syntax_fail} WARN={syntax_warn}  |  素材形态={mode}（闸门6B）')
    if syntax_note.startswith('已按') or syntax_note.startswith('未检测'):
        print('质检入口：本次只跑投喂层闸门（C 系未执行）——交付前务必另跑一次完整质检。')
    else:
        print('质检入口：本脚本一次跑完「投喂层闸门 + C 系机检」，同一判据不再重复检查。')
    sys.exit(1 if (fails or syntax_fail) else 0)


def _find_engine():
    """定位总控机检引擎（套装同级部署时存在；子技能独立安装时可能不存在）。"""
    here = os.path.dirname(os.path.abspath(__file__))
    # sd-feed-engine/scripts → 套装根 → short-drama-director/scripts/validate_prompt.py
    candidates = [
        os.path.join(here, '..', '..', 'short-drama-director', 'scripts', 'validate_prompt.py'),
        os.path.join(here, '..', '..', '..', 'short-drama-director', 'scripts', 'validate_prompt.py'),
    ]
    for c in candidates:
        if os.path.isfile(c):
            return os.path.abspath(c)
    return None



def first_frame_slot(n):
    return f"以〈段{n-1:02d}实际尾帧〉作为镜1首帧，沿画中动作继续。"


def check_storyboards(text, bodies):
    """按投喂方式和逐切点判定核对生产板，不读取项目文件。"""
    modes = re.findall(r"^> 故事板投喂：(.*)$", text, re.M)
    if not modes:
        if re.search(r"^> 段\d+动作衔接：|^\[LOCK\].*value=CLEAN_GRID", text, re.M):
            return ["G8-SBD 缺故事板投喂方式"], []
        return [], ["G8-SBD 未声明故事板投喂方式，旧稿需人工核对"]
    if modes not in (["自动关联"], ["仅资料"]):
        return ["G8-SBD 投喂方式无效或重复"], []
    fails, links, used = [], {}, set()
    for n, value in re.findall(r"^> 段(\d+)动作衔接：(.*)$", text, re.M):
        n = int(n)
        if not 2 <= n <= len(bodies) or n in links:
            fails.append(f"G8-SBD 段{n}切点越界或重复")
        if value in ("真实尾帧", "换机位硬切") or re.fullmatch(r"非连续（[^（）\n]+）", value):
            links[n] = value
        else:
            fails.append(f"G8-SBD 段{n}须选真实尾帧或硬切，禁止以静态构图替代真实首帧")
    swaps = {}
    for value, reason in re.findall(r"^> 段(\d+)换机位理由：(.*)$", text, re.M):
        n = int(value)
        if links.get(n) != "换机位硬切" or n in swaps or not reason.strip():
            fails.append(f"G8-SBD 段{n}换机位理由缺失、重复或切点不连续")
        swaps[n] = reason
    for n, body in enumerate(bodies, 1):
        tag = f"G8-SBD 段{n}"
        if n > 1 and n not in links:
            fails.append(f"{tag}缺动作衔接判定")
        if links.get(n) == "换机位硬切" and n not in swaps:
            fails.append(tag+"缺换机位理由")
        assets = "".join(re.findall(r"【场景资产】([^【\n]*)", body))
        real = links.get(n) == "真实尾帧"
        if (body.count("实际尾帧〉") != int(real) or (real and first_frame_slot(n) not in assets)
                or re.search(r"@(?!stb-|chr-|scn-|pos-|prp-)[a-zA-Z]{3}-|首帧取左格|从中格起|末取左格", body)):
            fails.append(tag+"真实尾帧插槽错位、缺失或使用无效参考")
        if modes == ["仅资料"]:
            if "@stb-" in body:
                fails.append(tag+"仅资料模式禁止挂载故事板")
            continue
        last = len(parse_shots(body.split("【时间轴分镜】")[-1]))
        refs = re.findall(r"参考@stb-\d{3,}-(图\d+)-([^\s@]+) (.*?)(?=参考@|$)", assets)
        if len(refs) != 1 or body.count("@stb-") != 1:
            fails.append(tag+"场景资产须有唯一逐镜板")
            continue
        fig, name, use = refs[0]
        if real and "第1格仅指镜1发展关键帧，起势以输入首帧为准" not in use:
            fails.append(tag+"首格不得替代真实尾帧")
        if (fig in used or not last or "构图" not in use or re.search(r"图\d+", use)
                or re.search(r"预演|技术标注|TECHNICAL_ANNOTATED|SHOT_TEXT", name)
                or not re.search(rf"从左至右.*?逐行向下.*?，第1至{last}格依次对应镜1至{last}(?!\d)", use)):
            fails.append(tag+fig+"逐镜板重复、类型或格镜映射错误")
        used.add(fig)
    return fails, []


def _with_environment(text, bodies):
    # QC 注记留在代码围栏外。兼容旧稿内嵌记录。
    return [body + "\n" + "\n".join(re.findall(
        rf"^> 段{n}(环境(?:起点|落点|转场)：.+)$", text, re.M))
        for n, body in enumerate(bodies, 1)]


def check_performance(text, bodies):
    """读取投喂代码框外的逐人交接记录，按段号与角色核对。"""
    fails, warns = [], []
    fields = ("姿态", "表情", "视线", "左手", "右手", "动作")
    records = {}
    for n, edge, actor, detail in re.findall(r"^> 段(\d+)表演(起点|落点)：([^；\n]+)；(.*)$", text, re.M):
        key = (int(n), edge, actor.strip())
        row = {}
        for pair in detail.split("；"):
            field, _, val = pair.partition("=")
            if field in row or field not in fields or not val.strip():
                fails.append(f"G8-ACT 段{n}{edge} {actor} 字段无效或重复：{field}")
            row[field] = val.strip()
        if key in records or not key[2] or not 1 <= int(n) <= len(bodies):
            fails.append(f"G8-ACT 段{n}{edge} 角色记录重复或无效：{actor}")
        for field in fields:
            if not row.get(field):
                fails.append(f"G8-ACT 段{n}{edge} {actor} 缺{field}")
        records[key] = row
    if not records and not re.search(r"^> 段\d+表演", text, re.M):
        return [], ["G8-ACT 多段稿未附逐人表演交接记录，需人工核对末镜和首镜"]
    for n, body in enumerate(_with_environment(text, bodies)[1:], 1):
        tag = f"G8-ACT 段{n}→{n+1}"
        end = {a: v for (i, e, a), v in records.items() if i == n and e == "落点"}
        start = {a: v for (i, e, a), v in records.items() if i == n+1 and e == "起点"}
        if not end or not start:
            fails.append(f"{tag} 缺表演落点或起点")
        for line in re.findall(r"【站位声明】([^\n]+)", subject_text(body)):
            for actor, pose in re.findall(r"@([^\s（@]+)（画面([^）]*)）", line):
                if actor not in start:
                    fails.append(f"{tag} 首帧角色{actor}缺起点")
                    continue
                for hand, other in (("左手", "右手"), ("右手", "左手")):
                    value = start[actor].get(hand, "")
                    if value and other + value in pose and hand + value not in pose:
                        fails.append(f"{tag} {actor}的{hand}与站位声明相反")
        reason = re.search(rf"^> 段{n+1}表演转场：(\S.*)$", text, re.M)
        if reason and re.search(r"^环境转场：原因=[^；\n]+；声音=\S+", body, re.M):
            continue
        if reason:
            fails.append(f"{tag} 表演转场缺对应环境转场")
        for actor in sorted(end.keys() ^ start.keys()):
            fails.append(f"{tag} {actor}未双向登记")
        for actor in sorted(end.keys() & start.keys()):
            for field in fields:
                if end[actor].get(field) != start[actor].get(field):
                    fails.append(f"{tag} {actor}的{field}不连续")
    return fails, warns


def check_g7_g8_v76(text, units=None):
    """V9.0.0-rev4 逐段空间交接硬检：
    - G7-MOUNT / G7-PENDING：多段稿挂载表 WARN 提醒
    - G8-HANDOFF（段2+ 硬阻断 FAIL）：多段稿自第 2 段起须有可见起势
    - G8-ANCHOR-REPEAT（段2+ 硬阻断 FAIL）：多段稿自第 2 段起，【场景资产】或【站位声明】必须复述房间物理锚点（C17i），防模型重排房间
    """
    fails, warns = [], []
    unit_list = list(units) if units else []
    if unit_list:
        bodies = [u[1] if isinstance(u, tuple) else str(u) for u in unit_list]
        for n, body in enumerate(bodies, 1):
            intro, _, timeline = body.partition("【时间轴分镜】")
            first = parse_shots(timeline)
            start = re.sub(r'“[^”]*”|"[^"]*"', '', intro + (first[0][3] if first else ""))
            if re.search(r"(?:承接|紧接|延续|沿用|接续|保持|同|接)(?:上|前)一?(?:段|镜|片段|镜头)|(?:上|前)一?段(?:收尾|末帧|尾帧|末镜)", start):
                fails.append(f"闸门4 段{n}：首镜依赖未提供的画面，请直接写本段参考图、起势和动作")
            if "【时间轴分镜】" in body and re.search(r"镜序机位|CAM-\d+|空间路线[:：]|跨段空间交接[:：]|(?:机位侧|画框映射|固定可见锚)=|轴线锁定[:：]", body):
                fails.append(f"G8-HANDOFF 段{n}：投喂正文混入内部调度数据，请改写为可见位置和动作")
        sb_fails, sb_warns = check_storyboards(text, bodies)
        fails.extend(sb_fails)
        warns.extend(sb_warns)
    if len(unit_list) > 1:
        act_fails, act_warns = check_performance(text, bodies)
        fails.extend(act_fails)
        warns.extend(act_warns)
        bodies = _with_environment(text, bodies)
        # 老稿无记录时提示人工核对。启用记录后逐个切点比对，转场须说明声音处理。
        if not any(re.search(r"^环境(?:起点|落点|转场)[:：]", b, re.M) for b in bodies):
            warns.append("G8-ENV 多段稿未记录环境起落点，需核对相邻镜的时间、光影、天气、声音")
        else:
            fields = ("时间", "光影", "天气", "声音", "过渡场景图")
            for n, (left, right) in enumerate(zip(bodies, bodies[1:]), 1):
                tag = f"G8-ENV 段{n}→{n+1}"
                states = []
                for label, body in (("落点", left), ("起点", right)):
                    lines = re.findall(rf"^环境{label}[:：](.*)$", body, re.M)
                    state = {}
                    if len(lines) == 1:
                        for part in re.split("[；;]", lines[0].strip().rstrip("。")):
                            key, _, val = part.partition("=")
                            state[key.strip()] = val.strip()
                    for key in fields[:4]:
                        if not state.get(key):
                            fails.append(f"{tag} {label}缺{key}")
                    fig = state.get("过渡场景图")
                    if fig is not None:
                        refs = re.findall(r"参考@(scn-\d{3,}-图\d+-[^\s@]+) ([^@。；\n]*过渡[^@。；\n]*)",
                                          "".join(re.findall(r"【场景资产】([^\n【]*)", body)))
                        matches = [ref for ref, use in refs if len(refs) == 1 or label + "过渡" in use]
                        if fig != "沿用" or len(matches) != 1:
                            fails.append(f"{tag} {label}缺唯一过渡场景图引用或用途")
                        else:
                            state["过渡场景图"] = matches[0]
                    states.append(state)
                jump = re.search(r"^环境转场[:：]原因=([^；;\n]+)[；;]声音=([^\n]+)", right, re.M)
                if jump and not all(v.strip(' 。\r') for v in jump.groups()):
                    jump = None
                if not jump and re.search(r"^环境转场[:：]", right, re.M):
                    fails.append(f"{tag} 转场缺原因或声音处理")
                for key in fields:
                    if states[0].get(key) != states[1].get(key) and (not jump or key == "过渡场景图"):
                        fails.append(f"{tag} {key}不连续")
    # 只对明确挂载的静态白模核对图号及人偶绑定，跳过普通场景母版。
    models = dict(re.findall(r"^### 图(\d+) · [^\n]*3D白模[^\n]*\n(?:(?!^### ).)*?【核心区域初始站位[^】]*】([^\n]*)", text, re.M | re.S))
    # 水平镜头的画右方向为朝向顺时针旋转 90°。只检查明确写出的方位对。
    compass = ("北", "东北", "东", "东南", "南", "西南", "西", "西北")
    for idx, item in enumerate(unit_list or [text], 1):
        body = item[1] if isinstance(item, tuple) else str(item)
        for field in re.findall(r"(?:【(?:核心人物|场景资产|站位声明|时间轴分镜)】|\[镜头\d+\])([^【\n]*)", body):
            if re.search(r"图\d+", re.sub(r"@(?:chr|scn|pos|prp|stb)-\d{3,}-图\d+-", "", field)):
                fails.append(f"G8-ASSET-USE 段{idx}：仅在完整素材标识中写图号，用途直接写动作或控制范围")
        for scene in re.findall(r"【场景资产】([^【\n]*)", body):
            # 逐项检查带编码的裸引用，保留已有括号内用途和前置用途写法。
            for ref in re.finditer(r"参考@(?:scn|pos|prp)-\d+-图\d+-[^\s@，。；]+ *(?=参考@|[。；;]|$)", scene):
                fails.append(f"G8-ASSET-USE 段{idx}：{ref.group()} 缺少本段具体用途")
            # 每个白模只使用紧随自身完整标识的时点与人偶映射。
            for num, use in re.findall(r"参考@pos-\d+-图(\d+)-[^\s@]+ (.*?)(?=参考@|$)", scene):
                binding = re.match(r"镜\d+(?:起|到位后|关键帧|末)锁定人物空间站位，其中([^。；;\n]+)", use)
                pairs = re.findall(r"([^，、,。\s]+?)色人偶对应@?([^，、,。\s]+)", binding[1] if binding else "")
                roles = re.findall(r"(?:^|。)([^。，]+?)位于", models.get(num, ""))
                mapped = [c + r if c + r in roles else c + "色" + r for c, r in pairs]
                if not pairs or (roles and sorted(mapped) != sorted(roles)):
                    fails.append(f"G8-MANNEQUIN 段{idx} 图{num}：请逐人核对「镜号及生效时点锁定人物空间站位，其中×色人偶对应角色名」。")
        for m in re.finditer(r"机位侧=\s*([东西南北]{1,2})侧朝([东西南北]{1,2})\s*[;；]\s*画框映射=\s*(?:([东西南北]{1,2})左([东西南北]{1,2})右|画面左[·：:]\s*([东西南北]{1,2})[^；;\n]*?[／/]\s*画面右[·：:]\s*([东西南北]{1,2}))", body):
            side, look, left, right, left_anchor, right_anchor = m.groups()
            left, right = left or left_anchor, right or right_anchor
            if look not in compass or side != compass[(compass.index(look) + 4) % 8]:
                continue  # 非对心机位不据侧别猜测构图
            i = compass.index(look)
            if left not in {compass[(i - d) % 8] for d in (1, 2, 3)} or right not in {compass[(i + d) % 8] for d in (1, 2, 3)}:
                fails.append(f"G8-PROJECTION 段{idx}：{side}侧朝{look}与{left}左{right}右冲突，横轴应为{compass[i-2]}左{compass[(i+2)%8]}右")

    segs = re.findall(r"(?:^|\n)#{1,3}\s*第\s*\d+\s*段|(?:^|\n)【第\s*\d+\s*段", text)
    is_multi = len(unit_list) >= 2 or len(segs) >= 2
    if not is_multi:
        return fails, warns

    if "逐段参考图挂载表" not in text:
        warns.append("G7-MOUNT 多段投喂稿建议文末附《逐段参考图挂载表》，防止外部平台漏挂角色参考图")
    if "⏳待生成" in text:
        warns.append("G7-PENDING 挂载表内仍存在「⏳待生成」资产，正式投喂前请补齐")

    anchor_pat = re.compile(r"门|窗|桌|椅|墙|柱|台|床|沙发|柜|廊|梯|榻|案|路|坡|阶|树|道|画面[左右中]|前景|中景|背景|中央|画左|画右|左侧|右侧")
    if len(unit_list) >= 2:
        for idx, item in enumerate(unit_list, 1):
            body = item[1] if isinstance(item, tuple) else str(item)
            if idx == 1:
                continue
            # 段 2 及以后：硬阻断（仅对【场景资产】或【站位声明】非空的真实投喂段触发，不干扰空栏单测夹具）
            m_sc = re.search(r"【场景资产】([^【]*)", body)
            m_bl = re.search(r"【站位声明】([^【]*)", body)
            sc_val = m_sc.group(1).strip() if m_sc else ""
            bl_val = m_bl.group(1).strip() if m_bl else ""
            spatial_val = (sc_val + " " + bl_val).strip()
            if spatial_val:
                if not bl_val:
                    fails.append(f"G8-HANDOFF 段{idx}：缺首帧可见位置或空镜起势")
                if not anchor_pat.search(spatial_val):
                    fails.append(f"G8-ANCHOR-REPEAT 段{idx}：第{idx}段【场景资产/站位声明】未复述房间物理坐标或固定家具锚点（C17i）")
                is_c_plus = ("母版" in sc_val and "站位参考" in sc_val)
                is_c_2in1 = (("融合" in sc_val or "二合一" in sc_val) and ("站位" in sc_val or "替换" in sc_val))
                if ("白模" in sc_val or "轴测" in sc_val) and not (is_c_plus or is_c_2in1):
                    fails.append(f"G8-SCHEME-C 段{idx}：带白模/融合图时【场景资产】须明确写清分工：双图分开写明 @场景母版 + 站位参考图 @白模；融合单图写明 融合参考图 @实景等轴测站位图")
    return fails, warns


def run_syntax_engine(path, model, aspect, mode='auto'):
    """调用总控 validate_prompt.py，把 C 系结果并入本次报告。

    返回 (fail_count, warn_count, note)。mode: auto=检测到就跑 / on=必须跑 / off=不跑。
    """
    if mode == 'off':
        return 0, 0, '已按 --syntax off 跳过（仅跑投喂层闸门；建议另行加跑 validate_prompt.py）'
    engine = _find_engine()
    if not engine:
        if mode == 'on':
            return 1, 0, '未找到总控机检引擎 validate_prompt.py（--syntax on 要求必须有）——请先部署 1 总控 + 10 子技能套装'
        return 0, 0, ('未检测到总控机检引擎（子技能独立安装），本次只跑了投喂层闸门；'
                      'C7 七段式 / C2 镜号 / C11 接续状态残留 / C13 镜长雷同 / C16b 语气位 '
                      '需另行加跑 short-drama-director/scripts/validate_prompt.py')
    cmd = [sys.executable, engine, path, '--model', str(model)]
    if aspect:
        cmd += ['--aspect', str(aspect)]
    env = {**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONIOENCODING': 'utf-8'}
    try:
        proc = subprocess.run(cmd, capture_output=True, encoding='utf-8', env=env)
    except OSError as exc:
        return 1, 0, f'机检引擎调用失败（{exc}）——按 fail-closed 判 FAIL'
    out = (proc.stdout or '') + (proc.stderr or '')
    print(out.rstrip())
    if proc.returncode == 3:
        return 1, 0, '机检引擎判定「非投喂稿件」，C 系判据未执行——按 fail-closed 判 FAIL（请核对稿件形态）'
    n_fail = sum(1 for line in out.splitlines() if line.startswith('[-] FAIL'))
    n_warn = sum(1 for line in out.splitlines() if line.startswith('[!] WARN'))
    if proc.returncode not in (0, 1):
        return max(1, n_fail), n_warn, f'机检引擎异常退出（code={proc.returncode}）——按 fail-closed 判 FAIL'
    return n_fail, n_warn, f'机检引擎已跑通（{os.path.basename(engine)} · model={model}）'


if __name__ == '__main__':
    main()
