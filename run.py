"""
stock_zen 交互式使用脚本
"""
from sqlalchemy import text
from data_manager import DataManager
from chan_logic import process_containing, find_bi, plot_kline


def main():
    dm = DataManager("stock_zen.db")

    print("=== stock_zen - 缠论股票分析工具 ===")

    while True:
        print("\n请选择操作：")
        print("1. 下载股票数据")
        print("2. 查看已下载的股票")
        print("3. 缠论分析 + 画图")
        print("0. 退出")
        choice = input("请输入编号: ").strip()

        if choice == "0":
            break

        elif choice == "1":
            code = input("请输入股票代码（如 000001）: ").strip().zfill(6)
            name = input("请输入股票名称（如 平安银行）: ").strip()
            years = input("下载几年数据（默认 2）: ").strip()
            years = int(years) if years.isdigit() else 2
            df = dm.download_daily_data(code, name, years)
            if df is not None:
                dm.save_daily_data(df)
                print(f"{name}({code}) 已下载 {len(df)} 条日线数据")
            else:
                print("下载失败，请检查股票代码")

        elif choice == "2":
            with dm.engine.connect() as conn:
                result = conn.execute(text(
                    "SELECT stock_code, stock_name, COUNT(*), MIN(date), MAX(date) "
                    "FROM stock_daily GROUP BY stock_code"
                ))
                rows = result.fetchall()
            if rows:
                print(f"\n{'代码':<10} {'名称':<12} {'条数':<8} {'开始':<14} {'结束':<14}")
                print("-" * 60)
                for r in rows:
                    print(f"{r[0]:<10} {r[1]:<12} {r[2]:<8} {r[3]:<14} {r[4]:<14}")
            else:
                print("数据库为空，请先下载数据")

        elif choice == "3":
            code = input("请输入股票代码（如 000001）: ").strip().zfill(6)
            df = dm.load_daily_data(code)
            if df.empty:
                print("数据库中无此股票数据，请先下载")
                continue
            print(f"加载 {len(df)} 条数据，正在处理...")
            processed = process_containing(df)
            bi_points, bi_list = find_bi(processed)
            print(f"原始 {len(df)} 根 → 处理后 {len(processed)} 根")
            print(f"识别出 {len(bi_list)} 条笔")
            for b in bi_list[:5]:
                print(f"  {b['direction']}: {b['start_date']} → {b['end_date']}")
            if len(bi_list) > 5:
                print(f"  ... 共 {len(bi_list)} 条")
            fig = plot_kline(
                original_df=df, processed_df=processed,
                stock_name=code, bi_points=bi_points,
            )
            fig.show()

        else:
            print("无效输入，请重新选择")


if __name__ == "__main__":
    main()
