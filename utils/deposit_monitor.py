"""
Auto-deposit monitor.

Polls Etherscan every DEPOSIT_CHECK_INTERVAL seconds for incoming ETH
transactions to all known user deposit addresses.  When a confirmed deposit
is detected it credits the user's in-game balance and sends a DM.

If no ETHERSCAN_API_KEY is configured the monitor starts but silently skips
each cycle — useful for local dev without real blockchain access.
"""
from __future__ import annotations

import asyncio
import logging

import aiohttp
import discord

import config
import database.db as db
from utils.crypto_utils import wei_to_coins, short_hash
from utils.helpers import fmt_balance

log = logging.getLogger("deposit_monitor")

_ETHERSCAN_HOSTS = {
    "mainnet": "api.etherscan.io",
    "sepolia": "api-sepolia.etherscan.io",
    "goerli":  "api-goerli.etherscan.io",
}


class DepositMonitor:
    def __init__(self, bot: discord.ext.commands.Bot):
        self.bot = bot
        self._task: asyncio.Task | None = None

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def start(self):
        self._task = asyncio.create_task(self._loop(), name="deposit_monitor")
        log.info("Deposit monitor started (interval=%ds)", config.DEPOSIT_CHECK_INTERVAL)

    def stop(self):
        if self._task and not self._task.done():
            self._task.cancel()

    # ── Main loop ─────────────────────────────────────────────────────────────

    async def _loop(self):
        await self.bot.wait_until_ready()
        while True:
            try:
                await self._check_all()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                log.exception("Unhandled error in deposit monitor: %s", exc)
            await asyncio.sleep(config.DEPOSIT_CHECK_INTERVAL)

    async def _check_all(self):
        if not config.ETHERSCAN_API_KEY:
            return  # silently skip in dev mode

        addresses = await db.get_all_deposit_addresses()
        if not addresses:
            return

        host = _ETHERSCAN_HOSTS.get(config.ETH_NETWORK, "api.etherscan.io")

        async with aiohttp.ClientSession() as session:
            for row in addresses:
                try:
                    await self._check_address(session, host, row["user_id"], row["deposit_address"])
                    await asyncio.sleep(0.25)   # stay under Etherscan free-tier rate limit
                except Exception as exc:
                    log.warning("Error checking address %s: %s", row["deposit_address"], exc)

    async def _check_address(
        self,
        session: aiohttp.ClientSession,
        host: str,
        user_id: int,
        address: str,
    ):
        url = (
            f"https://{host}/api"
            f"?module=account&action=txlist"
            f"&address={address}"
            f"&sort=desc&page=1&offset=20"
            f"&apikey={config.ETHERSCAN_API_KEY}"
        )

        async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
            data = await resp.json()

        if data.get("status") != "1":
            return

        for tx in data.get("result", []):
            # Only count incoming, successful, non-zero transactions
            if tx.get("to", "").lower() != address.lower():
                continue
            if tx.get("isError") == "1":
                continue

            confirmations = int(tx.get("confirmations", 0))
            if confirmations < config.CONFIRMATIONS_REQUIRED:
                continue

            amount_wei = int(tx["value"])
            if amount_wei == 0:
                continue

            amount_coins = wei_to_coins(amount_wei)
            if amount_coins < 1:
                continue

            tx_hash = tx["hash"]
            is_new = await db.create_deposit(user_id, address, tx_hash, amount_wei, amount_coins)
            if not is_new:
                continue  # already processed

            await db.confirm_deposit(tx_hash)
            new_bal = await db.update_balance(user_id, amount_coins, "crypto_deposit", tx_hash)

            log.info(
                "Deposit credited: user=%s tx=%s coins=%s",
                user_id, short_hash(tx_hash), amount_coins,
            )
            await self._notify_user(user_id, amount_wei, amount_coins, tx_hash, new_bal)

    # ── User notification ─────────────────────────────────────────────────────

    async def _notify_user(
        self,
        user_id: int,
        amount_wei: int,
        amount_coins: int,
        tx_hash: str,
        new_balance: int,
    ):
        try:
            user = await self.bot.fetch_user(user_id)
            eth_amount = amount_wei / 10**18

            embed = discord.Embed(
                title="✅ Deposit Confirmed!",
                description="Your ETH deposit has been credited to your account.",
                color=config.COLOR_SUCCESS,
            )
            embed.add_field(name="ETH Received", value=f"{eth_amount:.6f} ETH", inline=True)
            embed.add_field(name="Coins Credited", value=f"{amount_coins:,} 🪙", inline=True)
            embed.add_field(name="New Balance", value=fmt_balance(new_balance), inline=True)
            embed.add_field(
                name="Transaction",
                value=f"`{short_hash(tx_hash)}`",
                inline=False,
            )
            embed.set_footer(text=f"Network: {config.ETH_NETWORK.capitalize()}")
            await user.send(embed=embed)
        except Exception:
            pass  # DMs may be disabled — not critical
