"""ご当地AI「MAYA」 公開デモ版 (Streamlit Community Cloud)

Snowflakeへはデモ専用ユーザー(MAYA_DEMO_SVC)で接続し、
MAYA_DB.APP.DEMO_CHAT プロシージャだけを呼び出す。
"""
import hmac
import json
import urllib.request
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import snowflake.connector
import streamlit as st
from cryptography.hazmat.primitives import serialization

from aizuchi import make_aizuchi

st.set_page_config(page_title="ご当地AI MAYA", page_icon="🌊", layout="centered")

ERRORS = {
    "daily_cap": "今日はたくさんお話ししたので、MAYAはひと休み中です。また明日来てくださいね。",
    "session_cap": "たくさんお話ししてくれて、ありがとうございました。このデモはここまでです。",
    "too_long": "ちょっと長いみたいです。500文字までで教えてください。",
    "empty": "なにか話しかけてくださいね。",
}

GREETINGS = {
    "朝": "おはようございます。今日は何をするんですか？",
    "昼": "こんにちは。お昼ごはん、何を食べますか？もう食べましたか？",
    "夜": "こんばんは。今日はどんな一日でしたか？何かいいもの、見たり聞いたりしましたか？",
}

JMA_URL = "https://www.jma.go.jp/bosai/forecast/data/forecast/280000.json"  # 兵庫県


# ---------- 神戸の天気（気象庁の天気予報データ。取れなければ空で続ける） ----------
@st.cache_data(ttl=1800, show_spinner=False)
def kobe_weather() -> str:
    try:
        req = urllib.request.Request(JMA_URL, headers={"User-Agent": "maya-demo"})
        with urllib.request.urlopen(req, timeout=4) as r:
            data = json.loads(r.read().decode("utf-8"))
        series = data[0]["timeSeries"]
        parts = []
        for a in series[0]["areas"]:
            if a["area"]["code"] == "280010":  # 兵庫県南部
                parts.append("今日: " + a["weathers"][0].replace("\u3000", " "))
                if len(a["weathers"]) > 1:
                    parts.append("あした: " + a["weathers"][1].replace("\u3000", " "))
        for ts in series[2:]:
            for a in ts.get("areas", []):
                if a["area"]["name"] == "神戸" and a.get("temps"):
                    temps = [x for x in a["temps"] if x != ""]
                    if len(temps) >= 2:
                        parts.append(f"神戸の気温: 最低{min(temps, key=float)}度・最高{max(temps, key=float)}度")
        return "。".join(parts)
    except Exception:
        return ""


# ---------- 時間帯（見ている人のブラウザのタイムゾーンで判定） ----------
def local_now() -> datetime:
    tz = None
    try:
        tz = st.context.timezone
    except AttributeError:
        pass
    try:
        return datetime.now(ZoneInfo(tz or "Asia/Tokyo"))
    except Exception:
        return datetime.now(ZoneInfo("Asia/Tokyo"))


def time_band(hour: int) -> str:
    if 4 <= hour <= 10:
        return "朝"
    if 11 <= hour <= 16:
        return "昼"
    return "夜"


# ---------- 合言葉チェック（QRコードのURLに ?code=... として埋め込む） ----------
def authorized() -> bool:
    expected = st.secrets["DEMO_PASSCODE"]
    if st.session_state.get("authorized"):
        return True
    given = st.query_params.get("code", "")
    if given and hmac.compare_digest(given, expected):
        st.session_state.authorized = True
        return True
    return False


@st.cache_resource(ttl=3600)
def get_conn():
    sf = st.secrets["snowflake"]
    key = serialization.load_pem_private_key(sf["private_key"].encode(), password=None)
    der = key.private_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return snowflake.connector.connect(
        account=sf["account"],
        user=sf["user"],
        private_key=der,
        role=sf["role"],
        warehouse=sf["warehouse"],
        client_session_keep_alive=True,
    )


def save_kikigaki(accept: bool) -> dict:
    cur = get_conn().cursor()
    try:
        cur.execute("CALL MAYA_DB.APP.SAVE_KIKIGAKI(%s, %s)", (st.session_state.session_id, accept))
        return json.loads(cur.fetchone()[0])
    finally:
        cur.close()


def chat(text: str, history: str, band: str, aizuchi: str) -> dict:
    cur = get_conn().cursor()
    try:
        cur.execute(
            "CALL MAYA_DB.APP.DEMO_CHAT(%s, %s, %s, %s, %s, %s)",
            (st.session_state.session_id, text, history, band, kobe_weather(), aizuchi),
        )
        return json.loads(cur.fetchone()[0])
    finally:
        cur.close()


def start_session() -> None:
    band = time_band(local_now().hour)
    st.session_state.session_id = "demo-" + str(uuid.uuid4())
    st.session_state.band = band
    st.session_state.ended = False
    st.session_state.article = None
    st.session_state.kikigaki_decision = None
    st.session_state.messages = [{"role": "assistant", "content": GREETINGS[band]}]


def show_article(a: dict) -> None:
    with st.container(border=True):
        st.markdown(f"**MAYAのききがき　「{a.get('title', '')}」**")
        st.write(a.get("article", ""))
        facts = [("いつ", a.get("when")), ("どこで", a.get("where")),
                 ("だれと", a.get("who")), ("なにを", a.get("what")),
                 ("おぼえていること", a.get("senses"))]
        st.caption("　".join(f"{k}：{v}" for k, v in facts if v))


# ---------- UI ----------
st.title("🌊 ご当地AI MAYA")
st.caption("ポートアイランドのデジタル井戸端会議（デモ版）")

if not authorized():
    st.warning("このデモはQRコードから開いてください。")
    st.stop()

if "session_id" not in st.session_state:
    start_session()

with st.expander("MAYAについて"):
    st.markdown(
        "- 話した内容は**個人情報を自動でマスク**してから、街の知恵として保存されます。\n"
        "- 生の発言データは**24時間以内に自動削除**されます。\n"
        "- 氏名・電話番号・住所などは入力しないでください。\n"
        "- 天気は気象庁の天気予報を参考にしています。\n"
        "- MAYAは気まぐれなので、話の途中でどこかへ行ってしまうことがあります。\n"
        "- これは検証用のデモです。"
    )

for m in st.session_state.messages:
    with st.chat_message(m["role"], avatar="🌊" if m["role"] == "assistant" else None):
        st.markdown(m["content"])

if st.session_state.ended:
    if st.session_state.article:
        show_article(st.session_state.article)
        decision = st.session_state.get("kikigaki_decision")
        if decision is None:
            st.markdown("このききがきを、街のみんなの「ききがき集」に残してもいいですか？（お名前などは伏せて残します）")
            c1, c2 = st.columns(2)
            if c1.button("いいよ、残して", type="primary", use_container_width=True):
                try:
                    st.session_state.kikigaki_decision = save_kikigaki(True).get("status")
                except Exception:
                    st.session_state.kikigaki_decision = "error"
                st.rerun()
            if c2.button("残さない", use_container_width=True):
                try:
                    save_kikigaki(False)
                except Exception:
                    pass
                st.session_state.kikigaki_decision = "discarded"
                st.rerun()
        elif decision == "saved":
            st.success("ききがき集に残しました。ありがとうございます。")
        elif decision == "discarded":
            st.info("ききがきは残さずに消しました。")
        else:
            st.warning("ごめんなさい、うまく残せませんでした。")
    st.caption("MAYAはどこかへ行ってしまいました。")
    if st.button("またMAYAとお話しする"):
        start_session()
        st.rerun()
    st.stop()

if prompt := st.chat_input("MAYAに話しかける…", max_chars=500):
    history = "\n".join(f"{m['role']}: {m['content']}" for m in st.session_state.messages)
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant", avatar="🌊"):
        # 話し終えた瞬間にまず相づちを出し、そのあいだに返事を考える
        aizuchi = make_aizuchi(prompt)
        bubble = st.empty()
        bubble.markdown(f"{aizuchi} …" if aizuchi else "…")
        try:
            res = chat(prompt, history, st.session_state.band, aizuchi)
        except Exception:
            res = {"error": "system"}
        if "error" in res:
            answer = ERRORS.get(res["error"], "ごめんなさい、ちょっと調子が悪いみたいです。少し待ってから、もう一度話しかけてください。")
        else:
            answer = f"{aizuchi} {res['answer']}".strip()
        bubble.markdown(answer)
    st.session_state.messages.append({"role": "assistant", "content": answer})

    if res.get("ended"):
        st.session_state.ended = True
        st.session_state.article = res.get("article")
        st.rerun()
