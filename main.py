import asyncio
import re
import os
import json
import time
import random
from pyrogram import Client, filters
from pyrogram.errors import FloodWait, RPCError, BadRequest, SessionPasswordNeeded, PhoneCodeInvalid, PhoneNumberInvalid
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from pyrogram.enums import ChatType
from tqdm.asyncio import tqdm

# --- إعدادات المستخدم ---
API_ID = 33957094
API_HASH = "35e04f65846f09700aac0696a59f1a37"
BOT_TOKEN = "8568132127:AAG-4Mxkj7WxpQcVwUcX6GdGHRAfEMjQs_8"
ADMIN_ID = 7853478744
DATA_FILE = "userbot_data.json"

# --- متغيرات الحالة ---
is_posting = False
waiting_for_input = {} # {user_id: 'state'}
USERBOT_SESSIONS = {} # {session_name: Client_object}
MESSAGES = {} # {msg_id: {'chat_id': int, 'msg_id': int, 'wait_time': int, 'enabled': bool}}
SETTINGS = {
    'save_mode': True,
    'sleep_mode': False,
    'timestamp': True,
    'sleep_start': 2, # 2 AM
    'sleep_end': 8,   # 8 AM
    'post_interval_min': 300, # 5 minutes
    'post_interval_max': 600  # 10 minutes
}

# --- دالة تحميل وحفظ البيانات ---
def load_data():
    global USERBOT_SESSIONS, MESSAGES, SETTINGS
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
            MESSAGES.update(data.get('messages', {}))
            SETTINGS.update(data.get('settings', {}))

def save_data():
    with open(DATA_FILE, 'w', encoding='utf-8') as f:
        json.dump({'messages': MESSAGES, 'settings': SETTINGS}, f, indent=4, ensure_ascii=False)

# --- دالة تحميل الجلسات عند بدء تشغيل البوت ---
async def load_userbots():
    global USERBOT_SESSIONS
    print("جاري تحميل جلسات المستخدمين...")
    for file in os.listdir("."):
        if file.endswith(".session") and file != "fast_auto_bot.session":
            session_name = file.replace(".session", "")
            try:
                user_client = Client(session_name, api_id=API_ID, api_hash=API_HASH)
                await user_client.start()
                USERBOT_SESSIONS[session_name] = user_client
                print(f"✅ تم تحميل الجلسة: {session_name}")
            except Exception as e:
                print(f"❌ فشل تحميل الجلسة {session_name}: {e}")
    print(f"تم تحميل {len(USERBOT_SESSIONS)} جلسة.")

# --- لوحات المفاتيح ---
def get_main_menu():
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("🚀 بدء الإرسال", callback_data="start_post"),
                InlineKeyboardButton("🛑 إيقاف الإرسال", callback_data="stop_post")
            ],
            [
                InlineKeyboardButton("رسائلي", callback_data="messages_menu"),
                InlineKeyboardButton("المجموعات المضافة", callback_data="groups_menu")
            ],
            [
                InlineKeyboardButton("إدارة الحسابات", callback_data="accounts_menu"),
                InlineKeyboardButton("الإعدادات", callback_data="settings_menu")
            ],
            [
                InlineKeyboardButton("قناتنا", url="http://t.me/almorishbot"), # يمكن تغيير الرابط لاحقاً
                InlineKeyboardButton("العربية", callback_data="lang_ar")
            ]
        ]
    )

def get_settings_menu():
    save_mode_text = "✅ وضع الحفظ" if SETTINGS['save_mode'] else "❌ وضع الحفظ"
    sleep_mode_text = "✅ وضع النوم" if SETTINGS['sleep_mode'] else "❌ وضع النوم"
    timestamp_text = "✅ اسم الوقت" if SETTINGS['timestamp'] else "❌ اسم الوقت"
    
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(save_mode_text, callback_data="toggle_save_mode")],
            [InlineKeyboardButton(sleep_mode_text, callback_data="toggle_sleep_mode")],
            [InlineKeyboardButton(timestamp_text, callback_data="toggle_timestamp")],
            [InlineKeyboardButton("تعديل فترات الانتظار", callback_data="edit_intervals")],
            [InlineKeyboardButton("رجوع", callback_data="main_menu")]
        ]
    )

def get_messages_menu():
    buttons = []
    for msg_id, msg_data in MESSAGES.items():
        status = "✅" if msg_data['enabled'] else "❌"
        buttons.append([InlineKeyboardButton(f"{status} رسالة {msg_id}", callback_data=f"view_msg_{msg_id}")])
    
    buttons.append([InlineKeyboardButton("➕ إضافة رسالة جديدة", callback_data="add_new_message")])
    buttons.append([InlineKeyboardButton("رجوع", callback_data="main_menu")])
    return InlineKeyboardMarkup(buttons)

def get_message_actions(msg_id):
    msg_data = MESSAGES.get(msg_id, {})
    status_text = "تعطيل" if msg_data.get('enabled', True) else "تفعيل"
    
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(f"تعديل الانتظار ({msg_data.get('wait_time', 300)} ث)", callback_data=f"edit_wait_{msg_id}")],
            [InlineKeyboardButton(status_text, callback_data=f"toggle_msg_{msg_id}")],
            [InlineKeyboardButton("حذف الرسالة", callback_data=f"delete_msg_{msg_id}")],
            [InlineKeyboardButton("رجوع", callback_data="messages_menu")]
        ]
    )

def get_accounts_menu():
    buttons = []
    for session_name in USERBOT_SESSIONS.keys():
        buttons.append([InlineKeyboardButton(f"✅ {session_name}", callback_data=f"remove_account_{session_name}")])
    
    buttons.append([InlineKeyboardButton("➕ إضافة حساب", callback_data="add_account")])
    buttons.append([InlineKeyboardButton("رجوع", callback_data="main_menu")])
    return InlineKeyboardMarkup(buttons)

# --- دوال مساعدة ---
def extract_links(text):
    """استخراج جميع روابط تليجرام من النص"""
    pattern = r"(https?://t\.me/(?:\+|joinchat/)?[\w-]+)"
    return re.findall(pattern, text)

def is_sleep_time():
    """التحقق مما إذا كان الوقت الحالي هو وقت النوم"""
    if not SETTINGS['sleep_mode']:
        return False
    now_hour = time.localtime().tm_hour
    start = SETTINGS['sleep_start']
    end = SETTINGS['sleep_end']
    
    if start < end:
        return start <= now_hour < end
    else: # يمر عبر منتصف الليل
        return now_hour >= start or now_hour < end

def get_post_interval():
    """حساب الفاصل الزمني بناءً على وضع الحفظ"""
    if SETTINGS['save_mode']:
        return random.randint(SETTINGS['post_interval_min'], SETTINGS['post_interval_max'])
    else:
        return SETTINGS['post_interval_min'] # استخدام الحد الأدنى كفاصل ثابت

# --- معالج الأوامر النصية (للبدء) ---
@app.on_message(filters.user(ADMIN_ID) & filters.command("start", prefixes="/"))
async def start_command_handler(client, message):
    await client.send_message(message.chat.id, "مرحباً بك في سورس النشر المتطور!", reply_markup=get_main_menu())

# --- معالج الرسائل النصية (للانضمام، تسجيل الدخول، تعيين الرسالة) ---
@app.on_message(filters.user(ADMIN_ID) & ~filters.command(["start"]))
async def main_message_handler(client, message):
    user_id = message.from_user.id
    state = waiting_for_input.get(user_id)

    # 1. معالج تعيين رسالة النشر
    if state == 'waiting_for_message':
        msg_id = str(len(MESSAGES) + 1)
        MESSAGES[msg_id] = {
            'chat_id': message.chat.id,
            'msg_id': message.id,
            'wait_time': SETTINGS['post_interval_min'],
            'enabled': True
        }
        save_data()
        del waiting_for_input[user_id]
        await message.reply_text(f"✅ **تم حفظ الرسالة رقم {msg_id} بنجاح!**\n\nيمكنك الآن إدارتها من قائمة 'رسائلي'.", reply_markup=get_main_menu())
        return

    # 2. معالج تسجيل الدخول (إدخال الكود)
    if state and state.startswith('waiting_for_code_'):
        code = message.text.strip()
        session_name = str(user_id)
        phone_number = waiting_for_input[user_id]['phone']
        phone_code_hash = waiting_for_input[user_id]['hash']
        
        try:
            user_client = Client(session_name, api_id=API_ID, api_hash=API_HASH)
            await user_client.connect()
            
            await user_client.sign_in(
                phone_number=phone_number,
                phone_code_hash=phone_code_hash,
                phone_code=code
            )
            
            USERBOT_SESSIONS[session_name] = user_client
            del waiting_for_input[user_id]
            await message.reply_text("🎉 **تم تسجيل الدخول بنجاح!**\n\nيمكنك الآن استخدام هذا الحساب للنشر.", reply_markup=get_main_menu())
            return
            
        except PhoneCodeInvalid:
            await message.reply_text("❌ **كود التحقق غير صحيح!**\n\nيرجى إعادة المحاولة أو إلغاء العملية.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("إلغاء", callback_data="cancel_login")]]))
            return
            
        except Exception as e:
            await message.reply_text(f"❌ **حدث خطأ أثناء تسجيل الدخول:** {e}", reply_markup=get_main_menu())
            return

    # 3. معالج تسجيل الدخول (إدخال رقم الهاتف)
    if state == 'waiting_for_phone':
        phone_number = message.text.strip()
        session_name = str(user_id)
        
        try:
            user_client = Client(session_name, api_id=API_ID, api_hash=API_HASH)
            sent_code = await user_client.send_code(phone_number)
            
            waiting_for_input[user_id] = {'state': f'waiting_for_code_{phone_number}', 'phone': phone_number, 'hash': sent_code.phone_code_hash}
            await message.reply_text("✅ **تم إرسال كود التحقق!**\n\nيرجى إرسال الكود الذي وصلك على تيليجرام الآن.")
            return
            
        except PhoneNumberInvalid:
            await message.reply_text("❌ **رقم الهاتف غير صحيح!**\n\nيرجى التأكد من إدخال الرقم بصيغة دولية صحيحة (مثال: +96650xxxxxxx).", reply_markup=get_main_menu())
            del waiting_for_input[user_id]
            return
            
        except Exception as e:
            await message.reply_text(f"❌ **حدث خطأ أثناء إرسال الكود:** {e}", reply_markup=get_main_menu())
            del waiting_for_input[user_id]
            return

    # 4. معالج الانضمام التلقائي
    links = extract_links(message.text)
    if not links:
        return

    if not USERBOT_SESSIONS:
        await message.reply_text("⚠️ **لا يوجد حسابات مضافة!**\n\nيرجى إضافة حسابك أولاً عبر زر '➕ إضافة حساب' ليتمكن البوت من الانضمام.", reply_markup=get_main_menu())
        return

    # استخدام أول حساب مضاف للانضمام
    user_client = list(USERBOT_SESSIONS.values())[0]
    
    await message.reply_text(f"🚀 تم اكتشاف {len(links)} رابط. جاري الانضمام بواسطة الحساب المضاف...")
    
    success = 0
    for link in tqdm(links, desc="الانضمام"):
        try:
            await user_client.join_chat(link)
            success += 1
            await asyncio.sleep(1)
        except FloodWait as e:
            await message.reply_text(f"⚠️ حماية تليجرام: يجب الانتظار {e.value} ثانية.")
            await asyncio.sleep(e.value)
        except Exception as e:
            print(f"خطأ في الانضمام لـ {link}: {e}")

    await message.reply_text(f"✅ اكتمل الانضمام! (نجاح: {success} | فشل: {len(links)-success})")

# --- دالة النشر السريع (باستخدام الحسابات المضافة) ---
async def fast_poster():
    global is_posting
    
    if not USERBOT_SESSIONS:
        await app.send_message(ADMIN_ID, "❌ **فشل النشر:** لا يوجد حسابات مضافة للنشر بها.", reply_markup=get_main_menu())
        is_posting = False
        return

    enabled_messages = {k: v for k, v in MESSAGES.items() if v['enabled']}
    if not enabled_messages:
        await app.send_message(ADMIN_ID, "❌ **فشل النشر:** لا توجد رسائل مفعّلة للنشر.", reply_markup=get_main_menu())
        is_posting = False
        return

    while is_posting:
        if is_sleep_time():
            await app.send_message(ADMIN_ID, "😴 **وضع النوم مفعل:** سيتوقف النشر مؤقتاً حتى انتهاء فترة النوم.", reply_markup=get_main_menu())
            await asyncio.sleep(3600) # انتظار ساعة قبل التحقق مرة أخرى
            continue

        for session_name, user_client in USERBOT_SESSIONS.items():
            if not is_posting: break
            
            try:
                async for dialog in user_client.get_dialogs():
                    if not is_posting: break
                    
                    if dialog.chat.type in [ChatType.GROUP, ChatType.SUPERGROUP, ChatType.CHANNEL]:
                        for msg_id, msg_data in enabled_messages.items():
                            try:
                                # 1. النشر باسم الحساب المضاف
                                await user_client.copy_message(
                                    chat_id=dialog.chat.id,
                                    from_chat_id=msg_data['chat_id'],
                                    message_id=msg_data['msg_id']
                                )
                                
                                # 2. إضافة الطابع الزمني (اختياري)
                                if SETTINGS['timestamp']:
                                    await user_client.send_message(
                                        dialog.chat.id,
                                        f"**تم النشر في:** {time.strftime('%Y-%m-%d %H:%M:%S')}",
                                        disable_notification=True
                                    )
                                
                                print(f"✅ نُشر بواسطة {session_name} في: {dialog.chat.title}")
                                
                                # 3. الانتظار بناءً على الرسالة ووضع الحفظ
                                wait_time = msg_data['wait_time']
                                if SETTINGS['save_mode']:
                                    wait_time = random.randint(wait_time, wait_time + 300) # إضافة 5 دقائق عشوائية
                                    
                                await asyncio.sleep(wait_time)
                                
                            except FloodWait as e:
                                await asyncio.sleep(e.value)
                            except Exception as e:
                                print(f"❌ فشل في {dialog.chat.title} بواسطة {session_name}: {e}")
            except Exception as e:
                print(f"❌ فشل في الوصول لمحادثات الجلسة {session_name}: {e}")
        
        print("🏁 انتهت الدورة. إعادة التشغيل فوراً...")
        await asyncio.sleep(1)

# --- معالج الأزرار التفاعلية ---
@app.on_callback_query(filters.user(ADMIN_ID))
async def callback_handler(client, callback_query: CallbackQuery):
    global is_posting
    user_id = callback_query.from_user.id
    data = callback_query.data
    await callback_query.answer()
    
    # --- القائمة الرئيسية ---
    if data == "main_menu":
        await callback_query.edit_message_text("⚡ **لوحة تحكم سورس النشر المتطور** ⚡", reply_markup=get_main_menu())
        return

    # --- بدء/إيقاف النشر ---
    elif data == "start_post":
        if is_posting:
            await callback_query.edit_message_text("⚠️ النشر يعمل بالفعل!", reply_markup=get_main_menu())
            return
        is_posting = True
        await callback_query.edit_message_text(f"🚀 **بدأ الإرسال بواسطة {len(USERBOT_SESSIONS)} حساب!**", reply_markup=get_main_menu())
        asyncio.create_task(fast_poster())

    elif data == "stop_post":
        is_posting = False
        await callback_query.edit_message_text("🛑 **تم إيقاف الإرسال.**", reply_markup=get_main_menu())

    # --- إدارة الرسائل ---
    elif data == "messages_menu":
        await callback_query.edit_message_text("📝 **إدارة الرسائل المجدولة**", reply_markup=get_messages_menu())

    elif data == "add_new_message":
        waiting_for_input[user_id] = 'waiting_for_message'
        await callback_query.edit_message_text(
            "**الآن، أرسل الرسالة (نص، صورة، فيديو، إلخ) التي تريد إضافتها للنشر.**",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("إلغاء", callback_data="main_menu")]])
        )

    elif data.startswith("view_msg_"):
        msg_id = data.split("_")[-1]
        await callback_query.edit_message_text(f"**إدارة الرسالة رقم {msg_id}**", reply_markup=get_message_actions(msg_id))

    elif data.startswith("toggle_msg_"):
        msg_id = data.split("_")[-1]
        MESSAGES[msg_id]['enabled'] = not MESSAGES[msg_id]['enabled']
        save_data()
        await callback_query.edit_message_text(f"**إدارة الرسالة رقم {msg_id}**", reply_markup=get_message_actions(msg_id))

    elif data.startswith("delete_msg_"):
        msg_id = data.split("_")[-1]
        del MESSAGES[msg_id]
        save_data()
        await callback_query.edit_message_text("✅ **تم حذف الرسالة بنجاح.**", reply_markup=get_messages_menu())

    # --- إدارة الحسابات ---
    elif data == "accounts_menu":
        await callback_query.edit_message_text("👤 **إدارة حسابات النشر**", reply_markup=get_accounts_menu())

    elif data == "add_account":
        waiting_for_input[user_id] = 'waiting_for_phone'
        await callback_query.edit_message_text(
            "**لإضافة حسابك، يرجى إرسال رقم هاتفك بصيغة دولية صحيحة.**\n\n"
            "مثال: `+96650xxxxxxx`",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("إلغاء", callback_data="cancel_login")]])
        )

    elif data.startswith("remove_account_"):
        session_name = data.split("_")[-1]
        try:
            await USERBOT_SESSIONS[session_name].stop()
            del USERBOT_SESSIONS[session_name]
            os.remove(f"{session_name}.session")
            await callback_query.edit_message_text(f"✅ **تم حذف الجلسة {session_name} بنجاح.**", reply_markup=get_accounts_menu())
        except Exception as e:
            await callback_query.edit_message_text(f"❌ **فشل حذف الجلسة:** {e}", reply_markup=get_accounts_menu())

    elif data == "cancel_login":
        if user_id in waiting_for_input:
            del waiting_for_input[user_id]
        await callback_query.edit_message_text("❌ **تم إلغاء العملية.**", reply_markup=get_main_menu())

    # --- الإعدادات ---
    elif data == "settings_menu":
        await callback_query.edit_message_text("⚙️ **إعدادات النشر والأمان**", reply_markup=get_settings_menu())

    elif data == "toggle_save_mode":
        SETTINGS['save_mode'] = not SETTINGS['save_mode']
        save_data()
        await callback_query.edit_message_text("⚙️ **إعدادات النشر والأمان**", reply_markup=get_settings_menu())

    elif data == "toggle_sleep_mode":
        SETTINGS['sleep_mode'] = not SETTINGS['sleep_mode']
        save_data()
        await callback_query.edit_message_text("⚙️ **إعدادات النشر والأمان**", reply_markup=get_settings_menu())

    elif data == "toggle_timestamp":
        SETTINGS['timestamp'] = not SETTINGS['timestamp']
        save_data()
        await callback_query.edit_message_text("⚙️ **إعدادات النشر والأمان**", reply_markup=get_settings_menu())

    # --- المجموعات المضافة (تم دمجها مع الانضمام التلقائي) ---
    elif data == "groups_menu":
        await callback_query.edit_message_text(
            "**إدارة المجموعات المضافة**\n\n"
            "لإضافة مجموعة: فقط أرسل رابط المجموعة في المحادثة وسيقوم الحساب المضاف بالانضمام إليها تلقائياً.\n"
            "لإدارة المجموعات: يمكنك استخدام أي مدير جلسات (Session Manager) لعرض المجموعات التي انضم إليها الحساب المضاف.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("رجوع", callback_data="main_menu")]])
        )

# --- تشغيل البوت ---
if __name__ == "__main__":
    load_data()
    print("🚀 البوت جاهز للعمل...")
    app.run(load_userbots())
