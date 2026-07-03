import requests
from bs4 import BeautifulSoup
import json
import os
from datetime import datetime


# -----------------------------------------------
# 1. 데이터 저장 함수
# -----------------------------------------------
def save_today_data(portfolio, company_name, etf_name):
    folder_path = os.path.join("data", company_name, etf_name)
    
    if not os.path.exists(folder_path):
        os.makedirs(folder_path)
        print(f"  📁 새로운 폴더 생성 완료: {folder_path}")
        
    today = datetime.now().strftime("%Y-%m-%d")
    filename = os.path.join(folder_path, f"data_{today}.json")
    
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(portfolio, f, ensure_ascii=False, indent=2)
        
    print(f"  💾 저장 완료: {filename}")


# -----------------------------------------------
# 2. 타임폴리오 수집 함수 (HTML 크롤링)
# -----------------------------------------------
def get_timefolio_data(url):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    
    try:
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
    except Exception as e:
        print(f"  ❌ 요청 오류: {e}")
        return {}
    
    soup = BeautifulSoup(response.text, "html.parser")
    
    table = soup.find("table")
    if not table:
        print(f"  ❌ 테이블 없음: {url}")
        return {}
        
    rows = table.find_all("tr")
    portfolio = {}
    
    for row in rows[1:]:
        cols = row.find_all("td")
        if len(cols) >= 5:
            name = cols[1].text.strip()
            value = cols[3].text.strip()
            weight = cols[4].text.strip()
            
            if name and weight:
                try:
                    value_clean = int(value.replace(",", "").replace("원", "").strip())
                    value_man = round(value_clean / 10000)
                    portfolio[name] = {
                        "비중(%)": float(weight),
                        "평가금액(만원)": value_man
                    }
                except ValueError:
                    continue
    
    return portfolio


# -----------------------------------------------
# 3. 삼성 KoAct 수집 함수 (API 방식) - 수정됨
# -----------------------------------------------
def get_koact_data(etf_id):
    # ✅ 실제 확인된 URL 패턴
    url = f"https://www.samsungactive.co.kr/api/v1/product/etf/{etf_id}.do"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    
    try:
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        data = response.json()
    except Exception as e:
        print(f"  ❌ API 오류: {e}")
        return {}

    portfolio = {}
    # ✅ 실제 확인된 키 구조: data["pdf"]["list"]
    items = data.get("pdf", {}).get("list", [])
    
    for item in items:
        name = item.get("secNm", "")
        ratio = item.get("ratio", "")   # ✅ COMP_WT → ratio
        eval_a = item.get("evalA", "0") # ✅ EVAL_AMT → evalA

        # 비중 없는 항목 제외 (현금, 설정현금액 등)
        if not name or not ratio:
            continue
        
        try:
            portfolio[name] = {
                "비중(%)": float(ratio),
                "평가금액(만원)": round(float(eval_a) / 10000)
            }
        except ValueError:
            continue
    
    return portfolio


# -----------------------------------------------
# 4. 메인 실행부
# -----------------------------------------------
if __name__ == "__main__":
    print("🚀 총 21개 멀티 ETF 데이터 수집을 시작합니다.\n")
    
    # [1] 타임폴리오 ETF 목록
    timefolio_etfs = {
        "미국나스닥100액티브": "2",
        "미국S&P500액티브": "5",
        "글로벌휴머노이드로봇산업액티브": "25",
        "글로벌바이오액티브": "9",
        "글로벌AI인공지능액티브": "6",
        "글로벌우주테크&방산액티브": "20",
        "Korea플러스배당액티브": "12",
        "코스피액티브": "11",
        "코리아밸류업액티브": "15",
        "코스닥액티브": "24"
    }

    print("1️⃣  [TIME] 타임폴리오 10개 종목 수집 시작...")
    for etf_name, idx in timefolio_etfs.items():
        print(f"  ⏳ {etf_name} 수집 중...")
        url = f"https://timeetf.co.kr/m11_view.php?idx={idx}"
        tf_data = get_timefolio_data(url)
        if tf_data:
            save_today_data(tf_data, "TIME", etf_name)
        else:
            print(f"  ⚠️  {etf_name} 데이터 없음, 건너뜀")

    # [2] 삼성 KoAct ETF 목록
    koact_etfs = {
        "글로벌양자컴퓨팅액티브": "2ETFQ5",
        "글로벌AI&로봇액티브": "2ETFL3",
        "미국로봇피지컬AI액티브": "2ETFU7",
        "글로벌AI메모리반도체액티브": "2ETFU5",
        "미국나스닥성장기업액티브": "2ETFQ1",
        "미국바이오헬스케어액티브": "2ETFS9",
        "글로벌친환경전력인프라액티브": "2ETFL9",
        "코스피액티브": "2ETFV2",
        "코리아밸류업액티브": "2ETFP3",
        "AI인프라액티브": "2ETFN8",
        "코스닥액티브": "2ETFU6"
    }

    print("\n2️⃣  [KoAct] 삼성액티브 11개 종목 수집 시작...")
    for etf_name, etf_id in koact_etfs.items():
        print(f"  ⏳ {etf_name} 수집 중...")
        koact_data = get_koact_data(etf_id)  # ✅ etf_id만 넘김 (URL은 함수 내부에서 조립)
        if koact_data:
            save_today_data(koact_data, "KoAct", etf_name)
        else:
            print(f"  ⚠️  {etf_name} 데이터 없음, 건너뜀")

    print("\n✨ 총 21개 ETF 수집 및 저장 완료!")
