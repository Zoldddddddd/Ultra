import aiosqlite
import os

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "gambling.db")


async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                balance INTEGER NOT NULL DEFAULT 1000,
                total_wagered INTEGER NOT NULL DEFAULT 0,
                total_won INTEGER NOT NULL DEFAULT 0,
                last_daily TEXT
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                type TEXT NOT NULL,
                amount INTEGER NOT NULL,
                balance_after INTEGER NOT NULL,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.commit()


async def get_user(user_id: int) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM users WHERE user_id = ?", (user_id,)
        ) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row else None


async def ensure_user(user_id: int, starting_balance: int = 1000) -> dict:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO users (user_id, balance) VALUES (?, ?)",
            (user_id, starting_balance),
        )
        await db.commit()
    return await get_user(user_id)


async def get_balance(user_id: int) -> int:
    user = await get_user(user_id)
    return user["balance"] if user else 0


async def update_balance(user_id: int, amount: int, tx_type: str = "game") -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT balance FROM users WHERE user_id = ?", (user_id,)
        ) as cur:
            row = await cur.fetchone()
            current = row[0] if row else 0

        new_balance = current + amount
        if new_balance < 0:
            new_balance = 0

        await db.execute(
            "UPDATE users SET balance = ? WHERE user_id = ?",
            (new_balance, user_id),
        )

        if amount > 0:
            await db.execute(
                "UPDATE users SET total_won = total_won + ? WHERE user_id = ?",
                (amount, user_id),
            )
        else:
            await db.execute(
                "UPDATE users SET total_wagered = total_wagered + ? WHERE user_id = ?",
                (abs(amount), user_id),
            )

        await db.execute(
            "INSERT INTO transactions (user_id, type, amount, balance_after) VALUES (?, ?, ?, ?)",
            (user_id, tx_type, amount, new_balance),
        )
        await db.commit()
        return new_balance


async def set_balance(user_id: int, amount: int, tx_type: str = "set") -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET balance = ? WHERE user_id = ?", (amount, user_id)
        )
        await db.execute(
            "INSERT INTO transactions (user_id, type, amount, balance_after) VALUES (?, ?, ?, ?)",
            (user_id, tx_type, amount, amount),
        )
        await db.commit()
    return amount


async def get_last_daily(user_id: int) -> str | None:
    user = await get_user(user_id)
    return user["last_daily"] if user else None


async def set_last_daily(user_id: int, date_str: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET last_daily = ? WHERE user_id = ?", (date_str, user_id)
        )
        await db.commit()


async def get_leaderboard(limit: int = 10) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM users ORDER BY balance DESC LIMIT ?", (limit,)
        ) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def get_transactions(user_id: int, limit: int = 10) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM transactions WHERE user_id = ? ORDER BY timestamp DESC LIMIT ?",
            (user_id, limit),
        ) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]
