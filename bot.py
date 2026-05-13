import asyncio
import discord
from discord.ext import commands
import config
import database.db as db

COGS = [
    "cogs.economy",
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

    async def setup_hook(self):
        await db.init_db()
        for cog in COGS:
            await self.load_extension(cog)
            print(f"  ✓ Loaded {cog}")
        synced = await self.tree.sync()
        print(f"  ✓ Synced {len(synced)} slash commands")

    async def on_ready(self):
        print(f"\n{'='*40}")
        print(f"  Bot: {self.user} (ID: {self.user.id})")
        print(f"  Guilds: {len(self.guilds)}")
        print(f"  Games: Coinflip, Blackjack, Dice, Limbo, Mines, Dragon's Tower, Keno")
        print(f"{'='*40}\n")
        await self.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.playing,
                name="🎰 /coinflip /blackjack /mines",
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


async def main():
    if not config.TOKEN:
        print("ERROR: DISCORD_TOKEN not set in .env file!")
        return

    bot = GamblingBot()
    async with bot:
        await bot.start(config.TOKEN)


if __name__ == "__main__":
    asyncio.run(main())
