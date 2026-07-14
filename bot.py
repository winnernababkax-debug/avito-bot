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
ADMIN_IDS = [5057465617, 8120084268] # Впиши сюда свой ID, чтобы получать посты на модерацию!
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
        
        # Авто-обновление базы: добавляем новые колонки, если их еще нет
        columns = [col[1] for col in c.execute("PRAGMA table_info(ads)").fetchall()]
        if 'message_ids' not in columns:
            c.execute("ALTER TABLE ads ADD COLUMN message_ids TEXT")
        if 'seller_name' not in columns:
            c.execute("ALTER TABLE ads ADD COLUMN seller_name TEXT")
            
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
    brand = State()
    memory = State()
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

def get_brands_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Apple 🍏", callback_data="brand_Apple"),
         InlineKeyboardButton(text="Samsung 🌌", callback_data="brand_Samsung")],
        [InlineKeyboardButton(text="Xiaomi 📱", callback_data="brand_Xiaomi"),
         InlineKeyboardButton(text="Другой ❓", callback_data="brand_Другой")]
    ])

def get_memory_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="64 ГБ", callback_data="mem_64 ГБ"),
         InlineKeyboardButton(text="128 ГБ", callback_data="mem_128 ГБ")],
        [InlineKeyboardButton(text="256 ГБ", callback_data="mem_256 ГБ"),
         InlineKeyboardButton(text="512 ГБ+", callback_data="mem_512 ГБ+")]
    ])

def get_mod_kb(ad_id):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Одобрить", callback_data=f"mod_app_{ad_id}")],
        [InlineKeyboardButton(text="❌ Отклонить", callback_data=f"mod_rej_{ad_id}")]
    ])

# --- ЛОГИКА БОТА ---

@dp.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Привет! Добро пожаловать на нашу барахолку.", reply_markup=get_main_kb())

@dp.message(F.text == "📂 Мои объявления")
async def show_my_ads(message: Message):
    # Показываем все, кроме окончательно удаленных
    ads = db_query("SELECT id, model, price, status FROM ads WHERE user_id = ? AND status IN ('draft', 'published', 'pending', 'rejected') ORDER BY id DESC LIMIT 5", 
                   (message.from_user.id,), fetchall=True)
    if not ads:
        await message.answer("У тебя пока нет активных объявлений.")
        return
    
    await message.answer("<b>Твои последние объявления:</b>", parse_mode="HTML")
    
    for ad in ads:
        ad_id, model, price, status = ad
        
        # Определяем иконку статуса
        if status == "published": status_icon = "🟢 Опубликовано"
        elif status == "draft": status_icon = "🟡 Черновик"
        elif status == "pending": status_icon = "⏳ На модерации"
        elif status == "rejected": status_icon = "❌ Отклонено модератором"
        else: continue
        
        text = (
            f"📱 <b>Модель:</b> {model or 'Не указана'}\n"
            f"💰 <b>Цена:</b> {price or 'Не указана'}\n"
            f"Статус: {status_icon}"
        )
        
        kb = InlineKeyboardMarkup(inline_keyboard=[])
        
        # Добавляем кнопки в зависимости от статуса
        if status == "draft":
            kb.inline_keyboard.append([InlineKeyboardButton(text="▶️ Продолжить", callback_data=f"resume_{ad_id}")])
            kb.inline_keyboard.append([InlineKeyboardButton(text="🗑 Удалить черновик", callback_data=f"del_{ad_id}")])
        elif status == "published":
            kb.inline_keyboard.append([InlineKeyboardButton(text="❌ Снять с публикации", callback_data=f"unpub_{ad_id}")])
        elif status in ["pending", "rejected"]:
            kb.inline_keyboard.append([InlineKeyboardButton(text="🗑 Удалить запись", callback_data=f"del_{ad_id}")])
            
        await message.answer(text, parse_mode="HTML", reply_markup=kb if kb.inline_keyboard else None)

@dp.callback_query(F.data.startswith("del_"))
async def delete_draft(call: CallbackQuery):
    ad_id = int(call.data.split("_")[1])
    db_query("DELETE FROM ads WHERE id = ? AND user_id = ?", (ad_id, call.from_user.id), commit=True)
    await call.message.edit_text(f"{call.message.html_text}\n\n<i>❌ Удалено из базы</i>", parse_mode="HTML")
    await call.answer("Запись удалена")

@dp.callback_query(F.data.startswith("unpub_"))
async def unpublish_ad(call: CallbackQuery):
    ad_id = int(call.data.split("_")[1])
    ad = db_query("SELECT message_ids FROM ads WHERE id = ? AND user_id = ?", (ad_id, call.from_user.id), fetchone=True)
    
    if ad and ad[0]:
        m_ids = ad[0].split(",")
        # Удаляем каждое фото из альбома в канале
        for m_id in m_ids:
            try:
                await bot.delete_message(chat_id=CHANNEL_ID, message_id=int(m_id))
            except Exception:
                pass # Игнорируем ошибку, если сообщение уже удалено вручную
        
        db_query("UPDATE ads SET status = 'deleted' WHERE id = ?", (ad_id,), commit=True)
        await call.message.edit_text(f"{call.message.html_text}\n\n<i>❌ Снято с публикации (удалено из канала)</i>", parse_mode="HTML")
        await call.answer("Объявление успешно удалено из канала!")
    else:
        await call.answer("Ошибка! Не могу найти ID сообщения в базе.", show_alert=True)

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
        await call.message.answer("Продолжаем! Шаг 1. Выбери бренд устройства:", reply_markup=get_brands_kb())
        await state.set_state(AdForm.brand)
    elif not city:
        await call.message.answer(f"Модель: <b>{model}</b>\n\nВ каком городе находится телефон?", reply_markup=get_cities_kb(), parse_mode="HTML")
        await state.set_state(AdForm.city)
    elif not price:
        await call.message.answer("Какая цена?", reply_markup=ReplyKeyboardRemove())
        await state.set_state(AdForm.price)
    elif not description:
        await call.message.answer("Напиши описание товара:")
        await state.set_state(AdForm.description)
    else:
        await call.message.answer("Осталось только фото! Загрузи минимум 3 штуки и нажми <b>«✅ Готово»</b>.", reply_markup=get_finish_kb(), parse_mode="HTML")
        await state.set_state(AdForm.photo)
    await call.answer()

# --- ФОРМА СОЗДАНИЯ ОБЪЯВЛЕНИЯ ---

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
    await message.answer("Шаг 1. Выбери бренд устройства:", reply_markup=get_brands_kb())
    await state.set_state(AdForm.brand)

@dp.callback_query(AdForm.brand, F.data.startswith("brand_"))
async def process_brand(call: CallbackQuery, state: FSMContext):
    brand = call.data.split("_")[1]
    await state.update_data(brand=brand)
    await call.message.edit_text(f"Бренд: <b>{brand}</b>\n\nШаг 2. Выбери объем памяти:", reply_markup=get_memory_kb(), parse_mode="HTML")
    await state.set_state(AdForm.memory)

@dp.callback_query(AdForm.memory, F.data.startswith("mem_"))
async def process_memory(call: CallbackQuery, state: FSMContext):
    memory = call.data.split("_")[1]
    await state.update_data(memory=memory)
    await call.message.edit_text(f"Память: <b>{memory}</b>\n\nШаг 3. Напиши точную модель (например: <i>13 Pro</i> или <i>S22 Ultra</i>):", parse_mode="HTML")
    await state.set_state(AdForm.model)

@dp.message(AdForm.model)
async def process_model(message: Message, state: FSMContext):
    data = await state.get_data()
    full_model = f"{data.get('brand', '')} {message.text} {data.get('memory', '')}".strip()
    db_query("UPDATE ads SET model = ? WHERE id = ?", (full_model, data['ad_id']), commit=True)
    await state.update_data(model=full_model)
    await message.answer(f"Записал: <b>{full_model}</b>\n\nВ каком городе находится телефон?", reply_markup=get_cities_kb(), parse_mode="HTML")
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
    await message.answer("Отлично! Теперь загрузи фотографии телефона (минимум 3 штуки).\nКогда загрузишь все фото, нажми кнопку <b>«✅ Готово»</b>.", reply_markup=get_finish_kb(), parse_mode="HTML")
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
async def submit_for_moderation(message: Message, state: FSMContext):
    data = await state.get_data()
    photos = data.get('photos', [])
    ad_id = data['ad_id']
    user_id = message.from_user.id
    
    if len(photos) < 3:
        await message.answer(f"Загружено {len(photos)} фото. Нужно минимум 3! Пришли еще.")
        return

    # Сохраняем имя/контакт юзера
    seller_name = f"@{message.from_user.username}" if message.from_user.username else f"<a href='tg://user?id={user_id}'>{message.from_user.first_name}</a>"
    photos_str = ",".join(photos)
    
    db_query("UPDATE ads SET photos = ?, status = 'pending', seller_name = ? WHERE id = ?", 
             (photos_str, seller_name, ad_id), commit=True)

    # Обновляем таймер антиспама (чтобы юзер не заспамил модерацию)
    db_query("INSERT INTO users (user_id, last_post_time) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET last_post_time = ?", 
             (user_id, time.time(), time.time()), commit=True)

    # Отправляем админам на проверку
    model, city, price, description = data['model'], data['city'], data['price'], data['description']
    post_text = (f"📱 <b>Модель:</b> {model}\n📍 <b>Город:</b> {city}\n💰 <b>Цена:</b> {price}\n\n📝 <b>Описание:</b>\n{description}\n\n👤 <b>Продавец:</b> {seller_name}")
    
    media_group = [InputMediaPhoto(type='photo', media=pid, caption=post_text if idx==0 else None, parse_mode="HTML") for idx, pid in enumerate(photos)]
    
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_media_group(chat_id=admin_id, media=media_group)
            await bot.send_message(chat_id=admin_id, text=f"⬆️ Новое объявление <b>#{ad_id}</b> на проверку:", reply_markup=get_mod_kb(ad_id), parse_mode="HTML")
        except Exception:
            pass # Если админ заблокировал бота

    await message.answer("⏳ Отлично! Твое объявление отправлено на модерацию. Я пришлю уведомление, как только админ его проверит.", reply_markup=get_main_kb())
    await state.clear()

# --- ЛОГИКА АДМИНА (МОДЕРАЦИЯ) ---

@dp.callback_query(F.data.startswith("mod_"))
async def process_moderation(call: CallbackQuery):
    if call.from_user.id not in ADMIN_IDS:
        await call.answer("У вас нет прав администратора!", show_alert=True)
        return
        
    action = call.data.split("_")[1]
    ad_id = int(call.data.split("_")[2])
    
    ad = db_query("SELECT user_id, model, city, price, description, photos, status, seller_name FROM ads WHERE id = ?", (ad_id,), fetchone=True)
    
    if not ad or ad[6] != 'pending':
        await call.message.edit_text(f"⚠️ <i>Объявление #{ad_id} уже было обработано или удалено.</i>", parse_mode="HTML")
        return
        
    user_id, model, city, price, description, photos_str, status, seller_name = ad
    photos = photos_str.split(",")
    
    if action == "app": # ОДОБРИТЬ
        post_text = (f"📱 <b>Модель:</b> {model}\n📍 <b>Город:</b> {city}\n💰 <b>Цена:</b> {price}\n\n📝 <b>Описание:</b>\n{description}\n\n👤 <b>Продавец:</b> {seller_name}")
        media_group = [InputMediaPhoto(type='photo', media=pid, caption=post_text if idx==0 else None, parse_mode="HTML") for idx, pid in enumerate(photos)]
        
        try:
            sent_messages = await bot.send_media_group(chat_id=CHANNEL_ID, media=media_group)
            # Сохраняем ID всех отправленных фото, чтобы потом можно было удалить пост
            m_ids = ",".join([str(m.message_id) for m in sent_messages])
            
            db_query("UPDATE ads SET status = 'published', message_ids = ? WHERE id = ?", (m_ids, ad_id), commit=True)
            
            await bot.send_message(chat_id=user_id, text=f"✅ Поздравляем! Твое объявление (<b>{model}</b>) успешно опубликовано в канале!", parse_mode="HTML")
            await call.message.edit_text(f"✅ <b>Объявление #{ad_id} опубликовано в канал!</b>", parse_mode="HTML")
        except Exception as e:
            await call.message.edit_text(f"❌ <b>Ошибка публикации:</b>\n<code>{e}</code>", parse_mode="HTML")
            
    elif action == "rej": # ОТКЛОНИТЬ
        db_query("UPDATE ads SET status = 'rejected' WHERE id = ?", (ad_id,), commit=True)
        try:
            await bot.send_message(chat_id=user_id, text=f"❌ Твое объявление (<b>{model}</b>) было отклонено модератором.", parse_mode="HTML")
        except Exception:
            pass
        await call.message.edit_text(f"❌ <b>Объявление #{ad_id} отклонено.</b>", parse_mode="HTML")

async def main():
    print("Бот запущен. Модерация, инлайн-опросы и удаление постов работают!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())