import discord
from config import MIN_BET, MAX_BET, COLOR_ERROR


def fmt_coins(amount: int) -> str:
    return f"**{amount:,}** 🪙"


def fmt_balance(amount: int) -> str:
    return f"{amount:,} 🪙"


async def validate_bet(
    interaction: discord.Interaction,
    bet: int,
    balance: int,
    min_bet: int = MIN_BET,
    max_bet: int = MAX_BET,
) -> bool:
    if bet < min_bet:
        await interaction.response.send_message(
            embed=discord.Embed(
                description=f"❌ Minimum bet is {fmt_coins(min_bet)}.",
                color=COLOR_ERROR,
            ),
            ephemeral=True,
        )
        return False
    if bet > max_bet:
        await interaction.response.send_message(
            embed=discord.Embed(
                description=f"❌ Maximum bet is {fmt_coins(max_bet)}.",
                color=COLOR_ERROR,
            ),
            ephemeral=True,
        )
        return False
    if bet > balance:
        await interaction.response.send_message(
            embed=discord.Embed(
                description=f"❌ You don't have enough coins. Balance: {fmt_coins(balance)}.",
                color=COLOR_ERROR,
            ),
            ephemeral=True,
        )
        return False
    return True


def result_color(profit: int) -> int:
    if profit > 0:
        return 0x2ECC71  # green
    elif profit < 0:
        return 0xE74C3C  # red
    return 0x95A5A6  # gray (push)


def multiplier_to_house_edge(multiplier: float) -> float:
    """Return win probability with 1% house edge for a given multiplier."""
    return 0.99 / multiplier
