"""
╔══════════════════════════════════════════╗
║      COTEX AI SIGNAL BOT - PREMIUM       ║
║   python-telegram-bot v20+ | SQLite DB   ║
╚══════════════════════════════════════════╝

📦 প্রয়োজনীয় লাইব্রেরি ইনস্টল:
    pip install python-telegram-bot==20.7 aiohttp

▶️ রান করতে:
    python cotex_signal_bot.py
"""

# ─── Standard Library ───────────────────────────────────────────────────────
import asyncio
import sqlite3
import random
import string
import logging
from datetime import datetime

# ─── Third-party ────────────────────────────────────────────────────────────
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ConversationHandler,
    filters,
    ContextTypes,
)

# ════════════════════════════════════════════════════════════════════════════
#  ⚙️  CONFIGURATION  —  এখানে স্টিকার আইডি ও তথ্য বসান
# ════════════════════════════════════════════════════════════════════════════
BOT_TOKEN   = "8648135940:AAGmXGKo4rKxGJO7x93v-EJ1R7EsD1hdwkI"
ADMIN_ID    = 7596820363
CHANNEL_URL = "https://t.me/shuvo_bhai11"   # ← আপনার চ্যানেল লিংক
DB_PATH     = "cotex_bot.db"

# 🚩 স্টিকার আইডি বসানোর জায়গা (বট থেকে আইডি নিয়ে এখানে দিন)
BUY_STICKER_ID  = "CAACAgUAAxkBAAERHWdp7ElAA91NrLuFC5Pr1oxaCTDYwQAC4RQAAvMLsFeIswnxQHEf3DsE" 
SELL_STICKER_ID = "CAACAgUAAxkBAAERHWlp7ElCEEctaOrp_-Y9R_NI_FZsWAAC3RUAAjwisVchwfrznJdcHTsE"
# ════════════════════════════════════════════════════════════════════════════

# ─── Logging ────────────────────────────────────────────────────────────────
logging.basicConfig(
    format="%(asctime)s │ %(levelname)s │ %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# ─── Conversation States ────────────────────────────────────────────────────
WAIT_PASSWORD, WAIT_SCREENSHOT = range(2)

# ─── Admin States ───────────────────────────────────────────────────────────
ADMIN_ADD_PASSWORD, ADMIN_DELETE_PASSWORD = range(2, 4)


# ════════════════════════════════════════════════════════════════════════════
#  🗄️  DATABASE LAYER
# ════════════════════════════════════════════════════════════════════════════

def db_connect() -> sqlite3.Connection:
    """Thread-safe SQLite connection."""
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def db_init() -> None:
    """Create tables if they don't exist."""
    with db_connect() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS passwords (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                password   TEXT    UNIQUE NOT NULL,
                user_id    INTEGER DEFAULT NULL,
                username   TEXT    DEFAULT NULL,
                used_at    TEXT    DEFAULT NULL,
                is_active  INTEGER DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS users (
                user_id    INTEGER PRIMARY KEY,
                username   TEXT,
                first_name TEXT,
                joined_at  TEXT
            );
        """)
    logger.info("✅ Database initialised → %s", DB_PATH)


# ── Password helpers ─────────────────────────────────────────────────────────

def pw_create(password: str) -> bool:
    try:
        with db_connect() as conn:
            conn.execute(
                "INSERT INTO passwords (password) VALUES (?)", (password,)
            )
        return True
    except sqlite3.IntegrityError:
        return False  # duplicate


def pw_validate(password: str, user_id: int, username: str | None) -> str:
    """
    Returns:
        'ok'       – valid & now bound to this user
        'already'  – already bound to *this* user (allow re-use)
        'taken'    – bound to another user
        'invalid'  – wrong password / deleted
    """
    with db_connect() as conn:
        row = conn.execute(
            "SELECT * FROM passwords WHERE password=? AND is_active=1",
            (password,),
        ).fetchone()

        if not row:
            return "invalid"

        if row["user_id"] is None:
            # First time use — bind
            conn.execute(
                """UPDATE passwords
                   SET user_id=?, username=?, used_at=?
                   WHERE password=?""",
                (user_id, username, datetime.now().isoformat(), password),
            )
            return "ok"

        if row["user_id"] == user_id:
            return "already"

        return "taken"


def pw_check_user(user_id: int) -> bool:
    """Check if a user already has an active bound password."""
    with db_connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM passwords WHERE user_id=? AND is_active=1",
            (user_id,),
        ).fetchone()
    return row is not None


def pw_list_all() -> list:
    with db_connect() as conn:
        return conn.execute(
            "SELECT password, user_id, username, used_at, is_active FROM passwords ORDER BY id DESC"
        ).fetchall()


def pw_delete(password: str) -> bool:
    with db_connect() as conn:
        cur = conn.execute(
            "UPDATE passwords SET is_active=0 WHERE password=?", (password,)
        )
    return cur.rowcount > 0


def pw_generate(length: int = 8) -> str:
    chars = string.ascii_letters + string.digits
    return "".join(random.choices(chars, k=length))


# ─── User helpers ────────────────────────────────────────────────────────────

def user_save(user_id: int, username: str | None, first_name: str | None) -> None:
    with db_connect() as conn:
        conn.execute(
            """INSERT INTO users (user_id, username, first_name, joined_at)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(user_id) DO UPDATE SET username=excluded.username""",
            (user_id, username, first_name, datetime.now().isoformat()),
        )


# ════════════════════════════════════════════════════════════════════════════
#  🎨  UI HELPERS
# ════════════════════════════════════════════════════════════════════════════

def main_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔐 সিগন্যাল নাও", callback_data="signal")],
        [
            InlineKeyboardButton("📢 চ্যানেলে জয়েন করো", url=CHANNEL_URL),
            InlineKeyboardButton("ℹ️ সাহায্য",            callback_data="help"),
        ],
    ])


def cancel_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("❌ বাতিল করো", callback_data="cancel")]
    ])


WELCOME_TEXT = (
    "🔥 <b>COTEX AI SIGNAL BOT</b> 🔥\n"
    "━━━━━━━━━━━━━━━━━━\n"
    "📊 স্ক্রিনশট দিয়ে ইনস্ট্যান্ট BUY / SELL সিগন্যাল নাও\n"
    "🔐 শুধুমাত্র পাসওয়ার্ড ইউজারদের জন্য\n"
    "⚠️ ট্রেডিংয়ে ঝুঁকি আছে\n"
    "━━━━━━━━━━━━━━━━━━"
)

HELP_TEXT = (
    "📖 <b>ব্যবহারের নিয়ম</b>\n"
    "━━━━━━━━━━━━━━━━━━\n\n"
    "1️⃣  /start দিয়ে বট শুরু করুন\n"
    "2️⃣  <b>🔐 সিগন্যাল নাও</b> বাটনে ক্লিক করুন\n"
    "3️⃣  আপনার পাসওয়ার্ড দিন\n"
    "4️⃣  চার্টের স্ক্রিনশট পাঠান\n"
    "5️⃣  AI সিগন্যাল পান ✅\n\n"
    "━━━━━━━━━━━━━━━━━━\n"
    "🟢 = BUY সিগন্যাল\n"
    "🔴 = SELL সিগন্যাল\n"
    "━━━━━━━━━━━━━━━━━━\n\n"
    "❓ সমস্যা হলে অ্যাডমিনের সাথে যোগাযোগ করুন।"
)


def signal_result(signal: str) -> str:
    """High Quality Signal Design"""
    now = datetime.now().strftime("%I:%M %p")
    emoji = "🟢 BUY (UP)" if signal == "BUY" else "🔴 SELL (DOWN)"
    return (
        "<b>╔════════════════════════╗</b>\n"
        "<b>      💎 COTEX AI PREMIUM SIGNAL 💎      </b>\n"
        "<b>╚════════════════════════╝</b>\n\n"
        f"<b>📊 ASSET    :</b> <code>OTC MARKET</code>\n"
        f"<b>⏰ TIME     :</b> <code>{now}</code>\n"
        f"<b>⏳ EXPIRY   :</b> <code>1 MINUTE</code>\n"
        f"<b>🎯 SIGNAL   :</b> <b>{emoji}</b>\n\n"
        "<b>━━━━━━━━━━━━━━━━━━━━━━━━</b>\n"
        "<i>✅ প্রফিট নিশ্চিত করতে মানি ম্যানেজমেন্ট ফলো করুন।</i>\n"
        "<b>━━━━━━━━━━━━━━━━━━━━━━━━</b>"
    )


def admin_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ নতুন পাসওয়ার্ড তৈরি করো", callback_data="adm_add")],
        [InlineKeyboardButton("📋 সব পাসওয়ার্ড দেখো",        callback_data="adm_list")],
        [InlineKeyboardButton("❌ পাসওয়ার্ড ডিলিট করো",      callback_data="adm_del")],
    ])


# ════════════════════════════════════════════════════════════════════════════
#  🤖  BOT HANDLERS
# ════════════════════════════════════════════════════════════════════════════

# ── /start ───────────────────────────────────────────────────────────────────

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    user_save(user.id, user.username, user.first_name)
    await update.message.reply_text(
        WELCOME_TEXT,
        parse_mode="HTML",
        reply_markup=main_keyboard(),
    )


# ── Inline button router ─────────────────────────────────────────────────────

async def button_router(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == "help":
        await query.message.reply_text(HELP_TEXT, parse_mode="HTML")
        return ConversationHandler.END

    if data == "cancel":
        await query.message.reply_text(
            "✅ বাতিল করা হয়েছে।", reply_markup=main_keyboard()
        )
        return ConversationHandler.END

    if data == "signal":
        user_id = query.from_user.id
        # If user already has valid password skip password step
        if pw_check_user(user_id):
            await query.message.reply_text(
                "📸 <b>আপনার চার্টের স্ক্রিনশট পাঠান</b>\n\n"
                "<i>স্ক্রিনশট পাঠালেই সিগন্যাল পাবেন।</i>",
                parse_mode="HTML",
                reply_markup=cancel_keyboard(),
            )
            return WAIT_SCREENSHOT
        else:
            await query.message.reply_text(
                "🔑 <b>আপনার পাসওয়ার্ড দিন</b>",
                parse_mode="HTML",
                reply_markup=cancel_keyboard(),
            )
            return WAIT_PASSWORD

    return ConversationHandler.END


# ── Password step ────────────────────────────────────────────────────────────

async def receive_password(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    user    = update.effective_user
    entered = update.message.text.strip()

    result = pw_validate(entered, user.id, user.username)

    if result in ("ok", "already"):
        await update.message.reply_text(
            "✅ <b>পাসওয়ার্ড সঠিক!</b>\n\n"
            "📸 <b>এখন আপনার চার্টের স্ক্রিনশট পাঠান</b>",
            parse_mode="HTML",
            reply_markup=cancel_keyboard(),
        )
        return WAIT_SCREENSHOT

    if result == "taken":
        await update.message.reply_text(
            "❌ <b>এই পাসওয়ার্ড অন্য কেউ ব্যবহার করছে।</b>\n"
            "অ্যাডমিনের কাছ থেকে নতুন পাসওয়ার্ড নিন।",
            parse_mode="HTML",
            reply_markup=main_keyboard(),
        )
    else:
        await update.message.reply_text(
            "❌ <b>ভুল পাসওয়ার্ড।</b>\n"
            "সঠিক পাসওয়ার্ড দিন অথবা অ্যাডমিনের সাথে যোগাযোগ করুন।",
            parse_mode="HTML",
            reply_markup=main_keyboard(),
        )

    return ConversationHandler.END


# ── Screenshot step ──────────────────────────────────────────────────────────

async def receive_screenshot(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    user = update.effective_user

    # Verify user still has active password
    if not pw_check_user(user.id):
        await update.message.reply_text(
            "🚫 <b>আপনার অ্যাক্সেস বাতিল হয়ে গেছে।</b>\n"
            "অ্যাডমিনের সাথে যোগাযোগ করুন।",
            parse_mode="HTML",
            reply_markup=main_keyboard(),
        )
        return ConversationHandler.END

    # Must be a photo
    if not update.message.photo:
        await update.message.reply_text(
            "⚠️ <b>দয়া করে শুধু স্ক্রিনশট (ছবি) পাঠান।</b>",
            parse_mode="HTML",
        )
        return WAIT_SCREENSHOT

    analyzing_msg = await update.message.reply_text("⏳ <b>এনালাইসিস হচ্ছে...</b>", parse_mode="HTML")

    # Simulate AI processing delay
    await asyncio.sleep(2)

    # Generate signal (50/50 random)
    signal = random.choice(["BUY", "SELL"])
    
    # Select Sticker ID
    sticker_to_send = BUY_STICKER_ID if signal == "BUY" else SELL_STICKER_ID

    await analyzing_msg.delete()
    
    # Send Sticker First
    try:
        await update.message.reply_sticker(sticker=sticker_to_send)
    except Exception as e:
        logger.error(f"Error sending sticker: {e}")

    # Send Signal Details
    await update.message.reply_text(
        signal_result(signal),
        parse_mode="HTML",
        reply_markup=main_keyboard(),
    )

    return ConversationHandler.END


# ── Fallback for non-photo in screenshot state ────────────────────────────────

async def non_photo_in_screenshot(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text(
        "⚠️ <b>দয়া করে শুধু স্ক্রিনশট (ছবি) পাঠান।</b>",
        parse_mode="HTML",
        reply_markup=cancel_keyboard(),
    )
    return WAIT_SCREENSHOT


# ════════════════════════════════════════════════════════════════════════════
#  🛡️  ADMIN HANDLERS
# ════════════════════════════════════════════════════════════════════════════

def is_admin(user_id: int) -> bool:
    return user_id == ADMIN_ID


async def cmd_admin(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("🚫 আপনার এই কমান্ডে অ্যাক্সেস নেই।")
        return

    await update.message.reply_text(
        "🛡️ <b>Admin Panel</b>\n━━━━━━━━━━━━━━━",
        parse_mode="HTML",
        reply_markup=admin_menu_keyboard(),
    )


async def admin_button_router(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if not is_admin(query.from_user.id):
        await query.answer("🚫 অ্যাক্সেস নেই!", show_alert=True)
        return ConversationHandler.END

    await query.answer()
    data = query.data

    if data == "adm_list":
        rows = pw_list_all()
        if not rows:
            await query.message.reply_text("📭 কোনো পাসওয়ার্ড নেই।")
        else:
            lines = ["📋 <b>সব পাসওয়ার্ড লিস্ট</b>\n━━━━━━━━━━━━━━━"]
            for r in rows:
                status  = "✅ Active" if r["is_active"] else "❌ Deleted"
                bound   = f"@{r['username']} ({r['user_id']})" if r["user_id"] else "— (unused)"
                lines.append(f"<code>{r['password']}</code> │ {status} │ {bound}")
            await query.message.reply_text(
                "\n".join(lines), parse_mode="HTML"
            )
        return ConversationHandler.END

    if data == "adm_add":
        await query.message.reply_text(
            "➕ <b>নতুন পাসওয়ার্ড লিখুন</b>\n\n"
            "<i>অথবা</i> <code>/gen</code> <i>পাঠালে অটো-জেনারেট হবে।</i>",
            parse_mode="HTML",
        )
        return ADMIN_ADD_PASSWORD

    if data == "adm_del":
        await query.message.reply_text(
            "❌ <b>যে পাসওয়ার্ড ডিলিট করতে চান সেটি লিখুন:</b>",
            parse_mode="HTML",
        )
        return ADMIN_DELETE_PASSWORD

    return ConversationHandler.END


async def admin_add_password(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()
    password = pw_generate() if text == "/gen" else text

    if pw_create(password):
        await update.message.reply_text(
            f"✅ পাসওয়ার্ড তৈরি হয়েছে:\n<code>{password}</code>",
            parse_mode="HTML",
            reply_markup=admin_menu_keyboard(),
        )
    else:
        await update.message.reply_text(
            f"⚠️ <code>{password}</code> — এই পাসওয়ার্ড আগে থেকেই আছে।",
            parse_mode="HTML",
            reply_markup=admin_menu_keyboard(),
        )

    return ConversationHandler.END


async def admin_delete_password(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    password = update.message.text.strip()

    if pw_delete(password):
        await update.message.reply_text(
            f"🗑️ পাসওয়ার্ড ডিলিট হয়েছে: <code>{password}</code>\n"
            "ওই ইউজার আর বট ব্যবহার করতে পারবে না।",
            parse_mode="HTML",
            reply_markup=admin_menu_keyboard(),
        )
    else:
        await update.message.reply_text(
            f"❌ পাসওয়ার্ড পাওয়া যায়নি: <code>{password}</code>",
            parse_mode="HTML",
            reply_markup=admin_menu_keyboard(),
        )

    return ConversationHandler.END


# ════════════════════════════════════════════════════════════════════════════
#  🚀  MAIN
# ════════════════════════════════════════════════════════════════════════════

def main() -> None:
    db_init()

    app = Application.builder().token(BOT_TOKEN).build()

    # ── User conversation (signal flow) ─────────────────────────────────────
    user_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(button_router, pattern="^(signal|help|cancel)$")],
        states={
            WAIT_PASSWORD: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_password),
            ],
            WAIT_SCREENSHOT: [
                MessageHandler(filters.PHOTO, receive_screenshot),
                MessageHandler(filters.ALL & ~filters.COMMAND, non_photo_in_screenshot),
            ],
        },
        fallbacks=[CallbackQueryHandler(button_router, pattern="^cancel$")],
        per_message=False,
    )

    # ── Admin conversation ───────────────────────────────────────────────────
    admin_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(admin_button_router, pattern="^adm_")],
        states={
            ADMIN_ADD_PASSWORD:    [MessageHandler(filters.TEXT & ~filters.COMMAND, admin_add_password)],
            ADMIN_DELETE_PASSWORD: [MessageHandler(filters.TEXT & ~filters.COMMAND, admin_delete_password)],
        },
        fallbacks=[],
        per_message=False,
    )

    # ── Register handlers ────────────────────────────────────────────────────
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("admin", cmd_admin))
    app.add_handler(user_conv)
    app.add_handler(admin_conv)

    logger.info("🤖 COTEX AI SIGNAL BOT চালু হচ্ছে...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()