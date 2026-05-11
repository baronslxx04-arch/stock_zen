"""
数据管理模块
- 获取 A 股股票列表
- 下载日线数据并存储到 SQLite
- 支持增量更新
"""

import io
import json
import re
import pandas as pd
import akshare as ak
from sqlalchemy import create_engine, text
from datetime import datetime, timedelta
from curl_cffi import requests as curl_requests
import logging

logger = logging.getLogger(__name__)


class DataManager:
    def __init__(self, db_path="stock_zen.db"):
        self.db_path = db_path
        self.engine = create_engine(f"sqlite:///{db_path}")
        self._init_db()

    def _init_db(self):
        """初始化数据库表结构"""
        with self.engine.connect() as conn:
            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS stock_daily (
                    stock_code TEXT NOT NULL,
                    stock_name TEXT,
                    date TEXT NOT NULL,
                    open REAL,
                    high REAL,
                    low REAL,
                    close REAL,
                    volume REAL,
                    amount REAL,
                    PRIMARY KEY (stock_code, date)
                )
            """))
            conn.commit()

    def get_stock_list(self):
        """获取 A 股所有股票代码列表"""
        df = ak.stock_zh_a_spot_em()
        df = df[["代码", "名称"]].rename(columns={"代码": "stock_code", "名称": "stock_name"})
        df["stock_code"] = df["stock_code"].astype(str).str.zfill(6)
        return df

    def download_daily_data(self, stock_code, stock_name="", years=2):
        """
        下载指定股票近 N 年的日线数据（前复权）。
        使用 curl_cffi 绕过东方财富服务端的 TLS 兼容性问题。
        """
        end_date = datetime.now()
        start_date = end_date - timedelta(days=years * 365)
        start_str = start_date.strftime("%Y%m%d")
        end_str = end_date.strftime("%Y%m%d")

        try:
            # 东方财富日线 API
            url = (
                "https://push2his.eastmoney.com/api/qt/stock/kline/get"
                "?fields1=f1,f2,f3,f4,f5,f6"
                "&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f116"
                "&ut=7eea3edcaed734bea9cbfc24409ed989"
                "&klt=101&fqt=1"
                f"&secid=0.{stock_code}"
                f"&beg={start_str}&end={end_str}"
            )
            resp = curl_requests.get(url, timeout=15)
            data = resp.json()

            if data.get("rc") != 0 or not data.get("data"):
                logger.warning(f"{stock_code} 无数据返回")
                return None

            raw = data["data"]
            klines = raw.get("klines", [])
            if not klines:
                return None

            rows = []
            for line in klines:
                parts = line.split(",")
                if len(parts) < 7:
                    continue
                # 格式: date,open,close,high,low,volume,amount,...
                rows.append({
                    "stock_code": stock_code,
                    "stock_name": stock_name,
                    "date": parts[0],
                    "open": float(parts[1]),
                    "close": float(parts[2]),
                    "high": float(parts[3]),
                    "low": float(parts[4]),
                    "volume": float(parts[5]),
                    "amount": float(parts[6]),
                })

            return pd.DataFrame(rows)
        except Exception as e:
            logger.error(f"下载 {stock_code} 失败: {e}")
            return None

    def save_daily_data(self, df):
        """保存日线数据到数据库（增量更新，按主键去重）"""
        if df is None or df.empty:
            return
        with self.engine.connect() as conn:
            for _, row in df.iterrows():
                conn.execute(
                    text("""
                        INSERT OR REPLACE INTO stock_daily
                        (stock_code, stock_name, date, open, high, low, close, volume, amount)
                        VALUES (:stock_code, :stock_name, :date, :open, :high, :low, :close, :volume, :amount)
                    """),
                    row.to_dict(),
                )
            conn.commit()

    def load_daily_data(self, stock_code):
        """从数据库加载指定股票的日线数据（按日期升序）"""
        query = """
            SELECT date, open, high, low, close, volume, amount
            FROM stock_daily
            WHERE stock_code = :stock_code
            ORDER BY date ASC
        """
        return pd.read_sql(query, self.engine, params={"stock_code": stock_code})

    def update_stock_data(self, stock_code, stock_name="", years=2):
        """一键完成单只股票的数据下载与增量更新"""
        df = self.download_daily_data(stock_code, stock_name, years)
        self.save_daily_data(df)
        return df
