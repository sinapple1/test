from flask import Flask, render_template_string, jsonify, request
import json
import os
from datetime import datetime
from sinapple2 import run_backtest

app = Flask(__name__)

ETF_LIST = {
    "TIME": {
        "label": "타임폴리오",
        "etfs": [
            "미국나스닥100액티브",
            "미국S&P500액티브",
            "글로벌휴머노이드로봇산업액티브",
            "글로벌바이오액티브",
            "글로벌AI인공지능액티브",
            "글로벌우주테크&방산액티브",
            "Korea플러스배당액티브",
            "코스피액티브",
            "코리아밸류업액티브",
            "코스닥액티브",
        ]
    },
    "KoAct": {
        "label": "삼성액티브",
        "etfs": [
            "글로벌양자컴퓨팅액티브",
            "글로벌AI&로봇액티브",
            "미국로봇피지컬AI액티브",
            "글로벌AI메모리반도체액티브",
            "미국나스닥성장기업액티브",
            "미국바이오헬스케어액티브",
            "글로벌친환경전력인프라액티브",
            "코스피액티브",
            "코리아밸류업액티브",
            "AI인프라액티브",
            "코스닥액티브",
        ]
    }
}

def load_data(company, etf, date_str):
    path = os.path.join("data", company, etf, f"data_{date_str}.json")
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def get_available_dates(company, etf):
    folder = os.path.join("data", company, etf)
    if not os.path.exists(folder):
        return []
    dates = []
    for f in os.listdir(folder):
        if f.startswith("data_") and f.endswith(".json"):
            dates.append(f.replace("data_", "").replace(".json", ""))
    return sorted(dates)

def get_data_for_date(company, etf, target_date):
    dates = get_available_dates(company, etf)
    if not dates:
        return None, None, None, None
    today_date = None
    for d in reversed(dates):
        if d <= target_date:
            today_date = d
            break
    if not today_date:
        return None, None, None, None
    today_data = load_data(company, etf, today_date)
    prev_date = None
    prev_data = None
    for d in reversed(dates):
        if d < today_date:
            prev_date = d
            prev_data = load_data(company, etf, prev_date)
            break
    return today_date, today_data, prev_date, prev_data

def compare(today_data, prev_data):
    changes, new_stocks, removed = [], [], []
    if not prev_data:
        return changes, new_stocks, removed
    for name, d in today_data.items():
        if name in prev_data:
            diff = round(d["비중(%)"] - prev_data[name]["비중(%)"], 2)
            if diff != 0:
                changes.append({"name": name, "prev": prev_data[name]["비중(%)"],
                                 "today": d["비중(%)"], "diff": diff, "value": d["평가금액(만원)"]})
        else:
            new_stocks.append({"name": name, "weight": d["비중(%)"], "value": d["평가금액(만원)"]})
    for name, d in prev_data.items():
        if name not in today_data:
            removed.append({"name": name, "weight": d["비중(%)"], "value": d["평가금액(만원)"]})
    return changes, new_stocks, removed

HTML = """<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>ETF 트래커</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
         background: #f0f2f5; color: #1a1a1a; min-height: 100vh; display: flex; flex-direction: column; }

  .header { background: white; border-bottom: 1px solid #e5e7eb; padding: 16px 20px;
            display: flex; align-items: center; gap: 12px; position: sticky; top: 0; z-index: 100; }
  .hamburger { background: none; border: none; cursor: pointer; padding: 6px 8px;
               border-radius: 6px; display: flex; flex-direction: column; gap: 5px;
               transition: background 0.15s; flex-shrink: 0; }
  .hamburger:hover { background: #f3f4f6; }
  .hamburger span { display: block; width: 20px; height: 2px; background: #374151;
                    border-radius: 2px; transition: all 0.25s; }
  .header-text h1 { font-size: 20px; font-weight: 700; }
  .header-text p  { font-size: 12px; color: #6b7280; }

  .layout { display: flex; flex: 1; min-height: 0; overflow: hidden; }

  .sidebar { width: 200px; min-width: 200px; background: white;
             border-right: 1px solid #e5e7eb; padding: 20px 12px;
             display: flex; flex-direction: column; gap: 4px;
             transition: width 0.25s ease, min-width 0.25s ease, padding 0.25s ease;
             overflow: hidden; }
  .sidebar.collapsed { width: 0; min-width: 0; padding: 20px 0; }
  .sidebar-item { display: flex; align-items: center; gap: 10px; padding: 10px 12px;
                  border-radius: 8px; cursor: pointer; font-size: 14px; font-weight: 500;
                  color: #6b7280; transition: all 0.15s; white-space: nowrap; }
  .sidebar-item:hover { background: #f3f4f6; color: #111; }
  .sidebar-item.active { background: #ede9fe; color: #6d28d9; }
  .sidebar-item .icon { font-size: 16px; flex-shrink: 0; }
  .sidebar-divider { height: 1px; background: #f3f4f6; margin: 8px 0; flex-shrink: 0; }

  .main { flex: 1; overflow-y: auto; padding: 24px; min-width: 0; }
  .page { display: none; }
  .page.active { display: block; }

  /* ETF 트래커 */
  .tabs { display: flex; gap: 8px; margin-bottom: 0; }
  .tab { padding: 9px 20px; border-radius: 8px 8px 0 0; font-size: 14px; font-weight: 500;
         cursor: pointer; border: 1px solid #e5e7eb; border-bottom: none;
         background: #f9fafb; color: #6b7280; transition: all 0.15s; }
  .tab.active { background: white; color: #111; }
  .content { background: white; border: 1px solid #e5e7eb;
             border-radius: 0 8px 8px 8px; padding: 20px; }
  .etf-grid { display: flex; flex-wrap: wrap; gap: 8px; }
  .etf-btn { padding: 8px 16px; border: 1px solid #e5e7eb; border-radius: 20px;
             background: white; font-size: 13px; cursor: pointer; color: #374151;
             transition: all 0.15s; }
  .etf-btn:hover { border-color: #6366f1; color: #6366f1; }
  .etf-btn.active { background: #6366f1; color: white; border-color: #6366f1; }
  .detail { margin-top: 20px; display: none; }
  .detail.show { display: block; }
  .detail-header { display: flex; align-items: center; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; }
  .detail-header h2 { font-size: 18px; font-weight: 700; }
  .date-nav { display: flex; align-items: center; gap: 8px; margin-left: auto; }
  .date-nav button { padding: 5px 12px; border: 1px solid #e5e7eb; border-radius: 6px;
                     background: white; cursor: pointer; font-size: 13px; color: #374151; transition: all 0.15s; }
  .date-nav button:hover:not(:disabled) { border-color: #6366f1; color: #6366f1; }
  .date-nav button:disabled { opacity: 0.35; cursor: not-allowed; }
  .date-nav .current-date { font-size: 13px; font-weight: 600; color: #111; min-width: 100px; text-align: center; }
  .section { background: white; border: 1px solid #e5e7eb; border-radius: 10px; padding: 16px 20px; margin-bottom: 16px; }
  .section h3 { font-size: 14px; font-weight: 600; margin-bottom: 12px; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th { background: #1f2937; color: white; padding: 9px 12px; text-align: left; font-weight: 500; font-size: 12px; }
  th:first-child { border-radius: 6px 0 0 0; } th:last-child { border-radius: 0 6px 0 0; }
  td { padding: 9px 12px; border-bottom: 1px solid #f3f4f6; color: #374151; }
  tr:last-child td { border-bottom: none; }
  tr:hover td { background: #f9fafb; }
  .up { color: #dc2626; font-weight: 500; } .down { color: #2563eb; font-weight: 500; }
  .new-tag { color: #16a34a; font-weight: 600; } .removed-tag { color: #dc2626; font-weight: 600; }
  .badge { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 11px; font-weight: 600; margin-left: 6px; }
  .badge-new { background: #dcfce7; color: #15803d; } .badge-removed { background: #fee2e2; color: #b91c1c; }
  .badge-change { background: #ede9fe; color: #6d28d9; }
  .summary-row { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; }
  .summary-card { background: #f9fafb; border: 1px solid #e5e7eb; border-radius: 8px; padding: 12px 16px; flex: 1; min-width: 120px; }
  .summary-card .label { font-size: 11px; color: #6b7280; margin-bottom: 4px; }
  .summary-card .value { font-size: 20px; font-weight: 700; }
  .loading { text-align: center; padding: 40px; color: #9ca3af; font-size: 14px; }
  .no-data { text-align: center; padding: 40px; color: #9ca3af; font-size: 14px; }
  .prev-date-label { font-size: 11px; color: #9ca3af; margin-top: 2px; }

  /* 백테스트 공통 */
  .port-card { background: white; border: 1px solid #e5e7eb; border-radius: 12px; padding: 24px; margin-bottom: 20px; }
  .port-card h2 { font-size: 16px; font-weight: 700; margin-bottom: 16px; color: #111; }
  .holdings-table { width: 100%; border-collapse: collapse; margin-bottom: 12px; }
  .holdings-table th { background: #f9fafb; color: #6b7280; padding: 8px 12px; font-size: 12px; font-weight: 600; text-align: left; border-bottom: 1px solid #e5e7eb; border-radius: 0; }
  .holdings-table td { padding: 8px 12px; border-bottom: 1px solid #f3f4f6; font-size: 13px; }
  .holdings-table input { width: 100%; border: none; background: transparent; font-size: 13px; outline: none; color: #111; }
  .holdings-table input:focus { background: #f0f9ff; border-radius: 4px; }
  .btn-add { padding: 7px 16px; border: 1px dashed #d1d5db; border-radius: 8px; background: white;
             font-size: 13px; color: #6b7280; cursor: pointer; width: 100%; margin-top: 8px; transition: all 0.15s; }
  .btn-add:hover { border-color: #6366f1; color: #6366f1; }
  .btn-del { padding: 4px 8px; border: none; background: #fee2e2; border-radius: 4px;
             color: #dc2626; cursor: pointer; font-size: 12px; }
  .btn-run { padding: 12px 32px; background: #6366f1; color: white; border: none;
             border-radius: 8px; font-size: 14px; font-weight: 600; cursor: pointer; transition: all 0.15s; }
  .btn-run:hover { background: #4f46e5; }
  .btn-run:disabled { background: #a5b4fc; cursor: not-allowed; }
  .date-row { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }
  .date-row label { font-size: 13px; color: #6b7280; font-weight: 500; }
  .date-row input[type=date] { padding: 7px 12px; border: 1px solid #e5e7eb; border-radius: 8px; font-size: 13px; }
  .weight-sum { font-size: 12px; margin-top: 6px; }
  .weight-sum.ok { color: #16a34a; } .weight-sum.bad { color: #dc2626; }
  .metrics-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: 12px; margin-bottom: 20px; }
  .metric-card { background: #f9fafb; border: 1px solid #e5e7eb; border-radius: 10px; padding: 14px 16px; }
  .metric-card .m-label { font-size: 11px; color: #6b7280; margin-bottom: 6px; }
  .metric-card .m-value { font-size: 22px; font-weight: 700; }
  .metric-card .m-desc  { font-size: 11px; color: #9ca3af; margin-top: 2px; }
  .pos { color: #16a34a; } .neg { color: #dc2626; }
  .chart-wrap { width: 100%; height: 300px; position: relative; }
  canvas { width: 100% !important; }

  /* ── 위험·수익 지표 테이블 ── */
  .rrm-table { width: 100%; border-collapse: collapse; font-size: 12px; }
  .rrm-table th { background: #1f2937; color: white; padding: 8px 12px; text-align: left; font-size: 12px; font-weight: 500; }
  .rrm-table td { padding: 7px 12px; border-bottom: 1px solid #f3f4f6; color: #374151; }
  .rrm-table tr:last-child td { border-bottom: none; }
  .rrm-table tr:hover td { background: #f9fafb; }
  .rrm-table td:first-child { color: #6b7280; font-size: 11px; }
  .rrm-table td.val-pos { color: #16a34a; font-weight: 600; }
  .rrm-table td.val-neg { color: #dc2626; font-weight: 600; }
  .rrm-na { color: #9ca3af !important; font-style: italic; }

  /* ── 자산별 분석 테이블 ── */
  .asset-table { width: 100%; border-collapse: collapse; font-size: 12px; overflow-x: auto; display: block; }
  .asset-table th { background: #1f2937; color: white; padding: 8px 10px; text-align: right; font-size: 11px; white-space: nowrap; }
  .asset-table th:first-child { text-align: left; }
  .asset-table td { padding: 8px 10px; border-bottom: 1px solid #f3f4f6; text-align: right; white-space: nowrap; }
  .asset-table td:first-child { text-align: left; color: #111; font-weight: 500; }
  .asset-table tr:hover td { background: #f9fafb; }

  /* ── 상관관계 히트맵 ── */
  .corr-wrap { overflow-x: auto; }
  .corr-table { border-collapse: collapse; font-size: 11px; }
  .corr-table th { padding: 6px 10px; background: #1f2937; color: white; font-weight: 500; text-align: center; white-space: nowrap; }
  .corr-table td { padding: 6px 10px; text-align: center; font-weight: 600; font-size: 12px; min-width: 60px; }
  .corr-table td.row-label { background: #f9fafb; color: #374151; font-weight: 500; text-align: left; font-size: 11px; }

  /* ── 위험도 분해 바 차트 ── */
  .risk-bar-wrap { display: flex; flex-direction: column; gap: 10px; }
  .risk-bar-item { display: flex; align-items: center; gap: 10px; }
  .risk-bar-label { font-size: 12px; color: #374151; width: 140px; flex-shrink: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .risk-bar-bg { flex: 1; background: #f3f4f6; border-radius: 4px; height: 20px; overflow: hidden; }
  .risk-bar-fill { height: 100%; border-radius: 4px; background: linear-gradient(90deg, #6366f1, #8b5cf6); transition: width 0.6s ease; }
  .risk-bar-pct { font-size: 12px; font-weight: 600; color: #6366f1; width: 50px; text-align: right; flex-shrink: 0; }
</style>
</head>
<body>

<div class="header">
  <button class="hamburger" onclick="toggleSidebar()" title="메뉴 열기/닫기">
    <span></span><span></span><span></span>
  </button>
  <div class="header-text">
    <h1>📈 ETF 트래커</h1>
    <p>타임폴리오 · 삼성액티브 ETF 구성종목 추적 + 포트폴리오 백테스트</p>
  </div>
</div>

<div class="layout">
  <nav class="sidebar" id="sidebar">
    <div class="sidebar-item active" onclick="switchPage('etf', this)">
      <span class="icon">📊</span> ETF 트래커
    </div>
    <div class="sidebar-divider"></div>
    <div class="sidebar-item" onclick="switchPage('backtest', this)">
      <span class="icon">🔬</span> 백테스트
    </div>
  </nav>

  <div class="main">

    <!-- ETF 트래커 페이지 -->
    <div id="page-etf" class="page active">
      <div class="tabs">
        {% for key, info in etf_list.items() %}
        <div class="tab {% if loop.first %}active{% endif %}" onclick="switchTab('{{ key }}', this)">
          {{ info.label }}
        </div>
        {% endfor %}
      </div>
      <div class="content">
        {% for key, info in etf_list.items() %}
        <div id="tab-{{ key }}" class="tab-panel" style="{{ 'display:none' if not loop.first else '' }}">
          <div class="etf-grid" style="margin-top:4px;">
            {% for etf in info.etfs %}
            <button class="etf-btn" onclick="loadETF('{{ key }}', '{{ etf }}', this)">{{ etf }}</button>
            {% endfor %}
          </div>
        </div>
        {% endfor %}
      </div>
      <div id="detail" class="detail">
        <div class="detail-header">
          <h2 id="detail-title"></h2>
          <div class="date-nav">
            <button id="btn-prev" onclick="moveDate(-1)">◀ 전날</button>
            <div>
              <div class="current-date" id="current-date-label">-</div>
              <div class="prev-date-label" id="prev-date-label"></div>
            </div>
            <button id="btn-next" onclick="moveDate(1)">다음날 ▶</button>
          </div>
        </div>
        <div id="detail-body"></div>
      </div>
    </div>

    <!-- 백테스트 페이지 -->
    <div id="page-backtest" class="page">
      <div class="port-card">
        <h2>🔬 포트폴리오 백테스트</h2>
        <div class="date-row" style="margin-bottom:20px;">
          <label>시작일</label>
          <input type="date" id="bt-start" value="2020-01-01">
          <label>종료일</label>
          <input type="date" id="bt-end">
          <button class="btn-run" onclick="runBacktest()" id="bt-btn">▶ 백테스트 실행</button>
        </div>
        <table class="holdings-table">
          <thead>
            <tr>
              <th>종목명 (참고용)</th>
              <th>티커</th>
              <th>비중 (%)</th>
              <th></th>
            </tr>
          </thead>
          <tbody id="holdings-body">
            <tr>
              <td><input placeholder="예) 삼성전자" /></td>
              <td><input placeholder="예) 005930" /></td>
              <td><input type="number" placeholder="30" min="0" max="100" oninput="updateWeightSum()" /></td>
              <td><button class="btn-del" onclick="delRow(this)">✕</button></td>
            </tr>
            <tr>
              <td><input placeholder="예) Apple" /></td>
              <td><input placeholder="예) AAPL" /></td>
              <td><input type="number" placeholder="30" min="0" max="100" oninput="updateWeightSum()" /></td>
              <td><button class="btn-del" onclick="delRow(this)">✕</button></td>
            </tr>
            <tr>
              <td><input placeholder="예) TIGER 나스닥100" /></td>
              <td><input placeholder="예) 133690" /></td>
              <td><input type="number" placeholder="40" min="0" max="100" oninput="updateWeightSum()" /></td>
              <td><button class="btn-del" onclick="delRow(this)">✕</button></td>
            </tr>
          </tbody>
        </table>
        <div class="weight-sum" id="weight-sum"></div>
        <button class="btn-add" onclick="addRow()">+ 종목 추가</button>
      </div>

      <div id="bt-result" style="display:none;">

        <!-- 핵심 지표 -->
        <div class="port-card">
          <h2>📊 핵심 지표</h2>
          <div class="metrics-grid" id="metrics-grid"></div>
          <div style="font-size:12px;color:#9ca3af;">※ 달러 기준 계산 · 무위험수익률 3.5% 가정 · 과거 성과가 미래를 보장하지 않습니다</div>
        </div>

        <!-- 누적 수익률 차트 -->
        <div class="port-card">
          <h2>📈 누적 수익률 (%)</h2>
          <div class="chart-wrap"><canvas id="cum-chart"></canvas></div>
        </div>

        <!-- 낙폭 차트 -->
        <div class="port-card">
          <h2>📉 낙폭 (Drawdown %)</h2>
          <div class="chart-wrap"><canvas id="dd-chart"></canvas></div>
        </div>

        <!-- 연도별 수익률 -->
        <div class="port-card">
          <h2>📅 연도별 수익률</h2>
          <table>
            <thead><tr><th>연도</th><th>포트폴리오</th><th>벤치마크</th><th>초과수익</th></tr></thead>
            <tbody id="yearly-tbody"></tbody>
          </table>
        </div>

        <!-- ★ 롤링 액티브 리턴 -->
        <div class="port-card">
          <h2>🔄 롤링 액티브 리턴 (36개월)</h2>
          <div style="font-size:11px;color:#9ca3af;margin-bottom:10px;">막대: 액티브 리턴(좌축) · 선: 트래킹 에러(우축)</div>
          <div class="chart-wrap" style="height:320px;"><canvas id="rolling-chart"></canvas></div>
        </div>

        <!-- ★ 위험·수익 지표 31개 테이블 -->
        <div class="port-card">
          <h2>⚖️ 위험·수익 지표 상세</h2>
          <div style="overflow-x:auto;">
            <table class="rrm-table">
              <thead>
                <tr>
                  <th style="width:40%">지표</th>
                  <th style="text-align:right">포트폴리오</th>
                  <th style="text-align:right">벤치마크</th>
                </tr>
              </thead>
              <tbody id="rrm-tbody"></tbody>
            </table>
          </div>
        </div>

        <!-- ★ 자산별 분석 -->
        <div class="port-card">
          <h2>🏦 자산별 분석</h2>
          <div style="overflow-x:auto;">
            <table class="asset-table">
              <thead>
                <tr>
                  <th>티커 / 이름</th>
                  <th>비중</th>
                  <th>CAGR</th>
                  <th>변동성</th>
                  <th>최고연도</th>
                  <th>최저연도</th>
                  <th>MDD</th>
                  <th>샤프</th>
                  <th>소르티노</th>
                </tr>
              </thead>
              <tbody id="assets-tbody"></tbody>
            </table>
          </div>
        </div>

        <!-- ★ 자산별 기간 수익률 -->
        <div class="port-card">
          <h2>📉 자산별 기간 수익률</h2>
          <div style="font-size:11px;color:#9ca3af;margin-bottom:10px;" id="perf-asof"></div>
          <div style="overflow-x:auto;">
            <table class="asset-table">
              <thead>
                <tr>
                  <th>티커 / 이름</th>
                  <th>3개월</th>
                  <th>YTD</th>
                  <th>1년</th>
                  <th>3년(연환산)</th>
                  <th>5년(연환산)</th>
                  <th>10년(연환산)</th>
                </tr>
              </thead>
              <tbody id="perf-tbody"></tbody>
            </table>
          </div>
        </div>

        <!-- ★ 월별 상관관계 행렬 -->
        <div class="port-card">
          <h2>🔗 월별 상관관계 행렬</h2>
          <div class="corr-wrap" id="corr-wrap"></div>
          <div style="font-size:11px;color:#9ca3af;margin-top:10px;">
            색상: <span style="background:#1d4ed8;color:white;padding:1px 6px;border-radius:3px;">1.0 강한 양의 상관</span>
            &nbsp;
            <span style="background:#f9fafb;color:#374151;padding:1px 6px;border-radius:3px;border:1px solid #e5e7eb;">0 무상관</span>
            &nbsp;
            <span style="background:#dc2626;color:white;padding:1px 6px;border-radius:3px;">-1.0 강한 음의 상관</span>
          </div>
        </div>

        <!-- ★ 위험도 분해 -->
        <div class="port-card">
          <h2>💥 위험도 분해 (Risk Decomposition)</h2>
          <div class="risk-bar-wrap" id="risk-bar-wrap"></div>
          <div style="font-size:11px;color:#9ca3af;margin-top:12px;">※ 현금 자산은 제외 · 합계 100%</div>
        </div>

      </div>

      <div id="bt-loading" style="display:none;" class="loading">⏳ 데이터 수집 중... (30초~1분 소요될 수 있어요)</div>
      <div id="bt-error" style="display:none;" class="no-data"></div>
    </div>

  </div>
</div>

<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>
<script>
// ── 햄버거 토글 ──
function toggleSidebar() {
  document.getElementById('sidebar').classList.toggle('collapsed');
}

// ── 페이지 전환 ──
function switchPage(name, el) {
  document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.sidebar-item').forEach(s => s.classList.remove('active'));
  document.getElementById('page-' + name).classList.add('active');
  el.classList.add('active');
  history.pushState(null, '', '#' + name);
}

window.addEventListener('load', () => {
  const hash = location.hash.replace('#', '') || 'etf';
  const el = document.querySelector(`.sidebar-item[onclick*="${hash}"]`);
  if (el) switchPage(hash, el);
  document.getElementById('bt-end').value = new Date().toISOString().split('T')[0];
  updateWeightSum();
});

window.addEventListener('popstate', () => {
  const hash = location.hash.replace('#', '') || 'etf';
  const el = document.querySelector(`.sidebar-item[onclick*="${hash}"]`);
  if (el) switchPage(hash, el);
});

// ── ETF 트래커 ──
let currentCompany = '', currentEtf = '', availableDates = [], currentDateIdx = 0;

function switchTab(key, el) {
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('.tab-panel').forEach(p => p.style.display = 'none');
  el.classList.add('active');
  document.getElementById('tab-' + key).style.display = '';
  document.getElementById('detail').classList.remove('show');
  document.querySelectorAll('.etf-btn').forEach(b => b.classList.remove('active'));
}

function loadETF(company, etf, btn) {
  document.querySelectorAll('.etf-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  currentCompany = company; currentEtf = etf;
  document.getElementById('detail-title').textContent = etf;
  document.getElementById('detail').classList.add('show');
  document.getElementById('detail-body').innerHTML = '<div class="loading">⏳ 데이터 불러오는 중...</div>';
  fetch('/api/dates?company=' + encodeURIComponent(company) + '&etf=' + encodeURIComponent(etf))
    .then(r => r.json()).then(d => {
      availableDates = d.dates || [];
      if (!availableDates.length) { document.getElementById('detail-body').innerHTML = '<div class="no-data">저장된 데이터가 없어요.</div>'; return; }
      currentDateIdx = availableDates.length - 1;
      fetchByIndex(currentDateIdx);
    });
}

function moveDate(dir) {
  const ni = currentDateIdx + dir;
  if (ni < 0 || ni >= availableDates.length) return;
  currentDateIdx = ni; fetchByIndex(currentDateIdx);
}

function fetchByIndex(idx) {
  const targetDate = availableDates[idx];
  document.getElementById('detail-body').innerHTML = '<div class="loading">⏳ 데이터 불러오는 중...</div>';
  document.getElementById('btn-prev').disabled = (idx === 0);
  document.getElementById('btn-next').disabled = (idx === availableDates.length - 1);
  fetch('/api/etf?company=' + encodeURIComponent(currentCompany) + '&etf=' + encodeURIComponent(currentEtf) + '&date=' + targetDate)
    .then(r => r.json()).then(d => {
      document.getElementById('current-date-label').textContent = d.today_date || targetDate;
      document.getElementById('prev-date-label').textContent = d.prev_date ? '전일: ' + d.prev_date : '비교 데이터 없음';
      renderDetail(d);
    });
}

function renderDetail(d) {
  if (!d.today_data) { document.getElementById('detail-body').innerHTML = '<div class="no-data">저장된 데이터가 없어요.</div>'; return; }
  const stocks = d.today_data, changes = d.changes||[], newS = d.new_stocks||[], removed = d.removed_stocks||[];
  let html = '';
  html += '<div class="summary-row">';
  html += `<div class="summary-card"><div class="label">전체 종목수</div><div class="value">${Object.keys(stocks).length}개</div></div>`;
  html += `<div class="summary-card"><div class="label">비중 변화</div><div class="value" style="color:#7c3aed">${changes.length}개</div></div>`;
  html += `<div class="summary-card"><div class="label" style="color:#15803d">신규 편입</div><div class="value" style="color:#15803d">${newS.length}개</div></div>`;
  html += `<div class="summary-card"><div class="label" style="color:#dc2626">퇴출 종목</div><div class="value" style="color:#dc2626">${removed.length}개</div></div>`;
  html += '</div>';
  if (newS.length) { html += '<div class="section"><h3>🟢 신규 편입 <span class="badge badge-new">'+newS.length+'</span></h3><table><tr><th>종목명</th><th>비중(%)</th><th>평가금액</th></tr>'; newS.forEach(s => { html += `<tr><td class="new-tag">${s.name}</td><td>${s.weight}%</td><td>${s.value.toLocaleString()}만원</td></tr>`; }); html += '</table></div>'; }
  if (removed.length) { html += '<div class="section"><h3>🔴 퇴출 종목 <span class="badge badge-removed">'+removed.length+'</span></h3><table><tr><th>종목명</th><th>기존 비중(%)</th><th>평가금액</th></tr>'; removed.forEach(s => { html += `<tr><td class="removed-tag">${s.name}</td><td>${s.weight}%</td><td>${s.value.toLocaleString()}만원</td></tr>`; }); html += '</table></div>'; }
  if (changes.length) { html += '<div class="section"><h3>📊 비중 변화 <span class="badge badge-change">'+changes.length+'</span></h3><table><tr><th>종목명</th><th>전일</th><th>오늘</th><th>증감</th><th>평가금액</th></tr>'; changes.forEach(c => { const cls=c.diff>0?'up':'down',sign=c.diff>0?'+':''; html += `<tr><td>${c.name}</td><td>${c.prev}%</td><td>${c.today}%</td><td class="${cls}">${sign}${c.diff}%</td><td>${c.value.toLocaleString()}만원</td></tr>`; }); html += '</table></div>'; }
  html += '<div class="section"><h3>📋 전체 구성종목</h3><table><tr><th>종목명</th><th>비중(%)</th><th>평가금액</th></tr>';
  Object.entries(stocks).sort((a,b)=>b[1]['비중(%)']-a[1]['비중(%)']).forEach(([name,data]) => { html += `<tr><td>${name}</td><td>${data['비중(%)']}%</td><td>${data['평가금액(만원)'].toLocaleString()}만원</td></tr>`; });
  html += '</table></div>';
  document.getElementById('detail-body').innerHTML = html;
}

// ── 백테스트 ──
let cumChartInst = null, ddChartInst = null, rollingChartInst = null;

function addRow() {
  const tbody = document.getElementById('holdings-body');
  const tr = document.createElement('tr');
  tr.innerHTML = `<td><input placeholder="종목명"/></td><td><input placeholder="티커"/></td><td><input type="number" placeholder="0" min="0" max="100" oninput="updateWeightSum()"/></td><td><button class="btn-del" onclick="delRow(this)">✕</button></td>`;
  tbody.appendChild(tr);
}

function delRow(btn) {
  const rows = document.querySelectorAll('#holdings-body tr');
  if (rows.length <= 1) return;
  btn.closest('tr').remove();
  updateWeightSum();
}

function updateWeightSum() {
  const inputs = document.querySelectorAll('#holdings-body input[type=number]');
  let sum = 0;
  inputs.forEach(i => { sum += parseFloat(i.value) || 0; });
  const el = document.getElementById('weight-sum');
  el.textContent = `비중 합계: ${sum.toFixed(1)}%` + (Math.abs(sum - 100) < 0.01 ? ' ✅' : ' (100%가 되어야 해요)');
  el.className = 'weight-sum ' + (Math.abs(sum - 100) < 0.01 ? 'ok' : 'bad');
}

function runBacktest() {
  const rows = document.querySelectorAll('#holdings-body tr');
  const holdings = [];
  rows.forEach(r => {
    const inputs = r.querySelectorAll('input');
    const ticker = inputs[1].value.trim();
    const weight = parseFloat(inputs[2].value) || 0;
    if (ticker && weight > 0) holdings.push({ ticker, weight });
  });
  if (!holdings.length) { alert('종목을 입력해주세요.'); return; }
  const start = document.getElementById('bt-start').value;
  const end   = document.getElementById('bt-end').value;
  document.getElementById('bt-result').style.display = 'none';
  document.getElementById('bt-error').style.display = 'none';
  document.getElementById('bt-loading').style.display = 'block';
  document.getElementById('bt-btn').disabled = true;
  fetch('/api/backtest', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ holdings, start, end })
  })
  .then(r => r.json())
  .then(d => {
    document.getElementById('bt-loading').style.display = 'none';
    document.getElementById('bt-btn').disabled = false;
    if (d.error) {
      document.getElementById('bt-error').textContent = '❌ ' + d.error;
      document.getElementById('bt-error').style.display = 'block';
      return;
    }
    renderBacktest(d);
  })
  .catch(() => {
    document.getElementById('bt-loading').style.display = 'none';
    document.getElementById('bt-btn').disabled = false;
    document.getElementById('bt-error').textContent = '❌ 서버 오류가 발생했어요.';
    document.getElementById('bt-error').style.display = 'block';
  });
}

function renderBacktest(d) {
  const s = d.summary;
  const colorVal = v => v >= 0 ? 'pos' : 'neg';
  const sign = v => v >= 0 ? '+' : '';
  const bm_label = s.benchmark;

  // ── 핵심 지표 ──
  const metrics = [
    { label: '누적 수익률',   value: `${sign(s.total_return)}${s.total_return}%`, cls: colorVal(s.total_return), desc: `${s.n_years}년` },
    { label: 'CAGR (연평균)', value: `${sign(s.cagr)}${s.cagr}%`,   cls: colorVal(s.cagr),   desc: '연환산 수익률' },
    { label: '변동성',        value: `${s.volatility}%`,             cls: '',                  desc: '연환산' },
    { label: '샤프지수',      value: s.sharpe,                       cls: s.sharpe>=1?'pos':s.sharpe<0?'neg':'', desc: '1 이상 양호' },
    { label: 'MDD',           value: `${s.mdd}%`,                    cls: 'neg',               desc: '최대낙폭' },
    { label: '베타',          value: s.beta,                         cls: '',                  desc: `vs ${bm_label}` },
    { label: '알파 (연)',     value: `${sign(s.alpha)}${s.alpha}%`,  cls: colorVal(s.alpha),   desc: `vs ${bm_label}` },
  ];
  document.getElementById('metrics-grid').innerHTML = metrics.map(m =>
    `<div class="metric-card"><div class="m-label">${m.label}</div><div class="m-value ${m.cls}">${m.value}</div><div class="m-desc">${m.desc}</div></div>`
  ).join('');

  // ── 누적 수익률 차트 ──
  if (cumChartInst) cumChartInst.destroy();
  cumChartInst = new Chart(document.getElementById('cum-chart'), {
    type: 'line',
    data: {
      labels: d.chart.dates,
      datasets: [
        { label: '포트폴리오', data: d.chart.portfolio, borderColor: '#6366f1', backgroundColor: 'rgba(99,102,241,0.08)', borderWidth: 2, pointRadius: 0, fill: true, tension: 0.3 },
        { label: bm_label,    data: d.chart.benchmark,  borderColor: '#f59e0b', backgroundColor: 'rgba(245,158,11,0.05)', borderWidth: 1.5, pointRadius: 0, fill: false, tension: 0.3, borderDash: [4,3] },
      ]
    },
    options: { responsive: true, maintainAspectRatio: false, interaction: { mode: 'index', intersect: false },
               plugins: { legend: { position: 'top' } },
               scales: { x: { ticks: { maxTicksLimit: 12, font: { size: 11 } } }, y: { ticks: { callback: v => v + '%', font: { size: 11 } } } } }
  });

  // ── 낙폭 차트 ──
  if (ddChartInst) ddChartInst.destroy();
  ddChartInst = new Chart(document.getElementById('dd-chart'), {
    type: 'line',
    data: {
      labels: d.chart.dates,
      datasets: [
        { label: '포트폴리오 낙폭', data: d.chart.drawdown, borderColor: '#dc2626', backgroundColor: 'rgba(220,38,38,0.1)', borderWidth: 1.5, pointRadius: 0, fill: true, tension: 0.3 },
        { label: bm_label + ' 낙폭', data: d.chart.benchmark_drawdown, borderColor: '#f59e0b', backgroundColor: 'rgba(0,0,0,0)', borderWidth: 1.5, pointRadius: 0, fill: false, tension: 0.3, borderDash: [5,4] },
      ]
    },
    options: { responsive: true, maintainAspectRatio: false, interaction: { mode: 'index', intersect: false },
               plugins: { legend: { position: 'top' } },
               scales: { x: { ticks: { maxTicksLimit: 12, font: { size: 11 } } }, y: { ticks: { callback: v => v + '%', font: { size: 11 } } } } }
  });

  // ── 연도별 수익률 ──
  document.getElementById('yearly-tbody').innerHTML = d.yearly.map(y => {
    const excess = (y.portfolio - y.benchmark).toFixed(2);
    const exCls = excess >= 0 ? 'pos' : 'neg';
    return `<tr>
      <td>${y.year}</td>
      <td class="${y.portfolio>=0?'pos':'neg'}">${y.portfolio>=0?'+':''}${y.portfolio}%</td>
      <td class="${y.benchmark>=0?'pos':'neg'}">${y.benchmark>=0?'+':''}${y.benchmark}%</td>
      <td class="${exCls}">${excess>=0?'+':''}${excess}%</td>
    </tr>`;
  }).join('');

  // ── ★ 롤링 액티브 리턴 차트 ──
  const rar = d.rolling_active_return;
  if (rar && rar.dates && rar.dates.length) {
    if (rollingChartInst) rollingChartInst.destroy();
    rollingChartInst = new Chart(document.getElementById('rolling-chart'), {
      type: 'bar',
      data: {
        labels: rar.dates,
        datasets: [
          {
            type: 'bar',
            label: 'Active Return',
            data: rar.active_return,
            backgroundColor: rar.active_return.map(v => v >= 0 ? 'rgba(99,102,241,0.75)' : 'rgba(220,38,38,0.75)'),
            borderColor:     rar.active_return.map(v => v >= 0 ? '#6366f1' : '#dc2626'),
            borderWidth: 1,
            yAxisID: 'yLeft',
            order: 2,
          },
          {
            type: 'line',
            label: 'Tracking Error',
            data: rar.tracking_error,
            borderColor: '#10b981',
            backgroundColor: 'rgba(0,0,0,0)',
            borderWidth: 2,
            pointRadius: 0,
            tension: 0.3,
            yAxisID: 'yRight',
            order: 1,
          }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { position: 'top' },
          title: {
            display: true,
            text: ['Rolling Active Return and Risk (36 months)', '포트폴리오 vs. ' + bm_label],
            font: { size: 13 },
            color: '#374151',
          }
        },
        scales: {
          x: { ticks: { maxTicksLimit: 16, font: { size: 10 } } },
          yLeft: {
            type: 'linear',
            position: 'left',
            title: { display: true, text: 'Active Return', font: { size: 11 }, color: '#6b7280' },
            ticks: { callback: v => v + '%', font: { size: 11 } },
            grid: { drawOnChartArea: true },
          },
          yRight: {
            type: 'linear',
            position: 'right',
            title: { display: true, text: 'Tracking Error', font: { size: 11 }, color: '#6b7280' },
            ticks: { callback: v => v + '%', font: { size: 11 } },
            grid: { drawOnChartArea: false },
          }
        }
      }
    });
  }

    // ── ★ 위험·수익 지표 31개 (순서 고정 + 한글 병기) ──
  const RRM_ORDER = [
    ["Arithmetic Mean (monthly)",         "산술 평균 (월별)"],
    ["Arithmetic Mean (annualized)",       "산술 평균 (연간)"],
    ["Geometric Mean (monthly)",           "기하 평균 (월별)"],
    ["Geometric Mean (annualized)",        "기하 평균 (연환산)"],
    ["Standard Deviation (monthly)",       "표준편차 (월별)"],
    ["Standard Deviation (annualized)",    "표준편차 (연간)"],
    ["Downside Deviation (monthly)",       "하락 편차 (월별)"],
    ["Maximum Drawdown",                   "최대 낙폭"],
    ["Benchmark Correlation",              "벤치마크 상관관계"],
    ["Beta (*)",                           "베타"],
    ["Alpha (annualized)",                 "알파 (연간)"],
    ["R²",                                 "R²"],
    ["Sharpe Ratio",                       "샤프 비율"],
    ["Sortino Ratio",                      "소르티노 비율"],
    ["Treynor Ratio (%)",                  "트레이너 비율 (%)"],
    ["Calmar Ratio",                       "칼마르 비율"],
    ["Modigliani\u2013Modigliani Measure", "모딜리아니-모딜리아니 측정"],
    ["Active Return",                      "활성 반환"],
    ["Tracking Error",                     "추적 오류"],
    ["Information Ratio",                  "정보 비율"],
    ["Skewness",                           "왜곡도"],
    ["Excess Kurtosis",                    "과도한 첨도"],
    ["Historical Value-at-Risk (5%)",      "역사적 위험가치 (5%)"],
    ["Analytical Value-at-Risk (5%)",      "분석적 위험가치 (5%)"],
    ["Conditional Value-at-Risk (5%)",     "조건부 위험가치 (5%)"],
    ["Upside Capture Ratio (%)",           "상승 잠재력 포착률 (%)"],
    ["Downside Capture Ratio (%)",         "하락 위험 포착 비율 (%)"],
    ["Safe Withdrawal Rate",               "안전 인출률"],
    ["Perpetual Withdrawal Rate",          "영구 인출률"],
    ["Positive Periods",                   "긍정적인 기간"],
    ["Gain/Loss Ratio",                    "손익 비율"],
  ];
  const rm = d.risk_return_metrics;
  if (rm && rm.portfolio) {
    const isNa = v => v === 'N/A' || v === null || v === undefined;
    const rrmRows = RRM_ORDER.map(([key, kor]) => {
      const pv = rm.portfolio[key];
      const bv = rm.benchmark[key];
      return `<tr>
        <td><span style="font-weight:500">${key}</span><br><span style="font-size:11px;color:#9ca3af">${kor}</span></td>
        <td style="text-align:right">${isNa(pv) ? '<span class="rrm-na">N/A</span>' : pv}</td>
        <td style="text-align:right">${isNa(bv) ? '<span class="rrm-na">N/A</span>' : bv}</td>
      </tr>`;
    }).join('');
    document.getElementById('rrm-tbody').innerHTML = rrmRows;
  }

  // ── ★ 자산별 분석 ──
  if (d.portfolio_assets && d.portfolio_assets.length) {
    document.getElementById('assets-tbody').innerHTML = d.portfolio_assets.map(a => `
      <tr>
        <td><div style="font-weight:600">${a.ticker}</div><div style="font-size:11px;color:#6b7280;white-space:normal;max-width:160px">${a.name}</div></td>
        <td>${a.weight}%</td>
        <td class="${parseFloat(a.cagr)>=0?'pos':'neg'}">${a.cagr}</td>
        <td>${a.stdev}</td>
        <td class="pos">${a.best_year}</td>
        <td class="neg">${a.worst_year}</td>
        <td class="neg">${a.max_drawdown}</td>
        <td>${a.sharpe}</td>
        <td>${a.sortino}</td>
      </tr>`).join('');
  }

  // ── ★ 자산별 기간 수익률 ──
  const perf = d.portfolio_asset_performance;
  if (perf && perf.rows) {
    document.getElementById('perf-asof').textContent = `기준일: ${perf.as_of}`;
    const colorPct = v => {
      if (v === 'N/A') return '';
      return parseFloat(v) >= 0 ? 'pos' : 'neg';
    };
    document.getElementById('perf-tbody').innerHTML = perf.rows.map(r => {
      const tr = r.total_return, ar = r.annualized_return;
      return `<tr>
        <td><div style="font-weight:600">${r.ticker}</div><div style="font-size:11px;color:#6b7280;white-space:normal;max-width:160px">${r.name}</div></td>
        <td class="${colorPct(tr['3m'])}">${tr['3m']}</td>
        <td class="${colorPct(tr['ytd'])}">${tr['ytd']}</td>
        <td class="${colorPct(tr['1y'])}">${tr['1y']}</td>
        <td class="${colorPct(ar['3y'])}">${ar['3y']}</td>
        <td class="${colorPct(ar['5y'])}">${ar['5y']}</td>
        <td class="${colorPct(ar['10y'])}">${ar['10y']}</td>
      </tr>`;
    }).join('');
  }

  // ── ★ 상관관계 히트맵 ──
  const mc = d.monthly_correlations;
  if (mc && mc.labels && mc.labels.length) {
    const CASH_SKIP = ['CASH_KRW', 'CASH_USD'];
    const ROW_SKIP  = ['CASH_KRW', 'CASH_USD', 'Portfolio', 'Benchmark'];
    // 가로축(헤더): 현금 제외, Portfolio/Benchmark 유지
    const colLabels = mc.labels.filter(l => !CASH_SKIP.includes(l.ticker));
    const colIdxMap = colLabels.map(l => mc.labels.findIndex(x => x.ticker === l.ticker));
    // 세로축(행): 현금 + Portfolio + Benchmark 제외
    const rowLabels = mc.labels.filter(l => !ROW_SKIP.includes(l.ticker));
    const rowIdxMap = rowLabels.map(l => mc.labels.findIndex(x => x.ticker === l.ticker));

    function corrColor(v) {
      if (v === null || v === undefined) return '#f3f4f6';
      if (v >= 0) {
        const intensity = Math.round(v * 200);
        return `rgb(${255-intensity}, ${255-intensity}, 255)`;
      } else {
        const intensity = Math.round(-v * 200);
        return `rgb(255, ${255-intensity}, ${255-intensity})`;
      }
    }
    function textColor(v) {
      if (v === null) return '#9ca3af';
      return Math.abs(v) > 0.5 ? 'white' : '#374151';
    }
    let html = '<table class="corr-table"><thead><tr><th></th>';
    colLabels.forEach(l => { html += `<th>${l.ticker}</th>`; });
    html += '</tr></thead><tbody>';
    rowIdxMap.forEach((ri, i) => {
      html += `<tr><td class="row-label">${rowLabels[i].ticker}</td>`;
      colIdxMap.forEach(ci => {
        const val = mc.matrix[ri][ci];
        const bg = corrColor(val);
        const tc = textColor(val);
        html += `<td style="background:${bg};color:${tc}">${val === null ? 'N/A' : val.toFixed(2)}</td>`;
      });
      html += '</tr>';
    });
    html += '</tbody></table>';
    document.getElementById('corr-wrap').innerHTML = html;
  }

  // ── ★ 위험도 분해 바 차트 ──
  if (d.risk_decomposition && d.risk_decomposition.length) {
    document.getElementById('risk-bar-wrap').innerHTML = d.risk_decomposition.map(rd => `
      <div class="risk-bar-item">
        <div class="risk-bar-label" title="${rd.name}">${rd.ticker} <span style="font-size:11px;color:#9ca3af">${rd.name.length > 15 ? rd.name.substring(0,15)+'…' : rd.name}</span></div>
        <div class="risk-bar-bg">
          <div class="risk-bar-fill" style="width:${rd.risk_contribution}%"></div>
        </div>
        <div class="risk-bar-pct">${rd.risk_contribution}%</div>
      </div>`).join('');
  }

  document.getElementById('bt-result').style.display = 'block';
}
</script>
</body>
</html>"""

@app.route("/")
def index():
    return render_template_string(HTML, etf_list=ETF_LIST)

@app.route("/api/dates")
def api_dates():
    company = request.args.get("company", "")
    etf = request.args.get("etf", "")
    return jsonify({"dates": get_available_dates(company, etf)})

@app.route("/api/etf")
def api_etf():
    company = request.args.get("company", "")
    etf = request.args.get("etf", "")
    target_date = request.args.get("date", datetime.now().strftime("%Y-%m-%d"))
    today_date, today_data, prev_date, prev_data = get_data_for_date(company, etf, target_date)
    changes, new_stocks, removed = compare(today_data, prev_data) if today_data else ([], [], [])
    return jsonify({"today_date": today_date, "prev_date": prev_date, "today_data": today_data,
                    "changes": changes, "new_stocks": new_stocks, "removed_stocks": removed})

@app.route("/api/backtest", methods=["POST"])
def api_backtest():
    body = request.get_json()
    holdings = body.get("holdings", [])
    start    = body.get("start", "2020-01-01")
    end      = body.get("end", datetime.now().strftime("%Y-%m-%d"))
    if not holdings:
        return jsonify({"error": "종목을 입력해주세요."})
    result = run_backtest(holdings, start, end)
    return jsonify(result)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
