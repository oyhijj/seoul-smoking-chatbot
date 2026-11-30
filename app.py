import time
import streamlit as st
import pandas as pd
import folium
from folium.plugins import MarkerCluster
from streamlit_folium import st_folium
from google import genai
from google.genai import types

# 1. 페이지 기본 설정
st.set_page_config(page_title="서울시 흡연·금연구역 통합 안내 AI", layout="wide")
st.title("🚭 서울시 흡연구역 및 금연구역 통합 안내 서비스")
st.caption("공공데이터 분석 시각화 및 생성형 AI 기반 맞춤형 장소·과태료 안내 챗봇")

# 2. 정제된 CSV 데이터 로드 (캐싱으로 빠른 로딩)
@st.cache_data
def load_data():
    smoke = pd.read_csv("smoke_clean.csv")
    nosmoke = pd.read_csv("nosmoke_clean.csv")
    return smoke, nosmoke

smoke_df, nosmoke_df = load_data()

# 3. 사이드바: API 키 입력 및 자치구 선택
with st.sidebar:
    st.header("⚙️ 설정 및 지역 필터")
    try:
        default_key = st.secrets.get("GEMINI_API_KEY", "")
    except Exception:
        default_key = ""
    api_key = st.text_input("Google Gemini API 키", value=default_key, type="password")
    
    gu_list = ["전체"] + sorted(list(set(smoke_df["자치구"].unique()) | set(nosmoke_df["자치구"].unique())))
    selected_gu = st.selectbox("조회할 자치구 선택", gu_list, index=gu_list.index("노원구") if "노원구" in gu_list else 0)
    
    st.divider()
    st.info("📌 **데이터 출처 및 한계 안내**\n- 서울 열린데이터광장 공공데이터 기반\n- 민간 시설 미포함 및 데이터 갱신 시점에 따라 실제 현장과 차이가 있을 수 있습니다.")

# 4. 선택 자치구 데이터 필터링
if selected_gu == "전체":
    f_smoke = smoke_df
    f_nosmoke = nosmoke_df
    center_lat, center_lng, zoom = 37.5665, 126.9780, 11
else:
    f_smoke = smoke_df[smoke_df["자치구"] == selected_gu]
    f_nosmoke = nosmoke_df[nosmoke_df["자치구"] == selected_gu]
    if not f_nosmoke.empty:
        center_lat, center_lng, zoom = f_nosmoke["위도"].mean(), f_nosmoke["경도"].mean(), 13
    elif not f_smoke.empty:
        center_lat, center_lng, zoom = f_smoke["위도"].mean(), f_smoke["경도"].mean(), 13
    else:
        center_lat, center_lng, zoom = 37.5665, 126.9780, 12

# 5. 화면 분할 (좌측: 통계 & Folium 지도 / 우측: AI 챗봇)
col1, col2 = st.columns([1.1, 1])

with col1:
    st.subheader(f"📊 {selected_gu} 현황 및 위치 지도")
    
    # 요약 지표 카드
    m1, m2, m3 = st.columns(3)
    m1.metric("실외 흡연구역", f"{int(f_smoke['개소수'].sum())}개소")
    m2.metric("지정 금연구역", f"{len(f_nosmoke):,}곳")
    top_penalty = int(f_nosmoke["위반과태료"].mode()[0]) if not f_nosmoke.empty else 100000
    m3.metric("주요 위반과태료", f"{top_penalty:,}원")

    # 자치구별 흡연구역 비교 막대그래프
    with st.expander("서울시 자치구별 흡연시설 분포 그래프 보기", expanded=False):
        chart_data = smoke_df.groupby("자치구")["개소수"].sum().sort_values(ascending=False)
        st.bar_chart(chart_data)

    # Folium 지도 생성
    m = folium.Map(location=[center_lat, center_lng], zoom_start=zoom)
    
    # 흡연구역 마커 (파란색)
    for _, row in f_smoke.dropna(subset=["위도", "경도"]).iterrows():
        folium.Marker(
            location=[row["위도"], row["경도"]],
            popup=f"<b>[흡연구역]</b> {row['설치 위치']}<br>형태: {row['시설 형태']}",
            tooltip=f"흡연구역: {row['설치 위치']} ({row['시설 형태']})",
            icon=folium.Icon(color="blue", icon="info-sign")
        ).add_to(m)
        
    # 금연구역 마커 클러스터 (빨간색 - 데이터가 많으므로 클러스터링 적용)
    cluster = MarkerCluster(name="금연구역").add_to(m)
    sample_nosmoke = f_nosmoke.dropna(subset=["위도", "경도"]).head(500)
    for _, row in sample_nosmoke.iterrows():
        folium.Marker(
            location=[row["위도"], row["경도"]],
            popup=f"<b>[금연구역]</b> {row['금연구역명']}<br>범위: {row['금연구역범위상세']}<br>과태료: {row['위반과태료']:,}원",
            tooltip=f"금연구역: {row['금연구역명']}",
            icon=folium.Icon(color="red", icon="ban-circle")
        ).add_to(cluster)
        
    st_folium(m, width="100%", height=430, returned_objects=[])
    st.caption("🔵 파란색: 실외 흡연구역 | 🔴 빨간색(클러스터): 지정 금연구역")

with col2:
    st.subheader("💬 AI 흡연·금연구역 안내 챗봇")
    
    if "messages" not in st.session_state:
        st.session_state.messages = [
            {"role": "assistant", "content": "안녕하세요! 서울시 공공데이터 기반 흡연·금연구역 안내 AI입니다. 좌측에서 자치구를 선택하거나 궁금한 지역(예: '서울여자대학교 근처 흡연구역 어디 있어?', '강남구 지하철역 금연구역 과태료 얼마야?')을 물어보세요!"}
        ]

    # 대화 기록 출력
    chat_container = st.container(height=420)
    with chat_container:
        for msg in st.session_state.messages:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

    # 질문 입력 처리
    if prompt := st.chat_input("질문을 입력하세요 (예: 태릉입구역 7번출구 근처 흡연구역 어디 있어?)"):
        st.session_state.messages.append({"role": "user", "content": prompt})
        with chat_container:
            with st.chat_message("user"):
                st.markdown(prompt)

        if not api_key:
            reply = "⚠️ 좌측 사이드바에 **Google Gemini API 키**를 먼저 입력해 주세요."
        else:
            # 주요 랜드마크/동 이름 -> 자치구 자동 매핑
            landmark_to_gu = {
                "서울여대": "노원구", "서울여자대학교": "노원구", "화랑대": "노원구", "태릉입구": "노원구", "공릉": "노원구", "노원역": "노원구",
                "홍대": "마포구", "연남": "마포구", "합정": "마포구", "신촌": "서대문구", "이대": "서대문구",
                "강남역": "강남구", "삼성역": "강남구", "코엑스": "강남구", "성수": "성동구", "왕십리": "성동구",
                "건대": "광진구", "명동": "중구", "서울역": "중구", "을지로": "중구", "광화문": "종로구", "혜화": "종로구",
                "여의도": "영등포구", "영등포": "영등포구", "잠실": "송파구", "고속터미널": "서초구", "교대": "서초구"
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

            # 실제 CSV 데이터 검색(Retrieval)
            q_smoke = smoke_df if target_gu == "전체" else smoke_df[smoke_df["자치구"] == target_gu]
            q_nosmoke = nosmoke_df if target_gu == "전체" else nosmoke_df[nosmoke_df["자치구"] == target_gu]
            
            keywords = [w for w in prompt.replace("?", "").split() if len(w) >= 2]
            matched_nosmoke = q_nosmoke[
                q_nosmoke["금연구역명"].apply(lambda x: any(k in str(x) for k in keywords)) |
                q_nosmoke["금연구역구분"].apply(lambda x: any(k in str(x) for k in keywords))
            ].head(15)
            if matched_nosmoke.empty:
                matched_nosmoke = q_nosmoke.head(15)

            context_text = f"""
[대상 지역: {target_gu}]
1. 실외 흡연구역 목록 (총 {int(q_smoke['개소수'].sum())}개소):
{q_smoke[['자치구', '설치 위치', '시설 형태']].to_string(index=False)}

2. 관련 금연구역 데이터 샘플 (해당 지역 총 {len(q_nosmoke)}곳 중 일부):
{matched_nosmoke[['자치구', '금연구역명', '금연구역범위상세', '금연구역구분', '위반과태료']].to_string(index=False)}
"""
            sys_instruction = """
너는 '서울시 흡연구역 및 금연구역 통합 안내 서비스'의 AI 어시스턴트다.
반드시 아래 규칙을 지켜 답변하라:
1. 제공된 [실외 흡연구역 목록]과 [금연구역 데이터]에 있는 사실만 정확히 안내하고, 데이터에 없는 장소를 지어내지 마라.
2. 사용자가 특정 대학이나 역(예: 서울여자대학교, 태릉입구역) 근처를 물으면, 해당 자치구(예: 노원구)에 등록된 실외 흡연구역 목록을 안내하면서 질문한 장소와의 거리/위치 맥락을 친절히 설명하라.
3. 흡연구역 안내 시 '설치 위치'와 '시설 형태(폐쇄형/부분 개방형/완전 개방형)'를 함께 알려주어 올바른 장소 선택을 돕는다.
4. 금연구역 안내 시 '금연구역 범위 상세(예: 출입구 10M 이내)'와 '위반 과태료'를 명확히 알려 간접흡연과 과태료 부과를 예방한다.
5. 모든 답변의 맨 마지막 줄에는 반드시 다음 안내 문구를 덧붙여라:
"※ 본 안내는 서울시 공공데이터를 기준으로 제공되며, 데이터 갱신 시점에 따라 실제 현장 시설 위치 및 운영 현황과 차이가 있을 수 있습니다."
"""
            try:
                client = genai.Client(api_key=api_key)
                reply = None
                # 503 혼잡 시 1.5초 대기 후 재시도 및 예비 모델(gemini-3.5-flash-lite) 자동 전환
                candidate_models = ["gemini-3.8-flash", "gemini-3.8-flash", "gemini-3.5-flash-lite"]
                for idx, model_name in enumerate(candidate_models):
                    try:
                        response = client.models.generate_content(
                            model=model_name,
                            contents=f"참고 데이터:\n{context_text}\n\n사용자 질문: {prompt}",
                            config=types.GenerateContentConfig(system_instruction=sys_instruction)
                        )
                        reply = response.text
                        break
                    except Exception as inner_e:
                        err_msg = str(inner_e)
                        if "503" in err_msg or "429" in err_msg or "404" in err_msg:
                            if idx < len(candidate_models) - 1:
                                time.sleep(1.5)
                                continue
                        raise inner_e
                if not reply:
                    reply = "현재 AI 서버에 일시적으로 요청이 몰리고 있습니다. 5초 후 다시 질문해 주세요."
            except Exception as e:
                reply = f"오류가 발생했습니다: {e}"

        st.session_state.messages.append({"role": "assistant", "content": reply})
        with chat_container:
            with st.chat_message("assistant"):
                st.markdown(reply)
