#!/usr/bin/env python3
"""실제 브라우저(Chromium) 확인 + 스크린샷 — 계산기 3종이 화면에서 실제로 도는지 최소 횟수로 검증한다.
실행: LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tests/test_ui.py
"""
import functools
import http.server
import pathlib
import socketserver
import threading

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
SHOTS = ROOT / "screenshots"
fails = []
passes = 0


def check(name, got, want):
    global passes
    if got == want:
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


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    handler = functools.partial(Quiet, directory=str(ROOT))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def main():
    SHOTS.mkdir(exist_ok=True)
    httpd = serve()
    base = "http://127.0.0.1:%d/" % httpd.server_address[1]

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, locale="ko-KR")
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(base, wait_until="load")

        print("\n[문서·SEO]")
        check_true("제목에 취등록세 포함", "취등록세" in page.title(), page.title())
        check("h1 1개", page.locator("h1").count(), 1)
        ld = page.eval_on_selector_all('script[type="application/ld+json"]', "els => els.map(e => e.textContent)")
        check("JSON-LD 블록 1개", len(ld), 1)
        check_true("SoftwareApplication 스키마", "SoftwareApplication" in ld[0])
        check_true("FAQPage 스키마", "FAQPage" in ld[0])
        check("meta description 존재", page.locator('meta[name="description"]').count(), 1)
        check("canonical = car.1yeol.com", page.get_attribute('link[rel="canonical"]', "href"), "https://car.1yeol.com/")
        check("뷰포트 메타", page.locator('meta[name="viewport"]').count(), 1)

        print("\n[첫 화면 = 계산기]")
        box = page.locator("#acq-price").bounding_box()
        check_true("취등록세 입력칸이 첫 화면(1000px) 안에 보임", box is not None and box["y"] < 1000, "y=%s" % (box["y"] if box else None))
        check("자바스크립트 오류 없음", errors, [])

        print("\n[① 취등록세 계산기]")
        check("기본값 3,300만원 일반 승용 →", page.inner_text("#acq-final"), "2,100,000원")
        check("과세표준 3,000만원", page.inner_text("#acq-base"), "30,000,000원")
        check("세율 7.0%", page.inner_text("#acq-rate"), "7.0%")

        page.fill("#acq-price", "16500000")
        page.select_option("#acq-fuel", "light")
        check("경차 1,650만원 → 0원", page.inner_text("#acq-final"), "0원")
        check_true("경차 감면 표시", "경차" in page.inner_text("#acq-benefit-label"), page.inner_text("#acq-benefit-label"))

        page.fill("#acq-price", "33000000")
        page.select_option("#acq-fuel", "gas")
        page.select_option("#acq-children", "2")
        check("2자녀 감면 → 140만원", page.inner_text("#acq-final"), "1,400,000원")
        check("감면액 70만원", page.inner_text("#acq-benefit"), "-700,000원")
        page.select_option("#acq-children", "0")

        check("신차일 때 시가표준액 줄 숨김", page.locator("#acq-market-row").is_hidden(), True)
        page.select_option("#acq-kind", "used")
        check("중고차 선택 시 시가표준액 줄 노출", page.locator("#acq-market-row").is_visible(), True)
        page.fill("#acq-market", "18000000")
        page.fill("#acq-price", "15000000")
        check("중고차 시가표준액 1,800만원 기준 세액", page.inner_text("#acq-final"), "1,260,000원")
        check_true("시가표준액 안내 문구", "시가표준액" in page.inner_text("#acq-notes"), page.inner_text("#acq-notes")[:40])

        print("\n[② 자동차세·연납]")
        check("1,998cc 차령 0년 연세액", page.inner_text("#tax-annual"), "519,480원")
        check("cc당 200원 표시", page.inner_text("#tax-cc-rate"), "cc당 200원")
        page.fill("#tax-age", "5")
        check("차령 5년 → 441,558원", page.inner_text("#tax-annual"), "441,558원")
        page.fill("#tax-age", "0")

        page.select_option("#tax-prepay", "1")
        out = page.inner_text("#prepay-result")
        check_true("1월 연납 공제 23,767원", "23,767원" in out, out.replace("\n", " ")[:90])
        check_true("1월 연납 실납부 495,713원", "495,713원" in out)
        check("연납 비교 표 4행", page.locator("#prepay-rows tr").count(), 4)

        page.select_option("#tax-fuel", "ev")
        check("전기차 정액 13만원", page.inner_text("#tax-annual"), "130,000원")
        page.select_option("#tax-fuel", "gas")

        print("\n[③ 할부·리스]")
        check("기본 조건(3,300만·선수금 300만·36개월·4.9%) 월 납입금", page.inner_text("#loan-monthly"), "897,781원")
        check("금리 비교 5행(현재 4.9% 포함)", page.locator("#loan-rate-rows tr").count(), 5)
        check_true("현재 금리 행 강조", page.locator("#loan-rate-rows tr.on").count() == 1)
        page.select_option("#loan-mode", "lease")
        check("리스 선택 시 잔존가치 줄 노출", page.locator("#loan-residual-row").is_visible(), True)
        check("리스 월 납입금", page.inner_text("#loan-monthly"), "587,668원")
        page.select_option("#loan-mode", "installment")

        print("\n[애드센스 위치·형식 분리 구조]")
        slots = page.eval_on_selector_all('[data-ad-pos]', "els => els.map(e => [e.dataset.adPos, e.querySelector('.ad-slot').dataset.adKind])")
        check("광고 자리 3곳", len(slots), 3)
        check("자리 이름", [s[0] for s in slots], ["top", "mid", "bottom"])
        check_true("상단=디스플레이", "디스플레이" in slots[0][1], slots[0][1])
        check_true("중간=인아티클", "인아트클" in slots[1][1] or "인아티클" in slots[1][1], slots[1][1])
        check_true("하단=멀티플렉스", "멀티플렉스" in slots[2][1], slots[2][1])
        check("슬롯 미설정 상태에서는 광고 요청 없음", page.locator("ins.adsbygoogle").count(), 0)
        cfg = page.evaluate("window.CAR_CALC_ADS")
        check("게시자 ID", cfg["client"], "ca-pub-3132562341790872")
        check("세 자리 모두 별도 슬롯 키", sorted(cfg["slots"].keys()), ["bottom", "mid", "top"])
        check_true("형식도 서로 다름", (cfg["slots"]["top"]["format"], cfg["slots"]["mid"]["layout"], cfg["slots"]["bottom"]["format"]) == ("auto", "in-article", "autorelaxed"))

        print("\n[스크린샷]")
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(150)
        page.screenshot(path=str(SHOTS / "01-desktop-top.png"))
        page.locator("#tax").scroll_into_view_if_needed()
        page.screenshot(path=str(SHOTS / "02-desktop-tax.png"))
        page.locator("#acq").scroll_into_view_if_needed()
        page.screenshot(path=str(SHOTS / "03-desktop-full.png"), full_page=True)

        mob = browser.new_page(viewport={"width": 390, "height": 844}, locale="ko-KR", is_mobile=True, has_touch=True)
        mob.goto(base, wait_until="load")
        check("모바일 가로 스크롤 없음", mob.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), True)
        check_true("모바일 계산기 첫 화면 노출", mob.locator("#acq-price").bounding_box()["y"] < 844, "y=%.0f" % mob.locator("#acq-price").bounding_box()["y"])
        check("모바일 결과값", mob.inner_text("#acq-final"), "2,100,000원")
        mob.screenshot(path=str(SHOTS / "04-mobile-top.png"))

        browser.close()

    print("\n" + "=" * 60)
    print("통과 %d건 / 실패 %d건" % (passes, len(fails)))
    if fails:
        print("실패 항목: " + ", ".join(fails))
        raise SystemExit(1)
    print("UI 검증 통과 · 스크린샷 " + str(SHOTS))


if __name__ == "__main__":
    main()
