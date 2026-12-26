<p align="center"><img alt="OMI" src="assets/omi.svg" width="96" height="96"></p>

# OMI · 开放麻将互操作协议

[English](README.md) · [日本語](README.ja.md) · [协议正文](spec/README.md) · [测试样例](conformance/README.md) · [发展路线](ROADMAP.md)

**让不同规则的麻将，共用一套记录和交换方式。**

OMI 由 [Ruifeng-Zhang](https://github.com/Ruifeng-Zhang) 发起，面向麻将平台、牌谱工具、计分程序和 AI 开发者。每个玩法都能保留自己的牌集、动作和结算规则。不同工具可以围绕同一份牌谱，分别回答三件事。

- **发生了什么？** 保留有顺序的事件、规则版本和来源证据。
- **当时能看见什么？** 从指定座位还原决策前的可见信息，隔离他家暗手和未来结果。
- **怎么算出这个结果？** 分别记录原始结算、规则重算和模型估计，保留差异。

**OMI 0.3 Beta 1 · 立直麻将版**　Python SDK `0.3.0b1`　牌谱格式 `0.2.0-draft.1`

## 立直麻将的规则与目标

同一套牌桌规则，可以搭配不同的收益目标。四麻和三麻都可以声明赤牌、抢加杠、翻宝时机和对局条件。三麻另设拔北和抢北。模型接收经过核验的公开参数，顺位奖励、素点和祝仪单独配置。即使名称相同，不同来源的顺位奖励也可能不同。训练时应保存完整参数。

同一个模型可以针对同一局面，分别给出 1146、2246 和每祝 3 PT 下的选择概率与预期收益。每组预测都保留完整目标参数，便于[对照不同打法](docs/riichi-sdk.md#compare-the-same-policy-under-different-objectives)。原始动作和实际结算保持不变。

[SDK 接入](docs/riichi-sdk.md) · [本地交互协议](spec/v0.2/agent.md) · [收益与支付](spec/v0.2/objectives.md) · [抢加杠双响样例](conformance/double-chankan.json)

英文规范是判断兼容性的依据。

## 从一张七万开始

手里有一张七万，又摸到一张七万，随后打出一张七万。两种打法留下相同的手牌，给对手的信息却不同。

| 决策前 | 实际动作 | 样例 |
| --- | --- | --- |
| [同一玩家视角](conformance/riichi-before-discard.json) | 摸切，打掉刚摸到的牌 | [tsumogiri 为 true](conformance/riichi-draw.json) |
| [同一玩家视角](conformance/riichi-before-discard.json) | 手切，留下刚摸到的牌 | [tsumogiri 为 false](conformance/riichi-held.json) |

两份样例都附有可供核验的实体编号。训练时只给模型当时能看到的信息。动作标签、他人的选择、模型预测和终局收益单独保存。

## 五分钟接入

准备 Python 3.11 或更高版本和 [uv](https://docs.astral.sh/uv/)，在终端中运行以下命令。

```sh
git clone https://github.com/MahjongProtocol/OMI.git
cd OMI
uv sync --locked --all-extras
uv run omi validate conformance/riichi-held.json --copies --shapes --learning
uv run omi observe conformance/riichi-held.json --player 0 --event-index 2
uv run omi validate conformance/double-chankan.json --copies --shapes --learning
uv run omi export conformance/riichi-held.json --format seat-streams --objective 1146 --chip-pt 3 --output training.json
```

第一条校验会检查回放、实体牌、牌形和训练证据。最后一条按座位保存可见事件流，决策索引、真实结果与模型估计分别存放。安装后可以离线运行。无需安装 PyPI 上另一个同名的 `omi` 包。

## 当前能力

| 用途 | 可以使用的能力 | 仍需独立验证的内容 |
| --- | --- | --- |
| 跨玩法存档 | JSON 和 JSONL 交换、版本和引用检查、保留未知事件 | 具体地方规则的合法动作、视角和计分 |
| 立直麻将复盘 | 四麻、三麻、赤牌与无赤、抢加杠、拔北和抢北、逐席可见事件流 | 抢暗杠、独立振听判断和完整裁判 |
| 计分 | 四麻牌值、符明细、普通单家支付、指定规则下的无包牌多响、祝仪账本和精确 PT | 包牌点棒分摊、三麻支付、平台段位和赛事终局裁定 |
| AI 接入 | Python、本地 JSONL、Node.js 示例、RiichiEnv 适配器 | 合法动作由规则引擎提供，未记录的过牌无法恢复 |
| AI 训练 | 向听与进张、手切来源监督、对手隐藏信息标签、概率分布、同局面分支推演、跨局转移 | 需要独立训练和评测模型，接口验证不能证明棋力 |

## 后续规划

优先让不同规则引擎通过同一组[立直麻将对照样例](conformance/README.md)，再补齐实战中的合法动作、振听、结算与赛事边界。其他玩法通过独立规则模块接入。每种能力分别验证，达到[稳定版条件](GOVERNANCE.md)后再冻结。

欢迎用自行构造的最小样例[提出问题](https://github.com/MahjongProtocol/OMI/issues)。请勿公开上传真实玩家牌谱、账号或模型权重。

[使用示例](docs/native-quickstart.md) · [支持范围](docs/compatibility.md) · [新增玩法](docs/new-profile.md) · [Apache-2.0 许可](LICENSE)
