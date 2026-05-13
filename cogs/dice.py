import random
import discord
from discord import app_commands
from discord.ext import commands
import config
import database.db as db
from utils.helpers import fmt_coins, fmt_balance, validate_bet, result_color


DICE_FACES = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣"]


class Dice(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="dice", description="Roll dice — bet over or under a target number.")
    @app_commands.describe(
        bet="Amount to bet",
        target="Target number (2-12)",
        direction="over or under the target",
    )
    @app_commands.choices(direction=[
        app_commands.Choice(name="Over", value="over"),
        app_commands.Choice(name="Under", value="under"),
    ])
    async def dice(
        self,
        interaction: discord.Interaction,
        bet: int,
        target: int,
        direction: app_commands.Choice[str],
    ):
        if not (2 <= target <= 12):
            await interaction.response.send_message(
                embed=discord.Embed(description="❌ Target must be between 2 and 12.", color=config.COLOR_ERROR),
                ephemeral=True,
            )
            return

        await db.ensure_user(interaction.user.id, config.STARTING_BALANCE)
        balance = await db.get_balance(interaction.user.id)

        if not await validate_bet(interaction, bet, balance):
            return

        d1, d2 = random.randint(1, 6), random.randint(1, 6)
        total = d1 + d2

        if direction.value == "over":
            win_count = sum(1 for a in range(1, 7) for b in range(1, 7) if a + b > target)
        else:
            win_count = sum(1 for a in range(1, 7) for b in range(1, 7) if a + b < target)

        win_prob = win_count / 36
        if win_prob <= 0:
            await interaction.response.send_message(
                embed=discord.Embed(description="❌ That target/direction combo is impossible.", color=config.COLOR_ERROR),
                ephemeral=True,
            )
            return

        multiplier = round(0.99 / win_prob, 2)

        if direction.value == "over":
            won = total > target
        else:
            won = total < target

        if won:
            profit = int(bet * multiplier) - bet
            new_bal = await db.update_balance(interaction.user.id, profit, "dice_win")
        else:
            profit = -bet
            new_bal = await db.update_balance(interaction.user.id, -bet, "dice_loss")

        embed = discord.Embed(
            title=f"🎲 {'You Won!' if won else 'You Lost!'}",
            color=result_color(profit),
        )
        embed.add_field(name="Dice", value=f"{DICE_FACES[d1-1]} {DICE_FACES[d2-1]}", inline=True)
        embed.add_field(name="Total", value=f"**{total}**", inline=True)
        embed.add_field(name="Your Bet", value=f"{direction.value.upper()} {target}", inline=True)
        embed.add_field(name="Multiplier", value=f"{multiplier}x", inline=True)
        embed.add_field(name="Profit/Loss", value=f"{'+'if profit>0 else ''}{profit:,} 🪙", inline=True)
        embed.add_field(name="New Balance", value=fmt_balance(new_bal), inline=True)

        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(Dice(bot))
