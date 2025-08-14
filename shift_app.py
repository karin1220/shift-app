import streamlit as st
import pandas as pd
from ortools.sat.python import cp_model

st.set_page_config(page_title="AIシフト作成（iPad対応・希望休OK）", layout="wide")
st.title("AIシフト作成アプリ（最小限・希望休対応）")
st.write("""
**使い方（iPad OK）：**
1) 下で日数・必要時間・スタッフ情報を入力  
2) 「シフト候補をつくる」を押すと候補が表示されます  
3) 表をコピーしてExcel/スプレッドシートに貼り付け、最終調整してください  
""")

# --- 基本設定 ---
with st.sidebar:
    st.header("基本設定")
    days = st.number_input("シフト日数", min_value=1, max_value=31, value=7, step=1)
    required_hours = st.number_input("1日あたり必要な合計勤務時間（時間）", min_value=0, max_value=200, value=16, step=1)
    staff_count = st.number_input("スタッフ人数", min_value=1, max_value=50, value=3, step=1)

st.subheader("スタッフ情報と希望休")

# --- スタッフ情報入力 ---
staff_list = []
tabs = st.tabs([f"スタッフ{i+1}" for i in range(staff_count)])
for i, tab in enumerate(tabs):
    with tab:
        name = st.text_input("名前", value=f"スタッフ{i+1}", key=f"name_{i}")
        min_h = st.number_input("勤務する日に最低入れたい時間（h）", min_value=0, max_value=24, value=4, step=1, key=f"min_{i}")
        max_h = st.number_input("1日の最大勤務時間（h）", min_value=0, max_value=24, value=8, step=1, key=f"max_{i}")
        st.caption("※『勤務する日』だけ最低時間が適用されます。休みの日は0になります。")
        wish_off = []
        cols = st.columns(7)  # 7列で並べる
        for d in range(days):
            with cols[d % 7]:
                wish_off.append(st.checkbox(f"Day {d+1}\n休み希望", key=f"off_{i}_{d}"))
        staff_list.append({"name": name, "min": int(min_h), "max": int(max_h), "off": wish_off})

# --- 生成ボタン ---
go = st.button("🧮 シフト候補をつくる", type="primary")

if go:
    # OR-Tools モデル
    model = cp_model.CpModel()
    works = {}  # 勤務する/しない（0/1）
    hours = {}  # 勤務時間（整数時間）

    # 変数作成
    for s, staff in enumerate(staff_list):
        for d in range(days):
            works[(s, d)] = model.NewBoolVar(f"work_{s}_{d}")
            hours[(s, d)] = model.NewIntVar(0, staff["max"], f"hours_{s}_{d}")

            # 希望休：その日は働かない＆0時間
            if staff["off"][d]:
                model.Add(works[(s, d)] == 0)
                model.Add(hours[(s, d)] == 0)
            else:
                # 勤務しないときは0時間、勤務するときは最低時間以上
                model.Add(hours[(s, d)] <= staff["max"] * works[(s, d)])
                if staff["min"] > 0:
                    model.Add(hours[(s, d)] >= staff["min"] * works[(s, d)])

    # 1日あたりの不足/過剰スラック（常に解が出るように）
    short_slack = {}
    over_slack = {}
    BIG = 10_000
    for d in range(days):
        short_slack[d] = model.NewIntVar(0, BIG, f"short_{d}")
        over_slack[d] = model.NewIntVar(0, BIG, f"over_{d}")
        model.Add(
            sum(hours[(s, d)] for s in range(len(staff_list))) + short_slack[d] - over_slack[d] == required_hours
        )

    # 目的：不足と過剰を最小化（ピッタリに近づける）
    model.Minimize(sum(short_slack.values()) + sum(over_slack.values()))

    # ソルバー
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 10.0  # 10秒上限
    status = solver.Solve(model)

    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        # 結果テーブル
        data = []
        for s, staff in enumerate(staff_list):
            row = [int(solver.Value(hours[(s, d)])) for d in range(days)]
            data.append(row)
        df = pd.DataFrame(data, columns=[f"Day {d+1}" for d in range(days)], index=[stf["name"] for stf in staff_list])

        # 合計行
        totals = [df[col].sum() for col in df.columns]
        df_display = df.copy()
        df_display.loc["合計（実績）"] = totals

        # 不足・過剰の行
        shorts = [int(solver.Value(short_slack[d])) for d in range(days)]
        overs = [int(solver.Value(over_slack[d])) for d in range(days)]
        df_display.loc["不足（+）"] = shorts
        df_display.loc["過剰（+）"] = overs

        st.success("シフト候補が作成できました。")
        st.dataframe(df_display)

        # CSVダウンロード
        csv = df_display.to_csv().encode("utf-8-sig")
        st.download_button("⬇️ CSVをダウンロード", data=csv, file_name="shift_candidate.csv", mime="text/csv")

        # 簡易の注意
        st.caption("※ 不足・過剰が0に近いほど条件に合った配分です。最終調整はスプレッドシート等で行ってください。")
    else:
        st.error("条件が厳しすぎて候補が作れませんでした。必要時間や希望休、最小時間を調整してもう一度お試しください。")
