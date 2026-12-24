# 短剧导演技能包

![规则库](https://img.shields.io/badge/规则库-55%20份-blue)
![文件](https://img.shields.io/badge/文件-172-blue)
![机检](https://img.shields.io/badge/机检-C1~C41-blue)

从 [总控](short-drama-director/SKILL.md) 进入。参考图方案见 [素材与接线单](short-drama-director/references/asset-delivery-modes.md)。

## 画内对白

[内联台词拍](sd-feed-engine/references/feed-mode-and-gates.md) 适用于新投喂稿。开口时写入台词，右括号后接同步动作。镜内时间从零起算。

    00:03-00:05 [镜头2] 中景 · 50mm · 侧拍 · 固定。画面主体：0-0.5s 她回头，0.5-1.5s{@甲（急促·对同伴）：“快走！”} 她抬手向左招呼，1.5-2s 转身追上去。声音：脚步声。

保留上游剧本原文。检查旧投喂稿可用 gate_check.py --legacy-dialogue，生成新稿时仍须内联。
