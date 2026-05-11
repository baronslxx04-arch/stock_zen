"""
缠论核心逻辑模块
- K 线包含处理算法
- 可视化工具（plotly 交互式 K 线图）
"""

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots


def _get_direction(stack, default="up"):
    """
    从已处理的 K 线栈中判断当前趋势方向。

    规则：比较栈中最后两根 K 线（它们之间不应存在包含关系）
    - 高点走高 且 低点走高 → 向上趋势
    - 高点走低 且 低点走低 → 向下趋势
    """
    if len(stack) < 2:
        return default

    a, b = stack[-2], stack[-1]
    high_up = b["high"] > a["high"]
    low_up = b["low"] > a["low"]
    high_down = b["high"] < a["high"]
    low_down = b["low"] < a["low"]

    if high_up and low_up:
        return "up"
    if high_down and low_down:
        return "down"

    return default


def process_containing(df):
    """
    缠论 K 线包含处理。

    输入：包含 Open, High, Low, Close 列的 DataFrame
    输出：包含处理后的 DataFrame，保留原始时间戳，更新 High 和 Low

    处理规则：
    - 从前往后逐根处理
    - 相邻 K 线存在包含关系时，根据当前趋势方向合并
    - 向上趋势：取两 K 线中高点的最高和低点的最高
    - 向下趋势：取两 K 线中高点的最低和低点的最低
    - 合并后的 K 线可能与更早的 K 线再次形成包含关系，需递归处理
    """
    if len(df) < 2:
        return df.copy()

    bars = df.to_dict("records")
    stack = [dict(bars[0])]

    for i in range(1, len(bars)):
        curr = dict(bars[i])

        while True:
            if not stack:
                stack.append(curr)
                break

            prev = stack[-1]

            # 判断是否包含：一根 K 线的高 >= 另一根的高 且 低 <= 另一根的低
            prev_in_curr = curr["high"] >= prev["high"] and curr["low"] <= prev["low"]
            curr_in_prev = prev["high"] >= curr["high"] and prev["low"] <= curr["low"]

            if not (prev_in_curr or curr_in_prev):
                # 无包含关系，直接入栈
                stack.append(curr)
                break

            # 存在包含关系，判断当前趋势方向
            direction = _get_direction(stack)

            if direction == "up":
                curr["high"] = max(prev["high"], curr["high"])
                curr["low"] = max(prev["low"], curr["low"])
            else:
                curr["high"] = min(prev["high"], curr["high"])
                curr["low"] = min(prev["low"], curr["low"])

            # 开盘价取较早 K 线的值，收盘价取较新的值
            curr["open"] = prev["open"]

            # 弹出上一根已合并的 K 线，继续检查合并后的 K 线是否与更早的包含
            stack.pop()
            # 继续 while 循环，检查 curr 与新的 stack[-1]

    return pd.DataFrame(stack)


def find_fractals(processed_df):
    """
    在包含处理后的 K 线上识别顶分型和底分型。

    顶分型：连续3根K线，中间那根高点最高
    底分型：连续3根K线，中间那根低点最低

    返回 (tops, bottoms)，每个元素为索引位置
    """
    highs = processed_df["high"].values
    lows = processed_df["low"].values
    n = len(highs)

    tops = []
    bottoms = []

    for i in range(1, n - 1):
        if highs[i] > highs[i - 1] and highs[i] > highs[i + 1]:
            tops.append(i)
        if lows[i] < lows[i - 1] and lows[i] < lows[i + 1]:
            bottoms.append(i)

    return tops, bottoms


def find_bi(processed_df, min_k_lines=5):
    """
    从包含处理后的 K 线中识别笔。

    规则：
    1. 先找出所有顶分型和底分型
    2. 从第一个分型开始，寻找下一个相反方向的分型
    3. 两个分型之间至少有 min_k_lines 根 K 线（处理后的）
    4. 遇到同向分型时，保留更极端的（顶取更高、底取更低）

    返回 (bi_points, bi_list)
    - bi_points: 绘图用点列表 [{"x": 日期, "y": 价格, "type": "top"/"bottom"}, ...]
    - bi_list: 每笔详细数据
    """
    if len(processed_df) < min_k_lines:
        return [], []

    tops, bottoms = find_fractals(processed_df)
    dates = processed_df["date"].values if "date" in processed_df.columns else processed_df.index
    highs = processed_df["high"].values
    lows = processed_df["low"].values

    # 合并所有分型，按位置排序
    fractals = []
    for t in tops:
        fractals.append({"idx": t, "type": "top", "price": highs[t]})
    for b in bottoms:
        fractals.append({"idx": b, "type": "bottom", "price": lows[b]})
    fractals.sort(key=lambda x: x["idx"])

    if len(fractals) < 2:
        return [], []

    min_gap = min_k_lines - 1  # 5根K线需要间隔4

    bi_list = []
    start = fractals[0]
    i = 1

    while i < len(fractals):
        curr = fractals[i]

        if curr["type"] == start["type"]:
            # 同向分型，保留更极端的
            if (curr["type"] == "top" and curr["price"] > start["price"]) or \
               (curr["type"] == "bottom" and curr["price"] < start["price"]):
                start = curr
            i += 1
        else:
            # 相反方向
            if curr["idx"] - start["idx"] >= min_gap:
                bi_list.append({
                    "start_idx": start["idx"],
                    "end_idx": curr["idx"],
                    "start_date": dates[start["idx"]],
                    "end_date": dates[curr["idx"]],
                    "start_price": start["price"],
                    "end_price": curr["price"],
                    "direction": "up" if curr["type"] == "top" else "down",
                })
                start = curr
                i += 1
            else:
                # K线数量不够，跳过当前分型
                i += 1

    # 构造绘图点
    if not bi_list:
        return [], []

    bi_points = []
    for bi in bi_list:
        # 只添加终点，起点由前一笔的终点共享
        bi_points.append({
            "x": bi["end_date"],
            "y": bi["end_price"],
            "type": "top" if bi["direction"] == "up" else "bottom",
        })

    # 补上第一笔的起点
    first = bi_list[0]
    bi_points.insert(0, {
        "x": first["start_date"],
        "y": first["start_price"],
        "type": "bottom" if first["direction"] == "up" else "top",
    })

    return bi_points, bi_list


def find_support_resistance(df, processed=None, bi_list=None, top_n=5, cluster_pct=2.0):
    """
    查找支撑位和压力位。

    策略：
    1. 从笔的端点、K 线显著高低点、成交密集区收集关键价位
    2. 将差距在 cluster_pct% 以内的价位聚类合并
    3. 按触及次数排序，取 top_n 个支撑和压力

    参数：
        df: 原始 K 线数据
        processed: 包含处理后的 K 线
        bi_list: 笔列表（来自 find_bi）
        top_n: 输出的支撑/压力各多少个
        cluster_pct: 聚类百分比阈值

    返回：
        supports: [{"price": float, "strength": int}, ...]
        resistances: [{"price": float, "strength": int}, ...]
    """
    if processed is None:
        processed = process_containing(df)

    # ---- 收集关键价位 ----
    key_prices = []

    # 1. 笔的端点
    if bi_list is None:
        _, bi_list = find_bi(processed)
    if bi_list:
        for b in bi_list:
            key_prices.append({"price": b["start_price"], "source": "bi"})
            key_prices.append({"price": b["end_price"], "source": "bi"})

    # 2. 处理后 K 线的高低点（每隔 3 根采样避免过密）
    step = max(1, len(processed) // 100)
    for i in range(0, len(processed), step):
        key_prices.append({"price": processed.iloc[i]["high"], "source": "high"})
        key_prices.append({"price": processed.iloc[i]["low"], "source": "low"})

    # ---- 聚类 ----
    prices = sorted(set(p["price"] for p in key_prices))

    def _cluster(prices, pct):
        """将相近价格聚类：任意两价差在 pct% 以内则合并"""
        if not prices:
            return []
        clusters = []
        used = set()

        for i, p in enumerate(prices):
            if i in used:
                continue
            group = [p]
            used.add(i)
            for j in range(i + 1, len(prices)):
                if j in used:
                    continue
                if abs(prices[j] - p) / p * 100 <= pct:
                    group.append(prices[j])
                    used.add(j)
            avg = sum(group) / len(group)
            clusters.append({"price": round(avg, 2), "count": len(group)})

        return clusters

    clusters = _cluster(prices, cluster_pct)
    clusters.sort(key=lambda x: x["count"], reverse=True)

    # ---- 当前价 ----
    current_price = df.iloc[-1]["close"]

    # ---- 分类为支撑和压力 ----
    supports = []
    resistances = []

    for c in clusters:
        if c["price"] < current_price:
            supports.append(c)
        elif c["price"] > current_price:
            resistances.append(c)

    supports.sort(key=lambda x: x["count"], reverse=True)
    resistances.sort(key=lambda x: x["count"], reverse=True)

    return supports[:top_n], resistances[:top_n]


def _compute_ma(df, windows=(5, 10, 20, 60)):
    """计算多周期均线，返回 {名称: 序列} 字典"""
    return {f"MA{w}": df["close"].rolling(window=w).mean() for w in windows}


def _compute_macd(df):
    """计算 MACD 指标，返回 DIF, DEA, MACD 柱"""
    ema12 = df["close"].ewm(span=12).mean()
    ema26 = df["close"].ewm(span=26).mean()
    dif = ema12 - ema26
    dea = dif.ewm(span=9).mean()
    macd = 2 * (dif - dea)
    return dif, dea, macd


def plot_kline(
    original_df=None,
    processed_df=None,
    stock_name="",
    bi_points=None,
    zhongshu_zones=None,
    sr_levels=None,
):
    """
    绘制专业风格交互式 K 线图（类似同花顺）。

    三面板：K 线(+均线) → 成交量 → MACD

    参数：
        original_df: 原始 K 线数据（包含 open, high, low, close, date, volume）
        processed_df: 包含处理后的 K 线数据，为 None 时自动处理
        stock_name: 股票名称，用于标题
        bi_points: 笔的端点列表，每项为 {"x": ..., "y": ...}
        zhongshu_zones: 中枢区域列表，每项为 {"x0": ..., "x1": ..., "y0": ..., "y1": ...}
    """
    kdf = processed_df if processed_df is not None else original_df

    if kdf is None:
        raise ValueError("必须提供原始或处理后的 K 线数据")

    # 以下计算使用原始数据（均线、MACD 需要完整数据）
    ref_df = original_df if original_df is not None else kdf

    mas = _compute_ma(ref_df)
    dif, dea, macd = _compute_macd(ref_df)
    volume_df = ref_df

    title = f"{stock_name}  —  缠论分析" if stock_name else "缠论分析"

    fig = make_subplots(
        rows=3,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.04,
        row_heights=[0.55, 0.20, 0.25],
    )

    # ===== 主图：K 线 + 均线 =====
    fig.add_trace(
        go.Candlestick(
            x=kdf["date"] if "date" in kdf.columns else kdf.index,
            open=kdf["open"],
            high=kdf["high"],
            low=kdf["low"],
            close=kdf["close"],
            name="K 线",
            increasing_line_color="#ef5350",
            decreasing_line_color="#26a69a",
            showlegend=False,
        ),
        row=1,
        col=1,
    )

    ma_style = {
        "MA5": ("#FFD700", 1.2),
        "MA10": ("#F08080", 1.0),
        "MA20": ("#00BFFF", 1.0),
        "MA60": ("#DDA0DD", 1.0),
    }
    for name, (color, width) in ma_style.items():
        if name in mas and mas[name].notna().any():
            fig.add_trace(
                go.Scatter(
                    x=ref_df["date"] if "date" in ref_df.columns else ref_df.index,
                    y=mas[name],
                    mode="lines",
                    name=name,
                    line=dict(color=color, width=width),
                ),
                row=1,
                col=1,
            )

    # ===== 成交量 =====
    vol_colors = [
        "#ef5350" if volume_df.iloc[i]["close"] >= volume_df.iloc[i]["open"]
        else "#26a69a"
        for i in range(len(volume_df))
    ]
    fig.add_trace(
        go.Bar(
            x=volume_df["date"] if "date" in volume_df.columns else volume_df.index,
            y=volume_df["volume"],
            name="成交量",
            marker_color=vol_colors,
            showlegend=False,
        ),
        row=2,
        col=1,
    )

    # ===== MACD =====
    macd_colors = ["#ef5350" if v >= 0 else "#26a69a" for v in macd]
    fig.add_trace(
        go.Bar(
            x=ref_df["date"] if "date" in ref_df.columns else ref_df.index,
            y=macd,
            name="MACD",
            marker_color=macd_colors,
            showlegend=False,
        ),
        row=3,
        col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=ref_df["date"] if "date" in ref_df.columns else ref_df.index,
            y=dif,
            mode="lines",
            name="DIF",
            line=dict(color="#FFD700", width=1.5),
        ),
        row=3,
        col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=ref_df["date"] if "date" in ref_df.columns else ref_df.index,
            y=dea,
            mode="lines",
            name="DEA",
            line=dict(color="#FF69B4", width=1.5),
        ),
        row=3,
        col=1,
    )

    # ===== 笔 =====
    if bi_points:
        xs = [p["x"] for p in bi_points]
        ys = [p["y"] for p in bi_points]
        types = [p.get("type", "") for p in bi_points]

        # 笔连线
        fig.add_trace(
            go.Scatter(
                x=xs,
                y=ys,
                mode="lines+markers",
                name="笔",
                line=dict(color="#FF9800", width=2),
                marker=dict(
                    size=10,
                    color="#FF9800",
                    symbol=[
                        "triangle-up" if t == "bottom" else "triangle-down"
                        for t in types
                    ],
                    line=dict(color="white", width=1),
                ),
            ),
            row=1,
            col=1,
        )

        # 笔编号标注（每隔一根标注）
        for i in range(len(bi_points) - 1):
            mid_x = bi_points[i]["x"]
            mid_y = (bi_points[i]["y"] + bi_points[i + 1]["y"]) / 2
            fig.add_annotation(
                x=mid_x,
                y=mid_y,
                text=str(i + 1),
                showarrow=False,
                font=dict(size=9, color="#FF9800"),
                bgcolor="rgba(0,0,0,0.5)",
                borderpad=2,
            )

    # ===== 中枢（预留接口） =====
    if zhongshu_zones:
        for zone in zhongshu_zones:
            fig.add_shape(
                type="rect",
                x0=zone["x0"],
                x1=zone["x1"],
                y0=zone["y0"],
                y1=zone["y1"],
                line=dict(color="rgba(156, 39, 176, 0.6)", width=2),
                fillcolor="rgba(156, 39, 176, 0.15)",
                layer="below",
                row=1,
                col=1,
            )

    # ===== 支撑位 / 压力位 =====
    if sr_levels:
        x_start = ref_df.iloc[0]["date"] if "date" in ref_df.columns else ref_df.index[0]
        x_end = ref_df.iloc[-1]["date"] if "date" in ref_df.columns else ref_df.index[-1]

        # 压力位（红色虚线）
        for item in sr_levels.get("resistances", []):
            width = min(1 + item.get("strength", 1) * 0.3, 3)
            fig.add_shape(
                type="line", x0=x_start, x1=x_end,
                y0=item["price"], y1=item["price"],
                line=dict(color="rgba(255, 80, 80, 0.7)", width=width, dash="dash"),
                row=1, col=1,
            )
            fig.add_annotation(
                x=x_end, y=item["price"],
                text=f"<b>{item['price']:.2f}</b>",
                showarrow=False, xanchor="left",
                font=dict(size=10, color="rgba(255, 80, 80, 0.9)"),
                bgcolor="rgba(0,0,0,0.4)", borderpad=2,
                row=1, col=1,
            )

        # 支撑位（绿色虚线）
        for item in sr_levels.get("supports", []):
            width = min(1 + item.get("strength", 1) * 0.3, 3)
            fig.add_shape(
                type="line", x0=x_start, x1=x_end,
                y0=item["price"], y1=item["price"],
                line=dict(color="rgba(80, 255, 80, 0.7)", width=width, dash="dash"),
                row=1, col=1,
            )
            fig.add_annotation(
                x=x_end, y=item["price"],
                text=f"<b>{item['price']:.2f}</b>",
                showarrow=False, xanchor="left",
                font=dict(size=10, color="rgba(80, 255, 80, 0.9)"),
                bgcolor="rgba(0,0,0,0.4)", borderpad=2,
                row=1, col=1,
            )

    # ===== 布局 =====
    fig.update_layout(
        title=dict(
            text=title,
            x=0.5,
            xanchor="center",
            font=dict(size=18, color="#e0e0e0"),
        ),
        template="plotly_dark",
        height=950,
        hovermode="x unified",
        margin=dict(l=50, r=50, t=60, b=30),
        legend=dict(
            orientation="h",
            y=1.0,
            x=0.5,
            xanchor="center",
            bgcolor="rgba(0,0,0,0.3)",
            font=dict(size=11, color="#ccc"),
        ),
        paper_bgcolor="#1a1a2e",
        plot_bgcolor="#16213e",
    )

    # 网格和坐标轴
    grid_style = dict(showgrid=True, gridcolor="#2a2a4a", gridwidth=0.5)
    for i in range(1, 4):
        fig.update_xaxes(**grid_style, row=i, col=1)
        fig.update_yaxes(**grid_style, row=i, col=1)

    fig.update_xaxes(rangeslider={"visible": False})
    fig.update_yaxes(row=1, col=1, title_text="价格")
    fig.update_yaxes(row=2, col=1, title_text="成交量")
    fig.update_yaxes(row=3, col=1, title_text="MACD")

    # 信息标注
    info_lines = []
    if original_df is not None:
        info_lines.append(f"原始 {len(original_df)} 根 → 处理后 {len(kdf)} 根")
    if bi_points:
        info_lines.append(f"笔: {len(bi_points) - 1} 条")
    if sr_levels:
        n_sup = len(sr_levels.get("supports", []))
        n_res = len(sr_levels.get("resistances", []))
        if n_sup or n_res:
            info_lines.append(f"支撑 {n_sup} / 压力 {n_res}")
    if info_lines:
        fig.add_annotation(
            x=0.01,
            y=0.99,
            xref="paper",
            yref="paper",
            text="<br>".join(info_lines),
            showarrow=False,
            font=dict(size=11, color="#aaa"),
            bgcolor="rgba(0,0,0,0.5)",
            bordercolor="#444",
            borderwidth=1,
            align="left",
        )

    return fig
