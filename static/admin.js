// FCF 레이더 관리자 — 서버 없이 GitHub API로 저장소 파일을 직접 고친다.
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var app = $("app");
  var LS = "fcfradar.admin";
  var WORKFLOW = "update.yml";
  var STATUSES = ["가능성", "비약", "검증", "증명", "소멸"];

  // ---------- 설정 저장 ----------
  function loadCfg() {
    var c = {};
    try { c = JSON.parse(localStorage.getItem(LS) || "{}"); } catch (e) {}
    return {
      repo: c.repo || app.dataset.repo || guessRepo(),
      branch: c.branch || app.dataset.branch || "main",
      token: c.token || ""
    };
  }
  function saveCfg(c) { try { localStorage.setItem(LS, JSON.stringify(c)); } catch (e) {} }
  function guessRepo() {
    var m = location.hostname.match(/^([^.]+)\.github\.io$/);
    if (!m) return "";
    var seg = location.pathname.split("/").filter(Boolean)[0];
    return seg ? m[1] + "/" + seg : "";
  }
  var cfg = loadCfg();

  // ---------- GitHub API ----------
  function gh(path, opts) {
    opts = opts || {};
    var headers = {
      "Accept": "application/vnd.github+json",
      "Authorization": "Bearer " + cfg.token,
      "X-GitHub-Api-Version": "2022-11-28"
    };
    if (opts.body) headers["Content-Type"] = "application/json";
    return fetch("https://api.github.com" + path, { method: opts.method || "GET", headers: headers, body: opts.body })
      .then(function (r) {
        if (r.status === 204) return null;
        return r.text().then(function (t) {
          var data = null;
          try { data = t ? JSON.parse(t) : null; } catch (e) {}
          if (!r.ok) {
            var err = new Error(explain(r.status, data && data.message));
            err.status = r.status;
            throw err;
          }
          return data;
        });
      });
  }
  function explain(status, msg) {
    if (status === 401) return "토큰이 틀렸거나 만료됐어요.";
    if (status === 403) return "토큰 권한이 부족해요 (Contents/Actions: Read and write 확인). " + (msg || "");
    if (status === 404) return "저장소나 파일을 못 찾았어요 (저장소 이름·브랜치·토큰의 저장소 선택 확인).";
    if (status === 409) return "다른 곳에서 먼저 수정됐어요. 다시 불러온 뒤 저장하세요.";
    if (status === 422) return "GitHub가 요청을 거절했어요: " + (msg || "");
    return "오류 " + status + (msg ? ": " + msg : "");
  }
  function b64enc(str) {
    var bytes = new TextEncoder().encode(str), bin = "";
    for (var i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    return btoa(bin);
  }
  function b64dec(s) {
    var bin = atob(s.replace(/\n/g, "")), bytes = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return new TextDecoder().decode(bytes);
  }
  function encPath(p) { return p.split("/").map(encodeURIComponent).join("/"); }
  function getFile(path) {
    return gh("/repos/" + cfg.repo + "/contents/" + encPath(path) + "?ref=" + encodeURIComponent(cfg.branch))
      .then(function (d) { return { text: b64dec(d.content || ""), sha: d.sha }; })
      .catch(function (e) { if (e.status === 404) return { text: "", sha: null, missing: true }; throw e; });
  }
  function putFile(path, text, sha, message) {
    var body = { message: message || ("admin: " + path + " 수정"), content: b64enc(text), branch: cfg.branch };
    if (sha) body.sha = sha;
    return gh("/repos/" + cfg.repo + "/contents/" + encPath(path), { method: "PUT", body: JSON.stringify(body) })
      .then(function (d) { return d.content.sha; });
  }

  // ---------- 공통 UI ----------
  function msg(el, text, kind) {
    el.textContent = text || "";
    el.className = "msg" + (kind ? " " + kind : "");
  }
  function setConn(ok, text) {
    var c = $("conn");
    c.textContent = text;
    c.className = "conn " + (ok ? "on" : "off");
  }
  function yamlCheck(text) {
    try { jsyaml.load(text); return null; } catch (e) { return e.message.split("\n")[0]; }
  }

  // ---------- 연결 ----------
  $("s-repo").value = cfg.repo;
  $("s-branch").value = cfg.branch;
  $("s-token").value = cfg.token;

  $("b-connect").addEventListener("click", function () {
    cfg.repo = $("s-repo").value.trim().replace(/^https?:\/\/github\.com\//, "").replace(/\/$/, "");
    cfg.branch = $("s-branch").value.trim() || "main";
    cfg.token = $("s-token").value.trim();
    if (!/^[^/\s]+\/[^/\s]+$/.test(cfg.repo)) return msg($("setup-msg"), "저장소는 아이디/저장소이름 형식으로 입력하세요.", "err");
    if (!cfg.token) return msg($("setup-msg"), "토큰을 넣어주세요.", "err");
    connect();
  });
  $("b-logout").addEventListener("click", function () {
    cfg.token = ""; $("s-token").value = ""; saveCfg(cfg);
    $("work").hidden = true; $("b-logout").hidden = true;
    setConn(false, "연결 안 됨"); msg($("setup-msg"), "토큰을 지웠어요.", "ok");
  });

  function connect() {
    msg($("setup-msg"), "확인 중…");
    gh("/repos/" + cfg.repo).then(function (r) {
      if (!r.permissions || !r.permissions.push) throw new Error("이 토큰으로는 저장소에 쓸 수 없어요 (Contents: Read and write 필요).");
      saveCfg(cfg);
      setConn(true, r.full_name);
      msg($("setup-msg"), "연결됐어요.", "ok");
      $("setup").classList.add("compact");
      $("work").hidden = false; $("b-logout").hidden = false;
      loadNarratives();
      loadStockIds();
    }).catch(function (e) {
      setConn(false, "연결 실패");
      msg($("setup-msg"), e.message, "err");
    });
  }

  // ---------- 탭 ----------
  Array.prototype.forEach.call(document.querySelectorAll(".tab"), function (t) {
    t.addEventListener("click", function () {
      Array.prototype.forEach.call(document.querySelectorAll(".tab"), function (x) { x.classList.toggle("on", x === t); });
      ["nar", "upload", "raw", "deploy"].forEach(function (k) { $("p-" + k).hidden = k !== t.dataset.tab; });
      if (t.dataset.tab === "deploy") loadRuns();
    });
  });

  // ---------- 네러티브 편집 ----------
  var nars = [], narSha = null, narHeader = "", sel = -1, dirty = false;
  var form = $("nar-form");
  function F(k) { return form.elements.namedItem(k); }

  function loadNarratives() {
    msg($("nar-status"), "불러오는 중…");
    getFile("narratives.yaml").then(function (f) {
      narSha = f.sha;
      narHeader = (f.text.match(/^(?:#[^\n]*\n|\s*\n)*/) || [""])[0];
      var data = f.text ? jsyaml.load(f.text) : [];
      nars = Array.isArray(data) ? data : [];
      sel = nars.length ? 0 : -1;
      setDirty(false);
      renderList(); fillForm();
      msg($("nar-status"), nars.length + "개 불러옴");
    }).catch(function (e) { msg($("nar-status"), e.message, "err"); });
  }

  function renderList() {
    var ul = $("nar-items");
    ul.textContent = "";
    nars.forEach(function (n, i) {
      var li = document.createElement("li");
      var b = document.createElement("button");
      b.type = "button";
      b.className = "nar-item" + (i === sel ? " on" : "");
      var st = document.createElement("span");
      st.className = "stage stage-" + (STATUSES.indexOf(n.status) >= 0 ? n.status : "off");
      st.textContent = n.status || "?";
      var nm = document.createElement("span");
      nm.textContent = " " + (n.name || n.id || "(이름 없음)");
      b.appendChild(st); b.appendChild(nm);
      b.addEventListener("click", function () { sel = i; renderList(); fillForm(); });
      li.appendChild(b); ul.appendChild(li);
    });
  }

  function fillForm() {
    var has = sel >= 0 && nars[sel];
    $("nar-empty").hidden = !!has;
    $("nar-fields").hidden = !has;
    if (!has) return;
    var n = nars[sel];
    F("name").value = n.name || "";
    F("id").value = n.id || "";
    F("status").value = STATUSES.indexOf(n.status) >= 0 ? n.status : "가능성";
    F("started").value = n.started == null ? "" : String(n.started);
    F("proven").value = n.proven == null ? "" : String(n.proven);
    F("kpi").value = n.kpi || "";
    F("thesis").value = (n.thesis || "").replace(/\n$/, "");
    F("stocks").value = (n.stocks || []).join(", ");
    var notes = n.notes || {};
    F("notes").value = Object.keys(notes).map(function (k) { return k + ": " + notes[k]; }).join("\n");
  }

  function readForm() {
    if (sel < 0) return;
    var n = nars[sel];
    n.id = F("id").value.trim().toLowerCase().replace(/[^a-z0-9-]+/g, "-");
    n.name = F("name").value.trim();
    n.status = F("status").value;
    n.started = F("started").value.trim();
    n.proven = F("proven").value.trim();
    n.thesis = F("thesis").value.trim() + "\n";
    var kpi = F("kpi").value.trim();
    if (kpi) n.kpi = kpi; else delete n.kpi;
    n.stocks = F("stocks").value.split(/[,\s]+/).map(function (s) { return s.trim(); }).filter(Boolean)
      .map(function (s) {
        if (/^\d{6}$/.test(s)) return "KR-" + s;
        if (/^[A-Za-z.]{1,6}$/.test(s)) return "US-" + s.toUpperCase();
        return s.replace(/^(kr|us)-/i, function (m) { return m.toUpperCase(); });
      });
    var notes = {};
    F("notes").value.split("\n").forEach(function (line) {
      var i = line.indexOf(":");
      if (i > 0) { var k = line.slice(0, i).trim(), v = line.slice(i + 1).trim(); if (k && v) notes[k] = v; }
    });
    if (Object.keys(notes).length) n.notes = notes; else delete n.notes;
  }

  function setDirty(d) {
    dirty = d;
    $("b-save-nar").disabled = !d;
    if (d) msg($("nar-status"), "저장 안 된 변경 있음", "warn");
  }

  form.addEventListener("input", function () { readForm(); setDirty(true); renderList(); });
  form.addEventListener("submit", function (e) { e.preventDefault(); });

  $("b-new").addEventListener("click", function () {
    nars.push({ id: "new-" + (nars.length + 1), name: "새 네러티브", status: "가능성", started: "", proven: "", thesis: "\n", stocks: [] });
    sel = nars.length - 1; setDirty(true); renderList(); fillForm(); F("name").focus(); F("name").select();
  });
  $("b-del").addEventListener("click", function () {
    if (sel < 0) return;
    var n = nars[sel];
    var ok = $("b-del").dataset.armed === String(sel);
    if (!ok) {
      $("b-del").dataset.armed = String(sel);
      $("b-del").textContent = "정말 삭제? 한 번 더 누르기";
      setTimeout(function () { $("b-del").dataset.armed = ""; $("b-del").textContent = "삭제"; }, 3000);
      return;
    }
    $("b-del").dataset.armed = ""; $("b-del").textContent = "삭제";
    nars.splice(sel, 1); sel = Math.min(sel, nars.length - 1);
    setDirty(true); renderList(); fillForm();
    msg($("nar-status"), "'" + (n.name || n.id) + "' 삭제됨 — 저장해야 반영돼요", "warn");
  });
  function move(d) {
    var j = sel + d;
    if (sel < 0 || j < 0 || j >= nars.length) return;
    var t = nars[sel]; nars[sel] = nars[j]; nars[j] = t; sel = j;
    setDirty(true); renderList();
  }
  $("b-up").addEventListener("click", function () { move(-1); });
  $("b-down").addEventListener("click", function () { move(1); });

  $("b-save-nar").addEventListener("click", function () {
    readForm();
    var ids = {}, problem = null;
    nars.forEach(function (n) {
      if (!n.id || !n.name) problem = "이름과 ID는 꼭 필요해요.";
      if (ids[n.id]) problem = "ID가 겹쳐요: " + n.id;
      ids[n.id] = 1;
      if (n.proven && !/^\d{4}Q[1-4]$/.test(n.proven)) problem = "'" + n.name + "' 증명 분기는 2026Q3 같은 형식이어야 해요.";
    });
    if (problem) return msg($("nar-status"), problem, "err");
    var text = narHeader + jsyaml.dump(nars, { lineWidth: -1, noRefs: true, quotingType: '"' });
    $("b-save-nar").disabled = true;
    msg($("nar-status"), "저장 중…");
    putFile("narratives.yaml", text, narSha, $("nar-msg").value.trim() || "admin: 네러티브 수정")
      .then(function (sha) {
        narSha = sha; setDirty(false); $("nar-msg").value = "";
        msg($("nar-status"), "저장됨 — 몇 분 뒤 사이트에 반영돼요", "ok");
      })
      .catch(function (e) { $("b-save-nar").disabled = false; msg($("nar-status"), e.message, "err"); });
  });

  window.addEventListener("beforeunload", function (e) { if (dirty) { e.preventDefault(); e.returnValue = ""; } });

  function loadStockIds() {
    fetch(app.dataset.signals).then(function (r) { return r.ok ? r.json() : []; }).then(function (list) {
      var dl = $("stock-ids");
      dl.textContent = "";
      list.forEach(function (c) {
        var o = document.createElement("option");
        o.value = c.id; o.label = c.name;
        dl.appendChild(o);
      });
    }).catch(function () {});
  }

  // ---------- 파일 업로드 ----------
  var upText = null;
  $("u-target").addEventListener("change", function () { $("u-custom-wrap").hidden = $("u-target").value !== "__custom"; });
  $("u-file").addEventListener("change", function () {
    var f = $("u-file").files[0];
    upText = null; $("b-upload").disabled = true;
    if (!f) return;
    if (f.size > 900 * 1024) return msg($("u-status"), "파일이 너무 커요 (900KB 이하).", "err");
    if (/^narratives\.ya?ml$/i.test(f.name)) $("u-target").value = "narratives.yaml";
    else if (/^config\.ya?ml$/i.test(f.name)) $("u-target").value = "config.yaml";
    f.text().then(function (t) {
      upText = t;
      var pv = $("u-preview");
      pv.hidden = false;
      pv.textContent = t.split("\n").slice(0, 30).join("\n") + (t.split("\n").length > 30 ? "\n…" : "");
      var err = /\.ya?ml$/i.test(f.name) ? yamlCheck(t) : null;
      if (err) return msg($("u-status"), "YAML 문법 오류: " + err, "err");
      $("b-upload").disabled = false;
      msg($("u-status"), f.name + " 준비됨");
    });
  });
  $("b-upload").addEventListener("click", function () {
    var target = $("u-target").value === "__custom" ? $("u-custom").value.trim().replace(/^\/+/, "") : $("u-target").value;
    if (!target || upText == null) return;
    if (/^\.github\//.test(target)) return msg($("u-status"), "자동화 설정(.github)은 여기서 바꾸지 않아요.", "err");
    $("b-upload").disabled = true;
    msg($("u-status"), "업로드 중…");
    getFile(target).then(function (cur) {
      return putFile(target, upText, cur.sha, "admin: " + target + " 업로드");
    }).then(function () {
      msg($("u-status"), target + " 저장됨 — 몇 분 뒤 반영돼요", "ok");
      if (target === "narratives.yaml") loadNarratives();
    }).catch(function (e) { $("b-upload").disabled = false; msg($("u-status"), e.message, "err"); });
  });

  // ---------- 원본 편집 ----------
  var rawSha = null, rawFile = null;
  $("b-raw-load").addEventListener("click", function () {
    rawFile = $("r-file").value;
    msg($("r-status"), "불러오는 중…");
    getFile(rawFile).then(function (f) {
      rawSha = f.sha; $("r-text").value = f.text;
      $("b-raw-save").disabled = false;
      msg($("r-status"), rawFile + " 불러옴");
    }).catch(function (e) { msg($("r-status"), e.message, "err"); });
  });
  $("b-raw-save").addEventListener("click", function () {
    var t = $("r-text").value, err = yamlCheck(t);
    if (err) return msg($("r-status"), "YAML 문법 오류: " + err, "err");
    $("b-raw-save").disabled = true;
    msg($("r-status"), "저장 중…");
    putFile(rawFile, t, rawSha, "admin: " + rawFile + " 직접 수정").then(function (sha) {
      rawSha = sha; $("b-raw-save").disabled = false;
      msg($("r-status"), "저장됨 — 몇 분 뒤 반영돼요", "ok");
      if (rawFile === "narratives.yaml") loadNarratives();
    }).catch(function (e) { $("b-raw-save").disabled = false; msg($("r-status"), e.message, "err"); });
  });

  // ---------- 배포 ----------
  var STATE = { queued: "대기", in_progress: "실행 중", completed: "완료" };
  var CONC = { success: "성공", failure: "실패", cancelled: "취소", skipped: "건너뜀" };
  function loadRuns() {
    msg($("d-status"), "불러오는 중…");
    gh("/repos/" + cfg.repo + "/actions/runs?per_page=8").then(function (d) {
      var ul = $("runs"); ul.textContent = "";
      (d.workflow_runs || []).forEach(function (r) {
        var li = document.createElement("li");
        var res = r.status === "completed" ? (CONC[r.conclusion] || r.conclusion) : (STATE[r.status] || r.status);
        var dot = document.createElement("span");
        dot.className = "rdot " + (r.conclusion === "success" ? "ok" : r.conclusion === "failure" ? "bad" : "run");
        var a = document.createElement("a");
        a.href = r.html_url; a.target = "_blank"; a.rel = "noopener";
        a.textContent = res + " · " + (r.display_title || r.name);
        var tm = document.createElement("span");
        tm.className = "muted small";
        tm.textContent = " " + new Date(r.created_at).toLocaleString("ko-KR") + " · " + (r.event === "schedule" ? "자동" : r.event === "push" ? "저장" : "수동");
        li.appendChild(dot); li.appendChild(a); li.appendChild(tm);
        ul.appendChild(li);
      });
      if (!ul.children.length) ul.innerHTML = '<li class="muted">아직 실행 기록이 없어요.</li>';
      msg($("d-status"), "");
    }).catch(function (e) { msg($("d-status"), e.message, "err"); });
  }
  $("b-refresh").addEventListener("click", loadRuns);
  $("b-run").addEventListener("click", function () {
    $("b-run").disabled = true;
    gh("/repos/" + cfg.repo + "/actions/workflows/" + WORKFLOW + "/dispatches", {
      method: "POST", body: JSON.stringify({ ref: cfg.branch })
    }).then(function () {
      msg($("d-status"), "실행 요청됨 — 5~10분 걸려요", "ok");
      setTimeout(loadRuns, 4000);
    }).catch(function (e) { msg($("d-status"), e.message, "err"); })
      .then(function () { $("b-run").disabled = false; });
  });

  // 저장된 토큰이 있으면 자동 연결
  if (cfg.token && cfg.repo) connect();
})();
