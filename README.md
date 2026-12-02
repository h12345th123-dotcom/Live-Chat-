# TH Security & Admin Bot — v2

## Included
- Private-channel verification gate with Join + Verify buttons.
- Welcome message with the user's Telegram profile photo (when available).
- Main menu: Add Group, Add Channel, Bot Usage, 24/7 Support.
- Add Group opens Telegram's group picker; the bot records groups where it is added.
- Add Channel instructions; channels are used only for automatic join-request approval.
- Private `/allmention` wizard: enter announcement → choose a registered group where you are admin → choose random emoji, Telegram name, or username.
- Five tracked members per mention message; `/stopmention` stops your active mention.
- Group `/bots` settings: link deletion, join approval, custom phrase deletion, phrase management.
- Link deletion with no public notice; third link strike alerts group admins and configured owners privately.
- Owner `/admin` panel: set verification channel/text/button label, welcome text, support URL, four main-menu button labels, user broadcast, group broadcast.
- SQLite persistence.

## Setup
1. Create bot with @BotFather.
2. Copy `.env.example` to `.env`, set `BOT_TOKEN` and `OWNER_IDS`.
3. Install: `pip install -r requirements.txt`
4. Run: `python bot.py`

## Telegram setup
- BotFather `/setprivacy` → Disable, then re-add bot if needed for group message tracking.
- Group: promote bot with Delete Messages and Pin Messages rights if using moderation/announcements.
- Channel: promote bot with Invite Users / Manage Join Requests right to approve join requests.
- Verification channel: bot must be admin there to reliably check each user's membership.
- Every admin must open the bot and press Start to receive private violation alerts.

## Important API limitations
- Telegram Bot API does not let a bot enumerate every group/channel where a person is an admin. This bot lists groups it has already observed being added to; it verifies the selecting user is currently an admin before mention/settings actions. Channel adding requires the user to add/promote the bot in channel settings.
- Telegram does not expose a complete list of all group members. Mention can only cover tracked members (members whose updates/messages the bot has seen). A complete mention of all 168 historical members cannot be guaranteed.
- Bots cannot initiate private chats: a user must press Start before receiving private bot messages.
- Telegram Bot API does not offer a general per-inline-button colour setting. Button labels can be customized; button appearance follows the user's Telegram theme.
- Channel function is limited to approving join requests; it does not moderate channel posts.
- Broadcast reaches only users who have started the bot and groups where the bot remains present; blocked users/chats may fail.
- Hosting on GitHub alone does not execute the bot. Deploy the worker on Railway or another Python worker host. Ensure persistent storage for SQLite or use a persistent database.
\n\n**Button colours:** Telegram Bot API does not expose a general API for changing reply/inline keyboard button colours. The panel supports changing button names; Telegram client theme controls appearance.\n