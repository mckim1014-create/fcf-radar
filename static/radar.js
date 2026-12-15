// 테마 레이더 화면. 데이터는 radar.json(공개) 또는 radar.enc.json(암호화, 브라우저에서 복호화).
(function () {
  "use strict";
  var el = document.getElementById("radar");
  if (!el) return;
  var $ = function (id) { return document.getElementById(id); };
  var root = el.dataset.root || "./", pretty = el.dataset.pretty === "True";
  var LS = "fcfradar.radarpw";
  var STAGES = ["비약", "검증", "증명", "숫자 선행"];
  var SIGL = { turn_positive: "흑자전환", quantum: "퀀텀점프", narrowing: "적자급감", ttm_turn: "TTM전환" };
  var D = null, F = {};

  // ---------- 불러오기 / 복호화 ----------
  function b64(s) { var b = atob(s), u = new Uint8Array(b.length); for (var i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u; }
  function decrypt(env, pw) {
    var enc = new TextEncoder();
    return crypto.subtle.importKey("raw", enc.encode(pw), "PBKDF2", false, ["deriveKey"]).then(function (base) {
      return crypto.subtle.deriveKey({ name: "PBKDF2", salt: b64(env.salt), iterations: env.iter, hash: "SHA-256" },
        base, { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
    }).then(function (key) {
      return crypto.subtle.decrypt({ name: "AES-GCM", iv: b64(env.iv) }, key, b64(env.data));
    }).then(function (buf) { return JSON.parse(new TextDecoder().decode(buf)); });
  }
  function getJSON() { return fetch(el.dataset.src, { cache: "no-store" }).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); }); }

  function open(data) {
    D = data;
    data.fields.forEach(function (f, i) { F[f] = i; });
    var lock = $("rd-lock"); if (lock) lock.hidden = true;
    $("rd-body").hidden = false;
    var a = data.asof || {};
    $("rd-asof").textContent = "주가 기준일 — 한국 " + fmtDate(a.kr) + " · 미국 " + fmtDate(a.us) + " · 종목 " + Object.keys(data.stocks).length.toLocaleString("ko-KR") + "개";
    render();
  }
  function fmtDate(s) { if (!s) return "없음"; s = String(s).replace(/-/g, ""); return s.slice(0, 4) + "." + s.slice(4, 6) + "." + s.slice(6, 8); }

  if (el.dataset.encrypted === "1") {
    var form = $("rd-form"), msg = $("rd-msg");
    var saved = null;
    try { saved = localStorage.getItem(LS); } catch (e) {}
    function tryOpen(pw, remember) {
      msg.textContent = "여는 중…"; msg.className = "msg";
      getJSON().then(function (env) { return decrypt(env, pw); }).then(function (d) {
        if (remember) { try { localStorage.setItem(LS, pw); } catch (e) {} }
        open(d);
      }).catch(function (e) {
        msg.textContent = String(e).indexOf("404") >= 0 || String(e).indexOf("Error: 4") >= 0
          ? "레이더 데이터가 아직 없어요 (주가 키·비밀번호 설정 후 데이터 갱신을 한 번 실행하세요)."
          : "비밀번호가 맞지 않아요.";
        msg.className = "msg err";
        try { localStorage.removeItem(LS); } catch (e2) {}
      });
    }
    form.addEventListener("submit", function (e) { e.preventDefault(); tryOpen($("rd-pw").value, $("rd-remember").checked); });
    if (saved) tryOpen(saved, true);
  } else {
    getJSON().then(open).catch(function () { $("rd-asof").textContent = "레이더 데이터를 불러오지 못했어요."; });
  }

  // ---------- 그리기 ----------
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function pct(v) { if (v == null) return "–"; var s = (v * 100).toFixed(1) + "%"; return v > 0 ? "+" + s : s; }
  function pcls(v) { return v == null ? "muted" : v > 0 ? "up" : v < 0 ? "down" : "muted"; }
  function link(id) { return root + "stock/" + encodeURIComponent(id) + "/" + (pretty ? "" : "index.html"); }
  function stage(s) { return s ? '<span class="st st-' + s.replace(/ /g, "-") + '">' + esc(s) + "</span>" : ""; }
  function spark(vals) {
    if (!vals || !vals.length) return "";
    var w = 84, h = 22, max = Math.max.apply(null, vals.concat([0])), min = Math.min.apply(null, vals.concat([0]));
    var span = (max - min) || 1, step = w / vals.length, bw = step * 0.6, z = h * max / span, out = "";
    vals.forEach(function (v, i) {
      var hh = Math.max(1, Math.abs(v) / span * h), y = v > 0 ? z - hh : z;
      out += '<rect x="' + (i * step + (step - bw) / 2).toFixed(1) + '" y="' + y.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + hh.toFixed(1) + '" class="' + (v > 0 ? "pos" : "neg") + '"/>';
    });
    return '<svg class="spark sm" viewBox="0 0 ' + w + " " + h + '" aria-hidden="true">' + out + "</svg>";
  }
  function cap(s) {
    var v = s[F.cap]; if (v == null) return "–";
    if (s[F.market] === "KR") return v >= 10000 ? (v / 10000).toFixed(1) + "조" : Math.round(v).toLocaleString("ko-KR") + "억";
    return v >= 1000 ? "$" + (v / 1000).toFixed(1) + "B" : "$" + Math.round(v) + "M";
  }
  function sigs(s) { return (s[F.signals] || []).map(function (k) { return '<span class="mini-sig">' + (SIGL[k] || k) + "</span>"; }).join(""); }

  var groupLimit = 18;
  function filteredGroups() {
    var mk = $("rd-market").value, ty = $("rd-type").value, so = $("rd-sort").value;
    return D.groups.filter(function (g) {
      if (ty && g.type !== ty) return false;
      if (mk && g.market !== mk && !(g.market === "ALL")) return false;
      return true;
    }).sort(function (a, b) { return (b.hot - a.hot) || ((b[so] || 0) - (a[so] || 0)); });
  }

  function render() {
    var gs = filteredGroups();
    $("rd-groups").innerHTML = gs.slice(0, groupLimit).map(function (g, i) {
      var tot = g.proven + g.improving, none = Math.max(0, 1 - tot);
      var tops = g.top.slice(0, 3).map(function (id) { var s = D.stocks[id]; return s ? esc(s[F.name]) + ' <span class="' + pcls(s[F.r1m]) + '">' + pct(s[F.r1m]) + "</span>" : ""; }).join(" · ");
      return '<button class="rd-group' + (g.hot ? " hot" : "") + '" data-g="' + i + '">' +
        '<div class="rg-top">' + stage(g.stage === "잠잠" ? "" : g.stage) + '<span class="rg-type">' + (g.type === "narrative" ? "네러티브" : (g.market === "KR" ? "한국 업종" : "미국 업종")) + "</span></div>" +
        '<div class="rg-name">' + esc(g.name) + ' <span class="muted small">' + g.n + "종목</span></div>" +
        '<div class="rg-figs"><span>1개월 <b class="' + pcls(g.r1m) + '">' + pct(g.r1m) + "</b></span><span>1주 <b class=\"" + pcls(g.r1w) + '">' + pct(g.r1w) + "</b></span><span>상승비율 <b>" + Math.round(g.breadth * 100) + "%</b></span></div>" +
        '<div class="numbar" title="FCF 숫자: 확인 ' + Math.round(g.proven * 100) + "% · 개선 " + Math.round(g.improving * 100) + '%"><i class="nb-p" style="width:' + (g.proven * 100).toFixed(0) + '%"></i><i class="nb-i" style="width:' + (g.improving * 100).toFixed(0) + '%"></i><i class="nb-n" style="width:' + (none * 100).toFixed(0) + '%"></i></div>' +
        '<div class="rg-legend">숫자 확인 ' + Math.round(g.proven * 100) + "% · 개선 " + Math.round(g.improving * 100) + "%</div>" +
        '<div class="rg-tops">' + tops + "</div></button>";
    }).join("") || '<p class="muted">조건에 맞는 묶음이 없어요.</p>';
    $("rd-more-groups").hidden = gs.length <= groupLimit;
    Array.prototype.forEach.call(document.querySelectorAll(".rd-group"), function (b) {
      b.addEventListener("click", function () { showGroup(gs[+b.dataset.g]); });
    });
    renderStages();
  }

  function stockRow(id) {
    var s = D.stocks[id]; if (!s) return "";
    return "<tr><td><a href=\"" + link(id) + '"><span class="mkt mkt-' + s[F.market].toLowerCase() + '">' + s[F.market] + "</span> <b>" + esc(s[F.name]) + '</b></a> <span class="tick-code">' + esc(s[F.ticker]) + "</span></td>" +
      "<td>" + stage(s[F.stage]) + "</td>" +
      '<td class="r num ' + pcls(s[F.r1w]) + '">' + pct(s[F.r1w]) + "</td>" +
      '<td class="r num ' + pcls(s[F.r1m]) + '">' + pct(s[F.r1m]) + "</td>" +
      '<td class="r num ' + pcls(s[F.r3m]) + '">' + pct(s[F.r3m]) + "</td>" +
      '<td class="r num muted">' + (s[F.vr] != null ? s[F.vr].toFixed(1) + "x" : "–") + "</td>" +
      '<td class="r num">' + cap(s) + "</td>" +
      "<td>" + spark(s[F.last12]) + sigs(s) + "</td>" +
      '<td class="small muted">' + esc(s[F.industry]) + "</td></tr>";
  }
  var HEAD = "<thead><tr><th>종목</th><th>단계</th><th class=\"r\">1주</th><th class=\"r\">1개월</th><th class=\"r\">3개월</th><th class=\"r\" title=\"최근 5일 거래량 / 직전 60일 평균\">거래량</th><th class=\"r\">시총</th><th>FCF 12분기 · 시그널</th><th>업종</th></tr></thead>";

  function showGroup(g) {
    $("rd-detail").hidden = false;
    $("rd-detail-title").innerHTML = esc(g.name) + ' <small>' + g.n + "종목 · 1개월 수익률순 · 단계 " + esc(g.stage) + "</small>";
    $("rd-detail-table").innerHTML = HEAD + "<tbody>" + g.members.map(stockRow).join("") + "</tbody>";
    $("rd-detail").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function renderStages() {
    var mk = $("rd-market").value;
    var ids = Object.keys(D.stocks).filter(function (id) { return !mk || D.stocks[id][F.market] === mk; });
    $("rd-stages").innerHTML = STAGES.map(function (st) {
      var list = ids.filter(function (id) { return D.stocks[id][F.stage] === st; });
      list.sort(st === "숫자 선행"
        ? function (a, b) { return (D.stocks[b][F.cap] || 0) - (D.stocks[a][F.cap] || 0); }
        : function (a, b) { return (D.stocks[b][F.r1m] || 0) - (D.stocks[a][F.r1m] || 0); });
      return '<div class="rd-stage"><h3>' + stage(st) + ' <span class="muted small">' + list.length.toLocaleString("ko-KR") + "종목</span></h3><ol>" +
        list.slice(0, 15).map(function (id) {
          var s = D.stocks[id];
          return '<li><a href="' + link(id) + '">' + esc(s[F.name]) + '</a> <span class="' + pcls(s[F.r1m]) + ' num">' + pct(s[F.r1m]) + "</span>" + spark(s[F.last12]) + "</li>";
        }).join("") + "</ol></div>";
    }).join("");
  }

  ["rd-market", "rd-type", "rd-sort"].forEach(function (id) { $(id).addEventListener("input", function () { if (D) { groupLimit = 18; render(); } }); });
  $("rd-more-groups").addEventListener("click", function () { groupLimit += 18; render(); });
  var t;
  $("rd-q").addEventListener("input", function () {
    clearTimeout(t);
    t = setTimeout(function () {
      var q = $("rd-q").value.trim().toLowerCase();
      if (!q || !D) { $("rd-search").innerHTML = ""; return; }
      var hits = Object.keys(D.stocks).filter(function (id) {
        var s = D.stocks[id];
        return (s[F.name] + " " + s[F.ticker] + " " + s[F.industry]).toLowerCase().indexOf(q) >= 0;
      }).slice(0, 100);
      $("rd-search").innerHTML = HEAD + "<tbody>" + hits.map(stockRow).join("") + "</tbody>";
    }, 150);
  });
})();
