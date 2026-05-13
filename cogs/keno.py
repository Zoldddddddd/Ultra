import random
import discord
from discord import app_commands
from discord.ext import commands
import config
import database.db as db
from utils.helpers import fmt_coins, fmt_balance, validate_bet, result_color

# Keno payout table (picks → matches → multiplier)
# Based on standard keno odds with house edge
PAYOUT_TABLE: dict[int, dict[int, float]] = {
    1:  {1: 3.96},
    2:  {2: 10.0, 1: 1.0},
    3:  {3: 46.0, 2: 5.0, 1: 1.0},
    4:  {4: 120.0, 3: 9.0, 2: 2.0},
    5:  {5: 800.0, 4: 15.0, 3: 4.0, 2: 1.5},
    6:  {6: 1500.0, 5: 50.0, 4: 8.0, 3: 2.0},
    7:  {7: 5000.0, 6: 100.0, 5: 20.0, 4: 5.0, 3: 1.5},
    8:  {8: 10000.0, 7: 500.0, 6: 50.0, 5: 12.0, 4: 3.0},
    9:  {9: 25000.0, 8: 1000.0, 7: 100.0, 6: 25.0, 5: 6.0, 4: 1.5},
    10: {10: 100000.0, 9: 5000.0, 8: 200.0, 7: 50.0, 6: 12.0, 5: 4.0},
}

KENO_NUMBERS = 80
KENO_DRAW = 20


def draw_numbers() -> list[int]:
    return sorted(random.sample(range(1, KENO_NUMBERS + 1), KENO_DRAW))


def number_grid(
    picked: list[int],
    drawn: list[int],
    show_drawn: bool = False,
) -> str:
    lines = []
    for row in range(8):
        line = []
        for col in range(10):
            n = row * 10 + col + 1
            if n in picked and (show_drawn and n in drawn):
                line.append("🟡")  # picked and drawn = match
            elif n in picked:
                line.append("🔵")  # picked but not drawn
            elif show_drawn and n in drawn:
                line.append("🟢")  # drawn but not picked
            else:
                line.append("⬛")
        lines.append("".join(line))
    return "\n".join(lines)


class KenoPickView(discord.ui.View):
    def __init__(self, user_id: int, bet: int, picks: int):
        super().__init__(timeout=120)
        self.user_id = user_id
        self.bet = bet
        self.max_picks = picks
        self.selected: list[int] = []
        self._build_buttons()

    def _build_buttons(self):
        # We can only add 25 buttons max in discord (5 rows × 5 buttons)
        # Show numbers 1-20 on 4 rows + play button
        for i in range(1, 21):
            row_idx = (i - 1) // 5
            btn = discord.ui.Button(
                label=str(i),
                style=discord.ButtonStyle.secondary,
                row=row_idx,
                custom_id=f"keno_num_{i}",
            )
            btn.callback = self._make_pick_callback(i)
            self.add_item(btn)

        play_btn = discord.ui.Button(
            label="🎰 Play!",
            style=discord.ButtonStyle.success,
            row=4,
            custom_id="keno_play",
            disabled=True,
        )
        play_btn.callback = self._play_callback
        self.add_item(play_btn)

    def _make_pick_callback(self, number: int):
        async def callback(interaction: discord.Interaction):
            if interaction.user.id != self.user_id:
                await interaction.response.send_message("This isn't your game!", ephemeral=True)
                return

            if number in self.selected:
                self.selected.remove(number)
                for child in self.children:
                    if hasattr(child, "custom_id") and child.custom_id == f"keno_num_{number}":
                        child.style = discord.ButtonStyle.secondary
            elif len(self.selected) < self.max_picks:
                self.selected.append(number)
                for child in self.children:
                    if hasattr(child, "custom_id") and child.custom_id == f"keno_num_{number}":
                        child.style = discord.ButtonStyle.primary

            # Enable play button when enough picks selected
            for child in self.children:
                if hasattr(child, "custom_id") and child.custom_id == "keno_play":
                    child.disabled = len(self.selected) < 1

            embed = discord.Embed(title="🎰 Keno — Pick Your Numbers!", color=config.COLOR_INFO)
            embed.add_field(
                name="Numbers",
                value=f"Selected: {', '.join(map(str, sorted(self.selected))) or 'None'} ({len(self.selected)}/{self.max_picks})",
                inline=False,
            )
            embed.add_field(name="Bet", value=fmt_balance(self.bet), inline=True)
            embed.set_footer(text=f"Pick 1–{self.max_picks} numbers from 1–20, then press Play!")
            await interaction.response.edit_message(embed=embed, view=self)

        return callback

    async def _play_callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your game!", ephemeral=True)
            return

        if not self.selected:
            await interaction.response.send_message("Pick at least 1 number!", ephemeral=True)
            return

        drawn = draw_numbers()
        matches = [n for n in self.selected if n in drawn]
        num_picks = len(self.selected)
        num_matches = len(matches)

        payout_mult = PAYOUT_TABLE.get(num_picks, {}).get(num_matches, 0.0)
        payout = int(self.bet * payout_mult)
        profit = payout - self.bet

        if payout > 0:
            new_bal = await db.update_balance(self.user_id, profit, "keno_win")
        else:
            new_bal = await db.update_balance(self.user_id, -self.bet, "keno_loss")

        self.stop()
        for child in self.children:
            child.disabled = True

        # Build result grid (only show 1–20 for legibility)
        picked_set = set(self.selected)
        drawn_in_range = [n for n in drawn if n <= 20]

        grid_lines = []
        for row in range(4):
            line = []
            for col in range(5):
                n = row * 5 + col + 1
                if n in picked_set and n in drawn:
                    line.append("🟡")
                elif n in picked_set:
                    line.append("🔵")
                elif n in drawn:
                    line.append("🟢")
                else:
                    line.append("⬛")
            grid_lines.append("".join(line))
        grid = "\n".join(grid_lines)

        embed = discord.Embed(
            title=f"🎰 Keno — {'WIN!' if profit > 0 else 'No win'}",
            color=result_color(profit),
        )
        embed.add_field(name="Your Picks", value=", ".join(map(str, sorted(self.selected))), inline=False)
        embed.add_field(name="Drawn (1-20 shown)", value=", ".join(map(str, drawn_in_range)), inline=False)
        embed.add_field(name="Matches", value=str(num_matches), inline=True)
        embed.add_field(name="Multiplier", value=f"{payout_mult:.2f}x", inline=True)
        embed.add_field(name="Profit/Loss", value=f"{'+'if profit>0 else ''}{profit:,} 🪙", inline=True)
        embed.add_field(name="Legend", value="🔵 Picked | 🟡 Match | 🟢 Drawn (not picked)", inline=False)
        embed.add_field(name="Grid", value=grid, inline=False)
        embed.add_field(name="New Balance", value=fmt_balance(new_bal), inline=True)
        await interaction.response.edit_message(embed=embed, view=self)


class Keno(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="keno", description="Play Keno — pick numbers and match the draw!")
    @app_commands.describe(
        bet="Amount to bet",
        picks="How many numbers you want to pick (1–10)",
    )
    async def keno(self, interaction: discord.Interaction, bet: int, picks: int = 5):
        if not (1 <= picks <= 10):
            await interaction.response.send_message(
                embed=discord.Embed(description="❌ Picks must be between 1 and 10.", color=config.COLOR_ERROR),
                ephemeral=True,
            )
            return

        await db.ensure_user(interaction.user.id, config.STARTING_BALANCE)
        balance = await db.get_balance(interaction.user.id)

        if not await validate_bet(interaction, bet, balance):
            return

        view = KenoPickView(interaction.user.id, bet, picks)
        embed = discord.Embed(title="🎰 Keno — Pick Your Numbers!", color=config.COLOR_INFO)
        embed.add_field(name="Bet", value=fmt_balance(bet), inline=True)
        embed.add_field(name="Max Picks", value=str(picks), inline=True)
        embed.add_field(name="How to Play", value="Select numbers from 1–20 below, then press Play!", inline=False)
        embed.set_footer(text=f"Pick 1–{picks} numbers, then click 🎰 Play!")
        await interaction.response.send_message(embed=embed, view=view)


async def setup(bot: commands.Bot):
    await bot.add_cog(Keno(bot))
