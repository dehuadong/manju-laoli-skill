"""Resolve a series library for existing P2/P4 checks without writing a combined draft."""
import re
from pathlib import Path


def _require(condition, message):
    if not condition:
        raise ValueError("资产库校验失败，" + message)


def _read(path):
    return path.read_text(encoding="utf-8-sig")


def _card_path(folder, link, library):
    match = re.fullmatch(r"\[((?:CHR|SCN|PRP|POS|STB)-\d{3,})\]\(([^)]+\.md)\)", link)
    _require(match, f"全剧编号或链接无效 {link}")
    path = (folder / match[2]).resolve()
    _require(library in path.parents and path.is_file(), f"资产路径无效 {link}")
    return match[1], path


def archived_slots(wiring):
    """已退役且明确不挂视频的内部记录，不进入本集生产清单。"""
    return {f[0] for line in wiring.splitlines() if line.startswith("|图")
            for f in [line.strip("|").split("|")] if len(f) == 12
            and f[7].strip().startswith("导演内部预演") and "不挂视频" in f[7]
            and f[3] != "无文字故事板" and f[3].endswith("故事板")}


def resolve_episode(filename, text, *, cards=None):
    """Leave legacy and independent feed files unchanged."""
    path = Path(filename).resolve()
    episode = path.parent
    is_p2 = path.name == "02_素材接线单.md"
    if not is_p2 and "[分集接线单](" not in text and path.name != "04_分镜投喂提示词.md":
        return text
    p2 = episode / "02_素材接线单.md"
    if is_p2:
        header, wiring, feed = "", text, ""
    else:
        _require("[分集接线单](02_素材接线单.md)" in text and text.count("## P4 ·") == 1,
                 "缺分集接线单链接或 P4 标题")
        header, tail = text.split("## P4 ·")
        wiring, feed = _read(p2), "## P4 ·" + tail
        _require("## P2" not in text, "P4 重复嵌入资产")
    library = (episode.parent / "素材资产").resolve()
    archive = archived_slots(wiring)
    index = {}
    origins = {}
    usage = {}
    for line in _read(library / "00_全剧资产索引.md").splitlines():
        if not line.startswith("|["):
            continue
        fields = line.strip("|").split("|")
        _require(len(fields) == 6, "索引列缺失")
        link, name, origin, parent, category = fields[:5]
        if category.startswith("视频故事板/") and not link.startswith("[STB-"):
            # 旧索引允许保留已退出生产的目录，活动接线仍须通过编号和来源检查。
            continue
        uid, card = _card_path(library, link, library)
        first = origin.partition("集")[2]
        _require(card.name == f"{uid.lower()}-{first}-{name}.md",
                 f"提示词文件名与全剧编号、首用图号或名称不符 {uid} {card.name}")
        group = {"SCN": "场景", "PRP": "道具"}.get(uid[:3])
        if group:
            _require(card.parent == library / group, f"{uid} 必须直接存放于{group}目录")
        _require(uid not in index and origin not in origins and re.fullmatch(r"第\d+集图\d+", origin),
                 f"索引重复或来源无效 {uid} {origin}")
        for ref in fields[5].split("、"):
            _require(ref not in usage and re.fullmatch(r"第\d+集图\d+", ref), f"使用记录重复或无效 {ref}")
            _require(ref.partition("集")[2] == first, f"复用须沿用首用图号 {uid} {origin} → {ref}")
            usage[ref] = uid
        _require(usage.get(origin) == uid, f"缺首用记录 {origin}")
        index[uid] = (card, name, origin, parent)
        origins[origin] = uid
    ep = re.match(r"第\d+集", episode.name)
    _require(ep and "|全剧编号|处理|母版|" in wiring, "缺集号或接线表头")
    _require("## P2.5" not in wiring and "## P4 ·" not in wiring, "接线单含重复正文")
    prompts, seen, codes = [], set(), set()
    _require(not re.search(r"^#{1,6} +图\d+|^```text", wiring, re.M), "接线单重复出词")
    rows = []
    for line in wiring.splitlines():
        if not re.match(r"^\|\s*图\d+\s*\|", line):
            rows.append(line)
            continue
        fields = [v.strip() for v in line.strip("|").split("|")]
        _require(len(fields) == 12, f"接线列数错误 {fields[0]}")
        slot, code, name, view = fields[:4]
        if slot in archive:
            continue
        link, mode, src = fields[-3:]
        uid, card = _card_path(episode, link, library)
        _require(uid in index and slot not in seen and code not in codes, f"未登记或重复 {slot} {uid}")
        seen.add(slot)
        codes.add(code)
        registered, title, origin, parent = index[uid]
        kind, serial = uid.split("-")
        expected_kind = next((k for token, k in (("白模", "POS"), ("故事板", "STB"),
                                                 ("角色", "CHR"), ("静物", "PRP"), ("场景", "SCN"))
                              if token in view), kind)
        for target in re.findall(r"\]\(([^)]+\.md)\)", fields[8]):
            _require((episode / target).resolve() == card, f"提示词链接错绑 {slot} {uid}")
        _require(card == registered and name == title and kind == expected_kind
                 and code == f"@{kind.lower()}-{serial}",
                 f"接线与索引不一致 {slot} {uid}")
        source = src.replace("本集", ep[0])
        local = ep[0] + slot
        _require(usage.get(local) == uid, f"全剧编号错绑 {local} {uid}")
        expected = "复用" if origin != local else "新建" if parent == "—" else "变体"
        _require(mode == expected and (source == origin if mode == "复用" else
                 src == "—" if mode == "新建" else origins.get(source) == parent),
                 f"处理或母版错误 {slot} {uid}")
        body = _read(card).strip()
        heading = f"# {uid} · {name} · "
        _require(body.startswith(heading + view) and body.count("```text") == 1,
                 f"提示词标题或块错误 {uid}")
        spec, _, prompt = body[len(heading):].partition("\n")
        block = re.fullmatch(r"```text\n(.+?)\n```(?:\n+Voice Description[^\n]+)?", prompt.strip(), re.S)
        _require(block and block[1].strip(), f"空提示词或格式错误 {uid}")
        if parent != "—":
            _require(re.fullmatch(r"【变体母版】[^\n]+\n【差异】[^\n]+", block[1]), f"变体只写母版与差异 {uid}")
            _require(parent in index and index[parent][3] == "—" and parent.split("-")[0] == kind
                     and f"【变体母版】{parent}\n" in prompt and index[parent][0].is_file(),
                     f"母版错误 {uid}")
            prompt = prompt.replace("【变体母版】" + parent, "【变体母版】" + src)
        else:
            _require("【变体母版】" not in prompt, f"基础资产误写变体 {uid}")
        if cards is not None:
            base_id = parent if parent != "—" else uid
            cards[slot] = dict(uid=uid, fields=fields, body=body, base_id=base_id,
                               base=_read(index[base_id][0]) if parent != "—" else body)
        if mode != "复用":
            prompts.append(f"### {slot} · {code} · {name} · {spec}\n\n{prompt.strip()}")
        rows.append("|" + "|".join(fields[:-3] + fields[-2:]) + "|")
    _require(seen, "接线单为空")
    _require(all(not key.startswith(ep[0] + "图") or key[len(ep[0]):] in seen for key in usage),
             "接线单遗漏本集图号")
    catalog = "\n".join(rows).replace("|" + "---|" * 12, "|" + "---|" * 11, 1).replace("|全剧编号|处理|", "|处理|")
    parts = [header, catalog]
    if prompts:
        parts.extend(["## P2.5 · 资产出图提示词", *prompts])
    return "\n\n".join(part.strip() for part in [*parts, feed] if part) + "\n"
