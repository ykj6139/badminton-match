import streamlit as st
import pandas as pd
import random
import io

st.set_page_config(page_title="배드민턴 청백전 자동 편성기", page_icon="🏸", layout="wide")

# 급수 점수 매핑 (낮을수록 고수: A=1, B=2, C=3, D=4, E=5)
GRADE_ORDER = {"A": 1, "B": 2, "C": 3, "D": 4, "E": 5}


def generate_sample_data():
    """테스트용 40명 샘플 명단 생성 (남 24, 여 16)"""
    data = []
    grades = ["A", "B", "C", "D", "E"]
    for i in range(1, 25):
        data.append({"이름": f"남선수{i}", "성별": "남", "급수": grades[(i - 1) % 5], "팀고정": "자동"})
    for i in range(1, 17):
        data.append({"이름": f"여선수{i}", "성별": "여", "급수": grades[(i - 1) % 5], "팀고정": "자동"})
    return pd.DataFrame(data)


def balance_teams(df):
    """성별 및 급수 기준으로 청팀/백팀 스네이크 균등 배분"""
    df = df.copy()
    df["급수점수"] = df["급수"].map(GRADE_ORDER).fillna(3)

    fixed = df[df["팀고정"].isin(["청팀", "백팀"])].copy()
    fixed["팀"] = fixed["팀고정"]

    auto = df[~df["팀고정"].isin(["청팀", "백팀"])].copy()
    assigned_rows = []

    blue_count = {
        "남": len(fixed[(fixed["팀"] == "청팀") & (fixed["성별"] == "남")]),
        "여": len(fixed[(fixed["팀"] == "청팀") & (fixed["성별"] == "여")]),
    }
    white_count = {
        "남": len(fixed[(fixed["팀"] == "백팀") & (fixed["성별"] == "남")]),
        "여": len(fixed[(fixed["팀"] == "백팀") & (fixed["성별"] == "여")]),
    }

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


def pair_key(a, b):
    return tuple(sorted([a, b]))


def pick_best_team_and_match(
    b_pool, w_pool, size, category_games, event_games,
    partner_hist, opponent_hist, grade_map,
    mixed_b=None, mixed_w=None, trials=500, same_level_only=False
):
    """
    category_games: 복식(남·여·혼 합산) 또는 3인게임 별도 카운터
    출전 횟수 균등 + 파트너/상대 중복 최소화 + 급수 밸런스 매칭
    """
    best_score = float("inf")
    best_b, best_w = None, None

    def sample_team(pool, k, mixed_info):
        if mixed_info is not None:
            males, females = mixed_info
            if not males or not females:
                return None
            m_min = min(category_games[p] for p in males)
            f_min = min(category_games[p] for p in females)
            m_cands = [p for p in males if category_games[p] <= m_min + 1]
            f_cands = [p for p in females if category_games[p] <= f_min + 1]
            return [random.choice(m_cands), random.choice(f_cands)]
        else:
            if len(pool) < k:
                return None
            sorted_p = sorted(pool, key=lambda p: (category_games[p], event_games[p], random.random()))
            window = min(len(sorted_p), k + 6)
            return random.sample(sorted_p[:window], k)

    for _ in range(trials):
        tb = sample_team(b_pool, size, mixed_b)
        tw = sample_team(w_pool, size, mixed_w)
        if tb is None or tw is None:
            return None, None

        players = tb + tw

        # 1) 해당 부문(복식 합산 / 3인 별도) 출전 횟수 편차 페널티
        game_cost = sum(category_games[p] * 1000 + event_games[p] * 80 for p in players)

        # 2) 파트너 중복 페널티
        partner_cost = 0
        for team in (tb, tw):
            for i in range(len(team)):
                for j in range(i + 1, len(team)):
                    partner_cost += partner_hist.get(pair_key(team[i], team[j]), 0) * 500

        # 3) 상대 중복 페널티
        opponent_cost = 0
        for pb in tb:
            for pw in tw:
                opponent_cost += opponent_hist.get(pair_key(pb, pw), 0) * 300

        # 4) 급수 밸런스 페널티 (청팀 vs 백팀 급수 점수 합산 차이)
        b_grade_sum = sum(grade_map[p] for p in tb)
        w_grade_sum = sum(grade_map[p] for p in tw)
        grade_diff = abs(b_grade_sum - w_grade_sum)
        grade_cost = grade_diff * 450

        if same_level_only:
            b_spread = max(grade_map[p] for p in tb) - min(grade_map[p] for p in tb)
            w_spread = max(grade_map[p] for p in tw) - min(grade_map[p] for p in tw)
            grade_cost += (b_spread + w_spread) * 250

        score = game_cost + partner_cost + opponent_cost + grade_cost + random.uniform(0, 1)
        if score < best_score:
            best_score = score
            best_b, best_w = tb, tw

    return best_b, best_w


def create_matches(roster_df, num_md, num_wd, num_xd, num_3p, num_courts, same_level_only=False):
    all_names = roster_df["이름"].tolist()
    grade_map = {
        r["이름"]: GRADE_ORDER.get(r["급수"], 3) for _, r in roster_df.iterrows()
    }
    grade_label_map = {
        r["이름"]: r["급수"] for _, r in roster_df.iterrows()
    }

    b_m = roster_df[(roster_df["팀"] == "청팀") & (roster_df["성별"] == "남")]["이름"].tolist()
    b_f = roster_df[(roster_df["팀"] == "청팀") & (roster_df["성별"] == "여")]["이름"].tolist()
    w_m = roster_df[(roster_df["팀"] == "백팀") & (roster_df["성별"] == "남")]["이름"].tolist()
    w_f = roster_df[(roster_df["팀"] == "백팀") & (roster_df["성별"] == "여")]["이름"].tolist()

    b_all = b_m + b_f
    w_all = w_m + w_f

    # 복식(남복+여복+혼복)과 3인 게임 출전 횟수 분리 집계
    doubles_games = {n: 0 for n in all_names}
    triples_games = {n: 0 for n in all_names}
    partner_hist = {}
    opponent_hist = {}

    matches = []
    event_specs = [
        ("남복", num_md, 2, b_m, w_m, None, None, doubles_games),
        ("여복", num_wd, 2, b_f, w_f, None, None, doubles_games),
        ("혼복", num_xd, 2, b_all, w_all, (b_m, b_f), (w_m, w_f), doubles_games),
        ("3인게임", num_3p, 3, b_all, w_all, None, None, triples_games),
    ]

    for ev_name, count, size, b_pool, w_pool, mixed_b, mixed_w, category_counter in event_specs:
        event_games = {n: 0 for n in all_names}
        for _ in range(count):
            tb, tw = pick_best_team_and_match(
                b_pool, w_pool, size, category_counter, event_games,
                partner_hist, opponent_hist, grade_map,
                mixed_b=mixed_b, mixed_w=mixed_w,
                same_level_only=same_level_only
            )
            if tb is None or tw is None:
                continue

            for p in tb + tw:
                category_counter[p] += 1
                event_games[p] += 1
            for team in (tb, tw):
                for i in range(len(team)):
                    for j in range(i + 1, len(team)):
                        k = pair_key(team[i], team[j])
                        partner_hist[k] = partner_hist.get(k, 0) + 1
            for pb in tb:
                for pw in tw:
                    k = pair_key(pb, pw)
                    opponent_hist[k] = opponent_hist.get(k, 0) + 1

            b_str = ", ".join([f"{p}({grade_label_map[p]})" for p in tb])
            w_str = ", ".join([f"{p}({grade_label_map[p]})" for p in tw])
            b_avg = round(sum(grade_map[p] for p in tb) / len(tb), 1)
            w_avg = round(sum(grade_map[p] for p in tw) / len(tw), 1)

            matches.append({
                "종목": ev_name,
                "청팀": b_str,
                "백팀": w_str,
                "청팀평균": b_avg,
                "백팀평균": w_avg
            })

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
            "평균급수(청:백)": f"{m['청팀평균']} : {m['백팀평균']}",
            "승리팀": "대기",
        })

    stat_rows = []
    for _, r in roster_df.iterrows():
        n = r["이름"]
        d_cnt = doubles_games.get(n, 0)
        t_cnt = triples_games.get(n, 0)
        stat_rows.append({
            "이름": n,
            "팀": r["팀"],
            "성별": r["성별"],
            "급수": r["급수"],
            "복식(남·여·혼)": d_cnt,
            "3인게임": t_cnt,
            "총출전횟수": d_cnt + t_cnt,
        })
    stats_df = pd.DataFrame(stat_rows).sort_values(
        ["복식(남·여·혼)", "3인게임", "팀", "이름"], ascending=[False, False, True, True]
    ).reset_index(drop=True)

    dup_partners = sum(v - 1 for v in partner_hist.values() if v > 1)
    dup_opponents = sum(v - 1 for v in opponent_hist.values() if v > 1)

    return pd.DataFrame(rows), stats_df, dup_partners, dup_opponents


def to_excel_bytes(roster_df, match_df, stats_df=None):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        roster_df.to_excel(writer, index=False, sheet_name="청백팀명단")
        match_df.to_excel(writer, index=False, sheet_name="대진표및결과")
        if stats_df is not None and not stats_df.empty:
            stats_df.to_excel(writer, index=False, sheet_name="개인별출전통계")
    return output.getvalue()


if "roster" not in st.session_state:
    st.session_state.roster = balance_teams(generate_sample_data())
if "matches" not in st.session_state:
    st.session_state.matches = pd.DataFrame()
if "stats" not in st.session_state:
    st.session_state.stats = pd.DataFrame()
if "dup_info" not in st.session_state:
    st.session_state.dup_info = (0, 0)

st.title("🏸 배드민턴 청백전 대진표 자동 편성기")
st.caption("복식(남·여·혼) & 3인게임 별도 균등 출전 · 급수 밸런스 · 파트너/상대 중복 최소화")

tab1, tab2, tab3 = st.tabs(["1️⃣ 명단 관리 & 팀 편성", "2️⃣ 대진표 자동 생성", "3️⃣ 실시간 점수판 & 결과"])

with tab1:
    col1, col2 = st.columns([1, 2])
    with col1:
        st.subheader("명단 업로드")
        uploaded = st.file_uploader("엑셀(.xlsx) 또는 CSV 업로드", type=["xlsx", "csv"])
        if uploaded is not None:
            df_in = pd.read_csv(uploaded) if uploaded.name.endswith(".csv") else pd.read_excel(uploaded)
            if {"이름", "성별", "급수"}.issubset(df_in.columns):
                if "팀고정" not in df_in.columns:
                    df_in["팀고정"] = "자동"
                st.session_state.roster = balance_teams(df_in)
                st.success(f"{len(df_in)}명 명단 업로드 및 팀 배정 완료!")
            else:
                st.error("필수 컬럼(이름, 성별, 급수)이 없습니다.")

        sample_buf = io.BytesIO()
        generate_sample_data().to_excel(sample_buf, index=False, engine="openpyxl")
        st.download_button(
            "📥 엑셀 양식(샘플 40명) 다운로드",
            data=sample_buf.getvalue(),
            file_name="청백전_명단양식.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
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
            },
        )
        st.session_state.roster = edited_roster
        c1, c2 = st.columns(2)
        c1.metric("🔵 청팀 인원", f"{(edited_roster['팀'] == '청팀').sum()}명")
        c2.metric("⚪ 백팀 인원", f"{(edited_roster['팀'] == '백팀').sum()}명")

with tab2:
    st.subheader("종목별 경기 수 및 코트 설정")
    c1, c2, c3, c4, c5 = st.columns(5)
    num_md = c1.number_input("남복 경기 수", min_value=0, max_value=40, value=6)
    num_wd = c2.number_input("여복 경기 수", min_value=0, max_value=40, value=4)
    num_xd = c3.number_input("혼복 경기 수", min_value=0, max_value=40, value=6)
    num_3p = c4.number_input("3인 게임 수", min_value=0, max_value=30, value=4)
    num_courts = c5.number_input("사용 코트 수", min_value=1, max_value=12, value=4)

    same_level_only = st.checkbox(
        "같은 팀 내에서도 비슷한 급수끼리 우선 짝짓기 (예: A조+E조 혼합 방지)",
        value=True
    )

    if st.button("⚡ 복식·3인 분리 균등 대진표 생성", type="primary", use_container_width=True):
        m_df, s_df, dup_p, dup_o = create_matches(
            st.session_state.roster, num_md, num_wd, num_xd, num_3p, num_courts,
            same_level_only=same_level_only
        )
        st.session_state.matches = m_df
        st.session_state.stats = s_df
        st.session_state.dup_info = (dup_p, dup_o)
        st.success(f"총 {len(m_df)}경기 대진표가 생성되었습니다!")

    if not st.session_state.matches.empty:
        dup_p, dup_o = st.session_state.dup_info
        s_df = st.session_state.stats
        d_min, d_max = int(s_df["복식(남·여·혼)"].min()), int(s_df["복식(남·여·혼)"].max())
        t_min, t_max = int(s_df["3인게임"].min()), int(s_df["3인게임"].max())

        k1, k2, k3, k4 = st.columns(4)
        k1.metric("복식(남·여·혼) 출전 범위", f"{d_min} ~ {d_max}회")
        k2.metric("3인게임 출전 범위", f"{t_min} ~ {t_max}회")
        k3.metric("동일 파트너 중복", f"{dup_p}회")
        k4.metric("동일 상대 중복", f"{dup_o}회")

        st.dataframe(st.session_state.matches, use_container_width=True, hide_index=True)

        with st.expander("👥 개인별 출전 횟수 통계 확인 (복식 / 3인 분리)", expanded=False):
            st.dataframe(s_df, use_container_width=True, hide_index=True)

with tab3:
    if st.session_state.matches.empty:
        st.info("먼저 [2️⃣ 대진표 자동 생성] 탭에서 대진표를 생성해 주세요.")
    else:
        st.subheader("점수 입력 (점수를 수정하면 승패가 자동 계산됩니다)")
        edited_matches = st.data_editor(
            st.session_state.matches.drop(columns=["승리팀"]),
            use_container_width=True,
            hide_index=True,
            disabled=["번호", "라운드", "코트", "종목", "청팀", "백팀", "평균급수(청:백)"],
            column_config={
                "청팀점수": st.column_config.NumberColumn(min_value=0, max_value=50, step=1),
                "백팀점수": st.column_config.NumberColumn(min_value=0, max_value=50, step=1),
            },
        )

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

        excel_data = to_excel_bytes(st.session_state.roster, edited_matches, st.session_state.stats)
        st.download_button(
            "📥 최종 명단·경기 결과·출전 통계 엑셀 다운로드",
            data=excel_data,
            file_name="청백전_최종결과.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )
