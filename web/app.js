/* CoursePilot front end. Vanilla JS, no build step. */
(() => {
"use strict";

// ---------------------------------------------------------------- storage
const store = {
  get(k, d, s = localStorage) { try { const v = s.getItem(k); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v, s = localStorage) { try { s.setItem(k, JSON.stringify(v)); } catch { /* private mode */ } },
};
const DEFAULT_PROFILE = { query: "", interests: {}, goal: "industry", program: "BS CS", year: 4,
  workload: "balanced", style: 0.5, challenge: "balanced" };
const S = {
  cat: null, byCode: {}, img: {}, imgStatus: "idle", rec: null, inflight: null, evalData: null,
  detail: {}, heroIdx: 0, heroTimer: null, draft: null,
  transcript: store.get("cp.transcript", []),
  profile: Object.assign({}, DEFAULT_PROFILE, store.get("cp.profile", {})),
  ratings: store.get("cp.ratings", {}),
  watch: store.get("cp.watch", []),
  recent: store.get("cp.recent", [], sessionStorage),
  weights: store.get("cp.weights", null),
};
const save = () => {
  store.set("cp.transcript", S.transcript); store.set("cp.profile", S.profile);
  store.set("cp.ratings", S.ratings); store.set("cp.watch", S.watch);
  store.set("cp.recent", S.recent, sessionStorage); store.set("cp.weights", S.weights);
};

// ---------------------------------------------------------------- helpers
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const hash = (s) => { let h = 2166136261; for (const ch of s) { h ^= ch.charCodeAt(0); h = Math.imul(h, 16777619); } return h >>> 0; };
const fmt1 = (x) => (x == null || isNaN(x) ? "—" : Number(x).toFixed(1));
const fmtK = (n) => (n >= 1000 ? (n / 1000).toFixed(1) + "K" : String(n));
const cap = (s) => s.replace(/\b\w/g, (c) => c.toUpperCase());
const gradeClass = (p) => (p >= 3.5 ? "g-hi" : p >= 2.67 ? "g-mid" : "g-lo");
const ICON = {
  star: '<svg viewBox="0 0 24 24"><path d="M12 17.27L18.18 21l-1.64-7.03L22 9.24l-7.19-.61L12 2 9.19 8.63 2 9.24l5.46 4.73L5.82 21z"/></svg>',
  starO: '<svg viewBox="0 0 24 24"><path d="M22 9.24l-7.19-.62L12 2 9.19 8.63 2 9.24l5.46 4.73L5.82 21 12 17.27 18.18 21l-1.63-7.03L22 9.24zM12 15.4l-3.76 2.27 1-4.28-3.32-2.88 4.38-.38L12 6.1l1.71 4.04 4.38.38-3.32 2.88 1 4.28L12 15.4z"/></svg>',
  play: '<svg viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></svg>',
  info: '<svg viewBox="0 0 24 24"><path d="M11 7h2v2h-2zm0 4h2v6h-2zm1-9C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm0 18c-4.41 0-8-3.59-8-8s3.59-8 8-8 8 3.59 8 8-3.59 8-8 8z"/></svg>',
  upload: '<svg viewBox="0 0 24 24"><path d="M19.35 10.04A7.49 7.49 0 0 0 12 4C9.11 4 6.6 5.64 5.35 8.04A5.994 5.994 0 0 0 0 14c0 3.31 2.69 6 6 6h13c2.76 0 5-2.24 5-5 0-2.64-2.05-4.78-4.65-4.96zM14 13v4h-4v-4H7l5-5 5 5h-3z"/></svg>',
  heart: '<svg viewBox="0 0 24 24"><path d="M12 20.3l-1.3-1.2C6 14.9 3 12.2 3 8.9 3 6.2 5.1 4.2 7.7 4.2c1.6 0 3.2.8 4.3 2 1.1-1.2 2.7-2 4.3-2C18.9 4.2 21 6.2 21 8.9c0 3.3-3 6-7.7 10.2L12 20.3z"/></svg>',
};
const saveBtn = (code, extra = "") => { const on = S.watch.includes(code); return `<button class="save ${on ? "on" : ""} ${extra}" data-watch="${code}" aria-label="${on ? "Remove from saved" : "Save course"}" title="${on ? "Saved" : "Save"}">${ICON.heart}</button>`; };
const toast = (msg) => { const t = $("#toast"); t.textContent = msg; t.classList.add("show"); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove("show"), 2200); };

async function api(path, body, opts = {}) {
  const init = body === undefined ? {} : body instanceof FormData ? { method: "POST", body } :
    { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const r = await fetch(path, Object.assign(init, opts));
  if (!r.ok) { let d = r.statusText; try { d = (await r.json()).detail || d; } catch {} throw new Error(typeof d === "string" ? d : JSON.stringify(d)); }
  return r.json();
}
const studentBody = (extra = {}) => Object.assign({ transcript: S.transcript, profile: S.profile, ratings: S.ratings,
  recent: S.recent, weights: S.weights || {}, k: 20 }, extra);

// ---------------------------------------------------------------- images
const TAG_HUE = {};
function svgPoster(code, w = 640, h = 400) {
  const c = S.byCode[code] || { title: code, tags: [] };
  const hue = TAG_HUE[c.tags?.[0]] ?? hash(code) % 360;
  const words = c.title.replace(/\(.*?\)/g, "").split(/\s+/); const lines = []; let cur = "";
  for (const w0 of words) { if ((cur + " " + w0).trim().length > 14) { lines.push(cur.trim()); cur = w0; } else cur += " " + w0; }
  if (cur.trim()) lines.push(cur.trim());
  const fs = Math.round(h / 11);
  const text = lines.slice(0, 3).map((l, i) => `<text x="32" y="${h * 0.62 + i * fs * 1.2 - (Math.min(lines.length, 3) - 1) * fs * 0.6}" font-size="${fs}" font-weight="700" fill="#fff" font-family="Plus Jakarta Sans,Arial">${esc(l)}</text>`).join("");
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="hsl(${hue},55%,40%)"/><stop offset="1" stop-color="hsl(${(hue + 40) % 360},60%,16%)"/></linearGradient></defs><rect width="100%" height="100%" fill="url(#g)"/><circle cx="${w * 0.85}" cy="${h * 0.2}" r="${h * 0.55}" fill="rgba(255,255,255,.07)"/><circle cx="${w * 0.1}" cy="${h * 0.95}" r="${h * 0.35}" fill="rgba(255,255,255,.05)"/><text x="32" y="${h * 0.2}" font-size="${Math.round(fs * 0.55)}" font-weight="700" fill="#7fe3d6" font-family="Plus Jakarta Sans,Arial" letter-spacing="2">${esc(code)}</text>${text}<text x="32" y="${h - 28}" font-size="${Math.round(fs * 0.45)}" fill="rgba(255,255,255,.75)" font-family="Plus Jakarta Sans,Arial">${esc((c.tags || []).slice(0, 2).join(" · "))}</text></svg>`;
  return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
}
function imgUrl(code, kind) {
  const live = S.img[code];
  // Banners use the full-size version of the course's most relevant photo.
  if (live) return kind === "backdrop" || kind === "poster_full" ? live.poster_full : live.poster;
  return kind === "backdrop" ? `https://picsum.photos/seed/cp-${code}/1280/720` : `https://picsum.photos/seed/cp-${code}/640/400`;
}
function img(code, kind = "poster", attrs = "") {
  return `<img src="${esc(imgUrl(code, kind))}" data-code="${esc(code)}" data-kind="${kind}" data-step="0" loading="lazy" alt="" ${attrs}>`;
}
window.__imgFail = (el) => {
  const step = +el.dataset.step; const code = el.dataset.code; const kind = el.dataset.kind;
  el.dataset.step = step + 1;
  if (step === 0 && S.img[code]) el.src = kind === "backdrop" ? `https://picsum.photos/seed/cp-${code}/1280/720` : `https://picsum.photos/seed/cp-${code}/640/400`;
  else el.src = kind === "backdrop" ? svgPoster(code, 1280, 720) : svgPoster(code);
};
document.addEventListener("error", (e) => { const t = e.target; if (t.tagName === "IMG" && t.dataset.code && +t.dataset.step < 2) window.__imgFail(t); }, true);

async function pollImages() {
  try {
    const r = await api("/api/images");
    const before = Object.keys(S.img).length;
    S.img = r.images; S.imgStatus = r.status;
    if (Object.keys(S.img).length !== before) refreshImages();
    if (r.status === "resolving" || r.status === "idle") setTimeout(pollImages, 3000);
  } catch { setTimeout(pollImages, 8000); }
}
function refreshImages() {
  $$("img[data-code]").forEach((el) => { if (S.img[el.dataset.code] && el.dataset.live !== "1") { el.dataset.live = "1"; el.dataset.step = "0"; el.src = imgUrl(el.dataset.code, el.dataset.kind); } });
  $$("[data-bg]").forEach((el) => { el.style.backgroundImage = `url("${imgUrl(el.dataset.bg, "backdrop")}")`; });
}

// ---------------------------------------------------------------- recommendations
let refreshTimer = null;
function refresh(delay = 0) {
  clearTimeout(refreshTimer);
  return new Promise((res) => {
    refreshTimer = setTimeout(async () => {
      const p = api("/api/recommend", studentBody());
      S.inflight = p;
      try { const r = await p; if (S.inflight === p) { S.rec = r; render(true); } }
      catch (e) { toast("Could not refresh recommendations: " + e.message); }
      res();
    }, delay);
  });
}
const R = (code) => S.rec?.courses?.[code];
const engine = (k) => S.cat.engines.find((e) => e.key === k);

// ---------------------------------------------------------------- components
function card(code, o = {}) {
  const c = S.byCode[code]; if (!c) return "";
  const m = c.meta, r = R(code), mine = S.ratings[code];
  const g = r?.grade, elec = c.category === "elective";
  const why = o.why ?? (r ? (o.engine === "hybrid" ? topReason(code) : o.engine ? r.reasons[o.engine] : "") : "");
  return `<div class="card">
    <a class="art" href="#/course/${code}">${img(code)}
      ${g && elec ? `<span class="gbadge ${gradeClass(g.points)}" title="Your predicted grade">${g.letter}</span>` : ""}
      ${r && !r.eligible && elec ? `<span class="lock-tag" title="${esc(r.lock_reason)}">${r.lock_reason === "Already completed" ? "✓ Completed" : "🔒 Prerequisites needed"}</span>` : ""}</a>
    ${saveBtn(code)}
    <div class="body">
      <div class="code">${o.rank ? `<span class="rank">#${o.rank}</span>` : ""}${esc(code)} · ${esc(cap(c.tags[0]))}</div>
      <a class="title" href="#/course/${code}">${esc(c.title)}</a>
      <div class="meta">${m.rating != null ? `<span><span class="score">${fmt1(m.rating)}</span>/10</span><span class="dot"></span><span>${fmtK(m.votes)} reviews</span>` : `<span>${esc(cap(c.category))} course</span>`}
        ${m.workload ? `<span class="dot"></span><span>~${m.workload}h/wk</span>` : ""}</div>
      ${r && elec ? `<div class="match"><div class="bar"><i style="width:${Math.round(r.hybrid * 100)}%"></i></div><span>${Math.round(r.hybrid * 100)}% match</span></div>` : ""}
      ${o.showWhy !== false && why ? `<div class="why">${esc(why)}</div>` : ""}
      <div class="actions">${elec ? `<button class="chipbtn ${mine ? "rated" : ""}" data-rate="${code}">${mine ? `Rated ${mine}/10` : "Rate"}</button>` : ""}<a class="chipbtn ghost" href="#/course/${code}">Details →</a></div>
    </div></div>`;
}
function shelf(title, sub, codes, o = {}) {
  if (!codes || !codes.length) return "";
  const id = "s" + hash(title + (o.engine || ""));
  return `<section class="section">
    <div class="shelf-head"><div class="ttl"><h3>${esc(title)}${o.pill ? `<span class="engine-pill">${esc(o.pill)}</span>` : ""}</h3>${sub ? `<p class="shelf-sub">${esc(sub)}</p>` : ""}</div>
      <a class="see-all" href="${o.href || "#/browse"}">See all</a></div>
    <div class="shelf"><button class="nav l" data-scroll="${id}" data-dir="-1" aria-label="Scroll left">‹</button>
      <div class="track" id="${id}">${codes.map((c, i) => card(c, Object.assign({}, o, { rank: o.ranked ? i + 1 : 0 }))).join("")}</div>
      <button class="nav r" data-scroll="${id}" data-dir="1" aria-label="Scroll right">›</button></div></section>`;
}
function listItem(code, i, extra = "") {
  const c = S.byCode[code], m = c.meta, r = R(code), g = r?.grade;
  return `<div class="list-item">${i != null ? `<span class="rk">${i}</span>` : ""}<a href="#/course/${code}">${img(code)}</a>
    <div class="grow"><a href="#/course/${code}"><b>${esc(c.title)}</b></a>
      <span>${esc(code)} · ${esc(c.tags.join(", "))}${m.workload ? ` · ~${m.workload} h/week` : ""}</span>
      <div class="chips" style="margin-top:4px">${m.rating != null ? `<span><b style="color:var(--text)">${fmt1(m.rating)}</b>/10 · ${fmtK(m.votes)} reviews</span>` : ""}
      ${g && c.category === "elective" ? `<span class="grade ${gradeClass(g.points)}">${g.letter}</span><span class="faint">range ${g.low}–${g.high}</span>` : ""}
      ${S.ratings[code] ? `<span style="color:var(--accent)">You rated ${S.ratings[code]}/10</span>` : ""}</div>${extra}</div>
    ${c.category === "elective" ? `<button class="chipbtn hide-sm" data-rate="${code}">${S.ratings[code] ? "Edit rating" : "Rate"}</button>` : ""}
    ${saveBtn(code, "inline")}</div>`;
}
const spinner = () => '<div class="spinner"></div>';

// ---------------------------------------------------------------- pages
function pageHome() {
  const rec = S.rec; if (!rec) return spinner();
  const L = rec.lists, A = rec.active, prof = rec.profile;
  const hero = L.hybrid.slice(0, 6);
  const topPick = hero[0];
  const itemReason = topPick && R(L.item_cf?.[0])?.reasons.item_cf;
  const because = itemReason && itemReason.startsWith("Because of") ? itemReason.split("→")[0].replace("Because of", "").trim() : null;
  const recentTitle = S.recent.length ? S.byCode[S.recent[S.recent.length - 1]]?.title : null;
  const wl = S.watch.filter((c) => S.byCode[c]);
  const genres = S.cat.tags;
  let html = `<div class="wrap">`;
  html += heroBlock(hero, prof, rec);
  if (prof.has_transcript) html += `<div class="banner"><div><b>Your report: CGPA ${prof.cgpa?.toFixed(2)} from ${prof.matched} mapped courses</b><p>${rec.improvement.weak_skills.length ? `Improvement needed in ${rec.improvement.weak_skills.map((w) => w.label).join(", ")}.` : "No weak skill areas detected — keep it up."} ${rec.improvement.projection ? `Taking your top-5 grade picks projects your CGPA to <b>${rec.improvement.projection.after.toFixed(2)}</b>.` : ""}</p></div><a class="btn btn-y" href="#/transcript">Open report</a></div>`;
  html += `<h2 class="section-title">Recommended for you</h2><p class="section-lead">Each row comes from a different recommender engine.</p>`;
  html += shelf("Top picks for you", "Weighted hybrid of all ten engines, after prerequisite filtering", L.hybrid, { pill: "Hybrid", engine: "hybrid", href: "#/browse?sort=hybrid" });
  html += shelf("Where you'll score highest", prof.has_transcript ? "Ranked by your predicted grade from your transcript" : "Ranked by cohort grade averages — upload a transcript to personalise", L.score_highest, { pill: "Transcript", engine: "transcript", href: "#/transcript" });
  if (A.user_cf) html += shelf("Students like you loved", "Rated highly by students with similar grades and interests", L.user_cf, { pill: "User-based CF", engine: "user_cf" });
  if (A.item_cf) html += shelf(because ? `Because you did well in ${because}` : "Because of your strongest courses", "Courses co-taken and co-rated with what you excel at", L.item_cf, { pill: "Item-based CF", engine: "item_cf" });
  if (A.mf) html += shelf("Your latent taste match", "Matrix factorisation folds your transcript and ratings into 8 hidden factors", L.mf, { pill: "Matrix factorisation", engine: "mf" });
  if (A.content) html += shelf("Matches your interests", "Course descriptions closest to your goal and interests", L.content, { pill: "Content-based", engine: "content", href: "#/profile" });
  else html += `<div class="banner plain"><div><b>Tell us what you want to learn</b><p>Add interests and a goal to switch on the content-based engine.</p></div><a class="btn btn-g" href="#/profile">Set interests</a></div>`;
  html += shelf("Highest-rated electives", "Bayesian weighted rating, so courses with few reviews don't dominate", L.top_rated.slice(0, 10), { pill: "Popularity", engine: "popularity", ranked: true, href: "#/top" });
  html += shelf(`Fits your ${S.profile.goal} goal`, `Contextual pre-filtering: year ${S.profile.year} students with a ${S.profile.goal} goal, plus ${S.profile.workload} workload fit`, L.context, { pill: "Context-aware", engine: "context", href: "#/profile" });
  html += shelf("Meets your requirements", "Knowledge-based: prerequisites, difficulty, workload and goal constraints", L.knowledge, { pill: "Knowledge-based", engine: "knowledge" });
  html += shelf(`Popular in ${S.profile.program}`, "What students in your programme rate highest", L.demographic, { pill: "Demographic", engine: "demographic" });
  if (A.session && recentTitle) html += shelf(`Because you viewed ${recentTitle}`, "Session-based: similar to courses you opened in this visit", L.session, { pill: "Session-based", engine: "session" });
  if (wl.length) html += shelf("Your saved courses", "Courses you saved for later", wl, { pill: "Saved", href: "#/watchlist" });
  html += `<section class="section"><h2 class="section-title">Explore by topic</h2><p class="section-lead">${genres.length} topics across ${S.cat.courses.length} catalogue courses</p><div class="genres">${genres.map((t) => `<a class="chip" href="#/browse?genre=${encodeURIComponent(t)}">${esc(cap(t))}</a>`).join("")}</div></section>`;
  return html + `</div>`;
}
function topReason(code) {
  const r = R(code); if (!r) return "";
  const best = Object.entries(r.contrib).sort((a, b) => b[1] - a[1])[0];
  return best ? r.reasons[best[0]] : "";
}
function heroBlock(list, prof, rec) {
  const code = list[0];
  const unlocked = Object.values(rec.courses).filter((c) => c.eligible).length;
  const copy = prof.has_transcript
    ? `<span class="eyebrow">Your elective planner</span><h1>Electives picked for <em>you</em>, from your own grades.</h1>
       <p>Ten recommender engines compare your transcript, interests and goals to find courses you'll enjoy and do well in.</p>
       <div class="hero-ctas"><a class="btn btn-y" href="#/transcript">View my report</a><a class="btn btn-o" href="#/profile">Edit interests</a></div>
       <div class="hero-stats"><div><b>${prof.cgpa?.toFixed(2)}</b><span>Current CGPA</span></div><div><b>${unlocked}</b><span>Electives you can take</span></div><div><b>${R(rec.lists.score_highest[0])?.grade.letter || "—"}</b><span>Best predicted grade</span></div></div>`
    : `<span class="eyebrow">Your elective planner</span><h1>Find electives you'll <em>enjoy</em> — and score well in.</h1>
       <p>Upload your transcript and CoursePilot predicts your grade in every elective, shows where you'll score highest, and tells you what to improve.</p>
       <div class="hero-ctas"><a class="btn btn-y" href="#/transcript">${ICON.upload} Upload transcript</a><a class="btn btn-o" href="#/profile">Set interests</a></div>
       <div class="hero-stats"><div><b>${Object.keys(rec.courses).length}</b><span>Electives rated</span></div><div><b>10</b><span>Recommender engines</span></div><div><b>${fmtK(S.cat.cohort.ratings)}</b><span>Simulated reviews</span></div></div>`;
  const pick = code ? `<a class="hero-pick" href="#/course/${code}">${img(code, "backdrop")}${saveBtn(code)}<div class="overlay"><span class="eyebrow">Top pick for you</span><h2>${esc(S.byCode[code].title)}</h2><p>${esc(topReason(code))}</p>
      <div class="chips"><span class="grade ${gradeClass(R(code).grade.points)}">Predicted ${R(code).grade.letter}</span><span>${Math.round(R(code).hybrid * 100)}% match</span><span>${fmt1(S.byCode[code].meta.rating)}/10 · ${fmtK(S.byCode[code].meta.votes)} reviews</span></div></div></a>` : "";
  const minis = list.slice(1, 4).map((c) => `<a class="mini" href="#/course/${c}">${img(c)}<div><b>${esc(S.byCode[c].title)}</b><span>Predicted ${R(c).grade.letter} · ${Math.round(R(c).hybrid * 100)}% match</span></div></a>`).join("");
  return `<section class="hero2"><div class="hero-copy">${copy}</div>${pick}</section><div class="minipicks">${minis}</div>`;
}

async function pageCourse(code) {
  const c = S.byCode[code];
  if (!c) return `<div class="wrap page-head"><h1>Course not found</h1><p><a class="btn btn-y" href="#/">Back home</a></p></div>`;
  if (S.recent[S.recent.length - 1] !== code) {
    S.recent = S.recent.filter((x) => x !== code).concat(code).slice(-10); save(); refresh(400);
  }
  if (!S.detail[code] || S.detail[code]._tx !== S.transcript.length) {
    api(`/api/course/${code}`, studentBody()).then((d) => { d._tx = S.transcript.length; S.detail[code] = d; if (location.hash === `#/course/${code}`) render(true); }).catch(() => {});
  }
  const d = S.detail[code], m = c.meta, r = R(code), g = r?.grade, mine = S.ratings[code];
  const live = S.img[code];
  const isElec = c.category === "elective";
  const onWL = S.watch.includes(code);
  const engRows = r ? S.cat.engines.map((e) => {
    const v = r.contrib[e.key] || 0, total = Object.values(r.contrib).reduce((a, b) => a + b, 0) || 1;
    return `<div class="eng-row"><span>${esc(e.name)}</span><div class="bar"><i style="width:${(r.scores[e.key] * 100).toFixed(0)}%"></i></div><span class="small muted" style="text-align:right">${S.rec.active[e.key] ? Math.round((v / total) * 100) + "%" : "off"}</span><span class="r">${esc(r.reasons[e.key])}</span></div>`; }).join("") : "";
  const tips = S.rec?.improvement?.course_tips?.find((t) => t.code === code);
  const gh = m.grade_hist || {}; const ghMax = Math.max(1, ...Object.values(gh));
  const rh = m.rating_hist || []; const rhMax = Math.max(1, ...rh);
  const nElec = S.cat.courses.filter((x) => x.category === "elective").length;
  let html = `<div class="wrap course-head">
    <div class="crumbs"><a href="#/">Home</a> › <a href="#/browse?genre=${encodeURIComponent(c.tags[0])}">${esc(cap(c.tags[0]))}</a> › ${esc(code)}</div>
    <div class="banner-img">${img(code, "backdrop")}${saveBtn(code)}
      <div class="banner-over"><span class="pill">${esc(code)} · ${esc(cap(c.category))}</span><h1>${esc(c.title)}</h1>
        <div class="metaline"><span>${m.credits_assumed} credit hours (assumed)</span>${r && isElec ? `<span>${esc(topReason(code))}</span>` : ""}</div></div></div>
    <div class="stat-strip">
      ${m.rating != null ? `<div><div class="k">Student rating</div><div class="v">${fmt1(m.rating)}<small>/10 · ${fmtK(m.votes)} reviews</small></div></div>` : ""}
      ${isElec ? `<div><div class="k">Your rating</div><button class="v" data-rate="${code}">${mine ? `${mine}<small>/10 · edit</small>` : "Rate it"}</button></div>` : ""}
      ${m.rank ? `<div><div class="k">Popularity</div><div class="v">#${m.rank}<small>of ${nElec}</small></div></div>` : ""}
      ${m.workload ? `<div><div class="k">Workload</div><div class="v">~${m.workload}<small>h / week</small></div></div>` : ""}
      ${m.difficulty ? `<div><div class="k">Difficulty</div><div class="v">${m.difficulty}<small>/ 5</small></div></div>` : ""}
      ${m.enrolled ? `<div><div class="k">Enrolled</div><div class="v">${m.enrolled}<small>students</small></div></div>` : ""}
    </div>
    <div class="title-body"><div>
      <div class="genres" style="margin-top:4px">${c.tags.map((t) => `<a class="chip" href="#/browse?genre=${encodeURIComponent(t)}">${esc(cap(t))}</a>`).join("")}</div>
      <p class="desc">${esc(c.description)}</p>
      <div class="kv"><div><b>Prerequisites</b><span>${esc(c.prerequisite_raw === "N/A" ? "None listed" : c.prerequisite_raw)}</span></div>
        <div><b>Eligibility</b><span>${esc(d ? d.eligibility : r ? (r.eligible ? "Meets prerequisites listed in the public catalogue" : r.lock_reason) : "…")}</span></div>
        ${m.enrolled ? `<div><b>Enrolments</b><span>${m.enrolled} students in the simulated cohort · mean grade ${m.mean_grade?.toFixed(2)}</span></div>` : ""}
        <div><b>Source</b><a href="${esc(c.source_url)}" target="_blank" rel="noopener">FAST 2026 catalogue, page ${c.source_page}</a></div></div>
      ${live ? `<p class="credit">Photo: “${esc((live.credit.title || "Untitled").slice(0, 70))}${(live.credit.title || "").length > 70 ? "…" : ""}” by ${esc(live.credit.creator || "unknown")} · <a href="${esc(live.credit.license_url)}" target="_blank" rel="noopener">${esc(live.credit.license)}</a> · <a href="${esc(live.credit.landing)}" target="_blank" rel="noopener">source</a> (via Openverse)</p>` : ""}
    </div>
    <aside>${isElec && g ? `<div class="meta-box"><div class="bigscore"><div class="sq ${gradeClass(g.points)}">${g.letter}</div><div><div class="lbl">YOUR PREDICTED GRADE</div><div class="txt">${g.points.toFixed(2)} / 4 · likely range ${g.low}–${g.high}</div><div class="small muted">${Math.round(g.p_a_range * 100)}% chance of A-/A</div></div></div>
      <div style="margin-top:14px">${Object.entries({ skill: "Skill aptitude", user: "User-kNN", item: "Item-kNN", mf: "Matrix factorisation" }).map(([k, l]) => `<div class="eng-row" style="grid-template-columns:130px 1fr 40px;padding:5px 0"><span class="small">${l}</span><div class="bar"><i class="b" style="width:${(g.parts[k] / 4) * 100}%"></i></div><span class="small">${g.parts[k].toFixed(2)}</span></div>`).join("")}</div>
      ${S.rec.profile.has_transcript ? "" : `<p class="small muted">Based on cohort averages. <a href="#/transcript" style="color:var(--blue)">Upload your transcript</a> for a personal prediction.</p>`}
      <div class="cta-row"><button class="btn btn-y" data-watch="${code}">${onWL ? "♥ Saved" : "♡ Save course"}</button><button class="btn btn-g" data-rate="${code}">${mine ? "You rated " + mine + "/10" : "Rate this course"}</button></div>
      <div class="status ${r.eligible ? "ok" : "no"}">${r.eligible ? "✓ You can take this course" : "✗ " + esc(r.lock_reason)}</div></div>` : `<div class="meta-box"><b>${esc(cap(c.category))} course</b><p class="small muted">Core and lab courses are not ranked as electives, but they shape your skill profile and unlock prerequisites.</p></div>`}</aside></div>
  </div><div class="page"><div class="wrap">`;
  if (r && isElec) {
    html += `<div class="grid2"><div class="panel"><h2>Why it's recommended for you</h2><p class="hint">Normalised score from each engine and its share of your ${Math.round(r.hybrid * 100)}% hybrid match.</p>${engRows}</div>
      <div class="panel"><h2>How to score higher</h2>${d ? skillFit(d) + focusTips(d) : spinner()}${tips ? `<div class="weak amber" style="margin-top:14px"><h4>${esc(tips.text)}</h4><p>Raising these areas to your target lifts the prediction from <b>${tips.now}</b> to about <b>${tips.after}</b>.</p></div>` : ""}</div></div>`;
    html += `<div class="grid2"><div class="panel"><h2>Grade distribution</h2><p class="hint">Simulated cohort, ${m.enrolled} students</p><div class="hist">${Object.entries(gh).map(([k, v]) => `<div><span>${v}</span><i style="height:${(v / ghMax) * 90}%"></i><span>${k}</span></div>`).join("")}</div></div>
      <div class="panel"><h2>User ratings</h2><p class="hint">${fmtK(m.votes)} ratings · weighted ★ ${m.weighted_rating}</p><div class="hist y">${rh.map((v, i) => `<div><span>${v}</span><i style="height:${(v / rhMax) * 90}%"></i><span>${i + 1}</span></div>`).join("")}</div></div></div>`;
  } else if (d) {
    html += `<div class="panel"><h2>Skill profile of this course</h2>${skillFit(d)}</div>`;
  }
  if (d) {
    html += shelf("More like this", "Content-based: closest course descriptions (TF-IDF cosine)", d.more_like_this, { pill: "Content-based", engine: "content" });
    if (d.also_liked.length) html += shelf("Students who liked this also liked", "Item-based CF over the cohort's ratings", d.also_liked, { pill: "Item-based CF", engine: "item_cf" });
    if (d.also_took.length) html += shelf("Students who took this also took", "Co-enrolment lift (association rules)", d.also_took.map((x) => x.code), { pill: "Association", why: "" , showWhy: false });
  }
  return html + `</div></div>`;
}
function focusTips(d) {
  if (!d.has_transcript) return `<p class="notice">Upload your transcript to see which of your skills limit your grade here. <a href="#/transcript" style="color:var(--blue)">Upload</a></p>`;
  if (!d.focus.length) return `<div class="weak good" style="margin-top:14px"><h4>Strong fit</h4><p>You are at or above your target (${d.target?.toFixed(2)}) in every skill this course relies on.</p></div>`;
  return d.focus.map((f) => `<div class="weak amber" style="margin-top:14px"><h4><span>Improve ${esc(f.label)}</span><span>${f.you.toFixed(2)} → ${d.target.toFixed(2)}</span></h4><p>${esc(f.tactic)}</p><ul>${f.resources.map((r) => `<li><a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.name)}</a></li>`).join("")}</ul></div>`).join("");
}
function skillFit(d) {
  return `<table class="t"><thead><tr><th>Skill this course uses</th><th>Weight</th><th>You</th><th>Cohort</th></tr></thead><tbody>${d.skill_breakdown.map((s) => `<tr><td>${esc(s.label)}</td><td style="width:30%"><div class="bar"><i style="width:${s.weight * 100}%"></i></div></td><td class="num" style="color:${s.you < s.cohort - .15 ? "#ffb4ae" : s.you > s.cohort + .15 ? "#a6d98c" : "inherit"}">${d.has_transcript ? s.you.toFixed(2) : "—"}</td><td class="num muted">${s.cohort.toFixed(2)}</td></tr>`).join("")}</tbody></table>`;
}

// ---------------------------------------------------------------- transcript
function pageTranscript() {
  const rec = S.rec; if (!rec) return spinner();
  const prof = rec.profile, imp = rec.improvement;
  const editing = S.draft || (!S.transcript.length ? null : null);
  let html = `<div class="page"><div class="wrap"><div class="page-head"><h1>Transcript & grade predictions</h1><p>Upload your FAST-NUCES transcript (portal PDF, scan or photo, CSV or text). Every FAST course is mapped to ten skill areas; we predict your grade in each FAST elective and show where improvement is required.</p></div>`;
  if (S.draft) html += draftEditor();
  else if (!prof.has_transcript) html += uploader();
  else {
    html += `<div class="toolbar"><button class="btn btn-g btn-sm" data-act="edit-transcript">Edit courses</button><button class="btn btn-o btn-sm" data-act="new-transcript">Upload a different transcript</button><button class="btn btn-o btn-sm" data-act="clear-transcript">Remove transcript</button></div>`;
    html += analysis(prof, imp, rec);
  }
  return html + `</div></div>`;
}
function uploader() {
  return `<div class="grid2"><div class="panel"><h2>Upload your transcript</h2>
    <label class="drop" id="drop"><input type="file" id="fileIn" accept=".pdf,.csv,.txt,.tsv,.png,.jpg,.jpeg,.webp,text/csv,application/pdf,text/plain,image/*" hidden>${ICON.upload}<b>Drop your FAST transcript here or click to browse</b><span>Portal PDF, scanned PDF or photo, CSV or TXT · max 8 MB · read in memory, never stored</span></label>
    <div class="toolbar" style="justify-content:center"><button class="btn btn-y" data-act="sample">Try the sample transcript</button><a class="btn btn-o btn-sm" href="/api/sample-transcript">Download sample CSV</a></div></div>
    <div class="panel"><h2>…or paste it</h2><p class="hint">One course per line, e.g. <code>CS2001 Data Structures 3 B+</code>. Copy straight from your portal.</p>
    <textarea class="paste" id="pasteIn" placeholder="Fall 2024\nCS2001 Data Structures 3 A-\nMT1004 Linear Algebra 3 C+\n..."></textarea>
    <div class="toolbar"><button class="btn btn-y btn-sm" data-act="parse-text">Read pasted text</button><button class="btn btn-o btn-sm" data-act="manual">Enter courses manually</button></div></div></div>`;
}
const GRADES = ["A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "F", "S", "I", "W"];
const STATUS_LABEL = { passed: "Satisfactory (S)", in_progress: "In progress (I)", withdrawn: "Withdrawn (W)", not_fast: "Not a FAST course — ignored" };
const KIND_LABEL = { catalogue: "FAST catalogue", foundation: "FAST general", fast: "FAST course", general: "FAST general ed.", not_fast: "not FAST" };
function draftEditor() {
  const rows = S.draft.rows;
  return `<div class="panel"><h2>Check your courses</h2><p class="hint">${rows.length} graded courses read${S.draft.unmatched?.length ? ` · ${S.draft.unmatched.length} lines skipped` : ""}. Fix anything that looks wrong, then analyse.</p>
    ${(S.draft.warnings || []).map((w) => `<div class="notice">${esc(w)}</div>`).join("")}
    <div class="tbl-scroll"><table class="t" id="draftTbl"><thead><tr><th style="width:110px">Code</th><th>Title</th><th style="width:80px">Credits</th><th style="width:90px">Grade</th><th style="width:130px">Semester</th><th></th></tr></thead><tbody>
    ${rows.map((r, i) => `<tr data-i="${i}"><td><input data-f="code" value="${esc(r.code)}"></td><td><input data-f="title" value="${esc(r.title)}"></td><td><input data-f="credits" type="number" min="0" max="6" step="0.5" value="${r.credits ?? ""}"></td>
      <td><select data-f="grade">${GRADES.map((g) => `<option ${g === r.grade ? "selected" : ""}>${g}</option>`).join("")}</select></td><td><input data-f="semester" value="${esc(r.semester || "")}"></td><td><button class="x" data-del="${i}" aria-label="Remove row">×</button></td></tr>`).join("")}
    </tbody></table></div>
    ${S.draft.unmatched?.length ? `<details style="margin-top:10px"><summary class="small muted">Skipped lines</summary><pre class="small faint" style="white-space:pre-wrap">${esc(S.draft.unmatched.join("\n"))}</pre></details>` : ""}
    <div class="toolbar"><button class="btn btn-g btn-sm" data-act="add-row">+ Add course</button><span style="flex:1"></span><button class="btn btn-o btn-sm" data-act="cancel-draft">Cancel</button><button class="btn btn-y" data-act="analyse">Analyse my transcript</button></div></div>`;
}
function radar(skills) {
  const n = skills.length, R0 = 120, cx = 170, cy = 150;
  const pt = (i, v) => { const a = -Math.PI / 2 + (i * 2 * Math.PI) / n; return [cx + Math.cos(a) * R0 * (v / 4), cy + Math.sin(a) * R0 * (v / 4)]; };
  const poly = (vals) => vals.map((v, i) => pt(i, v).map((x) => x.toFixed(1)).join(",")).join(" ");
  let g = "";
  [1, 2, 3, 4].forEach((lv) => { g += `<polygon points="${poly(Array(n).fill(lv))}" fill="none" style="stroke:var(--line)"/>`; });
  skills.forEach((s, i) => { const [x, y] = pt(i, 4); const [lx, ly] = pt(i, 4.75); g += `<line x1="${cx}" y1="${cy}" x2="${x}" y2="${y}" style="stroke:var(--line)"/><text x="${lx}" y="${ly}" style="fill:var(--muted)" font-size="10.5" text-anchor="${lx < cx - 5 ? "end" : lx > cx + 5 ? "start" : "middle"}" dominant-baseline="middle">${esc(s.label.split(" & ")[0])}</text>`; });
  g += `<polygon points="${poly(skills.map((s) => s.cohort))}" style="fill:var(--link);fill-opacity:.08;stroke:var(--link)" stroke-dasharray="4 3"/>`;
  g += `<polygon points="${poly(skills.map((s) => s.score))}" style="fill:var(--accent);fill-opacity:.22;stroke:var(--accent)" stroke-width="2"/>`;
  skills.forEach((s, i) => { const [x, y] = pt(i, s.score); g += `<circle cx="${x}" cy="${y}" r="3.5" style="fill:var(--accent)"><title>${esc(s.label)}: ${s.score.toFixed(2)}</title></circle>`; });
  return `<svg viewBox="-75 -2 490 306" style="width:100%;max-width:520px;display:block;margin:auto" role="img" aria-label="Skill radar">${g}</svg><div class="chips" style="justify-content:center"><span><span style="color:var(--yellow)">■</span> You</span><span><span style="color:var(--blue)">■</span> Cohort average</span></div>`;
}
function analysis(prof, imp, rec) {
  const proj = imp.projection;
  const sh = rec.lists.score_highest.slice(0, 10);
  let html = `<div class="stats" style="margin-top:8px">
    <div class="stat"><div class="k">CGPA</div><div class="v">${prof.cgpa?.toFixed(2)}<small> / 4</small></div></div>
    <div class="stat"><div class="k">Credits</div><div class="v">${prof.credits}</div></div>
    <div class="stat"><div class="k">FAST courses read</div><div class="v">${prof.rows.length + (prof.other_rows || []).filter((r) => r.status !== "not_fast").length}</div>${prof.in_progress?.length ? `<div class="small muted">${prof.in_progress.length} in progress</div>` : ""}</div>
    <div class="stat"><div class="k">Electives unlocked</div><div class="v">${Object.values(rec.courses).filter((c) => c.eligible).length}<small> / ${Object.keys(rec.courses).length}</small></div></div>
    ${proj ? `<div class="stat"><div class="k">Projected CGPA</div><div class="v" style="color:${proj.after >= proj.current ? "#9ad57a" : "#ffb4ae"}">${proj.after.toFixed(2)}</div><div class="small muted">after your top-5 grade picks</div></div>` : ""}</div>`;
  html += `<div class="grid2"><div class="panel"><h2>Your skill profile</h2><p class="hint">Credit-weighted grade points per skill area, shrunk toward your CGPA when evidence is thin.</p>${radar(prof.skills)}
      <div class="pill-row" style="margin-top:12px">${imp.strong_skills.map((s) => `<span class="chip on">↑ ${esc(s.label)} ${s.score.toFixed(2)}</span>`).join("")}${imp.weak_skills.map((s) => `<span class="chip" style="border-color:var(--red);color:#ffb4ae">↓ ${esc(s.label)} ${s.score.toFixed(2)}</span>`).join("")}</div></div>
    <div class="panel"><h2>Where you'll score highest</h2><p class="hint">Eligible electives ranked by predicted grade (stacked blend of skill-aptitude, user-kNN, item-kNN and MF).</p>
      ${sh.map((c, i) => listItem(c, i + 1, `<div class="small faint">${Math.round(R(c).grade.p_a_range * 100)}% chance of A-/A</div>`)).join("")}</div></div>`;
  html += `<div class="panel"><h2>Where improvement is required</h2>`;
  if (!imp.weak_skills.length && !imp.failed.length) html += `<p class="muted">No skill area sits clearly below your CGPA. Push your strongest areas with advanced electives.</p>`;
  html += `<div class="grid2">${imp.weak_skills.map((w) => `<div class="weak ${w.gap < .4 ? "amber" : ""}"><h4><span>${esc(w.label)}</span><span>${w.score.toFixed(2)} → ${w.target.toFixed(2)}</span></h4>
      <div class="bar"><i class="r" style="width:${(w.score / 4) * 100}%"></i><span class="mark" style="left:${(w.target / 4) * 100}%"></span></div>
      ${w.low_courses.length ? `<p><b>Low grades:</b> ${w.low_courses.map((c) => `${esc(c.title)} (${c.grade})`).join(", ")}</p>` : `<p>Below your CGPA across courses in this area.</p>`}
      <p><b>Affects:</b> ${w.affects.map((a) => `<a href="#/course/${a.code}">${esc(a.title)}</a>${a.gain > 0.02 ? ` <span class="faint">(+${a.gain.toFixed(2)})</span>` : ""}`).join(", ")}</p>
      <p><b>Plan:</b> ${esc(w.tactic)}</p><ul>${w.resources.map((r) => `<li><a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.name)}</a></li>`).join("")}</ul></div>`).join("")}</div>`;
  if (imp.failed.length) html += `<h3 style="margin:20px 0 8px">Courses to repeat</h3>${imp.failed.map((f) => `<div class="weak" style="margin-bottom:10px"><h4>${esc(f.title)} <span>${esc(f.grade)}</span></h4><p>${f.blocks.length ? "Blocks: " + f.blocks.map((b) => `<a href="#/course/${b.code}">${esc(b.title)}</a>`).join(", ") : "Retake to recover CGPA and the skill evidence."}</p></div>`).join("")}`;
  if (imp.course_tips.length) html += `<h3 style="margin:22px 0 8px">Before your top picks</h3><div class="tbl-scroll"><table class="t"><thead><tr><th>Course</th><th>Predicted now</th><th>After improving</th><th>Focus on</th></tr></thead><tbody>${imp.course_tips.map((t) => `<tr><td><a href="#/course/${t.code}" style="color:var(--blue)">${esc(t.title)}</a></td><td><span class="grade ${gradeClass(3)}">${t.now}</span></td><td><span class="grade g-hi">${t.after}</span></td><td>${esc(t.focus.join(", "))}</td></tr>`).join("")}</tbody></table></div>`;
  if (imp.unlock.length) html += `<h3 style="margin:22px 0 8px">Locked electives you might want</h3>${imp.unlock.map((u) => `<div class="list-item"><a href="#/course/${u.code}">${img(u.code)}</a><div class="grow"><a href="#/course/${u.code}"><b>${esc(u.title)}</b></a><span>Complete ${esc(u.missing)} to unlock</span></div></div>`).join("")}`;
  html += `</div>`;
  html += `<div class="panel"><h2>Parsed courses</h2><div class="tbl-scroll"><table class="t"><thead><tr><th>Code</th><th>Course</th><th>Credits</th><th>Grade</th><th>Mapped as</th><th>Main skills</th></tr></thead><tbody>
    ${prof.rows.map((r) => `<tr><td>${esc(r.code)}</td><td>${r.course_id && S.byCode[r.course_id] ? `<a href="#/course/${r.course_id}" style="color:var(--blue)">${esc(r.title)}</a>` : esc(r.title)}${r.repeated ? ' <span class="kind">repeat</span>' : ""}</td><td class="num">${r.credits}</td><td><span class="grade ${gradeClass(r.points)}">${esc(r.grade)}</span></td><td><span class="kind ${r.kind}">${KIND_LABEL[r.kind] || r.kind}</span></td><td class="small muted">${Object.entries(r.skills).sort((a, b) => b[1] - a[1]).slice(0, 2).map(([k]) => S.cat.skills.find((s) => s.key === k)?.label).join(", ") || "—"}</td></tr>`).join("")}
    ${(prof.other_rows || []).map((r) => `<tr style="opacity:${r.status === "not_fast" ? .55 : .85}"><td>${esc(r.code)}</td><td>${r.course_id && S.byCode[r.course_id] ? `<a href="#/course/${r.course_id}">${esc(r.title)}</a>` : esc(r.title)}</td><td class="num">${r.credits}</td><td><span class="kind">${esc(r.grade || "")}</span></td><td colspan="2" class="small muted">${STATUS_LABEL[r.status] || r.status}</td></tr>`).join("")}
    </tbody></table></div>
    ${prof.in_progress?.length ? `<p class="notice">You're taking ${prof.in_progress.length} course(s) now (grade I). They're left out of your CGPA and recommendations but count as done for next semester's prerequisites.</p>` : ""}
    ${prof.not_fast ? `<p class="notice">${prof.not_fast} row(s) are not FAST-NUCES courses and were ignored.</p>` : ""}
    ${prof.inferred_labs.length ? `<p class="notice">Lab components assumed completed with their theory course: ${prof.inferred_labs.join(", ")}.</p>` : ""}</div>`;
  return html;
}
async function parseUpload(fd) {
  const drop = $("#drop");
  if (drop) drop.innerHTML = `<div class="spinner" style="margin:6px auto 12px"></div><b>Reading your transcript…</b><span>Scanned PDFs and photos are read with offline OCR and can take up to a minute.</span>`;
  try { const r = await api("/api/transcript/parse", fd); S.draft = r; if (!r.rows.length) toast("No FAST courses found — add them manually."); render(); }
  catch (e) { render(); showUploadError(e.message); }
}
function showUploadError(msg) {
  const panel = $("#drop")?.closest(".panel");
  if (panel) panel.insertAdjacentHTML("beforeend", `<div class="status no" style="margin-top:14px">${esc(msg)}</div>`);
  else toast(msg);
}
function readDraft() {
  $$("#draftTbl tbody tr").forEach((tr) => {
    const row = S.draft.rows[+tr.dataset.i];
    $$("[data-f]", tr).forEach((el) => { row[el.dataset.f] = el.dataset.f === "credits" ? (el.value === "" ? null : +el.value) : el.value; });
    row.points = null;
  });
}

// ---------------------------------------------------------------- profile
function pageProfile() {
  const p = S.profile, tags = S.cat.tags;
  const seg = (name, opts) => `<div class="seg" data-seg="${name}">${opts.map(([v, l]) => `<button type="button" data-v="${v}" class="${String(p[name]) === String(v) ? "on" : ""}">${l}</button>`).join("")}</div>`;
  return `<div class="page"><div class="wrap"><div class="page-head"><h1>Your preferences</h1><p>These drive the content-based, context-aware, knowledge-based and demographic engines. Everything stays in this browser.</p></div>
  <div class="panel"><h2>What do you want to learn?</h2><div class="field"><label for="pQuery">Career goal or learning goal</label><textarea id="pQuery" placeholder="e.g. build and deploy machine learning systems for healthcare">${esc(p.query)}</textarea></div>
    <div class="field" style="margin-top:16px"><label>Interests — click to add, click again to raise importance (1–5), long-press or right-click to remove</label><div class="genres" id="pTags">${tags.map((t) => `<button type="button" class="chip ${p.interests[t] ? "on" : ""}" data-tag="${esc(t)}">${esc(cap(t))}${p.interests[t] ? ` · ${p.interests[t]}` : ""}</button>`).join("")}</div></div></div>
  <div class="panel"><h2>Context</h2><div class="form-grid">
    <div class="field"><label>Career goal</label>${seg("goal", S.cat.goals.map((g) => [g, cap(g)]))}</div>
    <div class="field"><label>Programme</label>${seg("program", S.cat.programs.map((g) => [g, g.replace("BS ", "")]))}</div>
    <div class="field"><label>Year</label>${seg("year", [[3, "3rd year"], [4, "4th year"]])}</div>
    <div class="field"><label>Weekly workload per course</label>${seg("workload", [["light", "Light ~6h"], ["balanced", "Balanced ~8h"], ["heavy", "Heavy ~11h"]])}</div>
    <div class="field"><label>Difficulty you want</label>${seg("challenge", [["easy", "Easier"], ["balanced", "Balanced"], ["challenging", "Challenging"]])}</div>
    <div class="field"><label for="pStyle">Learning style: theory ← → hands-on <span id="pStyleV">${Math.round(p.style * 100)}%</span></label><input type="range" id="pStyle" min="0" max="1" step="0.05" value="${p.style}"></div>
  </div></div>
  <div class="toolbar"><button class="btn btn-y" data-act="save-profile">Save and update recommendations</button><button class="btn btn-o btn-sm" data-act="reset-profile">Reset</button></div></div></div>`;
}

// ---------------------------------------------------------------- browse/search/lists
function sortCodes(codes, sort) {
  const by = {
    hybrid: (c) => -(R(c)?.hybrid ?? -1), rating: (c) => -(S.byCode[c].meta.rating ?? 0), grade: (c) => -(R(c)?.grade.points ?? 0),
    votes: (c) => -(S.byCode[c].meta.votes ?? 0), workload: (c) => S.byCode[c].meta.workload ?? 99, az: null,
  }[sort];
  return by ? [...codes].sort((a, b) => by(a) - by(b)) : [...codes].sort((a, b) => S.byCode[a].title.localeCompare(S.byCode[b].title));
}
function pageBrowse(q) {
  const genre = q.get("genre") || "", sort = q.get("sort") || "hybrid", cat = q.get("cat") || "elective", only = q.get("only") || "";
  let codes = S.cat.courses.filter((c) => (cat === "all" || c.category === cat) && (!genre || c.tags.includes(genre))).map((c) => c.code);
  if (only === "eligible") codes = codes.filter((c) => R(c)?.eligible);
  codes = sortCodes(codes, sort);
  const link = (k, v) => { const n = new URLSearchParams(q); v ? n.set(k, v) : n.delete(k); return "#/browse?" + n.toString(); };
  return `<div class="page"><div class="wrap"><div class="page-head"><h1>${genre ? esc(cap(genre)) : "Browse courses"}</h1><p>${codes.length} courses</p></div>
    <div class="genres"><a class="chip ${!genre ? "on" : ""}" href="${link("genre", "")}">All topics</a>${S.cat.tags.map((t) => `<a class="chip ${t === genre ? "on" : ""}" href="${link("genre", t)}">${esc(cap(t))}</a>`).join("")}</div>
    <div class="toolbar"><select id="bCat" aria-label="Category">${[["elective", "Electives"], ["core", "Core courses"], ["support", "Lab components"], ["all", "Everything"]].map(([v, l]) => `<option value="${v}" ${v === cat ? "selected" : ""}>${l}</option>`).join("")}</select>
      <select id="bSort" aria-label="Sort">${[["hybrid", "Sort: Top picks for you"], ["grade", "Sort: Predicted grade"], ["rating", "Sort: CoursePilot rating"], ["votes", "Sort: Number of ratings"], ["workload", "Sort: Lightest workload"], ["az", "Sort: A–Z"]].map(([v, l]) => `<option value="${v}" ${v === sort ? "selected" : ""}>${l}</option>`).join("")}</select>
      <label class="small"><input type="checkbox" id="bOnly" ${only ? "checked" : ""}> Only courses I can take</label></div>
    <div class="grid-cards">${codes.map((c) => card(c, { showWhy: false })).join("") || '<div class="empty">Nothing here yet.</div>'}</div></div></div>`;
}
function searchCodes(term, scope = "all") {
  const t = term.trim().toLowerCase(); if (!t) return [];
  return S.cat.courses.filter((c) => (scope === "all" || scope === "tag" || c.category === scope) &&
    (scope === "tag" ? c.tags.some((x) => x.includes(t)) : (c.code + " " + c.title + " " + c.tags.join(" ") + " " + c.description).toLowerCase().includes(t)))
    .map((c) => c.code).sort((a, b) => (S.byCode[a].title.toLowerCase().includes(t) ? 0 : 1) - (S.byCode[b].title.toLowerCase().includes(t) ? 0 : 1));
}
function pageSearch(q) {
  const term = q.get("q") || "", scope = q.get("scope") || "all", codes = searchCodes(term, scope);
  return `<div class="page"><div class="wrap"><div class="page-head"><h1>Search “${esc(term)}”</h1><p>${codes.length} results</p></div><div class="panel">${codes.map((c) => listItem(c, null)).join("") || '<div class="empty">No matching courses. Try a topic like “vision” or a code like CS4053.</div>'}</div></div></div>`;
}
function pageTop() {
  const codes = Object.keys(S.rec.courses).sort((a, b) => S.byCode[b].meta.weighted_rating - S.byCode[a].meta.weighted_rating);
  return `<div class="page"><div class="wrap"><div class="page-head"><h1>Highest-rated electives</h1><p>Ranked by Bayesian weighted rating WR = v/(v+m)·R + m/(v+m)·C (m = median number of reviews), so courses with few reviews don't dominate. Ratings come from the simulated cohort.</p></div><div class="panel">${codes.map((c, i) => listItem(c, i + 1)).join("")}</div></div></div>`;
}
function pageWatch() {
  const codes = S.watch.filter((c) => S.byCode[c]);
  return `<div class="page"><div class="wrap"><div class="page-head"><h1>Saved courses</h1><p>${codes.length} courses saved in this browser</p></div>${codes.length ? `<div class="grid-cards">${codes.map((c) => card(c, { showWhy: false })).join("")}</div>` : `<div class="empty">Nothing saved yet. Tap the ♡ on any course to save it.<br><br><a class="btn btn-y" href="#/">Discover courses</a></div>`}</div></div>`;
}
function pageRatings() {
  const codes = Object.keys(S.ratings).filter((c) => S.byCode[c]);
  return `<div class="page"><div class="wrap"><div class="page-head"><h1>Your ratings</h1><p>Ratings feed user-kNN, item-kNN and matrix factorisation immediately.</p></div><div class="panel">${codes.map((c) => listItem(c, null)).join("") || '<div class="empty">You have not rated any course yet.</div>'}</div></div></div>`;
}

// ---------------------------------------------------------------- lab
function pageLab(q) {
  const tab = q.get("tab") || "engines";
  const tabs = [["engines", "The ten engines"], ["mixer", "Hybrid mixer"], ["eval", "Offline evaluation"]];
  let html = `<div class="page"><div class="wrap"><div class="page-head"><h1>Recommender Lab</h1><p>Every engine runs on your live profile. Collaborative, demographic, context and popularity engines learn from a simulated cohort of ${S.cat.cohort.students} students with ${fmtK(S.cat.cohort.ratings)} ratings and ${fmtK(S.cat.cohort.grades)} grades.</p></div>
    <div class="tabs">${tabs.map(([k, l]) => `<button data-tab="${k}" class="${k === tab ? "on" : ""}">${l}</button>`).join("")}</div>`;
  if (tab === "engines") html += labEngines();
  else if (tab === "mixer") html += labMixer();
  else html += labEval();
  return html + `</div></div>`;
}
function labEngines() {
  const rec = S.rec;
  return `<div class="grid3" style="margin-top:18px">${S.cat.engines.map((e) => {
    const list = rec.lists[e.key] || [];
    return `<div class="panel" style="margin-top:0"><h2 style="font-size:19px">${esc(e.name)}</h2><p class="small muted">${esc(e.how)}</p>
      ${rec.active[e.key] ? list.slice(0, 5).map((c, i) => `<div class="list-item" style="padding:6px 0"><span class="rk" style="font-size:16px;width:20px">${i + 1}</span><a href="#/course/${c}">${img(c, "poster", 'style="width:34px"')}</a><div class="grow"><a href="#/course/${c}"><b style="font-size:14px">${esc(S.byCode[c].title)}</b></a><span class="small faint">${esc(R(c).reasons[e.key])}</span></div></div>`).join("") : `<p class="notice">Inactive for you right now — ${e.key === "session" ? "open a few courses first" : e.key === "content" ? "add interests or a goal" : "add a transcript or ratings"}.</p>`}</div>`; }).join("")}</div>`;
}
function currentWeights() { return Object.assign({}, S.cat.default_weights, S.weights || {}); }
function mixRank(w) {
  const rec = S.rec, act = Object.keys(w).filter((k) => rec.active[k]);
  const tot = act.reduce((a, k) => a + w[k], 0) || 1;
  return Object.keys(rec.courses).filter((c) => rec.courses[c].eligible).map((c) => [c, act.reduce((a, k) => a + w[k] * rec.courses[c].scores[k], 0) / tot]).sort((a, b) => b[1] - a[1]);
}
function labMixer() {
  const w = currentWeights();
  return `<div class="grid2" style="margin-top:18px"><div class="panel" style="margin-top:0"><h2>Engine weights</h2><p class="hint">Drag to re-rank instantly (computed in your browser). Evaluate to score these weights on held-out simulated students.</p>
    ${S.cat.engines.map((e) => `<div class="field" style="margin-bottom:10px"><label for="w-${e.key}">${esc(e.name)} <span id="wv-${e.key}" style="color:#fff">${w[e.key].toFixed(2)}</span>${S.rec.active[e.key] ? "" : ' <span class="faint">(inactive)</span>'}</label><input type="range" min="0" max="1" step="0.01" id="w-${e.key}" data-w="${e.key}" value="${w[e.key]}"></div>`).join("")}
    <div class="toolbar"><button class="btn btn-y btn-sm" data-act="apply-weights">Use for my recommendations</button><button class="btn btn-g btn-sm" data-act="eval-weights">Evaluate these weights</button><button class="btn btn-o btn-sm" data-act="reset-weights">Reset</button></div><div id="mixEval"></div></div>
    <div class="panel" style="margin-top:0"><h2>Live hybrid ranking</h2><div id="mixList">${mixList(w)}</div></div></div>`;
}
function mixList(w) {
  return mixRank(w).slice(0, 10).map(([c, s], i) => `<div class="list-item" style="padding:7px 0"><span class="rk" style="font-size:16px">${i + 1}</span><a href="#/course/${c}">${img(c, "poster", 'style="width:36px"')}</a><div class="grow"><b style="font-size:15px">${esc(S.byCode[c].title)}</b><div class="bar" style="margin-top:6px"><i style="width:${(s * 100).toFixed(0)}%"></i></div></div><span class="small muted">${(s * 100).toFixed(0)}%</span></div>`).join("");
}
function metricBars(rows, key, lowerBetter, fmt = (v) => v.toFixed(3)) {
  const max = Math.max(...rows.map((r) => r[key]));
  const best = lowerBetter ? Math.min(...rows.map((r) => r[key])) : max;
  return rows.map((r) => `<div class="eng-row" style="grid-template-columns:230px 1fr 60px"><span class="small">${esc(r.method)}</span><div class="bar"><i class="${r[key] === best ? "g" : "b"}" style="width:${(r[key] / max) * 100}%"></i></div><span class="small" style="text-align:right">${fmt(r[key])}</span></div>`).join("");
}
function labEval() {
  if (!S.evalData) { api("/api/lab").then((d) => { S.evalData = d; render(true); }); return spinner(); }
  const d = S.evalData;
  return `<div class="grid2" style="margin-top:18px">
    <div class="panel" style="margin-top:0"><h2>Grade prediction · RMSE</h2><p class="hint">Lower is better · ${d.grade_prediction[0].n} hidden elective grades of ${d.holdout_students} held-out students</p>${metricBars(d.grade_prediction, "rmse", true)}
      <p class="small muted">Stacked blend weights (NNLS on a validation split): ${Object.entries(d.grade_weights).map(([k, v]) => `${k} ${v}`).join(" · ")}</p></div>
    <div class="panel" style="margin-top:0"><h2>Rating prediction · RMSE</h2><p class="hint">Lower is better · 1–10 ratings</p>${metricBars(d.rating_prediction, "rmse", true)}</div></div>
    <div class="panel"><h2>Top-10 ranking quality</h2><p class="hint">Higher is better · relevant = took and rated ≥ 8/10</p><div class="grid2"><div><h3 class="small muted">NDCG@10</h3>${metricBars(d.ranking, "ndcg", false)}</div><div><h3 class="small muted">Recall@10</h3>${metricBars(d.ranking, "recall", false)}</div></div>
      <div class="tbl-scroll" style="margin-top:14px"><table class="t"><thead><tr><th>Method</th><th class="num">Precision@10</th><th class="num">Recall@10</th><th class="num">Hit rate@10</th><th class="num">NDCG@10</th></tr></thead><tbody>${d.ranking.map((r) => `<tr><td>${esc(r.method)}</td><td class="num">${r.precision.toFixed(3)}</td><td class="num">${r.recall.toFixed(3)}</td><td class="num">${r.hit_rate.toFixed(3)}</td><td class="num">${r.ndcg.toFixed(3)}</td></tr>`).join("")}</tbody></table></div>
      ${d.notes.map((n) => `<p class="notice">${esc(n)}</p>`).join("")}</div>`;
}

// ---------------------------------------------------------------- router
function route() {
  const h = location.hash.replace(/^#/, "") || "/";
  const [path, qs] = h.split("?");
  return { parts: path.split("/").filter(Boolean), q: new URLSearchParams(qs || "") };
}
let lastPath = "";
async function render(soft = false) {
  if (!S.cat) return;
  const { parts, q } = route();
  const app = $("#app");
  const path = parts.join("/") + "?" + q.toString();
  const y = window.scrollY;
  let html;
  const page = parts[0] || "";
  if (!S.rec && page !== "profile") html = spinner();
  else if (page === "course") html = await pageCourse(decodeURIComponent(parts[1] || "").toUpperCase());
  else if (page === "transcript") html = pageTranscript();
  else if (page === "profile") html = pageProfile();
  else if (page === "browse") html = pageBrowse(q);
  else if (page === "search") html = pageSearch(q);
  else if (page === "top") html = pageTop();
  else if (page === "watchlist") html = pageWatch();
  else if (page === "ratings") html = pageRatings();
  else if (page === "lab") html = pageLab(q);
  else html = pageHome();
  if (soft && page === "profile") return; // do not clobber a form being edited
  if (soft && page === "transcript" && S.draft) return;
  app.innerHTML = html;
  if (soft && path === lastPath) window.scrollTo(0, y); else if (path !== lastPath) window.scrollTo(0, 0);
  lastPath = path;
  document.title = titleFor(page, parts) + " | CoursePilot";
  $("#wlCount").textContent = S.watch.length;
  $$("#mainnav a").forEach((a) => a.classList.toggle("on", a.dataset.nav === page));
}
function titleFor(page, parts) {
  return { course: S.byCode[(parts[1] || "").toUpperCase()]?.title || "Course", transcript: "Transcript", profile: "Preferences", browse: "Browse",
    search: "Search", top: "Top rated", watchlist: "Saved courses", ratings: "Your ratings", lab: "Recommender Lab" }[page] || "Electives, rated and recommended";
}

// ---------------------------------------------------------------- rating modal
let rateCode = null, rateVal = 0;
function openRate(code) {
  rateCode = code; rateVal = S.ratings[code] || 0;
  $("#rateTitle").textContent = S.byCode[code].title;
  $("#rateRemove").style.display = S.ratings[code] ? "" : "none";
  paintStars(rateVal); $("#rateModal").classList.add("open");
}
function paintStars(v) {
  $("#rateStars").innerHTML = Array.from({ length: 10 }, (_, i) => `<button data-star="${i + 1}" class="${i + 1 === v ? "sel" : i < v ? "on" : ""}" aria-label="Rate ${i + 1} out of 10">${i + 1}</button>`).join("");
  $("#rateSave").disabled = !v;
}
$("#rateStars").addEventListener("mouseover", (e) => { const b = e.target.closest("[data-star]"); if (b) { $$("#rateStars button").forEach((x, i) => { x.classList.toggle("on", i < +b.dataset.star - 1); x.classList.toggle("sel", i === +b.dataset.star - 1); }); } });
$("#rateStars").addEventListener("mouseleave", () => paintStars(rateVal));
$("#rateStars").addEventListener("click", (e) => { const b = e.target.closest("[data-star]"); if (b) { rateVal = +b.dataset.star; paintStars(rateVal); } });
$("#rateSave").addEventListener("click", () => { S.ratings[rateCode] = rateVal; save(); closeModal(); toast(`Rated ${rateVal}/10 — updating recommendations`); refresh(); });
$("#rateRemove").addEventListener("click", () => { delete S.ratings[rateCode]; save(); closeModal(); refresh(); });
const closeModal = () => $("#rateModal").classList.remove("open");
$("#rateModal").addEventListener("click", (e) => { if (e.target.id === "rateModal" || e.target.closest("[data-close]")) closeModal(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeModal(); $("#drawer").classList.remove("open"); } });

// ---------------------------------------------------------------- events
document.addEventListener("click", async (e) => {
  const t = e.target;
  const w = t.closest("[data-watch]");
  if (w) { e.preventDefault(); const c = w.dataset.watch; const on = S.watch.includes(c); S.watch = on ? S.watch.filter((x) => x !== c) : S.watch.concat(c); save(); toast(on ? "Removed from saved courses" : "Saved"); render(true); return; }
  const r = t.closest("[data-rate]");
  if (r) { e.preventDefault(); openRate(r.dataset.rate); return; }
  const sc = t.closest("[data-scroll]");
  if (sc) { const tr = document.getElementById(sc.dataset.scroll); tr.scrollBy({ left: +sc.dataset.dir * tr.clientWidth * 0.9, behavior: "smooth" }); return; }
  const tb = t.closest("[data-tab]");
  if (tb) { location.hash = "#/lab?tab=" + tb.dataset.tab; return; }
  const tag = t.closest("[data-tag]");
  if (tag) { const k = tag.dataset.tag; const cur = S.profile.interests[k] || 0; if (cur >= 5) delete S.profile.interests[k]; else S.profile.interests[k] = cur ? cur + 1 : 3; paintTag(tag, k); return; }
  const sg = t.closest(".seg button");
  if (sg) { const name = sg.parentElement.dataset.seg; let v = sg.dataset.v; if (name === "year") v = +v; S.profile[name] = v; $$("button", sg.parentElement).forEach((b) => b.classList.toggle("on", b === sg)); return; }
  const del = t.closest("[data-del]");
  if (del) { readDraft(); S.draft.rows.splice(+del.dataset.del, 1); render(); return; }
  const act = t.closest("[data-act]")?.dataset.act;
  if (!act) return;
  if (act === "sample") { const txt = await (await fetch("/api/sample-transcript")).text(); const fd = new FormData(); fd.append("file", new Blob([txt], { type: "text/csv" }), "sample_transcript.csv"); parseUpload(fd); }
  else if (act === "parse-text") { const v = $("#pasteIn").value.trim(); if (!v) return toast("Paste some transcript text first"); const fd = new FormData(); fd.append("text", v); parseUpload(fd); }
  else if (act === "manual") { S.draft = { rows: [{ code: "", title: "", credits: 3, grade: "B", semester: "" }], unmatched: [], warnings: [] }; render(); }
  else if (act === "add-row") { readDraft(); S.draft.rows.push({ code: "", title: "", credits: 3, grade: "B", semester: "" }); render(); }
  else if (act === "cancel-draft") { S.draft = null; render(); }
  else if (act === "analyse") { readDraft(); S.transcript = S.draft.rows.filter((r) => (r.code || r.title) && r.grade).map(({ code, title, credits, grade, semester }) => ({ code, title, credits, grade, semester })); S.draft = null; S.detail = {}; save(); S.rec = null; render(); await refresh(); toast("Transcript analysed"); }
  else if (act === "edit-transcript") { S.draft = { rows: S.transcript.map((r) => Object.assign({}, r)), unmatched: [], warnings: [] }; render(); }
  else if (act === "new-transcript") { S.draft = null; S.transcript = []; save(); S.rec = null; render(); refresh(); }
  else if (act === "clear-transcript") { S.transcript = []; S.detail = {}; save(); S.rec = null; render(); refresh(); toast("Transcript removed from this browser"); }
  else if (act === "save-profile") { S.profile.query = $("#pQuery").value; S.profile.style = +$("#pStyle").value; save(); S.rec = null; location.hash = "#/"; await refresh(); toast("Preferences saved"); }
  else if (act === "reset-profile") { S.profile = Object.assign({}, DEFAULT_PROFILE, { interests: {} }); save(); render(); refresh(); }
  else if (act === "apply-weights") { S.weights = readWeights(); save(); await refresh(); toast("Hybrid weights applied"); }
  else if (act === "reset-weights") { S.weights = null; save(); render(); refresh(); }
  else if (act === "eval-weights") { $("#mixEval").innerHTML = spinner(); const d = await api("/api/lab/ranking", { weights: readWeights() }); const h = d.ranking.find((x) => x.key === "hybrid"); const base = d.ranking.find((x) => x.key === "random"); $("#mixEval").innerHTML = `<div class="stats" style="margin-top:10px"><div class="stat"><div class="k">NDCG@10</div><div class="v">${h.ndcg.toFixed(3)}</div><div class="small muted">random ${base.ndcg.toFixed(3)}</div></div><div class="stat"><div class="k">Recall@10</div><div class="v">${h.recall.toFixed(3)}</div></div><div class="stat"><div class="k">Hit rate</div><div class="v">${h.hit_rate.toFixed(3)}</div></div></div>`; }
});
function paintTag(el, k) { const v = S.profile.interests[k]; el.classList.toggle("on", !!v); el.textContent = cap(k) + (v ? ` · ${v}` : ""); }
document.addEventListener("contextmenu", (e) => { const tag = e.target.closest("[data-tag]"); if (tag) { e.preventDefault(); delete S.profile.interests[tag.dataset.tag]; paintTag(tag, tag.dataset.tag); } });
function readWeights() { const w = {}; $$("[data-w]").forEach((el) => { w[el.dataset.w] = +el.value; }); return w; }
document.addEventListener("input", (e) => {
  const t = e.target;
  if (t.dataset.w) { $("#wv-" + t.dataset.w).textContent = (+t.value).toFixed(2); $("#mixList").innerHTML = mixList(readWeights()); }
  if (t.id === "pStyle") $("#pStyleV").textContent = Math.round(t.value * 100) + "%";
});
document.addEventListener("change", (e) => {
  const t = e.target;
  if (t.id === "fileIn" && t.files[0]) { const fd = new FormData(); fd.append("file", t.files[0]); parseUpload(fd); }
  const { q } = route();
  if (t.id === "bSort") { q.set("sort", t.value); location.hash = "#/browse?" + q; }
  if (t.id === "bCat") { q.set("cat", t.value); location.hash = "#/browse?" + q; }
  if (t.id === "bOnly") { t.checked ? q.set("only", "eligible") : q.delete("only"); location.hash = "#/browse?" + q; }
});
["dragover", "dragleave", "drop"].forEach((ev) => document.addEventListener(ev, (e) => {
  const d = e.target.closest?.("#drop"); if (!d) return; e.preventDefault();
  d.classList.toggle("over", ev === "dragover");
  if (ev === "drop" && e.dataTransfer.files[0]) { const fd = new FormData(); fd.append("file", e.dataTransfer.files[0]); parseUpload(fd); }
}));

// search + suggestions
const sIn = $("#searchInput"), sug = $("#suggest");
sIn.addEventListener("input", () => {
  const codes = searchCodes(sIn.value, $("#searchScope").value).slice(0, 6);
  sug.innerHTML = codes.map((c) => `<a href="#/course/${c}">${img(c)}<div><b>${esc(S.byCode[c].title)}</b><span>${esc(c)} · ${S.byCode[c].meta.rating != null ? "★ " + fmt1(S.byCode[c].meta.rating) + " · " : ""}${esc(S.byCode[c].tags.join(", "))}</span></div></a>`).join("") +
    (codes.length ? `<a href="#/search?q=${encodeURIComponent(sIn.value)}&scope=${$("#searchScope").value}"><div><b style="color:var(--blue)">See all results for “${esc(sIn.value)}”</b></div></a>` : "");
  sug.classList.toggle("open", !!codes.length);
});
sIn.addEventListener("blur", () => setTimeout(() => sug.classList.remove("open"), 180));
$("#searchForm").addEventListener("submit", (e) => { e.preventDefault(); if (sIn.value.trim()) { location.hash = `#/search?q=${encodeURIComponent(sIn.value)}&scope=${$("#searchScope").value}`; sug.classList.remove("open"); sIn.blur(); } });

// drawer
$("#menuBtn").addEventListener("click", () => $("#drawer").classList.add("open"));
$("#drawerClose").addEventListener("click", () => $("#drawer").classList.remove("open"));
$("#drawer").addEventListener("click", (e) => { if (e.target.closest("a") || e.target.id === "drawer") $("#drawer").classList.remove("open"); });
function buildDrawer() {
  const groups = [
    ["", "Discover", [["#/", "Home"], ["#/top", "Highest-rated electives"], ["#/browse", "Browse all electives"], ["#/browse?cat=core", "Core courses"]]],
    ["", "You", [["#/transcript", "Transcript & grade predictions"], ["#/watchlist", "Saved courses"], ["#/ratings", "Your ratings"], ["#/profile", "Preferences"]]],
    ["", "Recommender Lab", [["#/lab", "The ten engines"], ["#/lab?tab=mixer", "Hybrid mixer"], ["#/lab?tab=eval", "Offline evaluation"]]],
    ["", "Topics", S.cat.tags.slice(0, 10).map((t) => ["#/browse?genre=" + encodeURIComponent(t), cap(t)])],
  ];
  $("#drawerGrid").innerHTML = groups.map(([i, h, links]) => `<div><h3>${h}</h3>${links.map(([href, l]) => `<a href="${href}">${esc(l)}</a>`).join("")}</div>`).join("");
}

// ---------------------------------------------------------------- boot
window.addEventListener("hashchange", () => { S.draft = location.hash.startsWith("#/transcript") ? S.draft : null; render(); });
(async function boot() {
  try {
    S.cat = await api("/api/catalogue");
    S.cat.courses.forEach((c) => { S.byCode[c.code] = c; });
    S.cat.tags.forEach((t, i) => { TAG_HUE[t] = (i * 137) % 360; });
    buildDrawer();
    pollImages();
    render();
    await refresh();
  } catch (e) {
    $("#app").innerHTML = `<div class="wrap page-head"><h1>CoursePilot could not start</h1><p>${esc(e.message)}</p></div>`;
  }
})();
})();
