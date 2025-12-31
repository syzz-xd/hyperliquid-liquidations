# Discord Webhook Configuration
DISCORD_WEBHOOK_URL = "your_discord_webhook_url_here"

# Trading Symbols to Monitor
SYMBOLS = ["BTC", "ETH", "SOL", "BNB", "XRP", "ADA", "AVAX", "ARB", "W"]

# Liquidation Detection Thresholds (USD)
LIQUIDATION_THRESHOLDS = {
    "BTC": 50000,
    "ETH": 25000,
    "SOL": 15000,
    "BNB": 10000,
    "XRP": 8000,
    "ADA": 8000,
    "AVAX": 8000,
    "DEFAULT": 5000
}

# WebSocket Settings
WS_URL = "wss://api.hyperliquid.xyz/ws"
RECONNECT_DELAY = 1
MAX_RECONNECT_DELAY = 60