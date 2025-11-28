import os
import time
import asyncio
from typing import Optional, List, Tuple

import pymysql
from dotenv import load_dotenv

from aiogram import Bot, Dispatcher
from aiogram.types import (
    Message,
    ChatPermissions,
    BotCommand,
)
from aiogram.filters import Command, CommandStart

# ===============================
# Загрузка конфигурации из .env
# ===============================
load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
DB_HOST = os.getenv("DB_HOST")
DB_USER = os.getenv("DB_USER")
DB_PASS = os.getenv("DB_PASS")
DB_NAME = os.getenv("DB_NAME")

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN не найден в .env")

if not all([DB_HOST, DB_USER, DB_PASS, DB_NAME]):
    raise RuntimeError("Проверь DB_HOST, DB_USER, DB_PASS, DB_NAME в .env")

# ===============================
# Настройки модерации
# ===============================

BAD_WORDS = ["хуесос", "хуйня", "пидор", "блядь"]  # дополняй по вкусу
MAX_WARNS = 3           # сколько варнов до автомута
MUTE_SECONDS = 60 * 60  # время мута (1 час)

# ===============================
# Работа с БД (MySQL)
# ===============================

def get_connection():
    return pymysql.connect(
        host=DB_HOST,
        user=DB_USER,
        password=DB_PASS,
        database=DB_NAME,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
    )


def init_db():
    """Создание таблиц, если их нет."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS `users` (
                    `id` INT NOT NULL AUTO_INCREMENT,
                    `telegram_id` BIGINT NOT NULL UNIQUE,
                    `username` VARCHAR(255) DEFAULT NULL,
                    `first_name` VARCHAR(255) DEFAULT NULL,
                    `last_name` VARCHAR(255) DEFAULT NULL,
                    `is_admin` TINYINT(1) NOT NULL DEFAULT 0,
                    `created_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (`id`)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS `warns` (
                    `id` INT NOT NULL AUTO_INCREMENT,
                    `user_id` INT NOT NULL,
                    `chat_id` BIGINT NOT NULL,
                    `reason` VARCHAR(255) DEFAULT NULL,
                    `created_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (`id`),
                    INDEX `idx_warns_user_id` (`user_id`),
                    CONSTRAINT `fk_warns_user_id`
                      FOREIGN KEY (`user_id`) REFERENCES `users` (`id`)
                      ON DELETE CASCADE
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
                """
            )
        conn.commit()
    finally:
        conn.close()


def get_user_id_and_maybe_create(
    tg_id: int,
    username: Optional[str],
    first_name: Optional[str],
    last_name: Optional[str],
) -> int:
    """
    Возвращает внутренний id из таблицы users.
    Если юзера нет — создаёт. Первый пользователь становится админом.
    """
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM users WHERE telegram_id = %s",
                (tg_id,),
            )
            row = cur.fetchone()
            if row:
                user_id = row["id"]
                cur.execute(
                    """
                    UPDATE users
                    SET username = %s, first_name = %s, last_name = %s
                    WHERE id = %s
                    """,
                    (username, first_name, last_name, user_id),
                )
                conn.commit()
                return user_id

            # Проверяем, есть ли уже админы
            cur.execute("SELECT COUNT(*) AS cnt FROM users WHERE is_admin = 1")
            cnt_admins = cur.fetchone()["cnt"]
            is_admin = 1 if cnt_admins == 0 else 0  # первый юзер — админ

            cur.execute(
                """
                INSERT INTO users (telegram_id, username, first_name, last_name, is_admin)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (tg_id, username, first_name, last_name, is_admin),
            )
            conn.commit()
            return cur.lastrowid
    finally:
        conn.close()


def is_admin(tg_id: int) -> bool:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT is_admin FROM users WHERE telegram_id = %s",
                (tg_id,),
            )
            row = cur.fetchone()
            if not row:
                return False
            return bool(row["is_admin"])
    finally:
        conn.close()


def set_admin(tg_id: int, value: bool):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE users
                SET is_admin = %s
                WHERE telegram_id = %s
                """,
                (1 if value else 0, tg_id),
            )
        conn.commit()
    finally:
        conn.close()


def get_all_users_ids() -> List[int]:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT telegram_id FROM users")
            rows = cur.fetchall()
            return [r["telegram_id"] for r in rows]
    finally:
        conn.close()


def add_warn(user_id: int, chat_id: int, reason: Optional[str] = None) -> int:
    """Добавить варн и вернуть текущее количество варнов."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO warns (user_id, chat_id, reason)
                VALUES (%s, %s, %s)
                """,
                (user_id, chat_id, reason),
            )
            cur.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM warns
                WHERE user_id = %s AND chat_id = %s
                """,
                (user_id, chat_id),
            )
            cnt = cur.fetchone()["cnt"]
        conn.commit()
        return cnt
    finally:
        conn.close()


def get_user_by_username(username: str) -> Optional[dict]:
    """Вернуть юзера из БД по username (без @)."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, telegram_id, username, first_name, last_name, is_admin
                FROM users
                WHERE username = %s
                LIMIT 1
                """,
                (username,),
            )
            return cur.fetchone()
    finally:
        conn.close()


# ===============================
# Настройка бота
# ===============================

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

FOOTER = "\n\ncode: @memes4u1337"


def fmt(text: str) -> str:

    if FOOTER.strip() in text:
        return text
    return f"{text}{FOOTER}"


async def setup_bot_commands():
    commands = [
        BotCommand(command="start", description="Начать работу с ботом"),
        BotCommand(command="help", description="Список команд"),
        BotCommand(command="id", description="Показать ID чата/пользователя"),
        BotCommand(command="warn", description="Выдать предупреждение"),
        BotCommand(command="ban", description="Забанить пользователя"),
        BotCommand(command="unban", description="Разбанить пользователя"),
        BotCommand(command="mute", description="Замьютить пользователя"),
        BotCommand(command="unmute", description="Снять мут"),
        BotCommand(command="broadcast", description="Рассылка всем пользователям"),
        BotCommand(command="setadmin", description="Сделать юзера админом"),
        BotCommand(command="admins", description="Список админов"),
    ]
    await bot.set_my_commands(commands)


def user_to_str(u) -> str:
    return f"{u.full_name} (@{u.username}) [id={u.id}]"


# ===============================
# цель команды
# ===============================

async def resolve_target_from_command(message: Message) -> Tuple[Optional[int], Optional[str]]:
    """
    Возвращает (telegram_id, error_message).
    Если что-то не так — (None, "текст ошибки").
    """

    # 1) Если есть реплай — всегда берём его как цель
    if message.reply_to_message and message.reply_to_message.from_user:
        return message.reply_to_message.from_user.id, None

    # 2) Если реплая нет — ждём аргумент
    if not message.text:
        return None, (
            "Команда без аргумента.\n"
            "Использование:\n"
            "• ответь на сообщение пользователя и напиши /команда\n"
            "• или: /команда <user_id | @username>"
        )

    parts = message.text.split()
    if len(parts) < 2:
        return None, (
            "Использование:\n"
            "• ответь на сообщение пользователя и напиши /команда\n"
            "• или: /команда <user_id | @username>"
        )

    arg = parts[1]

    # 3) Если @username
    if arg.startswith("@"):
        username = arg[1:]
        row = get_user_by_username(username)
        if not row:
            return None, (
                f"Пользователь @{username} не найден в базе.\n"
                "Он должен сначала что-то написать в чате или боту."
            )
        return int(row["telegram_id"]), None

    # 4) Если это число (user_id)
    try:
        uid = int(arg)
        return uid, None
    except ValueError:
        return None, "user_id должен быть числом или @username."


# ===============================
# Команды
# ===============================

@dp.message(CommandStart())
async def cmd_start(message: Message):
    u = message.from_user

    # тихо сохраняем юзера в бд
    get_user_id_and_maybe_create(
        tg_id=u.id,
        username=u.username,
        first_name=u.first_name,
        last_name=u.last_name,
    )

    if message.chat.type == "private":
        text = (
            "Привет! 👋\n\n"
            "Я модерационный бот.\n\n"
            "Функции:\n"
            "• варны, муты, баны\n"
            "• автоудаление мата\n"
            "• рассылка от админов\n\n"
            "Добавь меня в группу, дай права админа и используй /help."
        )
    else:
        text = "Бот активен в этом чате. Используй /help, чтобы увидеть команды."

    await message.answer(fmt(text))


@dp.message(Command("help"))
async def cmd_help(message: Message):
    text = (
        "📖 Команды бота:\n\n"
        "Общие:\n"
        "  /start – запуск и инфо\n"
        "  /help – это сообщение\n"
        "  /id – показать ID чата и пользователя\n\n"
        "Модерация (только админы бота):\n"
        f"  /warn (реплаем) или /warn <user_id | @username> [причина]\n"
        f"  /ban (реплаем) или /ban <user_id | @username>\n"
        "  /unban <user_id> – разбан пользователя\n"
        f"  /mute (реплаем) или /mute <user_id | @username>\n"
        f"  /unmute (реплаем) или /unmute <user_id | @username>\n"
        f"  /setadmin (реплаем) или /setadmin <user_id | @username>\n"
        "  /admins – список админов бота\n\n"
        "Рассылка:\n"
        "  /broadcast <текст> (только в ЛС и только админ) – отправить всем пользователям.\n"
    )
    await message.answer(fmt(text))


@dp.message(Command("id"))
async def cmd_id(message: Message):
    text = (
        f"👤 Твой ID: <code>{message.from_user.id}</code>\n"
        f"💬 ID чата: <code>{message.chat.id}</code>"
    )
    await message.answer(fmt(text), parse_mode="HTML")


@dp.message(Command("setadmin"))
async def cmd_setadmin(message: Message):
    if not is_admin(message.from_user.id):
        return await message.reply(fmt("⛔ Эта команда только для админов бота."))

    target_id, err = await resolve_target_from_command(message)
    if err:
        return await message.reply(fmt("⚠️ " + err))

    set_admin(target_id, True)
    await message.reply(fmt(f"✅ Пользователь id={target_id} теперь админ бота."))


@dp.message(Command("admins"))
async def cmd_admins(message: Message):
    conn = get_connection()
    admins = []
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT telegram_id, username, first_name, last_name FROM users WHERE is_admin = 1")
            rows = cur.fetchall()
            for r in rows:
                name = r["first_name"] or ""
                if r["last_name"]:
                    name += f" {r['last_name']}"
                uname = f"@{r['username']}" if r["username"] else ""
                admins.append(f"{name} {uname} (id={r['telegram_id']})")
    finally:
        conn.close()

    if not admins:
        await message.answer(fmt("Админов бота пока нет."))
    else:
        await message.answer(fmt("👑 Админы бота:\n\n" + "\n".join(f"• {a}" for a in admins)))


@dp.message(Command("warn"))
async def cmd_warn(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return

    if not is_admin(message.from_user.id):
        return await message.reply(fmt("⛔ Только админ бота может выдавать предупреждения."))

    target_id, err = await resolve_target_from_command(message)
    if err:
        return await message.reply(fmt("⚠️ " + err))

    # достанем юзера из API, если можем
    try:
        target_user = (await bot.get_chat_member(message.chat.id, target_id)).user
    except Exception:
        target_user = None

    # в БД тоже создадим/обновим
    if target_user:
        db_user_id = get_user_id_and_maybe_create(
            tg_id=target_user.id,
            username=target_user.username,
            first_name=target_user.first_name,
            last_name=target_user.last_name,
        )
    else:
        db_user_id = get_user_id_and_maybe_create(
            tg_id=target_id,
            username=None,
            first_name=None,
            last_name=None,
        )

    # всё после первого аргумента
    parts = message.text.split(maxsplit=2)
    reason = None
    if len(parts) >= 3:
        reason = parts[2]

    warns_count = add_warn(db_user_id, message.chat.id, reason)

    if target_user:
        target_str = user_to_str(target_user)
    else:
        target_str = f"id={target_id}"

    if warns_count >= MAX_WARNS:
        until_date = int(time.time()) + MUTE_SECONDS
        permissions = ChatPermissions(
            can_send_messages=False,
            can_send_media_messages=False,
            can_send_other_messages=False,
            can_add_web_page_previews=False,
        )
        try:
            await bot.restrict_chat_member(
                chat_id=message.chat.id,
                user_id=target_id,
                permissions=permissions,
                until_date=until_date,
            )
            await message.reply(fmt(
                f"🚫 {target_str} получил(а) {warns_count}-е предупреждение и был(а) временно замьючен(а)."
            ))
        except Exception as e:
            await message.reply(fmt(f"⚠️ Варн выдан, но не удалось замьютить: {e}"))
    else:
        await message.reply(fmt(
            f"⚠️ {target_str} получил(а) предупреждение. Всего варнов: {warns_count}/{MAX_WARNS}"
        ))


@dp.message(Command("ban"))
async def cmd_ban(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return

    if not is_admin(message.from_user.id):
        return await message.reply(fmt("⛔ Только админ бота может банить."))

    target_id, err = await resolve_target_from_command(message)
    if err:
        return await message.reply(fmt("⚠️ " + err))

    try:
        await bot.ban_chat_member(chat_id=message.chat.id, user_id=target_id)
        await message.reply(fmt(f"🔨 Пользователь id={target_id} забанен в этом чате."))
    except Exception as e:
        await message.reply(fmt(f"⚠️ Не удалось забанить: {e}"))


@dp.message(Command("unban"))
async def cmd_unban(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return

    if not is_admin(message.from_user.id):
        return await message.reply(fmt("⛔ Только админ бота может разбанивать."))

    parts = message.text.split()
    if len(parts) < 2:
        return await message.reply(fmt("⚠️ Использование: /unban <user_id>"))

    try:
        user_id = int(parts[1])
    except ValueError:
        return await message.reply(fmt("⚠️ user_id должен быть числом."))

    try:
        await bot.unban_chat_member(chat_id=message.chat.id, user_id=user_id)
        await message.reply(fmt(f"✅ Пользователь c id={user_id} разбанен."))
    except Exception as e:
        await message.reply(fmt(f"⚠️ Не удалось разбанить: {e}"))


@dp.message(Command("mute"))
async def cmd_mute(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return

    if not is_admin(message.from_user.id):
        return await message.reply(fmt("⛔ Только админ бота может мутить."))

    target_id, err = await resolve_target_from_command(message)
    if err:
        return await message.reply(fmt("⚠️ " + err))

    until_date = int(time.time()) + MUTE_SECONDS
    permissions = ChatPermissions(
        can_send_messages=False,
        can_send_media_messages=False,
        can_send_other_messages=False,
        can_add_web_page_previews=False,
    )
    try:
        await bot.restrict_chat_member(
            chat_id=message.chat.id,
            user_id=target_id,
            permissions=permissions,
            until_date=until_date,
        )
        await message.reply(fmt(f"🔇 Пользователь id={target_id} замьючен."))
    except Exception as e:
        await message.reply(fmt(f"⚠️ Не удалось замьютить: {e}"))


@dp.message(Command("unmute"))
async def cmd_unmute(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return

    if not is_admin(message.from_user.id):
        return await message.reply(fmt("⛔ Только админ бота может размьючивать."))

    target_id, err = await resolve_target_from_command(message)
    if err:
        return await message.reply(fmt("⚠️ " + err))

    permissions = ChatPermissions(
        can_send_messages=True,
        can_send_media_messages=True,
        can_send_other_messages=True,
        can_add_web_page_previews=True,
    )
    try:
        await bot.restrict_chat_member(
            chat_id=message.chat.id,
            user_id=target_id,
            permissions=permissions,
        )
        await message.reply(fmt(f"🔊 Пользователь id={target_id} размьючен."))
    except Exception as e:
        await message.reply(fmt(f"⚠️ Не удалось размьютить: {e}"))


@dp.message(Command("broadcast"))
async def cmd_broadcast(message: Message):
    """Рассылка по всем пользователям (только для админов бота и только в ЛС)."""
    if message.chat.type != "private":
        return

    if not is_admin(message.from_user.id):
        return await message.reply(fmt("⛔ Только админ бота может делать рассылку."))

    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        return await message.reply(fmt("⚠️ Использование: /broadcast <текст>"))

    text = parts[1]
    user_ids = get_all_users_ids()
    ok = 0
    fail = 0

    await message.reply(fmt(f"📨 Начинаю рассылку {len(user_ids)} пользователям..."))

    for uid in user_ids:
        try:
            await bot.send_message(uid, fmt(text))
            ok += 1
            await asyncio.sleep(0.05)
        except Exception:
            fail += 1

    await message.answer(fmt(f"✅ Отправлено: {ok}, ❌ не доставлено: {fail}"))


# ===============================
# Авто-модерация сообщений
# ===============================

@dp.message()
async def auto_moderation(message: Message):
    # интересуют только группы/супергруппы
    if message.chat.type not in ("group", "supergroup"):
        return

    # Приветствие новых участников
    if message.new_chat_members:
        for u in message.new_chat_members:
            get_user_id_and_maybe_create(
                tg_id=u.id,
                username=u.username,
                first_name=u.first_name,
                last_name=u.last_name,
            )
            await message.answer(fmt(f"👋 Добро пожаловать, {u.full_name}!"))
        return

    # Сохраняем автора
    u = message.from_user
    get_user_id_and_maybe_create(
        tg_id=u.id,
        username=u.username,
        first_name=u.first_name,
        last_name=u.last_name,
    )

    if not message.text:
        return

    text_lower = message.text.lower()
    for bad in BAD_WORDS:
        if bad in text_lower:
            if is_admin(u.id):
                return
            try:
                await message.delete()
            except Exception:
                pass
            await bot.send_message(
                chat_id=message.chat.id,
                text=fmt(f"⚠️ {user_to_str(u)}, без мата, пожалуйста."),
            )
            break


# ===============================
# Запуск бота
# ===============================

async def main():
    init_db()
    await setup_bot_commands()
    print("Бот запущен.")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
