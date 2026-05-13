from __future__ import annotations

from eth_account import Account
from web3 import Web3
import config

Account.enable_unaudited_hdwallet_features()

_BASE_PATH = "m/44'/60'/0'/0"


def generate_deposit_address(index: int) -> tuple[str, int]:
    """
    Derive a unique ETH deposit address for the given HD-wallet index.
    Falls back to a deterministic hash if no MNEMONIC is configured (dev mode).
    """
    if config.MNEMONIC:
        acct = Account.from_mnemonic(
            config.MNEMONIC,
            account_path=f"{_BASE_PATH}/{index}",
        )
        return acct.address.lower(), index

    # Dev fallback: deterministic but non-spendable address
    import hashlib
    fake = "0x" + hashlib.sha256(f"dev_deposit_{index}".encode()).hexdigest()[:40]
    return fake, index


def get_deposit_private_key(index: int) -> str | None:
    """Return the private key for a deposit address (needed to sweep funds)."""
    if not config.MNEMONIC:
        return None
    acct = Account.from_mnemonic(
        config.MNEMONIC,
        account_path=f"{_BASE_PATH}/{index}",
    )
    return acct.key.hex()


def get_hot_wallet() -> Account | None:
    if not config.HOT_WALLET_KEY:
        return None
    return Account.from_key(config.HOT_WALLET_KEY)


# ── Conversion helpers ────────────────────────────────────────────────────────

def wei_to_coins(amount_wei: int) -> int:
    eth = float(Web3.from_wei(amount_wei, "ether"))
    return int(eth * config.COINS_PER_ETH)


def coins_to_wei(coins: int) -> int:
    eth = coins / config.COINS_PER_ETH
    return Web3.to_wei(eth, "ether")


def coins_to_eth(coins: int) -> float:
    return coins / config.COINS_PER_ETH


def eth_to_coins(eth: float) -> int:
    return int(eth * config.COINS_PER_ETH)


def fmt_eth(amount_wei: int) -> str:
    eth = float(Web3.from_wei(amount_wei, "ether"))
    return f"{eth:.6f} ETH"


def short_hash(tx_hash: str) -> str:
    return f"{tx_hash[:10]}...{tx_hash[-6:]}"
