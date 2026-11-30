import os, json, html, logging, threading, asyncio, secrets
from urllib.parse import quote
from http.server import BaseHTTPRequestHandler, HTTPServer
from telegram import Update, CopyTextButton, InlineKeyboardButton as Btn, InlineKeyboardMarkup as Markup
from telegram.constants import ChatMemberStatus as S
from telegram.error import Forbidden, TelegramError
from telegram.ext import (Application, CommandHandler, MessageHandler, CallbackQueryHandler,
                          ChatJoinRequestHandler, ContextTypes, filters)

TOKEN = os.getenv("BOT_TOKEN", "")
OWNER_ID = int(os.getenv("OWNER_ID", "8350956429"))
DB_FILE = "data.json"
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("bot")

DEFAULTS = {
    "vb_text": "✅ ভেরিফাই",
    "vb_style": "success",
    "join_text": "👋 হ্যালো, {name}!\n\nবট ব্যবহার করতে নিচের চ্যানেলগুলোতে জয়েন করে ভেরিফাই বাটন চাপুন।",
    "tag": "➤𝒯𝐻™",
    "note_text": "💡 আপনার নামের শুরু ও শেষে {tag} যোগ করুন। না করলেও বট চলবে।\n\nনতুন নাম (ট্যাপ করলেই কপি হবে):\n{newname}",
    "welcome_text": "🎉 স্বাগতম, {name}!\n\nভেরিফিকেশন সম্পন্ন হয়েছে। এখন যা লিখবেন সরাসরি অ্যাডমিনের কাছে যাবে।",
}
LABELS = {"vb_text": "ভেরিফাই বাটনের লেখা", "join_text": "ভেরিফিকেশন মেসেজ (চ্যানেলের উপরের লেখা)",
          "welcome_text": "স্বাগতম মেসেজ",
          "tag": "নাম ট্যাগ (শুরু ও শেষে বসবে; বন্ধ করতে - পাঠান)",
          "note_text": "নাম ট্যাগের মেসেজ"}
STYLES = {"primary": "🟦 নীল", "success": "🟩 সবুজ", "danger": "🟥 লাল", "none": "⬜ ডিফল্ট"}

# ---------- ডাটাবেস (JSON) ----------
def load():
    try:
        with open(DB_FILE, encoding="utf-8") as f: d = json.load(f)
    except Exception:
        d = {}
    d.setdefault("admins", []); d.setdefault("channels", [])
    d.setdefault("users", []); d.setdefault("map", {})
    d.setdefault("banned_users", [])
    d.setdefault("user_profiles", {})
    d.setdefault("settings", {})
    d.setdefault("deep_links", {})
    for k, v in DEFAULTS.items(): d["settings"].setdefault(k, v)
    if OWNER_ID not in d["admins"]: d["admins"].insert(0, OWNER_ID)
    return d

db = load()
def save():
    with open(DB_FILE, "w", encoding="utf-8") as f: json.dump(db, f, ensure_ascii=False)
save()

def cfg(k): return db["settings"][k]
def is_admin(uid): return uid in db["admins"]

def is_banned(uid): return uid in db["banned_users"]

def remember_user(user):
    """ইউজারের নাম ও username সংরক্ষণ করে, যাতে Ban তালিকায় দেখানো যায়।"""
    if not user:
        return
    db.setdefault("user_profiles", {})[str(user.id)] = {
        "name": user.full_name or "নাম নেই",
        "username": user.username or ""
    }

def mk(text, style=None, **kw):
    """রঙিন বাটন (Bot API 9.4+)"""
    if style in ("primary", "success", "danger"):
        return Btn(text, style=style, **kw)
    return Btn(text, **kw)

# ---------- হেল্পার ----------
async def is_member(bot, uid):
    for ch in db["channels"]:
        try:
            m = await bot.get_chat_member(ch["id"], uid)
            if m.status not in (S.MEMBER, S.ADMINISTRATOR, S.OWNER, S.RESTRICTED):
                return False
        except TelegramError as e:
            log.warning("চ্যানেল চেক ব্যর্থ %s: %s (বটকে চ্যানেলে অ্যাডমিন করুন)", ch["id"], e)
    return True

def esc(t): return html.escape(t or "")

def fill(text, user): return text.replace("{name}", user.full_name or "")

def render(base, user):
    """বেস টেক্সট + (ট্যাগ না থাকলে) নাম-নোট। রিটার্ন: (html_text, copy_button_row বা None)"""
    out = esc(fill(base, user)); copy_row = None
    tag = (cfg("tag") or "").strip()
    if tag and tag not in (user.full_name or ""):
        newname = f"{tag} {user.full_name} {tag}"
        note = (esc(cfg("note_text")).replace("{tag}", esc(tag)).replace("{name}", esc(user.full_name))
                .replace("{newname}", f"<code>{esc(newname)}</code>"))
        out += "\n\n" + note
        copy_row = [Btn("📋 নতুন নাম কপি করুন", copy_text=CopyTextButton(text=newname[:256]))]
    return out, copy_row

async def edit(q, text, kb=None, html_mode=False):
    try: await q.edit_message_text(text, reply_markup=kb, parse_mode="HTML" if html_mode else None)
    except TelegramError: pass

async def send_join(update, user):
    text, copy_row = render(cfg("join_text"), user)
    rows = [[mk(c.get("text") or f"📢 {c['title']}", c.get("style"), url=c["link"])] for c in db["channels"]]
    if copy_row: rows.append(copy_row)
    rows.append([mk(cfg("vb_text"), cfg("vb_style"), callback_data="verify")])
    await update.effective_message.reply_text(text, reply_markup=Markup(rows), parse_mode="HTML")

async def send_welcome(msg, user):
    text, copy_row = render(cfg("welcome_text"), user)
    await msg.reply_text(text, parse_mode="HTML", reply_markup=Markup([copy_row]) if copy_row else None)

# ---------- ইউজার ----------
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    remember_user(u); save()
    if is_banned(u.id):
        return await update.effective_message.reply_text("⛔ আপনার বট ব্যবহারের অনুমতি বন্ধ করা হয়েছে।")
    if u.id not in db["users"]: db["users"].append(u.id); save()
    if await is_member(ctx.bot, u.id): await send_welcome(update.effective_message, u)
    else: await send_join(update, u)

async def verify_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; u = q.from_user
    remember_user(u); save()
    if is_banned(u.id):
        return await q.answer("⛔ আপনার বট ব্যবহারের অনুমতি বন্ধ করা হয়েছে।", show_alert=True)
    if await is_member(ctx.bot, u.id):
        await q.answer()
        text, copy_row = render(cfg("welcome_text"), u)
        await edit(q, text, Markup([copy_row]) if copy_row else None, html_mode=True)
    else:
        await q.answer("❌ আপনি এখনো সব চ্যানেলে জয়েন করেননি!", show_alert=True)

async def join_request(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """প্রাইভেট চ্যানেলের জয়েন রিকোয়েস্ট অটো একসেপ্ট"""
    r = update.chat_join_request
    if any(c["id"] == r.chat.id for c in db["channels"]):
        try: await r.approve()
        except TelegramError as e: log.warning("approve ব্যর্থ: %s", e)

def remember(admin_id, msg_id, uid):
    db["map"][f"{admin_id}:{msg_id}"] = uid
    if len(db["map"]) > 20000:
        for k in list(db["map"])[:5000]: db["map"].pop(k, None)

async def user_message(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg, u = update.effective_message, update.effective_user
    remember_user(u); save()
    if is_banned(u.id):
        return await msg.reply_text("⛔ আপনার বট ব্যবহারের অনুমতি বন্ধ করা হয়েছে।")
    if not await is_member(ctx.bot, u.id): return await send_join(update, u)
    if u.id not in db["users"]: db["users"].append(u.id)
    uname = f"@{u.username}" if u.username else "নেই"
    header = f"📩 নতুন মেসেজ\n👤 {u.full_name}\n🆔 {u.id}\n🔗 {uname}\n\n↩️ রিপ্লাই দিতে এই মেসেজ বা নিচের মেসেজে Reply করুন"
    for a in db["admins"]:
        try:
            h = await ctx.bot.send_message(a, header)
            c = await msg.copy(a)
            remember(a, h.message_id, u.id); remember(a, c.message_id, u.id)
        except TelegramError as e:
            log.warning("অ্যাডমিন %s কে পাঠানো যায়নি: %s", a, e)
    save()  # ইউজারকে কিছু বলা হয় না (ইচ্ছাকৃত)

# ---------- অ্যাডমিন প্যানেল ----------
BACK = [Btn("⬅️ ফিরে যান", callback_data="adm:home")]

def home_kb():
    return Markup([
        [Btn("🔐 ভেরিফাই বাটন (লেখা/রঙ)", callback_data="adm:vb")],
        [Btn("📢 ভেরিফাই চ্যানেল ম্যানেজ", callback_data="adm:ch")],
        [Btn("📝 ভেরিফিকেশন মেসেজ", callback_data="adm:jt"), Btn("🎉 স্বাগতম মেসেজ", callback_data="adm:wt")],
        [Btn("🏷 নাম ট্যাগ ও নাম-মেসেজ", callback_data="adm:tg")],
        [Btn("📣 Broadcast", callback_data="adm:bc"), Btn("👮 অ্যাডমিন", callback_data="adm:ad")],
        [Btn("🔗 Deep Link Generator", callback_data="adm:dl")],
        [Btn("🚫 ইউজার ব্যান / আনব্যান", callback_data="adm:ban")],
        [Btn("📊 পরিসংখ্যান", callback_data="adm:stats")],
    ])

def color_kb(target, back_cb):
    rows = [[mk(label, st if st != "none" else None, callback_data=f"adm:colset:{target}:{st}")]
            for st, label in STYLES.items()]
    rows.append([Btn("⬅️ ফিরে যান", callback_data=back_cb)])
    return Markup(rows)

async def admin_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    ctx.user_data.pop("state", None)
    await update.effective_message.reply_text("🛠 অ্যাডমিন প্যানেল", reply_markup=home_kb())

async def ask_text(q, ctx, state, title, current):
    ctx.user_data["state"] = state
    hint = ("\n(লেখায় {name} = ইউজারের নাম)" if "tag" not in state else "")
    if state == "set:note_text": hint = "\n(ব্যবহার করুন: {tag} = ট্যাগ, {newname} = নতুন নাম যা ট্যাপে কপি হবে, {name} = আসল নাম)"
    if state == "set:tag": hint = "\n(যেকোনো শব্দ/ইমোজি দিতে পারেন, যেমন hsgk। ট্যাগ বন্ধ করতে - পাঠান)"
    await edit(q, f"✏️ {title}\n\nবর্তমান:\n{current}\n\nনতুন লেখা পাঠান।{hint}\nবাতিল: /admin")

async def admin_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not is_admin(q.from_user.id): return await q.answer("অনুমতি নেই", show_alert=True)
    await q.answer()
    d = q.data.split(":"); act = d[1]
    ctx.user_data.pop("state", None)

    if act == "home":
        await edit(q, "🛠 অ্যাডমিন প্যানেল", home_kb())
    # --- ভেরিফাই বাটন ---
    elif act == "vb":
        await edit(q, f"🔐 ভেরিফাই বাটন\nলেখা: {cfg('vb_text')}\nরঙ: {STYLES.get(cfg('vb_style'), STYLES['none'])}",
                   Markup([[Btn("✏️ লেখা পরিবর্তন", callback_data="adm:set:vb_text")],
                           [Btn("🎨 রঙ পরিবর্তন", callback_data="adm:colpick:v")], BACK]))
    elif act == "set":
        k = d[2]; await ask_text(q, ctx, f"set:{k}", LABELS[k], cfg(k))
    elif act == "tg":
        await edit(q, f"🏷 নাম ট্যাগ: {cfg('tag') or '(বন্ধ)'}\n\nনাম-মেসেজ:\n{cfg('note_text')}\n\n"
                      "বট ইউজারের নামের শুরু ও শেষে ট্যাগ বসিয়ে নতুন নাম দেখায় (ট্যাপ করলে কপি হয়)।",
                   Markup([[Btn("✏️ ট্যাগ পরিবর্তন", callback_data="adm:set:tag")],
                           [Btn("📝 নাম-মেসেজ পরিবর্তন", callback_data="adm:set:note_text")], BACK]))
    elif act == "jt": await ask_text(q, ctx, "set:join_text", LABELS["join_text"], cfg("join_text"))
    elif act == "wt": await ask_text(q, ctx, "set:welcome_text", LABELS["welcome_text"], cfg("welcome_text"))
    # --- রঙ ---
    elif act == "colpick":
        t = d[2]; await edit(q, "🎨 রঙ বেছে নিন:", color_kb(t, "adm:vb" if t == "v" else f"adm:chv:{t[1:]}"))
    elif act == "colset":
        t, st = d[2], d[3]; st = None if st == "none" else st
        if t == "v":
            db["settings"]["vb_style"] = st; save()
            await edit(q, "✅ রঙ পরিবর্তন হয়েছে।", Markup([[Btn("⬅️ ফিরে যান", callback_data="adm:vb")]]))
        else:
            i = int(t[1:])
            if i < len(db["channels"]): db["channels"][i]["style"] = st; save()
            await edit(q, "✅ রঙ পরিবর্তন হয়েছে।", Markup([[Btn("⬅️ ফিরে যান", callback_data=f"adm:chv:{i}")]]))
    # --- চ্যানেল ---
    elif act == "ch":
        rows = [[Btn(f"📢 {c['title']} {'🔒' if c.get('private') else '🌐'}", callback_data=f"adm:chv:{i}")]
                for i, c in enumerate(db["channels"])]
        rows.append([Btn("➕ চ্যানেল যোগ", callback_data="adm:chadd")]); rows.append(BACK)
        await edit(q, "📢 ভেরিফাই চ্যানেল (🔒 প্রাইভেট, 🌐 পাবলিক):" if db["channels"] else "কোনো চ্যানেল নেই।", Markup(rows))
    elif act == "chv":
        i = int(d[2]); c = db["channels"][i]
        await edit(q, f"📢 {c['title']}\nবাটনের লেখা: {c.get('text') or '📢 ' + c['title']}\n"
                      f"রঙ: {STYLES.get(c.get('style') or 'none')}",
                   Markup([[Btn("✏️ বাটনের লেখা", callback_data=f"adm:chtext:{i}")],
                           [Btn("🎨 বাটনের রঙ", callback_data=f"adm:colpick:c{i}")],
                           [Btn("🗑 চ্যানেল মুছুন", callback_data=f"adm:chdel:{i}")],
                           [Btn("⬅️ ফিরে যান", callback_data="adm:ch")]]))
    elif act == "chtext":
        i = int(d[2]); await ask_text(q, ctx, f"chtext:{i}", "চ্যানেল জয়েন বাটনের লেখা",
                                      db["channels"][i].get("text") or db["channels"][i]["title"])
    elif act == "chadd":
        ctx.user_data["state"] = "add_channel"
        await edit(q, "চ্যানেল যোগ করতে এর যেকোনো একটি পাঠান:\n• পাবলিক: @username\n• প্রাইভেট: চ্যানেলের আইডি (-100...) "
                      "অথবা চ্যানেলের যেকোনো মেসেজ ফরওয়ার্ড করুন\n\n⚠️ আগে বটকে চ্যানেলে অ্যাডমিন করুন "
                      "(প্রাইভেটে 'Invite Users' পারমিশন লাগবে)।\nবাতিল: /admin")
    elif act == "chdel":
        i = int(d[2])
        if i < len(db["channels"]): db["channels"].pop(i); save()
        await edit(q, "✅ মুছে ফেলা হয়েছে।", Markup([[Btn("⬅️ ফিরে যান", callback_data="adm:ch")]]))
    # --- অন্যান্য ---
    elif act == "bc":
        ctx.user_data["state"] = "broadcast"
        await edit(q, f"📣 যে মেসেজটি সবাইকে পাঠাতে চান সেটি পাঠান ({len(db['users'])} জন ইউজার)।\nবাতিল: /admin")
    elif act == "ad":
        rows = [[Btn(f"🗑 {a}", callback_data=f"adm:addel:{a}")] for a in db["admins"] if a != OWNER_ID]
        rows.append([Btn("➕ অ্যাডমিন যোগ", callback_data="adm:adadd")]); rows.append(BACK)
        await edit(q, "👮 অ্যাডমিন তালিকা:\n" + "\n".join(f"• {a}" for a in db["admins"]), Markup(rows))
    elif act == "adadd":
        ctx.user_data["state"] = "add_admin"
        await edit(q, "নতুন অ্যাডমিনের টেলিগ্রাম ইউজার আইডি (সংখ্যা) পাঠান।\n(সে বটে একবার /start দিলে ভালো)\nবাতিল: /admin")
    elif act == "addel":
        a = int(d[2])
        if a != OWNER_ID and a in db["admins"]: db["admins"].remove(a); save()
        await edit(q, "✅ অ্যাডমিন সরানো হয়েছে।", Markup([BACK]))
    elif act == "dl":
        rows = [[Btn("➕ নতুন Deep Link তৈরি", callback_data="adm:dlnew")]]
        for key, item in list(db["deep_links"].items())[-30:]:
            label = (item.get("label") or item.get("text", ""))[:24].replace("\\n", " ")
            rows.append([Btn(f"🗑 {label or key}", callback_data=f"adm:dldel:{key}")])
        rows.append(BACK)
        desc = "লিংকে ক্লিক করলে বটের চ্যাটে নির্ধারিত লেখা Draft হিসেবে বসবে; ইউজার Send করবে।"
        await edit(q, "🔗 Deep Link Generator\\n\\n" + desc +
                   ("\\n\\nমুছতে কোনো লেখা নির্বাচন করুন।" if db["deep_links"] else "\\n\\nএখনো কোনো লিংক তৈরি হয়নি।"),
                   Markup(rows))
    elif act == "dlnew":
        ctx.user_data["state"] = "deep_link_text"
        await edit(q, "📝 যে লেখাটি ইউজারের মেসেজ বক্সে বসাতে চান সেটি পাঠান।\\n"
                      "লেখা পাঠালে একটি Deep Link তৈরি হবে।\\nবাতিল: /admin")
    elif act == "dldel":
        db["deep_links"].pop(d[2], None)
        save()
        await edit(q, "🗑 Deep Link মুছে ফেলা হয়েছে。",
                   Markup([[Btn("⬅️ Deep Link তালিকা", callback_data="adm:dl")],
                           [Btn("🏠 অ্যাডমিন প্যানেল", callback_data="adm:home")]]))
    elif act == "ban":
        rows = [[Btn("🚫 ইউজার ব্যান করুন", callback_data="adm:banadd")],
                [Btn("♻️ ব্যান তুলে দিন", callback_data="adm:banlist")],
                [Btn("⬅️ ফিরে যান", callback_data="adm:home")]]
        await edit(q, f"🚫 User Ban / Unban\\nবর্তমানে ব্যান: {len(db['banned_users'])} জন",
                   Markup(rows))
    elif act == "banadd":
        ctx.user_data["state"] = "ban_user"
        await edit(q, "যে ইউজারকে ব্যান করতে চান তার Telegram User ID পাঠান।\\n"
                      "শুধু সংখ্যার ID দিন।\\nবাতিল: /admin")
    elif act == "banlist":
        banned = list(db["banned_users"])
        if not banned:
            return await edit(q, "কোনো ব্যান করা ইউজার নেই।",
                              Markup([[Btn("⬅️ ফিরে যান", callback_data="adm:ban")]]))
        profiles = db.get("user_profiles", {})
        details = []
        rows = []
        for uid in banned[:40]:
            profile = profiles.get(str(uid), {})
            name = profile.get("name") or "নাম পাওয়া যায়নি"
            username = profile.get("username") or ""
            uname_text = f"@{username}" if username else "Username নেই"
            details.append(f"👤 {name}\n🔗 {uname_text}\n🆔 {uid}")
            rows.append([Btn(f"♻️ আনব্যান: {uid}", callback_data=f"adm:unban:{uid}")])
        rows.append([Btn("⬅️ ফিরে যান", callback_data="adm:ban")])
        await edit(q, "🚫 ব্যান তালিকা (সর্বোচ্চ ৪০ জন)\n\n" +
                   "\n\n".join(details) +
                   "\n\n♻️ আনব্যান করতে নিচের ID বাটনে চাপ দিন:", Markup(rows))
    elif act == "unban":
        uid = int(d[2])
        if uid in db["banned_users"]:
            db["banned_users"].remove(uid)
            save()
        await edit(q, f"✅ User {uid} আনব্যান করা হয়েছে।",
                   Markup([[Btn("⬅️ Ban / Unban", callback_data="adm:ban")],
                           [Btn("🏠 অ্যাডমিন প্যানেল", callback_data="adm:home")]]))
    elif act == "stats":
        await edit(q, f"📊 ইউজার: {len(db['users'])}\n👮 অ্যাডমিন: {len(db['admins'])}\n"
                      f"📢 চ্যানেল: {len(db['channels'])}", Markup([BACK]))

async def admin_message(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg, u = update.effective_message, update.effective_user
    # ১) রিপ্লাই → ইউজারের কাছে
    if msg.reply_to_message:
        uid = db["map"].get(f"{u.id}:{msg.reply_to_message.message_id}")
        if uid:
            try:
                await msg.copy(uid); await msg.reply_text("✅ রিপ্লাই পাঠানো হয়েছে।", quote=True)
            except Forbidden: await msg.reply_text("⚠️ ইউজার বট ব্লক করেছে।", quote=True)
            except TelegramError as e: await msg.reply_text(f"⚠️ ব্যর্থ: {e}", quote=True)
            return
    state = ctx.user_data.get("state")
    if not state: return
    text = msg.text or ""

    if state.startswith("set:"):
        k = state[4:]
        db["settings"][k] = "" if (k == "tag" and text.strip() == "-") else text.strip() if k == "tag" else text
        save()
        await msg.reply_text("✅ পরিবর্তন সেভ হয়েছে। /admin")
    elif state.startswith("chtext:"):
        i = int(state[7:])
        if i < len(db["channels"]): db["channels"][i]["text"] = text; save()
        await msg.reply_text("✅ বাটনের লেখা পরিবর্তন হয়েছে। /admin")
    elif state == "ban_user":
        value = text.strip()
        if not value.isdigit():
            return await msg.reply_text("❌ সঠিক সংখ্যার Telegram User ID দিন।")
        target = int(value)
        if target == OWNER_ID or target in db["admins"]:
            return await msg.reply_text("❌ Owner বা Admin-কে এই প্যানেল থেকে ব্যান করা যাবে না।")
        if target not in db["banned_users"]:
            db["banned_users"].append(target)
        # আগে থেকে পরিচিত না হলে Telegram থেকে তথ্য আনার চেষ্টা; ব্যর্থ হলে ID সংরক্ষিত থাকবে।
        if str(target) not in db.get("user_profiles", {}):
            try:
                chat = await ctx.bot.get_chat(target)
                db["user_profiles"][str(target)] = {
                    "name": chat.full_name or "নাম পাওয়া যায়নি",
                    "username": chat.username or ""
                }
            except TelegramError:
                pass
        save()
        profile = db.get("user_profiles", {}).get(str(target), {})
        display_name = profile.get("name") or "নাম পাওয়া যায়নি"
        display_username = f"@{profile['username']}" if profile.get("username") else "Username নেই"
        await msg.reply_text(
            f"🚫 ইউজার ব্যান করা হয়েছে।\\n👤 {display_name}\\n🔗 {display_username}\\n🆔 {target}"
            f"\\nসে আর বট ব্যবহার বা মেসেজ পাঠাতে পারবে।\\n/admin"
        )
        ctx.user_data.pop("state", None)
    elif state == "deep_link_text":
        if not text.strip():
            return await msg.reply_text("❌ খালি লেখা দেওয়া যাবে না। আবার লিখুন অথবা /admin দিয়ে বাতিল করুন।")
        key = secrets.token_urlsafe(5).replace("-", "").replace("_", "")[:8]
        db["deep_links"][key] = {"text": text, "label": text[:40]}
        save()
        bot_username = (await ctx.bot.get_me()).username
        link = f"https://t.me/{bot_username}?text={quote(text, safe='')}"
        await msg.reply_text(
            "✅ Deep Link তৈরি হয়েছে!\\n\\n"
            "লিংক খুললে বটের চ্যাটে লেখাটি Draft হিসেবে বসবে। ইউজার নিজে Send করবে।\\n\\n"
            f"{link}\\n\\n"
            "নোট: Telegram-এর Draft Text লিংক সমর্থন অ্যাপ/ক্লায়েন্টের ভার্সন অনুযায়ী ভিন্ন হতে পারে।",
            disable_web_page_preview=True
        )
        ctx.user_data.pop("state", None)
        return
    elif state == "add_channel":
        ref = text.strip()
        fo = msg.forward_origin
        if fo is not None and getattr(fo, "chat", None): ref = fo.chat.id
        elif ref.lstrip("-").isdigit(): ref = int(ref)
        try:
            chat = await ctx.bot.get_chat(ref)
            if chat.username:
                link, private = f"https://t.me/{chat.username}", False
            else:   # প্রাইভেট → জয়েন-রিকোয়েস্ট লিংক (বট অটো একসেপ্ট করবে)
                inv = await ctx.bot.create_chat_invite_link(chat.id, creates_join_request=True, name="verify")
                link, private = inv.invite_link, True
            db["channels"].append({"id": chat.id, "title": chat.title, "link": link,
                                   "private": private, "text": None, "style": "primary"}); save()
            await msg.reply_text(f"✅ যোগ হয়েছে: {chat.title} ({'প্রাইভেট' if private else 'পাবলিক'})\n/admin")
        except TelegramError as e:
            await msg.reply_text(f"❌ ব্যর্থ: {e}\nবট চ্যানেলে অ্যাডমিন আছে কিনা দেখুন।")
    elif state == "add_admin":
        t = text.strip()
        if t.isdigit():
            if int(t) not in db["admins"]: db["admins"].append(int(t)); save()
            await msg.reply_text(f"✅ নতুন অ্যাডমিন যোগ হয়েছে: {t}")
        else:
            return await msg.reply_text("❌ শুধু সংখ্যার আইডি দিন।")
    elif state == "broadcast":
        ok = fail = 0
        status = await msg.reply_text("⏳ পাঠানো হচ্ছে...")
        for uid in list(db["users"]):
            try: await msg.copy(uid); ok += 1
            except TelegramError: fail += 1
            await asyncio.sleep(0.05)
        await status.edit_text(f"📣 Broadcast শেষ\n✅ সফল: {ok}\n❌ ব্যর্থ: {fail}")
    ctx.user_data.pop("state", None)

async def on_message(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if is_admin(update.effective_user.id): await admin_message(update, ctx)
    else: await user_message(update, ctx)

# ---------- Render/Koyeb এর জন্য ছোট ওয়েব সার্ভার ----------
class Ping(BaseHTTPRequestHandler):
    def do_GET(self): self.send_response(200); self.end_headers(); self.wfile.write(b"OK")
    def log_message(self, *a): pass

def keep_alive():
    port = int(os.getenv("PORT", "8080"))
    threading.Thread(target=HTTPServer(("0.0.0.0", port), Ping).serve_forever, daemon=True).start()

def main():
    if not TOKEN: raise SystemExit("BOT_TOKEN সেট করুন")
    keep_alive()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start, filters.ChatType.PRIVATE))
    app.add_handler(CommandHandler("admin", admin_cmd, filters.ChatType.PRIVATE))
    app.add_handler(CallbackQueryHandler(verify_cb, pattern="^verify$"))
    app.add_handler(CallbackQueryHandler(admin_cb, pattern="^adm:"))
    app.add_handler(ChatJoinRequestHandler(join_request))
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & ~filters.COMMAND & ~filters.StatusUpdate.ALL, on_message))
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
