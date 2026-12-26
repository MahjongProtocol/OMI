<p align="center"><img alt="OMI" src="assets/omi.svg" width="96" height="96"></p>

# OMI · 麻雀データ相互運用プロトコル

[English](README.md) · [简体中文](README.zh-CN.md) · [仕様](spec/README.md) · [テストケース](conformance/README.md)

OMI（Open Mahjong Interoperability）は、麻雀の牌譜、ルール、各プレイヤーが
知り得た情報、得点計算の根拠を、異なるツールの間で交換するための公開仕様です。
OMI 0.3 Beta 1 はリーチ麻雀に対応し、牌譜形式は `0.2.0-draft.1`、Python SDK は `0.3.0b1` です。
仕様の解釈には英語の規範文書を使用します。

## 同じ七萬でも、手出しとツモ切りは異なる

手牌に七萬があり、もう一枚の七萬を引いたとします。
[打牌直前の情報](conformance/riichi-before-discard.json)は同じでも、
[ツモ切り](conformance/riichi-draw.json)と[手出し](conformance/riichi-held.json)
では相手に伝わる情報が異なります。記録に含まれる牌の個体 ID は検証に使い、
モデルへの入力からは除外します。鳴きが記録されていないだけで、見送りと判定することもありません。

## 試してみる

Python 3.11 以降と [uv](https://docs.astral.sh/uv/) を用意してください。

```sh
git clone https://github.com/MahjongProtocol/OMI.git
cd OMI
uv sync --locked --all-extras
uv run omi validate conformance/riichi-held.json --copies --shapes --learning
uv run omi observe conformance/riichi-held.json --player 0 --event-index 2
uv run omi validate fixtures/riichi3/nuki-source-settlement.json
```

四人麻雀と三人麻雀の牌譜再生、赤牌の有無、加槓へのロン、抜き北へのロン、
席ごとの観測履歴に対応します。四人麻雀では手役・符計算、責任払いのない
複数ロンの供託と本場の配分、祝儀と順位点を別々に検証できます。
三人麻雀の支払い、暗槓へのロン、全合法手の生成は対象外です。

[SDK ガイド](docs/riichi-sdk.md)ではローカル JSONL、RiichiEnv との接続、
打牌前の観測、同一局面からの分岐シミュレーションを紹介しています。

[対応範囲](docs/compatibility.md) · [使い方](docs/native-quickstart.md) · [開発計画](ROADMAP.md) · [ライセンス](LICENSE)

フィードバックには再現用の架空の牌譜を添えてください。個人の牌譜や認証情報は公開しないでください。
