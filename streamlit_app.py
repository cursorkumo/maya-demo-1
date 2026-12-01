"""ご当地AI「MAYA」 公開デモ版 (Streamlit Community Cloud)

Snowflakeへはデモ専用ユーザー(MAYA_DEMO_SVC)で接続し、
MAYA_DB.APP.DEMO_CHAT プロシージャだけを呼び出す。
"""
import hmac
import json
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import snowflake.connector
import streamlit as st
from cryptography.hazmat.primitives import serialization

st.set_page_config(page_title="ご当地AI MAYA", page_icon="🌊", layout="centered")

ERRORS = {
    "daily_cap": "今日はたくさんお話ししたから、MAYAはひと休み中なの。また明日来てね。",
    "session_cap": "いっぱいお話ししてくれてありがとう。このデモはここまでなんだ。",
    "too_long": "ちょっと長いみたい。500文字までで教えてね。",
    "empty": "なにか話しかけてね。",
}

GREETINGS = {
    "朝": "おはよう。今日は何をするの？",
    "昼": "こんにちは。今日お昼ご飯何食べるの？もう食べた？",
    "夜": "こんばんは。今日どんな一日だった？何かいいもの見た？聞いた？",
}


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


def chat(text: str, history: str, band: str) -> dict:
    cur = get_conn().cursor()
    try:
        cur.execute(
            "CALL MAYA_DB.APP.DEMO_CHAT(%s, %s, %s, %s)",
            (st.session_state.session_id, text, history, band),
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
        "- MAYAは気まぐれなので、話の途中でどこかへ行ってしまうことがあります。\n"
        "- これは検証用のデモです。"
    )

for m in st.session_state.messages:
    with st.chat_message(m["role"], avatar="🌊" if m["role"] == "assistant" else None):
        st.markdown(m["content"])

if st.session_state.ended:
    if st.session_state.article:
        show_article(st.session_state.article)
    st.caption("MAYAはどこかへ行っちゃった。")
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
        with st.spinner("考えてるよ…"):
            try:
                res = chat(prompt, history, st.session_state.band)
            except Exception:
                res = {"error": "system"}
        if "error" in res:
            answer = ERRORS.get(res["error"], "ごめんね、ちょっと調子が悪いみたい。少し待ってから、もう一回話しかけてね。")
        else:
            answer = res["answer"]
        st.markdown(answer)
    st.session_state.messages.append({"role": "assistant", "content": answer})

    if res.get("ended"):
        st.session_state.ended = True
        st.session_state.article = res.get("article")
        st.rerun()
