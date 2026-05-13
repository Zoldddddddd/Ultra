import random
import discord
from discord import app_commands
from discord.ext import commands
import config
import database.db as db
from utils.helpers import fmt_coins, fmt_balance, validate_bet, result_color


class Limbo(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="limbo", description="Set a multiplier target — win if the result is equal or higher.")
    @app_commands.describe(
        bet="Amount to bet",
        target="Target multiplier (e.g. 2.0). Higher = harder but pays more.",
    )
    async def limbo(self, interaction: discord.Interaction, bet: int, target: float):
        if target < 1.01:
            await interaction.response.send_message(
                embed=discord.Embed(description="❌ Target multiplier must be at least 1.01.", color=config.COLOR_ERROR),
                ephemeral=True,
            )
            return
        if target > 1000000:
            await interaction.response.send_message(
                embed=discord.Embed(description="❌ Target multiplier cannot exceed 1,000,000.", color=config.COLOR_ERROR),
                ephemeral=True,
            )
            return

        await db.ensure_user(interaction.user.id, config.STARTING_BALANCE)
        balance = await db.get_balance(interaction.user.id)

        if not await validate_bet(interaction, bet, balance):
            return

        # Generate multiplier: 1/rand with crash range 1.01 to ~infinity
        rand = random.random()
        if rand == 0:
            rand = 0.000001
        # 1% house edge
        result_mult = round(0.99 / rand, 2)
        result_mult = max(1.01, result_mult)

        won = result_mult >= target

        if won:
            payout = int(bet * target)
            profit = payout - bet
            new_bal = await db.update_balance(interaction.user.id, profit, "limbo_win")
        else:
            profit = -bet
            new_bal = await db.update_balance(interaction.user.id, -bet, "limbo_loss")

        # Visual bar
        if won:
            bar = "🟢" * 10
        else:
            filled = min(10, int((result_mult / target) * 10))
            bar = "🟡" * filled + "🔴" * (10 - filled)

        embed = discord.Embed(
            title=f"🚀 Limbo — {'WIN!' if won else 'BUST!'}",
            color=result_color(profit),
        )
        embed.add_field(name="Your Target", value=f"**{target:.2f}x**", inline=True)
        embed.add_field(name="Result", value=f"**{result_mult:.2f}x**", inline=True)
        embed.add_field(name="Result", value=bar, inline=False)
        embed.add_field(name="Bet", value=fmt_balance(bet), inline=True)
        embed.add_field(name="Profit/Loss", value=f"{'+'if profit>0 else ''}{profit:,} 🪙", inline=True)
        embed.add_field(name="New Balance", value=fmt_balance(new_bal), inline=True)

        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(Limbo(bot))
