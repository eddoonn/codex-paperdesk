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

## Adaptive forward test

New entries now use the adaptive strategy. The two books retain their previous balances, pending entries, open positions, stops, targets and drawdown history. Use `--strategy original` to return to the former entry rules. The account totals span the change. The local state stores the new strategy's start time as `strategySince`.

The original breakout conditions below still select one top-ranked candidate. The adaptive filter applies these additional checks before spending a review.

1. Skip the bar if HYPE ranks first. Keep SOL and SUI eligible.
2. Allow longs when the seven-day BTC change is at least +2%, and shorts when it is at most −2%. Otherwise stay flat. The coin's 24-hour return must agree with the direction. Each change uses closed five-minute candles.
3. Require a high-to-low range no larger than 1.5% of the close. A bullish breakout must close in the top quarter of its candle, a bearish breakout in the bottom quarter.
4. Wait six hours after an exit before accepting another signal and allow at most two fills per UTC day. Use the scheduled entry time to determine the day.
5. If accepted, the next candle must close beyond the original breakout level. A failed confirmation cancels the pending entry. It still counts against any review budget spent.

For one diagnostic review, start with `python -B desk.py --codex --check-review`. This uses one extra CLI request on a historical signal, leaves the simulated trade history untouched and reports the result in the local app. A successful test does not guarantee that future reviews will be available. The reviewer discards stale desktop session bindings, disables plugin startup, and checks a separate structured output file. Only a temporary connection error can trigger one immediate retry. Following an unsuccessful review the account waits an hour before trying again, subject to the daily cap. Failure messages omit raw CLI output. The counter resets at 00:00 UTC.

## Six-month comparison

**29 June to 29 December 2026, 00:00 UTC, end exclusive**. Each account starts with $150. The 183 days contain 52,704 complete five-minute candles per market, with a separate seven-day lookback. The market and funding series come from [Binance USD-M perpetuals](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data). The paper feed uses Hyperliquid. Fees, sizing, funding and execution assumptions are the same as in the original study.

| Period | BTC | Original rules | Original Codex | Adaptive rules | Adaptive Codex |
|---|---:|---:|---:|---:|---:|
| Continuous | −17.72% | −9.26% | −9.13% | −3.08% | −10.11% |
| 29 Jun–29 Sep | +40.15% | −9.26% | −9.13% | −3.16% | −6.64% |
| 29 Sep–29 Dec | −41.29% | −8.76% | −7.76% | +0.09% | +1.57% |

Each shorter replay starts fresh. The continuous adaptive Codex account stopped taking new trades on 30 October at 08:15 UTC after hitting its drawdown brake. Rules closed 122 trades and ended at $145.37. Codex closed 73 and ended at $134.84. With HYPE included, the two adaptive accounts returned −9.26% and −9.82%. The prior short-only candidate lost 10.44% and 10.40%. With twice the base fees and slippage the adaptive accounts returned −8.78% and −10.00%.

The simulation used 4,632 precomputed, blinded opinions, capped at six eligible reviews per day in each replay. It requested 110 opinions in the continuous adaptive Codex account. As a diagnostic, applying all saved judgments to the adaptive rules account's 122 executed trades would label 103 trades as accepts (−$12.44) and 19 as rejects (+$7.81). This holds fills and size constant. Each separate simulation has its own position and risk history.

The review process and the strategy's performance are separate questions. Both revised accounts lost money over six months. Quarterly labels describe the observed BTC move, while trade direction uses only prior data. Earlier research on these dates influenced asset selection. The results are retrospective.

To reproduce the two cutoffs from these market caches and frozen decisions, run the commands below. Add `--fetch` to the first command when the public market data files are missing. The commands make no new model calls and never send notifications.

```sh
python -B six_months.py
python -B six_months.py --as-of 28
python -B report.py
python -B -m unittest discover
```

Use `data/six_trades.csv` for the 29th and `data/six28_trades.csv` for the original cutoff one day earlier. Filter by period, strategy and account before summing. The periods overlap. The strategy keys are `original`, `short` (short-only), `all` (adaptive including HYPE) and `adaptive` (adaptive excluding HYPE). Each journal includes the entry and exit prices after slippage, fees, signed funding and net P&L in USD. The dated archives contain hourly equity sampled from the five-minute simulation, plus the monthly and cost checks.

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
