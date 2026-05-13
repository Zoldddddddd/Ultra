import random
import discord
from discord import app_commands
from discord.ext import commands
import config
import database.db as db
from utils.helpers import fmt_coins, fmt_balance, validate_bet, result_color

ACTIVE_TOWER: dict[int, dict] = {}

DIFFICULTIES = {
    "easy":   {"tiles": 4, "eggs": 1},   # 3/4 safe per row
    "medium": {"tiles": 3, "eggs": 1},   # 2/3 safe per row
    "hard":   {"tiles": 2, "eggs": 1},   # 1/2 safe per row
    "expert": {"tiles": 2, "eggs": 2},   # all tiles are eggs (impossible)
}
TOWER_ROWS = 9  # 9 floors


def build_row(tiles: int, eggs: int) -> list[bool]:
    """True = egg (lose), False = safe."""
    row = [True] * eggs + [False] * (tiles - eggs)
    random.shuffle(row)
    return row


def calculate_tower_multiplier(difficulty: str, floor: int) -> float:
    d = DIFFICULTIES[difficulty]
    safe_prob = (d["tiles"] - d["eggs"]) / d["tiles"]
    mult = (1 / (safe_prob ** floor)) * 0.99
    return round(mult, 3)


class DragonsTower(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="dragonstower", description="Climb Dragon's Tower — pick safe tiles each floor!")
    @app_commands.describe(
        bet="Amount to bet",
        difficulty="Game difficulty (easy/medium/hard)",
    )
    @app_commands.choices(difficulty=[
        app_commands.Choice(name="Easy (3/4 safe)", value="easy"),
        app_commands.Choice(name="Medium (2/3 safe)", value="medium"),
        app_commands.Choice(name="Hard (1/2 safe)", value="hard"),
    ])
    async def dragonstower(
        self,
        interaction: discord.Interaction,
        bet: int,
        difficulty: app_commands.Choice[str] = None,
    ):
        if interaction.user.id in ACTIVE_TOWER:
            await interaction.response.send_message(
                embed=discord.Embed(description="❌ You already have an active Dragon's Tower game!", color=config.COLOR_ERROR),
                ephemeral=True,
            )
            return

        diff_value = difficulty.value if difficulty else "medium"

        await db.ensure_user(interaction.user.id, config.STARTING_BALANCE)
        balance = await db.get_balance(interaction.user.id)

        if not await validate_bet(interaction, bet, balance):
            return

        d = DIFFICULTIES[diff_value]
        tower = [build_row(d["tiles"], d["eggs"]) for _ in range(TOWER_ROWS)]

        ACTIVE_TOWER[interaction.user.id] = {
            "bet": bet,
            "difficulty": diff_value,
            "tower": tower,
            "floor": 0,
            "tiles": d["tiles"],
        }

        await self._send_floor(interaction, interaction.user.id, is_start=True)

    async def _send_floor(
        self,
        interaction: discord.Interaction,
        user_id: int,
        is_start: bool = False,
        edit: bool = False,
    ):
        game = ACTIVE_TOWER.get(user_id)
        if not game:
            return

        floor = game["floor"]
        tiles = game["tiles"]
        mult = calculate_tower_multiplier(game["difficulty"], floor + 1)
        payout = int(game["bet"] * mult)
        profit = payout - game["bet"]

        view = discord.ui.View(timeout=180)

        for t in range(tiles):
            btn = discord.ui.Button(
                label=f"Tile {t+1}",
                style=discord.ButtonStyle.primary,
                row=0,
                custom_id=f"tower_{t}",
            )

            async def make_cb(tile_idx=t):
                async def cb(intr: discord.Interaction):
                    if intr.user.id != user_id:
                        await intr.response.send_message("This isn't your game!", ephemeral=True)
                        return

                    g = ACTIVE_TOWER.get(intr.user.id)
                    if not g:
                        await intr.response.send_message("No active game.", ephemeral=True)
                        return

                    hit_egg = g["tower"][g["floor"]][tile_idx]

                    if hit_egg:
                        # Reveal the row
                        reveal = ["🐉" if x else "💎" for x in g["tower"][g["floor"]]]
                        reveal[tile_idx] = "💥"

                        new_bal = await db.update_balance(intr.user.id, -g["bet"], "tower_loss")
                        del ACTIVE_TOWER[intr.user.id]

                        view.stop()
                        for child in view.children:
                            child.disabled = True

                        embed = discord.Embed(title="🐉 A Dragon! You Fell!", color=config.COLOR_ERROR)
                        embed.add_field(name="Floor Reached", value=str(g["floor"] + 1), inline=True)
                        embed.add_field(name="Row", value="  ".join(reveal), inline=True)
                        embed.add_field(name="Bet Lost", value=fmt_coins(g["bet"]), inline=True)
                        embed.add_field(name="New Balance", value=fmt_balance(new_bal), inline=True)
                        await intr.response.edit_message(embed=embed, view=view)

                    else:
                        g["floor"] += 1

                        if g["floor"] >= TOWER_ROWS:
                            # Completed all floors!
                            final_mult = calculate_tower_multiplier(g["difficulty"], TOWER_ROWS)
                            payout = int(g["bet"] * final_mult)
                            profit = payout - g["bet"]
                            new_bal = await db.update_balance(intr.user.id, profit, "tower_win_complete")
                            del ACTIVE_TOWER[intr.user.id]

                            view.stop()
                            for child in view.children:
                                child.disabled = True

                            embed = discord.Embed(title="🏆 Tower Conquered!", color=config.COLOR_SUCCESS)
                            embed.add_field(name="Multiplier", value=f"{final_mult:.3f}x", inline=True)
                            embed.add_field(name="Profit", value=f"+{profit:,} 🪙", inline=True)
                            embed.add_field(name="New Balance", value=fmt_balance(new_bal), inline=True)
                            await intr.response.edit_message(embed=embed, view=view)
                            return

                        new_mult = calculate_tower_multiplier(g["difficulty"], g["floor"] + 1)
                        new_payout = int(g["bet"] * calculate_tower_multiplier(g["difficulty"], g["floor"]))
                        current_profit = new_payout - g["bet"]

                        # Build new view for next floor
                        new_view = discord.ui.View(timeout=180)

                        for t2 in range(g["tiles"]):
                            b = discord.ui.Button(
                                label=f"Tile {t2+1}",
                                style=discord.ButtonStyle.primary,
                                row=0,
                                custom_id=f"tower_{t2}",
                            )
                            b.callback = await make_tile_cb(intr.user.id, t2, new_view)
                            new_view.add_item(b)

                        co = discord.ui.Button(
                            label="💰 Cash Out",
                            style=discord.ButtonStyle.success,
                            row=1,
                        )
                        co.callback = await make_cashout_cb(intr.user.id, new_view)
                        new_view.add_item(co)

                        embed = discord.Embed(title="🗼 Dragon's Tower", color=config.COLOR_INFO)
                        embed.add_field(name="Floor", value=f"{g['floor']+1} / {TOWER_ROWS}", inline=True)
                        embed.add_field(name="Difficulty", value=g["difficulty"].capitalize(), inline=True)
                        embed.add_field(name="If Cashout Now", value=f"+{current_profit:,} 🪙", inline=True)
                        embed.add_field(name="Next Multiplier", value=f"{new_mult:.3f}x", inline=True)
                        embed.add_field(name="Bet", value=fmt_balance(g["bet"]), inline=True)
                        await intr.response.edit_message(embed=embed, view=new_view)

                return cb
            btn.callback = await make_cb()
            view.add_item(btn)

        cashout = discord.ui.Button(
            label="💰 Cash Out",
            style=discord.ButtonStyle.success,
            row=1,
            disabled=(floor == 0),
        )
        cashout.callback = await make_cashout_cb(user_id, view)
        view.add_item(cashout)

        embed = discord.Embed(title="🗼 Dragon's Tower", color=config.COLOR_INFO)
        embed.add_field(name="Floor", value=f"{floor+1} / {TOWER_ROWS}", inline=True)
        embed.add_field(name="Difficulty", value=game["difficulty"].capitalize(), inline=True)
        embed.add_field(name="Next Multiplier", value=f"{mult:.3f}x", inline=True)
        embed.add_field(name="Bet", value=fmt_balance(game["bet"]), inline=True)
        if floor > 0:
            current = calculate_tower_multiplier(game["difficulty"], floor)
            cur_payout = int(game["bet"] * current)
            embed.add_field(name="Cashout Value", value=fmt_balance(cur_payout), inline=True)

        if is_start:
            await interaction.response.send_message(embed=embed, view=view)
        else:
            await interaction.edit_original_response(embed=embed, view=view)


async def make_tile_cb(user_id: int, tile_idx: int, view: discord.ui.View):
    async def cb(intr: discord.Interaction):
        if intr.user.id != user_id:
            await intr.response.send_message("This isn't your game!", ephemeral=True)
            return

        g = ACTIVE_TOWER.get(intr.user.id)
        if not g:
            await intr.response.send_message("No active game.", ephemeral=True)
            return

        hit_egg = g["tower"][g["floor"]][tile_idx]

        if hit_egg:
            reveal = ["🐉" if x else "💎" for x in g["tower"][g["floor"]]]
            reveal[tile_idx] = "💥"
            new_bal = await db.update_balance(intr.user.id, -g["bet"], "tower_loss")
            del ACTIVE_TOWER[intr.user.id]

            view.stop()
            for child in view.children:
                child.disabled = True

            embed = discord.Embed(title="🐉 A Dragon! You Fell!", color=config.COLOR_ERROR)
            embed.add_field(name="Floor Reached", value=str(g["floor"] + 1), inline=True)
            embed.add_field(name="Row", value="  ".join(reveal), inline=True)
            embed.add_field(name="Bet Lost", value=fmt_coins(g["bet"]), inline=True)
            embed.add_field(name="New Balance", value=fmt_balance(new_bal), inline=True)
            await intr.response.edit_message(embed=embed, view=view)
        else:
            g["floor"] += 1

            if g["floor"] >= TOWER_ROWS:
                final_mult = calculate_tower_multiplier(g["difficulty"], TOWER_ROWS)
                payout = int(g["bet"] * final_mult)
                profit = payout - g["bet"]
                new_bal = await db.update_balance(intr.user.id, profit, "tower_win_complete")
                del ACTIVE_TOWER[intr.user.id]

                view.stop()
                for child in view.children:
                    child.disabled = True

                embed = discord.Embed(title="🏆 Tower Conquered!", color=config.COLOR_SUCCESS)
                embed.add_field(name="Multiplier", value=f"{final_mult:.3f}x", inline=True)
                embed.add_field(name="Profit", value=f"+{profit:,} 🪙", inline=True)
                embed.add_field(name="New Balance", value=fmt_balance(new_bal), inline=True)
                await intr.response.edit_message(embed=embed, view=view)
                return

            current_mult = calculate_tower_multiplier(g["difficulty"], g["floor"])
            cur_payout = int(g["bet"] * current_mult)
            cur_profit = cur_payout - g["bet"]
            next_mult = calculate_tower_multiplier(g["difficulty"], g["floor"] + 1)

            new_view = discord.ui.View(timeout=180)
            for t2 in range(g["tiles"]):
                b = discord.ui.Button(label=f"Tile {t2+1}", style=discord.ButtonStyle.primary, row=0)
                b.callback = await make_tile_cb(intr.user.id, t2, new_view)
                new_view.add_item(b)
            co = discord.ui.Button(label="💰 Cash Out", style=discord.ButtonStyle.success, row=1)
            co.callback = await make_cashout_cb(intr.user.id, new_view)
            new_view.add_item(co)

            embed = discord.Embed(title="🗼 Dragon's Tower", color=config.COLOR_INFO)
            embed.add_field(name="Floor", value=f"{g['floor']+1} / {TOWER_ROWS}", inline=True)
            embed.add_field(name="Difficulty", value=g["difficulty"].capitalize(), inline=True)
            embed.add_field(name="Cashout Now", value=f"+{cur_profit:,} 🪙 ({current_mult:.3f}x)", inline=True)
            embed.add_field(name="Next Multiplier", value=f"{next_mult:.3f}x", inline=True)
            embed.add_field(name="Bet", value=fmt_balance(g["bet"]), inline=True)
            await intr.response.edit_message(embed=embed, view=new_view)

    return cb


async def make_cashout_cb(user_id: int, view: discord.ui.View):
    async def cb(intr: discord.Interaction):
        if intr.user.id != user_id:
            await intr.response.send_message("This isn't your game!", ephemeral=True)
            return

        g = ACTIVE_TOWER.get(intr.user.id)
        if not g:
            await intr.response.send_message("No active game.", ephemeral=True)
            return
        if g["floor"] == 0:
            await intr.response.send_message("Complete at least one floor before cashing out!", ephemeral=True)
            return

        mult = calculate_tower_multiplier(g["difficulty"], g["floor"])
        payout = int(g["bet"] * mult)
        profit = payout - g["bet"]

        new_bal = await db.update_balance(intr.user.id, profit, "tower_cashout")
        del ACTIVE_TOWER[intr.user.id]

        view.stop()
        for child in view.children:
            child.disabled = True

        embed = discord.Embed(title="💰 Cashed Out!", color=result_color(profit))
        embed.add_field(name="Floors Climbed", value=str(g["floor"]), inline=True)
        embed.add_field(name="Multiplier", value=f"{mult:.3f}x", inline=True)
        embed.add_field(name="Profit", value=f"+{profit:,} 🪙", inline=True)
        embed.add_field(name="Payout", value=fmt_balance(payout), inline=True)
        embed.add_field(name="New Balance", value=fmt_balance(new_bal), inline=True)
        await intr.response.edit_message(embed=embed, view=view)

    return cb


async def setup(bot: commands.Bot):
    await bot.add_cog(DragonsTower(bot))
