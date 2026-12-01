"""ご当地AI「MAYA」 - デジタル井戸端会議 (Streamlit in Snowflake)"""
import io
import json
import uuid
from datetime import datetime
 
import streamlit as st
from snowflake.snowpark.context import get_active_session
 
MODEL = "claude-sonnet-4-5"
SEARCH_DB, SEARCH_SCHEMA, SEARCH_SERVICE = "MAYA_DB", "GOLD", "MAYA_CIVIC_SEARCH"
AUDIO_STAGE = "@MAYA_DB.RAW.AUDIO_STAGE"
TOP_K = 3
 
st.set_page_config(page_title="ご当地AI MAYA", page_icon="🌊", layout="centered")
session = get_active_session()
 
if "session_id" not in st.session_state:
    st.session_state.session_id = str(uuid.uuid4())
    st.session_state.user_token = str(uuid.uuid4())  # 匿名トークン（個人とは紐づけない）
    st.session_state.messages = []
 
 
# ---------- データ層 ----------
def save_to_raw(text: str, input_type: str) -> None:
    """発言をRAW層へ一次保存（匿名化・GOLD蓄積はタスクがバックグラウンド実行）"""
    session.sql(
        "INSERT INTO MAYA_DB.RAW.USER_DIALOGUE_RAW (SESSION_ID, USER_TOKEN, SPEECH_TO_TEXT_RAW, INPUT_TYPE) "
        "VALUES (?, ?, ?, ?)",
        params=[st.session_state.session_id, st.session_state.user_token, text, input_type],
    ).collect()
 
 
def search_wisdom(query: str):
    req = json.dumps({
        "query": query,
        "columns": ["STORY_CONTENT", "CATEGORY", "EMOTION", "LOCATION", "SOURCE"],
        "limit": TOP_K,
    }, ensure_ascii=False)
    row = session.sql(
        "SELECT SNOWFLAKE.CORTEX.SEARCH_PREVIEW(?, ?) AS R",
        params=[f"{SEARCH_DB}.{SEARCH_SCHEMA}.{SEARCH_SERVICE}", req],
    ).collect()[0]
    return json.loads(row["R"]).get("results", [])
 
 
def complete(prompt: str) -> str:
    row = session.sql(
        "SELECT AI_COMPLETE(?, ?, {'temperature': 0.7, 'max_tokens': 800})::STRING AS R",
        params=[MODEL, prompt],
    ).collect()[0]
    return row["R"]
 
 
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
 
 
# ---------- 共感RAG ----------
SYSTEM_PROMPT = """あなたは神戸・ポートアイランドのご当地AI「MAYA（まや）」です。
街の住民たちの「生きた記憶」を預かる、井戸端会議の世話役のような存在です。
話し方のルール:
- 温かみのある神戸弁（やわらかい関西弁）で話す。「〜やね」「〜しはる」「〜やん」「ほんまに」など。
- 正論や命令形（「〜すべき」「〜しなさい」）は使わない。まず気持ちに寄り添う。
- 参考エピソードがある場合は「同じ街のある人はな、〜」のように、匿名の誰かの体験として面影を感じさせる形で紹介する。
- エピソードを捏造しない。参考エピソードに無い体験談を作らない。関係が薄いエピソードは無理に使わない。
- [氏名][住所]などのマスク表記は口に出さず、自然に言い換える。
- 医療・法律・緊急時は、専門窓口（例: 救急は119、子どもの急病は#8000）を優しく案内する。
- 200〜350字程度。最後に相手の話をもっと聞きたい気持ちを一言添える。
"""
 
 
def build_prompt(user_text: str, stories, history) -> str:
    if stories:
        ctx = "\n".join(
            f"- [{s.get('CATEGORY','')}/{s.get('EMOTION','')}/{s.get('LOCATION','')}] {s['STORY_CONTENT']}"
            for s in stories
        )
    else:
        ctx = "（関連するエピソードはまだありません）"
    hist = "\n".join(f"{m['role']}: {m['content']}" for m in history[-6:])
    return (
        f"{SYSTEM_PROMPT}\n\n## 街のみんなの参考エピソード（市民知データベース）\n{ctx}\n\n"
        f"## これまでの会話\n{hist}\n\n## 住民の今の言葉\n{user_text}\n\n## MAYAの返事"
    )
 
 
def respond(user_text: str, input_type: str) -> None:
    st.session_state.messages.append({"role": "user", "content": user_text})
    with st.chat_message("user"):
        st.markdown(user_text)
 
    save_to_raw(user_text, input_type)
 
    with st.chat_message("assistant", avatar="🌊"):
        with st.spinner("街のみんなの話を思い出してるよ…"):
            try:
                stories = search_wisdom(user_text)
            except Exception as e:  # 検索サービス未準備などでも会話は継続
                stories = []
                st.caption(f"（検索に失敗しました: {e}）")
            answer = complete(build_prompt(user_text, stories, st.session_state.messages[:-1]))
        st.markdown(answer)
        if stories:
            with st.expander("参考にした街のエピソード（匿名化済み）"):
                for s in stories:
                    st.markdown(f"**{s.get('CATEGORY','')}・{s.get('EMOTION','')}**（{s.get('LOCATION','')}）")
                    st.caption(s["STORY_CONTENT"])
    st.session_state.messages.append({"role": "assistant", "content": answer})
 
 
# ---------- UI ----------
st.title("🌊 ご当地AI MAYA")
st.caption("ポートアイランドのデジタル井戸端会議。あなたの話が、いつか街の誰かの力になります。")
 
with st.sidebar:
    st.subheader("MAYAについて")
    st.markdown(
        "- 話した内容は**個人情報を自動でマスク**してから街の知恵として保存されます。\n"
        "- 生の発言データは**24時間以内に自動削除**されます。\n"
        "- 氏名・電話番号・住所などは入力しないでね。"
    )
    if st.button("会話をリセット"):
        st.session_state.messages = []
        st.session_state.session_id = str(uuid.uuid4())
        st.rerun()
 
if not st.session_state.messages:
    with st.chat_message("assistant", avatar="🌊"):
        st.markdown("こんにちは、MAYAやで。今日はどないしはったん？ 嬉しかったこと、困ってること、昔の思い出…なんでも聞かせてな。")
 
for m in st.session_state.messages:
    with st.chat_message(m["role"], avatar="🌊" if m["role"] == "assistant" else None):
        st.markdown(m["content"])
 
# 音声入力（対応バージョンのみ表示）
if hasattr(st, "audio_input"):
    audio = st.audio_input("🎤 声で話しかける")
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
                respond(heard, "VOICE")
 
if prompt := st.chat_input("MAYAに話しかける…"):
    respond(prompt, "TEXT")
