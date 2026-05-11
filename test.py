from data_manager import DataManager
from chan_logic import process_containing, find_bi, find_support_resistance, plot_kline

# 1. 初始化数据库
dm = DataManager("stock_zen.db")

# 2. 下载平安银行近2年数据
print("正在下载 000001（平安银行）数据...")
dm.update_stock_data("000001", "平安银行")
print("下载完成")

# 3. 从数据库加载
df = dm.load_daily_data("000001")
print(f"共加载 {len(df)} 条日线数据")

# 4. 缠论包含处理 + 笔
processed = process_containing(df)
print(f"\n包含处理前: {len(df)} 根 K 线")
print(f"包含处理后: {len(processed)} 根 K 线")

bi_points, bi_list = find_bi(processed)
print(f"识别出 {len(bi_list)} 条笔")

# 5. 支撑位 / 压力位
supports, resistances = find_support_resistance(df, processed, bi_list, top_n=5)
print(f"\n支撑位（共 {len(supports)} 个）:")
for s in supports:
    print(f"  {s['price']:.2f}  (触及 {s['count']} 次)")
print(f"压力位（共 {len(resistances)} 个）:")
for r in resistances:
    print(f"  {r['price']:.2f}  (触及 {r['count']} 次)")

# 6. 画图（带支撑压力和笔）
sr_levels = {"supports": supports, "resistances": resistances}
fig = plot_kline(
    original_df=df, processed_df=processed, stock_name="平安银行",
    bi_points=bi_points, sr_levels=sr_levels,
)
fig.show()
