import asyncio
import logging

import discord
from discord.ext import commands

import config
import database.db as db
from utils.deposit_monitor import DepositMonitor

logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")
log = logging.getLogger("bot")

COGS = [
    "cogs.economy",
    "cogs.crypto",
    "cogs.coinflip",
    "cogs.dice",
    "cogs.limbo",
    "cogs.blackjack",
    "cogs.mines",
    "cogs.dragons_tower",
    "cogs.keno",
]


class GamblingBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(command_prefix=config.PREFIX, intents=intents)
        self.deposit_monitor: DepositMonitor | None = None

    async def setup_hook(self):
        await db.init_db()
        for cog in COGS:
            await self.load_extension(cog)
            print(f"  ✓ Loaded {cog}")
        synced = await self.tree.sync()
        print(f"  ✓ Synced {len(synced)} slash commands")

        self.deposit_monitor = DepositMonitor(self)
        self.deposit_monitor.start()

    async def on_ready(self):
        print(f"\n{'='*50}")
        print(f"  Bot : {self.user} (ID: {self.user.id})")
        print(f"  Servers : {len(self.guilds)}")
        print(f"  Games   : Coinflip · Blackjack · Dice · Limbo · Mines · Dragon's Tower · Keno")
        print(f"  Crypto  : ETH auto-deposit · auto-withdraw  ({config.ETH_NETWORK})")
        print(f"{'='*50}\n")
        await self.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.playing,
                name="🎰 /coinflip /blackjack /mines /deposit",
            )
        )

    async def on_app_command_error(
        self,
        interaction: discord.Interaction,
        error: discord.app_commands.AppCommandError,
    ):
        msg = str(error)
        if isinstance(error, discord.app_commands.CommandOnCooldown):
            msg = f"⏰ Slow down! Try again in {error.retry_after:.1f}s."
        elif isinstance(error, discord.app_commands.MissingPermissions):
            msg = "❌ You don't have permission to use this command."

        try:
            await interaction.response.send_message(
                embed=discord.Embed(description=msg, color=config.COLOR_ERROR),
                ephemeral=True,
            )
        except discord.InteractionResponded:
            await interaction.followup.send(
                embed=discord.Embed(description=msg, color=config.COLOR_ERROR),
                ephemeral=True,
            )

    async def close(self):
        if self.deposit_monitor:
            self.deposit_monitor.stop()
        await super().close()


async def main():
    if not config.TOKEN:
        print("ERROR: DISCORD_TOKEN not set in .env")
        return

    bot = GamblingBot()
    async with bot:
        await bot.start(config.TOKEN)


if __name__ == "__main__":
    asyncio.run(main())
