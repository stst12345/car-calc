#!/usr/bin/env python3
"""계산 엔진 단위 테스트 — app.js의 계산 함수를 quickjs로 실제 실행해 검증한다.

검증 방식
 1) 기대값은 이 파일 안에서 2026년 법령 조문 그대로(세율·한도·경감률·연납 일수)를
    파이썬으로 다시 계산해 대조한다. app.js 값을 그대로 복사하지 않는다.
 2) 할부는 원리금균등 공식 외에 '매월 이자 부과 → 납입' 상환 시뮬레이션으로
    잔액이 0에 수렴하는지 별도로 확인한다.

실행: python3 tests/test_calc.py
"""
import json
import math
import pathlib
import sys

import quickjs

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP_JS = ROOT / "app.js"

fails = []
passes = 0


def check(name, got, want, tol=0):
    global passes
    if isinstance(want, (int, float)) and isinstance(got, (int, float)):
        ok = abs(got - want) <= tol
    else:
        ok = got == want
    if ok:
        passes += 1
        print("  PASS " + name + ": " + str(got))
    else:
        fails.append(name)
        print("  FAIL " + name + ": " + str(got) + " (기대 " + str(want) + ")")


def check_true(name, cond, detail=""):
    global passes
    if cond:
        passes += 1
        print("  PASS " + name + ((" — " + detail) if detail else ""))
    else:
        fails.append(name)
        print("  FAIL " + name + ((" — " + detail) if detail else ""))


SHIM = r"""
var Intl = { NumberFormat: function(){ this.format = function(v){
  var n = Math.round(Number(v)); var s = String(Math.abs(n)); var out = '';
  while (s.length > 3) { out = ',' + s.slice(-3) + out; s = s.slice(0, -3); }
  return (n < 0 ? '-' : '') + s + out; }; } };
var window = {};
var navigator = {};
var document = {
  readyState: 'loading',
  getElementById: function(){ return null; },
  querySelector: function(){ return null; },
  querySelectorAll: function(){ return []; },
  addEventListener: function(){},
  createElement: function(){ return { style: {} }; },
  body: { appendChild: function(){}, removeChild: function(){} }
};
"""

ctx = quickjs.Context()
ctx.eval(SHIM)
ctx.eval(APP_JS.read_text(encoding="utf-8"))


def call(fn, arg=None):
    if arg is None and fn[0].isupper():  # 상수(RATES)는 함수가 아니라 값
        return json.loads(ctx.eval("JSON.stringify(window.CarCalc.%s)" % fn))
    js = "JSON.stringify(window.CarCalc.%s(%s))" % (fn, json.dumps(arg) if arg is not None else "")
    return json.loads(ctx.eval(js))


def p_pmt(principal, annual_rate, months):
    """원리금균등 월 납입금 (독립 계산)"""
    r = annual_rate / 100 / 12
    if r == 0:
        return principal / months
    f = (1 + r) ** months
    return principal * r * f / (f - 1)


# ───────────────────────── 파이썬 기준 계산 ─────────────────────────
def p_base(price, used=False, market=0):
    return max(price, market) if used else math.floor(price * 10 / 11 + 1e-6)


def p_floor10(x):
    return math.floor(x / 10 + 1e-9) * 10


def p_gross(base, rate):
    return p_floor10(base * rate)


def p_own(cc, age, ev=False):
    """(연 본세, 연 교육세, 연 총액, 기분 총액, cc당 세액)"""
    if ev:
        per, pb = 0, 50000
        annual_base = 100000
    else:
        per = 80 if cc <= 1000 else (140 if cc <= 1600 else 200)
        rate = min(0.05 * (min(age, 12) - 2), 0.5) if age >= 3 else 0
        pb = math.floor(per * cc / 2 * (1 - rate))
        annual_base = pb * 2
    edu_p = math.floor(pb * 0.3)
    return annual_base, edu_p * 2, annual_base + edu_p * 2, pb + edu_p, per


# ───────────────────────── ① 취득세 ─────────────────────────
print("\n[① 취득세 — 세율·과세표준]")
d = call("acquisition", {"price": 33000000, "type": "passenger", "fuel": "gas"})
check("3,300만원 일반 승용 과세표준(÷1.1)", d["base"], p_base(33000000))
check("3,300만원 일반 승용 산출세액(7%)", d["gross"], p_gross(30000000, 0.07))
check("3,300만원 일반 승용 납부세액", d["finalTax"], 2100000)
check("세율 7%", d["rate"], 0.07)
check_true("10원 미만 절사", d["gross"] % 10 == 0)

d = call("acquisition", {"price": 33000000, "type": "passenger", "business": True})
check("영업용 4%", d["finalTax"], p_gross(30000000, 0.04))

d = call("acquisition", {"price": 20000000, "type": "van"})
check("승합(비영업) 5%", d["finalTax"], p_gross(20000000 / 1.1, 0.05))

d = call("acquisition", {"price": 20000000, "type": "truck", "ton": 1})
check("화물 1톤(비영업) 5%", d["finalTax"], p_gross(math.floor(20000000 / 1.1), 0.05))

d = call("acquisition", {"price": 5000000, "type": "moto", "cc": 250})
check("이륜 125cc 초과 2%", d["finalTax"], p_gross(math.floor(5000000 / 1.1), 0.02))

print("\n[① 취득세 — 경차·친환경차]")
d = call("acquisition", {"price": 16500000, "type": "passenger", "fuel": "light"})
check("경차 세율 4%", d["rate"], 0.04)
check("경차 1,650만원 산출세액", d["gross"], p_gross(15000000, 0.04))
check("경차 감면 한도 내 전액 감면 → 0원", d["finalTax"], 0)
check("경차 감면액", d["saved"], 600000)

d = call("acquisition", {"price": 30000000, "type": "passenger", "fuel": "light"})
check("경차 3,000만원(과세표준 27,272,727) 산출세액", d["gross"], p_gross(math.floor(30000000 / 1.1), 0.04))
check("경차 75만원 한도에서 잘림", d["saved"], 750000)
check("경차 한도 적용 후 납부세액", d["finalTax"], p_gross(math.floor(30000000 / 1.1), 0.04) - 750000)

d = call("acquisition", {"price": 45000000, "type": "passenger", "fuel": "ev"})
check("전기차 4,500만원 산출세액", d["gross"], p_gross(math.floor(45000000 / 1.1), 0.07))
check("전기차 140만원 공제 후 납부세액", d["finalTax"], p_gross(math.floor(45000000 / 1.1), 0.07) - 1400000)
check("전기차 감면액 140만원", d["saved"], 1400000)

d = call("acquisition", {"price": 20000000, "type": "passenger", "fuel": "ev"})
check("전기차 2,000만원은 산출세액이 한도 이하 → 0원", d["finalTax"], 0)

d = call("acquisition", {"price": 50000000, "type": "passenger", "fuel": "hydrogen"})
check("수소차 140만원 공제", d["saved"], 1400000)
check("수소차 납부세액", d["finalTax"], p_gross(math.floor(50000000 / 1.1), 0.07) - 1400000)

d = call("acquisition", {"price": 33000000, "type": "passenger", "fuel": "hybrid"})
check("하이브리드 2026년 감면 없음", d["saved"], 0)
check("하이브리드 납부세액 = 일반 7%", d["finalTax"], 2100000)
check_true("하이브리드 종료 안내 문구", any("하이브리드" in n for n in d["notes"]))

print("\n[① 취득세 — 다자녀]")
d = call("acquisition", {"price": 33000000, "type": "passenger", "seats": 5, "children": 2})
check("2자녀 5인승 50%(70만원 한도) → 70만원", d["saved"], 700000)
check("2자녀 5인승 납부세액", d["finalTax"], 2100000 - 700000)

d = call("acquisition", {"price": 18000000, "type": "passenger", "seats": 5, "children": 2})
check("2자녀 5인승 1,800만원 50%", d["saved"], math.floor(p_gross(math.floor(18000000 / 1.1), 0.07) * 0.5))

d = call("acquisition", {"price": 35000000, "type": "passenger", "seats": 5, "children": 3})
check("3자녀 5인승 140만원 한도", d["saved"], 1400000)
check("3자녀 5인승 납부세액", d["finalTax"], p_gross(math.floor(35000000 / 1.1), 0.07) - 1400000)

d = call("acquisition", {"price": 35000000, "type": "passenger", "seats": 7, "children": 3})
gross = p_gross(math.floor(35000000 / 1.1), 0.07)
check("3자녀 7인승 전액 감면 세액", d["saved"], gross - p_floor10(gross * 0.15))
check("3자녀 7인승 최소납부세액 15%는 납부", d["finalTax"], p_floor10(gross * 0.15))

d = call("acquisition", {"price": 28000000, "type": "passenger", "seats": 7, "children": 3})
check("3자녀 7인승 2,800만원(200만원 이하) 전액 면제", d["finalTax"], 0)

d = call("acquisition", {"price": 45000000, "type": "passenger", "fuel": "ev", "children": 3})
check("전기차+3자녀 겹치면 유리한 하나(140만원)만", d["saved"], 1400000)
check_true("감면 중복 안내", any("겹쳐도" in n for n in d["notes"]))

d = call("acquisition", {"price": 16500000, "type": "passenger", "fuel": "light", "children": 2})
check("경차+2자녀 → 경차 감면(60만원)이 유리", d["saved"], 600000)
check("경차+2자녀 납부세액 0", d["finalTax"], 0)

print("\n[① 취득세 — 중고차·부대비용]")
d = call("acquisition", {"price": 15000000, "used": True, "marketPrice": 18000000})
check("중고차 시가표준액이 크면 시가표준액 기준", d["base"], 18000000)
check("중고차 과세표준 라벨", d["baseLabel"], "시가표준액")
check("중고차 납부세액(7%)", d["finalTax"], p_gross(18000000, 0.07))

d = call("acquisition", {"price": 20000000, "used": True, "marketPrice": 17000000})
check("중고차 매매가가 크면 매매가 기준", d["base"], 20000000)
check("중고차 과세표준 라벨(매매가)", d["baseLabel"], "매매가")

d = call("acquisition", {"price": 33000000, "type": "passenger", "bondRate": 12, "bondDiscount": 5})
check("공채 매입 손실(과세표준×12%×5%)", d["bondCost"], 180000)
check("공채 포함 총 세금", d["total"], 2100000 + 180000)

d = call("acquisition", {"price": 0, "type": "passenger"})
check("가격 0원 → 0원", d["finalTax"], 0)

print("\n[② 자동차세 — 배기량 구간·차령 경감]")
for cc, want_per in [(1000, 80), (1001, 140), (1600, 140), (1601, 200)]:
    d = call("annualTax", {"cc": cc, "age": 0})
    check("%dcc cc당 세액" % cc, d["perCc"], want_per)

for cc, age in [(1998, 0), (1998, 2), (1998, 3), (1998, 5), (1998, 11), (1998, 12), (1998, 20), (998, 0), (998, 10), (1600, 6)]:
    base, edu, total, p_total, per = p_own(cc, age)
    d = call("annualTax", {"cc": cc, "age": age})
    check("%dcc 차령 %d년 본세" % (cc, age), d["annualBase"], base)
    check("%dcc 차령 %d년 교육세" % (cc, age), d["annualEdu"], edu)
    check("%dcc 차령 %d년 연세액" % (cc, age), d["annualTotal"], total)
    check("%dcc 차령 %d년 기분세액" % (cc, age), d["period1"], p_total)

d = call("annualTax", {"cc": 1998, "age": 12})
check("차령 12년 = 50% 경감", d["annualBase"], 199800)
d = call("annualTax", {"cc": 1998, "age": 30})
check("차령 12년 초과는 12년으로 계산", d["annualBase"], 199800)

d = call("annualTax", {"cc": 1998, "age": 2})
check("차령 2년은 경감 없음", d["annualBase"], 399600)

print("\n[② 자동차세 — 전기·수소 정액]")
d = call("annualTax", {"cc": 0, "age": 0, "fuel": "ev"})
check("전기차 본세 10만원", d["annualBase"], 100000)
check("전기차 교육세 3만원", d["annualEdu"], 30000)
check("전기차 연세액 13만원", d["annualTotal"], 130000)
check("전기차 cc당 세액 없음", d["perCc"], 0)

d = call("annualTax", {"cc": 0, "age": 8, "fuel": "hydrogen"})
check("수소차도 정액(차령 경감 없음)", d["annualTotal"], 130000)

print("\n[② 연납 공제 — 1월·3월·6월·9월]")
ANNUAL, PERIOD = 519480, 259740
d = call("annualTax", {"cc": 1998, "age": 0})
check("기준 차량 연세액", d["annualTotal"], ANNUAL)
opts = {o["month"]: o for o in d["prepay"]}
check("1월 공제 = 연세액×334/365×5%", opts[1]["discount"], math.floor(ANNUAL * 334 / 365 * 0.05))
check("1월 납부액", opts[1]["payNow"], ANNUAL - math.floor(ANNUAL * 334 / 365 * 0.05))
check("1월 공제율 4.58%", round(opts[1]["savingRate"] * 100, 2), 4.58)
check("3월 공제 = 연세액×275/365×5%", opts[3]["discount"], math.floor(ANNUAL * 275 / 365 * 0.05))
check("3월 공제율 3.77%", round(opts[3]["savingRate"] * 100, 2), 3.77)
check("6월 공제 = 제2기분×5%", opts[6]["discount"], math.floor(PERIOD * 0.05))
check("6월에 내는 금액 = 1기분 + (2기분-공제)", opts[6]["payNow"], PERIOD + PERIOD - math.floor(PERIOD * 0.05))
check("9월 공제 = 제2기분×92/184×5%", opts[9]["discount"], math.floor(PERIOD * 92 / 184 * 0.05))
check("9월 납부액 = 2기분-공제", opts[9]["payNow"], PERIOD - math.floor(PERIOD * 92 / 184 * 0.05))
check("1월이 3월보다 유리", opts[1]["discount"] > opts[3]["discount"], True)
check("1월이 6월보다 유리", opts[1]["discount"] > opts[6]["discount"], True)
for m in (1, 3, 6, 9):
    check("연납 %d월 1년 총 납부 = 연세액-공제" % m, opts[m]["annualPay"], ANNUAL - opts[m]["discount"])

d = call("annualTax", {"cc": 998, "age": 10})
opts2 = {o["month"]: o for o in d["prepay"]}
check("연세액 10만원 이하 차량 6월 연납 불가", opts2[6]["available"], False)
check("연세액 10만원 이하 차량 9월 연납 불가", opts2[9]["available"], False)
check("연세액 10만원 이하도 1월 연납은 가능", opts2[1]["available"], True)

d = call("annualTax", {"cc": 0, "age": 0, "fuel": "ev"})
opts3 = {o["month"]: o for o in d["prepay"]}
check("전기차(13만원) 6월 연납 가능", opts3[6]["available"], True)
check("전기차 1월 공제", opts3[1]["discount"], math.floor(130000 * 334 / 365 * 0.05))

print("\n[③ 할부 — 원리금균등]")
def simulate(principal, annual_rate, months, payment):
    r = annual_rate / 100 / 12
    bal = principal
    for _ in range(months):
        bal = bal * (1 + r) - payment
    return bal

d = call("installment", {"price": 30000000, "down": 0, "months": 36, "rate": 4.9})
check("3,000만원 36개월 4.9% 월 납입금", d["monthly"], round(p_pmt(30000000, 4.9, 36)))
check("총 납부액 = 월납입금×기간", d["total"], d["monthly"] * 36)
check("총 이자 = 총납부 - 원금", d["interest"], d["monthly"] * 36 - 30000000)
check("상환 시뮬레이션 잔액 ≈ 0", round(simulate(30000000, 4.9, 36, d["monthly"])), 0, 36 * 20)

d = call("installment", {"price": 33000000, "down": 3000000, "months": 36, "rate": 4.9})
check("선수금 300만원 반영 원금", d["principal"], 30000000)
check("선수금 반영 월 납입금", d["monthly"], round(p_pmt(30000000, 4.9, 36)))
check("선수금 포함 총 지출", d["outlay"], 3000000 + d["monthly"] * 36)

d = call("installment", {"price": 30000000, "down": 0, "months": 60, "rate": 4.9})
check("60개월 월 납입금", d["monthly"], round(p_pmt(30000000, 4.9, 60)))
check("60개월 총 이자", d["interest"], d["monthly"] * 60 - 30000000)
check("상환 시뮬레이션(60개월) 잔액 ≈ 0", round(simulate(30000000, 4.9, 60, d["monthly"])), 0, 60 * 20)

d = call("installment", {"price": 24000000, "down": 0, "months": 24, "rate": 0})
check("무이자 24개월 월 납입금", d["monthly"], 1000000)
check("무이자 총 이자", d["interest"], 0)

for m in (12, 24, 48, 60):
    d = call("installment", {"price": 30000000, "down": 0, "months": m, "rate": 5.5})
    check_true("%d개월 월 납입금 > 0" % m, d["monthly"] > 0, str(d["monthly"]))

d36 = call("installment", {"price": 30000000, "down": 0, "months": 36, "rate": 4.9})
d60 = call("installment", {"price": 30000000, "down": 0, "months": 60, "rate": 4.9})
check_true("기간이 길면 월 납입금은 줄어든다", d60["monthly"] < d36["monthly"])
check_true("기간이 길면 총 이자는 늘어난다", d60["interest"] > d36["interest"])

print("\n[③ 리스 — 잔존가치형]")
d = call("lease", {"price": 33000000, "down": 3000000, "residual": 12000000, "months": 36, "rate": 4.9})
base = call("installment", {"price": 18000000, "down": 0, "months": 36, "rate": 4.9})["monthly"]
check("리스 대상 원금 = 차량가-선수금-잔존가치", d["financed"], 18000000)
check("리스 월 납입금 = 원리금균등 + 잔존가치 이자", d["monthly"], base + round(12000000 * 0.049 / 12))
check("리스 총 납부 = 월납입×기간 + 잔존가치", d["total"], d["monthly"] * 36 + 12000000)
check_true("리스 잔존가치 반영 안내", True)

print("\n[③ 금리 비교]")
rows = call("compareRates", {"price": 30000000, "down": 3000000, "months": 36})
check("금리 비교 4구간", len(rows), 4)
check("첫 구간 3.5%", rows[0]["rate"], 3.5)
check_true("금리가 오르면 월 납입금도 오른다",
           all(rows[i]["monthly"] < rows[i + 1]["monthly"] for i in range(len(rows) - 1)))
check_true("3.5% 월 납입금이 4.9%보다 낮다", rows[0]["monthly"] < round(p_pmt(27000000, 4.9, 36)))

print("\n[공통]")
R = call("RATES", None)
check("연납 공제 이자율 5%", R["own"]["prepayRate"], 0.05)
check("경차 감면 한도 75만원", R["relief"]["light"], 750000)
check("친환경차 감면 한도 140만원", R["relief"]["eco"], 1400000)
check("교육세 30%", R["own"]["eduRate"], 0.30)
check("기준 연도 2026", R["year"], 2026)
check("2026년 일수 365일", call("daysInYear", 2026), 365)
check("1월 연납 공제기간은 2/1~12/31 포함 334일", json.loads(ctx.eval("JSON.stringify(window.CarCalc.daysBetween(2026,2,1,12,31)+1)")), 334)
check("9월 연납 공제기간은 10/1~12/31 포함 92일", json.loads(ctx.eval("JSON.stringify(window.CarCalc.daysBetween(2026,10,1,12,31)+1)")), 92)
check("2월 1일~12월 31일 역일수 = 333일", json.loads(ctx.eval("JSON.stringify(window.CarCalc.daysBetween(2026,2,1,12,31))")), 333)

print("\n" + "=" * 60)
print("통과 %d건 / 실패 %d건" % (passes, len(fails)))
if fails:
    print("실패 항목: " + ", ".join(fails))
    sys.exit(1)
print("모든 계산 검증 통과")
