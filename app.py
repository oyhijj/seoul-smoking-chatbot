import time
import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
from google import genai
from google.genai import types

# 1. 페이지 기본 설정
st.set_page_config(
    page_title="서울시 흡연·금연구역 통합 안내 AI",
    layout="wide"
)
st.title("🚭 서울시 흡연구역 및 금연구역 통합 안내 서비스")
st.caption("공공데이터 기반 맞춤형 장소·과태료 안내 챗봇")

# 2. 데이터 및 최종 HTML 지도 로드
@st.cache_data
def load_data():
    smoke = pd.read_csv("smoke_clean.csv")
    nosmoke = pd.read_csv("nosmoke_clean.csv")
    return smoke, nosmoke

@st.cache_data
def load_map_html():
    with open("서울시_흡연금연구역_최종지도.html", "r", encoding="utf-8") as f:
        return f.read()

smoke_df, nosmoke_df = load_data()
map_html = load_map_html()

# 3. 사이드바 설정
with st.sidebar:
    st.header("⚙️ 설정 및 지역 필터")
    try:
        default_key = st.secrets.get("GEMINI_API_KEY", "")
    except Exception:
        default_key = ""
    api_key = st.text_input(
        "Google Gemini API 키",
        value=default_key,
        type="password"
    )
    
    gu_set = set(smoke_df["자치구"].unique()) | set(nosmoke_df["자치구"].unique())
    gu_list = ["전체"] + sorted(list(gu_set))
    default_idx = gu_list.index("노원구") if "노원구" in gu_list else 0
    selected_gu = st.selectbox("챗봇 기본 조회 자치구", gu_list, index=default_idx)
    
    st.divider()
    st.info(
        "📌 **데이터 출처 및 한계 안내**\n"
        "- 서울 열린데이터광장 및 자치구 공공데이터 기반\n"
        "- 실제 현장 위치 및 운영 현황과 차이가 있을 수 있습니다."
    )

# 4. 화면 분할 (좌측: 최종 통합 지도 / 우측: AI 챗봇)
col1, col2 = st.columns([1.2, 1])

with col1:
    st.subheader("🗺️ 서울시 흡연·금연구역 통합 지도")
    components.html(map_html, height=620, scrolling=False)

with col2:
    st.subheader("💬 AI 흡연·금연구역 안내 챗봇")
    
    if "messages" not in st.session_state:
        welcome_msg = (
            "안녕하세요! 서울시 공공데이터 기반 "
            "흡연·금연구역 안내 AI입니다. "
            "좌측 지도에서 위치를 확인하거나, "
            "궁금한 지역(예: '서울여자대학교 근처 흡연구역 어디 있어?')을 "
            "물어보세요!"
        )
        st.session_state.messages = [
            {"role": "assistant", "content": welcome_msg}
        ]

    chat_container = st.container(height=500)
    with chat_container:
        for msg in st.session_state.messages:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

    if prompt := st.chat_input("질문을 입력하세요 (예: 태릉입구역 7번출구 근처 흡연구역)"):
        st.session_state.messages.append({"role": "user", "content": prompt})
        with chat_container:
            with st.chat_message("user"):
                st.markdown(prompt)

        if not api_key:
            reply = "⚠️ 좌측 사이드바에 **Google Gemini API 키**를 먼저 입력해 주세요."
        else:
            landmark_to_gu = {
                "서울여대": "노원구", "서울여자대학교": "노원구",
                "화랑대": "노원구", "태릉입구": "노원구",
                "공릉": "노원구", "노원역": "노원구",
                "홍대": "마포구", "연남": "마포구", "합정": "마포구",
                "신촌": "서대문구", "이대": "서대문구",
                "강남역": "강남구", "삼성역": "강남구", "코엑스": "강남구",
                "성수": "성동구", "왕십리": "성동구", "건대": "광진구",
                "명동": "중구", "서울역": "중구", "을지로": "중구",
                "광화문": "종로구", "혜화": "종로구",
                "여의도": "영등포구", "영등포": "영등포구",
                "잠실": "송파구", "고속터미널": "서초구", "교대": "서초구"
            }
            
            target_gu = selected_gu
            for gu in smoke_df["자치구"].unique():
                if gu.replace("구", "") in prompt and gu != "전체":
                    target_gu = gu
                    break
            for landmark, mapped_gu in landmark_to_gu.items():
                if landmark in prompt:
                    target_gu = mapped_gu
                    break

            q_smoke = smoke_df if target_gu == "전체" else smoke_df[smoke_df["자치구"] == target_gu]
            q_nosmoke = nosmoke_df if target_gu == "전체" else nosmoke_df[nosmoke_df["자치구"] == target_gu]
            
            keywords = [w for w in prompt.replace("?", "").split() if len(w) >= 2]
            cond1 = q_nosmoke["금연구역명"].apply(lambda x: any(k in str(x) for k in keywords))
            cond2 = q_nosmoke["금연구역구분"].apply(lambda x: any(k in str(x) for k in keywords))
            matched_nosmoke = q_nosmoke[cond1 | cond2].head(15)
            if matched_nosmoke.empty:
                matched_nosmoke = q_nosmoke.head(15)

            smoke_cols = ["자치구", "설치 위치", "시설 형태"]
            nosmoke_cols = ["자치구", "금연구역명", "금연구역범위상세", "금연구역구분", "위반과태료"]
            smoke_str = q_smoke[smoke_cols].to_string(index=False)
            nosmoke_str = matched_nosmoke[nosmoke_cols].to_string(index=False)

            context_lines = [
                f"[대상 지역: {target_gu}]",
                f"1. 실외 흡연구역 목록 (총 {int(q_smoke['개소수'].sum())}개소):",
                smoke_str,
                "",
                f"2. 관련 금연구역 데이터 샘플 (총 {len(q_nosmoke)}곳 중 일부):",
                nosmoke_str
            ]
            context_text = "\n".join(context_lines)

            instruction_lines = [
                "너는 서울시 흡연·금연구역 통합 안내 AI다.",
                "아래 규칙을 지켜 답변하라:",
                "1. 제공된 데이터에 있는 사실만 안내하고 없는 장소를 지어내지 마라.",
                "2. 대학이나 역 근처를 물으면 해당 자치구 흡연구역을 위치 맥락과 함께 설명하라.",
                "3. 흡연구역 안내 시 설치 위치와 시설 형태를 함께 알려주어라.",
                "4. 금연구역 안내 시 금연구역 범위 상세와 위반 과태료를 명확히 알려주어라.",
                "5. 모든 답변의 맨 마지막 줄에는 반드시 아래 문구를 덧붙여라:",
                "※ 본 안내는 서울시 공공데이터를 기준으로 제공되며,",
                "실제 현장 시설 위치 및 운영 현황과 차이가 있을 수 있습니다."
            ]
            sys_instruction = "\n".join(instruction_lines)

            try:
                client = genai.Client(api_key=api_key)
                reply = None
                candidate_models = [
                    "gemini-3.8-flash",
                    "gemini-3.5-flash-lite",
                    "gemini-3.8-flash",
                    "gemini-3.5-flash-lite",
                    "gemini-3.8-flash"
                ]
                for idx, model_name in enumerate(candidate_models):
                    try:
                        response = client.models.generate_content(
                            model=model_name,
                            contents=f"참고 데이터:\n{context_text}\n\n사용자 질문: {prompt}",
                            config=types.GenerateContentConfig(
                                system_instruction=sys_instruction
                            )
                        )
                        reply = response.text
                        break
                    except Exception as inner_e:
                        err_msg = str(inner_e)
                        if "503" in err_msg or "429" in err_msg or "404" in err_msg:
                            if idx < len(candidate_models) - 1:
                                time.sleep(2.0)
                                continue
                        raise inner_e
                if not reply:
                    reply = "현재 AI 서버에 요청이 몰리고 있습니다. 5초 후 다시 질문해 주세요."
            except Exception as e:
                reply = f"오류가 발생했습니다: {e}"

        st.session_state.messages.append({"role": "assistant", "content": reply})
        with chat_container:
            with st.chat_message("assistant"):
                st.markdown(reply)
