/* Goju Tech Talk section of goju.dev: the endless episode grid, search and filters, and the episode player.
   Pages are built by tools/build_gtt.py; this script only adds behaviour on top of the static HTML. */
(() => {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const root = document.documentElement;
  const setHH = () => { const h = $("header.top"); if (h) root.style.setProperty("--hh", h.offsetHeight + "px"); };
  setHH();
  addEventListener("resize", setHH);

  // YouTube answers a missing HD thumbnail (hq720) with a small grey 4:3 placeholder and status 404,
  // which browsers draw instead of firing "error". Swap any such image for the standard thumbnail.
  const fixThumb = img => {
    if (!img || img.tagName !== "IMG" || !/\/hq720\.jpg/.test(img.currentSrc || "")) return;
    if (img.naturalWidth && img.naturalHeight / img.naturalWidth > 0.7) {
      img.removeAttribute("srcset");
      img.src = img.currentSrc.replace(/\/hq720\.jpg.*$/, "/hqdefault.jpg");
    }
  };
  document.addEventListener("load", e => fixThumb(e.target), true);
  for (const img of document.images) if (img.complete) fixThumb(img);

  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const AP = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."];
  const KIND = {v: "video", l: "live", m: "members"};
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const esc = s => String(s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const pad = n => String(n).padStart(2, "0");
  const fmtDate = d => { const [y, m, dd] = d.split("-").map(Number); return `${AP[m - 1]} ${dd}, ${y}`; };
  const fmtDur = s => { const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60; return h ? `${h}:${pad(m)}:${pad(x)}` : `${m}:${pad(x)}`; };
  const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
  const norm = s => String(s).toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[\u2018\u2019]/g, "'").replace(/[\u201c\u201d]/g, '"');
  const reEsc = s => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const typing = el => !!el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT" || el.isContentEditable);

  /* ---------- back to top, quick prefetch, "/" to search ---------- */
  const up = document.createElement("button");
  up.type = "button"; up.className = "totop"; up.setAttribute("aria-label", "Back to top"); up.textContent = "↑";
  document.body.appendChild(up);
  up.addEventListener("click", () => scrollTo({top: 0, behavior: reduce ? "auto" : "smooth"}));
  let ticking = false;
  addEventListener("scroll", () => {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(() => { up.classList.toggle("on", scrollY > 1400); ticking = false; });
  }, {passive: true});
  document.addEventListener("pointerover", e => {
    const a = e.target.closest && e.target.closest('a[href^="/gtt/"]');
    if (!a || a.dataset.pf || a.target) return;
    a.dataset.pf = "1";
    const l = document.createElement("link");
    l.rel = "prefetch"; l.href = a.href;
    document.head.appendChild(l);
  }, {passive: true});
  addEventListener("keydown", e => {
    if (e.key !== "/" || e.metaKey || e.ctrlKey || e.altKey || typing(document.activeElement)) return;
    const q = $("#q") || $(".gbar-q input");
    if (q) { e.preventDefault(); q.focus(); q.select(); }
  });

  /* ---------- cards, built the same way as tools/build_gtt.py builds them ---------- */
  const SIZES = "(max-width: 700px) 92vw, 360px";
  const hl = (text, terms) => {
    if (!terms.length) return esc(text);
    const re = new RegExp("(" + terms.slice().sort((a, b) => b.length - a.length).map(reEsc).join("|") + ")", "gi");
    return String(text).split(re).map((p, i) => (i % 2 ? `<mark>${esc(p)}</mark>` : esc(p))).join("");
  };
  const card = (e, terms) => {
    const b = `https://i.ytimg.com/vi/${e.id}/`;
    const srcset = e.sd ? `${b}mqdefault.jpg 320w, ${b}hqdefault.jpg 480w` : `${b}mqdefault.jpg 320w, ${b}hqdefault.jpg 480w, ${b}hq720.jpg 1280w`;
    const onerr = e.sd ? "" : ` onerror="this.onerror=null;this.removeAttribute('srcset');this.src='${b}hqdefault.jpg'"`;
    const ks = (e.k === "l" ? '<span class="ep-k ep-live">Live</span>' : "") + (e.k === "m" ? '<span class="ep-k ep-mem">Members</span>' : "")
      + (e.n ? '<span class="ep-k ep-deep">Deep dive</span>' : "");
    return `<article class="ep"><div class="ep-th"><img src="${b}hqdefault.jpg" srcset="${srcset}" sizes="${SIZES}" width="480" height="270" alt="" loading="lazy" decoding="async"${onerr}>`
      + `<span class="ep-len">${fmtDur(e.s)}</span>${ks ? `<span class="ep-ks">${ks}</span>` : ""}</div>`
      + `<div class="ep-b"><h3 class="ep-t"><a href="/gtt/v/${e.id}/">${hl(e.t, terms)}</a></h3><p class="ep-s">${hl(e.w, terms)}</p>`
      + `<p class="ep-m"><time datetime="${e.d}">${fmtDate(e.d)}</time><a class="ep-yt" href="https://www.youtube.com/watch?v=${e.id}" target="_blank" rel="noopener" aria-label="Watch on YouTube: ${esc(e.t)}">YouTube ↗</a></p></div></article>`;
  };
  const heading = (y, m, n, yearPage) => `<h2 class="mo" id="${yearPage ? `m-${pad(m)}` : `m-${y}-${pad(m)}`}">${yearPage ? MONTHS[m - 1] : `${MONTHS[m - 1]} ${y}`} <small>${plural(n, "episode")}</small></h2>`;

  /* ---------- list pages: /gtt/ and /gtt/<year>/ ---------- */
  const cfgEl = $("#gtt-cfg");
  if (cfgEl) listPage(JSON.parse(cfgEl.textContent));

  function listPage(cfg) {
    const grid = $("#grid"), moreWrap = $("#more-wrap"), more = $("#more"), count = $("#count"), q = $("#q"), sortBtn = $("#sort");
    const segBtns = $$(".seg button"), monthBtns = $$(".months button");
    const yearPage = cfg.mode === "year";
    const BATCH = 24;
    const p = new URLSearchParams(location.search);
    const state = {
      q: (p.get("q") || "").trim(),
      kind: ["video", "live", "members"].includes(p.get("type")) ? p.get("type") : "",
      sort: p.get("sort") === "old" ? "old" : "new",
    };
    let all = null, list = [], counts = new Map(), shown = cfg.pre, lastKey = null, terms = [];
    const isDefault = () => !state.q && !state.kind && state.sort === "new";
    const label = k => ({video: "videos", live: "live streams", members: "members only"}[k]);

    const nav = performance.getEntriesByType ? performance.getEntriesByType("navigation")[0] : null;
    const storeKey = "gtt:" + location.pathname;
    let saved = null;
    try {
      if (nav && nav.type === "back_forward") saved = JSON.parse(sessionStorage.getItem(storeKey) || "null");
      if (saved && saved.s !== location.search) saved = null;
    } catch (e) { saved = null; }
    if (saved && "scrollRestoration" in history) history.scrollRestoration = "manual";
    addEventListener("pagehide", () => {
      try { sessionStorage.setItem(storeKey, JSON.stringify({shown, y: scrollY, s: location.search})); } catch (e) { /* storage unavailable */ }
    });

    const syncControls = () => {
      q.value = state.q;
      segBtns.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.k === state.kind)));
      sortBtn.textContent = state.sort === "old" ? "Oldest first" : "Newest first";
      sortBtn.setAttribute("aria-label", `Sort order: ${sortBtn.textContent}. Click to switch.`);
    };
    syncControls();
    more.disabled = true;
    if (!isDefault()) grid.style.opacity = ".35";

    function compute() {
      terms = norm(state.q).split(/\s+/).filter(Boolean);
      list = all.filter(e => (!state.kind || e.kind === state.kind) && terms.every(t => e.h.includes(t)));
      if (state.sort === "old") list = list.slice().reverse();
      counts = new Map();
      list.forEach(e => counts.set(e.key, (counts.get(e.key) || 0) + 1));
    }
    function renderNext(n) {
      const end = Math.min(list.length, shown + n);
      let out = "";
      for (let i = shown; i < end; i++) {
        const e = list[i];
        if (e.key !== lastKey) { out += heading(e.y, e.m, counts.get(e.key), yearPage); lastKey = e.key; }
        out += card(e, terms);
      }
      if (out) grid.insertAdjacentHTML("beforeend", out);
      shown = end;
      moreWrap.hidden = shown >= list.length;
    }
    function updateCount() {
      const scope = yearPage ? ` in ${cfg.year}` : "";
      if (!state.q && !state.kind) count.textContent = plural(list.length, "episode") + scope;
      else count.textContent = `${plural(list.length, "result")}${state.q ? ` for “${state.q}”` : ""}${state.kind ? ` · ${label(state.kind)}` : ""}${scope}`;
    }
    function updateMonths() {
      const has = new Set(list.map(e => e.m));
      monthBtns.forEach(b => { b.disabled = !has.has(+b.dataset.m); });
    }
    function syncURL() {
      const u = new URLSearchParams();
      if (state.q) u.set("q", state.q);
      if (state.kind) u.set("type", state.kind);
      if (state.sort === "old") u.set("sort", "old");
      history.replaceState(null, "", location.pathname + (u.toString() ? "?" + u : ""));
    }
    function toGrid() {
      const tb = $("#tb");
      const off = (parseFloat(getComputedStyle(root).getPropertyValue("--hh")) || 64)
        + (tb && getComputedStyle(tb).position === "sticky" ? tb.offsetHeight : 0) + 14;
      const y = grid.getBoundingClientRect().top + scrollY - off;
      if (scrollY > y) scrollTo(0, y);
    }
    function fill() {
      if (yearPage) return;
      requestAnimationFrame(() => {
        if (shown < list.length && moreWrap.getBoundingClientRect().top < innerHeight + 1400) { renderNext(BATCH); fill(); }
      });
    }
    function apply(user) {
      compute();
      grid.innerHTML = "";
      grid.style.opacity = "";
      shown = 0; lastKey = null;
      if (!list.length) {
        grid.innerHTML = `<div class="empty"><p>No episodes match${state.q ? ` “${esc(state.q)}”` : ""}${state.kind ? ` in ${label(state.kind)}` : ""}.</p>`
          + '<button type="button" class="gbtn" id="clear">Clear search and filters</button></div>';
        $("#clear").addEventListener("click", () => { state.q = ""; state.kind = ""; syncControls(); apply(true); q.focus(); });
        moreWrap.hidden = true;
      } else {
        renderNext(yearPage ? list.length : BATCH);
      }
      updateCount();
      updateMonths();
      if (user) { syncURL(); toGrid(); }
      fill();
    }

    let timer;
    q.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(() => { state.q = q.value.trim(); if (all) apply(true); }, 140);
    });
    q.addEventListener("keydown", e => {
      if (e.key === "Escape" && q.value) { e.preventDefault(); q.value = ""; state.q = ""; if (all) apply(true); }
      if (e.key === "Enter") e.preventDefault();
    });
    segBtns.forEach(b => b.addEventListener("click", () => { state.kind = b.dataset.k; syncControls(); if (all) apply(true); }));
    sortBtn.addEventListener("click", () => { state.sort = state.sort === "new" ? "old" : "new"; syncControls(); if (all) apply(true); });
    monthBtns.forEach(b => b.addEventListener("click", () => {
      const h = $(`#m-${pad(+b.dataset.m)}`);
      if (!h) return;
      const far = Math.abs(h.getBoundingClientRect().top) > innerHeight * 2.5;
      h.scrollIntoView({behavior: reduce || far ? "auto" : "smooth", block: "start"});
    }));
    more.addEventListener("click", () => { if (all) { renderNext(BATCH); fill(); } });
    if ("IntersectionObserver" in window && !yearPage) {
      new IntersectionObserver(es => {
        if (all && es.some(x => x.isIntersecting) && shown < list.length) { renderNext(BATCH); fill(); }
      }, {rootMargin: "0px 0px 1400px 0px"}).observe(moreWrap);
    }

    fetch(cfg.catalog).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(rows => {
      all = rows.map(([id, d, s, k, t, w, sd, n]) => {
        const y = +d.slice(0, 4), m = +d.slice(5, 7);
        return {id, d, s, k, kind: KIND[k], t, w, sd, n, y, m, key: y * 100 + m,
          h: norm(`${t} ${w} ${k === "l" ? "live stream" : k === "m" ? "members only" : "video"} ${MONTHS[m - 1]} ${y}`)};
      });
      if (yearPage) all = all.filter(e => e.y === cfg.year);
      more.disabled = false;
      if (!isDefault() || saved) {
        apply(false);
      } else {
        compute();
        shown = Math.min(cfg.pre, list.length);
        lastKey = shown ? list[shown - 1].key : null;
        moreWrap.hidden = shown >= list.length;
        updateCount();
        updateMonths();
        fill();
      }
      if (saved) {
        if (saved.shown > shown) renderNext(saved.shown - shown);
        requestAnimationFrame(() => scrollTo(0, saved.y));
      }
    }).catch(() => {
      grid.style.opacity = "";
      more.disabled = false;
      moreWrap.hidden = true;
      count.textContent += " · search is unavailable right now";
    });
  }

  /* ---------- episode pages: /gtt/v/<id>/ ---------- */
  const player = $(".player[data-id]");
  if (player || $(".epi")) episodePage();

  function episodePage() {
    const play = (t = 0) => {
      if (!player) return;
      const src = `https://www.youtube-nocookie.com/embed/${player.dataset.id}?autoplay=1&rel=0&playsinline=1${t ? `&start=${t}` : ""}`;
      const f = $("iframe", player);
      if (f) f.src = src;
      else player.innerHTML = `<iframe src="${src}" title="${esc(player.dataset.title)}" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe>`;
      if (t) player.scrollIntoView({behavior: reduce ? "auto" : "smooth", block: "center"});
    };
    const btn = player && $(".play", player);
    if (btn) btn.addEventListener("click", () => play(0));
    $$("button[data-t]").forEach(b => b.addEventListener("click", () => play(+b.dataset.t)));
    const share = $("#share");
    if (share) share.addEventListener("click", async () => {
      const url = share.dataset.url;
      if (navigator.share) {
        try { await navigator.share({title: document.title, url}); return; } catch (e) { if (e && e.name === "AbortError") return; }
      }
      try { await navigator.clipboard.writeText(url); share.textContent = "Link copied"; } catch (e) { share.textContent = url; }
      setTimeout(() => { share.textContent = "Share"; }, 2400);
    });
    addEventListener("keydown", e => {
      if (e.metaKey || e.ctrlKey || e.altKey || e.shiftKey || typing(document.activeElement)) return;
      const a = $(`.epi-nav a[data-key="${e.key}"]`);
      if (a) location.href = a.href;
    });
  }
})();
