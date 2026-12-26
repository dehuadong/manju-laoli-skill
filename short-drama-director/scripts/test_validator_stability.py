"""校验器稳定性回归；仅用标准库，临时样本不写入项目。"""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
DIRECTOR = ROOT / 'short-drama-director/scripts'
FEED = ROOT / 'sd-feed-engine/scripts'
sys.path[:0] = [str(DIRECTOR), str(FEED)]
import validate_prompt as validator
import audit_contract as audit
import gate_check as gate
import script_feed_diff as diff


class PictureInheritanceTests(unittest.TestCase):
    def test_camera_data_stays_in_archive(self):
        from types import SimpleNamespace
        for line in ("镜序机位：", "CAM-012 2/3/4/0", "2/3/4/0 1/2/3/-7"):
            with self.assertRaisesRegex(ValueError, "重复机位数据"):
                audit._camera(SimpleNamespace(segments=[(1, line)], director=line))

    def test_archive_data_stays_out_of_boards(self):
        audit.check_visible_copy('近景，50mm，侧面平视。画左人物望向门边。“还差两米。”', '样稿')
        for text in ('空间路线：入口→台阶', '机位侧=南侧朝北', '段2逐格投影', '高差+0.4米', '领先两米', 'CAM-003', '面朝北方', '南低北高', '向前走3米', '摄影机坐标(1,2,3)'):
            with self.assertRaisesRegex(ValueError, "档案参数"):
                audit.check_visible_copy(text, '样稿')

    def test_same_moment_and_camera(self):
        line = "[镜头1] 全景 ・ 35mm ・ 平视 ・ 微推。画面主体：抬手。背景：窗边，晨光。声音：风。"
        body = "|镜1|垂手|左手抬至肩前|掌心向外|"
        shots = [(1, 0, 2, line)]
        frames = audit.frame_rows(body, shots, 1)
        panel = "第1格：" + audit.frame_cells(frames)[0]
        audit.check_cells(panel, audit.frame_cells(frames), "测试")
        preview = "## 段1\n" + panel.replace("：", "：〔镜1 全景〕")
        audit.check_preview_frames(preview, [frames])
        for old, new in (("左手", "右手"), ("35mm", "85mm"), ("晨光", "晚霞")):
            with self.assertRaises(ValueError):
                audit.check_preview_frames(preview.replace(old, new), [frames])
        with self.assertRaises(ValueError):
            audit.frame_rows(body.split("|")[0], shots, 1)
        with self.assertRaises(ValueError):
            audit.check_cells("第1格：错误动作", audit.frame_cells(frames), "逐镜板")

    def test_no_visual_pass_by_default(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "_内部"
            path.mkdir()
            file = path / "故事板逐格验收.md"
            c = SimpleNamespace(home=path.parent, root=path.parent, board="", frames=[], auto=True, cfg={"mode":"M1"},
                cards={"图5":dict(uid="STB-001", body="第1格：平视", fields=[""]*8)})
            row = "|图5|格1|待生成|无|无|查视线|"
            file.write_text(row, encoding="utf8")
            self.assertIn("未验收 1 格", audit._visual(c))
            for bad in (row.replace("待生成", "通过"), row+"\n"+row, row.replace("格1","格2")):
                file.write_text(bad, encoding="utf8")
                with self.assertRaises(ValueError):
                    audit._visual(c)
            file.write_text(row, encoding="utf8")
            c.cfg["mode"] = "M2"
            with self.assertRaises(ValueError):
                audit._visual(c)


class CameraProjectionTests(unittest.TestCase):
    def test_spatial_asset_wiring(self):
        cards = {
            "图3": dict(uid="SCN-001", fields=["图3", "@scn-001", "庭院", "五宫格", "1", "", "", "视频候选"]),
            "图4": dict(uid="POS-001", fields=["图4", "@pos-001", "对坐", "轴测", "1", "", "", "视频候选"]),
            "图5": dict(uid="STB-001", fields=["图5", "@stb-001", "会面", "逐镜板", "1"]),
        }
        scene = "参考@scn-001-图3-庭院 取石桌和树影。"
        pose = "参考@pos-001-图4-对坐 镜1起锁定人物空间站位，其中蓝色人偶对应甲。"
        audit.check_spatial_refs("【场景资产】" + scene + pose, cards, 1)
        for bad in (scene, pose, scene + pose + pose, scene + pose.split(" 镜")[0]):
            with self.assertRaises(ValueError):
                audit.check_spatial_refs("【场景资产】" + bad, cards, 1)
        audit.check_board_refs(scene + pose, cards, "STB-001")
        for optional in ("第1格：画左人物抬头。", scene, pose):
            audit.check_board_refs(optional, cards, "STB-001")
        for bad in (scene + "参考@图4 对坐。", scene + pose.replace("对坐", "错名"),
                    scene + pose.replace("对坐 ", "对坐"), scene + pose.replace("图4", "图3")):
            with self.assertRaises(ValueError):
                audit.check_board_refs(bad, cards, "STB-001")
        with self.assertRaises(ValueError):
            audit.check_board_refs("参考@图3 庭院。", cards, "STB-001")

    def test_grid_aspect(self):
        audit._check_layout("单格16:9，净画区8:3，3列2行", "16:9", 6, "grid")
        audit._check_layout("单格9:16，净画区27:16，3列1行", "9:16", 3, "bridge")
        for wrong in ("单格16:9，净画区16:9，3列2行", "单格9:16，净画区8:3，3列2行"):
            with self.assertRaises(ValueError):
                audit._check_layout(wrong, "16:9", 6, "grid")

    def test_projection(self):
        points = {"左": (0,-1,0), "右": (0,1,0), "后": (3,0,0)}
        shot = audit._project((2,0,0,0), "东侧朝西", 36, "16:9", points)
        self.assertIn("左(0.0,50.0)", shot)
        self.assertIn("右(100.0,50.0)", shot)
        self.assertIn("后在机后", shot)
        self.assertIn("出框", audit._project((2,0,0,0), "东侧朝西", 85, "16:9", points))
        with self.assertRaises(ValueError):
            audit._project((2,0,0,91), "东侧朝西", 36, "16:9", points)

    def test_planning(self):
        for view, expected in [("五宫格场景图", True), ("轴测白模", True), ("特效形态参考", False),
                               ("同机位透视实景", False)]:
            self.assertEqual(audit._planning(dict(uid="SCN-101", fields=[""]*3+[view])), expected)


class EffectTests(unittest.TestCase):
    def scene(self):
        from types import SimpleNamespace
        doc = (ROOT / 'sd-xuanhuan-engine/references/noncombat-vfx.md').read_text(encoding='utf8')
        rows = [l for l in doc.splitlines() if l.startswith('|异象1')]
        shot = lambda n, act, snd: f"00:0{n}-00:0{n+1} [镜头{n}] 画面主体：{act}。背景：水面。声音：<{snd}>。"
        body = "\n".join([shot(1, "风停", "安静"), shot(2, "船头翘离墙面，船尾越过画框", "纸面轻响"),
                          shot(3, "船头贴上河面，船底压出水纹", "水声渐弱")])
        frames = [(), ("", "", "", "纸边投下细影", "船尾越过画框"),
                  ("", "", "船头贴上河面", "水纹外扩", "停稳")]
        return SimpleNamespace(script="△ 壁画里的船驶入河面", director="【超自然事件】\n" + "\n".join(rows),
                               segments=[(4, body)], gate=gate, frames=[frames], cards={}, units=[])

    def test_effect_contract(self):
        for scope in ("p3", "agent-bundle", "full-project"):
            self.assertIn("CT4-CAM", [x.code for x in audit.contracts(scope)])
            self.assertIn("CT4-VFX", [x.code for x in audit.contracts(scope)])
        c = self.scene()
        self.assertIn("2 个特效镜", audit._effects(c))
        for old, new in [("段1镜2", "段1镜4"), ("段1镜3", "段1镜2"), ("出现、", ""),
                         ("作用、结果", "结果、作用"), ("来源=", "描述="), ("纸边投下细影", "纸边发光"),
                         ("纸面轻响", "无声"), ("船头翘离墙面", "船已到达"), ("入口=船头贴上河面", "无"),
                         ("船尾越过画框", "船尾未动"), ("驶入", "离开"), ("文字", "图8")]:
            with self.subTest(old=old), self.assertRaises(ValueError):
                c = self.scene()
                c.director = c.director.replace(old, new)
                audit._effects(c)

    def test_effect_reference_and_cut(self):
        c = self.scene()
        c.director = c.director.replace("文字", "图4")
        c.cards = {"图4": {"uid":"SCN-012", "fields":["图4", "@scn-012", "纸舟水面", "", "1"]}}
        c.units = ["【场景资产】参考@scn-012-图4-纸舟水面 锁纸边。"]
        self.assertTrue(audit._effects(c))
        c.units = ["【场景资产】参考@scn-012-图5-纸舟水面 锁纸边。"]
        with self.assertRaises(ValueError):
            audit._effects(c)
        c = self.scene()
        c.frames[0][2] = ("", "", "空景", "水纹外扩", "停稳")
        with self.assertRaises(ValueError):
            audit._effects(c)

    def test_effect_optional_and_legacy(self):
        c = self.scene()
        c.director = ""
        c.script = "△ 大雨落下。\n甲：我梦见你凭空消失了。"
        self.assertIsNone(audit._effects(c))
        self.assertFalse(c.effect_review)
        c.script = "△ 画像中的人凭空消失。"
        self.assertIsNone(audit._effects(c))
        self.assertTrue(c.effect_review)
        c.director = "【超自然事件】"
        with self.assertRaises(ValueError):
            audit._effects(c)


class StageEntryTests(unittest.TestCase):
    def test_stage_entry_from_unrelated_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run([sys.executable, DIRECTOR / "run_stage.py", "--self-test"],
                                    cwd=folder, capture_output=True, encoding="utf8")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_documented_entry(self):
        for directory in [DIRECTOR.parent, ROOT / "sd-feed-engine", ROOT / "sd-qc-engine"]:
            for doc in directory.rglob("*.md"):
                if doc.name != "CHANGELOG.md":
                    self.assertNotRegex(doc.read_text(encoding="utf8"),
                                        r"(?<!short-drama-director/scripts/)run_stage\.py --stage", str(doc))


class ContractRegistryTests(unittest.TestCase):
    def test_registry_and_init_scopes(self):
        import re
        items = audit.CONTRACT_ITEMS_FULL
        self.assertEqual(audit.contract_errors(items), [])
        codes = {item.code for item in items}
        self.assertEqual(codes, set(re.findall(r"CT[1-6]-[A-Z0-9]+", Path(audit.__file__).read_text(encoding="utf8"))))
        for scope in audit.ALL:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                audit.print_init_checklist(delivery=scope)
            shown = re.findall(r"\| (CT[1-6]-[A-Z0-9]+) \|", out.getvalue())
            self.assertEqual(shown, [item.code for item in items if scope in item.scopes])
        self.assertIn("CT4-BLK", [x.code for x in audit.contracts("p3")])
        self.assertNotIn("CT4-BLK", [x.code for x in audit.contracts("feed-only")])

    def test_invalid_contract(self):
        item = audit.CONTRACT_ITEMS_FULL[0]
        self.assertTrue(audit.contract_errors([item, item]))
        for change in (dict(authority="missing.md"), dict(check=None), dict(scopes=("unknown",))):
            self.assertTrue(audit.contract_errors([item._replace(**change)]))

    def test_feed_variants_per_shot(self):
        from compile_feed import bind_shot, shot_variants
        first, last = "甲@chr-001-图1-常服 ", "甲@chr-002-图2-礼服 "
        head = "甲参考" + first[1:] + "出场。甲参考" + last[1:] + "入席。"
        prefix = "- 造型绑定：段1 甲 "
        assigned = shot_variants(prefix + "镜1-2=图1 镜3=图2", 1, head, 3)
        self.assertEqual(bind_shot("@甲转身", 2, {"甲": last}, assigned), first + "转身")
        self.assertEqual(bind_shot("@甲落座", 3, {"甲": first}, assigned), last + "落座")
        for bad in ("", "镜1=图3", "镜1-3=图1 镜3=图2", "镜4=图1", "镜1=图1"):
            with self.assertRaises(ValueError):
                bind_shot("@甲抬手", 2, {"甲": last}, shot_variants(prefix + bad, 1, head, 3))

    def test_cut_policy(self):
        from compile_feed import cut_plan
        link = "> 段2动作衔接："
        swap = "\n> 段2换机位理由：反打看清来人"
        self.assertEqual(cut_plan(link + "真实尾帧", 2), ("真实尾帧", ""))
        self.assertEqual(cut_plan(link + "换机位硬切" + swap, 2), ("换机位硬切", "反打看清来人"))
        self.assertEqual(cut_plan(link + "非连续（次日）", 2), ("非连续（次日）", ""))
        for invalid in ("图3", "", "换机位硬切", "真实尾帧" + swap, "非连续（）", "非连续（次日）" + swap):
            with self.assertRaises(ValueError):
                cut_plan(link + invalid, 2)

    def test_shared_cut_inherits_last_frame(self):
        from compile_feed import check_cut
        before = ("特写", "特写。", "抬头", "看向右", "仰望")
        after = ("中景", "中景。", "仰望", "伸手", "接住")
        check_cut("真实尾帧", before, after)
        with self.assertRaises(ValueError):
            check_cut("真实尾帧", before, before)
        with self.assertRaises(ValueError):
            check_cut("换机位硬切", before, after)

    def test_feed_uses_visible_action(self):
        from compile_feed import visible_action
        spoken = '0-1s{@甲（低声）：“高出两米的门。”}'
        source = "切内景，机位侧=南侧朝北；画框映射=西左东右。" + spoken + "望向高出两米的平台。"
        self.assertEqual(visible_action(source), "切内景。" + spoken + "望向较高处的平台。")
        for tag in ("承接上一段收尾", "首帧紧接上一镜"):
            unit = "【站位声明】画左站立\n【时间轴分镜】\n00:00-00:02 [镜头1] " + tag
            self.assertTrue(any("首镜依赖" in e for e in gate.check_g7_g8_v76(unit, [unit])[0]))
        for tag in ("CAM-001", "空间路线：", "机位侧=北侧朝南"):
            unit = "【站位声明】门边\n" + tag + "\n【时间轴分镜】"
            self.assertTrue(any("G8-HANDOFF" in e for e in gate.check_g7_g8_v76(unit, [unit])[0]))

    def test_p3_before_and_after_feed(self):
        from types import SimpleNamespace
        line = "00:00-00:02 [镜头1] 中景 ・ 35mm ・ 平视 ・ 固定。画面主体：抬手。背景：门。声音：风。"
        draft = "|调度1|主动|向前|空手|\n## 段1 起步 · 0–2秒\n- " + line
        c = SimpleNamespace(director=draft, segments=audit._segments(draft), gate=gate, units=[])
        c.cfg, c.cards, c.board = {"mode": "M0"}, {}, ""
        c.frames = [[("中景", "中景，平视。", "垂手", "抬手", "停住")]]
        with tempfile.TemporaryDirectory() as folder:
            c.root = Path(folder).resolve()
            c.home = c.root / "分集"
            source = c.root / "全剧管理/场景空间设定档案.md"
            source.parent.mkdir()
            doc = ("|文字场1|剧本|入口为原点，高差1米|入口(0,0,0)；门(0,1,1)|\n"
                   "|分集|段1|1-1|文字场1|南侧朝北|西左东右|入口→门|上坡。|无|无|无|")
            with self.assertRaisesRegex(ValueError, "文件缺失"):
                audit._blocking(c)
            source.write_text(doc, encoding="utf8")
            self.assertIn("1 镜", audit._blocking(c))
            c.units = ["【时间轴分镜】\n- " + line]
            self.assertIn("1 镜", audit._blocking(c))
            c.units = [c.units[0].replace("中景", "特写")]
            with self.assertRaisesRegex(ValueError, "投喂镜行"):
                audit._blocking(c)
            c.units = []
            for old, new, error in (("西左东右", "东左西右", "投影"),
                                    ("入口→门", "门→入口", "坡向"),
                                    ("入口→门", "入口→窗", "地标"),
                                    ("1-1", "1-2", "越界")):
                source.write_text(doc.replace(old, new), encoding="utf8")
                with self.assertRaisesRegex(ValueError, error):
                    audit._blocking(c)
        c.units = [line.replace("抬手", "放手")]
        with self.assertRaisesRegex(ValueError, "镜行不一致"):
            audit._blocking(c)
        c.units = []
        c.segments = audit._segments(draft.replace("镜头1", "镜头2"))
        with self.assertRaisesRegex(ValueError, "镜号"):
            audit._blocking(c)

    def test_inherit_and_recheck_source(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as folder:
            c = SimpleNamespace(root=Path(folder).resolve(), script="本集剧本")
            archive = c.root / "全剧管理/创作档案"
            archive.mkdir(parents=True)
            source = archive / "原稿.md"
            source.write_text("原始人物和世界背景依据。" * 3, encoding="utf8")
            (archive / "创作索引.md").write_text(
                "世界依据：[背景](原稿.md)\n人物依据：[人物](原稿.md)\n时代与地域：现代城市\n必现：街道\n禁用：古装",
                encoding="utf8")
            self.assertTrue(audit._world(c))
            source.unlink()
            with self.assertRaisesRegex(ValueError, "文件缺失"):
                audit._world(c)


class SeriesConfigTests(unittest.TestCase):
    def setUp(self):
        import check_locks as locks
        self.locks = locks
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.shared = root / "全剧管理" / locks.SERIES
        self.shared.parent.mkdir()
        self.shared.write_text("配置版本：v1\n素材形态：M1\n" +
                               locks.TEMPLATE.replace("YYYY-MM-DDTHH:MM", "2026-01-02T11:00"), encoding="utf8")
        self.shared.with_name("01_全剧制作规范.md").write_text("测试规范", encoding="utf8")
        self.plan = root / "第02集_测试" / locks.PLAN
        self.plan.parent.mkdir()
        self.plan.write_text("# 第02集\n继承：[全剧立项](../全剧管理/00_全剧立项.md)\n"
                             "段落类型：多段\n分段秒数：10、10\n动作强度：none\n场景类型：mixed\n"
                             + locks.BEGIN_MARK + "\n" + locks.END_MARK, encoding="utf8")
        version = locks.episode_config(self.plan, preview=True)["version"]
        self.original = self.plan.read_text(encoding="utf8") + "\n已核对版本：" + version
        self.plan.write_text(self.original, encoding="utf8")

    def override(self, name, value, src="user"):
        row = f"[LOCK] name={name} | value={value} | src={src} | ev=用户指定「{value}」 | ts=2026-01-03"
        self.plan.write_text(self.original.replace(self.locks.END_MARK, row + "\n" + self.locks.END_MARK),
                             encoding="utf8")
        return self.locks.episode_config(self.plan)

    def test_independent_script_policy(self):
        cfg = self.override("时长策略", "20秒")
        self.assertEqual(cfg["permission"], "原文锁定")
        cfg = self.override("台词权限", "导演式影视化改编")
        self.assertEqual(cfg["strategy"], "按剧情自然估时")
        for k, v in [("时长策略", "90秒"), ("时长策略", "120-90秒"), ("台词权限", "90秒")]:
            with self.assertRaises(ValueError):
                self.override(k, v)
        self.locks._duration("18-22秒", 20)
        with self.assertRaises(ValueError):
            self.locks._duration("120秒", 121)

    def test_script_review_and_dialogue_lock(self):
        import hashlib
        cfg = self.override("台词权限", "导演式影视化改编")
        home = self.plan.parent
        draft = "自然估时：20秒\nEP02-SC001 外\n甲：等等。\n乙（画外）：马上来。"
        (home / "来源.md").write_text(draft, encoding="utf8")
        cfg["plan"] += "\n原始剧本：[原稿](来源.md)\n剧本状态：待确认\n"
        cfg["protections"] = [["逐字", "SC001", "甲", "等等。", "约定"]]
        self.assertEqual(len(self.locks.check_script(cfg, draft)), 2)
        with self.assertRaisesRegex(ValueError, "保护"):
            self.locks.check_script(cfg, draft.replace("等等。", "请等等。"))
        with self.assertRaisesRegex(ValueError, "待确认"):
            self.locks.check_script(cfg, draft, downstream=True)
        cfg["permission"] = "原文锁定"
        with self.assertRaisesRegex(ValueError, "禁止改词"):
            self.locks.check_script(cfg, draft.replace("马上", "立刻"))
        cfg["plan"] = cfg["plan"].replace("待确认", "已确认") + "剧本回签：用户确认「通过」\n剧本摘要：" + hashlib.sha256(draft.encode()).hexdigest()
        (home / "01_polished").mkdir()
        (home / "01_polished/POLISHED_SCRIPT.md").write_text(draft, encoding="utf8")
        shot = "[镜头1] 0-1s{@甲（急）：“等等。”} 声音：<乙（画外）：“马上来。”>"
        self.locks.check_spoken(cfg, shot)
        for changed in (shot.replace("甲", "乙"), shot + shot, shot.split("声音")[0]):
            with self.assertRaises(ValueError):
                self.locks.check_spoken(cfg, changed)
        with self.assertRaisesRegex(ValueError, "回签"):
            self.locks.check_script(cfg, draft + "\n", downstream=True)

    def test_scope_and_evidence(self):
        self.assertEqual(self.locks.episode_config(self.plan)["model"], "2.5")
        cfg = self.override("A", "2.0")
        self.assertEqual(cfg["model"], "2.0")
        self.assertEqual(cfg["rows"]["A"]["ts"], "2026-01-03")
        self.assertEqual(cfg["rows"]["B"]["ts"], "2026-01-02T11:00")
        self.assertIn("value=2.5", self.shared.read_text(encoding="utf8"))

    def test_reject_invalid_override(self):
        for args in [("A", "2.5"), ("A", "2.0", "agent"), ("市场", "海外"), ("〇·1", "原创"),
                     ("未知", "字段"), ("B", "错误")]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.override(*args)

    def test_reject_conflicting_evidence_and_model_cap(self):
        with self.assertRaisesRegex(ValueError, "确认凭证不符"):
            self.plan.write_text(self.original.replace(self.locks.END_MARK,
                "[LOCK] name=A | value=2.0 | src=user | ev=用户指定「2.5」 | ts=2026-01-03\n" +
                self.locks.END_MARK), encoding="utf8")
            self.locks.episode_config(self.plan)
        self.original = self.original.replace("10、10", "17、10")
        with self.assertRaisesRegex(ValueError, "超出"):
            self.override("A", "2.0")

    def test_change_blocks_stale_episode(self):
        self.shared.with_name("01_全剧制作规范.md").write_text("调整", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "配置已变更"):
            self.locks.episode_config(self.plan)

    def test_reject_other_project(self):
        self.plan.write_text(self.original.replace("../全剧管理/", "../../其他/"), encoding="utf8")
        with self.assertRaisesRegex(ValueError, "固定"):
            self.locks.episode_config(self.plan)

    def test_compile_no_output_file_and_reject_conflicts(self):
        cmd = [sys.executable, str(DIRECTOR / "compile_episode_brief.py"), "--plan", str(self.plan)]
        before = list(self.plan.parent.iterdir())
        self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
        self.assertEqual(before, list(self.plan.parent.iterdir()))
        self.assertNotEqual(subprocess.run(cmd + ["--model", "2.0"], capture_output=True).returncode, 0)


class EpisodeAssetsTests(unittest.TestCase):
    def setUp(self):
        from episode_assets import resolve_episode
        self.resolve = resolve_episode
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.library = root / "素材资产"
        self.library.mkdir()
        (self.library / "道具").mkdir()
        self.wiring = root / "第02集_测试/02_素材接线单.md"
        self.wiring.parent.mkdir()
        self.index = self.library / "00_全剧资产索引.md"
        self.index.write_text(
            "|[PRP-001](道具/prp-001-图3-道具.md)|道具|第01集图3|—|道具|第01集图3、第02集图3|\n"
            "|[PRP-002](道具/prp-002-图2-旧道具.md)|旧道具|第02集图2|PRP-001|道具|第02集图2|\n", encoding="utf8")
        self.base = self.library / "道具/prp-001-图3-道具.md"
        self.base.write_text("# PRP-001 · 道具 · 静物\n\n```text\n新建原文\n```", encoding="utf8")
        self.delta = self.library / "道具/prp-002-图2-旧道具.md"
        self.delta.write_text("# PRP-002 · 旧道具 · 静物\n\n```text\n【变体母版】PRP-001\n【差异】添一道划痕\n```", encoding="utf8")
        self.sheet = ("|图号|编码|名字|视图|引用段落|只控制什么|不控制什么|状态|备注|全剧编号|处理|母版|\n"
                      "|图3|@prp-001|道具|静物|1|外观|动作|沿用已有||[PRP-001](../素材资产/道具/prp-001-图3-道具.md)|复用|第01集图3|\n"
                      "|图2|@prp-002|旧道具|静物|1|外观|动作|待生成||[PRP-002](../素材资产/道具/prp-002-图2-旧道具.md)|变体|第01集图3|\n")

    def test_split_feed(self):
        self.wiring.write_text(self.sheet, encoding="utf8")
        text = "[分集接线单](02_素材接线单.md)\n## P4 · 分镜投喂提示词\n原始台词"
        result = self.resolve(self.wiring.with_name("04_分镜投喂提示词.md"), text)
        self.assertIn("【变体母版】第01集图3", result)
        self.assertNotIn("新建原文", result)
        self.assertEqual(result.count("### 图"), 1)
        self.assertTrue(result.endswith("原始台词\n"))
        self.assertEqual(self.resolve(Path("legacy.md"), "旧合稿"), "旧合稿")

    def test_reuse_keeps_first_number(self):
        self.index.write_text(self.index.read_text(encoding="utf8").replace("第02集图3", "第02集图8"), encoding="utf8")
        with self.assertRaisesRegex(ValueError, "复用须沿用首用图号"):
            self.resolve(self.wiring, self.sheet.replace("图3|@prp-001", "图8|@prp-001"))

    def test_slot_independent_of_asset_id(self):
        sheet = self.sheet
        index = self.index
        self.assertIn("图3|@prp-001", self.resolve(self.wiring, sheet))
        for bad in ("@prp-008", "@prp-01", "@pos-001"):
            with self.assertRaises(ValueError):
                self.resolve(self.wiring, sheet.replace("@prp-001", bad))
        wrong = "prp-001-图8-道具.md"
        self.base.rename(self.base.with_name(wrong))
        index.write_text(index.read_text(encoding="utf8").replace(self.base.name, wrong), encoding="utf8")
        with self.assertRaisesRegex(ValueError, "文件名"):
            self.resolve(self.wiring, sheet.replace(self.base.name, wrong))

    def test_reject_bad_wiring(self):
        for text in (self.sheet.replace("PRP-001", "PRP-002"), self.sheet.replace("复用", "新建"),
                     self.sheet.replace("第01集图3", "第01集图9"), self.sheet + "### 图1 · 重复出词"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.resolve(self.wiring, text)

    def test_reject_missing_master(self):
        self.base.unlink()
        with self.assertRaises(ValueError):
            self.resolve(self.wiring, self.sheet)

    def test_reject_full_variant(self):
        self.delta.write_text(self.delta.read_text(encoding="utf8").replace("【差异】", "全套描述\n【差异】"), encoding="utf8")
        with self.assertRaises(ValueError):
            self.resolve(self.wiring, self.sheet)


class StabilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'sample.md'

    def unit(self, start=1, dialogue='', tail=''):
        return ('## 【投喂单元】\n```text\n【画幅风格】\n【场景资产】\n'
                '【核心人物】\n【站位声明】\n【时间轴分镜】\n'
                f'00:00-00:02 [镜头{start}] 台词：{dialogue} {tail}\n```\n')

    def cli(self, module, args):
        output = io.StringIO()
        with patch.object(sys, 'argv', [module.__file__, *args]), contextlib.redirect_stdout(output):
            with self.assertRaises(SystemExit) as result:
                module.main()
        return result.exception.code, output.getvalue()

    def test_gate_standalone(self):
        # 在隔离解释器中仅加载 gate_check.py，禁止从套装目录导入其他脚本。
        script = Path(self.tmp.name) / 'gate_check.py'
        script.write_bytes((FEED / script.name).read_bytes())
        probe = """
import runpy
gate = runpy.run_path('gate_check.py')
body = '台词：【甲（低）：“一”】0-1s{乙（急）：“二”} 乙抬手。台词：丙（轻）：“三”'
assert [x[2] for x in gate['parse_lines'](body=body)] == ['一', '二', '三']
assert gate['DLG_BEAT_RE'].search(body)[3] == '二'
"""
        subprocess.run([sys.executable, '-I', '-c', probe], cwd=self.tmp.name, check=True)

    def test_inline_dialogue_pipeline(self):
        from compile_feed import inline_action
        from validate_prompt import normalize_dialogue_beats
        from export_timeline import export_srt_text
        a = '0-1s{@甲（急）：“快走！”} 甲朝左招手。'
        b = '1-2s{乙（轻声）："好。"} 乙抬头。'
        line = a + b + '声音：风。'
        self.assertEqual(inline_action(a+b, None, 2), a+b)
        self.assertEqual(inline_action('画面主体：甲抬手', '【甲（急）：“走！”】', 2),
                         '画面主体：0-2s{甲（急）：“走！”} 甲抬手')
        with self.assertRaises(ValueError):
            inline_action(a, '甲（急）：“走！”', 2)
        self.assertEqual([m[2] for m in gate.parse_lines(line+'台词：丙（急）：“慢点。”')],
                         ['快走！', '好。', '慢点。'])
        normalized = normalize_dialogue_beats(line)
        self.assertEqual(validator._dlg_quoted(normalized), '快走！好。')
        self.assertEqual(normalized, normalize_dialogue_beats(normalized))
        self.assertNotIn('台词：【', normalized)
        data = {'segments': [{'off': 10, 'shots': [{'start': 2, 'end': 4, 'text': line}]}]}
        srt = export_srt_text(data)
        self.assertIn('00:00:13,000 --> 00:00:14,000', srt)
        self.assertIn('快走！', srt)
        self.assertIn('好。', srt)

    def test_inline_gate(self):
        valid = '0-1s{甲（急）：“走！”} 甲抬手。'
        old = '台词：@甲（急）：“走！”'
        cases = [(valid, True), (old, False), (valid+old, False),
                 (valid.replace('}', ''), False), (valid.replace('甲抬手', ''), False),
                 (valid.replace('1s', '3s'), False), ('声音：'+valid, False),
                 (valid.replace('走！','一二三四五六七八'), False),
                 (valid.replace('甲抬手', '\n甲抬手'), False),
                 ('声音：神语（画外）：“走！”', True)]
        for shot, ok in cases:
            with self.subTest(shot=shot):
                self.path.write_text('素材形态：M0\n'+self.unit().replace('台词： ', shot), encoding='utf8')
                args = [str(self.path), '--syntax', 'off']
                code, output = self.cli(gate, args)
                self.assertEqual(code == 0, ok, output)
                if shot == old:
                    self.assertEqual(self.cli(gate, args+['--legacy-dialogue'])[0], 0)

    def test_dialogue_blocks(self):
        text = '台词：【甲(正常)："先说一句\"你好\""】【乙（急促）：“再说一句”】【丙："缺语气"】'
        self.path.write_text(text, encoding='utf-8')
        lines = gate.parse_lines(text)
        self.assertEqual([x[0] for x in lines], ['甲', '乙', '丙'])
        self.assertEqual(lines[0][2], '先说一句"你好"')
        self.assertEqual(diff.parse_feed(self.path), [x[:3] for x in lines])
        self.assertEqual(gate.parse_lines('【画幅风格】台词：无'), [])

    def test_budget_and_freeze(self):
        for dialogue, tail, overload in [
            ('【甲(正常)："一二三四五六七八九十"】', '', False),
            ('【甲(正常)："一二三四五六七八九十"】', '末1秒定格', True),
            ('【甲(正常)："一二三四五六七八九十"】', '不做末1秒定格', False),
            ('【甲(正常)："一二三四五六七八九"】【乙(正常)："一二三四五六七八九"】', '', True),
        ]:
            with self.subTest(tail=tail, dialogue=dialogue):
                self.path.write_text('素材形态：M0\n' + self.unit(dialogue=dialogue, tail=tail), encoding='utf-8')
                _, out = self.cli(gate, [str(self.path), '--tol', '0', '--syntax', 'off'])
                self.assertEqual('真念不完' in out, overload)

    def test_asset_ref_spacing(self):
        line = "角色甲参考@chr-017-图2-角色甲 锁定造型。参考@prp-001-图8-器物 用作道具参考。"
        self.assertEqual(gate.asset_refs(line), [("@chr-017", "图2", "角色甲"), ("@prp-001", "图8", "器物")])
        unit = line + "【站位声明】角色甲@chr-017-图2-角色甲 （画面左）【时间轴分镜】0-1s{角色甲@chr-017-图2-角色甲 （轻声）：“好。”}"
        self.assertEqual(len(gate.asset_refs(unit)), 4)
        self.assertIn("{@角色甲（轻声）", gate.subject_text(unit))
        for bad in ("", "角色乙", "角色甲参考", "角色甲 "):
            for prefix in ("【站位声明】", "0-1s{", "画面左"):
                example = unit + "画面左角色甲@chr-017-图2-角色甲 抬手。"
                with self.assertRaises(ValueError):
                    gate.asset_refs(example.replace(prefix + "角色甲@", prefix + bad + "@"))
        for alias in ("@角色甲", "@chr-017-图2 ", "@chr-017-图2-角色乙 "):
            with self.assertRaises(ValueError):
                gate.asset_refs(unit.replace("@chr-017-图2-角色甲 （", alias + "（"))
        for bad in ("图2 锁定", "图2-角色甲锁定", "图2-角色甲　锁定", "图2-角色甲  锁定"):
            with self.assertRaises(ValueError):
                gate.asset_refs(line.replace("图2-角色甲 锁定", bad))
        for bad in ("图8-器物用作", "图8 用作", "图8-器物　用作"):
            with self.assertRaises(ValueError):
                gate.asset_refs(line.replace("图8-器物 用作", bad))

    def test_global_ids(self):
        # P14：闸门0 的「七段缺栏 / 接续状态残留」已移交 C 系，本层只留【】配对与镜号连续；
        #   用例走 --syntax off，专测本层镜号判据（否则夹具缺【音效】栏会被 C7 判 FAIL，测不到镜号）。
        for first, second, valid in [(7, 8, True), (1, 1, True), (7, 9, False), (7, 7, False)]:
            self.path.write_text('素材形态：M0\n' + self.unit(first) + self.unit(second), encoding='utf-8')
            code, out = self.cli(gate, [str(self.path), '--syntax', 'off'])
            self.assertEqual(code == 0, valid, out)

    def test_scopes(self):
        # ★P2 口径：feed-only 不再无条件豁免 CT2——只交投喂稿必须在稿内声明「资产另册」，
        #   否则按「资产缺失」FAIL。故夹具须带上该声明（2026-10-23 体检修：本用例曾因此长期红灯）。
        feed = 'M0\n资产另册：三天_资产提示词.md\n【时间轴分镜】【站位声明】'
        self.assertFalse(audit.audit_markdown(feed, delivery='feed-only')[0])
        self.assertTrue(audit.audit_markdown(feed, delivery='full-project')[0])
        self.assertTrue(audit.audit_markdown(feed, delivery='agent-bundle')[0])
        assets = ('全图共4格 无脸全身 五官10项 Voice Description\n'
                  '场景母版 九宫格摄影机矩阵 标注降级条款\n'
                  '道具设定图 正面视图 45°侧视图 俯视图 禁止手持\n')
        self.assertFalse(audit.audit_markdown(feed + assets, delivery='agent-bundle')[0])
        self.assertTrue(audit.audit_markdown('M0', delivery='feed-only')[0])
        with self.assertRaises(ValueError):
            audit.audit_markdown(feed, delivery='typo')

    def test_render_parity(self):
        # 同 test_scopes：feed-only 需声明资产另册（P2 口径），否则 CT2 FAIL 导致期望值失效
        self.path.write_text('M0\n资产另册：三天_资产提示词.md\n【时间轴分镜】【站位声明】', encoding='utf-8')
        cases = [([], [], 0), (['--contract'], [], 1),
                 (['--delivery', 'feed-only'], [], 0),
                 (['--delivery', 'full-project'], [], 1),
                 ([], ['C20c 测试高危'], 1),
                 (['--allow-warn'], ['C20c 测试高危'], 0)]
        for args, warnings, expected in cases:
            with self.subTest(args=args, warnings=warnings):
                def fake(*a, **kw):
                    return [], list(warnings), {'duration_s': 2, 'shots': 1, 'chars': 10}
                with patch.object(validator, '_looks_like_feed', return_value=True), patch.object(validator, 'validate', side_effect=fake):
                    code, text = self.cli(validator, [*args, str(self.path)])
                    jcode, raw = self.cli(validator, [*args, str(self.path), '--json'])
                data = json.loads(raw)
                self.assertEqual((code, jcode), (expected, expected))
                self.assertEqual(bool(data['issues']), bool(expected))
                for issue in data['issues']:
                    self.assertIn(issue, text)
                for warn in data['warnings']:
                    self.assertIn(warn, text)

    def test_contract_fail_closed(self):
        self.path.write_text('【时间轴分镜】', encoding='utf-8')
        for fault in ('missing', 'exception'):
            for json_flag in ([], ['--json']):
                with self.subTest(fault=fault, json_flag=json_flag):
                    failure = (patch.dict(sys.modules, {'audit_contract': None}) if fault == 'missing'
                               else patch.object(audit, 'audit_markdown', side_effect=RuntimeError('故障注入')))
                    with failure, patch.object(validator, '_looks_like_feed', return_value=True), patch.object(
                        validator, 'validate', side_effect=lambda *a, **kw: ([], [], {'duration_s': 0, 'shots': 0, 'chars': 0})):
                        code, out = self.cli(validator, [str(self.path), '--contract', '--allow-warn', *json_flag])
                    self.assertEqual(code, 1)
                    self.assertIn('fail closed', out)
                    if json_flag:
                        self.assertTrue(json.loads(out)['issues'])

    def test_diff_cli(self):
        script = self.path.with_name('script.md')
        script.write_text('甲：你好\n乙：再见\n', encoding='utf-8')
        for text, expected in [('【甲(正常)："你好"】【乙(正常)："再见"】', 0),
                               ('【甲(正常)："你好"】', 2)]:
            self.path.write_text(text, encoding='utf-8')
            code, _ = self.cli(diff, ['--script', str(script), '--feed', str(self.path), '--names', '甲,乙'])
            self.assertEqual(code, expected)

    def test_real_cli_parity(self):
        self.path.write_text('素材形态：M0\n' + self.unit(dialogue='【甲(正常)："你好"】'), encoding='utf-8')
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8')
        command = [sys.executable, str(DIRECTOR / 'validate_prompt.py'), str(self.path), '--contract']
        text = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', env=env)
        machine = subprocess.run(command + ['--json'], capture_output=True, text=True, encoding='utf-8', env=env)
        self.assertEqual(text.returncode, machine.returncode)
        self.assertEqual(machine.returncode, 1)
        data = json.loads(machine.stdout)
        self.assertTrue(any(x.startswith('C31') for x in data['issues']))
        for issue in data['issues']:
            self.assertIn(issue, text.stdout)
        for warning in data['warnings']:
            self.assertIn(warning, text.stdout)

    def test_existing_self_tests(self):
        for folder, name in [(DIRECTOR, 'validate_prompt.py'), (DIRECTOR, 'audit_contract.py'), (FEED, 'gate_check.py')]:
            with self.subTest(name=name):
                env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8')
                run = subprocess.run([sys.executable, str(folder / name), '--self-test'],
                                     capture_output=True, text=True, encoding='utf-8', env=env)
                self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


class SceneDirectionTest(unittest.TestCase):
    def script(self):
        def clock(s):
            return f"{s//60:02d}:{s%60:02d}"
        lines = ["## SC001 室内", "戏剧任务：找回手稿", "调度：从门到窗", "节拍：听声停步"]
        for i in range(1,10):
            key = f"SH{i:03d}"
            lines.extend([f"- {clock((i-1)*5)}-{clock(i*5)} [{key}] 近景 ・ 50mm ・ 平视 ・ 固定。画面主体：手指触纸再抬眼。背景：窗。声音：脚步。",
                          f"|{key}|靠窗|指尖触纸|抬眼|"])
        return "\n".join(lines+["默片审片：SH001「触纸」→SH009「抬眼」 回应", "声画审片：SH001「脚步」→SH009「抬眼」 听声"])

    def test_repack(self):
        from compile_feed import read_scenes, plan_units, local_units
        shots = read_scenes(self.script())
        for limit,count in [(15,3),(30,2),(45,1)]:
            groups = plan_units(shots,limit)
            self.assertEqual(len(groups),count)
            self.assertEqual([x for g in groups for x in g],read_scenes(self.script()))
            self.assertTrue(all(0<t<=limit for t,_ in local_units(groups)))
            self.assertEqual(sum(t for t,_ in local_units(groups)),45)
        with self.assertRaises(ValueError):
            plan_units(shots,4)

    def test_scene_boundary(self):
        from compile_feed import read_scenes, local_units, plan_units
        second = ("## SC002 室外\n入场：连续 SH009「抬眼」→SH010「窗外」 视线接窗外\n"
                  "戏剧任务：寻人\n调度：看向门口\n节拍：停下脚步\n"
                  "- 00:45-00:47 [SH010] 全景 ・ 32mm ・ 平视 ・ 固定。画面主体：门外无人。背景：院墙。声音：脚步。\n"
                  "|SH010|窗外|门外无人|空院|\n默片审片：SH010「门外」→SH010「无人」 落空\n"
                  "声画审片：SH010「脚步」→SH010「无人」 反差")
        body = self.script()+"\n"+second
        shots = read_scenes(body)
        self.assertIn("[镜头10]",local_units(plan_units(shots,60))[0][1])
        with self.assertRaises(ValueError):
            read_scenes(body.replace("「窗外」","「远山」"))
        with self.assertRaises(ValueError):
            read_scenes(body.replace("「门外」","「脚步」"))

    def test_invalid_evidence_and_clock(self):
        from compile_feed import read_scenes
        for old,new in [("「脚步」","「雷响」"),("00:05-","00:06-"),("[SH002]","[SH001]"),("调度：","投喂单元")]:
            with self.assertRaises(ValueError):
                read_scenes(self.script().replace(old,new))


if __name__ == '__main__':
    unittest.main(verbosity=2)
