from motor.motor_asyncio import AsyncIOMotorClient
from datetime import datetime
from bson import ObjectId
import config

_client: AsyncIOMotorClient | None = None
_db = None


def get_db():
    return _db


async def init_db():
    global _client, _db
    _client = AsyncIOMotorClient(config.MONGO_URI)
    _db = _client[config.MONGO_DB]

    await _db.users.create_index("user_id", unique=True)
    await _db.users.create_index("deposit_address")
    await _db.transactions.create_index([("user_id", 1), ("timestamp", -1)])
    await _db.deposits.create_index("tx_hash", unique=True, sparse=True)
    await _db.deposits.create_index("address")
    await _db.deposits.create_index("user_id")
    await _db.withdrawals.create_index([("user_id", 1), ("requested_at", -1)])

    print("  ✓ Connected to MongoDB")


# ── User helpers ──────────────────────────────────────────────────────────────

async def get_user(user_id: int) -> dict | None:
    return await _db.users.find_one({"user_id": user_id}, {"_id": 0})


async def ensure_user(user_id: int, starting_balance: int = 1000) -> dict:
    user = await get_user(user_id)
    if user:
        return user

    from utils.crypto_utils import generate_deposit_address
    index = await _db.users.count_documents({})
    deposit_address, deposit_index = generate_deposit_address(index)

    doc = {
        "user_id": user_id,
        "balance": starting_balance,
        "total_wagered": 0,
        "total_won": 0,
        "last_daily": None,
        "deposit_address": deposit_address,
        "deposit_index": deposit_index,
        "withdrawal_address": None,
    }
    await _db.users.insert_one(doc)
    return await get_user(user_id)


async def get_balance(user_id: int) -> int:
    user = await get_user(user_id)
    return user["balance"] if user else 0


async def update_balance(
    user_id: int,
    amount: int,
    tx_type: str = "game",
    tx_hash: str | None = None,
) -> int:
    user = await get_user(user_id)
    current = user["balance"] if user else 0
    new_balance = max(0, current + amount)

    inc = {}
    if amount > 0:
        inc["total_won"] = amount
    elif amount < 0:
        inc["total_wagered"] = abs(amount)

    update_op: dict = {"$set": {"balance": new_balance}}
    if inc:
        update_op["$inc"] = inc

    await _db.users.update_one({"user_id": user_id}, update_op)

    tx: dict = {
        "user_id": user_id,
        "type": tx_type,
        "amount": amount,
        "balance_after": new_balance,
        "timestamp": datetime.utcnow(),
    }
    if tx_hash:
        tx["tx_hash"] = tx_hash
    await _db.transactions.insert_one(tx)

    return new_balance


async def set_balance(user_id: int, amount: int, tx_type: str = "set") -> int:
    await _db.users.update_one({"user_id": user_id}, {"$set": {"balance": amount}})
    await _db.transactions.insert_one({
        "user_id": user_id,
        "type": tx_type,
        "amount": amount,
        "balance_after": amount,
        "timestamp": datetime.utcnow(),
    })
    return amount


async def get_last_daily(user_id: int) -> str | None:
    user = await get_user(user_id)
    return user["last_daily"] if user else None


async def set_last_daily(user_id: int, date_str: str):
    await _db.users.update_one({"user_id": user_id}, {"$set": {"last_daily": date_str}})


async def get_leaderboard(limit: int = 10) -> list[dict]:
    cursor = _db.users.find({}, {"_id": 0}).sort("balance", -1).limit(limit)
    return await cursor.to_list(limit)


async def get_transactions(user_id: int, limit: int = 10) -> list[dict]:
    cursor = _db.transactions.find(
        {"user_id": user_id}, {"_id": 0}
    ).sort("timestamp", -1).limit(limit)
    return await cursor.to_list(limit)


# ── Crypto helpers ────────────────────────────────────────────────────────────

async def get_user_by_address(address: str) -> dict | None:
    return await _db.users.find_one(
        {"deposit_address": address.lower()}, {"_id": 0}
    )


async def set_withdrawal_address(user_id: int, address: str):
    await _db.users.update_one(
        {"user_id": user_id},
        {"$set": {"withdrawal_address": address.lower()}},
    )


async def get_all_deposit_addresses() -> list[dict]:
    cursor = _db.users.find(
        {"deposit_address": {"$exists": True, "$ne": None}},
        {"user_id": 1, "deposit_address": 1, "_id": 0},
    )
    return await cursor.to_list(None)


# ── Deposits ──────────────────────────────────────────────────────────────────

async def create_deposit(
    user_id: int,
    address: str,
    tx_hash: str,
    amount_wei: int,
    amount_coins: int,
) -> bool:
    """Insert a new deposit record. Returns False if tx_hash already exists."""
    try:
        await _db.deposits.insert_one({
            "user_id": user_id,
            "address": address.lower(),
            "tx_hash": tx_hash,
            "amount_wei": amount_wei,
            "amount_coins": amount_coins,
            "status": "pending",
            "timestamp": datetime.utcnow(),
            "credited_at": None,
        })
        return True
    except Exception:
        return False


async def confirm_deposit(tx_hash: str) -> dict | None:
    return await _db.deposits.find_one_and_update(
        {"tx_hash": tx_hash, "status": "pending"},
        {"$set": {"status": "confirmed", "credited_at": datetime.utcnow()}},
        return_document=True,
    )


async def get_pending_deposits() -> list[dict]:
    cursor = _db.deposits.find({"status": "pending"}, {"_id": 0})
    return await cursor.to_list(None)


async def get_deposit_history(user_id: int, limit: int = 10) -> list[dict]:
    cursor = _db.deposits.find(
        {"user_id": user_id}, {"_id": 0}
    ).sort("timestamp", -1).limit(limit)
    return await cursor.to_list(limit)


# ── Withdrawals ───────────────────────────────────────────────────────────────

async def create_withdrawal(
    user_id: int,
    to_address: str,
    amount_coins: int,
    amount_wei: int,
) -> str:
    result = await _db.withdrawals.insert_one({
        "user_id": user_id,
        "to_address": to_address.lower(),
        "amount_coins": amount_coins,
        "amount_wei": amount_wei,
        "tx_hash": None,
        "status": "pending",
        "requested_at": datetime.utcnow(),
        "completed_at": None,
        "error": None,
    })
    return str(result.inserted_id)


async def update_withdrawal(
    withdrawal_id: str,
    tx_hash: str | None = None,
    status: str | None = None,
    error: str | None = None,
):
    update: dict = {}
    if tx_hash is not None:
        update["tx_hash"] = tx_hash
    if status is not None:
        update["status"] = status
        if status in ("completed", "failed"):
            update["completed_at"] = datetime.utcnow()
    if error is not None:
        update["error"] = error
    if update:
        await _db.withdrawals.update_one(
            {"_id": ObjectId(withdrawal_id)}, {"$set": update}
        )


async def get_withdrawal_history(user_id: int, limit: int = 10) -> list[dict]:
    cursor = _db.withdrawals.find(
        {"user_id": user_id}, {"_id": 0}
    ).sort("requested_at", -1).limit(limit)
    return await cursor.to_list(limit)
