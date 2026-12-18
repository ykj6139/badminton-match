import streamlit as st
import pandas as pd
import random
import io

st.set_page_config(page_title="배드민턴 청백전 자동 편성기", page_icon="🏸", layout="wide")

# 급수 점수 매핑 (낮을수록 고수)
GRADE_ORDER = {"A": 1, "B": 2, "C": 3, "D": 4, "E": 5}


def generate_sample_data():
    """테스트용 40명 샘플 명단 생성 (남 24, 여 16)"""
    data = []
    grades = ["A", "B", "C", "D", "E"]
    for i in range(1, 25):
        data.append({
            "이름": f"남선수{i}",
            "성별": "남",
            "급수": grades[(i - 1) % len(grades)],
            "팀고정": "자동"
        })
    for i in range(1, 17):
        data.append({
            "이름": f"여선수{i}",
            "성별": "여",
            "급수": grades[(i - 1) % len(grades)],
            "팀고정": "자동"
        })
    return pd.DataFrame(data)


def balance_teams(df):
    """성별 및 급수 기준으로 청팀/백팀 스네이크 균등 배분"""
    df = df.copy()
    df["급수점수"] = df["급수"].map(GRADE_ORDER).fillna(3)

    # 팀고정 인원 먼저 분리
    fixed = df[df["팀고정"].isin(["청팀", "백팀"])].copy()
    fixed["팀"] = fixed["팀고정"]

    auto = df[~df["팀고정"].isin(["청팀", "백팀"])].copy()
    assigned_rows = []

    blue_count = {"남": len(fixed[(fixed["팀"] == "청팀") & (fixed["성별"] == "남")]),
                  "여": len(fixed[(fixed["팀"] == "청팀") & (fixed["성별"] == "여")])}
    white_count = {"남": len(fixed[(fixed["팀"] == "백팀") & (fixed["성별"] == "남")]),
                   "여": len(fixed[(fixed["팀"] == "백팀") & (fixed["성별"] == "여")])}

    for gender in ["남", "여"]:
        g_df = auto[auto["성별"] == gender].sort_values("급수점수").sample(frac=1, random_state=random.randint(1, 9999))
        g_df = g_df.sort_values("급수점수")
        for _, row in g_df.iterrows():
            row_dict = row.to_dict()
            if blue_count[gender] <= white_count[gender]:
                row_dict["팀"] = "청팀"
                blue_count[gender] += 1
            else:
                row_dict["팀"] = "백팀"
                white_count[gender] += 1
            assigned_rows.append(row_dict)

    result = pd.concat([fixed, pd.DataFrame(assigned_rows)], ignore_index=True)
    result = result.drop(columns=["급수점수"])
    return result.sort_values(["팀", "성별", "급수", "이름"]).reset_index(drop=True)


def make_pairs(players, needed_matches, size=2):
    """중복을 최소화하며 팀 내 조합 생성"""
    pairs = []
    if len(players) < size:
        return pairs
    used_counts = {p: 0 for p in players}
    for _ in range(needed_matches):
        sorted_p = sorted(players, key=lambda x: (used_counts[x], random.random()))
        chosen = sorted_p[:size]
        for p in chosen:
            used_counts[p] += 1
        pairs.append(", ".join(chosen))
    return pairs


def make_mixed_pairs(males, females, needed_matches):
    """혼복 조합(남1+여1) 생성"""
    pairs = []
    if not males or not females:
        return pairs
    m_cnt = {m: 0 for m in males}
    f_cnt = {f: 0 for f in females}
    for _ in range(needed_matches):
        m = sorted(males, key=lambda x: (m_cnt[x], random.random()))[0]
        f = sorted(females, key=lambda x: (f_cnt[x], random.random()))[0]
        m_cnt[m] += 1
        f_cnt[f] += 1
        pairs.append(f"{m}, {f}")
    return pairs


def create_matches(roster_df, num_md, num_wd, num_xd, num_3p, num_courts):
    """종목별 청백전 대진표 생성"""
    b_m = roster_df[(roster_df["팀"] == "청팀") & (roster_df["성별"] == "남")]["이름"].tolist()
    b_f = roster_df[(roster_df["팀"] == "청팀") & (roster_df["성별"] == "여")]["이름"].tolist()
    w_m = roster_df[(roster_df["팀"] == "백팀") & (roster_df["성별"] == "남")]["이름"].tolist()
    w_f = roster_df[(roster_df["팀"] == "백팀") & (roster_df["성별"] == "여")]["이름"].tolist()

    b_all = b_m + b_f
    w_all = w_m + w_f

    matches = []

    # 1. 남복
    b_md = make_pairs(b_m, num_md, 2)
    w_md = make_pairs(w_m, num_md, 2)
    for b, w in zip(b_md, w_md):
        matches.append({"종목": "남복", "청팀": b, "백팀": w})

    # 2. 여복
    b_wd = make_pairs(b_f, num_wd, 2)
    w_wd = make_pairs(w_f, num_wd, 2)
    for b, w in zip(b_wd, w_wd):
        matches.append({"종목": "여복", "청팀": b, "백팀": w})

    # 3. 혼복
    b_xd = make_mixed_pairs(b_m, b_f, num_xd)
    w_xd = make_mixed_pairs(w_m, w_f, num_xd)
    for b, w in zip(b_xd, w_xd):
        matches.append({"종목": "혼복", "청팀": b, "백팀": w})

    # 4. 3인 게임 (남녀 혼합 자유 3인)
    b_3p = make_pairs(b_all, num_3p, 3)
    w_3p = make_pairs(w_all, num_3p, 3)
    for b, w in zip(b_3p, w_3p):
        matches.append({"종목": "3인게임", "청팀": b, "백팀": w})

    # 라운드 및 코트 배정
    rows = []
    for idx, m in enumerate(matches):
        rows.append({
            "번호": idx + 1,
            "라운드": (idx // num_courts) + 1,
            "코트": f"{(idx % num_courts) + 1}코트",
            "종목": m["종목"],
            "청팀": m["청팀"],
            "청팀점수": 0,
            "백팀점수": 0,
            "백팀": m["백팀"],
            "승리팀": "대기"
        })
    return pd.DataFrame(rows)


def to_excel_bytes(roster_df, match_df):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        roster_df.to_excel(writer, index=False, sheet_name="청백팀명단")
        match_df.to_excel(writer, index=False, sheet_name="대진표및결과")
    return output.getvalue()


# 세션 상태 초기화
if "roster" not in st.session_state:
    st.session_state.roster = balance_teams(generate_sample_data())
if "matches" not in st.session_state:
    st.session_state.matches = pd.DataFrame()

st.title("🏸 배드민턴 청백전 대진표 자동 편성기")
st.caption("남복 · 여복 · 혼복 · 3인 게임 자동 편성 및 실시간 승패 집계")

tab1, tab2, tab3 = st.tabs(["1️⃣ 명단 관리 & 팀 편성", "2️⃣ 대진표 자동 생성", "3️⃣ 실시간 점수판 & 결과"])

# ---------------- TAB 1 ----------------
with tab1:
    col1, col2 = st.columns([1, 2])
    with col1:
        st.subheader("명단 업로드")
        uploaded = st.file_uploader("엑셀(.xlsx) 또는 CSV 업로드", type=["xlsx", "csv"])
        if uploaded is not None:
            if uploaded.name.endswith(".csv"):
                df_in = pd.read_csv(uploaded)
            else:
                df_in = pd.read_excel(uploaded)
            required_cols = {"이름", "성별", "급수"}
            if required_cols.issubset(df_in.columns):
                if "팀고정" not in df_in.columns:
                    df_in["팀고정"] = "자동"
                st.session_state.roster = balance_teams(df_in)
                st.success(f"{len(df_in)}명 명단 업로드 및 팀 배정 완료!")
            else:
                st.error("필수 컬럼(이름, 성별, 급수)이 없습니다.")

        # 템플릿 다운로드
        sample_buf = io.BytesIO()
        generate_sample_data().to_excel(sample_buf, index=False, engine="openpyxl")
        st.download_button(
            "📥 엑셀 양식(샘플 40명) 다운로드",
            data=sample_buf.getvalue(),
            file_name="청백전_명단양식.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

        if st.button("🔄 청백팀 다시 자동 밸런스 배분", use_container_width=True, type="primary"):
            st.session_state.roster = balance_teams(st.session_state.roster)
            st.rerun()

    with col2:
        st.subheader("청백팀 편성 현황 (표에서 직접 수정 가능)")
        edited_roster = st.data_editor(
            st.session_state.roster,
            num_rows="dynamic",
            use_container_width=True,
            column_config={
                "성별": st.column_config.SelectboxColumn(options=["남", "여"]),
                "급수": st.column_config.SelectboxColumn(options=["A", "B", "C", "D", "E"]),
                "팀고정": st.column_config.SelectboxColumn(options=["자동", "청팀", "백팀"]),
                "팀": st.column_config.SelectboxColumn(options=["청팀", "백팀"]),
            }
        )
        st.session_state.roster = edited_roster

        b_cnt = len(edited_roster[edited_roster["팀"] == "청팀"])
        w_cnt = len(edited_roster[edited_roster["팀"] == "백팀"])
        c1, c2 = st.columns(2)
        c1.metric("🔵 청팀 인원", f"{b_cnt}명")
        c2.metric("⚪ 백팀 인원", f"{w_cnt}명")

# ---------------- TAB 2 ----------------
with tab2:
    st.subheader("종목별 경기 수 및 코트 설정")
    c1, c2, c3, c4, c5 = st.columns(5)
    num_md = c1.number_input("남복 경기 수", min_value=0, max_value=30, value=6)
    num_wd = c2.number_input("여복 경기 수", min_value=0, max_value=30, value=4)
    num_xd = c3.number_input("혼복 경기 수", min_value=0, max_value=30, value=6)
    num_3p = c4.number_input("3인 게임 수", min_value=0, max_value=20, value=2)
    num_courts = c5.number_input("사용 코트 수", min_value=1, max_value=12, value=4)

    if st.button("⚡ 대진표 자동 생성하기", type="primary", use_container_width=True):
        st.session_state.matches = create_matches(
            st.session_state.roster, num_md, num_wd, num_xd, num_3p, num_courts
        )
        st.success(f"총 {len(st.session_state.matches)}경기 대진표가 생성되었습니다!")

    if not st.session_state.matches.empty:
        st.dataframe(st.session_state.matches, use_container_width=True, hide_index=True)

# ---------------- TAB 3 ----------------
with tab3:
    if st.session_state.matches.empty:
        st.info("먼저 [2️⃣ 대진표 자동 생성] 탭에서 대진표를 생성해 주세요.")
    else:
        st.subheader("점수 입력 (점수를 수정하면 승패가 자동 계산됩니다)")
        edited_matches = st.data_editor(
            st.session_state.matches.drop(columns=["승리팀"]),
            use_container_width=True,
            hide_index=True,
            disabled=["번호", "라운드", "코트", "종목", "청팀", "백팀"],
            column_config={
                "청팀점수": st.column_config.NumberColumn(min_value=0, max_value=50, step=1),
                "백팀점수": st.column_config.NumberColumn(min_value=0, max_value=50, step=1),
            }
        )

        # 승패 자동 계산
        def get_winner(row):
            if row["청팀점수"] == 0 and row["백팀점수"] == 0:
                return "대기"
            elif row["청팀점수"] > row["백팀점수"]:
                return "청팀"
            elif row["백팀점수"] > row["청팀점수"]:
                return "백팀"
            return "무승부"

        edited_matches["승리팀"] = edited_matches.apply(get_winner, axis=1)
        st.session_state.matches = edited_matches

        blue_wins = (edited_matches["승리팀"] == "청팀").sum()
        white_wins = (edited_matches["승리팀"] == "백팀").sum()
        blue_pts = edited_matches["청팀점수"].sum()
        white_pts = edited_matches["백팀점수"].sum()

        st.divider()
        m1, m2, m3 = st.columns(3)
        m1.metric("🔵 청팀 총 승수", f"{blue_wins}승", delta=f"총 득점 {blue_pts}")
        m2.metric("⚪ 백팀 총 승수", f"{white_wins}승", delta=f"총 득점 {white_pts}")
        if blue_wins > white_wins:
            m3.success("🏆 현재 선두: **청팀**")
        elif white_wins > blue_wins:
            m3.success("🏆 현재 선두: **백팀**")
        else:
            m3.warning("⚖️ 현재 상태: **동점**")

        # 최종 결과 엑셀 다운로드
        excel_data = to_excel_bytes(st.session_state.roster, edited_matches)
        st.download_button(
            "📥 최종 명단 및 경기 결과 엑셀 다운로드",
            data=excel_data,
            file_name="청백전_최종결과.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True
        )