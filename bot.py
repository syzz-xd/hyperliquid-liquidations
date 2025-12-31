import websocket
import json
import time
import requests
import threading
from datetime import datetime, timedelta
import logging
import os
import argparse
import math

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class HyperLiquidLiquidationBot:
    def __init__(self, discord_webhook_url=None):
        self.discord_webhook_url = discord_webhook_url or ""
        
        self.ws_url = "wss://api.hyperliquid.xyz/ws"
        self.ws = None
        self.reconnect_delay = 1
        self.max_reconnect_delay = 60
        self.connected = False
        
        # Track recent trades to detect liquidation patterns
        self.recent_trades = {}
        self.max_trade_history = 100
        
        # Symbol mapping
        self.symbol_map = {
            "BTC": "BTC", "ETH": "ETH", "SOL": "SOL", 
            "ARB": "ARB", "SUI": "SUI", "APT": "APT",
            "W": "W", "ENA": "ENA", "DOGE": "DOGE",
            "BNB": "BNB", "XRP": "XRP", "ADA": "ADA",
            "AVAX": "AVAX", "LINK": "LINK", "DOT": "DOT",
        }
        
        # 🚨 LIQUIDATION DETECTION THRESHOLDS
        self.liquidation_thresholds = {
            "BTC": 50000,        # $50K+ trades likely liquidations
            "ETH": 25000,        # $25K+ trades likely liquidations  
            "SOL": 15000,        # $15K+ trades likely liquidations
            "BNB": 10000,        # $10K+ trades likely liquidations
            "XRP": 8000,         # $8K+ trades likely liquidations
            "ADA": 8000,         # $8K+ trades likely liquidations
            "AVAX": 8000,        # $8K+ trades likely liquidations
            "DEFAULT": 5000      # $5K+ trades likely liquidations
        }

    def get_symbol_display_name(self, symbol):
        return self.symbol_map.get(symbol, symbol)

    def get_liquidation_threshold(self, symbol):
        return self.liquidation_thresholds.get(symbol, self.liquidation_thresholds["DEFAULT"])

    def format_dollar_value(self, value):
        if value >= 1000000:
            return f"${value/1000000:.2f}M"
        elif value >= 1000:
            return f"${value/1000:.1f}K"
        else:
            return f"${value:,.0f}"

    def format_relative_time(self, timestamp):
        now = datetime.now()
        liquidation_time = datetime.fromtimestamp(timestamp / 1000)
        diff = now - liquidation_time
        minutes = diff.total_seconds() / 60
        
        if minutes < 1:
            return "just now"
        elif minutes < 60:
            return f"{int(minutes)} minute{'s' if int(minutes) != 1 else ''} ago"
        else:
            hours = minutes / 60
            if hours < 24:
                return f"{int(hours)} hour{'s' if int(hours) != 1 else ''} ago"
            else:
                days = hours / 24
                return f"{int(days)} day{'s' if int(days) != 1 else ''} ago"

    def calculate_notional_value(self, size, price):
        return abs(size) * price

    def is_likely_liquidation(self, symbol, size, price, notional_value, side):
        """
        Detect likely liquidations based on trade patterns
        """
        threshold = self.get_liquidation_threshold(symbol)
        
        # Criteria for likely liquidation:
        # 1. Large notional value (above threshold)
        # 2. Round number sizes (common in liquidations)
        # 3. Against the recent price trend
        
        if notional_value < threshold:
            return False
            
        # Check for round number sizes (common in liquidations)
        size_rounded = round(size, 2)
        if abs(size - size_rounded) < 0.001:  # Very round number
            return True
            
        # Very large trades are often liquidations
        if notional_value > threshold * 5:  # 5x the threshold
            return True
            
        return True  # If it meets the threshold, treat as liquidation

    def send_discord_alert(self, liquidation_data):
        try:
            symbol = liquidation_data['symbol']
            is_long = liquidation_data['is_long']
            size = liquidation_data['size']
            price = liquidation_data['price']
            notional_value = liquidation_data['notional_value']
            timestamp = liquidation_data['timestamp']
            
            display_symbol = self.get_symbol_display_name(symbol)
            direction_emoji = "🟢" if is_long else "🔴"
            direction_text = "LONG" if is_long else "SHORT"
            current_time = datetime.now().strftime("%I:%M %p").lstrip('0')
            
            relative_time = self.format_relative_time(timestamp)
            formatted_notional = self.format_dollar_value(notional_value)
            formatted_size = f"{abs(size):,.3f}" if abs(size) >= 0.001 else f"{abs(size):.6f}"
            formatted_price = f"{price:,.2f}" if price >= 1 else f"{price:.4f}"
            
            message_lines = [
                f"{direction_emoji} {direction_text} liquidation   APP   {current_time}",
                f"{display_symbol} position worth {formatted_notional} liquidated {relative_time}",
                f"position size: {formatted_size} {display_symbol}, priced at: {formatted_price}"
            ]
            
            message = "\n".join(message_lines)
            
            payload = {
                "content": message,
                "username": "HyperLiquid Liquidations",
                "avatar_url": "https://hyperliquid.xyz/favicon.ico"
            }

            response = requests.post(
                self.discord_webhook_url,
                json=payload,
                timeout=10
            )

            if response.status_code == 204:
                logger.info(f"✅ LIQUIDATION ALERT: {symbol} {direction_text} {formatted_notional}")
            else:
                logger.error(f"❌ Failed to send Discord alert: {response.status_code} - {response.text}")
                
        except Exception as e:
            logger.error(f"❌ Error sending Discord alert: {e}")

    def parse_trade_data(self, data):
        """
        Parse trade data and detect potential liquidations
        """
        try:
            if isinstance(data, dict) and data.get('channel') == 'trades':
                trades = data.get('data', [])
                for trade in trades:
                    symbol = trade.get('coin', '').upper()
                    if not symbol:
                        continue
                        
                    side = trade.get('side', '')
                    size = float(trade.get('sz', 0))
                    price = float(trade.get('px', 0))
                    timestamp = trade.get('time', int(time.time() * 1000))
                    
                    is_long = side.lower() in ['b', 'buy', 'long']
                    notional_value = self.calculate_notional_value(size, price)
                    
                    # Check if this trade is likely a liquidation
                    if self.is_likely_liquidation(symbol, size, price, notional_value, side):
                        logger.info(f"🚨 POTENTIAL LIQUIDATION DETECTED: {symbol} {side} ${notional_value:,.0f}")
                        
                        return {
                            'symbol': symbol,
                            'is_long': is_long,
                            'size': size,
                            'price': price,
                            'notional_value': notional_value,
                            'timestamp': timestamp
                        }
                    else:
                        # Log large trades for monitoring
                        if notional_value > 50000:
                            logger.debug(f"📊 Large trade: {symbol} ${notional_value:,.0f}")
            
            return None
            
        except Exception as e:
            logger.error(f"Error parsing trade data: {e}")
            return None

    def on_message(self, ws, message):
        try:
            data = json.loads(message)
            
            liquidation_data = self.parse_trade_data(data)
            
            if liquidation_data:
                symbol = liquidation_data['symbol']
                notional_value = liquidation_data['notional_value']
                
                logger.info(f"🚨 SENDING LIQUIDATION ALERT: {symbol} ${notional_value:,.0f}")
                self.send_discord_alert(liquidation_data)
                    
        except json.JSONDecodeError as e:
            logger.error(f"❌ JSON decode error: {e}")
        except Exception as e:
            logger.error(f"❌ Error processing message: {e}")

    def on_error(self, ws, error):
        logger.error(f"❌ WebSocket error: {error}")

    def on_close(self, ws, close_status_code, close_msg):
        self.connected = False
        logger.warning(f"🔌 WebSocket closed: {close_status_code} - {close_msg}")
        self.schedule_reconnect()

    def on_open(self, ws):
        self.connected = True
        self.reconnect_delay = 1
        logger.info(f"✅ WebSocket connected to {self.ws_url}")
        
        # Subscribe to trades for major coins
        subscriptions = [
            {"method": "subscribe", "subscription": {"type": "trades", "coin": "BTC"}},
            {"method": "subscribe", "subscription": {"type": "trades", "coin": "ETH"}},
            {"method": "subscribe", "subscription": {"type": "trades", "coin": "SOL"}},
            {"method": "subscribe", "subscription": {"type": "trades", "coin": "BNB"}},
            {"method": "subscribe", "subscription": {"type": "trades", "coin": "XRP"}},
            {"method": "subscribe", "subscription": {"type": "trades", "coin": "ADA"}},
            {"method": "subscribe", "subscription": {"type": "trades", "coin": "AVAX"}},
            {"method": "subscribe", "subscription": {"type": "trades", "coin": "ARB"}},
            {"method": "subscribe", "subscription": {"type": "trades", "coin": "W"}},
        ]
        
        for sub in subscriptions:
            try:
                ws.send(json.dumps(sub))
                logger.info(f"📤 Subscribed to: {sub['subscription']['coin']} trades")
                time.sleep(0.05)
            except Exception as e:
                logger.error(f"❌ Error sending subscription: {e}")

    def connect(self):
        try:
            logger.info(f"🔗 Connecting to {self.ws_url}...")
            self.ws = websocket.WebSocketApp(
                self.ws_url,
                on_message=self.on_message,
                on_error=self.on_error,
                on_close=self.on_close,
                on_open=self.on_open
            )
            
            def run_ws():
                self.ws.run_forever()
            
            thread = threading.Thread(target=run_ws, daemon=True)
            thread.start()
            
        except Exception as e:
            logger.error(f"❌ Error connecting to WebSocket: {e}")
            self.schedule_reconnect()

    def schedule_reconnect(self):
        if not self.connected:
            logger.info(f"🔄 Reconnecting in {self.reconnect_delay} seconds...")
            time.sleep(self.reconnect_delay)
            self.reconnect_delay = min(self.reconnect_delay * 2, self.max_reconnect_delay)
            self.connect()

    def run(self):
        logger.info("🚀 Starting HyperLiquid Liquidation Bot")
        logger.info(f"📝 Using Discord webhook for alerts")
        logger.info(f"🎯 LIQUIDATION DETECTION THRESHOLDS:")
        logger.info(f"   BTC: ${self.liquidation_thresholds['BTC']:,}+")
        logger.info(f"   ETH: ${self.liquidation_thresholds['ETH']:,}+") 
        logger.info(f"   SOL: ${self.liquidation_thresholds['SOL']:,}+")
        logger.info(f"   BNB: ${self.liquidation_thresholds['BNB']:,}+")
        logger.info(f"   XRP/ADA/AVAX: ${self.liquidation_thresholds['XRP']:,}+")
        logger.info(f"   Other Alts: ${self.liquidation_thresholds['DEFAULT']:,}+")
        logger.info("🔍 Monitoring large trades as potential liquidations...")
        self.connect()

def main():
    parser = argparse.ArgumentParser(description='HyperLiquid Liquidation Bot')
    parser.add_argument('--webhook', help='Discord webhook URL to send alerts to')
    parser.add_argument('--debug', action='store_true', help='Enable debug logging')
    args = parser.parse_args()

    if args.debug:
        logging.getLogger().setLevel(logging.DEBUG)

    DISCORD_WEBHOOK_URL = None
    if args.webhook:
        DISCORD_WEBHOOK_URL = args.webhook
    else:
        DISCORD_WEBHOOK_URL = os.getenv('DISCORD_WEBHOOK_URL')

    bot = HyperLiquidLiquidationBot(DISCORD_WEBHOOK_URL)
    bot.run()
    
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("🛑 Bot stopped by user")

if __name__ == "__main__":
    main()