"""相手が話し終えた瞬間に出す「相づち」（AIは使わず、その場で作る）"""
import random
import re

try:  # 公開デモ（Streamlit Cloud）では形態素解析Janomeで名詞を拾う
    from janome.tokenizer import Tokenizer
    _tokenizer = Tokenizer()
except ImportError:  # Snowflake内の版にはJanomeがないので、取り違えの少ないカタカナ語だけを拾う
    _tokenizer = None

# 重い話・しんどい話の手がかり（相づちを静かにする）
HEAVY = ("しんど", "つら", "辛", "疲れ", "落ち込", "困っ", "悲し", "寂し", "さみし", "亡くな", "病院", "入院",
         "震災", "地震", "不安", "怖", "こわ", "泣")
# 拾っても相づちにならない言葉
STOP = {"今日", "昨日", "明日", "最近", "自分", "本当", "ホント", "感じ", "時間", "一緒", "結構", "全然",
        "多分", "大体", "普通", "最初", "最後", "部分", "場合", "仕事", "毎日", "一日", "こと", "もの", "ため",
        "よう", "それ", "これ", "あれ", "そこ", "ここ", "とき", "みんな", "近所"}


def last_noun(text: str) -> str:
    """相手の文の最後の方にある、相づちで拾えそうな名詞を1つ返す（連続する名詞は1語にまとめる）"""
    if _tokenizer is None:
        words = re.findall(r"[ァ-ヴー]{2,}", text)
        return next((w for w in reversed(words) if w not in STOP and len(w) <= 8), "")
    words, buf = [], ""
    for tok in _tokenizer.tokenize(text):
        pos = tok.part_of_speech.split(",")
        if pos[0] == "名詞" and pos[1] not in ("代名詞", "非自立", "数", "接尾"):
            buf += tok.surface
        elif pos[0] == "名詞" and pos[1] == "接尾" and buf:
            buf += tok.surface
        else:
            if buf:
                words.append(buf)
            buf = ""
    if buf:
        words.append(buf)
    for w in reversed(words):
        if 2 <= len(w) <= 8 and w not in STOP and not re.fullmatch(r"[ぁ-ん]+", w):
            return w
    return ""


def make_aizuchi(text: str, rng: random.Random = random) -> str:
    t = text.strip()
    if not t:
        return ""
    if any(h in t for h in HEAVY):
        return rng.choice(["そうでしたか…", "うん…", "そっか…"])
    if t.endswith(("？", "?")) or re.search(r"(かな|ですか|ますか|の？|って何)[。？?]?$", t):
        return rng.choice(["えっと…", "うーん、そうですねえ…", "えーっと…"])
    if len(t) <= 6:
        return rng.choice(["ふふ、", "うんうん。", "うん、"])
    w = last_noun(t)
    if w:
        return rng.choice([f"あー、{w}…", f"へえ、{w}ですか。", f"{w}かあ…"])
    return rng.choice(["へえ…", "うんうん。", "なるほど…"])
