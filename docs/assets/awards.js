/* HoopsMatic NBA Awards. (c) 2026 Jorge Sierra / HoopsMatic.com, https://hoopsmatic.com
   Original work. Unauthorized copying, reproduction, redistribution or derivative use of this
   code, its text, or its design is prohibited. build-id: awards-2026-12-02 */
(function () {
  "use strict";
  var _hmSig = "hm-awards-f5773dea-s";
  var doc = document.documentElement;
  doc.classList.add("js");
  var IMG = "https://hoopsmatic.com/img/nba-headshots/players/headshots/face-fill/";
  var resBox = document.getElementById("q-res");
  var ROOT = resBox ? resBox.getAttribute("data-root") : "./";

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function fold(s) {
    return String(s || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase()
      .replace(/[^a-z0-9 ]+/g, " ").replace(/\s+/g, " ").trim();
  }
  function getJSON(path) {
    return fetch(ROOT + path, { credentials: "omit" }).then(function (r) {
      if (!r.ok) throw new Error(r.status);
      return r.json();
    });
  }

  /* ---- More stats (phones): expands in place ---- */
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest ? ev.target.closest(".mst") : null;
    if (!b) return;
    var li = b.closest(".r");
    if (!li) return;
    var open = li.classList.toggle("open");
    b.setAttribute("aria-expanded", open ? "true" : "false");
    b.textContent = open ? "Fewer stats" : "More stats";
  });

  /* ---- Player pages: By award (default) / By season, swapped in place; ?view=season in the URL ---- */
  var pvt = document.querySelector(".pvt");
  if (pvt) {
    var views = document.querySelectorAll(".pview");
    var setView = function (v, push) {
      for (var i = 0; i < views.length; i++) views[i].hidden = views[i].getAttribute("data-view") !== v;
      var bs = pvt.querySelectorAll("button");
      for (var j = 0; j < bs.length; j++) bs[j].setAttribute("aria-pressed", bs[j].getAttribute("data-view") === v ? "true" : "false");
      if (push) {
        var u = new URL(location.href);
        if (v === "season") u.searchParams.set("view", "season"); else u.searchParams.delete("view");
        u.hash = "";
        history.replaceState(null, "", u.pathname + u.search);
      }
    };
    var want = new URLSearchParams(location.search).get("view") === "season" ? "season" : "award";
    var h = location.hash.slice(1);
    if (/^s-/.test(h) || h === "seasons") want = "season";      // old season links
    else if (/^a(w)?-/.test(h)) want = "award";                 // old #a-<award> links
    pvt.hidden = false;
    setView(want, false);
    if (h) {
      var tgt = document.getElementById(h);
      if (tgt) tgt.scrollIntoView();
    }
    pvt.addEventListener("click", function (ev) {
      var b = ev.target.closest ? ev.target.closest("button[data-view]") : null;
      if (b) setView(b.getAttribute("data-view"), true);
    });
    window.addEventListener("hashchange", function () {
      var x = location.hash.slice(1);
      if (/^s-/.test(x)) setView("season", false);
      else if (/^a(w)?-/.test(x)) setView("award", false);
      var t = document.getElementById(x);
      if (t) t.scrollIntoView();
    });
  }

  /* ---- Winner vs runner-up: open the panel a link points at; share that exact view ---- */
  function openHash() {
    if (!location.hash) return;
    var t;
    try { t = document.getElementById(decodeURIComponent(location.hash.slice(1))); } catch (e) { return; }
    if (t && t.tagName === "DETAILS") t.open = true;
  }
  openHash();
  window.addEventListener("hashchange", openHash);
  document.addEventListener("click", function (ev) {
    var a = ev.target.closest ? ev.target.closest("a.share") : null;
    if (!a) return;
    var url = location.href.split("#")[0] + a.getAttribute("href");
    if (navigator.share) {
      ev.preventDefault();
      navigator.share({ title: document.title, url: url }).catch(function () {});
    } else if (navigator.clipboard) {
      ev.preventDefault();
      history.replaceState(null, "", a.getAttribute("href"));
      navigator.clipboard.writeText(url).then(function () { a.textContent = "Link copied"; }, function () {});
    }
  });

  /* ---- Search: inline results below the field (no overlay) ---- */
  var input = document.getElementById("q");
  var idx = null, loading = null, sel = -1, links = [];
  function load() {
    if (idx) return Promise.resolve(idx);
    if (!loading) loading = getJSON("assets/search.json").then(function (d) { idx = d; return d; });
    return loading;
  }
  function wordsMatch(hay, toks) {
    // every query token is the start of a word in hay
    var ws = (" " + hay).split(" ");
    return toks.every(function (t) { return ws.some(function (w) { return w.indexOf(t) === 0; }); });
  }
  function phraseIn(q, phrase) {
    return phrase && (" " + q + " ").indexOf(" " + phrase + " ") >= 0;
  }
  function findAward(q) {
    var best = null, len = 0;
    idx.a.forEach(function (a) {
      [a[2]].concat(a[3]).forEach(function (p) {
        if (phraseIn(q, p) && p.length > len) { best = a; len = p.length; }
      });
    });
    return best ? { a: best, phrase: best && longest(best, q) } : null;
  }
  function longest(a, q) {
    var l = "";
    [a[2]].concat(a[3]).forEach(function (p) { if (phraseIn(q, p) && p.length > l.length) l = p; });
    return l;
  }
  function seasonOf(q) {
    var m = q.match(/\b(19[4-9]\d|20[0-3]\d)(?: (\d{2}))?\b/);
    if (!m) return null;
    var y = +m[1];
    var lab = m[2] ? y + "-" + m[2] : (y - 1) + "-" + String(y).slice(2);
    var hit = idx.s.filter(function (s) { return s[0] === lab; })[0];
    return hit ? { s: hit, raw: m[0] } : null;
  }
  function strip(q, part) {
    return (" " + q + " ").replace(" " + part + " ", " ").replace(/\s+/g, " ").trim();
  }
  function players(q, n) {
    var toks = q.split(" ").filter(Boolean);
    if (!toks.length) return [];
    var out = [];
    idx.p.forEach(function (p) {
      var alias = p[4].some(function (a) { return a === q || (q.length > 2 && a.indexOf(q) === 0); });
      if (alias || wordsMatch(p[2], toks)) out.push({ p: p, s: (alias ? 1e6 : 0) + p[3] });
    });
    out.sort(function (a, b) { return b.s - a.s; });
    return out.slice(0, n).map(function (x) { return x.p; });
  }
  function teams(q) {
    var toks = q.split(" ").filter(Boolean);
    return idx.t.filter(function (t) {
      return t[3].some(function (a) { return a === q || (q.length > 2 && a.indexOf(q) === 0); }) ||
        t[2].some(function (n) { return wordsMatch(n, toks); });
    }).slice(0, 5);
  }
  function search(raw) {
    var q = fold(raw), groups = [];
    if (!q) return groups;
    var top = [];
    var aw = findAward(q), ss = seasonOf(q);
    var rest = q;
    if (aw) rest = strip(rest, aw.phrase);
    if (ss) rest = strip(rest, fold(ss.raw));
    var who = rest ? players(rest, 1) : [];
    if (aw && who.length) {
      top.push([who[0][0] + ": " + aw.a[0], who[0][1] + "#a-" + aw.a[1].replace(/\/$/, ""), "Player honors"]);
    }
    if (aw && ss) {
      var has = (idx.have[aw.a[1].replace(/\/$/, "")] || []).indexOf(ss.s[0]) >= 0;
      top.push([ss.s[0] + " " + aw.a[0], has ? aw.a[1] + "#s-" + ss.s[0] : ss.s[1], has ? "Award, that season" : "Season"]);
    }
    if (top.length) groups.push(["Best match", top]);
    var pl = players(q, 8);
    if (!pl.length && rest && rest !== q) pl = players(rest, 8);
    if (pl.length) groups.push(["Players", pl.map(function (p) { return [p[0], p[1], p[3] ? p[3] + " honors" : ""]; })]);
    var al = idx.a.filter(function (a) {
      var toks = q.split(" ");
      return wordsMatch(a[2], toks) || a[3].some(function (x) { return x === q || (q.length > 1 && x.indexOf(q) === 0); });
    });
    if (aw && al.indexOf(aw.a) < 0) al.unshift(aw.a);
    if (al.length) groups.push(["Awards", al.slice(0, 6).map(function (a) { return [a[0], a[1], ""]; })]);
    var sl = ss ? [ss.s] : idx.s.filter(function (s) { return s[0].indexOf(q.replace(" ", "-")) === 0; }).slice(0, 5);
    if (sl.length) groups.push(["Seasons", sl.map(function (s) { return [s[0] + " season", s[1], ""]; })]);
    var tl = teams(q);
    if (!tl.length && rest && rest !== q) tl = teams(rest);
    if (tl.length) groups.push(["Teams", tl.map(function (t) { return [t[0], t[1], ""]; })]);
    return groups;
  }
  function render(groups, raw) {
    resBox.replaceChildren();
    links = []; sel = -1;
    if (!raw.trim()) { resBox.hidden = true; return; }
    if (!groups.length) {
      resBox.appendChild(el("p", "none", "No players, awards, seasons or teams match “" + raw.trim() + "”."));
    }
    groups.forEach(function (g, gi) {
      var h = el("h2", null, g[0]); h.id = "qg" + gi;
      var ul = el("ul"); ul.setAttribute("aria-labelledby", h.id);
      g[1].forEach(function (it) {
        var li = el("li"), a = el("a", null, it[0]);
        a.href = ROOT + it[1];
        if (it[2]) a.appendChild(el("small", null, it[2]));
        a.setAttribute("aria-selected", "false");
        li.appendChild(a); ul.appendChild(li); links.push(a);
      });
      resBox.appendChild(h); resBox.appendChild(ul);
    });
    resBox.hidden = false;
  }
  function mark(i) {
    links.forEach(function (a, j) { a.setAttribute("aria-selected", j === i ? "true" : "false"); });
    sel = i;
  }
  var timer;
  if (input && resBox) {
    var params = new URLSearchParams(location.search);
    input.addEventListener("focus", function () { load().catch(function () {}); }, { once: true });
    input.addEventListener("input", function () {
      clearTimeout(timer);
      timer = setTimeout(function () {
        var v = input.value;
        load().then(function () { render(search(v), v); }).catch(function () {
          resBox.replaceChildren(el("p", "none", "Search is unavailable right now."));
          resBox.hidden = false;
        });
      }, 80);
    });
    input.addEventListener("keydown", function (ev) {
      if (ev.key === "ArrowDown" && links.length) { ev.preventDefault(); mark((sel + 1) % links.length); }
      else if (ev.key === "ArrowUp" && links.length) { ev.preventDefault(); mark(sel <= 0 ? links.length - 1 : sel - 1); }
      else if (ev.key === "Enter") {
        ev.preventDefault();
        if (ev.isComposing || ev.keyCode === 229) return;       // IME confirming a character
        var a = links[sel >= 0 ? sel : 0];
        if (a) location.href = a.href;
      } else if (ev.key === "Escape") { input.value = ""; render([], ""); }
    });
    if (params.get("q")) {
      input.value = params.get("q");
      load().then(function () { render(search(input.value), input.value); }).catch(function () {});
    }
  }

  /* ---- Season time machine (home): Previous / Next / Random swap the season in place from
     assets/seasons.json. Without JS the buttons are plain links to season pages. ---- */
  var tmBody = document.getElementById("tm-body");
  if (tmBody) {
    var tmData = null, tmIdx = -1, tmLoading = null;
    var tmPrev = document.getElementById("tm-prev"), tmNext = document.getElementById("tm-next");
    var tmRand = document.getElementById("tm-rand"), tmFull = document.getElementById("tm-full");
    var tmH = document.getElementById("tm-h");
    var tmLoad = function () {
      if (tmData) return Promise.resolve(tmData);
      if (!tmLoading) tmLoading = getJSON("assets/seasons.json").then(function (d) {
        tmData = d;
        var cur = tmBody.getAttribute("data-season");
        d.seasons.forEach(function (x, i) { if (x[0] === cur) tmIdx = i; });
        return d;
      });
      return tmLoading;
    };
    var tmPerson = function (pi, teams) {
      var p = tmData.players[pi], li = el("li");
      if (p[2]) {
        var ph = el("span", "ph"), img = el("img");
        img.src = IMG + encodeURIComponent(p[2]) + ".webp"; img.alt = ""; img.width = 32; img.height = 32; img.loading = "lazy";
        img.onerror = function () { ph.remove(); };
        ph.appendChild(img); li.appendChild(ph);
      }
      var w = el("span", "tmw"), a = el("a", "pn", p[1]);
      a.href = ROOT + "players/" + p[0] + "/";
      w.appendChild(a);
      if (teams.length) {
        var t = el("span", "wt");
        teams.forEach(function (tm, j) {
          if (j) t.appendChild(document.createTextNode(" / "));
          if (tm[1]) { var ta = el("a", null, tm[0]); ta.href = ROOT + "teams/" + tm[1] + "/"; t.appendChild(ta); }
          else t.appendChild(document.createTextNode(tm[0]));
        });
        w.appendChild(document.createTextNode(" "));
        w.appendChild(t);
      }
      li.appendChild(w);
      return li;
    };
    var tmCell = function (people) {
      var td = el("td");
      if (people.length) {
        var ul = el("ul", "tmp");
        people.forEach(function (x) { ul.appendChild(tmPerson(x[0], x[1])); });
        td.appendChild(ul);
      }
      return td;
    };
    var tmShow = function (i) {
      var se = tmData.seasons[i], lab = se[0], frag = document.createDocumentFragment();
      tmIdx = i;
      if (!se[1].length) {
        var tr0 = el("tr"), td0 = el("td", "l tmnone", tmData.none || "");
        td0.colSpan = 3; tr0.appendChild(td0); frag.appendChild(tr0);
      }
      se[1].forEach(function (r) {
        var tr = el("tr"), th = el("th", "l"), a = el("a", null, r[0]);
        th.scope = "row";
        a.href = ROOT + r[1] + "/#s-" + lab;
        th.appendChild(a); tr.appendChild(th);
        tr.appendChild(tmCell(r[2])); tr.appendChild(tmCell(r[3]));
        frag.appendChild(tr);
      });
      tmBody.replaceChildren(frag);
      tmBody.setAttribute("data-season", lab);
      tmH.textContent = lab;
      tmFull.href = ROOT + "seasons/" + lab + "/";
      tmPrev.hidden = i === 0;
      tmNext.hidden = i === tmData.seasons.length - 1;
      if (i > 0) tmPrev.href = ROOT + "seasons/" + tmData.seasons[i - 1][0] + "/";
      if (i < tmData.seasons.length - 1) tmNext.href = ROOT + "seasons/" + tmData.seasons[i + 1][0] + "/";
    };
    var bind = function (a, step) {
      if (!a) return;
      a.addEventListener("click", function (ev) {
        var href = a.href;
        ev.preventDefault();
        tmLoad().then(function (d) {
          var n = d.seasons.length, i;
          if (step === "rand") {
            do { i = Math.floor(Math.random() * n); } while (n > 1 && i === tmIdx);
          } else i = Math.min(n - 1, Math.max(0, tmIdx + step));
          tmShow(i);
        }).catch(function () { location.href = href; });
      });
    };
    bind(tmPrev, -1); bind(tmNext, 1); bind(tmRand, "rand");
    /* every page load opens on a random season; the HTML keeps the latest one for no-JS visitors and search */
    tmH.removeAttribute("aria-live");
    tmLoad().then(function (d) {
      tmShow(Math.floor(Math.random() * d.seasons.length));
      tmH.setAttribute("aria-live", "polite");
    }).catch(function () { tmH.setAttribute("aria-live", "polite"); });
  }

  /* ---- Sortable leaderboards: a button in each header, aria-sort kept in step, desc/asc toggle.
     Without JS the table is already in Total order. Ties keep the original (Total) order. ---- */
  [].forEach.call(document.querySelectorAll("table.sortable"), function (tbl) {
    var ths = [].slice.call(tbl.tHead.rows[0].cells), body = tbl.tBodies[0];
    [].forEach.call(body.rows, function (tr, i) { tr.setAttribute("data-i", i); });
    ths.forEach(function (th, col) {
      var b = th.querySelector("button");
      if (!b) return;
      b.addEventListener("click", function () {
        var cur = th.getAttribute("aria-sort");
        var dir = cur === "descending" ? "ascending" : cur === "ascending" ? "descending" : (th.getAttribute("data-first") || "descending");
        ths.forEach(function (h) { if (h !== th && h.querySelector("button")) h.setAttribute("aria-sort", "none"); });
        th.setAttribute("aria-sort", dir);
        var text = th.getAttribute("data-type") === "text";
        var rows = [].slice.call(body.rows);
        rows.sort(function (a, z) {
          var x = a.cells[col].getAttribute("data-v"), y = z.cells[col].getAttribute("data-v");
          var c = text ? x.localeCompare(y) : (+x) - (+y);
          if (dir === "descending") c = -c;
          return c || (+a.getAttribute("data-i")) - (+z.getAttribute("data-i"));
        });
        var f = document.createDocumentFragment();
        rows.forEach(function (r) { f.appendChild(r); });
        body.appendChild(f);
      });
    });
  });

  /* ---- Career accolade leaders: view + filters in the URL (?view=, ?filter=) ---- */
  var lead = document.getElementById("lead-body");
  if (!lead) return;
  var DEF_VIEW = "retro", DEF_CATS = ["major", "team", "playoff"];
  var data = null;
  var viewBtns = [].slice.call(document.querySelectorAll(".tg[data-view]"));
  var catBtns = [].slice.call(document.querySelectorAll(".tg[data-cat]"));
  function state() {
    var p = new URLSearchParams(location.search);
    var v = p.get("view");
    if (["official", "retro", "gains"].indexOf(v) < 0) v = DEF_VIEW;
    var f = p.get("filter");
    var cats = f ? f.split(",").filter(function (c) { return ["major", "team", "playoff", "weekly"].indexOf(c) >= 0; }) : DEF_CATS.slice();
    if (!cats.length) cats = DEF_CATS.slice();
    return { view: v, cats: cats };
  }
  function urlFor(st) {
    var p = new URLSearchParams(location.search);
    p.delete("view"); p.delete("filter");
    if (st.view !== DEF_VIEW) p.set("view", st.view);
    var c = st.cats.slice().sort().join(","), d = DEF_CATS.slice().sort().join(",");
    if (c !== d) p.set("filter", st.cats.join(","));
    var s = p.toString().replace(/%2C/gi, ",");
    return location.pathname + (s ? "?" + s : "") + location.hash;
  }
  function rankLabels(vals) {
    var cnt = {};
    vals.forEach(function (v) { cnt[v] = (cnt[v] || 0) + 1; });
    return vals.map(function (v) { var r = vals.indexOf(v) + 1; return cnt[v] > 1 ? "T-" + r : String(r); });
  }
  /* bars: top 15 (more on ties), one bar split Official (darker) / Retro (lighter), total at the end */
  var barList = document.getElementById("lead-bars");
  function drawBars(st, rows) {
    if (!barList) return;
    var top = rows.length ? rows[0].t : 1;
    var ranks = rankLabels(rows.map(function (r) { return r.t; }));
    var frag = document.createDocumentFragment();
    rows.forEach(function (r, i) {
      var li = el("li", "bar");
      li.appendChild(el("span", "brk", ranks[i]));
      if (r.p[2]) {
        var ph = el("span", "ph"), img = el("img");
        ph.style.setProperty("--s", "40px");
        img.src = IMG + encodeURIComponent(r.p[2]) + ".webp"; img.alt = ""; img.width = 40; img.height = 40; img.loading = "lazy";
        img.onerror = function () { ph.remove(); };
        ph.appendChild(img); li.appendChild(ph);
      }
      var main = el("div", "bmain"), a = el("a", "pn", r.p[1]);
      a.href = ROOT + "players/" + r.p[0] + "/";
      main.appendChild(a);
      var off = st.view === "gains" ? 0 : r.nba, ret = st.view === "official" ? 0 : r.t - (st.view === "gains" ? 0 : r.nba);
      var tr = el("span", "btrack"), words = [];
      if (off) { var s1 = el("span", "bo"); s1.style.width = (off / top * 100).toFixed(2) + "%"; tr.appendChild(s1); words.push(off + " official"); }
      if (ret) { var s2 = el("span", "br"); s2.style.width = (ret / top * 100).toFixed(2) + "%"; tr.appendChild(s2); words.push(ret + " Retro"); }
      tr.setAttribute("role", "img"); tr.setAttribute("aria-label", words.join(", "));
      main.appendChild(tr);
      li.appendChild(main);
      li.appendChild(el("span", "btot", String(r.t)));
      frag.appendChild(li);
    });
    barList.replaceChildren(frag);
  }
  function draw(st) {
    viewBtns.forEach(function (b) { b.setAttribute("aria-pressed", b.dataset.view === st.view ? "true" : "false"); });
    catBtns.forEach(function (b) { b.setAttribute("aria-pressed", st.cats.indexOf(b.dataset.cat) >= 0 ? "true" : "false"); });
    var col = document.getElementById("lead-col");
    if (col) col.textContent = { official: "Official", retro: "Official + Retro", gains: "Retro gains" }[st.view];
    if (!data) return;
    var rows = [];
    data.players.forEach(function (p) {
      var nba = 0, retro = 0, parts = [], by = {};
      Object.keys(p[3]).forEach(function (i) {
        var aw = data.awards[+i];
        if (st.cats.indexOf(aw[2]) < 0) return;
        var c = p[3][i];
        nba += c[0]; retro += c[1];
        var n = st.view === "official" ? c[0] : st.view === "gains" ? c[1] : c[0] + c[1];
        if (n) { parts.push([+i, n, aw]); by[+i] = n; }
      });
      var t = st.view === "official" ? nba : st.view === "gains" ? retro : nba + retro;
      if (t > 0) rows.push({ t: t, nba: nba, p: p, parts: parts, by: by });
    });
    rows.sort(function (a, b) {
      return b.t - a.t || b.nba - a.nba || (a.p[1] < b.p[1] ? -1 : a.p[1] > b.p[1] ? 1 : 0);
    });
    drawBars(st, rows.length > 15 ? rows.filter(function (r) { return r.t >= rows[14].t; }) : rows);
    rows = rows.slice(0, 50);
    var ranks = rankLabels(rows.map(function (r) { return r.t; }));
    var frag = document.createDocumentFragment();
    rows.forEach(function (r, i) {
      var tr = el("tr");
      tr.appendChild(el("td", "rk", ranks[i]));
      var td = el("td", "l");
      if (r.p[2]) {
        var ph = el("span", "ph");
        var img = el("img"); img.src = IMG + encodeURIComponent(r.p[2]) + ".webp"; img.alt = "";
        img.width = 32; img.height = 32; img.loading = "lazy";
        img.onerror = function () { ph.remove(); };
        ph.appendChild(img); td.appendChild(ph);
      }
      var a = el("a", "pn", r.p[1]); a.href = ROOT + "players/" + r.p[0] + "/";
      td.appendChild(a);
      // at most 3 headline honors on one line; the full breakdown behind "All honors"
      var head = [];
      (data.head || []).forEach(function (h) {
        if (head.length >= 3) return;
        var n = 0;
        h[1].forEach(function (i) { n += r.by[i] || 0; });
        if (n) head.push(n + " " + h[0]);
      });
      var det = el("details", "ah"), sum = el("summary");
      sum.appendChild(el("span", "hd", head.join(" · ")));
      sum.appendChild(el("span", "ahl", "All honors"));
      det.appendChild(sum);
      var sm = el("p", "bd");
      r.parts.sort(function (x, y) { return x[0] - y[0]; }).forEach(function (pt, j) {
        if (j) sm.appendChild(document.createTextNode(" · "));
        var l = el("a", null, pt[1] + " " + pt[2][1]);
        l.href = ROOT + "players/" + r.p[0] + "/#a-" + pt[2][0];
        sm.appendChild(l);
      });
      det.appendChild(sm);
      td.appendChild(det);
      tr.appendChild(td);
      tr.appendChild(el("td", "tot", String(r.t)));
      frag.appendChild(tr);
    });
    lead.replaceChildren(frag);
  }
  function ensure(st) {
    draw(st);
    if (data) return;
    getJSON("assets/leaders.json").then(function (d) { data = d; draw(state()); }).catch(function () {
      var note = document.getElementById("lead-scope");
      if (note) note.textContent = "Couldn't load the other views. Reload the page to try again; the table shows official + Retro honors.";
    });
  }
  function go(st) {
    history.pushState(st, "", urlFor(st));
    ensure(st);
  }
  viewBtns.forEach(function (b) {
    b.addEventListener("click", function () { var st = state(); st.view = b.dataset.view; go(st); });
  });
  catBtns.forEach(function (b) {
    b.addEventListener("click", function () {
      var st = state(), i = st.cats.indexOf(b.dataset.cat);
      if (i >= 0) { if (st.cats.length > 1) st.cats.splice(i, 1); } else st.cats.push(b.dataset.cat);
      go(st);
    });
  });
  window.addEventListener("popstate", function () { ensure(state()); });
  var st0 = state();
  if (st0.view !== DEF_VIEW || st0.cats.slice().sort().join() !== DEF_CATS.slice().sort().join()) ensure(st0);
})();
