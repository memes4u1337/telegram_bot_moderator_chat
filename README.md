# telegram_bot_moderator_chat

A powerful Telegram chat moderation bot with MySQL support, admin system, broadcasts, and automatic anti-spam tools.

📌 Features

🔐 Admin System (Internal)

The first user who interacts with the bot becomes the main admin.

Admins are stored in MySQL (is_admin = 1).

Only bot-admins can use:

/warn

/ban

/mute

/setadmin

/broadcast

and other moderation commands.

Telegram chat admins ≠ Bot-admins.
Bot admins are controlled only through the bot and stored in the database.

🛡 Moderation Tools
⚠ Warnings System (/warn)

Reply to a user's message:

/warn


Or warn via:

/warn <user_id> [reason]
/warn @username [reason]


Warnings are stored in the MySQL warns table.

After 3 warnings, the user gets auto-muted for 1 hour (configurable).

🔇 Mute (/mute)

Mute a user:

By reply:

/mute


Or:

/mute <user_id>
/mute @username

🔊 Unmute (/unmute)

Restore permissions:

/unmute (reply)


or

/unmute <user_id> / @username

🔨 Ban / Unban (/ban, /unban)

Ban user:

/ban (reply)
/ban <user_id>
/ban @username


Unban user:

/unban <user_id>


⚠ Important:
Muting and banning require a supergroup (Telegram restriction).
Convert your group:
➡ Group Settings → Convert to Supergroup.

🗣 Auto-Moderation (Anti-Swear Filter)

Detects bad words from a configurable list.

Deletes the message.

Warns the user:

⚠ Please avoid using bad language.


Admins are ignored by the filter.

👋 Welcome Messages

When a new user joins:

👋 Welcome, <Full Name>!


User is added to the MySQL users table automatically.

📤 Broadcast System
/broadcast <text>

Send a message to every user who ever interacted with the bot.
Only works in private chat and only for admins.

The bot will:

Send a message to each user

📚 Commands

🔧 General

Command	Description
/start	Introduction message, registers user
/help	Full command list
/id	Shows your ID and chat ID
/admins	Shows list of bot admins

🔐 Admin-only Commands

Command	Description
/setadmin	Make user a bot admin
/warn	Add warning to user
/ban	Ban user from chat
/unban	Unban user
/mute	Mute user
/unmute	Unmute user
/broadcast	Send message to all bot users

📘 Notes & Requirements

Bot must be admin of the chat.

For muting/banning, the chat must be a supergroup.

All outgoing bot messages automatically append:

code: @memes4u1337

🎯 Future Extensions (optional)

Want more features? The bot can be expanded with:

Anti-spam (message frequency control)

Anti-flood system

Inline admin panel

Manual unban list

Custom log channels

Rate-limited slow mode

Automod rules (links, media, stickers, forwards)

Just ask — and it can be added.

❤️ Credits
code: @memes4u1337
