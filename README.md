# Wallet Basket Signal Bot

A local-first Windows desktop application that monitors Polymarket markets by topic, tracks curated trader wallets, detects de-clustered basket consensus, and paper-trades signals automatically.

## What It Does

- **Discovers** active Polymarket markets and classifies them by topic (politics, crypto, macro, sports, etc.)
- **Tracks** curated wallets organized into topic-based baskets
- **Scores** wallets using recent performance, entry quality, and a composite trust score
- **Detects** independent basket consensus by de-clustering copycat wallets
- **Rejects** signals when the market has already moved ("cooked" detection)
- **Paper-trades** signals by default with realistic fill simulation
- **Displays** everything in a clean desktop control panel with tables, stats, and logs

## Paper Mode vs Live Mode

**Paper Mode** (default):
- No wallet keys required
- Simulates order fills based on current bid/ask
- All risk controls apply
- PnL is tracked but no real funds are at risk

**Live Mode** (disabled by default):
- Requires `POLY_PRIVATE_KEY`, `POLY_API_KEY`, `POLY_API_SECRET`, `POLY_PASSPHRASE` in `.env`
- Shows a red warning banner in the UI
- Has a kill switch to halt all trading
- Not implemented in this MVP — architecture is ready for extension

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

## License

Private / proprietary. All rights reserved.
