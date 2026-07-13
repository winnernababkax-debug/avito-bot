import asyncio
import time
import sqlite3
from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    Message, ReplyKeyboardMarkup, KeyboardButton, 
    ReplyKeyboardRemove, InputMediaPhoto,
    InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
)
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

# --- НАСТРОЙКИ ---
BOT_TOKEN = "8480741547:AAFmD3-kIX_JbauChoHqM_XMseJXPO86eo4"
CHANNEL_ID = "@avito_clone88" 
ADMIN_IDS = [8120084268, 5057465617]
TARGET_CITIES = ["туапсе", "шепси", "лазаревское", "головинка", "лоо", "дагомыс", "сочи", "адлер"]
COOLDOWN_SECONDS = 3600

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# --- БАЗА ДАННЫХ (SQLITE) ---
def init_db():
    with sqlite3.connect('baraholka.db') as conn:
        c = conn.cursor()
        c.execute('''CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, last_post_time REAL)''')
        c.execute('''CREATE TABLE IF NOT EXISTS ads (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER,
                        model TEXT, city TEXT, price TEXT, description TEXT, photos TEXT,
                        status TEXT
                     )''')
        conn.commit()

def db_query(query, args=(), fetchone=False, fetchall=False, commit=False):
    with sqlite3.connect('baraholka.db') as conn:
        c = conn.cursor()
        c.execute(query, args)
        if commit: conn.commit()
        if fetchone: return c.fetchone()
        if fetchall: return c.fetchall()
        return c.lastrowid

init_db()

# --- СОСТОЯНИЯ (FSM) ---
class AdForm(StatesGroup):
    model = State()
    city = State()
    price = State()
    description = State()
    photo = State()

# --- КЛАВИАТУРЫ ---
def get_main_kb():
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="📝 Выложить объявление")],
        [KeyboardButton(text="📂 Мои объявления")]
    ], resize_keyboard=True)

def get_cities_kb():
    kb = [[KeyboardButton(text="Туапсе"), KeyboardButton(text="Лазаревское")],
          [KeyboardButton(text="Сочи"), KeyboardButton(text="Адлер")],
          [KeyboardButton(text="Другой город")]]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True, one_time_keyboard=True)

def get_finish_kb():
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="✅ Готово")]], resize_keyboard=True)

# --- ЛОГИКА БОТА ---

@dp.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Привет! Добро пожаловать на нашу барахолку.", reply_markup=get_main_kb())

@dp.message(F.text == "📂 Мои объявления")
async def show_my_ads(message: Message):
    ads = db_query("SELECT id, model, price, status FROM ads WHERE user_id = ? ORDER BY id DESC LIMIT 5", 
                   (message.from_user.id,), fetchall=True)
    if not ads:
        await message.answer("У тебя пока нет никаких объявлений.")
        return
    
    await message.answer("<b>Твои последние объявления:</b>", parse_mode="HTML")
    
    for ad in ads:
        ad_id, model, price, status = ad
        status_icon = "🟢 Опубликовано" if status == "published" else "🟡 Черновик"
        
        text = (
            f"📱 <b>Модель:</b> {model or 'Не указана'}\n"
            f"💰 <b>Цена:</b> {price or 'Не указана'}\n"
            f"Статус: {status_icon}"
        )
        
        if status == "draft":
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="▶️ Продолжить", callback_data=f"resume_{ad_id}")],
                [InlineKeyboardButton(text="🗑 Удалить", callback_data=f"del_{ad_id}")]
            ])
            await message.answer(text, parse_mode="HTML", reply_markup=kb)
        else:
            await message.answer(text, parse_mode="HTML")

@dp.callback_query(F.data.startswith("del_"))
async def delete_draft(call: CallbackQuery):
    ad_id = int(call.data.split("_")[1])
    db_query("DELETE FROM ads WHERE id = ? AND user_id = ?", (ad_id, call.from_user.id), commit=True)
    await call.message.edit_text(f"{call.message.html_text}\n\n<i>❌ Черновик удален</i>", parse_mode="HTML")
    await call.answer("Черновик успешно удален")

@dp.callback_query(F.data.startswith("resume_"))
async def resume_draft(call: CallbackQuery, state: FSMContext):
    ad_id = int(call.data.split("_")[1])
    ad = db_query("SELECT model, city, price, description FROM ads WHERE id = ? AND user_id = ?", 
                  (ad_id, call.from_user.id), fetchone=True)
    
    if not ad:
        await call.answer("Ошибка! Черновик не найден.", show_alert=True)
        return
        
    model, city, price, description = ad
    await state.update_data(ad_id=ad_id, model=model, city=city, price=price, description=description, photos=[])
    
    if not model:
        await call.message.answer("Продолжаем! Напиши модель устройства:", reply_markup=ReplyKeyboardRemove())
        await state.set_state(AdForm.model)
    elif not city:
        await call.message.answer(f"Модель: <b>{model}</b>\n\nВ каком городе находится телефон?", reply_markup=get_cities_kb(), parse_mode="HTML")
        await state.set_state(AdForm.city)
    elif not price:
        await call.message.answer("Какая цена?", reply_markup=ReplyKeyboardRemove())
        await state.set_state(AdForm.price)
    elif not description:
        await call.message.answer("Напиши описание товара (состояние, комплект, АКБ и т.д.):")
        await state.set_state(AdForm.description)
    else:
        await call.message.answer(
            "Осталось только фото!\nЗагрузи минимум 3 штуки и нажми <b>«✅ Готово»</b>.", 
            reply_markup=get_finish_kb(), parse_mode="HTML"
        )
        await state.set_state(AdForm.photo)
        
    await call.answer()

@dp.message(F.text == "📝 Выложить объявление")
async def start_ad_creation(message: Message, state: FSMContext):
    user_id = message.from_user.id
    
    user_data = db_query("SELECT last_post_time FROM users WHERE user_id = ?", (user_id,), fetchone=True)
    if user_data and user_data[0]:
        time_passed = time.time() - user_data[0]
        if time_passed < COOLDOWN_SECONDS:
            time_left = int((COOLDOWN_SECONDS - time_passed) // 60)
            await message.answer(f"⏳ <b>Антиспам!</b>\nСледующее объявление можно выложить через {time_left} мин.", parse_mode="HTML")
            return

    ad_id = db_query("INSERT INTO ads (user_id, status) VALUES (?, ?)", (user_id, 'draft'), commit=True)
    
    await state.update_data(ad_id=ad_id)
    await message.answer("Напиши модель устройства (например: iPhone 13 Pro 256GB).", reply_markup=ReplyKeyboardRemove())
    await state.set_state(AdForm.model)

@dp.message(AdForm.model)
async def process_model(message: Message, state: FSMContext):
    data = await state.get_data()
    db_query("UPDATE ads SET model = ? WHERE id = ?", (message.text, data['ad_id']), commit=True)
    await state.update_data(model=message.text)
    await message.answer("В каком городе находится телефон?", reply_markup=get_cities_kb())
    await state.set_state(AdForm.city)

@dp.message(AdForm.city)
async def process_city(message: Message, state: FSMContext):
    data = await state.get_data()
    db_query("UPDATE ads SET city = ? WHERE id = ?", (message.text, data['ad_id']), commit=True)
    await state.update_data(city=message.text)
    await message.answer("Какая цена?", reply_markup=ReplyKeyboardRemove())
    await state.set_state(AdForm.price)

@dp.message(AdForm.price)
async def process_price(message: Message, state: FSMContext):
    data = await state.get_data()
    db_query("UPDATE ads SET price = ? WHERE id = ?", (message.text, data['ad_id']), commit=True)
    await state.update_data(price=message.text)
    await message.answer("Напиши описание товара (состояние, комплект, что менялось, АКБ и т.д.):")
    await state.set_state(AdForm.description)

@dp.message(AdForm.description)
async def process_description(message: Message, state: FSMContext):
    data = await state.get_data()
    db_query("UPDATE ads SET description = ? WHERE id = ?", (message.text, data['ad_id']), commit=True)
    await state.update_data(description=message.text, photos=[])
    await message.answer(
        "Отлично! Теперь загрузи фотографии телефона (минимум 3 штуки).\n"
        "Когда загрузишь все фото, нажми кнопку <b>«✅ Готово»</b>.",
        reply_markup=get_finish_kb(),
        parse_mode="HTML"
    )
    await state.set_state(AdForm.photo)

@dp.message(AdForm.photo, F.photo)
async def collect_photos(message: Message, state: FSMContext):
    data = await state.get_data()
    photos = data.get('photos', [])
    if len(photos) >= 10:
        await message.answer("Максимум 10 фотографий! Нажми «✅ Готово».")
        return
    photos.append(message.photo[-1].file_id)
    await state.update_data(photos=photos)

@dp.message(AdForm.photo, F.text == "✅ Готово")
async def publish_ad(message: Message, state: FSMContext):
    data = await state.get_data()
    photos = data.get('photos', [])
    ad_id = data['ad_id']
    user_id = message.from_user.id
    
    if len(photos) < 3:
        await message.answer(f"Загружено {len(photos)} фото. Нужно минимум 3! Пришли еще.")
        return

    model, city, price, description = data['model'], data['city'], data['price'], data['description']
    seller_contact = f"@{message.from_user.username}" if message.from_user.username else f"<a href='tg://user?id={user_id}'>{message.from_user.first_name}</a>"
    
    post_text = (
        f"📱 <b>Модель:</b> {model}\n"
        f"📍 <b>Город:</b> {city}\n"
        f"💰 <b>Цена:</b> {price}\n\n"
        f"📝 <b>Описание:</b>\n{description}\n\n"
        f"👤 <b>Продавец:</b> {seller_contact}"
    )

    media_group = []
    for index, photo_id in enumerate(photos):
        if index == 0:
            media_group.append(InputMediaPhoto(type='photo', media=photo_id, caption=post_text, parse_mode="HTML"))
        else:
            media_group.append(InputMediaPhoto(type='photo', media=photo_id))

    # --- УМНЫЙ ОТЛОВ ОШИБОК ПРИ ОТПРАВКЕ ---
    try:
        await bot.send_media_group(chat_id=CHANNEL_ID, media=media_group)
    except Exception as e:
        error_msg = (
            f"❌ <b>ОШИБКА ПРИ ОТПРАВКЕ В КАНАЛ!</b>\n\n"
            f"<i>Бот попытался выложить пост, но Телеграм его заблокировал. Причина:</i>\n"
            f"<code>{e}</code>\n\n"
            f"<b>Как исправить:</b>\n"
            f"1. Проверь CHANNEL_ID. Для публичных это @имя, для приватных это цифры -100...\n"
            f"2. Точно ли бот добавлен в админы <b>именно этого</b> канала?"
        )
        await message.answer(error_msg, parse_mode="HTML")
        return # Прерываем процесс, черновик остается целым!
    
    city_lower = city.lower().strip()
    if any(target in city_lower for target in TARGET_CITIES):
        admin_alert = f"🚨 <b>НОВЫЙ ТЕЛЕФОН В НАШЕЙ ЗОНЕ! ({city})</b> 🚨\n\n{post_text}"
        for admin_id in ADMIN_IDS:
            try:
                await bot.send_photo(chat_id=admin_id, photo=photos[0], caption=admin_alert, parse_mode="HTML")
            except Exception:
                pass 

    photos_str = ",".join(photos)
    db_query("UPDATE ads SET photos = ?, status = 'published' WHERE id = ?", (photos_str, ad_id), commit=True)
    db_query("INSERT INTO users (user_id, last_post_time) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET last_post_time = ?", 
             (user_id, time.time(), time.time()), commit=True)

    await message.answer("✅ Твое объявление успешно опубликовано в канале!", reply_markup=get_main_kb())
    await state.clear()

async def main():
    print("Бот запущен. Обновленная версия с отловом ошибок работает!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())