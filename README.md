# 美股短线量化监测

一个可直接发布到 GitHub Pages 的静态量化看板。系统每日读取美股日线行情和市场新闻，按 `美股短线量化.docx` 中的规则生成 `NVDA / SOXL / TQQQ / TSLA` 的短线信号，并给出买点、止盈、止损、预测时间窗口与仓位建议。

## 核心功能

- 每日自动更新：GitHub Actions 在美股工作日收盘后运行 `scripts/generate_signals.py`，生成 `data/signals.json` 并部署 Pages。
- 策略规则：使用 QQQ 趋势过滤、MA5、MA20、RSI14、日涨跌幅、成交量均线和新闻负面关键词过滤。
- 交易记忆：网页使用浏览器 `localStorage` 保存用户买入/卖出记录。
- 到价提醒：用户记录买入后，页面会按每日最新信号检查是否触达止盈、止损或 SELL/STOP 信号。
- 风控纪律：单笔不超过 300 USD，最多同时 2 个持仓，连续 3 次亏损后提示暂停交易。

## 数据源

- 行情优先尝试 Yahoo Finance chart endpoint。
- 如果 Yahoo Finance 返回 403 或不可用，自动使用 Nasdaq historical OHLCV fallback。
- 新闻使用 Yahoo Finance RSS 与 CNBC Markets RSS。

网页会显示每只股票实际使用的数据来源。所有信号仅作为决策辅助，不构成投资建议。

## GitHub Pages 发布

1. 把本目录提交到 GitHub 仓库的 `main` 分支。
2. 在仓库 `Settings -> Pages` 中选择 `GitHub Actions` 作为 Pages source。
3. 打开 `Actions -> Daily market signals`，可手动运行一次。
4. 之后系统会在工作日按 cron 自动生成并部署最新网页。

## 本地预览

```powershell
python scripts/generate_signals.py
python -m http.server 8000
```

然后打开 `http://localhost:8000`。

## 文件结构

- `index.html`：网页入口。
- `styles.css`：页面样式。
- `app.js`：前端交互、交易记录和提醒逻辑。
- `scripts/generate_signals.py`：每日行情/新闻抓取和策略信号生成。
- `data/signals.json`：网页读取的每日信号数据。
- `.github/workflows/daily-signals.yml`：GitHub Actions 自动更新与部署流程。
