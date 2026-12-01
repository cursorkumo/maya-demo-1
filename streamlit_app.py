"""ご当地AI「MAYA」 公開デモ版 (Streamlit Community Cloud)

Snowflakeへはデモ専用ユーザー(MAYA_DEMO_SVC)で接続し、
MAYA_DB.APP.DEMO_CHAT プロシージャだけを呼び出す。
"""
import hmac
import json
import uuid

import snowflake.connector
import streamlit as st
from cryptography.hazmat.primitives import serialization

st.set_page_config(page_title="ご当地AI MAYA", page_icon="🌊", layout="centered")

ERRORS = {
    "daily_cap": "今日はたくさんお話ししてもろたから、MAYAはひと休み中やねん。また明日来てな。",
    "session_cap": "いっぱい話してくれてありがとう！このデモではここまでやねん。",
    "too_long": "ちょっと長すぎるみたい。500文字以内で話してな。",
    "empty": "何か話しかけてな。",
}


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


def chat(text: str, history: str) -> dict:
    cur = get_conn().cursor()
    try:
        cur.execute(
            "CALL MAYA_DB.APP.DEMO_CHAT(%s, %s, %s)",
            (st.session_state.session_id, text, history),
        )
        return json.loads(cur.fetchone()[0])
    finally:
        cur.close()


# ---------- UI ----------
st.title("🌊 ご当地AI MAYA")
st.caption("ポートアイランドのデジタル井戸端会議（デモ版）")

if not authorized():
    st.warning("このデモはQRコードから開いてください。")
    st.stop()

if "session_id" not in st.session_state:
    st.session_state.session_id = "demo-" + str(uuid.uuid4())
    st.session_state.messages = []

with st.expander("MAYAについて"):
    st.markdown(
        "- 話した内容は**個人情報を自動でマスク**してから、街の知恵として保存されます。\n"
        "- 生の発言データは**24時間以内に自動削除**されます。\n"
        "- 氏名・電話番号・住所などは入力しないでね。\n"
        "- これは検証用のデモです。"
    )

if not st.session_state.messages:
    with st.chat_message("assistant", avatar="🌊"):
        st.markdown("こんにちは、MAYAやで。今日はどないしはったん？ 嬉しかったこと、困ってること、昔の思い出…なんでも聞かせてな。")

for m in st.session_state.messages:
    with st.chat_message(m["role"], avatar="🌊" if m["role"] == "assistant" else None):
        st.markdown(m["content"])

if prompt := st.chat_input("MAYAに話しかける…", max_chars=500):
    history = "\n".join(f"{m['role']}: {m['content']}" for m in st.session_state.messages[-6:])
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant", avatar="🌊"):
        with st.spinner("街のみんなの話を思い出してるよ…"):
            try:
                res = chat(prompt, history)
            except Exception:
                res = {"error": "system"}
        if "error" in res:
            answer = ERRORS.get(res["error"], "ごめんな、ちょっと調子が悪いみたい。少し待ってからもう一回話しかけてな。")
            st.markdown(answer)
        else:
            answer = res["answer"]
            st.markdown(answer)
            stories = res.get("stories") or []
            if stories:
                with st.expander("参考にした街のエピソード（匿名化済み）"):
                    for s in stories:
                        st.markdown(f"**{s.get('CATEGORY', '')}・{s.get('EMOTION', '')}**（{s.get('LOCATION', '')}）")
                        st.caption(s["STORY_CONTENT"])
    st.session_state.messages.append({"role": "assistant", "content": answer})
