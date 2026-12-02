"""ご当地AI「MAYA」 - デジタル井戸端会議 (Streamlit in Snowflake)

会話の中身は MAYA_DB.APP.DEMO_CHAT プロシージャ（公開デモ版と共通）で作る。
"""
import io
import json
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import streamlit as st
from snowflake.snowpark.context import get_active_session

#try:
#    from aizuchi import make_aizuchi
#except ImportError:
#    def make_aizuchi(text, rng=None):
#        return "うん…"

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


session = get_active_session()
AUDIO_STAGE = "@MAYA_DB.RAW.AUDIO_STAGE"


def save_kikigaki(accept: bool) -> dict:
    row = session.sql(
        "CALL MAYA_DB.APP.SAVE_KIKIGAKI(?, ?)", params=[st.session_state.session_id, accept]
    ).collect()[0]
    return json.loads(row[0])


def chat(text: str, history: str, band: str, aizuchi: str) -> dict:
    row = session.sql(
        "CALL MAYA_DB.APP.DEMO_CHAT(?, ?, ?, ?, ?, ?)",
        params=[st.session_state.session_id, text, history, band, "", aizuchi],
    ).collect()[0]
    return json.loads(row[0])


def transcribe(audio_bytes: bytes) -> str:
    """音声を暗号化ステージに一時保存→AI_TRANSCRIBEで文字起こし→即削除"""
    fname = f"{uuid.uuid4()}.wav"
    session.file.put_stream(io.BytesIO(audio_bytes), f"{AUDIO_STAGE}/{fname}",
                            auto_compress=False, overwrite=True)
    try:
        row = session.sql(
            f"SELECT AI_TRANSCRIBE(TO_FILE('{AUDIO_STAGE}', ?)) AS R", params=[fname]
        ).collect()[0]
        res = json.loads(row["R"]) if isinstance(row["R"], str) else row["R"]
        return (res or {}).get("text", "").strip()
    finally:
        session.sql(f"REMOVE {AUDIO_STAGE}/{fname}").collect()


def start_session() -> None:
    band = time_band(local_now().hour)
    st.session_state.session_id = "sis-" + str(uuid.uuid4())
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


def respond(prompt: str) -> None:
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


# ---------- UI ----------
st.title("🌊 ご当地AI MAYA")
st.caption("ポートアイランドのデジタル井戸端会議")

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

if hasattr(st, "audio_input"):
    audio = st.audio_input("声で話しかける")
    if audio is not None:
        digest = hash(audio.getvalue())
        if st.session_state.get("last_audio") != digest:
            st.session_state.last_audio = digest
            with st.spinner("聞き取り中…"):
                try:
                    heard = transcribe(audio.getvalue())
                except Exception as e:
                    heard = ""
                    st.error(f"文字起こしに失敗しました: {e}")
            if heard:
                respond(heard)

if prompt := st.chat_input("MAYAに話しかける…", max_chars=500):
    respond(prompt)
