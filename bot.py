import sqlite3, re, os, threading, asyncio
from datetime import datetime, timezone, timedelta
from flask import Flask
from telegram import Update, ChatPermissions
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

# ========== CONFIG ==========
BOT_TOKEN = "8665306591:AAF85p--80X7vkKvrLC3i10y8cKGomShQUU"
OWNER_ID = 8651588471
GROUP_CHAT_ID = -1003808681761
SUPPORT = "@TITANXSELLER"

# ========== DATABASE ==========
conn = sqlite3.connect('/tmp/moderation.db', check_same_thread=False)
conn.execute('''CREATE TABLE IF NOT EXISTS banned_words (word TEXT PRIMARY KEY, action TEXT)''')
conn.execute('''CREATE TABLE IF NOT EXISTS warn_users (user_id INTEGER, chat_id INTEGER, warns INTEGER, PRIMARY KEY (user_id, chat_id))''')
conn.execute('''CREATE TABLE IF NOT EXISTS banned_users (user_id INTEGER, chat_id INTEGER, PRIMARY KEY (user_id, chat_id))''')
conn.execute('''CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)''')
conn.commit()

def add_banned_word(word, action='warn'):
    conn.execute('INSERT OR REPLACE INTO banned_words VALUES (?,?)', (word.lower(), action))
    conn.commit()

def remove_banned_word(word):
    conn.execute('DELETE FROM banned_words WHERE word=?', (word.lower(),))
    conn.commit()

def get_banned_words():
    return conn.execute('SELECT word, action FROM banned_words').fetchall()

def get_warns(user_id, chat_id):
    row = conn.execute('SELECT warns FROM warn_users WHERE user_id=? AND chat_id=?', (user_id, chat_id)).fetchone()
    return row[0] if row else 0

def add_warn(user_id, chat_id):
    warns = get_warns(user_id, chat_id) + 1
    conn.execute('INSERT OR REPLACE INTO warn_users VALUES (?,?,?)', (user_id, chat_id, warns))
    conn.commit()
    return warns

def reset_warns(user_id, chat_id):
    conn.execute('DELETE FROM warn_users WHERE user_id=? AND chat_id=?', (user_id, chat_id))
    conn.commit()

def ban_user(user_id, chat_id):
    conn.execute('INSERT OR IGNORE INTO banned_users VALUES (?,?)', (user_id, chat_id))
    conn.commit()

def is_banned(user_id, chat_id):
    return conn.execute('SELECT 1 FROM banned_users WHERE user_id=? AND chat_id=?', (user_id, chat_id)).fetchone() is not None

def unban_user(user_id, chat_id):
    conn.execute('DELETE FROM banned_users WHERE user_id=? AND chat_id=?', (user_id, chat_id))
    conn.commit()

def set_setting(key, value):
    conn.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', (key, value))
    conn.commit()

def get_setting(key):
    row = conn.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
    return row[0] if row else None

app = Application.builder().token(BOT_TOKEN).build()
if app.job_queue:
    app.job_queue.start()

async def is_admin(update, context):
    user_id = update.effective_user.id
    if user_id == OWNER_ID:
        return True
    try:
        admins = await context.bot.get_chat_administrators(GROUP_CHAT_ID)
        return any(admin.user.id == user_id for admin in admins)
    except:
        return False

async def start(update, context):
    if not await is_admin(update, context):
        return
    
    msg = """🔥 **TITAN MODERATION BOT** 🔥

📌 **BANNED WORDS:**
/addwarn word - Add warn word
/addban word - Add ban word
/removeword word - Remove word
/listwords - List words

📌 **MODERATION:**
/warn @user - Warn user
/ban @user - Ban user
/mute @user - Mute user
/unmute @user - Unmute user

📌 **GROUP LOCK:**
/lock - Lock group now
/unlock - Unlock group now
/setlock HH:MM - Set auto lock time (UTC)
/setunlock HH:MM - Set auto unlock time (UTC)
/status - Check settings

📞 {SUPPORT}"""
    await update.message.reply_text(msg, parse_mode='Markdown')

async def addwarn(update, context):
    if not await is_admin(update, context):
        return
    if len(context.args) < 1:
        await update.message.reply_text("Usage: /addwarn word")
        return
    word = context.args[0].lower()
    add_banned_word(word, 'warn')
    await update.message.reply_text(f"✅ Added: {word} (Auto Warn)")

async def addban(update, context):
    if not await is_admin(update, context):
        return
    if len(context.args) < 1:
        await update.message.reply_text("Usage: /addban word")
        return
    word = context.args[0].lower()
    add_banned_word(word, 'ban')
    await update.message.reply_text(f"✅ Added: {word} (Auto Ban)")

async def removeword(update, context):
    if not await is_admin(update, context):
        return
    if len(context.args) < 1:
        await update.message.reply_text("Usage: /removeword word")
        return
    word = context.args[0].lower()
    remove_banned_word(word)
    await update.message.reply_text(f"✅ Removed: {word}")

async def listwords(update, context):
    if not await is_admin(update, context):
        return
    words = get_banned_words()
    if not words:
        await update.message.reply_text("No banned words")
        return
    msg = "🚫 **BANNED WORDS:**\n\n"
    for w, a in words:
        emoji = "⚠️" if a == 'warn' else "🔨"
        msg += f"{emoji} `{w}` → {a.upper()}\n"
    await update.message.reply_text(msg, parse_mode='Markdown')

async def warn(update, context):
    if not await is_admin(update, context):
        return
    if len(context.args) < 1:
        await update.message.reply_text("Usage: /warn @user")
        return
    try:
        user_id = context.args[0].replace('@', '')
        user = await context.bot.get_chat(user_id)
    except:
        await update.message.reply_text("❌ User not found!")
        return
    warns = add_warn(user.id, GROUP_CHAT_ID)
    await update.message.reply_text(f"⚠️ {user.mention_html()} warned! ({warns}/3)", parse_mode='HTML')
    if warns >= 3:
        await context.bot.restrict_chat_member(GROUP_CHAT_ID, user.id, ChatPermissions(can_send_messages=False))
        reset_warns(user.id, GROUP_CHAT_ID)
        await update.message.reply_text(f"🔇 {user.mention_html()} muted for 3 warnings!", parse_mode='HTML')

async def ban(update, context):
    if not await is_admin(update, context):
        return
    if len(context.args) < 1:
        await update.message.reply_text("Usage: /ban @user")
        return
    try:
        user_id = context.args[0].replace('@', '')
        user = await context.bot.get_chat(user_id)
    except:
        await update.message.reply_text("❌ User not found!")
        return
    await context.bot.ban_chat_member(GROUP_CHAT_ID, user.id)
    ban_user(user.id, GROUP_CHAT_ID)
    await update.message.reply_text(f"✅ {user.mention_html()} banned!", parse_mode='HTML')

async def unban(update, context):
    if not await is_admin(update, context):
        return
    if len(context.args) < 1:
        await update.message.reply_text("Usage: /unban @user")
        return
    try:
        user_id = context.args[0].replace('@', '')
        user = await context.bot.get_chat(user_id)
    except:
        await update.message.reply_text("❌ User not found!")
        return
    await context.bot.unban_chat_member(GROUP_CHAT_ID, user.id)
    unban_user(user.id, GROUP_CHAT_ID)
    await update.message.reply_text(f"✅ {user.mention_html()} unbanned!", parse_mode='HTML')

async def mute(update, context):
    if not await is_admin(update, context):
        return
    if len(context.args) < 1:
        await update.message.reply_text("Usage: /mute @user")
        return
    try:
        user_id = context.args[0].replace('@', '')
        user = await context.bot.get_chat(user_id)
    except:
        await update.message.reply_text("❌ User not found!")
        return
    await context.bot.restrict_chat_member(GROUP_CHAT_ID, user.id, ChatPermissions(can_send_messages=False))
    await update.message.reply_text(f"🔇 {user.mention_html()} muted!", parse_mode='HTML')

async def unmute(update, context):
    if not await is_admin(update, context):
        return
    if len(context.args) < 1:
        await update.message.reply_text("Usage: /unmute @user")
        return
    try:
        user_id = context.args[0].replace('@', '')
        user = await context.bot.get_chat(user_id)
    except:
        await update.message.reply_text("❌ User not found!")
        return
    await context.bot.restrict_chat_member(GROUP_CHAT_ID, user.id, ChatPermissions(can_send_messages=True, can_send_media_messages=True, can_send_other_messages=True, can_add_web_page_previews=True))
    await update.message.reply_text(f"🔊 {user.mention_html()} unmuted!", parse_mode='HTML')

async def lock(update, context):
    if not await is_admin(update, context):
        return
    await context.bot.set_chat_permissions(GROUP_CHAT_ID, ChatPermissions(can_send_messages=False))
    await context.bot.send_message(GROUP_CHAT_ID, "🔒 !lock all - Group locked by admin!")
    await update.message.reply_text("🔒 GROUP LOCKED!")

async def unlock(update, context):
    if not await is_admin(update, context):
        return
    await context.bot.set_chat_permissions(GROUP_CHAT_ID, ChatPermissions(can_send_messages=True, can_send_media_messages=True, can_send_other_messages=True, can_add_web_page_previews=True))
    await context.bot.send_message(GROUP_CHAT_ID, "🔓 !unlock all - Group unlocked by admin!")
    await update.message.reply_text("🔓 GROUP UNLOCKED!")

async def setlock(update, context):
    if update.effective_user.id != OWNER_ID:
        await update.message.reply_text("❌ Only owner!")
        return
    if len(context.args) < 1:
        await update.message.reply_text("Usage: /setlock HH:MM (UTC)\nExample: /setlock 15:58")
        return
    lock_time = context.args[0]
    set_setting('lock_time', lock_time)
    await update.message.reply_text(f"✅ Auto lock set at {lock_time} UTC\n\nGroup will lock automatically at {lock_time} UTC")

async def setunlock(update, context):
    if update.effective_user.id != OWNER_ID:
        await update.message.reply_text("❌ Only owner!")
        return
    if len(context.args) < 1:
        await update.message.reply_text("Usage: /setunlock HH:MM (UTC)\nExample: /setunlock 15:59")
        return
    unlock_time = context.args[0]
    set_setting('unlock_time', unlock_time)
    await update.message.reply_text(f"✅ Auto unlock set at {unlock_time} UTC\n\nGroup will unlock automatically at {unlock_time} UTC")

async def status(update, context):
    if not await is_admin(update, context):
        return
    lock = get_setting('lock_time')
    unlock = get_setting('unlock_time')
    words = get_banned_words()
    warn_words = len([w for w, a in words if a == 'warn'])
    ban_words = len([w for w, a in words if a == 'ban'])
    
    msg = f"""📊 **STATUS**

🔒 Auto Lock: {lock if lock else 'Not set'}
🔓 Auto Unlock: {unlock if unlock else 'Not set'}

🚫 **Banned Words:**
   ⚠️ Warn Words: {warn_words}
   🔨 Ban Words: {ban_words}
   📝 Total: {len(words)}"""
    
    await update.message.reply_text(msg, parse_mode='Markdown')

# ========== AUTO LOCK SCHEDULER ==========
async def check_auto_lock(context):
    lock_time = get_setting('lock_time')
    unlock_time = get_setting('unlock_time')
    now = datetime.now().strftime("%H:%M")
    
    if lock_time and now == lock_time:
        await context.bot.set_chat_permissions(GROUP_CHAT_ID, ChatPermissions(can_send_messages=False))
        await context.bot.send_message(GROUP_CHAT_ID, "🔒 !lock all - Group locked automatically!")
        print(f"✅ AUTO LOCKED at {now} UTC")
    
    if unlock_time and now == unlock_time:
        await context.bot.set_chat_permissions(GROUP_CHAT_ID, ChatPermissions(can_send_messages=True, can_send_media_messages=True, can_send_other_messages=True, can_add_web_page_previews=True))
        await context.bot.send_message(GROUP_CHAT_ID, "🔓 !unlock all - Group unlocked automatically!")
        print(f"✅ AUTO UNLOCKED at {now} UTC")

# ========== AUTO MESSAGE HANDLER ==========
async def handle_message(update, context):
    if not update.message or not update.message.text:
        return
    
    # Sirf GROUP_CHAT_ID wale group me check karega
    if update.effective_chat.id != GROUP_CHAT_ID:
        return
    
    if await is_admin(update, context):
        return
    
    user_id = update.effective_user.id
    text = update.message.text.lower()
    
    if is_banned(user_id, GROUP_CHAT_ID):
        await update.message.delete()
        return
    
    for word, action in get_banned_words():
        if re.search(rf'\b{re.escape(word)}\b', text):
            await update.message.delete()
            if action == 'ban':
                await context.bot.ban_chat_member(GROUP_CHAT_ID, user_id)
                ban_user(user_id, GROUP_CHAT_ID)
            else:
                warns = add_warn(user_id, GROUP_CHAT_ID)
                if warns >= 3:
                    await context.bot.restrict_chat_member(GROUP_CHAT_ID, user_id, ChatPermissions(can_send_messages=False))
                    reset_warns(user_id, GROUP_CHAT_ID)
            return

# ========== REGISTER ==========
app.add_handler(CommandHandler('start', start))
app.add_handler(CommandHandler('addwarn', addwarn))
app.add_handler(CommandHandler('addban', addban))
app.add_handler(CommandHandler('removeword', removeword))
app.add_handler(CommandHandler('listwords', listwords))
app.add_handler(CommandHandler('warn', warn))
app.add_handler(CommandHandler('ban', ban))
app.add_handler(CommandHandler('unban', unban))
app.add_handler(CommandHandler('mute', mute))
app.add_handler(CommandHandler('unmute', unmute))
app.add_handler(CommandHandler('lock', lock))
app.add_handler(CommandHandler('unlock', unlock))
app.add_handler(CommandHandler('setlock', setlock))
app.add_handler(CommandHandler('setunlock', setunlock))
app.add_handler(CommandHandler('status', status))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

if app.job_queue:
    app.job_queue.run_repeating(check_auto_lock, interval=60, first=10)

# ========== FLASK ==========
flask_app = Flask(__name__)
@flask_app.route('/')
def home():
    return "Bot Running", 200

def run_flask():
    flask_app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 10000)))

threading.Thread(target=run_flask, daemon=True).start()

if __name__ == '__main__':
    print("🔥 TITAN MODERATION BOT STARTED!")
    print(f"✅ Group ID: {GROUP_CHAT_ID}")
    print("✅ Auto Lock/Unlock Active!")
    app.run_polling()