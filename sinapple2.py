import yfinance as yf
import FinanceDataReader as fdr
import pandas as pd
import numpy as np
from datetime import datetime
from scipy import stats  # ← skewness, kurtosis, VaR 계산에 필요

# -----------------------------------------------
# 상수
# -----------------------------------------------
RISK_FREE_RATE = 0.035  # 연 3.5% (CD 91일물 근사치)
CASH_TICKERS   = {"CASH_KRW", "CASH_USD"}
KR_BM_TICKER   = "069500"   # KODEX 200 (KOSPI200 대리)
US_BM_TICKER   = "^GSPC"    # S&P 500

# 현금 티커 별칭 → 정식 티커 변환 테이블
CASH_ALIAS_MAP = {
    # 원화 현금
    "원화":     "CASH_KRW",
    "원":       "CASH_KRW",
    "krw":      "CASH_KRW",
    "₩":        "CASH_KRW",
    "cash_krw": "CASH_KRW",
    "cash krw": "CASH_KRW",
    # 달러 현금
    "달러":     "CASH_USD",
    "usd":      "CASH_USD",
    "$":        "CASH_USD",
    "dollar":   "CASH_USD",
    "cash_usd": "CASH_USD",
    "cash usd": "CASH_USD",
    "cash":     "CASH_USD",   # 그냥 "cash" 입력 시 달러로 처리
}


def normalize_ticker(ticker: str) -> str:
    """사용자 입력 티커를 정식 티커로 변환한다."""
    normalized = ticker.strip().lower()
    if normalized in CASH_ALIAS_MAP:
        return CASH_ALIAS_MAP[normalized]
    return ticker.strip().upper()


# -----------------------------------------------
# 환율 수집
# -----------------------------------------------
def fetch_usd_krw(start: str, end: str) -> pd.Series:
    """원/달러 환율 (KRW per 1 USD)"""
    try:
        df = yf.download("KRW=X", start=start, end=end, progress=False, auto_adjust=True)
        return df['Close'].squeeze().dropna()
    except:
        return pd.Series(dtype=float)


# -----------------------------------------------
# 티커 → 가격 데이터 수집 (달러 기준)
# -----------------------------------------------
def fetch_price(ticker: str, start: str, end: str) -> pd.Series:
    t = ticker.upper()

    # 원화현금: 수익률 0%, 달러 환산 고정
    if t == "CASH_KRW":
        try:
            usd_krw = fetch_usd_krw(start, end)
            if usd_krw.empty:
                return pd.Series(dtype=float)
            base = 1.0 / usd_krw.iloc[0]
            return pd.Series(base, index=usd_krw.index)
        except Exception as e:
            print(f"CASH_KRW 오류: {e}")
            return pd.Series(dtype=float)

    # 달러현금: 수익률 0%, 가격 1.0 고정
    if t == "CASH_USD":
        try:
            usd_krw = fetch_usd_krw(start, end)
            if usd_krw.empty:
                return pd.Series(dtype=float)
            return pd.Series(1.0, index=usd_krw.index)
        except Exception as e:
            print(f"CASH_USD 오류: {e}")
            return pd.Series(dtype=float)

    # 한국 주식/ETF: 숫자 6자리 → FDR + KRW→USD 환산
    if ticker.isdigit() and len(ticker) == 6:
        try:
            df = fdr.DataReader(ticker, start, end)
            if df.empty:
                return pd.Series(dtype=float)
            usd_krw = fetch_usd_krw(start, end)
            close = df['Close'].reindex(usd_krw.index).ffill()
            return (close / usd_krw).dropna()
        except Exception as e:
            print(f"FDR 오류 ({ticker}): {e}")
            return pd.Series(dtype=float)

    # 미국 주식/ETF: yfinance
    try:
        df = yf.download(ticker, start=start, end=end, progress=False, auto_adjust=True)
        if df.empty:
            return pd.Series(dtype=float)
        return df['Close'].squeeze().dropna()
    except Exception as e:
        print(f"yfinance 오류 ({ticker}): {e}")
        return pd.Series(dtype=float)


# -----------------------------------------------
# 혼합 벤치마크 수익률 계산
# -----------------------------------------------
def get_benchmark_returns(holdings: list, start: str, end: str, ref_index: pd.Index):
    """
    종목 비중 기반으로 KOSPI200 + S&P500 혼합 벤치마크 계산
    현금은 제외하고 주식 비중만으로 한국/미국 비율 산출

    반환: (혼합 수익률 Series, 레이블 문자열)
    """
    kr_weight = sum(h['weight'] for h in holdings
                    if h['ticker'].isdigit() and h['ticker'].upper() not in CASH_TICKERS)
    us_weight = sum(h['weight'] for h in holdings
                    if not h['ticker'].isdigit() and h['ticker'].upper() not in CASH_TICKERS)
    total = kr_weight + us_weight

    if total == 0:
        # 현금만 있는 경우
        bm = fetch_price(US_BM_TICKER, start, end)
        ret = bm.pct_change().dropna().reindex(ref_index).ffill().fillna(0)
        return ret, "S&P500"

    kr_ratio = kr_weight / total
    us_ratio = us_weight / total

    # 한국 벤치마크
    kr_ret = pd.Series(0.0, index=ref_index)
    if kr_ratio > 0:
        kr_bm = fetch_price(KR_BM_TICKER, start, end)
        if not kr_bm.empty:
            kr_ret = kr_bm.pct_change().dropna().reindex(ref_index).ffill().fillna(0)

    # 미국 벤치마크
    us_ret = pd.Series(0.0, index=ref_index)
    if us_ratio > 0:
        us_bm = fetch_price(US_BM_TICKER, start, end)
        if not us_bm.empty:
            us_ret = us_bm.pct_change().dropna().reindex(ref_index).ffill().fillna(0)

    mixed = kr_ret * kr_ratio + us_ret * us_ratio

    # 레이블
    if kr_ratio >= 0.99:
        label = "KOSPI200 100%"
    elif us_ratio >= 0.99:
        label = "S&P500 100%"
    else:
        label = f"KOSPI200 {kr_ratio*100:.0f}% + S&P500 {us_ratio*100:.0f}%"

    return mixed, label


# -----------------------------------------------
# ★ 신규: 포트폴리오 자산별 개별 분석 함수
# -----------------------------------------------
# 종목 이름 조회 헬퍼 (yfinance / FDR)
def _get_ticker_name(ticker: str) -> str:
    """티커 → 종목명. 실패하면 티커 그대로 반환."""
    t = ticker.upper()
    if t == "CASH_KRW":
        return "원화 현금"
    if t == "CASH_USD":
        return "달러 현금"

    # 한국 종목 (6자리 숫자) → FDR 종목 목록에서 조회
    if ticker.isdigit() and len(ticker) == 6:
        try:
            listing = fdr.StockListing('KRX')
            row = listing[listing['Code'] == ticker]
            if not row.empty:
                return str(row.iloc[0].get('Name', ticker))
        except:
            pass
        return ticker

    # 미국 종목 → yfinance
    try:
        info = yf.Ticker(ticker).info
        return info.get('longName') or info.get('shortName') or ticker
    except:
        return ticker


def compute_portfolio_assets(
    holdings:   list,
    price_dict: dict,
    start_date: str,
    end_date:   str,
    rf_annual:  float = RISK_FREE_RATE,
) -> list:
    """
    포트폴리오에 담긴 각 종목의 개별 성과 지표를 계산한다.

    반환: list of dict (사진의 표 한 행 = 종목 하나)
    [
      {
        "ticker":        "VTI",
        "name":          "Vanguard Total Stock Market ETF",
        "weight":        40.0,          # 비중 (%)
        "cagr":          "10.95%",
        "stdev":         "15.97%",      # 연환산 표준편차
        "best_year":     "33.45%",      # 연도별 수익률 최대
        "worst_year":    "-36.98%",     # 연도별 수익률 최소
        "max_drawdown":  "-50.84%",
        "sharpe":        0.64,
        "sortino":       0.95,
      },
      ...
    ]
    """
    results = []

    for h in holdings:
        ticker = h['ticker']
        weight = round(h['weight'] * 100, 2)   # 비중은 이미 정규화된 소수

        # 가격 데이터가 없으면 스킵
        if ticker not in price_dict:
            results.append({
                "ticker":       ticker,
                "name":         _get_ticker_name(ticker),
                "weight":       weight,
                "cagr":         "N/A",
                "stdev":        "N/A",
                "best_year":    "N/A",
                "worst_year":   "N/A",
                "max_drawdown": "N/A",
                "sharpe":       "N/A",
                "sortino":      "N/A",
            })
            continue

        # ── 일별 수익률 ────────────────────────────────────
        price_s = price_dict[ticker].dropna()
        daily_ret = price_s.pct_change().dropna()

        if len(daily_ret) < 5:
            results.append({
                "ticker":       ticker,
                "name":         _get_ticker_name(ticker),
                "weight":       weight,
                "cagr":         "N/A",
                "stdev":        "N/A",
                "best_year":    "N/A",
                "worst_year":   "N/A",
                "max_drawdown": "N/A",
                "sharpe":       "N/A",
                "sortino":      "N/A",
            })
            continue

        n_days  = len(daily_ret)
        n_years = n_days / 252

        # ── CAGR ──────────────────────────────────────────
        cumulative  = (1 + daily_ret).cumprod()
        total_ret   = float(cumulative.iloc[-1]) - 1
        cagr        = (1 + total_ret) ** (1 / n_years) - 1 if n_years > 0 else 0.0

        # ── 연환산 표준편차 (Stdev) ────────────────────────
        stdev_annual = float(daily_ret.std()) * np.sqrt(252)

        # ── Best Year / Worst Year (연도별 수익률) ─────────
        yearly_ret = daily_ret.resample('YE').apply(lambda x: (1 + x).prod() - 1)
        best_year  = float(yearly_ret.max()) if not yearly_ret.empty else 0.0
        worst_year = float(yearly_ret.min()) if not yearly_ret.empty else 0.0

        # ── Max Drawdown ──────────────────────────────────
        rolling_max = cumulative.cummax()
        drawdown    = (cumulative - rolling_max) / rolling_max
        mdd         = float(drawdown.min())

        # ── Sharpe Ratio (연환산) ─────────────────────────
        rf_daily   = (1 + rf_annual) ** (1 / 252) - 1
        excess_ret = daily_ret - rf_daily
        sharpe     = float(excess_ret.mean() / excess_ret.std() * np.sqrt(252)) \
                     if excess_ret.std() > 0 else 0.0

        # ── Sortino Ratio (연환산) ────────────────────────
        downside_arr = daily_ret[daily_ret < 0].values
        downside_dev = float(np.sqrt(np.mean(downside_arr ** 2)) * np.sqrt(252)) \
                       if len(downside_arr) > 0 else 0.0
        sortino = float((cagr - rf_annual) / downside_dev) if downside_dev > 0 else 0.0

        # ── 종목명 조회 ───────────────────────────────────
        name = _get_ticker_name(ticker)

        results.append({
            "ticker":       ticker,
            "name":         name,
            "weight":       weight,
            "cagr":         f"{round(cagr * 100, 2)}%",
            "stdev":        f"{round(stdev_annual * 100, 2)}%",
            "best_year":    f"{round(best_year * 100, 2)}%",
            "worst_year":   f"{round(worst_year * 100, 2)}%",
            "max_drawdown": f"{round(mdd * 100, 2)}%",
            "sharpe":       round(sharpe, 2),
            "sortino":      round(sortino, 2),
        })

    return results


# -----------------------------------------------
# ★ 신규: 위험·수익 지표 일괄 계산 함수
# -----------------------------------------------
def compute_risk_return_metrics(
    port_daily: pd.Series,   # 포트폴리오 일별 수익률
    bm_daily:   pd.Series,   # 벤치마크 일별 수익률
    rf_annual:  float = RISK_FREE_RATE,
) -> dict:
    """
    포트폴리오와 벤치마크 각각에 대해 31개 위험·수익 지표를 계산한다.

    반환 형태:
    {
        "portfolio": { "Arithmetic Mean (monthly)": ..., ... },
        "benchmark":  { "Arithmetic Mean (monthly)": ..., ... },
    }

    ■ 지표 목록
    1  Arithmetic Mean (monthly)           - 월별 단순 평균 수익률
    2  Arithmetic Mean (annualized)        - 월별 단순 평균 × 12
    3  Geometric Mean (monthly)            - 월별 기하 평균 수익률
    4  Geometric Mean (annualized)         - 월별 기하 평균 연환산 (CAGR)
    5  Standard Deviation (monthly)        - 월별 수익률 표준편차
    6  Standard Deviation (annualized)     - 월별 표준편차 × √12
    7  Downside Deviation (monthly)        - 하방 편차 (월별, MAR=0)
    8  Maximum Drawdown                    - 최대낙폭
    9  Benchmark Correlation               - 벤치마크와의 상관계수
    10 Beta (*)                            - 시장 민감도
    11 Alpha (annualized)                  - 젠센 알파 (연환산)
    12 R²                                  - 설명력
    13 Sharpe Ratio                        - 위험 대비 초과수익
    14 Sortino Ratio                       - 하방위험 대비 초과수익
    15 Treynor Ratio (%)                   - 베타 대비 초과수익 (%)
    16 Calmar Ratio                        - CAGR / |MDD|
    17 Modigliani–Modigliani Measure (M²)  - 위험 조정 수익률 (%)
    18 Active Return                       - 초과수익 (연환산)
    19 Tracking Error                      - 초과수익 표준편차 (연환산)
    20 Information Ratio                   - 액티브리턴 / 트래킹에러
    21 Skewness                            - 왜도 (월별)
    22 Excess Kurtosis                     - 초과 첨도 (월별)
    23 Historical VaR (5%)                 - 역사적 VaR (월별)
    24 Analytical VaR (5%)                 - 분석적 VaR (정규분포, 월별)
    25 Conditional VaR (5%)               - CVaR / ES (월별)
    26 Upside Capture Ratio (%)            - 벤치마크 상승 시 포트 수익 비율
    27 Downside Capture Ratio (%)          - 벤치마크 하락 시 포트 수익 비율
    28 Safe Withdrawal Rate                - 연 4% 룰 기반 안전 인출률 (연환산 수익 - 1 SD)
    29 Perpetual Withdrawal Rate           - 원금 유지하며 인출 가능한 비율 (기하평균 - 1 SD)
    30 Positive Periods                    - 양수 수익 월 수 / 전체 월 수
    31 Gain/Loss Ratio                     - 평균 이익 / 평균 손실 절댓값
    """

    # ----- 월별 수익률로 리샘플 -----
    def to_monthly(daily: pd.Series) -> pd.Series:
        return daily.resample('ME').apply(lambda x: (1 + x).prod() - 1)

    port_m = to_monthly(port_daily)
    bm_m   = to_monthly(bm_daily)

    # 공통 인덱스 정렬
    common = port_m.index.intersection(bm_m.index)
    port_m = port_m.loc[common]
    bm_m   = bm_m.loc[common]

    n_months = len(port_m)
    rf_monthly = (1 + rf_annual) ** (1 / 12) - 1  # 무위험 월수익률

    def _metrics(ret_m: pd.Series, is_portfolio: bool) -> dict:
        """단일 시리즈(포트 or 벤치마크)에 대한 지표 계산"""
        arr = ret_m.values.astype(float)
        n   = len(arr)

        # ── 1. 수익률 ──────────────────────────────────────────
        arith_monthly = float(np.mean(arr))
        arith_annual  = arith_monthly * 12

        geo_monthly   = float((1 + ret_m).prod() ** (1 / n) - 1) if n > 0 else 0.0
        geo_annual    = float((1 + geo_monthly) ** 12 - 1)

        # ── 2. 변동성 ──────────────────────────────────────────
        std_monthly   = float(np.std(arr, ddof=1))
        std_annual    = std_monthly * np.sqrt(12)

        # 하방편차 (MAR=0, 월별)
        downside_arr  = arr[arr < 0]
        downside_dev  = float(np.sqrt(np.mean(downside_arr ** 2))) if len(downside_arr) > 0 else 0.0

        # ── 3. MDD ────────────────────────────────────────────
        cum = (1 + ret_m).cumprod()
        rolling_max = cum.cummax()
        dd = (cum - rolling_max) / rolling_max
        mdd = float(dd.min())

        # ── 4. 베타, 상관, R² ─────────────────────────────────
        bm_arr = bm_m.values.astype(float)
        if np.std(bm_arr, ddof=1) > 0 and np.std(arr, ddof=1) > 0:
            corr     = float(np.corrcoef(arr, bm_arr)[0, 1])
            beta_val = float(np.cov(arr, bm_arr, ddof=1)[0, 1] / np.var(bm_arr, ddof=1))
            r2       = corr ** 2
        else:
            corr     = 0.0
            beta_val = 1.0 if not is_portfolio else 0.0
            r2       = 1.0 if not is_portfolio else 0.0

        # 벤치마크 자체는 상관=1, beta=1, r2=1, active/TE/IR=N/A
        if not is_portfolio:
            corr     = 1.0
            beta_val = 1.0
            r2       = 1.0

        # ── 5. 알파 ───────────────────────────────────────────
        bm_geo_annual = float((1 + bm_m).prod() ** (12 / n_months) - 1) if n_months > 0 else 0.0
        alpha_annual  = geo_annual - (rf_annual + beta_val * (bm_geo_annual - rf_annual))

        # ── 6. Sharpe ─────────────────────────────────────────
        excess_monthly = arr - rf_monthly
        sharpe = float(np.mean(excess_monthly) / np.std(excess_monthly, ddof=1) * np.sqrt(12)) \
                 if np.std(excess_monthly, ddof=1) > 0 else 0.0

        # ── 7. Sortino ────────────────────────────────────────
        sortino = float((geo_annual - rf_annual) / (downside_dev * np.sqrt(12))) \
                  if downside_dev > 0 else 0.0

        # ── 8. Treynor (%) ───────────────────────────────────
        treynor = float((geo_annual - rf_annual) / beta_val * 100) if beta_val != 0 else 0.0

        # ── 9. Calmar ─────────────────────────────────────────
        calmar = float(geo_annual / abs(mdd)) if mdd != 0 else 0.0

        # ── 10. M² (Modigliani–Modigliani) ───────────────────
        # M² = Sharpe × σ_benchmark_annual + rf_annual
        bm_std_annual = float(np.std(bm_arr, ddof=1)) * np.sqrt(12)
        m2 = float(sharpe * bm_std_annual + rf_annual) * 100  # %로 표시

        # ── 11. Active Return / Tracking Error / IR ───────────
        if is_portfolio:
            active_monthly = arr - bm_arr
            active_annual  = float((1 + pd.Series(active_monthly)).prod() ** (12 / n) - 1) \
                             if n > 0 else 0.0
            te_annual      = float(np.std(active_monthly, ddof=1)) * np.sqrt(12)
            ir             = float(active_annual / te_annual) if te_annual > 0 else 0.0
        else:
            active_annual = None
            te_annual     = None
            ir            = None

        # ── 12. 왜도 / 첨도 ───────────────────────────────────
        skew     = float(stats.skew(arr))
        ex_kurt  = float(stats.kurtosis(arr))  # Fisher=True → excess kurtosis

        # ── 13. VaR / CVaR (월별, 5%) ─────────────────────────
        VAR_LEVEL = 0.05

        # Historical VaR
        h_var = float(-np.percentile(arr, VAR_LEVEL * 100))

        # Analytical VaR (정규분포 가정)
        z = stats.norm.ppf(VAR_LEVEL)          # ≈ -1.645
        a_var = float(-(arith_monthly + z * std_monthly))

        # Conditional VaR (Expected Shortfall)
        cutoff = np.percentile(arr, VAR_LEVEL * 100)
        tail   = arr[arr <= cutoff]
        c_var  = float(-np.mean(tail)) if len(tail) > 0 else 0.0

        # ── 14. Capture Ratios ────────────────────────────────
        if is_portfolio:
            up_mask   = bm_arr > 0
            down_mask = bm_arr < 0

            if up_mask.sum() > 0:
                port_up = float((1 + pd.Series(arr[up_mask])).prod() ** (12 / up_mask.sum()) - 1)
                bm_up   = float((1 + pd.Series(bm_arr[up_mask])).prod() ** (12 / up_mask.sum()) - 1)
                up_cap  = float(port_up / bm_up * 100) if bm_up != 0 else 0.0
            else:
                up_cap = 0.0

            if down_mask.sum() > 0:
                port_dn = float((1 + pd.Series(arr[down_mask])).prod() ** (12 / down_mask.sum()) - 1)
                bm_dn   = float((1 + pd.Series(bm_arr[down_mask])).prod() ** (12 / down_mask.sum()) - 1)
                dn_cap  = float(port_dn / bm_dn * 100) if bm_dn != 0 else 0.0
            else:
                dn_cap = 0.0
        else:
            up_cap = 100.0
            dn_cap = 100.0

        # ── 15. Safe / Perpetual Withdrawal Rate ──────────────
        # Safe WR: 연환산 수익률 - 1표준편차 (연환산) → 인출 후에도 기대 양수
        safe_wr       = float(arith_annual - std_annual)
        perpetual_wr  = float(geo_annual - std_annual)

        # ── 16. Positive Periods ──────────────────────────────
        pos_count = int(np.sum(arr > 0))
        total_cnt = int(n)
        pos_ratio = pos_count / total_cnt if total_cnt > 0 else 0.0

        # ── 17. Gain/Loss Ratio ───────────────────────────────
        gains  = arr[arr > 0]
        losses = arr[arr < 0]
        if len(gains) > 0 and len(losses) > 0:
            gl_ratio = float(np.mean(gains) / abs(np.mean(losses)))
        else:
            gl_ratio = 0.0

        # ── 포맷 헬퍼 ─────────────────────────────────────────
        def pct(v, decimals=2):
            return f"{round(v * 100, decimals)}%" if v is not None else "N/A"
        def num(v, decimals=2):
            return round(float(v), decimals) if v is not None else "N/A"

        return {
            "Arithmetic Mean (monthly)":          pct(arith_monthly),
            "Arithmetic Mean (annualized)":        pct(arith_annual),
            "Geometric Mean (monthly)":            pct(geo_monthly),
            "Geometric Mean (annualized)":         pct(geo_annual),
            "Standard Deviation (monthly)":        pct(std_monthly),
            "Standard Deviation (annualized)":     pct(std_annual),
            "Downside Deviation (monthly)":        pct(downside_dev),
            "Maximum Drawdown":                    pct(mdd),
            "Benchmark Correlation":               num(corr),
            "Beta (*)":                            num(beta_val, 3),
            "Alpha (annualized)":                  pct(alpha_annual),
            "R²":                                  pct(r2),
            "Sharpe Ratio":                        num(sharpe, 3),
            "Sortino Ratio":                       num(sortino, 3),
            "Treynor Ratio (%)":                   num(treynor, 2),
            "Calmar Ratio":                        num(calmar, 3),
            "Modigliani–Modigliani Measure":       f"{round(m2, 2)}%",
            "Active Return":                       pct(active_annual) if active_annual is not None else "N/A",
            "Tracking Error":                      pct(te_annual) if te_annual is not None else "N/A",
            "Information Ratio":                   num(ir, 3) if ir is not None else "N/A",
            "Skewness":                            num(skew, 3),
            "Excess Kurtosis":                     num(ex_kurt, 3),
            "Historical Value-at-Risk (5%)":       pct(h_var),
            "Analytical Value-at-Risk (5%)":       pct(a_var),
            "Conditional Value-at-Risk (5%)":      pct(c_var),
            "Upside Capture Ratio (%)":            f"{round(up_cap, 2)}%",
            "Downside Capture Ratio (%)":          f"{round(dn_cap, 2)}%",
            "Safe Withdrawal Rate":                pct(safe_wr),
            "Perpetual Withdrawal Rate":           pct(perpetual_wr),
            "Positive Periods":                    f"{pos_count} out of {total_cnt} ({round(pos_ratio*100,2)}%)",
            "Gain/Loss Ratio":                     num(gl_ratio, 3),
        }

    return {
        "portfolio": _metrics(port_m, is_portfolio=True),
        "benchmark": _metrics(bm_m,  is_portfolio=False),
    }


# -----------------------------------------------
# ★ 신규: 포트폴리오 자산별 기간 수익률 계산
# -----------------------------------------------
def compute_portfolio_asset_performance(
    holdings:  list,
    end_date:  str,
) -> dict:
    """
    각 종목에 대해 Total Return(3M, YTD, 1Y) 및
    Annualized Return(3Y, 5Y, 10Y)을 계산한다.

    반환 형태:
    {
        "as_of": "2026-05-30",          # 기준일 (직전 영업일)
        "rows": [
            {
                "ticker":    "VTI",
                "name":      "Vanguard Total Stock Market ETF",
                "total_return": {
                    "3m":  "10.32%",
                    "ytd": "11.47%",
                    "1y":  "30.04%",
                },
                "annualized_return": {
                    "3y":  "23.25%",
                    "5y":  "12.88%",
                    "10y": "15.11%",
                },
            },
            ...
        ]
    }
    """
    # ── 기준일 설정 ───────────────────────────────────
    # end_date 이전 마지막 달의 말일 기준 (trailing returns)
    ref_dt  = pd.Timestamp(end_date)
    # 직전 월말로 맞춤 (ex. 2026-06-12 → 2026-05-31)
    as_of   = (ref_dt - pd.offsets.MonthBegin(1)).normalize()
    # 혹시 오늘 이후면 당월 말일로
    if as_of >= ref_dt:
        as_of = ref_dt - pd.Timedelta(days=1)

    as_of_str = str(as_of.date())

    # ── 각 기간의 시작일 계산 ─────────────────────────
    def _start(months: int = 0, years: int = 0) -> str:
        if years:
            return str((as_of - pd.DateOffset(years=years)).date())
        return str((as_of - pd.DateOffset(months=months)).date())

    ytd_start = str(pd.Timestamp(as_of.year, 1, 1).date())

    starts = {
        "3m":  _start(months=3),
        "ytd": ytd_start,
        "1y":  _start(years=1),
        "3y":  _start(years=3),
        "5y":  _start(years=5),
        "10y": _start(years=10),
    }

    # ── 가장 긴 기간(10Y)부터 가격 데이터 한 번에 수집 ─
    fetch_start = starts["10y"]

    rows = []
    for h in holdings:
        ticker = h['ticker']
        t      = ticker.upper()

        # 현금은 수익률 0%로 처리
        if t in CASH_TICKERS:
            def _zero(): return "0.00%"
            rows.append({
                "ticker": ticker,
                "name":   "원화 현금" if t == "CASH_KRW" else "달러 현금",
                "total_return":      {"3m": _zero(), "ytd": _zero(), "1y": _zero()},
                "annualized_return": {"3y": _zero(), "5y": _zero(), "10y": _zero()},
            })
            continue

        # 가격 데이터 수집
        price_s = fetch_price(ticker, fetch_start, end_date)
        if price_s.empty:
            na = "N/A"
            rows.append({
                "ticker": ticker,
                "name":   _get_ticker_name(ticker),
                "total_return":      {"3m": na, "ytd": na, "1y": na},
                "annualized_return": {"3y": na, "5y": na, "10y": na},
            })
            continue

        # ── 기간별 수익률 계산 헬퍼 ───────────────────
        def _period_return(start_str: str, annualize: bool = False) -> str:
            """start_str ~ as_of 구간 수익률. annualize=True 면 연환산."""
            try:
                seg = price_s.loc[start_str: as_of_str]
                if len(seg) < 2:
                    return "N/A"
                ret = float(seg.iloc[-1]) / float(seg.iloc[0]) - 1
                if annualize:
                    n_years = len(seg) / 252
                    if n_years <= 0:
                        return "N/A"
                    ret = (1 + ret) ** (1 / n_years) - 1
                return f"{round(ret * 100, 2)}%"
            except Exception:
                return "N/A"

        name = _get_ticker_name(ticker)

        rows.append({
            "ticker": ticker,
            "name":   name,
            "total_return": {
                "3m":  _period_return(starts["3m"]),
                "ytd": _period_return(starts["ytd"]),
                "1y":  _period_return(starts["1y"]),
            },
            "annualized_return": {
                "3y":  _period_return(starts["3y"],  annualize=True),
                "5y":  _period_return(starts["5y"],  annualize=True),
                "10y": _period_return(starts["10y"], annualize=True),
            },
        })

    return {
        "as_of": as_of_str,
        "rows":  rows,
    }


# -----------------------------------------------
# ★ 신규: 포트폴리오 위험도 분해 (Risk Decomposition)
# -----------------------------------------------
def compute_risk_decomposition(
    holdings:   list,
    price_dict: dict,
    port_aligned: pd.Series,
) -> list:
    """
    각 종목이 포트폴리오 전체 변동성(위험)에 얼마나 기여하는지 계산한다.

    계산 원리:
      - 각 종목의 일별 수익률로 공분산 행렬(Σ) 구성
      - 포트 분산 = w^T · Σ · w
      - 종목 i 의 위험 기여 = w_i × (Σw)_i  (Marginal Risk × Weight)
      - 비중(%) = 종목 위험 기여 / 포트 분산 × 100

    반환:
    [
      {"ticker": "VTI",  "name": "Vanguard Total Stock Market ETF", "risk_contribution": 32.72},
      {"ticker": "TLT",  "name": "iShares 20+ Year Treasury Bond ETF", "risk_contribution": 48.30},
      ...
    ]
    risk_contribution 의 합계는 100% 가 됨.
    """

    # ── 1. 유효한 종목만 추려 일별 수익률 DataFrame 구성 ─
    valid_tickers = []
    valid_weights = []

    for h in holdings:
        ticker = h['ticker']
        t = ticker.upper()
        # 현금은 분산 기여 없으므로 제외
        if t in CASH_TICKERS:
            continue
        if ticker not in price_dict:
            continue
        daily_ret = price_dict[ticker].pct_change().dropna()
        if len(daily_ret) < 5:
            continue
        valid_tickers.append(ticker)
        valid_weights.append(h['weight'])

    if not valid_tickers:
        return []

    # 공통 날짜로 정렬한 일별 수익률 DataFrame
    ret_df = pd.DataFrame({
        t: price_dict[t].pct_change().dropna()
        for t in valid_tickers
    }).dropna()

    if ret_df.empty or len(ret_df) < 5:
        return []

    # ── 2. 비중 벡터 정규화 (현금 제외 비중만으로 재정규화) ─
    w = np.array(valid_weights, dtype=float)
    w_sum = w.sum()
    if w_sum == 0:
        return []
    w = w / w_sum   # 현금 제외 기준으로 재정규화

    # ── 3. 공분산 행렬 & 위험 기여 계산 ─────────────────
    cov_matrix = ret_df.cov().values * 252   # 연환산 공분산

    # 포트폴리오 분산 = w^T Σ w
    port_variance = float(w @ cov_matrix @ w)
    if port_variance <= 0:
        return []

    # 각 종목의 Marginal Contribution to Risk (MCR) = Σw
    sigma_w = cov_matrix @ w   # shape: (n,)

    # 종목 i 의 위험 기여 = w_i × (Σw)_i
    risk_contrib = w * sigma_w   # shape: (n,)

    # 비중(%) = 기여 / 포트 분산 × 100
    risk_pct = risk_contrib / port_variance * 100

    # ── 4. 결과 조합 ──────────────────────────────────────
    results = []
    for i, ticker in enumerate(valid_tickers):
        results.append({
            "ticker":            ticker,
            "name":              _get_ticker_name(ticker),
            "risk_contribution": round(float(risk_pct[i]), 2),
        })

    # 위험 기여 내림차순 정렬
    results.sort(key=lambda x: x["risk_contribution"], reverse=True)

    return results


# -----------------------------------------------
# ★ 신규: 월별 상관관계 행렬 계산
# -----------------------------------------------
def compute_monthly_correlations(
    holdings:     list,
    price_dict:   dict,
    port_aligned: pd.Series,
    bm_returns:   pd.Series,
    bm_label:     str,
) -> dict:
    """
    포트폴리오 내 개별 종목 + 포트폴리오 전체 + 벤치마크 간의
    월별 수익률 상관계수 행렬을 계산한다.

    반환 형태:
    {
        "labels": [
            {"ticker": "VTI",        "name": "Vanguard Total Stock Market ETF"},
            {"ticker": "TLT",        "name": "iShares 20+ Year Treasury Bond ETF"},
            ...
            {"ticker": "Portfolio",  "name": "My Portfolio"},
            {"ticker": "Benchmark",  "name": "S&P500 100%"},
        ],
        "matrix": [
            [1.00, -0.09, ...],   # VTI 행
            [-0.09, 1.00, ...],   # TLT 행
            ...
        ]
    }

    matrix[i][j] 는 labels[i] 와 labels[j] 간의 상관계수.
    색 표현은 프론트에서: 1 → 파란색, -1 → 빨간색.
    """

    # ── 1. 각 종목의 월별 수익률 수집 ────────────────────
    monthly_series = {}   # ticker → 월별 수익률 Series

    for h in holdings:
        ticker = h['ticker']
        if ticker not in price_dict:
            continue
        daily_ret = price_dict[ticker].pct_change().dropna()
        if len(daily_ret) < 5:
            continue
        monthly_series[ticker] = daily_ret.resample('ME').apply(
            lambda x: (1 + x).prod() - 1
        )

    # ── 2. 포트폴리오 전체 월별 수익률 ───────────────────
    port_monthly = port_aligned.resample('ME').apply(
        lambda x: (1 + x).prod() - 1
    )
    monthly_series['Portfolio'] = port_monthly

    # ── 3. 벤치마크 월별 수익률 ───────────────────────────
    bm_monthly = bm_returns.resample('ME').apply(
        lambda x: (1 + x).prod() - 1
    )
    monthly_series['Benchmark'] = bm_monthly

    # ── 4. 공통 인덱스로 정렬 후 DataFrame 구성 ──────────
    keys = list(monthly_series.keys())
    df   = pd.DataFrame(monthly_series).dropna()

    if df.empty or len(df) < 3:
        return {"labels": [], "matrix": []}

    # ── 5. 상관행렬 계산 ──────────────────────────────────
    corr_df = df.corr()

    # ── 6. labels 구성 ────────────────────────────────────
    labels = []
    ticker_name_map = {h['ticker']: h.get('name', h['ticker']) for h in holdings}

    for key in corr_df.columns:
        if key == 'Portfolio':
            labels.append({"ticker": "Portfolio", "name": "My Portfolio"})
        elif key == 'Benchmark':
            labels.append({"ticker": "Benchmark", "name": bm_label})
        else:
            labels.append({
                "ticker": key,
                "name":   _get_ticker_name(key),
            })

    # ── 7. 행렬을 리스트로 변환 (소수점 2자리) ────────────
    matrix = []
    for row_key in corr_df.index:
        row = []
        for col_key in corr_df.columns:
            val = corr_df.loc[row_key, col_key]
            row.append(round(float(val), 2) if not np.isnan(val) else None)
        matrix.append(row)

    return {
        "labels": labels,
        "matrix": matrix,
    }


# -----------------------------------------------
# 백테스트 핵심 계산
# -----------------------------------------------
def run_backtest(holdings: list, start_date: str, end_date: str) -> dict:
    # ── 티커 정규화 (원화/달러/krw/usd 등 별칭 → 정식 티커 자동 변환) ──
    for h in holdings:
        h['ticker'] = normalize_ticker(h['ticker'])

    # 비중 정규화
    total_w = sum(h['weight'] for h in holdings)
    if total_w == 0:
        return {"error": "비중을 입력해주세요."}
    for h in holdings:
        h['weight'] = h['weight'] / total_w

    # 가격 데이터 수집
    price_dict = {}
    for h in holdings:
        s = fetch_price(h['ticker'], start_date, end_date)
        if not s.empty:
            price_dict[h['ticker']] = s

    if not price_dict:
        return {"error": "가격 데이터를 가져올 수 없어요."}

    # 공통 날짜 정렬
    prices_df = pd.DataFrame(price_dict).ffill().dropna()
    if prices_df.empty or len(prices_df) < 5:
        return {"error": "데이터가 부족해요. 기간을 늘려보세요."}

    returns_df = prices_df.pct_change().dropna()

    # 포트폴리오 일별 수익률
    port_returns = pd.Series(0.0, index=returns_df.index)
    for h in holdings:
        if h['ticker'] in returns_df.columns:
            port_returns += returns_df[h['ticker']] * h['weight']

    # 혼합 벤치마크 수익률
    bm_returns, bm_label = get_benchmark_returns(holdings, start_date, end_date, port_returns.index)
    bm_returns = bm_returns.reindex(port_returns.index).ffill().fillna(0)
    port_aligned = port_returns.reindex(bm_returns.index).dropna()
    bm_returns = bm_returns.reindex(port_aligned.index)

    # -----------------------------------------------
    # 지표 계산
    # -----------------------------------------------
    n_days  = len(port_aligned)
    n_years = n_days / 252

    cumulative    = (1 + port_aligned).cumprod()
    bm_cumulative = (1 + bm_returns).cumprod()

    total_return = float(cumulative.iloc[-1]) - 1
    cagr = (1 + total_return) ** (1 / n_years) - 1 if n_years > 0 else 0

    volatility = float(port_aligned.std()) * np.sqrt(252)
    sharpe     = (cagr - RISK_FREE_RATE) / volatility if volatility > 0 else 0

    rolling_max = cumulative.cummax()
    drawdown    = (cumulative - rolling_max) / rolling_max
    mdd         = float(drawdown.min())

    bm_rolling_max = bm_cumulative.cummax()
    bm_drawdown    = (bm_cumulative - bm_rolling_max) / bm_rolling_max

    cov_matrix = np.cov(port_aligned.values, bm_returns.values)
    beta  = cov_matrix[0, 1] / cov_matrix[1, 1] if cov_matrix[1, 1] != 0 else 0
    bm_cagr = float(bm_cumulative.iloc[-1]) ** (1 / n_years) - 1 if n_years > 0 else 0
    alpha = cagr - (RISK_FREE_RATE + beta * (bm_cagr - RISK_FREE_RATE))

    # 월별 수익률
    monthly = port_aligned.resample('ME').apply(lambda x: (1 + x).prod() - 1)
    monthly_dict = {str(d.date()): round(float(v) * 100, 2) for d, v in monthly.items()}

    # 연도별 수익률
    yearly    = port_aligned.resample('YE').apply(lambda x: (1 + x).prod() - 1)
    yearly_bm = bm_returns.resample('YE').apply(lambda x: (1 + x).prod() - 1)
    yearly_dict = []
    for d in yearly.index:
        p_val = yearly.get(d, 0)
        b_val = yearly_bm.get(d, 0) if d in yearly_bm.index else 0
        yearly_dict.append({
            "year": d.year,
            "portfolio":  round(float(p_val) * 100, 2),
            "benchmark":  round(float(b_val) * 100, 2),
        })

    # 차트용 (월별 리샘플)
    cum_monthly    = cumulative.resample('ME').last()
    bm_cum_monthly = bm_cumulative.reindex(cum_monthly.index, method='ffill')
    dd_monthly     = drawdown.resample('ME').last()
    bm_dd_monthly  = bm_drawdown.resample('ME').last().reindex(cum_monthly.index, method='ffill')

    dates         = [str(d.date()) for d in cum_monthly.index]
    port_cum_vals = [round((float(v) - 1) * 100, 2) for v in cum_monthly.values]
    bm_cum_vals   = [round((float(v) - 1) * 100, 2) for v in bm_cum_monthly.values]
    dd_vals       = [round(float(v) * 100, 2) for v in dd_monthly.values]
    bm_dd_vals    = [round(float(v) * 100, 2) for v in bm_dd_monthly.values]

    # -----------------------------------------------
    # 롤링 액티브 리턴 & 트래킹 에러 (36개월)
    # -----------------------------------------------
    ROLLING_MONTHS = 36

    port_monthly_ret = port_aligned.resample('ME').apply(lambda x: (1 + x).prod() - 1)
    bm_monthly_ret   = bm_returns.resample('ME').apply(lambda x: (1 + x).prod() - 1)
    active_monthly   = port_monthly_ret - bm_monthly_ret

    rolling_active = active_monthly.rolling(window=ROLLING_MONTHS).apply(
        lambda x: (1 + x).prod() ** (12 / ROLLING_MONTHS) - 1, raw=True
    )
    rolling_te = active_monthly.rolling(window=ROLLING_MONTHS).std() * np.sqrt(12)

    rolling_df = pd.DataFrame({
        "active_return":  rolling_active,
        "tracking_error": rolling_te,
    }).dropna()

    rolling_active_ret = {
        "dates":          [str(d.date()) for d in rolling_df.index],
        "active_return":  [round(float(v) * 100, 2) for v in rolling_df["active_return"]],
        "tracking_error": [round(float(v) * 100, 2) for v in rolling_df["tracking_error"]],
        "window_months":  ROLLING_MONTHS,
    }

    # -----------------------------------------------
    # ★ 신규: 위험·수익 지표 테이블 계산
    # -----------------------------------------------
    risk_return_metrics = compute_risk_return_metrics(
        port_daily=port_aligned,
        bm_daily=bm_returns,
        rf_annual=RISK_FREE_RATE,
    )

    # -----------------------------------------------
    # ★ 신규: 포트폴리오 자산별 분석
    # -----------------------------------------------
    portfolio_assets = compute_portfolio_assets(
        holdings=holdings,
        price_dict=price_dict,
        start_date=start_date,
        end_date=end_date,
        rf_annual=RISK_FREE_RATE,
    )

    # -----------------------------------------------
    # ★ 신규: 포트폴리오 자산별 기간 수익률 (Total / Annualized)
    # -----------------------------------------------
    portfolio_asset_performance = compute_portfolio_asset_performance(
        holdings=holdings,
        end_date=end_date,
    )

    # -----------------------------------------------
    # ★ 신규: 월별 상관관계 행렬
    # -----------------------------------------------
    monthly_correlations = compute_monthly_correlations(
        holdings=holdings,
        price_dict=price_dict,
        port_aligned=port_aligned,
        bm_returns=bm_returns,
        bm_label=bm_label,
    )

    # -----------------------------------------------
    # ★ 신규: 포트폴리오 위험도 분해
    # -----------------------------------------------
    risk_decomposition = compute_risk_decomposition(
        holdings=holdings,
        price_dict=price_dict,
        port_aligned=port_aligned,
    )

    return {
        "summary": {
            "total_return": round(total_return * 100, 2),
            "cagr":         round(cagr * 100, 2),
            "volatility":   round(volatility * 100, 2),
            "sharpe":       round(sharpe, 3),
            "mdd":          round(mdd * 100, 2),
            "beta":         round(beta, 3),
            "alpha":        round(alpha * 100, 2),
            "benchmark":    bm_label,
            "n_years":      round(n_years, 1),
        },
        "chart": {
            "dates":              dates,
            "portfolio":          port_cum_vals,
            "benchmark":          bm_cum_vals,
            "drawdown":           dd_vals,
            "benchmark_drawdown": bm_dd_vals,
        },
        "yearly":                yearly_dict,
        "monthly":               monthly_dict,
        "rolling_active_return": rolling_active_ret,
        "risk_return_metrics":         risk_return_metrics,
        "portfolio_assets":            portfolio_assets,
        "portfolio_asset_performance": portfolio_asset_performance,
        "monthly_correlations":        monthly_correlations,
        "risk_decomposition":          risk_decomposition,           # ★ 신규 추가
    }
