/* 자동차 세금·취등록세·할부 계산기 — 계산 엔진 + UI (2026년 기준, 모든 계산은 브라우저 안에서)
   근거
   - 취득세: 지방세법 제12조(세율), 지방세특례제한법 제22조의2(다자녀)·제66조(친환경차)·제67조(경차)
   - 자동차세: 지방세법 제127조(세율·차령경감)·제151조(지방교육세 30%)
   - 연납 공제: 지방세법 제128조제3항, 같은 법 시행령 제125조제6항(이자율 연 5%)
   - 할부: 원리금균등(정액) 분할상환 공식
*/
(function () {
  'use strict';

  /* ────────────────────────────── 상수 ────────────────────────────── */
  var YEAR = 2026;

  var RATES = {
    year: YEAR,
    /* 취득세율 (지방세법 제12조①) */
    acq: {
      passengerBusiness: 0.07,   // 비영업용 승용
      lightPassenger: 0.04,      // 경형 승용(비영업용)
      business: 0.04,            // 영업용
      vanCargo: 0.05,            // 비영업용 승합·화물
      moto: 0.02                 // 125cc 초과 이륜
    },
    /* 감면 한도 (지방세특례제한법) */
    relief: {
      light: 750000,             // 경차 75만원 한도 (제67조, 2027.12.31까지)
      eco: 1400000,              // 전기·수소 140만원 한도 (제66조④, 전기 2026.12.31 / 수소 2027.12.31)
      multi2Passenger: 700000,   // 6인승 이하 승용 2자녀 70만원 한도
      multi3Passenger: 1400000,  // 6인승 이하 승용 3자녀 140만원 한도
      minTaxThreshold: 2000000,  // 최소납부세액 기준 (200만원 초과 시 15% 납부)
      minTaxRate: 0.15,
      vat: 0.10                  // 신차 과세표준 = 부가세 포함가 ÷ 1.1
    },
    /* 자동차세 (지방세법 제127조) */
    own: {
      tiers: [[1000, 80], [1600, 140], [0, 200]], // [cc 상한, cc당 세액] / 0 = 초과
      eduRate: 0.30,             // 지방교육세 30%
      evAnnual: 100000,          // 전기·수소 승용 연 10만원
      ageStart: 3,               // 차령 3년부터 경감
      ageStep: 0.05,             // 1년마다 5%p
      ageMax: 0.50,              // 최대 50%(차령 12년)
      ageCapYear: 12,
      prepayRate: 0.05,          // 연납 공제 이자율 연 5% (시행령 제125조⑥)
      smallTax: 100000           // 연세액 10만원 이하 → 1·3월만 연납 가능
    }
  };

  /* ────────────────────────────── 유틸 ────────────────────────────── */
  var MS_DAY = 86400000;
  function daysBetween(y, m1, d1, m2, d2) { // 같은 해 안에서 (m1,d1)~(m2,d2) 역일수
    var a = new Date(y, m1 - 1, d1), b = new Date(y, m2 - 1, d2);
    return Math.round((b.getTime() - a.getTime()) / MS_DAY);
  }
  function daysInYear(y) { return daysBetween(y, 1, 1, 12, 31) + 1; }
  function floorWon(n) { return Math.floor(n + 1e-9); }
  /** 10원 미만 절사 (지방세 세액 계산) */
  function floor10(n) { return Math.floor((n + 1e-9) / 10) * 10; }
  function num(v) { var n = Number(v); return isFinite(n) ? n : 0; }

  /* ─────────────────────── ① 취득세(취등록세) ─────────────────────── */
  /**
   * @param {object} i
   *  price      차량 가격(신차: 부가세 포함 / 중고차: 매매가)
   *  used       중고차 여부
   *  marketPrice 시가표준액(중고차)
   *  type       'passenger' | 'van' | 'truck' | 'moto'
   *  business   영업용 여부
   *  fuel       'gas' | 'light' | 'ev' | 'hydrogen' | 'hybrid'
   *  seats      승차정원 (기본 5)
   *  ton        최대적재량(톤, 화물)
   *  cc         배기량(이륜 판정)
   *  children   양육 자녀 수 (0·1·2·3 이상)
   *  bondRate   공채 매입률(%) — 0이면 미포함
   *  bondDiscount 공채 즉시매도 할인율(%)
   */
  function acquisition(i) {
    i = i || {};
    var type = i.type || 'passenger';
    var fuel = i.fuel || 'gas';
    var seats = num(i.seats) || 5;
    var children = num(i.children) || 0;
    var price = num(i.price);
    var notes = [];

    /* 1) 과세표준 */
    var base, baseLabel;
    if (i.used) {
      var market = num(i.marketPrice);
      base = Math.max(price, market);
      baseLabel = market > price ? '시가표준액' : '매매가';
      if (market > price) notes.push('중고차는 매매가보다 시가표준액이 크면 시가표준액을 과세표준으로 씁니다(지방세법 제10조의2).');
    } else {
      // 부가세 포함가 → 공급가액. 부동소수 오차로 1원이 깎이지 않도록 10/11로 계산한다.
      base = Math.floor((price * 10) / 11 + 1e-6);
      baseLabel = '부가세 제외 차량가(가격 ÷ 1.1)';
    }
    base = floorWon(base);

    /* 2) 세율 */
    var rate;
    if (i.business) rate = RATES.acq.business;
    else if (type === 'passenger' && fuel === 'light') rate = RATES.acq.lightPassenger;
    else if (type === 'passenger') rate = RATES.acq.passengerBusiness;
    else if (type === 'moto') rate = RATES.acq.moto;
    else rate = RATES.acq.vanCargo;

    var gross = floor10(base * rate);

    /* 3) 감면 후보 — 실제로는 가장 유리한 하나만 적용 */
    var benefits = [];
    var isPassenger = type === 'passenger';
    var isLight = isPassenger && fuel === 'light' && !i.business;
    var isEco = fuel === 'ev' || fuel === 'hydrogen';
    var multiEligibleBig = (isPassenger && seats >= 7 && seats <= 10) ||
      (type === 'van' && seats <= 15) ||
      (type === 'truck' && num(i.ton || 1) <= 1) ||
      (type === 'moto' && num(i.cc) <= 250);

    if (isLight) {
      benefits.push({ key: 'light', label: '경차 취득세 감면(75만원 한도)', amount: Math.min(gross, RATES.relief.light) });
    }
    if (isEco) {
      var ecoName = fuel === 'ev' ? '전기차' : '수소차';
      benefits.push({ key: fuel, label: ecoName + ' 취득세 감면(140만원 한도)', amount: Math.min(gross, RATES.relief.eco) });
      if (fuel === 'ev') notes.push('전기차 감면은 2026년 12월 31일 취득·등록분까지입니다(지방세특례제한법 제66조④).');
    }
    if (fuel === 'hybrid' && !i.business) {
      notes.push('하이브리드 취득세 감면(40만원)은 2024년 12월 31일로 종료되어 2026년에는 적용되지 않습니다.');
    }
    if (children >= 3) {
      var amt;
      if (isPassenger && seats <= 6) amt = Math.min(gross, RATES.relief.multi3Passenger);
      else if (multiEligibleBig) amt = gross - (gross > RATES.relief.minTaxThreshold ? floor10(gross * RATES.relief.minTaxRate) : 0);
      if (amt) benefits.push({ key: 'multi3', label: '다자녀 3자녀 이상 감면', amount: Math.max(0, amt) });
    } else if (children === 2) {
      var amt2;
      if (isPassenger && seats <= 6) amt2 = Math.min(floorWon(gross * 0.5), RATES.relief.multi2Passenger);
      else if (multiEligibleBig) amt2 = floorWon(gross * 0.5);
      if (amt2) benefits.push({ key: 'multi2', label: '다자녀 2자녀 감면(50%)', amount: Math.max(0, amt2) });
    }

    var best = { key: 'none', label: '해당 없음', amount: 0 };
    benefits.forEach(function (b) { if (b.amount > best.amount) best = b; });
    if (benefits.length > 1) notes.push('감면은 종류가 겹쳐도 가장 유리한 하나만 적용됩니다(지방세특례제한법).');
    if (best.amount > 0) {
      notes.push('감면받은 차량을 등록일부터 1년 안에 다른 사람에게 넘기면 감면세액을 추징합니다(사망·혼인·해외이민 등 예외).');
    }

    var finalTax = Math.max(0, gross - best.amount);

    /* 4) 등록 부대비용(선택): 지방채 매입 후 즉시매도 손실 */
    var bondCost = 0;
    var bondRate = num(i.bondRate), bondDisc = num(i.bondDiscount);
    if (bondRate > 0 && bondDisc > 0) bondCost = floorWon(base * (bondRate / 100) * (bondDisc / 100));

    return {
      base: base,
      baseLabel: baseLabel,
      rate: rate,
      gross: gross,
      benefit: best,
      benefits: benefits,
      finalTax: finalTax,
      saved: best.amount,
      bondCost: bondCost,
      total: finalTax + bondCost,
      notes: notes
    };
  }

  /* ─────────────────── ② 자동차세 · 연납 할인 ─────────────────── */
  function ccRate(cc) {
    var tiers = RATES.own.tiers;
    for (var k = 0; k < tiers.length; k++) {
      if (tiers[k][0] === 0 || cc <= tiers[k][0]) return tiers[k][1];
    }
    return 200;
  }

  function annualTax(i) {
    i = i || {};
    var cc = num(i.cc);
    var ageRaw = Math.max(0, num(i.age));
    var fuel = i.fuel || 'gas';
    var notes = [];

    var perCc = 0, annualBase, periodBase;
    if (fuel === 'ev' || fuel === 'hydrogen') {
      annualBase = RATES.own.evAnnual;
      periodBase = Math.floor(annualBase / 2);
      notes.push('전기·수소 승용차는 배기량과 상관없이 연 10만원 정액이며, 차령 경감이 적용되지 않습니다(지방세법 제127조①3).');
    } else {
      perCc = ccRate(cc);
      var full = perCc * cc;                    // 경감 전 연세액(본세)
      var age = Math.min(ageRaw, RATES.own.ageCapYear);
      var rate = age >= RATES.own.ageStart ? Math.min(RATES.own.ageStep * (age - RATES.own.ageStart + 1), RATES.own.ageMax) : 0;
      // 기분세액 = A/2 - (A/2 × 5%) × (차령-2)
      periodBase = Math.floor((full / 2) * (1 - rate));
      annualBase = periodBase * 2;
      if (rate > 0) {
        notes.push('차령 ' + Math.min(ageRaw, RATES.own.ageCapYear) + '년 → 기분세액의 ' +
          Math.round(rate * 100) + '%를 경감했습니다(차령 12년에 최대 50%).');
      }
    }
    var periodEdu = Math.floor(periodBase * RATES.own.eduRate);
    var periodTotal = periodBase + periodEdu;
    var annualEdu = periodEdu * 2;
    var annualTotal = annualBase + annualEdu;

    var y = YEAR, diy = daysInYear(y);
    var prepayOptions = [1, 3, 6, 9].map(function (m) {
      return prepayOne(m, annualTotal, periodTotal, y, diy);
    });

    return {
      perCc: perCc,
      annualBase: annualBase,
      annualEdu: annualEdu,
      annualTotal: annualTotal,
      period1: periodTotal,
      period2: periodTotal,
      regular: periodTotal * 2,
      prepay: prepayOptions,
      notes: notes
    };
  }

  function prepayOne(month, annualTotal, periodTotal, y, diy) {
    var r = RATES.own.prepayRate;
    if (annualTotal <= RATES.own.smallTax && (month === 6 || month === 9)) {
      return { month: month, available: false, reason: '연세액 10만원 이하 차량은 1월·3월에만 연납할 수 있습니다.' };
    }
    var discount = 0, label = '', periodText = '', payNow = 0;
    if (month === 1) {
      var d1 = daysBetween(y, 2, 1, 12, 31) + 1;
      discount = floorWon(annualTotal * (d1 / diy) * r);
      label = '연세액 × ' + d1 + '/' + diy + ' × 5%';
      periodText = '2월 ~ 12월분';
      payNow = annualTotal - discount;
    } else if (month === 3) {
      var d3 = daysBetween(y, 4, 1, 12, 31) + 1;
      discount = floorWon(annualTotal * (d3 / diy) * r);
      label = '연세액 × ' + d3 + '/' + diy + ' × 5%';
      periodText = '4월 ~ 12월분';
      payNow = annualTotal - discount;
    } else if (month === 6) {
      discount = floorWon(periodTotal * r);
      label = '제2기분 세액 × 5%';
      periodText = '7월 ~ 12월분(2기분)';
      payNow = periodTotal + (periodTotal - discount); // 1기분 + 연납한 2기분
    } else {
      var d9 = daysBetween(y, 10, 1, 12, 31) + 1;
      var half = daysBetween(y, 7, 1, 12, 31) + 1; // 184일
      discount = floorWon(periodTotal * (d9 / half) * r);
      label = '제2기분 × ' + d9 + '/' + half + ' × 5%';
      periodText = '10월 ~ 12월분(2기분 일부)';
      payNow = periodTotal - discount; // 1기분은 6월에 이미 납부
    }
    return {
      month: month,
      available: true,
      label: label,
      periodText: periodText,
      discount: discount,
      payNow: payNow,
      annualPay: annualTotal - discount,
      savingRate: discount / annualTotal
    };
  }

  /* ─────────────────── ③ 할부·리스 월 납입금 ─────────────────── */
  function pmt(principal, annualRate, months) {
    var p = Math.max(0, num(principal));
    var n = Math.max(1, Math.round(num(months)));
    var r = num(annualRate) / 100 / 12;
    if (r === 0) return p / n;
    var f = Math.pow(1 + r, n);
    return (p * r * f) / (f - 1);
  }

  function installment(i) {
    i = i || {};
    var price = num(i.price), down = num(i.down), months = Math.max(1, Math.round(num(i.months))), rate = num(i.rate);
    var principal = Math.max(0, price - down);
    var monthly = Math.round(pmt(principal, rate, months));
    var total = monthly * months;
    return {
      principal: principal,
      months: months,
      monthly: monthly,
      total: total,
      interest: total - principal,
      outlay: down + total,
      interestRatio: down + total > 0 ? (total - principal) / (down + total) : 0
    };
  }

  /** 잔존가치형 리스: (차량가-선수금-잔존가치) 원리금균등 + 잔존가치 이자 */
  function lease(i) {
    i = i || {};
    var price = num(i.price), down = num(i.down), residual = num(i.residual);
    var months = Math.max(1, Math.round(num(i.months))), rate = num(i.rate);
    var financed = Math.max(0, price - down - residual);
    var rMonthly = rate / 100 / 12;
    var base = pmt(financed, rate, months);
    var monthly = Math.round(base + residual * rMonthly);
    var total = monthly * months + residual;
    return {
      financed: financed,
      monthly: monthly,
      residual: residual,
      total: total,
      interest: total - (price - down),
      outlay: down + total
    };
  }

  function compareRates(i) {
    var list = (i.rates && i.rates.length ? i.rates : [3.5, 4.5, 5.5, 6.5]);
    return list.map(function (r) {
      var res = installment({ price: i.price, down: i.down, months: i.months, rate: r });
      return { rate: r, monthly: res.monthly, total: res.total, interest: res.interest };
    });
  }

  /* ────────────────────────────── UI ────────────────────────────── */
  function won(n) { return nf.format(Math.round(n)) + '원'; }
  var nf;
  function fmtInit() {
    if (!nf) nf = new Intl.NumberFormat('ko-KR');
  }

  function initUI() {
    fmtInit();
    var $ = function (id) { return document.getElementById(id); };
    if (!$('acq-price')) return;

    var el = function (id) { return $(id); };
    var v = function (id) { return el(id) ? el(id).value : ''; };
    var n = function (id) { return Number(String(v(id)).replace(/[^0-9.]/g, '')) || 0; };
    var txt = function (id, s) { if (el(id)) el(id).textContent = s; };
    var pct = function (x) { return (Math.round(x * 1000) / 10).toFixed(1) + '%'; };

    /* ── ① 취득세 ── */
    function runAcq() {
      var used = v('acq-kind') === 'used';
      var d = acquisition({
        price: n('acq-price'),
        used: used,
        marketPrice: n('acq-market'),
        type: v('acq-type'),
        business: v('acq-use') === 'biz',
        fuel: v('acq-fuel'),
        seats: n('acq-seats') || 5,
        ton: n('acq-ton') || 1,
        cc: n('acq-cc'),
        children: n('acq-children'),
        bondRate: n('acq-bond-rate'),
        bondDiscount: n('acq-bond-disc')
      });
      txt('acq-base', won(d.base));
      txt('acq-base-label', d.baseLabel);
      txt('acq-rate', pct(d.rate));
      txt('acq-gross', won(d.gross));
      txt('acq-benefit-label', d.benefit.amount > 0 ? d.benefit.label : '감면 없음');
      txt('acq-benefit', d.benefit.amount > 0 ? '-' + won(d.benefit.amount) : '0원');
      txt('acq-final', won(d.finalTax));
      if (el('acq-bond-row')) el('acq-bond-row').hidden = !(d.bondCost > 0);
      txt('acq-bond', won(d.bondCost));
      txt('acq-total', won(d.total));
      var noteBox = el('acq-notes');
      if (noteBox) {
        noteBox.innerHTML = d.notes.map(function (s) { return '<li>' + s + '</li>'; }).join('');
        noteBox.hidden = d.notes.length === 0;
      }
      if (el('acq-market-row')) el('acq-market-row').hidden = !used;
      if (el('acq-seats-row')) el('acq-seats-row').hidden = v('acq-type') !== 'passenger' && v('acq-type') !== 'van';
    }

    /* ── ② 자동차세 ── */
    function runTax() {
      var d = annualTax({ cc: n('tax-cc'), age: n('tax-age'), fuel: v('tax-fuel') });
      txt('tax-annual-base', won(d.annualBase));
      txt('tax-edu', won(d.annualEdu));
      txt('tax-annual', won(d.annualTotal));
      txt('tax-p1', won(d.period1));
      txt('tax-p2', won(d.period2));
      txt('tax-cc-rate', d.perCc ? 'cc당 ' + d.perCc + '원' : '정액');

      var sel = n('tax-prepay');
      var pick = null;
      d.prepay.forEach(function (p) { if (p.month === sel) pick = p; });
      var grid = el('prepay-grid');
      if (grid) grid.classList.toggle('is-single', !pick);
      var head = el('prepay-result');
      if (head) {
        if (!pick) {
          head.innerHTML = '<p class="hint">연납을 선택하면 공제액과 실제 납부액을 계산합니다. 연납은 1월·3월·6월·9월 16일~말일에 신청할 수 있습니다.</p>';
        } else if (!pick.available) {
          head.innerHTML = '<p class="hint warn">' + pick.reason + '</p>';
        } else {
          head.innerHTML =
            '<div class="big"><span class="big-label">' + pick.month + '월 연납 시 절약</span>' +
            '<strong class="big-num">' + won(pick.discount) + '</strong>' +
            '<span class="big-sub">연세액의 ' + pct(pick.savingRate) + ' · 공제식 ' + pick.label + '</span></div>' +
            '<dl class="kv">' +
            '<div><dt>' + pick.month + '월에 내는 금액</dt><dd>' + won(pick.payNow) + '</dd></div>' +
            '<div><dt>1년 총 납부(연납 반영)</dt><dd>' + won(pick.annualPay) + '</dd></div>' +
            '<div><dt>연납 안 하면(6월·12월)</dt><dd>' + won(d.annualTotal) + '</dd></div>' +
            '<div><dt>공제 대상 기간</dt><dd>' + pick.periodText + '</dd></div>' +
            '</dl>';
        }
      }
      var rows = d.prepay.map(function (p) {
        if (!p.available) return '<tr><td>' + p.month + '월</td><td colspan="4" class="muted">신청 불가 — ' + p.reason + '</td></tr>';
        return '<tr><td><b>' + p.month + '월</b></td><td>' + won(p.discount) + '</td><td>' + pct(p.savingRate) + '</td><td>' + won(p.payNow) + '</td><td>' + won(p.annualPay) + '</td></tr>';
      }).join('');
      var tb = el('prepay-rows');
      if (tb) tb.innerHTML = rows;
      var nb = el('tax-notes');
      if (nb) {
        nb.innerHTML = d.notes.map(function (s) { return '<li>' + s + '</li>'; }).join('');
        nb.hidden = d.notes.length === 0;
      }
    }

    /* ── ③ 할부·리스 ── */
    function runLoan() {
      var mode = v('loan-mode');
      var price = n('loan-price'), down = n('loan-down'), months = n('loan-months'), rate = n('loan-rate');
      el('loan-residual-row').hidden = mode !== 'lease';
      var d = mode === 'lease'
        ? lease({ price: price, down: down, residual: n('loan-residual'), months: months, rate: rate })
        : installment({ price: price, down: down, months: months, rate: rate });

      txt('loan-principal', won(mode === 'lease' ? d.financed : d.principal));
      txt('loan-monthly', won(d.monthly));
      txt('loan-total', won(d.total));
      txt('loan-interest', won(d.interest));
      txt('loan-outlay', won(d.outlay));
      txt('loan-interest-ratio', pct(Math.max(0, d.interest) / Math.max(1, d.outlay)));

      var list = [3.5, 4.5, 5.5, 6.5];
      if (rate > 0 && list.indexOf(rate) === -1) list.push(rate);
      list.sort(function (a, b) { return a - b; });
      var rows = compareRates({ price: price, down: down, months: months, rates: list }).map(function (c) {
        var on = Math.abs(c.rate - rate) < 0.001 ? ' class="on"' : '';
        return '<tr' + on + '><td>연 ' + c.rate.toFixed(1) + '%</td><td>' + won(c.monthly) + '</td><td>' + won(c.interest) + '</td><td>' + won(c.total) + '</td></tr>';
      }).join('');
      var tb = el('loan-rate-rows');
      if (tb) tb.innerHTML = rows;
      var hd = el('loan-mode-note');
      if (hd) hd.textContent = mode === 'lease'
        ? '리스는 잔존가치를 뺀 금액을 원리금균등으로 갚고, 잔존가치에 대한 이자를 매월 더하는 방식으로 계산합니다(반납·인수 조건과 보증금에 따라 실제 견적은 달라집니다).'
        : '원리금균등(정액) 방식입니다. 매월 같은 금액을 내고, 초기에는 이자 비중이 큽니다.';
    }

    ['acq-kind', 'acq-price', 'acq-market', 'acq-type', 'acq-use', 'acq-fuel', 'acq-seats', 'acq-ton', 'acq-cc', 'acq-children', 'acq-bond-rate', 'acq-bond-disc'].forEach(function (id) {
      if ($(id)) $(id).addEventListener('input', runAcq), $(id).addEventListener('change', runAcq);
    });
    ['tax-cc', 'tax-age', 'tax-fuel', 'tax-prepay'].forEach(function (id) {
      if ($(id)) $(id).addEventListener('input', runTax), $(id).addEventListener('change', runTax);
    });
    ['loan-mode', 'loan-price', 'loan-down', 'loan-months', 'loan-rate', 'loan-residual'].forEach(function (id) {
      if ($(id)) $(id).addEventListener('input', runLoan), $(id).addEventListener('change', runLoan);
    });

    runAcq(); runTax(); runLoan();
  }

  /* ────────────────────────── 광고 슬롯 ────────────────────────── */
  /* 상단=디스플레이 / 중간=인아티클 / 하단=멀티플렉스 — 위치·형식별로 서로 다른 슬롯.
     아래 슬롯 ID는 배포 전 발급값으로 교체합니다. 비어 있으면 광고를 요청하지 않고
     자리 표시자만 보여 줍니다(잘못된 슬롯 ID로 요청을 보내지 않기 위함). */
  function initAds() {
    var cfg = (typeof window !== 'undefined' && window.CAR_CALC_ADS) || null;
    if (!cfg || !document.querySelectorAll) return;
    ['top', 'mid', 'bottom'].forEach(function (pos) {
      var box = document.querySelector('[data-ad-pos="' + pos + '"]');
      if (!box) return;
      var slot = (cfg.slots && cfg.slots[pos] && cfg.slots[pos].id) || '';
      if (!cfg.enabled || !/^\d{6,}$/.test(slot)) {
        box.classList.add('is-placeholder');
        return;
      }
      var ins = document.createElement('ins');
      ins.className = 'adsbygoogle';
      ins.style.display = 'block';
      ins.setAttribute('data-ad-client', cfg.client);
      ins.setAttribute('data-ad-slot', slot);
      var s = cfg.slots[pos];
      if (s.format) ins.setAttribute('data-ad-format', s.format);
      if (s.layout) ins.setAttribute('data-ad-layout', s.layout);
      if (s.format === 'auto') ins.setAttribute('data-full-width-responsive', 'true');
      box.appendChild(ins);
      try { (window.adsbygoogle = window.adsbygoogle || []).push({}); } catch (e) {}
    });
  }

  /* ────────────────────────── 내보내기 ────────────────────────── */
  var API = {
    RATES: RATES,
    acquisition: acquisition,
    annualTax: annualTax,
    prepayOne: prepayOne,
    ccRate: ccRate,
    installment: installment,
    lease: lease,
    pmt: pmt,
    compareRates: compareRates,
    daysBetween: daysBetween,
    daysInYear: daysInYear
  };

  if (typeof window !== 'undefined') window.CarCalc = API;
  if (typeof module !== 'undefined' && module.exports) module.exports = API;

  if (typeof document !== 'undefined' && document.addEventListener) {
    document.addEventListener('DOMContentLoaded', function () { initUI(); initAds(); });
  }
})();
