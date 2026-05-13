import discord
from discord import app_commands
from discord.ext import commands
from datetime import date
import config
import database.db as db
from utils.helpers import fmt_balance, fmt_coins


class Economy(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="balance", description="Check your coin balance and stats.")
    async def balance(self, interaction: discord.Interaction):
        user = await db.ensure_user(interaction.user.id, config.STARTING_BALANCE)

        deposit_addr = user.get("deposit_address", "N/A")
        withdraw_addr = user.get("withdrawal_address") or "Not set — use /walletaddress"

        embed = discord.Embed(
            title=f"💰 {interaction.user.display_name}'s Account",
            color=config.COLOR_GOLD,
        )
        embed.add_field(name="Balance", value=fmt_balance(user["balance"]), inline=True)
        embed.add_field(name="Total Wagered", value=fmt_balance(user["total_wagered"]), inline=True)
        embed.add_field(name="Total Won", value=fmt_balance(user["total_won"]), inline=True)
        embed.add_field(name="Deposit Address", value=f"`{deposit_addr}`", inline=False)
        embed.add_field(name="Withdrawal Address", value=f"`{withdraw_addr}`", inline=False)
        embed.set_thumbnail(url=interaction.user.display_avatar.url)
        embed.set_footer(text="Use /deposit to get ETH → coins  |  /withdraw to cash out")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="daily", description="Claim your daily bonus coins.")
    async def daily(self, interaction: discord.Interaction):
        await db.ensure_user(interaction.user.id, config.STARTING_BALANCE)
        last = await db.get_last_daily(interaction.user.id)
        today = str(date.today())

        if last == today:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="⏰ You've already claimed your daily bonus today. Come back tomorrow!",
                    color=config.COLOR_WARNING,
                ),
                ephemeral=True,
            )
            return

        await db.set_last_daily(interaction.user.id, today)
        new_bal = await db.update_balance(interaction.user.id, config.DAILY_BONUS, "daily")

        embed = discord.Embed(
            title="🎁 Daily Bonus Claimed!",
            description=f"You received {fmt_coins(config.DAILY_BONUS)}!",
            color=config.COLOR_SUCCESS,
        )
        embed.add_field(name="New Balance", value=fmt_balance(new_bal))
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="leaderboard", description="View the richest players.")
    async def leaderboard(self, interaction: discord.Interaction):
        rows = await db.get_leaderboard(10)
        embed = discord.Embed(title="🏆 Leaderboard", color=config.COLOR_GOLD)

        if not rows:
            embed.description = "No players yet."
        else:
            medals = ["🥇", "🥈", "🥉"]
            lines = []
            for i, row in enumerate(rows):
                prefix = medals[i] if i < 3 else f"`{i+1}.`"
                try:
                    user = await interaction.client.fetch_user(row["user_id"])
                    name = user.display_name
                except Exception:
                    name = f"User {row['user_id']}"
                lines.append(f"{prefix} **{name}** — {fmt_balance(row['balance'])}")
            embed.description = "\n".join(lines)

        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="history", description="View your recent transaction history.")
    async def history(self, interaction: discord.Interaction):
        await db.ensure_user(interaction.user.id, config.STARTING_BALANCE)
        txs = await db.get_transactions(interaction.user.id, 10)

        embed = discord.Embed(title="📋 Transaction History", color=config.COLOR_INFO)
        if not txs:
            embed.description = "No transactions yet."
        else:
            lines = []
            for tx in txs:
                ts = tx["timestamp"]
                ts_str = ts.strftime("%m-%d %H:%M") if hasattr(ts, "strftime") else str(ts)[:16]
                sign = "+" if tx["amount"] >= 0 else ""
                lines.append(
                    f"`{ts_str}` **{tx['type'].upper()}** "
                    f"{sign}{tx['amount']:,} 🪙 → bal: {tx['balance_after']:,}"
                )
            embed.description = "\n".join(lines)

        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Economy(bot))
