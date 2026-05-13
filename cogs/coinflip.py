import random
import discord
from discord import app_commands
from discord.ext import commands
import config
import database.db as db
from utils.helpers import fmt_coins, fmt_balance, validate_bet, result_color


class CoinFlip(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="coinflip", description="Flip a coin — bet on heads or tails.")
    @app_commands.describe(bet="Amount to bet", side="heads or tails")
    @app_commands.choices(side=[
        app_commands.Choice(name="Heads", value="heads"),
        app_commands.Choice(name="Tails", value="tails"),
    ])
    async def coinflip(
        self,
        interaction: discord.Interaction,
        bet: int,
        side: app_commands.Choice[str],
    ):
        await db.ensure_user(interaction.user.id, config.STARTING_BALANCE)
        balance = await db.get_balance(interaction.user.id)

        if not await validate_bet(interaction, bet, balance):
            return

        result = random.choice(["heads", "tails"])
        won = result == side.value
        emoji = "🪙" if result == "heads" else "🔵"
        side_emoji = "🪙" if side.value == "heads" else "🔵"

        if won:
            profit = bet
            new_bal = await db.update_balance(interaction.user.id, bet, "coinflip_win")
        else:
            profit = -bet
            new_bal = await db.update_balance(interaction.user.id, -bet, "coinflip_loss")

        embed = discord.Embed(
            title=f"{'✅ You Won!' if won else '❌ You Lost!'}",
            color=result_color(profit),
        )
        embed.add_field(name="Your Pick", value=f"{side_emoji} {side.value.capitalize()}", inline=True)
        embed.add_field(name="Result", value=f"{emoji} {result.capitalize()}", inline=True)
        embed.add_field(name="Profit/Loss", value=f"{'+'if profit>0 else ''}{profit:,} 🪙", inline=True)
        embed.add_field(name="Bet", value=fmt_balance(bet), inline=True)
        embed.add_field(name="New Balance", value=fmt_balance(new_bal), inline=True)
        embed.add_field(name="Multiplier", value="2.00x", inline=True)

        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(CoinFlip(bot))
