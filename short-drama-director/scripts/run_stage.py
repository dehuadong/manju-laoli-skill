#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""漫剧老李 AIGC 全流程 Skill · 统一阶段门禁入口 (run_stage.py · V9.0.0-rev4)

将分散在各引擎的阶段检查收口为单入口，避免长流程中漏跑某一环：
    python short-drama-director/scripts/run_stage.py --stage P0  <00_分集立项.md> [--multi-segment]
    python short-drama-director/scripts/run_stage.py --stage P1  <01_剧本.md> [--market domestic|overseas]
    python short-drama-director/scripts/run_stage.py --stage P2  <02_素材接线单.md>
    python short-drama-director/scripts/run_stage.py --stage P3  <03_导演分镜.md>
    python short-drama-director/scripts/run_stage.py --stage P4  <04_分镜投喂提示词.md> [--model 2.6|2.5|2.0] [--aspect 16:9|9:16|21:9]
    python short-drama-director/scripts/run_stage.py --stage P45 <预演故事板.md>
    python short-drama-director/scripts/run_stage.py --stage FULL <04_分镜投喂提示词.md>
    python short-drama-director/scripts/run_stage.py --stage QC  <00_分集立项.md>
    python short-drama-director/scripts/run_stage.py --self-test
"""
import argparse
import os
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(SCRIPT_DIR)
SUITE_DIR = os.path.dirname(BASE_DIR)

SCRIPTS = {
    "check_locks": os.path.join(SCRIPT_DIR, "check_locks.py"),
    "validate_episode": os.path.join(SUITE_DIR, "sd-script-engine/scripts/validate_episode.py"),
    "check_asset_blocks": os.path.join(SCRIPT_DIR, "check_asset_blocks.py"),
    "gate_check": os.path.join(SUITE_DIR, "sd-feed-engine/scripts/gate_check.py"),
    "audit_contract": os.path.join(SCRIPT_DIR, "audit_contract.py"),
    "check_p45": os.path.join(SUITE_DIR, "sd-storyboard-engine/scripts/check_p45.py"),
}


def _run(label, cmd):
    print(f"\n=== [{label}] ===")
    res = subprocess.run(cmd)
    if res.returncode != 0:
        print(f"[-] FAILED: {label} (exit={res.returncode})")
        return False
    print(f"[+] PASSED: {label}")
    return True


def self_test():
    missing = [k for k, p in SCRIPTS.items() if not os.path.isfile(p)]
    if missing:
        print(f"[-] run_stage.py self-test FAILED: missing scripts {missing}")
        return 1
    print(f"[+] run_stage.py self-test PASSED ({len(SCRIPTS)} stage scripts wired)")
    return 0



def episode_report(folder, cfg):
    """Collect stage results without writing checklists or generated briefs."""
    from pathlib import Path
    home = Path(folder).resolve()
    report = home / "_内部" / "质检核销报告.md"
    if report.resolve() != report:
        raise ValueError("核销报告路径越界")
    stages = [
        ("P0", "00_分集立项.md"),
        ("P1", "01_polished/POLISHED_SCRIPT.md"),
        ("P2", "02_素材接线单.md"),
        ("P3", "03_导演分镜.md"),
        ("P4", "04_分镜投喂提示词.md"),
    ]
    if "+黑白预演" in cfg["values"]["故事板"]:
        stages.append(("P45", "故事板/预演故事板.md"))
    stages.append(("FULL", "04_分镜投喂提示词.md"))
    results = []
    logs = []
    for stage, name in stages:
        target = home / name
        if target.resolve() != target:
            raise ValueError("检查输入路径越界")
        proc = subprocess.run([sys.executable, os.path.abspath(__file__), "--stage", stage, str(target)],
                              capture_output=True, encoding="utf-8", errors="replace",
                              env={**os.environ, "PYTHONUTF8": "1"})
        results.append((stage, name, proc.returncode))
        proc.stdout = proc.stdout.replace(str(home) + os.sep, "")
        logs.append(f"## {stage} 检查记录\n\n```text\n{(proc.stdout + proc.stderr).strip()}\n```")
    ok = not any(status for _, _, status in results)
    lines = [f"# {home.name} · 质检核销报告", "", "全剧版本 " + cfg["version"],
             "分集覆盖 " + ("、".join(cfg["overrides"]) or "无"),
             "", "[凭证与分集要求](../00_分集立项.md) · [分镜](../03_导演分镜.md) · [连续性复核](连续性复核.md)",
             "", "阶段机检" + ("通过" if ok else "未通过") + "。P4 检查本集投喂，FULL 联合读取全剧依据与分集文件，警告保留。"
             "机检不替代人工复核，创作判断、表演效果、实图及成片验收待人工复核。",
             "", "|阶段|输入|结论|", "|---|---|---|"]
    for stage, name, status in results:
        lines.append(f"|{stage}|[{name}](../{name})|{'未通过' if status else '通过'}|")
    if not any(step == "P45" for step, _ in stages):
        lines.append("|P45|未选黑白预演|不适用|")
    if (home / "_内部/故事板逐格验收.md").is_file():
        lines.extend(["", "[逐格视觉验收](故事板逐格验收.md) · 实图状态按 CT4-VIS 独立登记。"])
    report.parent.mkdir(exist_ok=True)
    report.write_text("\n".join(lines) + "\n\n" + "\n\n".join(logs) + "\n", encoding="utf-8")
    print(report, "PASSED" if ok else "FAILED")
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description="漫剧老李 Skill 统一阶段门禁入口")
    ap.add_argument("--stage", choices=["P0", "P1", "P2", "P3", "P4", "P45", "FULL", "QC"], help="目标阶段")
    ap.add_argument("file", nargs="?", help="待检查的 Markdown 文件路径")
    ap.add_argument("--multi-segment", action="store_true", help="P0 多段任务（追加 D 锁必填）")
    ap.add_argument("--market", default="domestic", choices=["domestic", "overseas"], help="P1 发行市场合规轨（默认 domestic 国内精品 12.1 全量合规）")
    ap.add_argument("--model", default="2.5", choices=["2.6", "2.5", "2.0"], help="P4 模型版本")
    ap.add_argument("--aspect", default="16:9", help="P4 成片画幅")
    ap.add_argument("--self-test", action="store_true", help="自检脚本接线完整性")
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    if not args.stage or not args.file:
        ap.print_help()
        return 2

    if not os.path.isfile(args.file):
        print(f"[!] 文件不存在：{args.file}")
        return 2

    sys.path.insert(0, os.path.dirname(SCRIPTS["check_locks"]))
    import check_locks
    try:
        cfg = check_locks.episode_config(args.file, multi=args.multi_segment)
        if cfg and cfg.get("permission") and args.stage == "P1":
            from pathlib import Path
            text = Path(args.file).read_text(encoding="utf-8-sig")
            lines = check_locks.check_script(cfg, text)
            print(f"P1 {cfg['strategy']} / {cfg['permission']}，{len(lines)} 句，保护 {len(cfg['protections'])} 项。语义与时点须人工复核。")
        if cfg and cfg.get("permission") and args.stage in ("P3", "P4", "FULL", "QC"):
            if check_locks._field(cfg["plan"], "剧本状态") != "已确认":
                raise ValueError("剧本待确认，保留原版下游与核销报告")
        if cfg and args.stage in ("P4","P45","FULL","QC"):
            from compile_feed import scene_format, planned_groups
            director = cfg["folder"] / "03_导演分镜.md"
            if director.is_file():
                source = director.read_text(encoding="utf-8-sig")
                if scene_format(source):
                    planned_groups(source,cfg)
        if args.stage == "QC":
            if not cfg or os.path.basename(args.file) != check_locks.PLAN:
                raise ValueError("QC 须指定 00_分集立项.md")
            return episode_report(os.path.dirname(args.file), cfg)
        if cfg:
            for key in ("model", "aspect", "market"):
                explicit = any(a.split("=")[0] == "--" + key for a in sys.argv[1:])
                if explicit and getattr(args, key) != cfg[key]:
                    raise ValueError(f"--{key} 与有效立项冲突，请先登记分集覆盖")
                setattr(args, key, cfg[key])
    except (ValueError, OSError) as error:
        print("[-]", error)
        return 1
    ok = True
    if args.stage == "P0":
        cmd = [sys.executable, SCRIPTS["check_locks"], args.file]
        if args.multi_segment:
            cmd.append("--multi-segment")
        ok = _run("P0 锁凭证硬检 (check_locks.py)", cmd)
    elif args.stage == "P1":
        ok = _run(f"P1 剧本 12.1 合规与可拍性机检 (validate_episode.py --market {args.market})",
                  [sys.executable, SCRIPTS["validate_episode"], args.file, "--market", args.market])
    elif args.stage == "P2":
        ok = _run("P2 资产块结构机检 (check_asset_blocks.py)",
                  [sys.executable, SCRIPTS["check_asset_blocks"], args.file])
    elif args.stage in ("P3", "FULL"):
        scope = "p3" if args.stage == "P3" else "full-project"
        ok = _run(f"{args.stage} {scope} 联合检查",
                  [sys.executable, SCRIPTS["audit_contract"], args.file, "--delivery", scope])
    elif args.stage == "P45":
        ok = _run("P4.5 预演故事板机检 (check_p45.py)",
                  [sys.executable, SCRIPTS["check_p45"], args.file])
    elif args.stage == "P4":
        ok1 = _run("P4 投喂层闸门 + C系机检 (gate_check.py)",
                   [sys.executable, SCRIPTS["gate_check"], args.file,
                    "--model", args.model, "--aspect", args.aspect])
        ok2 = _run("P4 交付契约核销 (audit_contract.py)",
                   [sys.executable, SCRIPTS["audit_contract"], args.file])
        ok = ok1 and ok2
    print(f"\n=== 阶段 {args.stage} 总结论：{'PASSED' if ok else 'FAILED'} ===")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
