import os
import sqlite3
import asyncio
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, executor, types
from aiogram.types import (
    ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton
)

# ===================== НАСТРОЙКИ =====================

# Токен бота
API_TOKEN = os.getenv("TG_BOT_TOKEN") or "8588617930:AAGFAFpGbH97cfJ9az0eke_4NoLGgCpnnBk"

# ID админа для получения заявок
ADMIN_CHAT_ID = int(os.getenv("ADMIN_CHAT_ID") or 8321725839)

# Кошельки для оплаты
WALLET_BEP20 = "0xD6D279f3dfaD6F8585d407334Cd10Ad2D2c7594d"
WALLET_TRC20 = "TJcyhJdGj6p5z88Mn5XogZRNHsBe8Dehur"

# Ссылки на комьюнити
LINK_CHANNEL = "https://t.me/SimpleTrade_community"
LINK_CHAT = "https://t.me/+XVL3XfsJeFc3ZmVi"

# Путь к базе данных
DB_PATH = "subscriptions.db"

# Тарифы (можно потом изменить цены/логики)
TARIFFS = {
    "1m":  {"name": "1 месяц",   "months": 1,  "price_usd": 100},
    "3m":  {"name": "3 месяца",  "months": 3,  "price_usd": 270},
    "6m":  {"name": "6 месяцев", "months": 6,  "price_usd": 480},
    "12m": {"name": "12 месяцев","months": 12, "price_usd": 840},
    "life":{"name": "Навсегда",  "months": 9999, "price_usd": 1500},
}

# Простейшее хранилище для "текущего шага" пользователя
USER_PAYMENT_STATE = {}  # user_id -> {"tariff_code": str, "status": "waiting_data"|...}

bot = Bot(token=API_TOKEN)
dp = Dispatcher(bot)


# ===================== РАБОТА С БАЗОЙ ДАННЫХ =====================

def init_db():
    """Инициализация базы данных SQLite"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Создаем таблицу подписок
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS subscriptions (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            tradingview_nick TEXT,
            contact TEXT,
            tariff_code TEXT,
            start_date TEXT,
            end_date TEXT,
            status TEXT,
            payment_data TEXT,
            notification_7d INTEGER DEFAULT 0,
            notification_3d INTEGER DEFAULT 0,
            notification_24h INTEGER DEFAULT 0,
            notification_expired INTEGER DEFAULT 0
        )
    ''')
    
    # Создаем таблицу заявок на оплату
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS payment_requests (
            payment_id TEXT PRIMARY KEY,
            user_id INTEGER,
            username TEXT,
            tariff_code TEXT,
            payment_data TEXT,
            status TEXT,
            created_at TEXT
        )
    ''')
    
    conn.commit()
    conn.close()


def create_payment_request(payment_id, user_id, username, tariff_code, payment_data):
    """Создание заявки на оплату"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute('''
        INSERT INTO payment_requests (payment_id, user_id, username, tariff_code, payment_data, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (payment_id, user_id, username, tariff_code, payment_data, "pending", datetime.now().isoformat()))
    
    conn.commit()
    conn.close()


def get_payment_request(payment_id):
    """Получение заявки на оплату"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute('SELECT * FROM payment_requests WHERE payment_id = ?', (payment_id,))
    result = cursor.fetchone()
    
    conn.close()
    return result


def update_payment_request_status(payment_id, status):
    """Обновление статуса заявки"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute('UPDATE payment_requests SET status = ? WHERE payment_id = ?', (status, payment_id))
    
    conn.commit()
    conn.close()


def activate_subscription(user_id, username, tariff_code, payment_data, tradingview_nick="", contact=""):
    """Активация подписки пользователя"""
    tariff = TARIFFS.get(tariff_code)
    if not tariff:
        return False
    
    start_date = datetime.now()
    
    # Для "навсегда" ставим очень большой срок
    if tariff_code == "life":
        end_date = start_date + timedelta(days=365 * 100)
    else:
        end_date = start_date + timedelta(days=30 * tariff["months"])
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Проверяем, есть ли уже подписка
    cursor.execute('SELECT user_id FROM subscriptions WHERE user_id = ?', (user_id,))
    exists = cursor.fetchone()
    
    if exists:
        # Обновляем существующую подписку
        cursor.execute('''
            UPDATE subscriptions 
            SET tariff_code = ?, start_date = ?, end_date = ?, status = ?,
                notification_7d = 0, notification_3d = 0, notification_24h = 0, notification_expired = 0,
                tradingview_nick = ?, contact = ?, payment_data = ?
            WHERE user_id = ?
        ''', (tariff_code, start_date.isoformat(), end_date.isoformat(), "active",
              tradingview_nick, contact, payment_data, user_id))
    else:
        # Создаем новую подписку
        cursor.execute('''
            INSERT INTO subscriptions 
            (user_id, username, tariff_code, start_date, end_date, status, payment_data, 
             tradingview_nick, contact, notification_7d, notification_3d, notification_24h, notification_expired)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, 0)
        ''', (user_id, username, tariff_code, start_date.isoformat(), end_date.isoformat(), 
              "active", payment_data, tradingview_nick, contact))
    
    conn.commit()
    conn.close()
    
    return True


def get_subscription(user_id):
    """Получение подписки пользователя"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute('SELECT * FROM subscriptions WHERE user_id = ?', (user_id,))
    result = cursor.fetchone()
    
    conn.close()
    return result


def get_all_active_subscriptions():
    """Получение всех активных подписок"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute('SELECT * FROM subscriptions WHERE status = "active"')
    results = cursor.fetchall()
    
    conn.close()
    return results


def update_subscription_status(user_id, status):
    """Обновление статуса подписки"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute('UPDATE subscriptions SET status = ? WHERE user_id = ?', (status, user_id))
    
    conn.commit()
    conn.close()


def update_notification_flag(user_id, notification_type):
    """Обновление флага отправленного уведомления"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute(f'UPDATE subscriptions SET {notification_type} = 1 WHERE user_id = ?', (user_id,))
    
    conn.commit()
    conn.close()


def format_time_remaining(end_date):
    """Форматирование оставшегося времени до истечения подписки"""
    now = datetime.now()
    remaining = end_date - now
    
    if remaining.total_seconds() <= 0:
        return "⚠️ Подписка истекла"
    
    days = remaining.days
    hours = remaining.seconds // 3600
    minutes = (remaining.seconds % 3600) // 60
    
    if days > 0:
        return f"⏳ Осталось: {days} дн. {hours} ч. {minutes} мин."
    elif hours > 0:
        return f"⏳ Осталось: {hours} ч. {minutes} мин."
    else:
        return f"⏳ Осталось: {minutes} мин."


# ===================== ГЛАВНОЕ МЕНЮ =====================

def main_menu():
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(
        KeyboardButton("🧠 Об индикаторе"),
        KeyboardButton("🎓 Обучение и платформа"),
    )
    kb.add(
        KeyboardButton("💳 Тарифы и оплата"),
        KeyboardButton("✅ Проверить оплату"),
    )
    kb.add(
        KeyboardButton("👤 Моя подписка"),
        KeyboardButton("🌐 Ссылки и комьюнити"),
    )
    kb.add(
        KeyboardButton("❓ FAQ и риски"),
    )
    return kb


# ===================== КОМАНДЫ =====================

@dp.message_handler(commands=["start"])
async def cmd_start(message: types.Message):
    text = (
        "Привет! 👋\n\n"
        "Ты в официальном боте *SimpleTrade* — образовательной платформы для трейдеров "
        "и индикатора *Whale Trend & Liquidity Analyzer*.\n\n"
        "Здесь ты можешь:\n"
        "• Узнать, как работает наш индикатор\n"
        "• Посмотреть обучение и платформу\n"
        "• Оформить подписку на индикатор\n"
        "• Оплатить в криптовалюте\n"
        "• Получить ссылки на сайт и комьюнити\n\n"
        "Выбери раздел в меню ниже 👇"
    )
    await message.answer(text, reply_markup=main_menu(), parse_mode="Markdown")


@dp.message_handler(commands=["buy"])
async def cmd_buy(message: types.Message):
    await show_tariffs(message)


@dp.message_handler(commands=["status"])
async def cmd_status(message: types.Message):
    await my_subscription(message)


# ===================== РАЗДЕЛЫ МЕНЮ =====================

@dp.message_handler(lambda m: m.text == "🧠 Об индикаторе")
async def about_indicator(message: types.Message):
    text = (
        "🧠 *Whale Trend & Liquidity Analyzer*\n\n"
        "Профессиональный индикатор для анализа трендов и ликвидности крупных игроков (китов) "
        "на рынке криптовалют.\n\n"
        "Что он даёт:\n"
        "• 🎯 Точные сигналы на вход и выход из позиции\n"
        "• 🤖 Автоматический анализ рынка 24/7 — индикатор ищет лучшие точки входа за тебя\n"
        "• ⚙️ Быстрая настройка — установка на TradingView за несколько минут\n"
        "• 📊 Наглядная визуализация — сигналы BUY/SELL, уровни стоп-лосса и тейк-профита "
        "прямо на графике\n"
        "• 👥 Поддержка — помощь по настройке и разбор сделок в закрытом чате\n\n"
        "Как работает индикатор:\n"
        "1️⃣ Анализирует объемы, тренды, уровни поддержки/сопротивления и волатильность\n"
        "2️⃣ На основе алгоритмов формирует сигналы на покупку/продажу\n"
        "3️⃣ Отображает сигналы и уровни на графике TradingView, делая торговлю простой и понятной\n\n"
        "🔗 Открыть индикатор на TradingView:\n"
        "https://ru.tradingview.com/script/7nHgOSZj-whale-trend-liquidity-analyzer/\n\n"
        "Чтобы получить доступ к индикатору, оформи подписку в разделе «💳 Тарифы и оплата»."
    )
    await message.answer(text, parse_mode="Markdown")


@dp.message_handler(lambda m: m.text == "🎓 Обучение и платформа")
async def about_platform(message: types.Message):
    text = (
        "🎓 *SimpleTrade — образовательная платформа для трейдеров*\n\n"
        "Мы помогаем новичкам и действующим трейдерам:\n"
        "• Освоить криптотрейдинг без сложной теории\n"
        "• Безопасно зарегистрироваться на лучших криптобиржах\n"
        "• Освоить работу с нашим индикатором и инструментами\n\n"
        "Что ты получаешь:\n"
        "• 📚 Обучение — пошаговые инструкции по регистрации и работе на биржах\n"
        "• 🧮 Калькуляторы — расчёт объёмов, рисков и прибыли\n"
        "• 📈 Графики — реальные графики с TradingView и нашим индикатором\n"
        "• 📘 Базу знаний — FAQ, глоссарий и полезные материалы по трейдингу\n"
        "• 👥 Комьюнити — чат трейдеров в Telegram и Discord (основной фокус — Telegram)\n"
        "• 📊 Статистику — реальные результаты и аналитика комьюнити\n\n"
        "Как проходит обучение:\n"
        "1️⃣ Регистрация на бирже по нашим инструкциям\n"
        "2️⃣ Изучение базовых материалов и базы знаний\n"
        "3️⃣ Практика с индикатором на графиках TradingView\n"
        "4️⃣ Поддержка и разбор сделок внутри комьюнити\n\n"
        "Начать можно с депозита *$50–100*, а базовые навыки реально освоить за *2–3 недели*.\n\n"
        "🌍 Сайт: https://simpletrade.abacusai.app/"
    )
    await message.answer(text, parse_mode="Markdown")


@dp.message_handler(lambda m: m.text == "💳 Тарифы и оплата")
async def tariffs_btn(message: types.Message):
    await show_tariffs(message)


async def show_tariffs(message_or_call):
    text_lines = [
        "💳 *Тарифы на индикатор Whale Trend & Liquidity Analyzer*\n",
        "Стоимость подписки — *от 100$ в месяц*.\n",
        "Доступные варианты:"
    ]
    for code, t in TARIFFS.items():
        text_lines.append(f"• {t['name']} — от {t['price_usd']}$")
    text_lines.append("\nОплата принимается в криптовалюте (USDT).")
    text_lines.append("👉 Выбери нужный срок, чтобы получить реквизиты для оплаты 👇")

    kb = InlineKeyboardMarkup()
    for code, t in TARIFFS.items():
        kb.add(InlineKeyboardButton(t["name"], callback_data=f"tariff:{code}"))

    if isinstance(message_or_call, types.Message):
        await message_or_call.answer("\n".join(text_lines), reply_markup=kb, parse_mode="Markdown")
    else:
        await message_or_call.message.edit_text("\n".join(text_lines), reply_markup=kb, parse_mode="Markdown")


@dp.message_handler(lambda m: m.text == "🌐 Ссылки и комьюнити")
async def links(message: types.Message):
    text = (
        "🌐 *Полезные ссылки SimpleTrade*\n\n"
        "🌍 Сайт:\n"
        "https://simpletrade.abacusai.app/\n\n"
        "📈 Индикатор на TradingView:\n"
        "https://ru.tradingview.com/script/7nHgOSZj-whale-trend-liquidity-analyzer/\n\n"
        "💬 Наше комьюнити:\n"
    )
    
    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(
        InlineKeyboardButton("📢 Канал SimpleTrade", url=LINK_CHANNEL),
        InlineKeyboardButton("💬 Чат комьюнити", url=LINK_CHAT),
    )
    
    await message.answer(text, reply_markup=kb, parse_mode="Markdown")


@dp.message_handler(lambda m: m.text == "❓ FAQ и риски")
async def faq(message: types.Message):
    text = (
        "❓ *FAQ — Частые вопросы*\n\n"
        "*1. Сколько нужно денег, чтобы начать?*\n"
        "Многие думают, что нужны тысячи долларов. На практике начать можно с *$50–100* "
        "и постепенно наращивать депозит.\n\n"
        "*2. Нужно ли экономическое образование?*\n"
        "Нет. При нормальной мотивации базу можно освоить за *2–3 недели* с нашими материалами и индикатором.\n\n"
        "*3. Это казино и чистая удача?*\n"
        "Нет. Профессиональный трейдинг — это *анализ, стратегия и риск‑менеджмент*, а не азартная игра.\n\n"
        "*4. Нужно сидеть у монитора 24/7?*\n"
        "Можно торговать в формате свинг‑ или позиционной торговли, уделяя *1–2 часа в день*. "
        "Наш индикатор помогает экономить время на анализе.\n\n"
        "*5. Все трейдеры теряют деньги?*\n"
        "Большинство новичков действительно сливают депозит. Но те, кто учится, соблюдает стратегии "
        "и риск‑менеджмент, — могут зарабатывать стабильнее.\n\n"
        "⚠️ *Риски*\n"
        "Торговля криптовалютами связана с *высоким уровнем риска* и может привести к потере всех "
        "инвестированных средств.\n"
        "Вся информация и материалы, включая индикатор, предоставляются *исключительно в образовательных целях* "
        "и *не являются финансовым советом* или призывом к действию.\n\n"
        "Используя сервисы SimpleTrade, ты принимаешь на себя все риски, связанные с торговлей."
    )
    await message.answer(text, parse_mode="Markdown")


@dp.message_handler(lambda m: m.text == "✅ Проверить оплату")
async def check_payment(message: types.Message):
    text = (
        "🔄 Сейчас заявки на оплату проверяются администратором вручную.\n\n"
        "Если ты уже отправил(а) данные транзакции через этого бота, "
        "просто дождись подтверждения — админ свяжется с тобой.\n\n"
        "При необходимости можешь продублировать tx hash администратору или в чат комьюнити."
    )
    await message.answer(text)


@dp.message_handler(lambda m: m.text == "👤 Моя подписка")
async def my_subscription(message: types.Message):
    user_id = message.from_user.id
    sub = get_subscription(user_id)
    
    if not sub:
        text = (
            "ℹ️ У тебя пока нет активной подписки.\n\n"
            "Чтобы оформить подписку на индикатор *Whale Trend & Liquidity Analyzer*, "
            "перейди в раздел «💳 Тарифы и оплата».\n\n"
            "После оплаты администратор проверит транзакцию и активирует подписку."
        )
        await message.answer(text, parse_mode="Markdown")
        return
    
    # Распаковка данных подписки
    (user_id_db, username, tradingview_nick, contact, tariff_code, 
     start_date_str, end_date_str, status, payment_data, 
     notif_7d, notif_3d, notif_24h, notif_exp) = sub
    
    tariff = TARIFFS.get(tariff_code, {"name": "Неизвестный тариф"})
    
    # Парсим даты
    start_date = datetime.fromisoformat(start_date_str)
    end_date = datetime.fromisoformat(end_date_str)
    
    # Форматируем даты для отображения
    start_str = start_date.strftime("%d.%m.%Y")
    end_str = end_date.strftime("%d.%m.%Y")
    
    # Проверяем статус
    now = datetime.now()
    if status == "active" and end_date < now:
        status = "expired"
        update_subscription_status(user_id, "expired")
    
    # Статус-эмодзи
    if status == "active":
        status_text = "✅ *Активна*"
        time_remaining = format_time_remaining(end_date)
    else:
        status_text = "⚠️ *Истекла*"
        time_remaining = "⚠️ Подписка истекла"
    
    text = (
        "👤 *Моя подписка*\n\n"
        f"📦 Тариф: *{tariff['name']}*\n"
        f"📅 Дата начала: {start_str}\n"
        f"📅 Дата истечения: {end_str}\n\n"
        f"📊 Статус: {status_text}\n"
        f"{time_remaining}\n\n"
    )
    
    if status == "active":
        text += (
            "💡 *Совет:* Не забывай продлевать подписку заранее, чтобы не терять доступ к индикатору!\n\n"
            "Мы будем отправлять тебе уведомления о приближении срока истечения подписки."
        )
    else:
        text += (
            "⚠️ Твоя подписка истекла. Чтобы продолжить использовать индикатор, "
            "перейди в раздел «💳 Тарифы и оплата» и оформи новую подписку."
        )
    
    await message.answer(text, parse_mode="Markdown")


# ===================== ТАРИФЫ: CALLBACK-и =====================

@dp.callback_query_handler(lambda c: c.data.startswith("tariff:"))
async def choose_tariff(call: types.CallbackQuery):
    code = call.data.split(":")[1]
    t = TARIFFS.get(code)
    if not t:
        await call.answer("Тариф не найден", show_alert=True)
        return

    text = (
        f"✅ Ты выбрал тариф: *{t['name']}*\n"
        f"Сумма к оплате: *{t['price_usd']}$* (эквивалент в USDT).\n\n"
        "💰 *Реквизиты для оплаты:*\n\n"
        "*BEP-20 (BSC):*\n"
        f"`{WALLET_BEP20}`\n\n"
        "*TRC-20 (TRON):*\n"
        f"`{WALLET_TRC20}`\n\n"
        "⚠️ *Важно:*\n"
        "• Переводи точную сумму с учётом комиссии сети\n"
        "• Отправляй только в указанной сети (BEP-20 или TRC-20)\n"
        "• Кликни по адресу кошелька, чтобы скопировать его\n\n"
        "После отправки платежа:\n"
        "1️⃣ Скопируй tx hash (ID транзакции)\n"
        "2️⃣ Нажми кнопку «Я оплатил(а)» и следуй инструкции\n"
    )

    kb = InlineKeyboardMarkup()
    kb.add(
        InlineKeyboardButton("Я оплатил(а)", callback_data=f"paid:{code}"),
    )
    kb.add(
        InlineKeyboardButton("◀️ Назад к тарифам", callback_data="back_tariffs"),
    )

    await call.message.edit_text(text, parse_mode="Markdown", reply_markup=kb)
    await call.answer()


@dp.callback_query_handler(lambda c: c.data == "back_tariffs")
async def back_tariffs(call: types.CallbackQuery):
    await show_tariffs(call)
    await call.answer()


@dp.callback_query_handler(lambda c: c.data.startswith("paid:"))
async def paid_start(call: types.CallbackQuery):
    code = call.data.split(":")[1]
    t = TARIFFS.get(code)
    if not t:
        await call.answer("Тариф не найден", show_alert=True)
        return

    USER_PAYMENT_STATE[call.from_user.id] = {
        "tariff_code": code,
        "status": "waiting_data"
    }

    text = (
        f"Отлично! Ты выбрал тариф: *{t['name']}* за *{t['price_usd']}$*.\n\n"
        "Теперь отправь *одним сообщением* следующие данные:\n"
        "• Сеть (BEP-20 или TRC-20)\n"
        "• Tx hash (ID транзакции)\n"
        "• Сумму (например: 100 USDT)\n"
        "• Твой ник в TradingView\n"
        "• Контакт для связи (Telegram @ или email)\n\n"
        "Пример сообщения:\n"
        "`BEP-20, 0xa1b2c3d4..., 100 USDT, my_tradingview_nick, @mytelegram`\n\n"
        "Мы создадим заявку и отправим её админу на проверку."
    )
    await call.message.answer(text, parse_mode="Markdown")
    await call.answer("Отправь данные транзакции одним сообщением.")


# ===================== ПРИЁМ ДАННЫХ ПО ОПЛАТЕ =====================

@dp.message_handler(lambda m: m.from_user.id in USER_PAYMENT_STATE and USER_PAYMENT_STATE[m.from_user.id]["status"] == "waiting_data")
async def handle_payment_data(message: types.Message):
    user_id = message.from_user.id
    state = USER_PAYMENT_STATE.get(user_id)
    if not state:
        return

    code = state["tariff_code"]
    tariff = TARIFFS.get(code)

    raw_data = message.text.strip()
    payment_id = f"{user_id}_{message.message_id}"

    # Сохраняем заявку в БД
    username = message.from_user.username or "без username"
    create_payment_request(payment_id, user_id, username, code, raw_data)

    # Чистим состояние (для упрощения)
    del USER_PAYMENT_STATE[user_id]

    # Уведомление пользователю
    text_user = (
        "✅ Спасибо! Твоя заявка на оплату зарегистрирована и отправлена на проверку.\n\n"
        "Администратор проверит транзакцию и свяжется с тобой при необходимости.\n\n"
        "Если хочешь, можешь сохранить этот ID заявки:\n"
        f"`{payment_id}`"
    )
    await message.answer(text_user, parse_mode="Markdown")

    # Уведомление админу с кнопками подтверждения/отклонения
    username_text = f"@{message.from_user.username}" if message.from_user.username else "без username"
    
    text_admin = (
        "💳 *Новая заявка на оплату*\n\n"
        f"ID заявки: `{payment_id}`\n"
        f"Пользователь: {username_text} (ID: `{user_id}`)\n"
        f"Тариф: *{tariff['name']}* ({tariff['price_usd']}$)\n\n"
        "*Данные от пользователя:*\n"
        f"{raw_data}\n\n"
        "Проверь транзакцию в блокчейне и подтверди или отклони заявку."
    )
    
    # Кнопки для админа
    kb_admin = InlineKeyboardMarkup()
    kb_admin.add(
        InlineKeyboardButton("✅ Подтвердить", callback_data=f"approve:{payment_id}"),
        InlineKeyboardButton("❌ Отклонить", callback_data=f"reject:{payment_id}")
    )
    
    try:
        await bot.send_message(
            ADMIN_CHAT_ID,
            text_admin,
            parse_mode="Markdown",
            reply_markup=kb_admin
        )
    except Exception as e:
        print(f"Не удалось отправить сообщение админу: {e}")
        # Попробуем отправить без markdown, если была ошибка
        try:
            text_admin_plain = (
                "💳 Новая заявка на оплату\n\n"
                f"ID заявки: {payment_id}\n"
                f"Пользователь: {username_text} (ID: {user_id})\n"
                f"Тариф: {tariff['name']} ({tariff['price_usd']}$)\n\n"
                f"Данные от пользователя:\n{raw_data}\n\n"
                "Проверь транзакцию в блокчейне и подтверди или отклони заявку."
            )
            await bot.send_message(ADMIN_CHAT_ID, text_admin_plain, reply_markup=kb_admin)
        except Exception as e2:
            print(f"Повторная попытка отправки админу тоже не удалась: {e2}")


# ===================== ОБРАБОТКА КНОПОК АДМИНИСТРАТОРА =====================

@dp.callback_query_handler(lambda c: c.data.startswith("approve:"))
async def approve_payment(call: types.CallbackQuery):
    """Подтверждение заявки администратором"""
    payment_id = call.data.split(":")[1]
    
    # Получаем данные заявки
    request = get_payment_request(payment_id)
    if not request:
        await call.answer("Заявка не найдена", show_alert=True)
        return
    
    payment_id_db, user_id, username, tariff_code, payment_data, status, created_at = request
    
    if status != "pending":
        await call.answer("Эта заявка уже обработана", show_alert=True)
        return
    
    # Извлекаем TradingView ник и контакт из данных оплаты (если есть)
    parts = payment_data.split(',')
    tradingview_nick = parts[3].strip() if len(parts) > 3 else ""
    contact = parts[4].strip() if len(parts) > 4 else ""
    
    # Активируем подписку
    success = activate_subscription(user_id, username, tariff_code, payment_data, tradingview_nick, contact)
    
    if success:
        # Обновляем статус заявки
        update_payment_request_status(payment_id, "approved")
        
        # Уведомляем пользователя
        tariff = TARIFFS.get(tariff_code)
        sub = get_subscription(user_id)
        end_date = datetime.fromisoformat(sub[6])
        end_str = end_date.strftime("%d.%m.%Y")
        
        text_user = (
            "🎉 *Поздравляем!*\n\n"
            f"Твоя подписка на индикатор *Whale Trend & Liquidity Analyzer* активирована!\n\n"
            f"📦 Тариф: *{tariff['name']}*\n"
            f"📅 Действует до: {end_str}\n\n"
            "✅ Теперь ты можешь использовать индикатор на TradingView.\n\n"
            "🔗 Ссылка на индикатор:\n"
            "https://ru.tradingview.com/script/7nHgOSZj-whale-trend-liquidity-analyzer/\n\n"
            "💬 Не забудь присоединиться к нашему комьюнити, где мы разбираем сделки и делимся опытом!"
        )
        
        try:
            await bot.send_message(user_id, text_user, parse_mode="Markdown")
        except Exception as e:
            print(f"Не удалось отправить уведомление пользователю {user_id}: {e}")
        
        # Обновляем сообщение админа
        new_text = call.message.text + "\n\n✅ *Заявка подтверждена*\nПодписка активирована."
        await call.message.edit_text(new_text, parse_mode="Markdown")
        await call.answer("Заявка подтверждена, подписка активирована!")
    else:
        await call.answer("Ошибка при активации подписки", show_alert=True)


@dp.callback_query_handler(lambda c: c.data.startswith("reject:"))
async def reject_payment(call: types.CallbackQuery):
    """Отклонение заявки администратором"""
    payment_id = call.data.split(":")[1]
    
    # Получаем данные заявки
    request = get_payment_request(payment_id)
    if not request:
        await call.answer("Заявка не найдена", show_alert=True)
        return
    
    payment_id_db, user_id, username, tariff_code, payment_data, status, created_at = request
    
    if status != "pending":
        await call.answer("Эта заявка уже обработана", show_alert=True)
        return
    
    # Обновляем статус заявки
    update_payment_request_status(payment_id, "rejected")
    
    # Уведомляем пользователя
    text_user = (
        "⚠️ К сожалению, твоя заявка на оплату не была подтверждена.\n\n"
        "Возможные причины:\n"
        "• Транзакция не найдена в блокчейне\n"
        "• Неверная сумма платежа\n"
        "• Неверная сеть (BEP-20/TRC-20)\n\n"
        "Пожалуйста, свяжись с администратором для уточнения деталей.\n"
        f"ID твоей заявки: `{payment_id}`"
    )
    
    try:
        await bot.send_message(user_id, text_user, parse_mode="Markdown")
    except Exception as e:
        print(f"Не удалось отправить уведомление пользователю {user_id}: {e}")
    
    # Обновляем сообщение админа
    new_text = call.message.text + "\n\n❌ *Заявка отклонена*"
    await call.message.edit_text(new_text, parse_mode="Markdown")
    await call.answer("Заявка отклонена")


# ===================== ФОНОВАЯ ЗАДАЧА ПРОВЕРКИ ПОДПИСОК =====================

async def check_subscriptions_task():
    """Фоновая задача для проверки подписок и отправки уведомлений"""
    while True:
        try:
            # Получаем все активные подписки
            subscriptions = get_all_active_subscriptions()
            
            for sub in subscriptions:
                (user_id, username, tradingview_nick, contact, tariff_code, 
                 start_date_str, end_date_str, status, payment_data,
                 notif_7d, notif_3d, notif_24h, notif_exp) = sub
                
                if status != "active":
                    continue
                
                end_date = datetime.fromisoformat(end_date_str)
                now = datetime.now()
                remaining = end_date - now
                
                # Проверяем, истекла ли подписка
                if remaining.total_seconds() <= 0:
                    # Подписка истекла
                    if not notif_exp:
                        # Обновляем статус
                        update_subscription_status(user_id, "expired")
                        update_notification_flag(user_id, "notification_expired")
                        
                        # Уведомляем пользователя
                        text_user = (
                            "⚠️ *Твоя подписка истекла*\n\n"
                            "Чтобы продолжить использовать индикатор *Whale Trend & Liquidity Analyzer*, "
                            "необходимо продлить подписку.\n\n"
                            "Перейди в раздел «💳 Тарифы и оплата» и выбери нужный тариф."
                        )
                        
                        try:
                            await bot.send_message(user_id, text_user, parse_mode="Markdown")
                        except Exception as e:
                            print(f"Не удалось отправить уведомление пользователю {user_id}: {e}")
                        
                        # Уведомляем администратора
                        text_admin = (
                            "⚠️ *Подписка пользователя истекла*\n\n"
                            f"Пользователь: @{username} (ID: `{user_id}`)\n"
                            f"TradingView: {tradingview_nick}\n"
                            f"Контакт: {contact}\n"
                            f"Тариф: {TARIFFS.get(tariff_code, {}).get('name', tariff_code)}\n"
                            f"Дата истечения: {end_date.strftime('%d.%m.%Y')}\n\n"
                            "❗️ Необходимо удалить пользователя из TradingView индикатора."
                        )
                        
                        try:
                            await bot.send_message(ADMIN_CHAT_ID, text_admin, parse_mode="Markdown")
                        except Exception as e:
                            print(f"Не удалось отправить уведомление админу: {e}")
                
                # Уведомление за 7 дней
                elif remaining.days == 7 and not notif_7d:
                    update_notification_flag(user_id, "notification_7d")
                    
                    text = (
                        "⏰ *Напоминание о подписке*\n\n"
                        "Твоя подписка на индикатор *Whale Trend & Liquidity Analyzer* "
                        f"истекает через *7 дней* ({end_date.strftime('%d.%m.%Y')}).\n\n"
                        "Рекомендуем продлить подписку заранее, чтобы не терять доступ к индикатору.\n\n"
                        "Перейди в раздел «💳 Тарифы и оплата» для продления."
                    )
                    
                    try:
                        await bot.send_message(user_id, text, parse_mode="Markdown")
                    except Exception as e:
                        print(f"Не удалось отправить уведомление пользователю {user_id}: {e}")
                
                # Уведомление за 3 дня
                elif remaining.days == 3 and not notif_3d:
                    update_notification_flag(user_id, "notification_3d")
                    
                    text = (
                        "⏰ *Срочное напоминание о подписке*\n\n"
                        "Твоя подписка на индикатор *Whale Trend & Liquidity Analyzer* "
                        f"истекает через *3 дня* ({end_date.strftime('%d.%m.%Y')}).\n\n"
                        "⚠️ Не забудь продлить подписку, чтобы не терять доступ к индикатору!\n\n"
                        "Перейди в раздел «💳 Тарифы и оплата» для продления."
                    )
                    
                    try:
                        await bot.send_message(user_id, text, parse_mode="Markdown")
                    except Exception as e:
                        print(f"Не удалось отправить уведомление пользователю {user_id}: {e}")
                
                # Уведомление за 24 часа
                elif remaining.days == 0 and remaining.seconds <= 86400 and not notif_24h:
                    update_notification_flag(user_id, "notification_24h")
                    
                    text = (
                        "🚨 *ПОСЛЕДНЕЕ НАПОМИНАНИЕ*\n\n"
                        "Твоя подписка на индикатор *Whale Trend & Liquidity Analyzer* "
                        f"истекает через *24 часа* ({end_date.strftime('%d.%m.%Y')})!\n\n"
                        "⚠️ Срочно продли подписку, чтобы не потерять доступ к индикатору!\n\n"
                        "Перейди в раздел «💳 Тарифы и оплата» для продления."
                    )
                    
                    try:
                        await bot.send_message(user_id, text, parse_mode="Markdown")
                    except Exception as e:
                        print(f"Не удалось отправить уведомление пользователю {user_id}: {e}")
            
        except Exception as e:
            print(f"Ошибка в задаче проверки подписок: {e}")
        
        # Проверяем каждый час
        await asyncio.sleep(3600)


# ===================== ЗАПУСК =====================

async def on_startup(dp):
    """Действия при запуске бота"""
    # Инициализируем базу данных
    init_db()
    print("База данных инициализирована")
    
    # Запускаем фоновую задачу
    asyncio.create_task(check_subscriptions_task())
    print("Фоновая задача проверки подписок запущена")


if __name__ == "__main__":
    print("Бот запускается...")
    executor.start_polling(dp, skip_updates=True, on_startup=on_startup)
