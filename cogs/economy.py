import discord
from discord import app_commands
from discord.ext import commands
from datetime import date
import config
import database.db as db
from utils.helpers import fmt_coins, fmt_balance


class Economy(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="balance", description="Check your coin balance.")
    async def balance(self, interaction: discord.Interaction):
        user = await db.ensure_user(interaction.user.id, config.STARTING_BALANCE)
        embed = discord.Embed(
            title=f"💰 {interaction.user.display_name}'s Balance",
            color=config.COLOR_GOLD,
        )
        embed.add_field(name="Balance", value=fmt_balance(user["balance"]), inline=True)
        embed.add_field(name="Total Wagered", value=fmt_balance(user["total_wagered"]), inline=True)
        embed.add_field(name="Total Won", value=fmt_balance(user["total_won"]), inline=True)
        embed.set_thumbnail(url=interaction.user.display_avatar.url)
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="deposit", description="Deposit coins into your account.")
    @app_commands.describe(amount="Amount to deposit (min 1)")
    async def deposit(self, interaction: discord.Interaction, amount: int):
        if amount <= 0:
            await interaction.response.send_message(
                embed=discord.Embed(description="❌ Amount must be positive.", color=config.COLOR_ERROR),
                ephemeral=True,
            )
            return

        await db.ensure_user(interaction.user.id, config.STARTING_BALANCE)
        new_bal = await db.update_balance(interaction.user.id, amount, "deposit")

        embed = discord.Embed(
            title="✅ Deposit Successful",
            description=f"Deposited {fmt_coins(amount)} to your account.",
            color=config.COLOR_SUCCESS,
        )
        embed.add_field(name="New Balance", value=fmt_balance(new_bal))
        embed.set_footer(text="Note: This is a virtual currency for entertainment only.")
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="withdraw", description="Withdraw coins from your account.")
    @app_commands.describe(amount="Amount to withdraw")
    async def withdraw(self, interaction: discord.Interaction, amount: int):
        if amount <= 0:
            await interaction.response.send_message(
                embed=discord.Embed(description="❌ Amount must be positive.", color=config.COLOR_ERROR),
                ephemeral=True,
            )
            return

        await db.ensure_user(interaction.user.id, config.STARTING_BALANCE)
        balance = await db.get_balance(interaction.user.id)

        if amount > balance:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description=f"❌ Insufficient balance. You have {fmt_coins(balance)}.",
                    color=config.COLOR_ERROR,
                ),
                ephemeral=True,
            )
            return

        new_bal = await db.update_balance(interaction.user.id, -amount, "withdraw")
        embed = discord.Embed(
            title="✅ Withdrawal Successful",
            description=f"Withdrew {fmt_coins(amount)} from your account.",
            color=config.COLOR_SUCCESS,
        )
        embed.add_field(name="New Balance", value=fmt_balance(new_bal))
        embed.set_footer(text="Note: This is a virtual currency for entertainment only.")
        await interaction.response.send_message(embed=embed)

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
                sign = "+" if tx["amount"] >= 0 else ""
                lines.append(
                    f"`{tx['timestamp'][:16]}` **{tx['type'].upper()}** {sign}{tx['amount']:,} 🪙 → bal: {tx['balance_after']:,}"
                )
            embed.description = "\n".join(lines)

        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Economy(bot))
