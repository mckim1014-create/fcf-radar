// 메인 표: 처음엔 서버가 그린 '시그널 상위' 행을 보여주고,
// 검색·필터를 쓰면 search.json(전 종목)에서 찾아 다시 그린다.
(function () {
  "use strict";
  var list = document.getElementById("list");
  if (!list) return;
  var $ = function (id) { return document.getElementById(id); };
  var box = $("filters");
  var q = $("q"), fm = $("f-market"), fs = $("f-signal"), fn = $("f-nar");
  var tbody = list.querySelector("tbody");
  var staticHTML = tbody.innerHTML;
  var caption = $("list-caption"), captionText = caption ? caption.textContent : "";
  var empty = $("empty"), more = $("more");
  var root = box.dataset.root || "./";
  var pretty = box.dataset.pretty === "True";
  var LIMIT = 300;
  var SIG = {
    turn_positive: ["FCF 흑자전환", "sig-turn"],
    quantum: ["퀀텀점프", "sig-quantum"],
    narrowing: ["적자 급감 (선행)", "sig-narrow"],
    ttm_turn: ["TTM 흑자전환", "sig-ttm"]
  };
  var narNames = {};
  Array.prototype.forEach.call(fn.options, function (o) { if (o.value) narNames[o.value] = o.textContent; });

  var data = null, loading = null;
  function load() {
    if (data) return Promise.resolve(data);
    if (!loading) {
      if (caption) caption.textContent = "전체 종목 불러오는 중…";
      loading = fetch(box.dataset.search).then(function (r) { return r.json(); }).then(function (d) { data = d; return d; });
    }
    return loading;
  }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function num(v) {
    if (v == null) return "–";
    var s = Math.round(v).toLocaleString("ko-KR");
    return v > 0 ? "+" + s : s;
  }
  function spark(vals) {
    if (!vals || !vals.length) return "";
    var w = 110, h = 28, max = Math.max.apply(null, vals.concat([0])), min = Math.min.apply(null, vals.concat([0]));
    var span = (max - min) || 1, step = w / vals.length, bw = step * 0.62, z = h * max / span, out = "";
    vals.forEach(function (v, i) {
      var hh = Math.max(1, Math.abs(v) / span * h), y = v > 0 ? z - hh : z;
      out += '<rect x="' + (i * step + (step - bw) / 2).toFixed(1) + '" y="' + y.toFixed(1) + '" width="' + bw.toFixed(1) +
        '" height="' + hh.toFixed(1) + '" class="' + (v > 0 ? "pos" : "neg") + '"/>';
    });
    return '<svg class="spark" viewBox="0 0 ' + w + " " + h + '" aria-hidden="true">' + out +
      '<line x1="0" x2="' + w + '" y1="' + z.toFixed(1) + '" y2="' + z.toFixed(1) + '" class="zero"/></svg>';
  }
  function link(id) { return root + "stock/" + encodeURIComponent(id) + "/" + (pretty ? "" : "index.html"); }

  // row = [id, name, ticker, market, signals, narratives, fcf, prev, unit, period, score, last8, fresh]
  function rowHTML(r) {
    var sigs = (r[4] || []).map(function (k) { return '<span class="sig ' + SIG[k][1] + '">' + SIG[k][0] + "</span>"; }).join("");
    if (!r[12]) sigs += '<span class="stale">공시 지연</span>';
    var nars = (r[5] || []).map(function (n) {
      return '<a class="nar" href="' + root + "narrative/" + encodeURIComponent(n) + "/" + (pretty ? "" : "index.html") + '">#' + esc(narNames[n] || n) + "</a>";
    }).join("");
    var cls = r[6] > 0 ? "pos" : "neg";
    return "<tr>" +
      '<td><a href="' + link(r[0]) + '"><span class="mkt mkt-' + r[3].toLowerCase() + '">' + r[3] + "</span> <b>" + esc(r[1]) + "</b></a> " +
      '<span class="tick-code">' + esc(r[2]) + "</span></td>" +
      "<td>" + sigs + "</td>" +
      '<td class="r num ' + cls + '">' + num(r[6]) + "<i>" + esc(r[8]) + " · " + esc(r[9] || "") + "</i></td>" +
      '<td class="r num muted">' + num(r[7]) + "</td>" +
      "<td>" + spark(r[11]) + "</td>" +
      '<td class="nars">' + nars + "</td>" +
      '<td class="r num">' + r[10] + "</td></tr>";
  }

  function active() { return (q.value || "").trim() || fm.value || fs.value || fn.value; }

  function apply() {
    var text = (q.value || "").trim().toLowerCase(), m = fm.value, s = fs.value, n = fn.value;
    saveURL(text, m, s, n);
    if (!active()) {
      tbody.innerHTML = staticHTML;
      empty.hidden = true; more.hidden = true;
      if (caption) caption.textContent = captionText;
      return;
    }
    load().then(function (rows) {
      var hits = rows.filter(function (r) {
        var sig = r[4] || [];
        if (text && (r[1] + " " + r[2]).toLowerCase().indexOf(text) < 0) return false;
        if (m && r[3] !== m) return false;
        if (s === "any" && !sig.length) return false;
        if (s === "none" && sig.length) return false;
        if (s && s !== "any" && s !== "none" && sig.indexOf(s) < 0) return false;
        if (n && (r[5] || []).indexOf(n) < 0) return false;
        return true;
      });
      tbody.innerHTML = hits.slice(0, LIMIT).map(rowHTML).join("");
      empty.hidden = hits.length > 0;
      more.hidden = hits.length <= LIMIT;
      more.textContent = "상위 " + LIMIT + "개만 표시 — 검색어나 필터로 좁혀보세요 (총 " + hits.length.toLocaleString("ko-KR") + "개)";
      if (caption) caption.textContent = "전체 " + rows.length.toLocaleString("ko-KR") + "종목 중 " + hits.length.toLocaleString("ko-KR") + "개";
    }).catch(function () {
      if (caption) caption.textContent = "전체 종목을 불러오지 못했어요. 새로고침해 주세요.";
    });
  }

  function saveURL(text, m, s, n) {
    try {
      var p = new URLSearchParams();
      if (text) p.set("q", text); if (m) p.set("m", m); if (s) p.set("s", s); if (n) p.set("n", n);
      history.replaceState(null, "", p.toString() ? "?" + p + "#all" : location.pathname);
    } catch (e) {}
  }

  var t = null;
  [q, fm, fs, fn].forEach(function (el) {
    el.addEventListener("input", function () { clearTimeout(t); t = setTimeout(apply, el === q ? 150 : 0); });
  });
  try {
    var init = new URLSearchParams(location.search);
    q.value = init.get("q") || ""; fm.value = init.get("m") || ""; fs.value = init.get("s") || ""; fn.value = init.get("n") || "";
  } catch (e) {}
  if (active()) { apply(); var a = document.getElementById("all"); if (a) a.scrollIntoView(); }
})();
