const DATA_URL = "data/signals.json";
const STORAGE_KEY = "ust-qss.positions.v1";
const CAPITAL = 780;
const MAX_TRADE = 300;
const MAX_POSITIONS = 2;

let payload = null;
let positions = loadPositions();

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => Array.from(document.querySelectorAll(selector));

document.addEventListener("DOMContentLoaded", () => {
  bindEvents();
  setDefaultBuyTime();
  loadData();
});

function bindEvents() {
  $("#refreshButton").addEventListener("click", loadData);
  $("#tradeForm").addEventListener("submit", handleTradeSubmit);
  $("#clearClosedButton").addEventListener("click", clearClosedPositions);
  $("#closeDialog").addEventListener("click", closeSignalDialog);
  $("#signalDialog").addEventListener("click", (event) => {
    if (event.target === $("#signalDialog")) closeSignalDialog();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && $("#signalDialog").open) closeSignalDialog();
  });
  $$(".segment").forEach((button) => {
    button.addEventListener("click", () => setSignalView(button.dataset.view));
  });
}

async function loadData() {
  setLoading(true);
  try {
    const response = await fetch(`${DATA_URL}?t=${Date.now()}`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    payload = await response.json();
  } catch (error) {
    payload = fallbackPayload(error.message);
  }
  render();
  setLoading(false);
}

function render() {
  renderHeader();
  renderMarket();
  renderTickerOptions();
  renderBestStrategy();
  renderSignals();
  renderNews();
  renderRules();
  renderPositions();
}

function renderHeader() {
  const status = $("#dataStatus");
  status.textContent = payload.status === "ok" ? "数据正常" : "备用数据";
  status.className = `pill ${payload.status === "ok" ? "ok" : "warn"}`;
  $("#updatedAt").textContent = `生成时间 ${formatDateTime(payload.generated_at)} · 交易日 ${payload.market_date || "--"}`;
}

function renderMarket() {
  const market = payload.market || {};
  $("#marketTrend").textContent = market.trend || "--";
  $("#marketPrice").textContent = formatMoney(market.price);
  $("#marketMa20").textContent = formatMoney(market.ma20);
  $("#marketRsi").textContent = formatNumber(market.rsi);
}

function renderTickerOptions() {
  const select = $("#tradeTicker");
  const current = select.value;
  select.innerHTML = "";
  (payload.signals || []).forEach((signal) => {
    const option = document.createElement("option");
    option.value = signal.ticker;
    option.textContent = signal.ticker;
    select.appendChild(option);
  });
  if (current) select.value = current;
}

function renderBestStrategy() {
  const target = $("#bestStrategy");
  const best = payload.best_strategy;
  if (!best) {
    target.innerHTML = `
      <div class="best-copy">
        <h3>今日无 BUY 候选 <span class="signal-badge hold">HOLD</span></h3>
        <p class="muted">按量化文档规则，今日没有满足开仓条件的最高评分策略。若你没有手动记录买入，本日推荐策略自动略过，不进入监控。</p>
      </div>
      ${metricGrid([
        ["市场状态", payload.market?.trend || "--"],
        ["最大单笔", "$300"],
        ["最多持仓", "2"]
      ])}
    `;
    return;
  }

  const hasOpen = positions.some((item) => item.status === "open" && item.ticker === best.ticker);
  target.innerHTML = `
    <div class="best-copy">
      <h3>${best.ticker} 规则评分最高 <span class="${badgeClass(best.signal)}">${best.signal}</span></h3>
      <p>买点 ${formatMoney(best.entry_price)}，止盈 ${formatMoney(best.take_profit?.[0])} / ${formatMoney(best.take_profit?.[1])}，止损 ${formatMoney(best.stop_loss)}。</p>
      <p class="muted">${hasOpen ? "已记录该标的持仓，系统会按今日价格监控止盈止损。" : "尚未记录买入，今日推荐不会进入你的个人持仓监控。"}</p>
      <div class="signal-actions">
        <button class="primary-button" type="button" data-action="prefill" data-ticker="${best.ticker}">记录这笔买入</button>
        <button class="secondary-button" type="button" data-action="details" data-ticker="${best.ticker}">查看依据</button>
      </div>
    </div>
    ${metricGrid([
      ["当前价", formatMoney(best.price)],
      ["RSI14", formatNumber(best.rsi)],
      ["建议仓位", best.position_suggestion_usd ? `$${best.position_suggestion_usd}` : "$0"]
    ])}
  `;
  bindDynamicButtons(target);
}

function renderSignals() {
  const cards = $("#signalCards");
  cards.innerHTML = (payload.signals || []).map((signal) => `
    <article class="signal-card">
      <div class="card-top">
        <div>
          <div class="ticker">${signal.ticker}</div>
          <div class="score">规则评分 ${signal.score}/99 · ${signal.trend}</div>
        </div>
        <span class="${badgeClass(signal.signal)}">${signal.signal}</span>
      </div>
      ${metricGrid([
        ["价格", formatMoney(signal.price)],
        ["RSI14", formatNumber(signal.rsi)],
        ["日涨跌", `${formatNumber(signal.daily_return_pct)}%`],
        ["买点", formatMoney(signal.entry_price)],
        ["止盈", `${formatMoney(signal.take_profit?.[0])} / ${formatMoney(signal.take_profit?.[1])}`],
        ["止损", formatMoney(signal.stop_loss)]
      ])}
      <p class="muted">${firstReason(signal)}</p>
      <div class="signal-actions">
        <button class="primary-button" type="button" data-action="prefill" data-ticker="${signal.ticker}">记录买入</button>
        <button class="secondary-button" type="button" data-action="details" data-ticker="${signal.ticker}">详情</button>
      </div>
    </article>
  `).join("");
  bindDynamicButtons(cards);

  $("#signalTableWrap").innerHTML = `
    <table>
      <thead>
        <tr>
          <th>标的</th><th>信号</th><th>评分</th><th>价格</th><th>RSI</th>
          <th>买点</th><th>止盈</th><th>止损</th><th>仓位</th><th>数据源</th>
        </tr>
      </thead>
      <tbody>
        ${(payload.signals || []).map((signal) => `
          <tr>
            <td><strong>${signal.ticker}</strong></td>
            <td><span class="${badgeClass(signal.signal)}">${signal.signal}</span></td>
            <td>${signal.score}</td>
            <td>${formatMoney(signal.price)}</td>
            <td>${formatNumber(signal.rsi)}</td>
            <td>${formatMoney(signal.entry_price)}<br><span class="muted">${signal.entry_time_estimate}</span></td>
            <td>${formatMoney(signal.take_profit?.[0])} / ${formatMoney(signal.take_profit?.[1])}<br><span class="muted">${signal.take_profit_time_estimate}</span></td>
            <td>${formatMoney(signal.stop_loss)}<br><span class="muted">${signal.stop_loss_time_estimate}</span></td>
            <td>$${signal.position_suggestion_usd}</td>
            <td><a href="${signal.source_url}" target="_blank" rel="noreferrer">${escapeHtml(signal.source_name || "Market data")}</a></td>
          </tr>
        `).join("")}
      </tbody>
    </table>
  `;
}

function renderNews() {
  const news = payload.news || [];
  $("#newsList").innerHTML = news.length ? news.slice(0, 12).map((item) => `
    <article class="news-item">
      <a href="${item.url}" target="_blank" rel="noreferrer">${escapeHtml(item.title)}</a>
      <span class="muted">${escapeHtml(item.source || "Market News")} · ${formatDateTime(item.published_at)}</span>
    </article>
  `).join("") : `<div class="empty">暂无新闻数据。GitHub Action 下一次运行时会再次尝试拉取 Yahoo Finance 和 CNBC RSS。</div>`;
}

function renderRules() {
  const rules = payload.rules || {};
  const items = [
    rules.market_filter || "必须尊重 QQQ 趋势过滤。",
    `总资金 $${rules.capital || CAPITAL}，单笔不得超过 $${rules.max_trade_usd || MAX_TRADE}。`,
    `最多同时持有 ${rules.max_positions || MAX_POSITIONS} 个仓位。`,
    rules.loss_rule || "连续 3 次亏损后停止交易。",
    rules.take_profit || "止盈区间为 +8% 到 +15%。",
    rules.source_note || "信号仅做决策辅助，不构成投资建议。"
  ];
  $("#rulesList").innerHTML = items.map((item) => `<li>${escapeHtml(item)}</li>`).join("");
}

function renderPositions() {
  const openPositions = positions.filter((item) => item.status === "open");
  const allocated = openPositions.reduce((sum, item) => sum + Number(item.amount || 0), 0);
  const closedLosses = recentConsecutiveLosses();
  $("#riskPanel").innerHTML = `
    <div class="risk-cell"><span>已分配</span><strong>$${allocated.toFixed(0)}</strong></div>
    <div class="risk-cell"><span>剩余现金</span><strong>$${Math.max(0, CAPITAL - allocated).toFixed(0)}</strong></div>
    <div class="risk-cell"><span>风险状态</span><strong>${closedLosses >= 3 ? "暂停交易" : `${openPositions.length}/${MAX_POSITIONS} 持仓`}</strong></div>
  `;

  const alerts = buildAlerts(openPositions, closedLosses);
  $("#alerts").innerHTML = alerts.map((alert) => `<div class="alert ${alert.type || ""}">${alert.text}</div>`).join("");

  $("#positions").innerHTML = positions.length ? positions.map((position) => renderPosition(position)).join("") : `
    <div class="empty">还没有交易记录。记录买入后，系统会用每日更新后的价格检查止盈和止损。</div>
  `;

  bindPositionButtons();
  savePositions();
}

function renderPosition(position) {
  const signal = signalByTicker(position.ticker);
  const current = signal?.price || position.buyPrice;
  const pnl = position.status === "sold"
    ? (Number(position.sellPrice || 0) - position.buyPrice) / position.buyPrice * 100
    : (current - position.buyPrice) / position.buyPrice * 100;
  const statusText = position.status === "sold" ? "已卖出" : "持仓中";
  const detail = position.status === "sold"
    ? `卖出 ${formatMoney(position.sellPrice)} · ${formatDateTime(position.sellTime)}`
    : `当前 ${formatMoney(current)} · 盈亏 ${formatNumber(pnl)}%`;

  return `
    <article class="position">
      <div class="position-head">
        <div>
          <strong>${position.ticker}</strong>
          <span class="muted">${statusText} · 买入 ${formatMoney(position.buyPrice)} · $${position.amount}</span>
        </div>
        <span class="${pnl >= 0 ? "signal-badge buy" : "signal-badge sell"}">${formatNumber(pnl)}%</span>
      </div>
      <p class="muted">${detail}</p>
      ${position.status === "open" ? `
        <div class="position-actions">
          <input type="number" step="0.01" min="0" placeholder="卖出价" data-sell-price="${position.id}" />
          <button class="secondary-button" type="button" data-sell="${position.id}">记录卖出</button>
          <button class="text-button" type="button" data-delete="${position.id}">删除</button>
        </div>
      ` : `
        <div class="position-actions">
          <button class="text-button" type="button" data-delete="${position.id}">删除</button>
        </div>
      `}
    </article>
  `;
}

function buildAlerts(openPositions, closedLosses) {
  const alerts = [];
  if (closedLosses >= 3) {
    alerts.push({ type: "danger", text: "已出现连续 3 次亏损，本地纪律提示：停止开新仓。" });
  }
  if (openPositions.length > MAX_POSITIONS) {
    alerts.push({ type: "danger", text: "当前持仓超过 2 个，请降低暴露。" });
  }
  if (!openPositions.length && payload.best_strategy) {
    alerts.push({ text: "今日有推荐候选，但你尚未记录买入，因此不会触发卖点提醒。" });
  }

  openPositions.forEach((position) => {
    const signal = signalByTicker(position.ticker);
    if (!signal) return;
    if (signal.price >= signal.take_profit?.[0]) {
      alerts.push({ text: `${position.ticker} 当前价已触达第一止盈 ${formatMoney(signal.take_profit[0])}。` });
    }
    if (signal.price <= signal.stop_loss) {
      alerts.push({ type: "danger", text: `${position.ticker} 当前价已触达止损 ${formatMoney(signal.stop_loss)}。` });
    }
    if (signal.signal === "SELL" || signal.signal === "STOP") {
      alerts.push({ type: "danger", text: `${position.ticker} 今日系统信号为 ${signal.signal}，请优先检查仓位。` });
    }
  });
  return alerts;
}

function handleTradeSubmit(event) {
  event.preventDefault();
  const ticker = $("#tradeTicker").value;
  const buyPrice = Number($("#buyPrice").value);
  const amount = Number($("#buyAmount").value);
  const buyTime = $("#buyTime").value;
  const openCount = positions.filter((item) => item.status === "open").length;
  const lossCount = recentConsecutiveLosses();

  if (!ticker || !buyPrice || !amount || !buyTime) return;
  if (amount > MAX_TRADE) {
    showInlineAlert("单笔仓位不能超过 $300。", "danger");
    return;
  }
  if (openCount >= MAX_POSITIONS) {
    showInlineAlert("最多只能同时持有 2 个仓位。", "danger");
    return;
  }
  if (lossCount >= 3) {
    showInlineAlert("连续 3 次亏损后应暂停交易。", "danger");
    return;
  }

  positions.unshift({
    id: crypto.randomUUID ? crypto.randomUUID() : String(Date.now()),
    ticker,
    buyPrice,
    amount,
    buyTime,
    status: "open",
    createdAt: new Date().toISOString()
  });
  $("#tradeForm").reset();
  setDefaultBuyTime();
  renderPositions();
}

function clearClosedPositions() {
  positions = positions.filter((item) => item.status !== "sold");
  renderPositions();
}

function bindDynamicButtons(root) {
  root.querySelectorAll("[data-action='prefill']").forEach((button) => {
    button.addEventListener("click", () => prefillTrade(button.dataset.ticker));
  });
  root.querySelectorAll("[data-action='details']").forEach((button) => {
    button.addEventListener("click", () => openSignalDialog(button.dataset.ticker));
  });
}

function bindPositionButtons() {
  $$("[data-sell]").forEach((button) => {
    button.addEventListener("click", () => {
      const id = button.dataset.sell;
      const input = $(`[data-sell-price='${id}']`);
      const sellPrice = Number(input.value);
      if (!sellPrice) {
        input.focus();
        return;
      }
      positions = positions.map((item) => item.id === id ? {
        ...item,
        status: "sold",
        sellPrice,
        sellTime: new Date().toISOString()
      } : item);
      renderPositions();
    });
  });
  $$("[data-delete]").forEach((button) => {
    button.addEventListener("click", () => {
      positions = positions.filter((item) => item.id !== button.dataset.delete);
      renderPositions();
    });
  });
}

function prefillTrade(ticker) {
  const signal = signalByTicker(ticker);
  if (!signal) return;
  $("#tradeTicker").value = ticker;
  $("#buyPrice").value = signal.entry_price;
  $("#buyAmount").value = signal.position_suggestion_usd || 150;
  setDefaultBuyTime();
  $("#buyPrice").focus();
}

function openSignalDialog(ticker) {
  const signal = signalByTicker(ticker);
  if (!signal) return;
  $("#dialogContent").innerHTML = `
    <p class="eyebrow">${signal.ticker} · ${signal.date}</p>
    <h2>${signal.signal} · 规则评分 ${signal.score}/99</h2>
    <div class="metric-grid" style="margin-top: 14px;">
      ${metricCells([
        ["价格", formatMoney(signal.price)],
        ["MA5", formatMoney(signal.ma5)],
        ["MA20", formatMoney(signal.ma20)],
        ["买点", formatMoney(signal.entry_price)],
        ["止盈", `${formatMoney(signal.take_profit?.[0])} / ${formatMoney(signal.take_profit?.[1])}`],
        ["止损", formatMoney(signal.stop_loss)]
      ])}
    </div>
    <h3 style="margin-top: 18px;">触发依据</h3>
    <ul class="detail-list">${(signal.reasons || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul>
    <h3 style="margin-top: 18px;">风险提示</h3>
    <ul class="detail-list">${(signal.risk_notes?.length ? signal.risk_notes : ["No extra risk note from rule engine."]).map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul>
    <p class="muted" style="margin-top: 16px;">数据源：<a href="${signal.source_url}" target="_blank" rel="noreferrer">Yahoo Finance ${signal.ticker}</a></p>
  `;
  $("#signalDialog").showModal();
}

function closeSignalDialog() {
  $("#signalDialog").close();
}

function setSignalView(view) {
  $$(".segment").forEach((button) => button.classList.toggle("active", button.dataset.view === view));
  $("#signalCards").classList.toggle("hidden", view !== "cards");
  $("#signalTableWrap").classList.toggle("hidden", view !== "table");
}

function setLoading(isLoading) {
  $("#refreshButton").disabled = isLoading;
  if (isLoading) {
    $("#dataStatus").textContent = "加载中";
    $("#dataStatus").className = "pill";
  }
}

function metricGrid(items) {
  return `<div class="metric-grid">${metricCells(items)}</div>`;
}

function metricCells(items) {
  return items.map(([label, value]) => `
    <div class="metric"><span>${label}</span><strong>${value}</strong></div>
  `).join("");
}

function firstReason(signal) {
  return (signal.reasons && signal.reasons[0]) || "等待规则引擎输出。";
}

function signalByTicker(ticker) {
  return (payload?.signals || []).find((item) => item.ticker === ticker);
}

function badgeClass(signal) {
  const lower = String(signal || "hold").toLowerCase();
  return `signal-badge ${lower}`;
}

function formatMoney(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "--";
  return `$${Number(value).toFixed(2)}`;
}

function formatNumber(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "--";
  return Number(value).toFixed(2);
}

function formatDateTime(value) {
  if (!value) return "--";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString("zh-CN", { hour12: false });
}

function setDefaultBuyTime() {
  const now = new Date();
  now.setMinutes(now.getMinutes() - now.getTimezoneOffset());
  $("#buyTime").value = now.toISOString().slice(0, 16);
}

function loadPositions() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
  } catch {
    return [];
  }
}

function savePositions() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(positions));
}

function recentConsecutiveLosses() {
  const closed = positions
    .filter((item) => item.status === "sold")
    .sort((a, b) => new Date(b.sellTime) - new Date(a.sellTime));
  let count = 0;
  for (const item of closed) {
    const pnl = Number(item.sellPrice || 0) - Number(item.buyPrice || 0);
    if (pnl < 0) count += 1;
    else break;
  }
  return count;
}

function showInlineAlert(text, type = "") {
  $("#alerts").innerHTML = `<div class="alert ${type}">${escapeHtml(text)}</div>` + $("#alerts").innerHTML;
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function fallbackPayload(error) {
  const generated = new Date().toISOString();
  return {
    status: "fallback",
    generated_at: generated,
    market_date: generated.slice(0, 10),
    error,
    market: { ticker: "QQQ", trend: "UNKNOWN", price: null, ma20: null, rsi: null },
    best_strategy: null,
    signals: [],
    news: [],
    rules: {
      capital: CAPITAL,
      max_trade_usd: MAX_TRADE,
      max_positions: MAX_POSITIONS,
      source_note: "本地未读取到 data/signals.json，请运行 scripts/generate_signals.py 或等待 GitHub Action。"
    }
  };
}
