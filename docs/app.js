"use strict";

const DEFAULT_PINNED = "강원영동병무지청";
const HQ = "병무청(본청·소속기관)";
const DEFENSE = "국방";
const TOPIC_NAMES = new Map([["mma", "병무·소속기관"], ["defense", DEFENSE]]);
const HOUR = 3_600_000;
const PERIODS = new Map([[24, "최근 24시간"], [48, "최근 48시간"], [72, "최근 72시간"], [168, "최근 7일"]]);
const KOREAN_DATE = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit",
});
const DISPLAY_DATE = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul", year: "numeric", month: "long", day: "numeric", weekday: "short",
});
const KOREAN_TIME = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit",
});
const PRIVATE_QUERY_KEYS = new Set([
  "apikey", "clientid", "clientsecret", "token", "accesstoken", "refreshtoken",
  "password", "passwd", "authorization", "credential", "signature", "sig", "sessionid",
  "xncpapigwapikey", "xncpapigwapikeyid",
]);

const byId = id => document.getElementById(id);
const state = {
  data: null,
  pinned: preference("mma_pinned_agency") || DEFAULT_PINNED,
  hours: Number(preference("mma_hours")) || 48,
  agency: "ALL",
  topic: "ALL",
  briefingPeriod: preference("mma_briefing_period") === "today" ? "today" : "previous",
  picked: new Set(),
  urgentOnly: false,
  keyword: "",
  tab: 0,
};

function preference(key, value) {
  try {
    if (value === undefined) return localStorage.getItem(key);
    localStorage.setItem(key, value);
  } catch {
    // 저장을 제한하는 브라우저에서도 현재 화면의 설정은 사용할 수 있다.
  }
  return null;
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function strings(value) {
  return Array.isArray(value) ? value.filter(value => typeof value === "string" && value.trim()) : [];
}

function text(value, fallback = "") {
  return typeof value === "string" && value.trim() ? value : fallback;
}

function safeArticleUrl(value) {
  if (typeof value !== "string" || value.length > 4096 ||
      /[\\\u0000-\u001f\u007f-\u009f\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]/u.test(value)) {
    return "";
  }
  const input = value.trim();
  if (!/^https?:\/\//i.test(input) || /\s/u.test(input)) return "";
  try {
    // URL()은 빈 호스트나 사용자정보 구분자까지 보정할 수 있으므로 원본도 검사한다.
    const authority = input.slice(input.indexOf("//") + 2).split(/[/?#]/, 1)[0];
    if (!authority || /[@%]/.test(authority) || authority.endsWith(":")) return "";
    const url = new URL(input);
    if (!["http:", "https:"].includes(url.protocol) || url.username || url.password || url.port === "0" ||
        !/^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?\.?$/i.test(url.hostname)) {
      return "";
    }
    for (const part of url.search.slice(1).split(/[&;]/)) {
      const parameter = new URLSearchParams(part);
      const key = [...parameter.keys()][0]?.toLowerCase().replace(/[^a-z0-9]/g, "") || "";
      if (PRIVATE_QUERY_KEYS.has(key) || /^(xamz|xgoog)/.test(key)) return "";
      if (key === "key" && !/^[0-9]{1,20}$/.test([...parameter.values()][0] || "")) return "";
    }
    url.hash = "";
    return url.href;
  } catch {
    return "";
  }
}

function readSnapshot(value) {
  const generated = Date.parse(value?.generated_at);
  if (!Number.isFinite(generated) || !Array.isArray(value.agencies) || !Array.isArray(value.articles)) {
    throw new Error("Invalid briefing");
  }
  const agencies = [...new Set(strings(value.agencies))];
  const articles = value.articles.flatMap(row => {
    const date = Date.parse(row?.published_at);
    const title = articleText(text(row?.title));
    const summary = articleText(text(row?.summary));
    if (!Number.isFinite(date) || !title || isLegacyLocationOnly(title, summary)) return [];
    const category = row.category === "defense" || row.agency === DEFENSE ? "defense" : "mma";
    const link = safeArticleUrl(row.link);
    let press = text(row.press, "언론사 미상");
    // 이전 캐시에 있는 지역지 보도도 정식 제호로 표시한다.
    if (link && /(^|\.)gndomin\.com$/i.test(new URL(link).hostname)) press = "경남도민신문";
    if (press === "gndomin.com") press = "경남도민신문";
    const related = [...new Set(strings(row.related_press).map(name =>
      name === "gndomin.com" ? "경남도민신문" : name))].filter(name => name !== press);
    return [{
      date, title, link, press, related, category,
      summary, agency: category === "defense" ? DEFENSE : text(row.agency, HQ),
      urgent: strings(row.urgent_hits), major: row.is_major === true,
    }];
  });
  if (!agencies.length || (value.articles.length && !articles.length)) throw new Error("Invalid briefing");
  return { generated, agencies, articles, partial: Number(value.error_count) > 0 };
}

function setZoom(scale) {
  if (![0.9, 1, 1.15].includes(scale)) scale = 1;
  document.documentElement.style.setProperty("--font-scale", scale);
  document.querySelectorAll("[data-scale]").forEach(button => {
    button.setAttribute("aria-pressed", String(Number(button.dataset.scale) === scale));
  });
  preference("mma_font_scale", String(scale));
}

const tabs = [byId("btnTabNews"), byId("btnTabStats")];
function switchTab(index, focus = false) {
  state.tab = index;
  tabs.forEach((tab, position) => {
    const active = position === index;
    tab.tabIndex = active ? 0 : -1;
    tab.setAttribute("aria-selected", String(active));
    byId(tab.getAttribute("aria-controls")).hidden = !active;
  });
  if (focus) tabs[index].focus();
  render();
}

function timeFiltered() {
  const { generated, articles } = state.data;
  return articles.filter(article => article.date >= generated - state.hours * HOUR && article.date <= generated);
}

function matchingArticles(base = timeFiltered()) {
  const keyword = state.keyword.trim().toLocaleLowerCase("ko-KR");
  return base.filter(article => {
    if (state.topic !== "ALL" && article.category !== state.topic) return false;
    if (state.urgentOnly && !article.urgent.length) return false;
    const searchable = [article.title, article.summary, article.press, ...article.related];
    return !keyword || searchable.some(value => value.toLocaleLowerCase("ko-KR").includes(keyword));
  });
}

function visibleArticles(matches = matchingArticles()) {
  return matches.filter(article => state.agency === "ALL" || article.agency === state.agency)
    .sort((a, b) => Number(b.agency === state.pinned) - Number(a.agency === state.pinned) || b.date - a.date);
}

function fillOptions(select, entries) {
  select.replaceChildren(...entries.map(([value, label]) => new Option(label, value)));
}

function renderAgencyControls(matches) {
  const counts = new Map();
  matches.filter(article => article.category === "mma")
    .forEach(article => counts.set(article.agency, (counts.get(article.agency) || 0) + 1));
  const defenseOnly = state.topic === "defense";
  const agencies = [...new Set([state.pinned, HQ, ...state.data.agencies])].filter(Boolean);
  const options = [["ALL", `전체 (${matches.length})`]];
  agencies.forEach(agency => {
    options.push([agency, `${agency} (${counts.get(agency) || 0})`]);
  });
  const select = byId("agencySelect");
  byId("pinnedSelect").disabled = defenseOnly;
  byId("agencyMobile").hidden = defenseOnly;
  fillOptions(select, options);
  select.value = state.agency;
  const container = byId("agencyChips");
  container.hidden = defenseOnly;
  const focused = container.contains(document.activeElement) ? document.activeElement.dataset.agency : null;
  container.replaceChildren(...options.map(([agency, label]) => {
    const active = agency === state.agency;
    const chip = element("button", active ? "chip active" : "chip", label);
    chip.type = "button";
    chip.dataset.agency = agency;
    chip.setAttribute("aria-pressed", String(active));
    chip.addEventListener("click", () => {
      state.agency = agency;
      updateStatus("");
      render();
    });
    return chip;
  }));
  if (focused) Array.from(container.children).find(chip => chip.dataset.agency === focused)?.focus();
}

function pressLabel(article) {
  return article.related.length ? `${article.press} 외 ${article.related.length}곳` : article.press;
}

function articleText(value) {
  return value.replace(/(?:https?:\/\/|www\.)[^\s<>"'()[\]]+/giu, " ")
    .replace(/\s+/gu, " ").replace(/\s+[|·–—-]\s*$/u, "").trim();
}

function isLegacyLocationOnly(title, summary) {
  // 이전 정상 캐시에 남아 있을 수 있는 병무청역·점포명 사례도 화면에서 제외한다.
  const merged = `${title} ${summary}`;
  const cleaned = merged.replace(/병무\s*청\s*역\s*(?:점|세권|사)?(?=$|[^가-힣]|에서|으로|인근|주변|은|는|이|가|에|의|도)/gu, " ");
  return cleaned !== merged &&
    !/병무\s*(?:지\s*)?청|병역|사회\s*복무|입영|징병\s*검사|기술\s*행정병|대체\s*복무/u.test(cleaned);
}

function articleExcerpt(article) {
  const summary = article.summary;
  const withoutEnding = value => value.replace(/[ .…]+$/u, "");
  if (!summary || withoutEnding(summary) === withoutEnding(article.title)) return "";
  const sentences = summary.match(/.+?(?:[.!?](?=\s|$)|$)/gu) || [];
  const excerpt = sentences.slice(0, 2).join("").trim();
  if (excerpt.length <= 175) return excerpt;
  const cut = excerpt.lastIndexOf(" ", 174);
  return excerpt.slice(0, cut > 145 ? cut : 175).replace(/[ .…]+$/u, "") + "…";
}

function briefingStart(now) {
  const midnight = Date.parse(`${KOREAN_DATE.format(now)}T00:00:00+09:00`);
  return midnight - (state.briefingPeriod === "previous" ? 24 * HOUR : 0);
}

function briefingArticles(articles, now) {
  const start = briefingStart(now);
  return articles.filter(article => article.date >= start && article.date <= now);
}

function articleKey(article) {
  return article.link || `${article.date} ${article.title}`;
}

function pickArticle(article) {
  const key = articleKey(article);
  const label = element("label", "article-choice");
  const input = element("input");
  input.type = "checkbox";
  input.dataset.articlePick = key;
  input.checked = state.picked.has(key);
  input.setAttribute("aria-label", `브리핑에 담기 ${article.title}`);
  input.addEventListener("change", () => {
    if (input.checked) state.picked.add(key);
    else state.picked.delete(key);
    syncPicks();
  });
  label.append(input, "브리핑에 담기");
  return label;
}

function syncPicks() {
  document.querySelectorAll("[data-article-pick]").forEach(input => {
    input.checked = state.picked.has(input.dataset.articlePick);
  });
  updateStatus("");
  renderReportControls();
}

function renderReportControls() {
  const report = todayBriefing();
  const hasPicks = state.picked.size > 0;
  byId("clearPicks").hidden = !hasPicks;
  byId("todayCount").textContent = hasPicks
    ? `선택 ${state.picked.size}건 · 현재 조건에서 내보낼 기사 ${report.count}건`
    : `브리핑 기간 기사 ${report.count}건 · 기사를 선택하면 선택한 기사만 저장`;
  for (const id of ["copyBtn", "printBtn", "hwpxBtn"]) byId(id).disabled = report.count === 0;
}

function headlineScore(article) {
  return [Number(article.urgent.length > 0), article.related.length, Number(article.major), article.date];
}

let renderedDay = "";

function renderHeadlines(articles, date) {
  const today = byId("todayDate");
  renderedDay = KOREAN_DATE.format(date);
  today.dateTime = renderedDay;
  today.textContent = DISPLAY_DATE.format(date);
  byId("todayNews").hidden = false;
  byId("headlineEmpty").hidden = articles.length > 0;
  const ordered = [...articles].sort((a, b) => {
    const left = headlineScore(a);
    const right = headlineScore(b);
    return right[0] - left[0] || right[1] - left[1] || right[2] - left[2] || right[3] - left[3];
  });
  const featured = ordered.slice(0, 3);
  if (featured.length === 3 && featured.every(article => article.category === featured[0].category)) {
    const other = ordered.find(article => article.category !== featured[0].category);
    if (other) featured[2] = other;
  }
  byId("headlineList").replaceChildren(...featured.map(article => {
    const item = element("li", "headline-card");
    const meta = element("div", "headline-meta");
    meta.append(element("span", "headline-agency", article.agency));
    if (article.urgent.length) meta.append(element("span", "badge badge-urgent", "긴급"));
    const title = element("h3", "headline-title");
    addArticleLink(title, article, article.title);
    item.append(meta, title);
    const excerpt = articleExcerpt(article);
    if (excerpt) item.append(element("p", "headline-excerpt", excerpt));
    item.append(pickArticle(article));
    return item;
  }));
}

function addArticleLink(node, article, label) {
  if (!article.link) {
    node.append(label);
    return;
  }
  const link = element("a", "art-link", label);
  link.href = article.link;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  node.append(link);
}

function articleCard(article, canPick) {
  const card = element("article", article.urgent.length ? "article-card urgent" : "article-card");
  const head = element("div", "card-head");
  head.append(element("span", "badge badge-agency", article.agency));
  if (article.urgent.length) head.append(element("span", "badge badge-urgent", `긴급 ${article.urgent.join(", ")}`));
  if (article.major) head.append(element("span", "badge badge-major", "주요 언론사"));
  head.append(element("span", "press-txt", pressLabel(article)));
  const date = element("time", "date-txt", KOREAN_TIME.format(article.date));
  date.dateTime = new Date(article.date).toISOString();
  head.append(date);
  const title = element("h3", "article-title");
  addArticleLink(title, article, article.title);
  card.append(head, title);
  if (article.summary) card.append(element("p", "art-summary", article.summary));
  if (!article.link) card.append(element("p", "link-unavailable", "원문 주소를 확인할 수 없습니다."));
  if (article.related.length) {
    card.append(element("p", "art-also", `함께 보도한 언론사 ${article.related.join(", ")}`));
  }
  if (canPick) card.append(pickArticle(article));
  return card;
}

function renderStats(base) {
  const agency = new Map(), topic = new Map(), day = new Map(), press = new Map(), urgent = new Map();
  const bump = (map, key) => map.set(key, (map.get(key) || 0) + 1);
  base.forEach(article => {
    if (article.category === "mma") bump(agency, article.agency);
    bump(topic, TOPIC_NAMES.get(article.category));
    bump(day, KOREAN_DATE.format(article.date));
    [article.press, ...article.related].forEach(name => bump(press, name));
    article.urgent.forEach(keyword => bump(urgent, keyword));
  });
  const byCount = map => [...map.entries()].sort((a, b) => b[1] - a[1]);
  function statCard(title, entries) {
    const card = element("section", "stat-card");
    card.append(element("h3", "stat-title", title));
    if (!entries.length) card.append(element("p", "stats-message", "집계할 기사가 없습니다."));
    const maximum = Math.max(1, ...entries.map(([, value]) => value));
    entries.forEach(([label, value]) => {
      const row = element("div", "bar-row");
      const track = element("div", "bar-track");
      track.setAttribute("aria-hidden", "true");
      const fill = element("div", "bar-fill");
      fill.style.width = `${100 * value / maximum}%`;
      track.append(fill);
      row.append(element("span", "bar-label", label), track, element("span", "bar-val", `${value}건`));
      card.append(row);
    });
    return card;
  }
  const grid = element("div", "stat-grid");
  grid.append(statCard("기관별 보도 건수", byCount(agency)), statCard("날짜별 보도 추이", [...day].sort()));
  byId("statsContent").replaceChildren(
    statCard("보도 구분별 건수", byCount(topic)), grid,
    statCard("보도가 많은 언론사 10곳 (함께 보도한 언론사 포함)", byCount(press).slice(0, 10)),
    statCard("긴급 키워드 현황", byCount(urgent)),
  );
}

function render() {
  if (!state.data) return;
  const base = timeFiltered();
  if (state.tab === 1) {
    renderStats(base);
    return;
  }
  const topicBase = state.topic === "ALL" ? base : base.filter(article => article.category === state.topic);
  const matches = matchingArticles(topicBase);
  renderAgencyControls(matches);
  const selected = visibleArticles(matches);
  const now = Date.now();
  const daily = briefingArticles(selected, now);
  const eligible = new Set(daily.map(articleKey));
  renderHeadlines(daily, now);
  renderReportControls();
  const counts = [
    ["조회 기간 기사", topicBase.length],
    [state.topic === "defense" ? DEFENSE : state.pinned,
      topicBase.filter(article => state.topic === "defense" ? article.category === "defense" : article.agency === state.pinned).length],
    ["긴급 키워드 포함", topicBase.filter(article => article.urgent.length).length],
    ["주요 언론사 대표 기사", topicBase.filter(article => article.major).length],
  ];
  byId("kpiNews").replaceChildren(...counts.map(([label, count], index) => {
    const card = element("div", index === 2 ? "kpi-card danger" : "kpi-card");
    card.append(element("div", "kpi-label", label), element("div", "kpi-value", `${count}건`));
    return card;
  }));
  const result = byId("resultMeta");
  const message = `검색 조건에 맞는 기사 ${selected.length}건`;
  if (result.textContent !== message) result.textContent = message;
  byId("csvBtn").disabled = !selected.length;
  byId("articleList").replaceChildren(...(selected.length ? selected.map(article => articleCard(article, eligible.has(articleKey(article)))) : [
    element("p", "empty-state", "검색 조건에 맞는 기사가 없습니다. 조회 기간을 넓히거나 검색어를 지워 주세요."),
  ]));
}

function updateStatus(message) {
  byId("actionStatus").textContent = message;
  if (!message) byId("csvStatus").textContent = "";
}

function csvCell(value) {
  value = String(value ?? "");
  const normalized = value.normalize("NFKC");
  const leading = normalized.match(/^[\s\p{Cc}\p{Cf}]*/u)[0];
  if (/[\t\r\n]/.test(leading) || /^[=+\-@]/.test(normalized.slice(leading.length))) value = "'" + value;
  return '"' + value.replaceAll('"', '""') + '"';
}

function downloadCsv() {
  const articles = visibleArticles();
  if (!articles.length) return;
  const rows = [
    ["보도 구분", "기관", "보도 시각 (한국시간)", "제목", "대표 언론사", "함께 보도한 언론사", "긴급 키워드", "요약"],
    ...articles.map(a => [TOPIC_NAMES.get(a.category), a.category === "mma" ? a.agency : "", KOREAN_TIME.format(a.date), a.title, a.press,
      a.related.join(", "), a.urgent.join(", "), articleExcerpt(a)]),
  ];
  const blob = new Blob(["\uFEFF", rows.map(row => row.map(csvCell).join(",")).join("\r\n") + "\r\n"],
    { type: "text/csv;charset=utf-8" });
  downloadFile(blob, `스마트-병무-언론브리핑-${KOREAN_DATE.format(state.data.generated)}.csv`);
  byId("csvStatus").textContent = `기사 ${articles.length}건을 CSV 파일로 저장하도록 요청했습니다.`;
}

function downloadFile(blob, name) {
  const url = URL.createObjectURL(blob);
  const link = element("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30_000);
}

function todayBriefing() {
  const now = Date.now();
  const date = KOREAN_DATE.format(now);
  const firstDate = KOREAN_DATE.format(briefingStart(now));
  const articles = state.data ? briefingArticles(visibleArticles(), now).filter(article =>
    (!state.picked.size || state.picked.has(articleKey(article)))) : [];
  const groups = Array.from(TOPIC_NAMES, ([category, name]) => ({
    name,
    items: articles.filter(article => article.category === category).map((article, index) => {
      const press = articleText(article.press);
      const publisher = press && press !== "언론사 미상" && !/\.[a-z]{2,}\b/i.test(press) ? `[${press}] ` : "";
      return { title: `${index + 1}. ${publisher}${article.title}`, summary: articleExcerpt(article) };
    }),
  })).filter(group => group.items.length);
  return {
    date,
    title: "오늘의 병무 언론브리핑",
    subtitle: `${firstDate === date ? date : `${firstDate} ~ ${date}`} (한국시간) · ${articles.length}건`,
    groups,
    count: articles.length,
  };
}

async function copyToday() {
  const briefing = todayBriefing();
  if (!briefing.count) {
    updateStatus("현재 조건에 맞는 브리핑 기사가 없습니다.");
    return;
  }
  const blocks = briefing.groups.map(group => [`[${group.name}]`, ...group.items.map(item =>
    [item.title, item.summary].filter(Boolean).join("\n"))].join("\n\n"));
  const content = [briefing.title, briefing.subtitle, "", blocks.join("\n\n")].join("\n");
  try {
    await navigator.clipboard.writeText(content);
    updateStatus(`브리핑 기사 ${briefing.count}건을 복사했습니다.`);
  } catch {
    const dialog = byId("copyDialog");
    byId("manualCopy").value = content;
    dialog.showModal();
    byId("manualCopy").focus();
    byId("manualCopy").select();
  }
}

let hwpxPending = false;
async function downloadTodayHwpx() {
  const briefing = todayBriefing();
  if (!briefing.count || hwpxPending) return;
  hwpxPending = true;
  const button = byId("hwpxBtn");
  button.setAttribute("aria-busy", "true");
  updateStatus("오늘 브리핑 파일을 만드는 중입니다.");
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 10_000);
  try {
    const response = await fetch("./hwpx-template.json", { cache: "no-store", redirect: "error", signal: controller.signal });
    if (!response.ok) throw new Error("HWPX template unavailable");
    const blob = buildBriefingHwpx(await response.json(), briefing);
    downloadFile(blob, `오늘의-병무-언론브리핑-${briefing.date}.hwpx`);
    updateStatus(`브리핑 기사 ${briefing.count}건을 HWPX 파일로 저장하도록 요청했습니다.`);
  } catch {
    updateStatus("HWPX 파일을 만들지 못했습니다. 인터넷 연결을 확인한 뒤 다시 시도해 주세요.");
  } finally {
    clearTimeout(timeout);
    hwpxPending = false;
    button.removeAttribute("aria-busy");
  }
}

function preparePrint() {
  const report = byId("printReport");
  const briefing = todayBriefing();
  const header = element("header");
  header.append(element("h1", "", briefing.title), element("p", "", briefing.subtitle));
  report.replaceChildren(header, ...briefing.groups.map(group => {
    const section = element("section");
    section.append(element("h2", "print-topic", group.name), ...group.items.map(item => {
      const card = element("article", "print-article");
      card.append(element("h3", "", item.title));
      if (item.summary) card.append(element("p", "", item.summary));
      return card;
    }));
    return section;
  }));
  if (!briefing.count) report.append(element("p", "", "현재 조건에 맞는 브리핑 기사가 없습니다."));
}

let loading = false;
async function loadBriefing() {
  if (loading) return;
  loading = true;
  const retry = byId("retryBtn");
  const retryHadFocus = document.activeElement === retry;
  retry.disabled = true;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 10_000);
  try {
    const response = await fetch("./data.json", { cache: "no-store", redirect: "error", signal: controller.signal });
    if (!response.ok) throw new Error("Briefing unavailable");
    const snapshot = readSnapshot(await response.json());
    const fallback = response.headers.get("X-Briefing-Offline") === "1";
    const previous = state.data;
    if (!previous || snapshot.generated > previous.generated) {
      state.data = snapshot;
      const keys = new Set(snapshot.articles.map(articleKey));
      state.picked = new Set([...state.picked].filter(key => keys.has(key)));
      if (!snapshot.agencies.includes(state.pinned)) {
        state.pinned = snapshot.agencies.includes(DEFAULT_PINNED) ? DEFAULT_PINNED : snapshot.agencies[0];
      }
      if (state.agency !== "ALL" && !snapshot.agencies.includes(state.agency)) state.agency = "ALL";
      if (!previous || previous.agencies.join("\0") !== snapshot.agencies.join("\0")) {
        fillOptions(byId("pinnedSelect"), snapshot.agencies.map(name => [name, name]));
      }
      byId("pinnedSelect").value = state.pinned;
      byId("pinnedSelect").disabled = false;
      byId("agencySelect").disabled = false;
    }
    if (!previous || snapshot.generated > previous.generated || (state.tab === 0 && renderedDay !== KOREAN_DATE.format(Date.now()))) {
      render();
    }
    const generated = state.data.generated;
    const status = [`자료 기준 ${KOREAN_TIME.format(generated)} (한국시간)`];
    if (fallback) status.push("저장된 기사 표시 중");
    else if (Date.now() - generated > 36 * HOUR) status.push("최근 갱신 지연");
    else if (state.data.partial) status.push("일부 기사 수집 지연");
    byId("metaLine").textContent = status.join(" · ");
    if (retryHadFocus) byId("searchInput").focus();
    byId("loadError").hidden = true;
  } catch {
    if (state.data && state.tab === 0 && renderedDay !== KOREAN_DATE.format(Date.now())) render();
    byId("metaLine").textContent = state.data ? "최신 기사를 확인하지 못해 기존 자료를 표시합니다." : "기사를 불러오지 못했습니다.";
    if (!state.data) {
      byId("resultMeta").textContent = "";
      byId("loadError").hidden = false;
      byId("statsContent").textContent = "기사 목록에서 다시 불러오기를 시도해 주세요.";
    }
  } finally {
    clearTimeout(timeout);
    loading = false;
    retry.disabled = false;
    if (retryHadFocus && !byId("loadError").hidden) retry.focus();
  }
}

function init() {
  setZoom(Number(preference("mma_font_scale")));
  if (matchMedia("(max-width: 719px)").matches) byId("articleFilters").open = false;
  byId("topicSelect").addEventListener("change", event => {
    state.topic = event.target.value;
    state.agency = "ALL";
    updateStatus("");
    render();
  });
  byId("briefingPeriod").value = state.briefingPeriod;
  byId("briefingPeriod").addEventListener("change", event => {
    state.briefingPeriod = event.target.value;
    preference("mma_briefing_period", state.briefingPeriod);
    updateStatus("");
    render();
  });
  byId("clearPicks").addEventListener("click", () => {
    state.picked.clear();
    byId("briefingPeriod").focus();
    syncPicks();
  });
  document.querySelectorAll("[data-scale]").forEach(button => {
    button.addEventListener("click", () => setZoom(Number(button.dataset.scale)));
  });
  tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => switchTab(index));
    tab.addEventListener("keydown", event => {
      const targets = { ArrowLeft: 1 - index, ArrowRight: 1 - index, Home: 0, End: 1 };
      if (!Object.hasOwn(targets, event.key)) return;
      event.preventDefault();
      switchTab(targets[event.key], true);
    });
  });
  if (!PERIODS.has(state.hours)) state.hours = 48;
  for (const id of ["hoursSelect", "statsHours"]) {
    byId(id).value = String(state.hours);
    byId(id).addEventListener("change", event => {
      state.hours = Number(event.target.value);
      byId("hoursSelect").value = byId("statsHours").value = String(state.hours);
      preference("mma_hours", String(state.hours));
      updateStatus("");
      render();
    });
  }
  byId("pinnedSelect").addEventListener("change", event => {
    state.pinned = event.target.value;
    preference("mma_pinned_agency", state.pinned);
    render();
  });
  byId("agencySelect").addEventListener("change", event => {
    state.agency = event.target.value;
    updateStatus("");
    render();
  });
  byId("searchInput").addEventListener("input", event => {
    state.keyword = event.target.value;
    updateStatus("");
    render();
  });
  byId("urgentBtn").addEventListener("click", event => {
    state.urgentOnly = !state.urgentOnly;
    event.currentTarget.setAttribute("aria-pressed", String(state.urgentOnly));
    event.currentTarget.classList.toggle("active", state.urgentOnly);
    updateStatus("");
    render();
  });
  byId("csvBtn").addEventListener("click", downloadCsv);
  byId("copyBtn").addEventListener("click", copyToday);
  byId("hwpxBtn").addEventListener("click", downloadTodayHwpx);
  byId("printBtn").addEventListener("click", () => {
    preparePrint();
    window.print();
  });
  byId("closeCopy").addEventListener("click", () => byId("copyDialog").close());
  byId("copyDialog").addEventListener("close", () => byId("copyBtn").focus());
  byId("retryBtn").addEventListener("click", loadBriefing);
  window.addEventListener("beforeprint", preparePrint);
  window.addEventListener("online", loadBriefing);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) loadBriefing();
  });
  setInterval(() => { if (!document.hidden) loadBriefing(); }, 5 * 60_000);
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("./sw.js", { updateViaCache: "none" }).catch(() => {});
    navigator.serviceWorker.addEventListener("controllerchange", loadBriefing);
  }
  loadBriefing();
}

init();
