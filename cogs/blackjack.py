import random
import discord
from discord import app_commands
from discord.ext import commands
import config
import database.db as db
from utils.helpers import fmt_coins, fmt_balance, validate_bet, result_color

SUITS = ["♠️", "♥️", "♦️", "♣️"]
RANKS = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]

ACTIVE_GAMES: dict[int, dict] = {}


def make_deck() -> list[tuple[str, str]]:
    deck = [(r, s) for r in RANKS for s in SUITS]
    random.shuffle(deck)
    return deck


def card_value(rank: str) -> int:
    if rank in ("J", "Q", "K"):
        return 10
    if rank == "A":
        return 11
    return int(rank)


def hand_value(hand: list[tuple[str, str]]) -> int:
    total = sum(card_value(r) for r, _ in hand)
    aces = sum(1 for r, _ in hand if r == "A")
    while total > 21 and aces:
        total -= 10
        aces -= 1
    return total


def fmt_hand(hand: list[tuple[str, str]], hide_second: bool = False) -> str:
    if hide_second and len(hand) >= 2:
        return f"{hand[0][0]}{hand[0][1]}  🂠"
    return "  ".join(f"{r}{s}" for r, s in hand)


def build_embed(game: dict, title: str, color: int, show_dealer: bool = True) -> discord.Embed:
    dealer_hand = game["dealer"]
    player_hand = game["player"]

    if not show_dealer:
        dealer_display = fmt_hand(dealer_hand, hide_second=True)
        dealer_val = f"{hand_value([dealer_hand[0]])}+?"
    else:
        dealer_display = fmt_hand(dealer_hand)
        dealer_val = str(hand_value(dealer_hand))

    embed = discord.Embed(title=title, color=color)
    embed.add_field(name=f"Dealer ({dealer_val})", value=dealer_display, inline=False)
    embed.add_field(name=f"You ({hand_value(player_hand)})", value=fmt_hand(player_hand), inline=False)
    embed.add_field(name="Bet", value=fmt_balance(game["bet"]), inline=True)
    return embed


class BlackjackView(discord.ui.View):
    def __init__(self, user_id: int):
        super().__init__(timeout=120)
        self.user_id = user_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your game!", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Hit", style=discord.ButtonStyle.primary, emoji="🃏")
    async def hit(self, interaction: discord.Interaction, button: discord.ui.Button):
        game = ACTIVE_GAMES.get(self.user_id)
        if not game:
            await interaction.response.send_message("No active game.", ephemeral=True)
            return

        game["player"].append(game["deck"].pop())
        pv = hand_value(game["player"])

        if pv > 21:
            # Bust
            new_bal = await db.update_balance(self.user_id, -game["bet"], "blackjack_loss")
            del ACTIVE_GAMES[self.user_id]
            embed = build_embed(game, "💥 Bust! You Lost!", config.COLOR_ERROR, show_dealer=True)
            embed.add_field(name="New Balance", value=fmt_balance(new_bal), inline=True)
            self.stop()
            for child in self.children:
                child.disabled = True
            await interaction.response.edit_message(embed=embed, view=self)
        elif pv == 21:
            await self._stand(interaction, game)
        else:
            embed = build_embed(game, "🃏 Blackjack", config.COLOR_INFO, show_dealer=False)
            await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="Stand", style=discord.ButtonStyle.secondary, emoji="✋")
    async def stand(self, interaction: discord.Interaction, button: discord.ui.Button):
        game = ACTIVE_GAMES.get(self.user_id)
        if not game:
            await interaction.response.send_message("No active game.", ephemeral=True)
            return
        await self._stand(interaction, game)

    @discord.ui.button(label="Double Down", style=discord.ButtonStyle.success, emoji="⬆️")
    async def double_down(self, interaction: discord.Interaction, button: discord.ui.Button):
        game = ACTIVE_GAMES.get(self.user_id)
        if not game:
            await interaction.response.send_message("No active game.", ephemeral=True)
            return

        if len(game["player"]) != 2:
            await interaction.response.send_message("Can only double on first two cards.", ephemeral=True)
            return

        balance = await db.get_balance(self.user_id)
        if balance < game["bet"]:
            await interaction.response.send_message("Not enough balance to double down.", ephemeral=True)
            return

        game["bet"] *= 2
        game["player"].append(game["deck"].pop())
        await self._stand(interaction, game)

    async def _stand(self, interaction: discord.Interaction, game: dict):
        # Dealer draws until 17+
        while hand_value(game["dealer"]) < 17:
            game["dealer"].append(game["deck"].pop())

        pv = hand_value(game["player"])
        dv = hand_value(game["dealer"])

        if dv > 21 or pv > dv:
            profit = game["bet"]
            result_title = "🎉 You Win!"
            color = config.COLOR_SUCCESS
            tx = "blackjack_win"
        elif pv == dv:
            profit = 0
            result_title = "🤝 Push — Tie!"
            color = 0x95A5A6
            tx = "blackjack_push"
        else:
            profit = -game["bet"]
            result_title = "❌ Dealer Wins!"
            color = config.COLOR_ERROR
            tx = "blackjack_loss"

        new_bal = await db.update_balance(self.user_id, profit, tx)
        del ACTIVE_GAMES[self.user_id]

        embed = build_embed(game, result_title, color, show_dealer=True)
        embed.add_field(name="Profit/Loss", value=f"{'+'if profit>0 else ''}{profit:,} 🪙", inline=True)
        embed.add_field(name="New Balance", value=fmt_balance(new_bal), inline=True)

        self.stop()
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(embed=embed, view=self)

    async def on_timeout(self):
        game = ACTIVE_GAMES.pop(self.user_id, None)
        if game:
            await db.update_balance(self.user_id, -game["bet"], "blackjack_timeout")


class Blackjack(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="blackjack", description="Play a game of Blackjack.")
    @app_commands.describe(bet="Amount to bet")
    async def blackjack(self, interaction: discord.Interaction, bet: int):
        if interaction.user.id in ACTIVE_GAMES:
            await interaction.response.send_message(
                embed=discord.Embed(description="❌ You already have an active Blackjack game!", color=config.COLOR_ERROR),
                ephemeral=True,
            )
            return

        await db.ensure_user(interaction.user.id, config.STARTING_BALANCE)
        balance = await db.get_balance(interaction.user.id)

        if not await validate_bet(interaction, bet, balance):
            return

        deck = make_deck()
        player = [deck.pop(), deck.pop()]
        dealer = [deck.pop(), deck.pop()]

        game = {"bet": bet, "deck": deck, "player": player, "dealer": dealer}
        ACTIVE_GAMES[interaction.user.id] = game

        pv = hand_value(player)

        # Natural blackjack
        if pv == 21:
            profit = int(bet * 1.5)
            new_bal = await db.update_balance(interaction.user.id, profit, "blackjack_natural")
            del ACTIVE_GAMES[interaction.user.id]

            embed = build_embed(game, "🃏 Blackjack! Natural 21!", config.COLOR_SUCCESS, show_dealer=True)
            embed.add_field(name="Payout", value="3:2", inline=True)
            embed.add_field(name="Profit", value=f"+{profit:,} 🪙", inline=True)
            embed.add_field(name="New Balance", value=fmt_balance(new_bal), inline=True)
            await interaction.response.send_message(embed=embed)
            return

        view = BlackjackView(interaction.user.id)
        embed = build_embed(game, "🃏 Blackjack", config.COLOR_INFO, show_dealer=False)
        await interaction.response.send_message(embed=embed, view=view)


async def setup(bot: commands.Bot):
    await bot.add_cog(Blackjack(bot))
