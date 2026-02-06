import logging
import json
import re

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    filters,
    ContextTypes,
)

# Настройка логирования
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


# Загрузка базы данных препаратов
def load_drugs_database():
    """Загружает базу данных препаратов из JSON файла"""
    try:
        with open("drugs_A.json", "r", encoding="utf-8") as file:
            data = json.load(file)
            return data["drugs"]
    except FileNotFoundError:
        logger.error("Файл drugs_A.json не найден!")
        return []
    except json.JSONDecodeError:
        logger.error("Ошибка чтения JSON файла!")
        return []


# Глобальная переменная для хранения базы данных
DRUGS_DB = load_drugs_database()

# Создаём индекс: id -> препарат
DRUGS_INDEX = {i: drug for i, drug in enumerate(DRUGS_DB)}


def normalize_name(text: str) -> str:
    """
    Нормализация названия:
    - перевод в нижний регистр
    - выделяем основную часть и содержимое скобок
    - собираем всё в одну строку
    Пример: "Меглумина антимониат (Glucantime)" ->
    "меглумина антимониат glucantime"
    """
    text = (text or "").lower().strip()
    if not text:
        return ""

    # то, что внутри скобок
    in_parens = re.findall(r"\((.*?)\)", text)
    # основная часть без скобок
    main = re.sub(r"\(.*?\)", "", text)

    parts = [main] + in_parens
    joined = " ".join(parts)
    # нормализуем пробелы
    joined = re.sub(r"\s+", " ", joined)
    return joined.strip()


def search_drug(drug_name):
    """
    Ищет препарат в базе данных по названию (МНН и торговые).
    Алгоритм:
    1) Точное совпадение по нормализованному названию
    2) Хорошие частичные совпадения (начало слова, длина запроса >= 3)
    """
    query = normalize_name(drug_name)
    if not query:
        return None

    # Разбиваем запрос на слова (для проверки по началу слова)
    query_words = query.split()
    query_main = query_words[0] if query_words else query

    exact_match = None
    partial_matches = []

    for drug in DRUGS_DB:
        name_original = drug.get("name", "")
        name_norm = normalize_name(name_original)

        if not name_norm:
            continue

        # 1) точное совпадение всей строки
        if name_norm == query:
            exact_match = drug
            break

        # 2) более аккуратное частичное совпадение
        # работаем только если запрос не слишком короткий
        if len(query_main) >= 3:
            # разбиваем имя на слова
            name_words = name_norm.split()

            # а) начало любого слова совпадает с query_main
            starts_with = any(w.startswith(query_main) for w in name_words)

            # б) query_main входит внутрь слова, но не короче 4 символов
            contains = len(query_main) >= 4 and any(
                query_main in w for w in name_words
            )

            if starts_with or contains:
                partial_matches.append((drug, name_norm))

    if exact_match:
        return exact_match

    if not partial_matches:
        return None

    # сортируем по длине нормализованного названия (короче — более «базовое» название)
    partial_matches.sort(key=lambda x: len(x[1]))

    if len(partial_matches) == 1:
        return partial_matches[0][0]

    return [item[0] for item in partial_matches]


def format_drug_info(drug):
    """Форматирует информацию о препарате для отправки пользователю"""
    name = drug.get("name", "Без названия")
    cls = drug.get("class", "—")
    indications = drug.get("indications", "Информация отсутствует")
    contraindications = drug.get(
        "contraindications_precautions", "Информация отсутствует"
    )
    adverse = drug.get("adverse_effects", "Информация отсутствует")
    dosages = drug.get("dosages", {}) or {}

    message = f"💊 {name}\n\n"
    message += f"📋 Класс: {cls}\n\n"
    message += f"✅ Показания:\n{indications}\n\n"
    message += f"⚠️ Противопоказания и предосторожности:\n{contraindications}\n\n"
    message += f"⚡ Побочные эффекты:\n{adverse}\n\n"
    message += "💉 Дозировки:\n"

    dogs = dosages.get("dogs") or []
    cats = dosages.get("cats") or []

    if dogs:
        message += "\n🐕 Собаки:\n"
        for dose in dogs:
            message += f" • {dose}\n"

    if cats:
        message += "\n🐈 Кошки:\n"
        for dose in cats:
            message += f" • {dose}\n"

    return message


# Команда /start
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Отправляет приветственное сообщение"""
    welcome_message = (
        "👋 Добро пожаловать в Ветеринарный Фармакологический Бот!\n\n"
        "📚 Я помогу вам найти информацию о ветеринарных препаратах.\n\n"
        "Просто отправьте мне название препарата, и я предоставлю подробную информацию:\n"
        "• Класс препарата\n"
        "• Показания к применению\n"
        "• Противопоказания\n"
        "• Побочные эффекты\n"
        "• Дозировки для собак и кошек\n\n"
        "Используйте /help для получения справки."
    )
    await update.message.reply_text(welcome_message)


# Команда /help
async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Отправляет справочную информацию"""
    help_text = (
        "ℹ️ Как пользоваться ботом:\n\n"
        "1️⃣ Отправьте название препарата (например: 'Морфин')\n"
        "2️⃣ Получите подробную информацию о препарате\n\n"
        "📝 Доступные команды:\n"
        "/start - Начать работу с ботом\n"
        "/help - Показать эту справку\n"
        "/stats - Статистика базы данных\n\n"
        "💡 Совет: Пишите название препарата точно, как оно указано в справочниках."
    )
    await update.message.reply_html(help_text)


# Команда /stats
async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показывает статистику базы данных"""
    total_drugs = len(DRUGS_DB)
    message = f"📊 Статистика базы данных:\n\nВсего препаратов: {total_drugs}"
    await update.message.reply_html(message)


async def send_suggestions_with_buttons(
    update: Update, suggestions: list, original_query: str
):
    """
    Отправляет список похожих препаратов в виде inline-кнопок.
    При нажатии на кнопку бот пришлёт полную информацию о выбранном препарате.
    """
    keyboard = []

    for name in suggestions[:10]:
        # находим объект препарата по имени и его индекс
        for idx, drug in enumerate(DRUGS_DB):
            if drug.get("name") == name:
                keyboard.append(
                    [
                        InlineKeyboardButton(
                            text=name,
                            callback_data=f"drug:{idx}",
                        )
                    ]
                )
                break

    reply_markup = InlineKeyboardMarkup(keyboard)

    text = (
        f"❌ Препарат '{original_query}' не найден в базе данных.\n\n"
        "Возможно, вы имели в виду один из следующих препаратов:"
    )

    await update.message.reply_text(text, reply_markup=reply_markup)


# Обработчик текстовых сообщений (поиск препаратов)
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обрабатывает поиск препарата по названию"""
    user_message = update.message.text

    # Поиск препарата
    result = search_drug(user_message)

    if result is None:
        # Если не нашли вообще ничего — попробуем подсказать похожие названия
        query_norm = normalize_name(user_message)
        similar = []

        for drug in DRUGS_DB:
            name = drug.get("name", "")
            name_norm = normalize_name(name)

            if len(query_norm) >= 3:
                if query_norm[:3] == name_norm[:3]:
                    similar.append(name)
                elif query_norm in name_norm or name_norm in query_norm:
                    similar.append(name)

        if similar:
            similar = list(dict.fromkeys(similar))  # убираем дубликаты
            # отправляем подсказки в виде кнопок
            await send_suggestions_with_buttons(update, similar, user_message)
        else:
            await update.message.reply_text(
                f"❌ Препарат '{user_message}' не найден в базе данных.\n\n"
                "Попробуйте:\n"
                "• Проверить написание\n"
                "• Использовать полное название\n"
                "• Написать название на русском языке"
            )
        return

    # Нашли результат — может быть один препарат или список
    if isinstance(result, list):
        # Найдено несколько совпадений — показываем их как кнопки
        if len(result) == 1:
            drug_info = format_drug_info(result[0])
            await update.message.reply_html(drug_info)
        else:
            keyboard = []
            for drug in result[:10]:
                # ищем индекс препарата в DRUGS_DB
                try:
                    idx = DRUGS_DB.index(drug)
                except ValueError:
                    continue
                keyboard.append(
                    [
                        InlineKeyboardButton(
                            text=drug.get("name", "Без названия"),
                            callback_data=f"drug:{idx}",
                        )
                    ]
                )

            reply_markup = InlineKeyboardMarkup(keyboard)

            text = (
                f"🔍 Найдено несколько препаратов ({len(result)}):\n\n"
                "Выберите нужный препарат:"
            )
            await update.message.reply_text(text, reply_markup=reply_markup)
    else:
        info = format_drug_info(result)
        await update.message.reply_html(info)


async def handle_drug_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обрабатывает нажатия на кнопки с предложенными препаратами"""
    query = update.callback_query
    await query.answer()

    data = query.data or ""
    if not data.startswith("drug:"):
        return

    idx_str = data[len("drug:") :]
    try:
        idx = int(idx_str)
    except ValueError:
        return

    drug = DRUGS_INDEX.get(idx)
    if not drug:
        await query.edit_message_text("❌ Этот препарат больше не найден в базе данных.")
        return

    text = format_drug_info(drug)
    # Ответом на callback отправим новое сообщение с подробной информацией
    await query.message.reply_html(text)


# Обработчик ошибок
async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Логирует ошибки"""
    logger.error(f"Update {update} caused error {context.error}")


# Главная функция
def main():
    """Запуск бота"""
    # Вставьте сюда ваш токен бота
    TOKEN = "8496526133:AAG3Wbw5A52EAD_O2voYie195v1nE3ygKXk"

    # Создание приложения
    application = Application.builder().token(TOKEN).build()

    # Регистрация обработчиков
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("stats", stats))
    application.add_handler(CallbackQueryHandler(handle_drug_button))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    application.add_error_handler(error_handler)

    # Запуск бота
    logger.info("Бот запущен...")
    application.run_polling()


if __name__ == "__main__":
    main()
