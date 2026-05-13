import os
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")
PREFIX = os.getenv("PREFIX", "!")
STARTING_BALANCE = int(os.getenv("STARTING_BALANCE", 1000))
DAILY_BONUS = int(os.getenv("DAILY_BONUS", 500))
MAX_BET = int(os.getenv("MAX_BET", 50000))
MIN_BET = int(os.getenv("MIN_BET", 1))

# MongoDB
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "gambling_bot")

# Crypto / Ethereum
ETH_NETWORK = os.getenv("ETH_NETWORK", "sepolia")          # mainnet | sepolia | goerli
WEB3_PROVIDER_URL = os.getenv("WEB3_PROVIDER_URL", "")     # Infura / Alchemy HTTPS URL
MNEMONIC = os.getenv("MNEMONIC", "")                       # 12/24-word BIP-39 mnemonic for deposit HD wallet
HOT_WALLET_KEY = os.getenv("HOT_WALLET_KEY", "")           # Private key for hot wallet (sends withdrawals)
ETHERSCAN_API_KEY = os.getenv("ETHERSCAN_API_KEY", "")     # Free Etherscan key for deposit polling

COINS_PER_ETH = int(os.getenv("COINS_PER_ETH", 100_000))
MIN_DEPOSIT_ETH = float(os.getenv("MIN_DEPOSIT_ETH", 0.001))
MIN_WITHDRAW_COINS = int(os.getenv("MIN_WITHDRAW_COINS", 1000))
CONFIRMATIONS_REQUIRED = int(os.getenv("CONFIRMATIONS_REQUIRED", 3))
DEPOSIT_CHECK_INTERVAL = int(os.getenv("DEPOSIT_CHECK_INTERVAL", 60))  # seconds

# Embed colors
COLOR_SUCCESS = 0x2ECC71
COLOR_ERROR = 0xE74C3C
COLOR_INFO = 0x3498DB
COLOR_WARNING = 0xF39C12
COLOR_GOLD = 0xF1C40F
