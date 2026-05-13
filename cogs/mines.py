import random
import math
import discord
from discord import app_commands
from discord.ext import commands
import config
import database.db as db
from utils.helpers import fmt_coins, fmt_balance, validate_bet, result_color

ACTIVE_MINES: dict[int, dict] = {}
GRID_SIZE = 25  # 5x5


def calculate_multiplier(total_tiles: int, mines: int, revealed: int) -> float:
    """Calculate payout multiplier using combinatorics with 1% house edge."""
    if revealed == 0:
        return 1.0
    safe = total_tiles - mines
    numerator = 1.0
    denominator = 1.0
    for i in range(revealed):
        numerator *= (total_tiles - i)
        denominator *= (safe - i)
    if denominator == 0:
        return 0.0
    raw = numerator / denominator
    return round(raw * 0.99, 4)


def grid_to_emoji(
    grid: list[bool],
    revealed: list[int],
    show_all: bool = False,
    clicked: int | None = None,
) -> str:
    lines = []
    for row in range(5):
        line = []
        for col in range(5):
            idx = row * 5 + col
            if idx in revealed:
                line.append("💎")
            elif show_all and grid[idx]:
                line.append("💣")
            elif show_all:
                line.append("🟩")
            else:
                line.append("⬛")
        lines.append("".join(line))
    return "\n".join(lines)


class MinesView(discord.ui.View):
    def __init__(self, user_id: int):
        super().__init__(timeout=300)
        self.user_id = user_id
        self._build_buttons()

    def _build_buttons(self):
        for i in range(GRID_SIZE):
            row = i // 5
            btn = discord.ui.Button(
                label="⬛",
                style=discord.ButtonStyle.secondary,
                row=row,
                custom_id=f"mine_{i}",
            )
            btn.callback = self._make_callback(i)
            self.add_item(btn)

    def _make_callback(self, tile_idx: int):
        async def callback(interaction: discord.Interaction):
            if interaction.user.id != self.user_id:
                await interaction.response.send_message("This isn't your game!", ephemeral=True)
                return

            game = ACTIVE_MINES.get(self.user_id)
            if not game:
                await interaction.response.send_message("No active game.", ephemeral=True)
                return
            if tile_idx in game["revealed"]:
                await interaction.response.send_message("Already revealed.", ephemeral=True)
                return

            if game["grid"][tile_idx]:  # Hit a mine
                profit = -game["bet"]
                new_bal = await db.update_balance(self.user_id, -game["bet"], "mines_loss")
                del ACTIVE_MINES[self.user_id]

                # Reveal all
                for child in self.children:
                    if hasattr(child, "custom_id") and child.custom_id.startswith("mine_"):
                        idx = int(child.custom_id.split("_")[1])
                        if idx == tile_idx:
                            child.label = "💥"
                            child.style = discord.ButtonStyle.danger
                        elif game["grid"][idx]:
                            child.label = "💣"
                            child.style = discord.ButtonStyle.danger
                        elif idx in game["revealed"]:
                            child.label = "💎"
                            child.style = discord.ButtonStyle.success
                        else:
                            child.label = "🟩"
                        child.disabled = True
                    elif hasattr(child, "custom_id") and child.custom_id == "cashout":
                        child.disabled = True

                self.stop()
                embed = discord.Embed(title="💥 BOOM! You hit a mine!", color=config.COLOR_ERROR)
                embed.add_field(name="Bet Lost", value=fmt_coins(game["bet"]), inline=True)
                embed.add_field(name="Tiles Revealed", value=str(len(game["revealed"])), inline=True)
                embed.add_field(name="New Balance", value=fmt_balance(new_bal), inline=True)
                await interaction.response.edit_message(embed=embed, view=self)

            else:  # Safe tile
                game["revealed"].append(tile_idx)
                mult = calculate_multiplier(GRID_SIZE, game["mines"], len(game["revealed"]))
                payout = int(game["bet"] * mult)
                profit_if_cashout = payout - game["bet"]

                for child in self.children:
                    if hasattr(child, "custom_id") and child.custom_id == f"mine_{tile_idx}":
                        child.label = "💎"
                        child.style = discord.ButtonStyle.success
                        child.disabled = True

                embed = discord.Embed(title="⛏️ Mines", color=config.COLOR_INFO)
                embed.add_field(name="Tiles Safe", value=str(len(game["revealed"])), inline=True)
                embed.add_field(name="Mines", value=str(game["mines"]), inline=True)
                embed.add_field(name="Current Multiplier", value=f"{mult:.4f}x", inline=True)
                embed.add_field(name="If Cashout Now", value=f"+{profit_if_cashout:,} 🪙", inline=True)
                embed.add_field(name="Bet", value=fmt_balance(game["bet"]), inline=True)
                await interaction.response.edit_message(embed=embed, view=self)

        return callback

    async def on_timeout(self):
        game = ACTIVE_MINES.pop(self.user_id, None)
        if game and game["revealed"]:
            mult = calculate_multiplier(GRID_SIZE, game["mines"], len(game["revealed"]))
            payout = int(game["bet"] * mult)
            profit = payout - game["bet"]
            await db.update_balance(self.user_id, profit, "mines_timeout_cashout")
        elif game:
            await db.update_balance(self.user_id, -game["bet"], "mines_timeout_loss")


class MinesCashoutView(discord.ui.View):
    """Adds a cashout button alongside the mine grid."""

    def __init__(self, user_id: int):
        super().__init__(timeout=300)
        self.user_id = user_id

    @discord.ui.button(
        label="💰 Cash Out",
        style=discord.ButtonStyle.success,
        custom_id="cashout",
        row=4,
    )
    async def cashout(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your game!", ephemeral=True)
            return

        game = ACTIVE_MINES.get(self.user_id)
        if not game:
            await interaction.response.send_message("No active game.", ephemeral=True)
            return
        if not game["revealed"]:
            await interaction.response.send_message("Reveal at least one tile before cashing out.", ephemeral=True)
            return

        mult = calculate_multiplier(GRID_SIZE, game["mines"], len(game["revealed"]))
        payout = int(game["bet"] * mult)
        profit = payout - game["bet"]

        new_bal = await db.update_balance(self.user_id, profit, "mines_cashout")
        del ACTIVE_MINES[self.user_id]

        self.stop()
        for child in self.children:
            child.disabled = True

        embed = discord.Embed(title="💰 Cashed Out!", color=result_color(profit))
        embed.add_field(name="Tiles Revealed", value=str(len(game["revealed"])), inline=True)
        embed.add_field(name="Multiplier", value=f"{mult:.4f}x", inline=True)
        embed.add_field(name="Profit", value=f"+{profit:,} 🪙", inline=True)
        embed.add_field(name="Bet", value=fmt_balance(game["bet"]), inline=True)
        embed.add_field(name="Payout", value=fmt_balance(payout), inline=True)
        embed.add_field(name="New Balance", value=fmt_balance(new_bal), inline=True)
        await interaction.response.edit_message(embed=embed, view=self)


class Mines(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="mines", description="Play Mines — reveal tiles without hitting a bomb!")
    @app_commands.describe(
        bet="Amount to bet",
        mines="Number of mines (1–24)",
    )
    async def mines(self, interaction: discord.Interaction, bet: int, mines: int = 3):
        if not (1 <= mines <= 24):
            await interaction.response.send_message(
                embed=discord.Embed(description="❌ Mines must be between 1 and 24.", color=config.COLOR_ERROR),
                ephemeral=True,
            )
            return

        if interaction.user.id in ACTIVE_MINES:
            await interaction.response.send_message(
                embed=discord.Embed(description="❌ You already have an active Mines game!", color=config.COLOR_ERROR),
                ephemeral=True,
            )
            return

        await db.ensure_user(interaction.user.id, config.STARTING_BALANCE)
        balance = await db.get_balance(interaction.user.id)

        if not await validate_bet(interaction, bet, balance):
            return

        mine_positions = random.sample(range(GRID_SIZE), mines)
        grid = [i in mine_positions for i in range(GRID_SIZE)]

        ACTIVE_MINES[interaction.user.id] = {
            "bet": bet,
            "mines": mines,
            "grid": grid,
            "revealed": [],
        }

        view = discord.ui.View(timeout=300)

        # Add tile buttons (rows 0-3, 5 tiles each)
        for i in range(GRID_SIZE):
            row = i // 5
            btn = discord.ui.Button(
                label="⬛",
                style=discord.ButtonStyle.secondary,
                row=row,
                custom_id=f"mine_{i}",
            )

            async def make_cb(tile_idx=i):
                async def cb(intr: discord.Interaction):
                    if intr.user.id != interaction.user.id:
                        await intr.response.send_message("This isn't your game!", ephemeral=True)
                        return

                    game = ACTIVE_MINES.get(intr.user.id)
                    if not game:
                        await intr.response.send_message("No active game.", ephemeral=True)
                        return
                    if tile_idx in game["revealed"]:
                        await intr.response.send_message("Already revealed.", ephemeral=True)
                        return

                    if game["grid"][tile_idx]:
                        profit = -game["bet"]
                        new_bal = await db.update_balance(intr.user.id, -game["bet"], "mines_loss")
                        del ACTIVE_MINES[intr.user.id]

                        for child in view.children:
                            if hasattr(child, "custom_id"):
                                if child.custom_id and child.custom_id.startswith("mine_"):
                                    idx = int(child.custom_id.split("_")[1])
                                    if idx == tile_idx:
                                        child.label = "💥"
                                        child.style = discord.ButtonStyle.danger
                                    elif game["grid"][idx]:
                                        child.label = "💣"
                                        child.style = discord.ButtonStyle.danger
                                    elif idx in game["revealed"]:
                                        child.label = "💎"
                                        child.style = discord.ButtonStyle.success
                                    else:
                                        child.label = "🟩"
                                child.disabled = True

                        view.stop()
                        embed = discord.Embed(title="💥 BOOM! You hit a mine!", color=config.COLOR_ERROR)
                        embed.add_field(name="Bet Lost", value=fmt_coins(game["bet"]), inline=True)
                        embed.add_field(name="Tiles Safe", value=str(len(game["revealed"])), inline=True)
                        embed.add_field(name="New Balance", value=fmt_balance(new_bal), inline=True)
                        await intr.response.edit_message(embed=embed, view=view)

                    else:
                        game["revealed"].append(tile_idx)
                        mult = calculate_multiplier(GRID_SIZE, game["mines"], len(game["revealed"]))
                        payout = int(game["bet"] * mult)
                        profit_if_cashout = payout - game["bet"]

                        for child in view.children:
                            if hasattr(child, "custom_id") and child.custom_id == f"mine_{tile_idx}":
                                child.label = "💎"
                                child.style = discord.ButtonStyle.success
                                child.disabled = True

                        embed = discord.Embed(title="⛏️ Mines", color=config.COLOR_INFO)
                        embed.add_field(name="Tiles Safe", value=str(len(game["revealed"])), inline=True)
                        embed.add_field(name="Mines on Board", value=str(game["mines"]), inline=True)
                        embed.add_field(name="Current Multiplier", value=f"{mult:.4f}x", inline=True)
                        embed.add_field(name="If Cashout Now", value=f"+{profit_if_cashout:,} 🪙", inline=True)
                        embed.add_field(name="Bet", value=fmt_balance(game["bet"]), inline=True)
                        await intr.response.edit_message(embed=embed, view=view)

                return cb

            btn.callback = await make_cb()
            view.add_item(btn)

        # Cashout button on row 4
        cashout_btn = discord.ui.Button(
            label="💰 Cash Out",
            style=discord.ButtonStyle.success,
            custom_id="cashout",
            row=4,
        )

        async def cashout_cb(intr: discord.Interaction):
            if intr.user.id != interaction.user.id:
                await intr.response.send_message("This isn't your game!", ephemeral=True)
                return

            game = ACTIVE_MINES.get(intr.user.id)
            if not game:
                await intr.response.send_message("No active game.", ephemeral=True)
                return
            if not game["revealed"]:
                await intr.response.send_message("Reveal at least one tile first.", ephemeral=True)
                return

            mult = calculate_multiplier(GRID_SIZE, game["mines"], len(game["revealed"]))
            payout = int(game["bet"] * mult)
            profit = payout - game["bet"]

            new_bal = await db.update_balance(intr.user.id, profit, "mines_cashout")
            del ACTIVE_MINES[intr.user.id]

            view.stop()
            for child in view.children:
                child.disabled = True

            embed = discord.Embed(title="💰 Cashed Out!", color=result_color(profit))
            embed.add_field(name="Tiles Revealed", value=str(len(game["revealed"])), inline=True)
            embed.add_field(name="Multiplier", value=f"{mult:.4f}x", inline=True)
            embed.add_field(name="Profit", value=f"+{profit:,} 🪙", inline=True)
            embed.add_field(name="Bet", value=fmt_balance(game["bet"]), inline=True)
            embed.add_field(name="Payout", value=fmt_balance(payout), inline=True)
            embed.add_field(name="New Balance", value=fmt_balance(new_bal), inline=True)
            await intr.response.edit_message(embed=embed, view=view)

        cashout_btn.callback = cashout_cb
        view.add_item(cashout_btn)

        embed = discord.Embed(title="⛏️ Mines", color=config.COLOR_INFO)
        embed.add_field(name="Bet", value=fmt_balance(bet), inline=True)
        embed.add_field(name="Mines", value=str(mines), inline=True)
        embed.add_field(name="How to Play", value="Click tiles to reveal 💎. Hit a 💣 and lose. Cash out to take profit!", inline=False)
        await interaction.response.send_message(embed=embed, view=view)


async def setup(bot: commands.Bot):
    await bot.add_cog(Mines(bot))
