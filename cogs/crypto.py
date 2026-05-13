"""
Crypto deposit & withdrawal cog.

/deposit          — shows the user's unique ETH deposit address + QR info
/withdraw         — burns coins and sends ETH from the hot wallet
/walletaddress    — save a default ETH address for future withdrawals
/cryptohistory    — list recent deposits and withdrawals
"""
from __future__ import annotations

import asyncio
import logging

import discord
from discord import app_commands
from discord.ext import commands
from web3 import Web3

import config
import database.db as db
from utils.crypto_utils import (
    coins_to_eth,
    coins_to_wei,
    fmt_eth,
    get_hot_wallet,
    short_hash,
)
from utils.helpers import fmt_balance, fmt_coins

log = logging.getLogger("cogs.crypto")


class Crypto(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    # ── /deposit ──────────────────────────────────────────────────────────────

    @app_commands.command(
        name="deposit",
        description="Get your unique ETH deposit address to top up your coin balance.",
    )
    async def deposit(self, interaction: discord.Interaction):
        await db.ensure_user(interaction.user.id, config.STARTING_BALANCE)
        user = await db.get_user(interaction.user.id)

        address = user.get("deposit_address") or "Generating…"
        eth_per_coin = 1 / config.COINS_PER_ETH

        embed = discord.Embed(
            title="📥 Crypto Deposit",
            description=(
                "Send **ETH** to your personal deposit address below.\n"
                "Your balance is credited automatically once the transaction reaches "
                f"**{config.CONFIRMATIONS_REQUIRED} confirmations**."
            ),
            color=config.COLOR_INFO,
        )
        embed.add_field(name="Your Deposit Address", value=f"```{address}```", inline=False)
        embed.add_field(name="Network", value=config.ETH_NETWORK.capitalize(), inline=True)
        embed.add_field(name="Min Deposit", value=f"{config.MIN_DEPOSIT_ETH} ETH", inline=True)
        embed.add_field(
            name="Exchange Rate",
            value=f"1 ETH = **{config.COINS_PER_ETH:,}** 🪙",
            inline=True,
        )
        embed.add_field(
            name="Confirmations Required",
            value=str(config.CONFIRMATIONS_REQUIRED),
            inline=True,
        )
        embed.add_field(
            name="Current Balance",
            value=fmt_balance(user["balance"]),
            inline=True,
        )
        embed.set_footer(
            text="⚠️  Only send ETH on the correct network. Other tokens will be lost."
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ── /withdraw ─────────────────────────────────────────────────────────────

    @app_commands.command(
        name="withdraw",
        description="Withdraw coins as ETH to your wallet address.",
    )
    @app_commands.describe(
        amount="Number of coins to withdraw",
        wallet="Destination ETH address (leave blank to use your saved address)",
    )
    async def withdraw(
        self,
        interaction: discord.Interaction,
        amount: int,
        wallet: str | None = None,
    ):
        await db.ensure_user(interaction.user.id, config.STARTING_BALANCE)
        user = await db.get_user(interaction.user.id)

        # Resolve wallet address
        destination = wallet or user.get("withdrawal_address")
        if not destination:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description=(
                        "❌ No wallet address provided.\n"
                        "Pass one with `/withdraw amount wallet:0x…` or save a default "
                        "with `/walletaddress`."
                    ),
                    color=config.COLOR_ERROR,
                ),
                ephemeral=True,
            )
            return

        if not Web3.is_address(destination):
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="❌ Invalid ETH address.",
                    color=config.COLOR_ERROR,
                ),
                ephemeral=True,
            )
            return

        destination = Web3.to_checksum_address(destination)

        # Validate amount
        if amount < config.MIN_WITHDRAW_COINS:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description=f"❌ Minimum withdrawal is **{config.MIN_WITHDRAW_COINS:,}** 🪙.",
                    color=config.COLOR_ERROR,
                ),
                ephemeral=True,
            )
            return

        balance = user["balance"]
        if amount > balance:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description=f"❌ Insufficient balance. You have {fmt_coins(balance)}.",
                    color=config.COLOR_ERROR,
                ),
                ephemeral=True,
            )
            return

        amount_wei = coins_to_wei(amount)
        amount_eth = coins_to_eth(amount)

        # Defer so we have time to broadcast the tx
        await interaction.response.defer(ephemeral=True)

        # Deduct coins immediately (refund on failure)
        new_bal = await db.update_balance(interaction.user.id, -amount, "withdraw_pending")
        withdrawal_id = await db.create_withdrawal(
            interaction.user.id, destination, amount, amount_wei
        )

        tx_hash = await self._send_eth(destination, amount_wei)

        if tx_hash:
            await db.update_withdrawal(withdrawal_id, tx_hash=tx_hash, status="completed")
            embed = discord.Embed(title="✅ Withdrawal Sent!", color=config.COLOR_SUCCESS)
            embed.add_field(
                name="Amount",
                value=f"{amount:,} 🪙  →  {amount_eth:.6f} ETH",
                inline=False,
            )
            embed.add_field(name="To", value=f"`{destination}`", inline=False)
            embed.add_field(name="TX Hash", value=f"`{short_hash(tx_hash)}`", inline=False)
            embed.add_field(name="New Balance", value=fmt_balance(new_bal), inline=True)
            embed.set_footer(text="Transaction may take a few minutes to confirm on-chain.")
        else:
            # Refund on failure
            refunded_bal = await db.update_balance(
                interaction.user.id, amount, "withdraw_refund"
            )
            await db.update_withdrawal(withdrawal_id, status="failed", error="Broadcast failed")
            embed = discord.Embed(
                title="❌ Withdrawal Failed",
                description=(
                    "The transaction could not be broadcast. "
                    "Your coins have been refunded."
                ),
                color=config.COLOR_ERROR,
            )
            embed.add_field(name="Refunded Balance", value=fmt_balance(refunded_bal), inline=True)

        await interaction.followup.send(embed=embed, ephemeral=True)

    # ── /walletaddress ────────────────────────────────────────────────────────

    @app_commands.command(
        name="walletaddress",
        description="Save your default ETH withdrawal address.",
    )
    @app_commands.describe(wallet="Your ETH wallet address (0x…)")
    async def walletaddress(self, interaction: discord.Interaction, wallet: str):
        if not Web3.is_address(wallet):
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="❌ Invalid ETH address.", color=config.COLOR_ERROR
                ),
                ephemeral=True,
            )
            return

        wallet = Web3.to_checksum_address(wallet)
        await db.ensure_user(interaction.user.id, config.STARTING_BALANCE)
        await db.set_withdrawal_address(interaction.user.id, wallet)

        embed = discord.Embed(
            title="✅ Withdrawal Address Saved",
            color=config.COLOR_SUCCESS,
        )
        embed.add_field(name="Address", value=f"`{wallet}`", inline=False)
        embed.set_footer(
            text="Future /withdraw calls will use this address unless you specify another."
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ── /cryptohistory ────────────────────────────────────────────────────────

    @app_commands.command(
        name="cryptohistory",
        description="View your recent crypto deposits and withdrawals.",
    )
    async def cryptohistory(self, interaction: discord.Interaction):
        await db.ensure_user(interaction.user.id, config.STARTING_BALANCE)

        deposits = await db.get_deposit_history(interaction.user.id, 5)
        withdrawals = await db.get_withdrawal_history(interaction.user.id, 5)

        embed = discord.Embed(title="📊 Crypto History", color=config.COLOR_INFO)

        if deposits:
            lines = []
            for d in deposits:
                ts = d["timestamp"].strftime("%m-%d %H:%M") if hasattr(d["timestamp"], "strftime") else str(d["timestamp"])[:16]
                eth_val = d["amount_wei"] / 10**18
                lines.append(
                    f"`{ts}` ✅ +{eth_val:.4f} ETH → {d['amount_coins']:,} 🪙  [{d['status']}]"
                )
            embed.add_field(name="Recent Deposits", value="\n".join(lines), inline=False)
        else:
            embed.add_field(name="Recent Deposits", value="No deposits yet.", inline=False)

        if withdrawals:
            lines = []
            for w in withdrawals:
                ts = w["requested_at"].strftime("%m-%d %H:%M") if hasattr(w["requested_at"], "strftime") else str(w["requested_at"])[:16]
                eth_val = w["amount_wei"] / 10**18
                lines.append(
                    f"`{ts}` 📤 {w['amount_coins']:,} 🪙 → {eth_val:.4f} ETH  [{w['status']}]"
                )
            embed.add_field(name="Recent Withdrawals", value="\n".join(lines), inline=False)
        else:
            embed.add_field(name="Recent Withdrawals", value="No withdrawals yet.", inline=False)

        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ── Internal: broadcast ETH tx ────────────────────────────────────────────

    async def _send_eth(self, to: str, amount_wei: int) -> str | None:
        """
        Broadcast an ETH transfer from the hot wallet.
        Returns the tx hash string on success, or None on failure.
        In dev mode (no WEB3_PROVIDER_URL / HOT_WALLET_KEY) returns a fake hash.
        """
        if not config.WEB3_PROVIDER_URL or not config.HOT_WALLET_KEY:
            # Dev / simulation mode
            import hashlib, time
            fake = "0x" + hashlib.sha256(
                f"{to}{amount_wei}{time.time()}".encode()
            ).hexdigest()
            log.warning("DEV MODE: simulated tx hash %s", fake)
            return fake

        try:
            w3 = Web3(Web3.HTTPProvider(config.WEB3_PROVIDER_URL))
            hot = get_hot_wallet()
            if hot is None:
                return None

            nonce = w3.eth.get_transaction_count(hot.address, "pending")
            gas_price = w3.eth.gas_price

            raw_tx = {
                "nonce": nonce,
                "to": to,
                "value": amount_wei,
                "gas": 21_000,
                "gasPrice": gas_price,
                "chainId": w3.eth.chain_id,
            }

            signed = w3.eth.account.sign_transaction(raw_tx, config.HOT_WALLET_KEY)
            tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
            return tx_hash.hex()

        except Exception as exc:
            log.error("ETH send failed: %s", exc)
            return None


async def setup(bot: commands.Bot):
    await bot.add_cog(Crypto(bot))
