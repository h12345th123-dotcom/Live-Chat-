import asyncio
import html
import logging
import os
import random
import re
from dotenv import load_dotenv
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton,
    ReplyKeyboardMarkup
)
from telegram.constants import ChatType, ParseMode
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, MessageHandler,
    ChatJoinRequestHandler, ChatMemberHandler, ContextTypes, filters
)
from database import DB

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_IDS = {int(v) for v in os.getenv("OWNER_IDS", "").split(",") if v.strip().isdigit()}
DB = DB(os.getenv("DB_PATH", "bot.sqlite3"))
LOG = logging.getLogger("th_security_admin")
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                    format="%(asctime)s %(levelname)s %(message)s")

LINK_RE = re.compile(r"(?i)(https?://|www\.|t\.me/|telegram\.me/|telegram\.dog/|"
                     r"bit\.ly/|tinyurl\.com/|discord\.gg/)")
EMOJIS = ["✨", "🌸", "🔥", "💫", "🌟", "💎", "🦋", "❤️", "⚡", "🎯"]
def main_menu():
    labels = [
        DB.get_config("menu_add_group", "➕ Add Group"),
        DB.get_config("menu_add_channel", "➕ Add Channel"),
        DB.get_config("menu_usage", "◑ Bot Usage"),
        DB.get_config("menu_support", "📞 24/7 Support"),
    ]
    return ReplyKeyboardMarkup(
        [[KeyboardButton(labels[0]), KeyboardButton(labels[1])],
         [KeyboardButton(labels[2]), KeyboardButton(labels[3])]],
        resize_keyboard=True
    )

def extra_admin_ids():
    raw = DB.get_config("extra_admin_ids", "")
    return {int(x) for x in raw.split(",") if x.strip().isdigit()}

def is_root(uid): return uid in OWNER_IDS
def is_owner(uid): return uid in OWNER_IDS or uid in extra_admin_ids()

def save_extra_admins(ids):
    DB.set_config("extra_admin_ids", ",".join(str(x) for x in sorted(ids)))

async def chat_admin(chat_id, user_id, context):
    try:
        m = await context.bot.get_chat_member(chat_id, user_id)
        return m.status in ("administrator", "creator")
    except Exception:
        return False

async def verified(uid, context):
    channel = DB.get_config("verify_channel", "")
    if not channel:
        return True
    try:
        m = await context.bot.get_chat_member(channel, uid)
        return m.status in ("member", "administrator", "creator")
    except Exception:
        return False

def verification_markup():
    channel = DB.get_config("verify_channel", "")
    join_url = DB.get_config("verify_link", "")
    rows = []
    if channel and join_url:
        rows.append([InlineKeyboardButton(DB.get_config("verify_button", "Join Channel"), url=join_url)])
    rows.append([InlineKeyboardButton("✅ Verify", callback_data="verify")])
    return InlineKeyboardMarkup(rows)

async def send_verification(update, context):
    text = DB.get_config("verify_text", "🔒 বট ব্যবহার করতে প্রথমে আমাদের চ্যানেলে Join করুন।")
    if update.callback_query:
        await update.callback_query.message.reply_text(text, reply_markup=verification_markup())
    else:
        await update.effective_message.reply_text(text, reply_markup=verification_markup())

async def send_home(chat_id, user, context):
    welcome = DB.get_config("welcome_text", "স্বাগতম! TH Security & Admin Bot ব্যবহার করার জন্য ধন্যবাদ।")
    photos = await context.bot.get_user_profile_photos(user.id, limit=1)
    if photos.total_count:
        await context.bot.send_photo(chat_id, photos.photos[0][-1].file_id,
                                     caption=welcome, reply_markup=main_menu())
    else:
        await context.bot.send_message(chat_id, welcome, reply_markup=main_menu())

async def gate(update, context):
    uid = update.effective_user.id
    if DB.is_banned(uid):
        await update.effective_message.reply_text("⛔ আপনার Bot access বন্ধ করা হয়েছে।")
        return False
    DB.save_user(uid, update.effective_user.username, update.effective_user.first_name)
    if is_owner(uid) or await verified(uid, context):
        return True
    await send_verification(update, context)
    return False

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await gate(update, context): return
    await send_home(update.effective_chat.id, update.effective_user, context)

async def verify_cb(update, context):
    q = update.callback_query
    await q.answer()
    if is_owner(q.from_user.id) or await verified(q.from_user.id, context):
        await q.message.reply_text("✅ Verification successful!")
        await send_home(q.message.chat_id, q.from_user, context)
    else:
        await q.answer("আপনি এখনো চ্যানেলে Join করেননি।", show_alert=True)

async def usage(update, context):
    await update.effective_message.reply_text(
        "📘 TH Security & Admin Bot ব্যবহার:\n\n"
        "1) Add Group চাপুন, বটকে গ্রুপে যোগ করে Admin করুন।\n"
        "2) Add Channel দিয়ে চ্যানেলে Admin করুন; Channel-এ বট শুধু Join Request approve করবে।\n"
        "3) গ্রুপে /bots লিখে Link Delete, Phrase Delete, Join Approval ও অন্যান্য সেটিং নিয়ন্ত্রণ করুন।\n"
        "4) Private chat-এ /allmention লিখুন। বট প্রথমে মেসেজ চাইবে, তারপর গ্রুপ ও Mention style বেছে নেবে।\n"
        "5) /stopmention দিয়ে চলমান Mention বন্ধ করুন।\n"
        "6) একই সদস্য ৩ বার Link দিলে Admin-দের Private Alert যাবে।\n\n"
        "গুরুত্বপূর্ণ: Bot API সম্পূর্ণ পুরোনো সদস্য তালিকা দেয় না। Mention হবে বটের tracked সদস্যদের।"
    )

async def support(update, context):
    url = DB.get_config("support_url", "https://t.me/Trader_Himel_Official")
    await update.effective_message.reply_text("📞 Support: " + url)

async def my_chat_member(update, context):
    cm = update.my_chat_member
    if not cm: return
    chat = cm.chat
    status = cm.new_chat_member.status
    if status in ("administrator", "member"):
        DB.save_chat(chat.id, chat.title or chat.full_name or str(chat.id),
                     chat.type, cm.from_user.id)
    elif status in ("left", "kicked"):
        DB.remove_chat(chat.id)

async def member_update(update, context):
    cm = update.chat_member
    if not cm: return
    if cm.new_chat_member.status in ("member", "administrator", "creator"):
        u = cm.new_chat_member.user
        DB.track(cm.chat.id, u.id, u.username, u.first_name, u.last_name)

async def join_request(update, context):
    req = update.chat_join_request
    if not req: return
    chat = req.chat
    if DB.get_setting(chat.id, "join_approval", 1):
        try:
            await context.bot.approve_chat_join_request(chat.id, req.from_user.id)
            DB.track(chat.id, req.from_user.id, req.from_user.username,
                     req.from_user.first_name, req.from_user.last_name)
        except Exception as e:
            LOG.warning("Join approval failed in %s: %s", chat.id, e)

async def group_message(update, context):
    msg, chat, user = update.effective_message, update.effective_chat, update.effective_user
    if not msg or not user or user.is_bot or chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return
    if DB.is_banned(user.id):
        return
    if DB.get_setting(chat.id, "bot_paused", 0):
        return
    DB.track(chat.id, user.id, user.username, user.first_name, user.last_name)
    if await chat_admin(chat.id, user.id, context):
        return
    text = msg.text or msg.caption or ""
    # Custom phrase rules are case-insensitive substring matches.
    matched = DB.match_phrase(chat.id, text)
    link = bool(LINK_RE.search(text)) or any(e.type in ("url", "text_link")
        for e in (msg.entities or []) + (msg.caption_entities or []))
    if matched or (link and DB.get_setting(chat.id, "link_delete", 1)):
        try: await msg.delete()
        except Exception as e: LOG.warning("Delete failed: %s", e)
        if link and DB.get_setting(chat.id, "link_delete", 1):
            count = DB.strike(chat.id, user.id)
            if count >= 3:
                await alert_admins(context, chat, user, count)
                DB.clear_strike(chat.id, user.id)
    elif not link:
        DB.clear_strike(chat.id, user.id)

async def alert_admins(context, chat, user, count):
    uname = "@" + user.username if user.username else "(no username)"
    text = (f"⚠️ <b>Link violation alert</b>\nGroup: {html.escape(chat.title or str(chat.id))}\n"
            f"Name: {html.escape(user.full_name)}\nUsername: {html.escape(uname)}\n"
            f"ID: <code>{user.id}</code>\nCount: {count}\nPlease warn or remove this member.")
    admins = set(OWNER_IDS)
    try:
        for m in await context.bot.get_chat_administrators(chat.id):
            if not m.user.is_bot: admins.add(m.user.id)
    except Exception: pass
    for uid in admins:
        try: await context.bot.send_message(uid, text, parse_mode=ParseMode.HTML)
        except Exception: pass

async def add_group(update, context):
    if not await gate(update, context): return
    me = await context.bot.get_me()
    url = f"https://t.me/{me.username}?startgroup=add_group"
    await update.effective_message.reply_text(
        "➕ Add Group\nনিচের লিংকে গিয়ে গ্রুপ নির্বাচন করে বটকে Add করুন। এরপর Admin করে Delete Messages ও Pin Messages permission দিন।",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("➕ Select Group", url=url)]])
    )

async def add_channel(update, context):
    if not await gate(update, context): return
    await update.effective_message.reply_text(
        "➕ Add Channel\nচ্যানেলের Settings → Administrators → Add Admin থেকে এই বটকে যোগ করুন। "
        "Join Requests approve করার জন্য Invite Users / Manage Join Requests permission দিন। "
        "বট Channel-এ শুধু Join Request approve করবে।"
    )

async def list_group_choices(chat_id, user_id, context, purpose):
    chats = DB.list_chats("group")
    rows = []
    for cid, title, typ, added_by in chats:
        if await chat_admin(cid, user_id, context):
            rows.append([InlineKeyboardButton(title[:48], callback_data=f"{purpose}:{cid}")])
    if not rows:
        await context.bot.send_message(chat_id, "আপনার Admin থাকা কোনো registered group পাওয়া যায়নি। আগে Add Group দিয়ে বট যোগ করুন।")
        return
    await context.bot.send_message(chat_id, "গ্রুপ নির্বাচন করুন:", reply_markup=InlineKeyboardMarkup(rows))

async def mention_start(update, context):
    if not await gate(update, context): return
    context.user_data["flow"] = "mention_text"
    await update.effective_message.reply_text("কোন মেসেজের সঙ্গে Mention করবেন? সম্পূর্ণ লেখাটি পাঠান।")

async def stopmention(update, context):
    if update.effective_chat.type == ChatType.PRIVATE:
        tasks = context.application.bot_data.setdefault("mention_tasks", {})
        rows = []
        for cid, task in list(tasks.items()):
            if task.get("owner") == update.effective_user.id:
                task["stop"].set()
                rows.append(cid)
        await update.effective_message.reply_text("⏹️ আপনার চলমান Mention বন্ধ করার অনুরোধ পাঠানো হয়েছে।")
    else:
        if not await chat_admin(update.effective_chat.id, update.effective_user.id, context): return
        task = context.application.bot_data.setdefault("mention_tasks", {}).get(update.effective_chat.id)
        if task: task["stop"].set()
        await update.effective_message.reply_text("⏹️ Mention বন্ধ করা হয়েছে।")

async def mention_style_menu(chat_id, context, group_id):
    markup = InlineKeyboardMarkup([
        [InlineKeyboardButton("🎲 Random Emoji", callback_data=f"style:emoji:{group_id}")],
        [InlineKeyboardButton("Telegram Name", callback_data=f"style:name:{group_id}")],
        [InlineKeyboardButton("Username", callback_data=f"style:username:{group_id}")]
    ])
    await context.bot.send_message(chat_id, "কীভাবে Mention করবেন?", reply_markup=markup)

async def bots_menu(update, context):
    chat = update.effective_chat
    if chat.type == ChatType.PRIVATE:
        await update.effective_message.reply_text("গ্রুপে /bots কমান্ড দিন।")
        return
    if not await chat_admin(chat.id, update.effective_user.id, context): return
    DB.save_chat(chat.id, chat.title or str(chat.id), chat.type, update.effective_user.id)
    link = DB.get_setting(chat.id, "link_delete", 1)
    join = DB.get_setting(chat.id, "join_approval", 1)
    phrase = DB.phrases(chat.id)
    text = (f"⚙️ <b>{html.escape(chat.title or 'Group')} settings</b>\n"
            f"Link Delete: {'ON' if link else 'OFF'}\n"
            f"Join Approval: {'ON' if join else 'OFF'}\n"
            f"Delete phrases: {len(phrase)}")
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("Link Delete ON/OFF", callback_data=f"toggle:link:{chat.id}")],
        [InlineKeyboardButton("Join Approval ON/OFF", callback_data=f"toggle:join:{chat.id}")],
        [InlineKeyboardButton("➕ Add Delete Phrase", callback_data=f"phraseadd:{chat.id}")],
        [InlineKeyboardButton("🗑 Manage Delete Phrases", callback_data=f"phrases:{chat.id}")]
    ])
    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)

async def callback(update, context):
    q = update.callback_query
    if DB.is_banned(q.from_user.id):
        await q.answer("⛔ আপনার Bot access বন্ধ করা হয়েছে।", show_alert=True)
        return
    await q.answer()
    data = q.data
    if data == "verify":
        if is_owner(q.from_user.id) or await verified(q.from_user.id, context):
            await q.message.reply_text("✅ Verification successful!")
            await send_home(q.message.chat_id, q.from_user, context)
        else:
            await q.answer("আগে চ্যানেলে Join করুন।", show_alert=True)
        return
    if data.startswith("mentiongroup:"):
        cid = int(data.split(":")[1])
        if not await chat_admin(cid, q.from_user.id, context):
            await q.answer("এই গ্রুপে আপনার Admin permission নেই।", show_alert=True); return
        context.user_data["mention_group"] = cid
        await mention_style_menu(q.message.chat_id, context, cid)
        return
    if data.startswith("style:"):
        _, style, cid = data.split(":")
        cid = int(cid)
        if not await chat_admin(cid, q.from_user.id, context):
            await q.answer("Admin permission required", show_alert=True); return
        context.user_data["mention_style"] = style
        await run_mention(q.message.chat_id, q.from_user.id, cid, context)
        await q.message.reply_text("✅ Mention শুরু হয়েছে। বন্ধ করতে /stopmention দিন।")
        return
    if data.startswith("toggle:"):
        _, key, cid = data.split(":")
        cid = int(cid)
        if not await chat_admin(cid, q.from_user.id, context): return
        setting = "link_delete" if key == "link" else "join_approval"
        DB.set_setting(cid, setting, 0 if DB.get_setting(cid, setting, 1) else 1)
        await q.message.reply_text(f"{key} setting: {'ON' if DB.get_setting(cid, setting, 1) else 'OFF'}")
        return
    if data.startswith("phraseadd:"):
        cid = int(data.split(":")[1])
        context.user_data["flow"] = "phrase_add"
        context.user_data["phrase_chat"] = cid
        await q.message.reply_text("যে শব্দ/বাক্য বা মেসেজের অংশ ডিলিট করতে চান সেটি পাঠান।")
        return
    if data.startswith("phrases:"):
        cid = int(data.split(":")[1])
        phrases = DB.phrases(cid)
        if not phrases:
            await q.message.reply_text("কোনো Delete Phrase নেই।"); return
        rows = [[InlineKeyboardButton("🗑 " + p[:40], callback_data=f"phrasedel:{cid}:{pid}")]
                for pid, p in phrases]
        await q.message.reply_text("ডিলিট করতে Phrase নির্বাচন করুন:", reply_markup=InlineKeyboardMarkup(rows))
        return
    if data.startswith("phrasedel:"):
        _, cid, pid = data.split(":")
        if await chat_admin(int(cid), q.from_user.id, context):
            DB.delete_phrase(int(pid))
            await q.message.reply_text("Phrase মুছে ফেলা হয়েছে।")
        return
    if data.startswith("admin:") and is_owner(q.from_user.id):
        key = data.split(":")[1]
        if key == "stats":
            chats = DB.list_chats("group")
            users = DB.users()
            admins = sorted(OWNER_IDS | extra_admin_ids())
            await q.message.reply_text(
                f"📊 <b>Bot Statistics</b>\\nRegistered users: <b>{len(users)}</b>\\n"
                f"Registered groups: <b>{len(chats)}</b>\\nBot admins: <b>{len(admins)}</b>",
                parse_mode=ParseMode.HTML)
            return
        if key == "groups":
            chats = DB.list_chats("group")
            if not chats:
                await q.message.reply_text("এখনো কোনো গ্রুপ যুক্ত হয়নি।"); return
            rows = []
            for cid, title, typ, added_by in chats:
                paused = DB.get_setting(cid, "bot_paused", 0)
                rows.append([InlineKeyboardButton(
                    f"{'⏸' if paused else '🟢'} {title[:32]}",
                    callback_data=f"admin:group:{cid}")])
            await q.message.reply_text("যুক্ত গ্রুপসমূহ (চাপ দিলে ON/OFF):",
                                       reply_markup=InlineKeyboardMarkup(rows))
            return
        if key == "admins":
            ids = sorted(OWNER_IDS | extra_admin_ids())
            lines = [f"{i+1}. <code>{uid}</code>{' (Owner)' if uid in OWNER_IDS else ''}" for i,uid in enumerate(ids)]
            await q.message.reply_text("👮 <b>Bot Admins</b>\\n" + ("\\n".join(lines) if lines else "কেউ নেই"),
                                       parse_mode=ParseMode.HTML)
            return
        if key in ("addadmin", "deladmin", "ban", "unban"):
            if not is_root(q.from_user.id):
                await q.answer("শুধু মূল Owner এই কাজ করতে পারবেন।", show_alert=True); return
            prompts = {"addadmin":"নতুন Admin-এর Telegram numeric ID পাঠান:",
                       "deladmin":"যে Admin বাদ দেবেন তার Telegram ID পাঠান:",
                       "ban":"যে User-কে Ban করবেন তার Telegram ID পাঠান:",
                       "unban":"যে User-কে Unban করবেন তার Telegram ID পাঠান:"}
            context.user_data["owner_flow"] = key
            await q.message.reply_text(prompts[key])
            return
        if key == "group":
            cid = int(data.split(":")[2])
            paused = DB.get_setting(cid, "bot_paused", 0)
            DB.set_setting(cid, "bot_paused", 0 if paused else 1)
            await q.message.reply_text(f"গ্রুপ {cid}: Bot কাজ {'চালু' if paused else 'বন্ধ'} করা হয়েছে।")
            return
        await admin_action(q, context, key)

async def run_mention(private_chat_id, owner_id, group_id, context):
    members = DB.members(group_id)
    stop = asyncio.Event()
    tasks = context.application.bot_data.setdefault("mention_tasks", {})
    old = tasks.get(group_id)
    if old: old["stop"].set()
    announcement = context.user_data.get("mention_text", "")
    style = context.user_data.get("mention_style", "name")
    async def worker():
        try:
            if not members:
                posted = await context.bot.send_message(group_id, announcement)
                try: await posted.pin(disable_notification=True)
                except Exception: pass
                await context.bot.send_message(private_chat_id, "এই গ্রুপে এখনো tracked member পাওয়া যায়নি।")
                return
            for i in range(0, len(members), 5):
                if stop.is_set() or DB.get_setting(group_id, "bot_paused", 0):
                    break
                chunks = []
                for uid, username, first, last in members[i:i+5]:
                    name = " ".join(x for x in (first, last) if x).strip() or f"User {uid}"
                    if style == "username" and username:
                        chunks.append("@" + username)
                    else:
                        label = name
                        if style == "emoji": label = random.choice(EMOJIS) + " " + label
                        chunks.append(f'<a href="tg://user?id={uid}">{html.escape(label)}</a>')
                try:
                    posted = await context.bot.send_message(
                        group_id, announcement + "\n\n" + " ".join(chunks),
                        parse_mode=ParseMode.HTML, disable_web_page_preview=True)
                    if i == 0:
                        try: await posted.pin(disable_notification=True)
                        except Exception as e: LOG.warning("Pin failed: %s", e)
                except Exception as e: LOG.warning("Mention batch error: %s", e)
                await asyncio.sleep(float(os.getenv("MENTION_DELAY", "1.5")))
            if not stop.is_set():
                await context.bot.send_message(private_chat_id, "✅ Tracked members mention completed.")
        finally:
            tasks.pop(group_id, None)
    tasks[group_id] = {"owner": owner_id, "stop": stop}
    context.application.create_task(worker())

async def text_flow(update, context):
    if update.effective_chat.type != ChatType.PRIVATE: return
    text = update.effective_message.text or ""
    labels = {
        DB.get_config("menu_add_group", "➕ Add Group"): add_group,
        DB.get_config("menu_add_channel", "➕ Add Channel"): add_channel,
        DB.get_config("menu_usage", "◑ Bot Usage"): usage,
        DB.get_config("menu_support", "📞 24/7 Support"): support,
    }
    if text in labels:
        await labels[text](update, context)
        return
    flow = context.user_data.get("flow")
    if not flow: return
    if flow == "mention_text":
        context.user_data["mention_text"] = text
        context.user_data["flow"] = None
        await update.effective_message.reply_text("মেসেজ সংরক্ষিত। এখন গ্রুপ নির্বাচন করুন।")
        await list_group_choices(update.effective_chat.id, update.effective_user.id, context, "mentiongroup")
    elif flow == "phrase_add":
        cid = context.user_data.get("phrase_chat")
        if cid and await chat_admin(cid, update.effective_user.id, context):
            DB.add_phrase(cid, text)
            await update.effective_message.reply_text("✅ Delete Phrase সংরক্ষণ করা হয়েছে।")
        context.user_data["flow"] = None

async def admin_panel(update, context):
    if not is_owner(update.effective_user.id): return
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("Set Verification Channel", callback_data="admin:verify_channel")],
        [InlineKeyboardButton("Set Verification Invite Link", callback_data="admin:verify_link")],
        [InlineKeyboardButton("Set Verification Text", callback_data="admin:verify_text")],
        [InlineKeyboardButton("Set Welcome Text", callback_data="admin:welcome_text")],
        [InlineKeyboardButton("Set Verify Button Text", callback_data="admin:verify_button")],
        [InlineKeyboardButton("Set Support URL", callback_data="admin:support_url")],
        [InlineKeyboardButton("Edit Add Group Button", callback_data="admin:menu_add_group")],
        [InlineKeyboardButton("Edit Add Channel Button", callback_data="admin:menu_add_channel")],
        [InlineKeyboardButton("Edit Bot Usage Button", callback_data="admin:menu_usage")],
        [InlineKeyboardButton("Edit Support Button", callback_data="admin:menu_support")],
        [InlineKeyboardButton("User Broadcast", callback_data="admin:user_broadcast")],
        [InlineKeyboardButton("Group Broadcast", callback_data="admin:group_broadcast")],
        [InlineKeyboardButton("📊 Bot Statistics", callback_data="admin:stats")],
        [InlineKeyboardButton("👥 Connected Groups / Pause Bot", callback_data="admin:groups")],
        [InlineKeyboardButton("👮 Admin List", callback_data="admin:admins")],
        [InlineKeyboardButton("➕ Add Admin", callback_data="admin:addadmin"),
         InlineKeyboardButton("➖ Remove Admin", callback_data="admin:deladmin")],
        [InlineKeyboardButton("⛔ Ban User", callback_data="admin:ban"),
         InlineKeyboardButton("✅ Unban User", callback_data="admin:unban")]
    ])
    await update.effective_message.reply_text(
        f"🛠 TH Security & Admin Bot — Admin Panel\\n"
        f"Users: {len(DB.users())} | Groups: {len(DB.list_chats('group'))} | "
        f"Admins: {len(OWNER_IDS | extra_admin_ids())}", reply_markup=kb)

async def admin_action(q, context, key):
    prompts = {
        "verify_channel": "Verification channel-এর @username বা numeric chat ID পাঠান:",
        "verify_link": "Private verification channel-এর invite link পাঠান:",
        "verify_text": "নতুন Verification message পাঠান:",
        "welcome_text": "নতুন Welcome message পাঠান:",
        "verify_button": "Verification Join button-এর নতুন লেখা পাঠান:",
        "support_url": "Support URL পাঠান:",
        "menu_add_group": "Add Group বাটনের নতুন লেখা পাঠান:",
        "menu_add_channel": "Add Channel বাটনের নতুন লেখা পাঠান:",
        "menu_usage": "Bot Usage বাটনের নতুন লেখা পাঠান:",
        "menu_support": "24/7 Support বাটনের নতুন লেখা পাঠান:",
        "user_broadcast": "সব verified bot users-কে পাঠানোর Broadcast message দিন:",
        "group_broadcast": "সব registered groups-এ পাঠানোর Broadcast message দিন:"
    }
    context.user_data["owner_flow"] = key
    await q.message.reply_text(prompts[key])

async def owner_text(update, context):
    if not is_owner(update.effective_user.id): return
    key = context.user_data.get("owner_flow")
    if not key: return
    value = update.effective_message.text or ""
    if key in ("addadmin", "deladmin", "ban", "unban"):
        if not value.strip().isdigit():
            await update.effective_message.reply_text("সঠিক numeric Telegram ID দিন।")
            return
        target = int(value.strip())
        if key == "addadmin":
            if target in OWNER_IDS:
                await update.effective_message.reply_text("এই ID ইতিমধ্যে Owner।")
            else:
                ids = extra_admin_ids(); ids.add(target); save_extra_admins(ids)
                await update.effective_message.reply_text(f"✅ Admin যোগ হয়েছে: {target}")
        elif key == "deladmin":
            ids = extra_admin_ids()
            if target in ids:
                ids.remove(target); save_extra_admins(ids)
                await update.effective_message.reply_text(f"✅ Admin বাদ দেওয়া হয়েছে: {target}")
            else:
                await update.effective_message.reply_text("এই ID অতিরিক্ত Admin তালিকায় নেই।")
        elif key == "ban":
            DB.ban_user(target, update.effective_user.id, "Owner panel")
            await update.effective_message.reply_text(f"⛔ User Ban করা হয়েছে: {target}")
        elif key == "unban":
            DB.unban_user(target)
            await update.effective_message.reply_text(f"✅ User Unban করা হয়েছে: {target}")
    elif key == "user_broadcast":
        sent = 0
        for uid in DB.users():
            try: await context.bot.send_message(uid, value); sent += 1
            except Exception: pass
        await update.effective_message.reply_text(f"User broadcast complete: {sent}")
    elif key == "group_broadcast":
        sent = 0
        for cid, *_ in DB.list_chats("group"):
            try: await context.bot.send_message(cid, value); sent += 1
            except Exception: pass
        await update.effective_message.reply_text(f"Group broadcast complete: {sent}")
    else:
        DB.set_config(key, value)
        await update.effective_message.reply_text("✅ Setting updated.")
    context.user_data["owner_flow"] = None

async def help_cmd(update, context):
    await update.effective_message.reply_text(
        "/start - Start\n/allmention - Start mention wizard (private)\n"
        "/stopmention - Stop mention\n/bots - Group settings\n"
        "/admin - Owner panel\n/linkon /linkoff - Link moderation\n"
        "/joinon /joinoff - Join request approval\n/status - Group status"
    )

async def link_toggle(update, context, enabled):
    chat = update.effective_chat
    if chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP) or not await chat_admin(chat.id, update.effective_user.id, context): return
    DB.set_setting(chat.id, "link_delete", int(enabled))
    await update.effective_message.reply_text("Link Delete " + ("ON" if enabled else "OFF"))

async def linkon(u,c): await link_toggle(u,c,True)
async def linkoff(u,c): await link_toggle(u,c,False)
async def joinon(u,c):
    chat=u.effective_chat
    if chat.type in (ChatType.GROUP,ChatType.SUPERGROUP) and await chat_admin(chat.id,u.effective_user.id,c):
        DB.set_setting(chat.id,"join_approval",1); await u.effective_message.reply_text("Join Approval ON")
async def joinoff(u,c):
    chat=u.effective_chat
    if chat.type in (ChatType.GROUP,ChatType.SUPERGROUP) and await chat_admin(chat.id,u.effective_user.id,c):
        DB.set_setting(chat.id,"join_approval",0); await u.effective_message.reply_text("Join Approval OFF")
async def status(update, context):
    c=update.effective_chat
    await update.effective_message.reply_text(
        f"Link Delete: {'ON' if DB.get_setting(c.id,'link_delete',1) else 'OFF'}\n"
        f"Join Approval: {'ON' if DB.get_setting(c.id,'join_approval',1) else 'OFF'}\n"
        f"Tracked members: {DB.count_members(c.id)}"
    )

async def main():
    if not TOKEN: raise RuntimeError("BOT_TOKEN is missing in .env")
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("allmention", mention_start))
    app.add_handler(CommandHandler("stopmention", stopmention))
    app.add_handler(CommandHandler("bots", bots_menu))
    app.add_handler(CommandHandler("admin", admin_panel))
    app.add_handler(CommandHandler("linkon", linkon))
    app.add_handler(CommandHandler("linkoff", linkoff))
    app.add_handler(CommandHandler("joinon", joinon))
    app.add_handler(CommandHandler("joinoff", joinoff))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(ChatJoinRequestHandler(join_request))
    app.add_handler(ChatMemberHandler(my_chat_member, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(ChatMemberHandler(member_update, ChatMemberHandler.CHAT_MEMBER))
    app.add_handler(CallbackQueryHandler(callback))
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND, owner_text), group=0)
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND, text_flow), group=1)
    app.add_handler(MessageHandler(filters.ChatType.GROUPS & ~filters.COMMAND, group_message))
    app.add_error_handler(lambda u,c: LOG.exception("Unhandled bot error", exc_info=c.error))
    await app.initialize()
    await app.start()
    await app.updater.start_polling(allowed_updates=Update.ALL_TYPES)
    LOG.info("TH Security & Admin Bot is running")
    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())
