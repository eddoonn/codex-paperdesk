# Codex PaperDesk

Run two simulated perpetual-futures portfolios on the same five-minute feed. A fixed breakout strategy takes eligible setups in the first account. In the second, the Codex CLI reviews eligible setups and can veto an entry. Both portfolios start at **$150**. They share the same exposure cap, costs and exit rules.

This is a research prototype. It has no wallet connection, exchange keys, order submission or live-money mode. The service listens only at [127.0.0.1:8765](http://127.0.0.1:8765/). Python 3.10+ is sufficient. No Python packages are required.

## Start

On Windows, double-click **Start with Codex.cmd** for the comparison or **Start PaperDesk.cmd** for fixed rules only. Alternatively, run either command in the repository.

```sh
python -B desk.py --open --codex
python -B desk.py --open
```

Use **Rules → Stop desk** before changing mode. Keep the process running and the computer awake. Closing a browser tab leaves the process running. Relaunch after a restart. The service saves the local account and pending simulated entries to `data/forward.json`. A clean clone starts from scratch.

- **Paper session** shows the two account summaries together. Select an account to see its position, current setup checks, decisions and trades. The live table displays the latest 250 rows. Download the full closed-trade journal with **Trades CSV**.
- **Replays** contains archived simulations, separate from ongoing paper results. Select a time period, then switch between the accounts. There are no API calls to Codex or Discord during ordinary replay.
- The [Codex CLI](https://developers.openai.com/codex/noninteractive/) must be signed in and available on PATH for the reviewed account. The CLI runs with a read-only sandbox and gets one public market snapshot, with no account information in the prompt. Each UTC day allows up to six live review attempts, including a possible retry on CLI failure. Reviews consume the user's quota. Failed, late, invalid and over-budget reviews skip the entry. The rules-only account continues independently.
- When the computer is offline, previously planned paper entries and exits are reconciled against available candles. New signals more than two minutes late are skipped. After a gap longer than 4,900 bars, archive the stopped desk's forward file outside this folder before starting a fresh run. Do not compare unequal periods or skipped opportunities as though they were matched.

## Three-month comparison

**28 September 2026 00:00 through 28 December 2026 00:00 UTC, end exclusive.** This covers 91 complete days, 26,208 five-minute candles per symbol, plus six warm-up bars. All prices and funding for this comparison are [Binance USD-M perpetual market data](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data). The [Hyperliquid public endpoint](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint) used for the live test returns only the most recent 5,000 bars. The two venues have different prices and volume. The same modeled fees and position increments were used for both experiments.

| Account | Wins / trades | End equity | Net return | Max drawdown | Fees | Profit factor |
|---|---:|---:|---:|---:|---:|---:|
| Rules | 22 / 75 | $135.20 | -9.87% | 10.08% | $2.95 | 0.61 |
| Codex review | 55 / 151 | $139.21 | -7.19% | 9.79% | $5.91 | 0.84 |

The Rules account hit the 10% drawdown brake at 2026-10-25 11:55 UTC. The experiment kept processing data and blocked further entries through the end. The Codex account stayed below the 10% drawdown threshold.

Codex made 429 applicable decisions. The six-review daily budget skipped 493 additional opportunities. The reviewer evaluated shuffled batches of normalized breakout distance, BTC change, wick, candle span, body and volume ratio. Inputs omit identifiers, time, raw prices, future returns and positions. The simulator then applied those saved opinions in time order only to eligible setups while flat. The cash balance, order timing and exits are determined by code. Batching and rounding differ from live individual requests. A veto also changes which later trades are available. This is a retrospective experiment on one window, not an estimate of expected profits.

## Discord notifications

Use a dedicated [incoming Discord webhook](https://docs.discord.com/developers/resources/webhook). On Windows the following command prompts without echoing and stores the URL in Windows Credential Manager under `PaperDesk/Discord`. Use `--test` only when ready to send one startup message.

```sh
python -B alerts.py --configure --test
```

On other systems, supply `PAPERDESK_DISCORD_WEBHOOK_URL` via a local secret manager. Never commit or share a webhook URL. Remove or replace the credential if the webhook is rotated. Restart the desk after configuration.

New entries, exits, risk pauses and failed reviews generate account-labelled messages after the live state is committed. Intrabar exits are visible after the five-minute candle closes. The application suppresses mentions, refuses redirects and skips historical trade alerts older than 15 minutes. Delivery is best effort. Check the status in the dashboard. No webhook is necessary to run the simulator.

## Trading assumptions

1. Check SOL, SUI and HYPE at each five-minute close. BTC serves only as a trend filter. Price must break the high or low of the previous three candles. Volume must reach 2.5 times the mean of the previous six. A 15-minute BTC move in the opposite direction blocks the entry. Choose the highest volume multiple, resolving exact ties in SOL, SUI, HYPE order.
2. Allow one position at a time per account. Wait a full five-minute bar for review. A 12:00 signal schedules the 12:05 open, confirmed at 12:10. Simulate a stop 1.5% away and a profit target 2.5% away from the filled entry. If both are touched, count the stop first. Use the worse open for a gap through a stop. Force any remaining open position closed at the replay end.
3. Size for about 0.5% account risk at the stop after expected fees and exit slippage. Round quantity down, cap exposure at equity and skip trades below $10. Funding and gaps may exceed the planned loss. A 10% decline from peak marked equity at candle closes halts new entries for the remainder of the account.
4. Each fill assumes [0.045% taker fees](https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees) and 0.03% adverse slippage. Historical funding uses each venue's published rates at settlement with bar opens as a price proxy. Equity is marked to candle closes. The model does not simulate order-book depth, latency, liquidation or 25× leverage.

## Reproduction

The public repository includes frozen simulated results, decisions and equity curves. It excludes live user data, raw exchange downloads, private configuration and credentials. The original short 36-hour pilot includes decisions made sequentially in a Codex conversation. The comparison called “Post dates” uses the dates shown in the [inspiration](https://x.com/x_insider4/status/2137144281970221141). Its simulated results will differ from that demo.

```sh
python -B -m unittest discover -v
python -B replays.py
python -B report.py
```

This verifies the saved results, writes trade CSVs to `data/` and produces **PaperDesk Replays.html** in the parent folder. To rebuild the three-month test from public historical data using the frozen Codex votes, run the following before restarting the dashboard. The data script fails on missing candles. Availability depends on the public endpoint and region.

```sh
python -B quarter_data.py
python -B quarter_review.py
python -B replays.py
```

For a new 14-day Hyperliquid snapshot, run `python -B replays.py --refresh`. To collect missing opinions in a separate research copy, `python -B quarter_review.py --collect` spends Codex quota. The live six-per-day request limit is independent of this one-off batch operation. Retain the existing votes to preserve reproducibility. Changes to the strategy or data may invalidate saved decisions.

## Code map

- `engine.py` scans for breakouts, manages the risk limit and records simulated fills.
- `desk.py`, `market.py` and `web/` run the local session and dashboard.
- `reviewer.py` handles opt-in Codex requests. `alerts.py` delivers Discord events.
- `quarter_data.py`, `quarter_review.py`, `pilot.py`, `replays.py` and `report.py` manage historical research and exports.
