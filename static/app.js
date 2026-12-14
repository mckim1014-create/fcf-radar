// 목록 필터 (검색·시장·시그널·네러티브). 서버에서 이미 다 그려진 표의 행만 숨긴다.
(function () {
  var list = document.getElementById("list");
  if (!list) return;
  var q = document.getElementById("q");
  var fm = document.getElementById("f-market");
  var fs = document.getElementById("f-signal");
  var fn = document.getElementById("f-nar");
  var empty = document.getElementById("empty");
  var rows = Array.prototype.slice.call(list.querySelectorAll("tbody tr[data-name]"));
  var adRows = list.querySelectorAll(".ad-row");

  function apply() {
    var text = (q.value || "").trim().toLowerCase();
    var m = fm.value, s = fs.value, n = fn.value, shown = 0;
    rows.forEach(function (r) {
      var sig = r.dataset.signals;
      var ok =
        (!text || r.dataset.name.indexOf(text) >= 0) &&
        (!m || r.dataset.market === m) &&
        (!s || (s === "any" ? sig.length > 0 : (" " + sig + " ").indexOf(" " + s + " ") >= 0)) &&
        (!n || (" " + r.dataset.nar + " ").indexOf(" " + n + " ") >= 0);
      r.hidden = !ok;
      if (ok) shown++;
    });
    var filtering = text || m || s || n;
    adRows.forEach(function (a) { a.hidden = !!filtering; });
    empty.hidden = shown > 0;
    try {
      var p = new URLSearchParams();
      if (text) p.set("q", text); if (m) p.set("m", m); if (s) p.set("s", s); if (n) p.set("n", n);
      history.replaceState(null, "", p.toString() ? "?" + p : location.pathname);
    } catch (e) {}
  }
  try {
    var init = new URLSearchParams(location.search);
    q.value = init.get("q") || ""; fm.value = init.get("m") || ""; fs.value = init.get("s") || ""; fn.value = init.get("n") || "";
  } catch (e) {}
  [q, fm, fs, fn].forEach(function (el) { el.addEventListener("input", apply); });
  apply();
})();
