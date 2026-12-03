"use strict";

const DEFAULT_PINNED = "강원영동병무지청";
const HQ = "병무청(본청·소속기관)";
const HOUR = 3_600_000;
const PERIODS = new Map([[24, "최근 24시간"], [48, "최근 48시간"], [72, "최근 72시간"], [168, "최근 7일"]]);
const TOPICS = [
  ["병역판정검사", ["병역판정검사", "신체검사", "판정검사", "검사장"]],
  ["사회복무요원", ["사회복무요원", "사회복무", "복무기관"]],
  ["현역병·모집병", ["현역병", "모집병", "입영", "동반입대", "상근예비역"]],
  ["채용·인사", ["채용", "합격자", "임기제", "공고", "모집"]],
  ["병역면탈·단속", ["면탈", "기피", "단속", "수사", "적발", "포렌식"]],
  ["병역진로·홍보", ["진로설계", "설명회", "병역명문가", "캠페인", "청렴", "모니터단"]],
  ["제도·디지털", ["디지털", "플랫폼", "개정", "병역법", "휴무", "점검"]],
];
const KOREAN_DATE = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit",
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
    if (!Number.isFinite(date) || !text(row?.title)) return [];
    const press = text(row.press, "언론사 미상");
    const related = [...new Set(strings(row.related_press))].filter(name => name !== press);
    return [{
      date, title: text(row.title), link: safeArticleUrl(row.link), press, related,
      summary: text(row.summary), agency: text(row.agency, HQ),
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
  matches.forEach(article => counts.set(article.agency, (counts.get(article.agency) || 0) + 1));
  const agencies = [...new Set([state.pinned, HQ, ...state.data.agencies])].filter(Boolean);
  const options = [["ALL", `전체 기관 (${matches.length})`]];
  agencies.forEach(agency => {
    options.push([agency, `${agency} (${counts.get(agency) || 0})`]);
  });
  const select = byId("agencySelect");
  fillOptions(select, options);
  select.value = state.agency;
  const container = byId("agencyChips");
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

function summarize(articles) {
  if (!articles.length) return [];
  const offices = new Set(articles.map(a => a.agency));
  const topics = TOPICS.map(([label, keywords]) => [label, articles.filter(a =>
    keywords.some(keyword => a.title.includes(keyword) || a.summary.includes(keyword))).length])
    .filter(([, count]) => count > 0).sort((a, b) => b[1] - a[1]).slice(0, 3);
  const urgent = articles.filter(a => a.urgent.length).sort((a, b) => b.date - a.date);
  const featured = articles.reduce((a, b) => a.related.length > b.related.length ||
    (a.related.length === b.related.length && a.date >= b.date) ? a : b);
  const label = featured.related.length ? "여러 언론사가 보도한 기사" : "가장 최근 기사";
  const describe = a => `${a.agency} · ${a.title} (${pressLabel(a)})`;
  const rows = [{ label: "보도 현황", value: `${offices.size}개 기관 관련 기사 ${articles.length}건` }];
  if (topics.length) rows.push({ label: "주요 주제", value: topics.map(([name, count]) => `${name} ${count}건`).join(" · ") });
  rows.push({
    label: "긴급 키워드", urgent: urgent.length > 0,
    value: urgent.length ? `${urgent.length}건 · ${describe(urgent[0])}` : "해당 기사 없음",
  });
  rows.push({ label, value: describe(featured) });
  return rows;
}

function summaryList(rows) {
  const list = element("ul", "summary-list");
  for (const row of rows) {
    const item = element("li");
    item.append(element("strong", row.urgent ? "summary-urgent" : "", row.label), ` ${row.value}`);
    list.append(item);
  }
  return list;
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

function articleCard(article) {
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
  return card;
}

function renderStats(base) {
  const agency = new Map(), day = new Map(), press = new Map(), urgent = new Map();
  const bump = (map, key) => map.set(key, (map.get(key) || 0) + 1);
  base.forEach(article => {
    bump(agency, article.agency);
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
    grid, statCard("보도가 많은 언론사 10곳 (함께 보도한 언론사 포함)", byCount(press).slice(0, 10)),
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
  const matches = matchingArticles(base);
  renderAgencyControls(matches);
  const selected = visibleArticles(matches);
  const summary = summarize(selected);
  byId("execSummary").hidden = false;
  byId("summaryCopyBtn").disabled = !summary.length;
  byId("summaryContent").replaceChildren(summary.length ? summaryList(summary) :
    element("p", "summary-empty", "검색 조건에 맞는 기사가 없습니다."));
  const counts = [
    ["조회 기간 기사", base.length],
    [state.pinned, base.filter(article => article.agency === state.pinned).length],
    ["긴급 키워드 포함", base.filter(article => article.urgent.length).length],
    ["주요 언론사 대표 기사", base.filter(article => article.major).length],
  ];
  byId("kpiNews").replaceChildren(...counts.map(([label, count], index) => {
    const card = element("div", index === 2 ? "kpi-card danger" : "kpi-card");
    card.append(element("div", "kpi-label", label), element("div", "kpi-value", `${count}건`));
    return card;
  }));
  const result = byId("resultMeta");
  const message = `검색 조건에 맞는 기사 ${selected.length}건`;
  if (result.textContent !== message) result.textContent = message;
  for (const id of ["csvBtn", "copyBtn", "printBtn"]) byId(id).disabled = !selected.length;
  byId("articleList").replaceChildren(...(selected.length ? selected.map(articleCard) : [
    element("p", "empty-state", "검색 조건에 맞는 기사가 없습니다. 조회 기간을 넓히거나 검색어를 지워 주세요."),
  ]));
}

function updateStatus(message) {
  byId("actionStatus").textContent = message;
  if (!message) byId("summaryStatus").textContent = "";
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
    ["기관", "보도 시각 (한국시간)", "제목", "대표 언론사", "함께 보도한 언론사", "긴급 키워드", "요약", "원문 주소"],
    ...articles.map(a => [a.agency, KOREAN_TIME.format(a.date), a.title, a.press,
      a.related.join(", "), a.urgent.join(", "), a.summary, a.link]),
  ];
  const blob = new Blob(["\uFEFF", rows.map(row => row.map(csvCell).join(",")).join("\r\n") + "\r\n"],
    { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = element("a");
  link.href = url;
  link.download = `스마트-병무-언론브리핑-${KOREAN_DATE.format(state.data.generated)}.csv`;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30_000);
  updateStatus(`기사 ${articles.length}건을 CSV 파일로 저장하도록 요청했습니다.`);
}

function plainLine(value) {
  return value.replace(/[\r\n\t\u2028\u2029]+/g, " ").trim();
}

function reportContext() {
  return [
    PERIODS.get(state.hours), state.agency === "ALL" ? "전체 기관" : state.agency,
    state.keyword.trim() ? `검색어 ${plainLine(state.keyword)}` : "",
    state.urgentOnly ? "긴급 이슈만" : "",
  ].filter(Boolean).join(" · ");
}

async function copyToday() {
  const today = KOREAN_DATE.format(Date.now());
  const articles = visibleArticles().filter(article => KOREAN_DATE.format(article.date) === today);
  if (!articles.length) {
    updateStatus("현재 검색 조건에 맞는 오늘 기사가 없습니다. 오늘은 한국시간을 기준으로 합니다.");
    return;
  }
  const lines = articles.map((article, index) => [
    `${index + 1}. ${plainLine(article.title)}`,
    `   ${plainLine(article.agency)} · ${plainLine(pressLabel(article))} · ${KOREAN_TIME.format(article.date)}`,
    article.urgent.length ? `   긴급 키워드 ${plainLine(article.urgent.join(", "))}` : "",
    article.summary ? `   ${plainLine(article.summary)}` : "",
    article.link ? `   ${article.link}` : "",
  ].filter(Boolean).join("\n"));
  const content = [`스마트 병무 언론브리핑 | ${today} (한국시간) · ${articles.length}건`,
    reportContext(), "", ...lines].join("\n");
  await copyText(content, `오늘 기사 ${articles.length}건을 복사했습니다.`, "오늘 브리핑 텍스트", "copyBtn");
}

async function copySummary() {
  const rows = summarize(visibleArticles());
  if (!rows.length) return;
  const content = [
    `스마트 병무 언론브리핑 핵심 요약 | ${KOREAN_TIME.format(state.data.generated)} (한국시간)`,
    reportContext(), ...rows.map(row => `- ${row.label} ${plainLine(row.value)}`),
  ].join("\n");
  await copyText(content, "핵심 요약을 복사했습니다.", "핵심 요약 텍스트", "summaryCopyBtn");
}

async function copyText(content, message, title, buttonId) {
  try {
    await navigator.clipboard.writeText(content);
    const status = buttonId === "summaryCopyBtn" ? byId("summaryStatus") : byId("actionStatus");
    status.textContent = message;
  } catch {
    const dialog = byId("copyDialog");
    dialog.dataset.opener = buttonId;
    byId("copyTitle").textContent = title;
    byId("manualCopy").value = content;
    dialog.showModal();
    byId("manualCopy").focus();
    byId("manualCopy").select();
  }
}

function preparePrint() {
  const report = byId("printReport");
  if (!state.data) {
    report.replaceChildren(element("p", "", "인쇄할 기사가 없습니다."));
    return;
  }
  const articles = visibleArticles();
  const summary = summarize(articles);
  const header = element("header");
  header.append(element("h1", "", "스마트 병무 언론브리핑"),
    element("p", "", `자료 기준 ${KOREAN_TIME.format(state.data.generated)} (한국시간) · 기사 ${articles.length}건`),
    element("p", "", reportContext()));
  if (summary.length) header.append(summaryList(summary));
  report.replaceChildren(header, ...articles.map((article, index) => {
    const card = element("article", "print-article");
    card.append(element("h2", "", `${index + 1}. ${article.title}`),
      element("p", "", `${article.agency} · ${pressLabel(article)} · ${KOREAN_TIME.format(article.date)}`));
    if (article.related.length) card.append(element("p", "", `함께 보도한 언론사 ${article.related.join(", ")}`));
    if (article.urgent.length) card.append(element("p", "", `긴급 키워드 ${article.urgent.join(", ")}`));
    if (article.summary) card.append(element("p", "", article.summary));
    if (article.link) addArticleLink(card, article, article.link);
    return card;
  }));
  if (!articles.length) report.append(element("p", "", "검색 조건에 맞는 기사가 없습니다."));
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
  byId("summaryCopyBtn").addEventListener("click", copySummary);
  byId("printBtn").addEventListener("click", () => {
    preparePrint();
    window.print();
  });
  byId("closeCopy").addEventListener("click", () => byId("copyDialog").close());
  byId("copyDialog").addEventListener("close", event => byId(event.currentTarget.dataset.opener)?.focus());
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
