import os
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")
PREFIX = os.getenv("PREFIX", "!")
STARTING_BALANCE = int(os.getenv("STARTING_BALANCE", 1000))
DAILY_BONUS = int(os.getenv("DAILY_BONUS", 500))
MAX_BET = int(os.getenv("MAX_BET", 50000))
MIN_BET = int(os.getenv("MIN_BET", 1))

# Embed colors
COLOR_SUCCESS = 0x2ECC71
COLOR_ERROR = 0xE74C3C
COLOR_INFO = 0x3498DB
COLOR_WARNING = 0xF39C12
COLOR_GOLD = 0xF1C40F
