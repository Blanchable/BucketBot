# Wallet Basket Signal Bot

A local-first Windows desktop application that monitors Polymarket markets by topic, tracks curated trader wallets, detects de-clustered basket consensus, and paper-trades signals automatically.

## What It Does

- **Discovers** active Polymarket markets and classifies them by topic (politics, crypto, macro, sports, etc.)
- **Auto-discovers** wallet addresses from recent market participant activity per topic
- **Evaluates** candidate wallets through age, activity, bot-detection, and cluster gates
- **Maintains** topic basket memberships automatically (candidate / accepted / rejected / manual)
- **Scores** wallets using resolved win rate and entry edge (not fake proxies)
- **Detects** independent basket consensus by de-clustering copycat wallets
- **Rejects** signals when the market has already moved ("cooked" detection)
- **Paper-trades** signals by default with realistic fill simulation
- **Displays** everything in a clean desktop control panel with tables, stats, and logs
- **Supports** manual wallet add/import as an override alongside auto-discovery

## Paper Mode vs Live Mode

**Paper Mode** (default):
- No wallet keys required
- Simulates order fills based on current bid/ask
- All risk controls apply
- PnL is tracked but no real funds are at risk

**Live Mode** (disabled by default):
- Requires at minimum `POLY_PRIVATE_KEY` in `.env` (API key/secret/passphrase can be derived automatically)
- Uses `py-clob-client` to place real limit orders on the Polymarket CLOB
- Shows a red warning banner in the UI
- Has a kill switch to halt all trading instantly
- Enforces per-market cooldowns, max open orders, max slippage, and daily loss limits
- Optionally cancels all open orders on shutdown
- Reconciles open orders and positions on startup for crash recovery
- Live Status panel shows connection state, wallet address, and open order/position counts
- "Test Live Connection" button verifies authenticated connectivity
- "Cancel All Live Orders" button with confirmation dialog

> **WARNING**: Paper trading results do not guarantee live trading performance. Markets are unpredictable and past wallet performance is not a reliable indicator of future results.

> **WARNING**: Live trading is disabled by default and must be explicitly enabled. Do not enable live trading unless you understand the risks.

## Requirements

- **Python 3.11+** (3.12 also supported)
- **Windows 10/11** (primary target, also works on macOS/Linux)

## Quick Start (Windows)

1. Clone or download this repository
2. Double-click **`launch_wallet_basket_bot.bat`**

The launcher will automatically:
- Detect your Python installation
- Create a virtual environment
- Install all dependencies
- Create required folders (`data/`, `logs/`, `exports/`)
- Copy `.env.example` to `.env` if needed
- Launch the GUI control panel

## Manual Start

```bash
# Create virtual environment
python -m venv .venv

# Activate it
# Windows:
.venv\Scripts\activate
# Linux/macOS:
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Run the application
python -m app.main
```

## Project Structure

```
wallet_basket_bot/
├── launch_wallet_basket_bot.bat   # One-click Windows launcher
├── requirements.txt               # Python dependencies
├── .env.example                   # Configuration template
├── .env                           # Your local config (gitignored)
├── README.md
├── app/
│   ├── main.py                    # Entry point
│   ├── config/                    # Settings and environment
│   │   └── settings.py
│   ├── db/                        # SQLite ORM models and engine
│   │   ├── engine.py
│   │   └── models.py
│   ├── providers/                 # External API clients
│   │   ├── gamma_client.py        # Market discovery
│   │   ├── data_api_client.py     # Wallet trade history
│   │   ├── clob_client.py         # Order book / prices
│   │   └── websocket_market_stream.py
│   ├── services/                  # Business logic
│   │   ├── market_discovery_service.py
│   │   ├── wallet_registry_service.py
│   │   ├── wallet_trade_ingest_service.py
│   │   ├── wallet_scoring_service.py
│   │   ├── cluster_detection_service.py
│   │   ├── signal_engine_service.py
│   │   ├── paper_execution_service.py
│   │   ├── live_execution_service.py
│   │   ├── risk_service.py
│   │   ├── bot_filter_service.py
│   │   ├── price_service.py
│   │   ├── telemetry_service.py
│   │   └── background_scheduler.py
│   ├── ui/                        # PySide6 GUI
│   │   ├── main_window.py
│   │   ├── dashboard_tab.py
│   │   ├── markets_tab.py
│   │   ├── wallets_tab.py
│   │   ├── signals_tab.py
│   │   ├── positions_tab.py
│   │   ├── logs_tab.py
│   │   ├── settings_tab.py
│   │   └── styles.py
│   └── utils/                     # Helpers
│       ├── time_utils.py
│       ├── retry.py
│       ├── formatting.py
│       └── stats.py
├── data/                          # SQLite database (gitignored)
├── logs/                          # Log files (gitignored)
└── exports/                       # CSV exports (gitignored)
```

## Where Data Is Stored

| Item | Location |
|------|----------|
| SQLite database | `data/wallet_basket.db` |
| Log files | `logs/wallet_basket_bot.log` |
| CSV exports | `exports/` |
| Configuration | `.env` |

## Auto-Discovery and Basket Membership

The app **automatically discovers** wallets that trade on topic-relevant Polymarket markets.
You do not need to manually seed wallets (though you can).

### How it works

1. The app fetches recent trades on active markets for each watched topic
2. Wallet addresses are extracted and registered as **candidates**
3. Each candidate is evaluated through sequential gates:
   - **Age gate**: wallet must be at least `MIN_WALLET_AGE_DAYS` old
   - **Activity gate**: must have at least `MIN_WALLET_TRADE_COUNT` trades
   - **Bot gate**: rejected if detected as a bot (micro-trade spam, churn)
   - **Cluster gate**: only the best-scoring wallet per copycat cluster is accepted
   - **Performance gate** (optional): requires resolved market history
4. Passing wallets become **accepted** members of the topic basket
5. The signal engine only uses accepted (and manual) members

### Membership states

| Status | Meaning |
|--------|---------|
| `candidate` | Discovered but not yet evaluated or not passing gates |
| `accepted` | Passed all gates, included in signal evaluation |
| `rejected` | Failed one or more gates (reason stored) |
| `manual` | Manually added by user, always included |

### Manual override

Manually added wallets (via Add Wallet or Import CSV) are assigned `manual` membership
status and are always included in signal evaluation regardless of gates.

### Scoring

Wallet scoring uses **real resolved market data**:
- `resolved_win_rate_7d/30d`: wins / resolved bets (not a proxy)
- `avg_entry_edge_7d/30d`: how much better than final price the wallet entered
- `unresolved_markout`: mark-to-market for open positions (clearly labeled, not called win rate)

Legacy DB column names (`win_proxy_*`, `avg_entry_quality_*`) are preserved for backward
compatibility but the actual computation is corrected.

## How to Import Wallets

### From CSV

1. Create a CSV file with columns: `address`, `topic`, `notes`
2. Go to the **Wallets** tab
3. Click **Import CSV**
4. Select your file

Example CSV:
```csv
address,topic,notes
0x1234567890abcdef1234567890abcdef12345678,politics,Top political trader
0xabcdef1234567890abcdef1234567890abcdef12,crypto,DeFi specialist
```

### Manual Entry

1. Go to the **Wallets** tab
2. Click **Add Wallet**
3. Enter the wallet address, topic, and optional notes

## How to Change Topics and Thresholds

### From the UI

1. Go to the **Settings** tab
2. Edit values
3. Click **Save Settings**

### From .env

Edit `.env` directly:
```env
WATCHED_TOPICS=politics,crypto,macro,sports
CONSENSUS_THRESHOLD=0.80
MIN_INDEPENDENT_WALLETS=4
```

## Live Trading Setup

> **DANGER**: Live trading uses real funds. Test thoroughly in paper mode first.

1. Set your private key in `.env`:
   ```env
   POLY_PRIVATE_KEY=0xYourPrivateKeyHere
   ```

2. Optionally set explicit API credentials (if omitted, they are derived from the private key):
   ```env
   POLY_API_KEY=your_api_key
   POLY_API_SECRET=your_api_secret
   POLY_PASSPHRASE=your_passphrase
   ```

3. For proxy/Magic wallets, also set:
   ```env
   POLY_SIGNATURE_TYPE=1
   POLY_FUNDER_ADDRESS=0xYourPolymarketProfileAddress
   ```

4. Go to the **Settings** tab and click **Test Live Connection** to verify connectivity.

5. Check the **Enable Live Trading** checkbox and click **Save Settings**.

6. Restart the app. Live mode will arm automatically and show a red banner.

**EOA users**: Ensure token allowances are already set for the Polymarket CTF Exchange contract before placing live orders. The app does not manage onchain approvals.

## Configuration Reference

| Setting | Default | Description |
|---------|---------|-------------|
| `APP_MODE` | `paper` | `paper` or `live` |
| `WATCHED_TOPICS` | `politics,crypto,macro` | Comma-separated topic list |
| `CONSENSUS_THRESHOLD` | `0.80` | Minimum basket agreement to trigger signal |
| `MIN_INDEPENDENT_WALLETS` | `4` | Minimum unique (cluster-adjusted) wallets |
| `MAX_COOKED_DELTA` | `0.12` | Max price distance from basket median entry |
| `MAX_SPREAD` | `0.10` | Max market spread at signal time |
| `PAPER_DEFAULT_SIZE` | `10.0` | Default paper position size in USD |
| `MAX_OPEN_POSITIONS` | `10` | Maximum simultaneous open positions |
| `MAX_DAILY_LOSS` | `100.0` | Daily loss limit in USD |
| `SIGNAL_COOLDOWN_SECONDS` | `1800` | Minimum seconds between signals per market |
| `DISCOVERY_ENABLED` | `true` | Enable auto-discovery of wallets from markets |
| `DISCOVERY_REFRESH_SECONDS` | `900` | How often to run basket discovery |
| `CANDIDATE_MARKETS_PER_TOPIC` | `10` | Markets to scan per topic per cycle |
| `CANDIDATE_WALLETS_PER_MARKET` | `30` | Max wallets to extract per market |
| `BASKET_MAX_WALLETS_PER_TOPIC` | `50` | Max accepted wallets per topic |
| `BASKET_MIN_ACCEPTED_WALLETS` | `4` | Min accepted wallets before signals fire |
| `REQUIRE_RESOLVED_HISTORY_FOR_ACCEPTANCE` | `false` | Require resolved win rate data |
| `CLUSTER_ONE_WALLET_PER_TOPIC` | `true` | Keep only best wallet per copycat cluster |
| `LIVE_ORDER_TYPE` | `GTC` | Order type: GTC, FOK, or FAK |
| `LIVE_DEFAULT_SIZE` | `5.0` | Default live position size in shares |
| `LIVE_MAX_SLIPPAGE_BPS` | `100` | Max price slippage in basis points |
| `LIVE_STALE_ORDER_SECONDS` | `300` | Cancel orders older than this |
| `LIVE_MAX_OPEN_ORDERS` | `10` | Maximum simultaneous live orders |
| `LIVE_CANCEL_ON_SHUTDOWN` | `true` | Cancel open orders when app closes |
| `LIVE_REQUIRE_CONFIRMATION` | `false` | Require manual confirmation per order |

## License

Private / proprietary. All rights reserved.
