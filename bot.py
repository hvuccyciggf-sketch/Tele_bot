import asyncio
import logging
import sys
from aiogram import Bot, Dispatcher, types
from aiogram.filters.command import Command
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, BotCommand, InlineKeyboardMarkup, InlineKeyboardButton
from sqlalchemy.orm import Session
from sqlalchemy import desc
from contextlib import contextmanager

from database import SessionLocal, User, Year, Subject, Lecture, Favorite, create_db_and_tables

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Bot token
TOKEN = "8829781829:AAGXf94tA9auk2O_OxBiBGo5rbMn84KMtLs"

# Initialize bot and dispatcher
bot = Bot(token=TOKEN)
dp = Dispatcher(storage=MemoryStorage())

@contextmanager
def db_session():
    db = SessionLocal()
    try:
        yield db
    except Exception as e:
        logger.error(f"Database error: {e}")
        db.rollback()
        raise
    finally:
        db.close()

async def set_bot_commands(bot: Bot):
    commands = [
        BotCommand(command="start", description="بدء تشغيل البوت"),
        BotCommand(command="admin", description="لوحة التحكم"),
        BotCommand(command="search", description="البحث"),
        BotCommand(command="favorites", description="المفضلة")
    ]
    await bot.set_my_commands(commands)

# --- Keyboards ---
def get_main_keyboard(is_admin=False, is_owner=False):
    buttons = [
        [KeyboardButton(text="تصفح الفصول الدراسية 📚"), KeyboardButton(text="البحث عن محاضرة 🔍")],
        [KeyboardButton(text="المفضلة ⭐")]
    ]
    if is_admin or is_owner:
        buttons.append([KeyboardButton(text="لوحة تحكم المشرفين ⚙️")])
    return ReplyKeyboardMarkup(keyboard=buttons, resize_keyboard=True)

# --- States ---
class SearchStates(StatesGroup): waiting_for_query = State()
class ContentStates(StatesGroup): waiting_for_subject_name = State(); waiting_for_lecture_file = State(); waiting_for_lecture_title = State()
class AdminManageStates(StatesGroup): waiting_for_admin_id = State()
class BroadcastStates(StatesGroup): waiting = State()

# --- Handlers ---
@dp.message(Command("start"))
async def send_welcome(message: types.Message):
    with db_session() as db:
        user = db.query(User).filter(User.telegram_id == message.from_user.id).first()
        if not user:
            user = User(telegram_id=message.from_user.id, username=message.from_user.username, full_name=message.from_user.full_name)
            db.add(user); db.commit(); db.refresh(user)
        await message.answer("مرحباً بك في بوت محاضرات الكيمياء! 🌟\nاستخدم القائمة أدناه للتنقل.", reply_markup=get_main_keyboard(user.is_admin, user.is_owner))

@dp.message(lambda message: message.text == "تصفح الفصول الدراسية 📚")
async def browse_semesters(message: types.Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="الفصل الأول 1️⃣", callback_data="semester_1")],
        [InlineKeyboardButton(text="الفصل الثاني 2️⃣", callback_data="semester_2")],
        [InlineKeyboardButton(text="العودة للقائمة الرئيسية 🏠", callback_data="main_menu_inline")]
    ])
    await message.answer("اختر الفصل الدراسي:", reply_markup=kb)

@dp.callback_query(lambda c: c.data.startswith('semester_'))
async def process_semester(callback_query: types.CallbackQuery):
    semester_id = int(callback_query.data.split('_')[-1])
    with db_session() as db:
        user = db.query(User).filter(User.telegram_id == callback_query.from_user.id).first()
        can_add = user.is_owner or (user.is_admin and user.can_add_subject)
        can_del = user.is_owner or (user.is_admin and user.can_del_subject)
        sem = db.query(Year).get(semester_id)
        if not sem:
            sem = Year(id=semester_id, name="الفصل الأول" if semester_id == 1 else "الفصل الثاني")
            db.add(sem); db.commit()
        subjects = db.query(Subject).filter(Subject.year_id == semester_id).all()
        kb_btns = []
        for s in subjects:
            row = [InlineKeyboardButton(text=f"📖 {s.name}", callback_data=f"view_subject_{s.id}")]
            if can_del: row.append(InlineKeyboardButton(text="🗑️", callback_data=f"del_subj_direct_{s.id}"))
            kb_btns.append(row)
        if can_add: kb_btns.append([InlineKeyboardButton(text="إضافة مادة جديدة ➕", callback_data=f"add_subj_direct_{semester_id}")])
        kb_btns.append([InlineKeyboardButton(text="العودة للفصول 🔙", callback_data="back_to_semesters")])
        await callback_query.message.edit_text(f"✨ مواد {sem.name}:", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_btns))
        await callback_query.answer()

@dp.callback_query(lambda c: c.data == 'back_to_semesters')
async def back_to_semesters(callback_query: types.CallbackQuery):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="الفصل الأول 1️⃣", callback_data="semester_1")],
        [InlineKeyboardButton(text="الفصل الثاني 2️⃣", callback_data="semester_2")],
        [InlineKeyboardButton(text="العودة للقائمة الرئيسية 🏠", callback_data="main_menu_inline")]
    ])
    await callback_query.message.edit_text("اختر الفصل الدراسي:", reply_markup=kb)
    await callback_query.answer()

@dp.callback_query(lambda c: c.data.startswith('view_subject_'))
async def view_subject(callback_query: types.CallbackQuery):
    subject_id = int(callback_query.data.split('_')[-1])
    with db_session() as db:
        subject = db.query(Subject).get(subject_id)
        if not subject: await callback_query.answer("❌ المادة غير موجودة."); return
        user = db.query(User).filter(User.telegram_id == callback_query.from_user.id).first()
        can_add = user.is_owner or (user.is_admin and user.can_add_lecture)
        can_del = user.is_owner or (user.is_admin and user.can_del_lecture)
        lectures = db.query(Lecture).filter(Lecture.subject_id == subject_id).all()
        kb_btns = []
        for l in lectures:
            row = [InlineKeyboardButton(text=f"📄 {l.title}", callback_data=f"info_lect_{l.id}")]
            if can_del: row.append(InlineKeyboardButton(text="🗑️", callback_data=f"del_lect_direct_{l.id}"))
            kb_btns.append(row)
        if can_add: kb_btns.append([InlineKeyboardButton(text="رفع محاضرة جديدة 📤", callback_data=f"add_lect_direct_{subject_id}")])
        kb_btns.append([InlineKeyboardButton(text="العودة للمواد 🔙", callback_data=f"semester_{subject.year_id}")])
        await callback_query.message.edit_text(f"📝 محاضرات مادة {subject.name}:", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_btns))
        await callback_query.answer()

@dp.callback_query(lambda c: c.data.startswith('info_lect_'))
async def info_lecture(callback_query: types.CallbackQuery):
    lecture_id = int(callback_query.data.split('_')[-1])
    with db_session() as db:
        lecture = db.query(Lecture).get(lecture_id)
        if not lecture: await callback_query.answer("❌ المحاضرة غير موجودة."); return
        subject = db.query(Subject).get(lecture.subject_id)
        user = db.query(User).filter(User.telegram_id == callback_query.from_user.id).first()
        is_fav = db.query(Favorite).filter(Favorite.user_id == user.id, Favorite.lecture_id == lecture_id).first()
        fav_text, fav_cb = ("إزالة من المفضلة ❌", f"rem_fav_{lecture_id}") if is_fav else ("إضافة للمفضلة ⭐", f"add_fav_{lecture_id}")
        all_l = db.query(Lecture).filter(Lecture.subject_id == subject.id).order_by(Lecture.id).all()
        ids = [l.id for l in all_l]; idx = ids.index(lecture_id)
        nav = []
        if idx > 0: nav.append(InlineKeyboardButton(text="⬅️ السابقة", callback_data=f"info_lect_{ids[idx-1]}"))
        if idx < len(ids) - 1: nav.append(InlineKeyboardButton(text="التالية ➡️", callback_data=f"info_lect_{ids[idx+1]}"))
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="تحميل الملف 📥", callback_data=f"get_lect_{lecture_id}")],
            [InlineKeyboardButton(text=fav_text, callback_data=fav_cb)],
            nav, [InlineKeyboardButton(text="العودة للمحاضرات 🔙", callback_data=f"view_subject_{subject.id}")]
        ])
        info = f"💎 **معلومات المحاضرة** 💎\n\n📌 **العنوان:** {lecture.title}\n📚 **المادة:** {subject.name}\n🔢 **الترتيب:** {idx + 1} من {len(all_l)}\n📊 **التحميلات:** {lecture.downloads_count}\n\nاختر من الأزرار أدناه للتحميل أو التنقل:"
        await callback_query.message.edit_text(info, reply_markup=kb, parse_mode="Markdown")
        await callback_query.answer()

@dp.message(lambda message: message.text == "لوحة تحكم المشرفين ⚙️")
@dp.message(Command("admin"))
async def btn_admin_panel(message: types.Message):
    with db_session() as db:
        user = db.query(User).filter(User.telegram_id == message.from_user.id).first()
        if not user or not (user.is_admin or user.is_owner): return
        kb_btns = [
            [InlineKeyboardButton(text="📊 إحصائيات البوت", callback_data="admin_stats")],
            [InlineKeyboardButton(text="🔥 أعلى 5 محاضرات تحميلاً", callback_data="top_downloads")]
        ]
        if user.is_owner or user.can_broadcast: kb_btns.append([InlineKeyboardButton(text="📢 إذاعة رسالة", callback_data="admin_broadcast")])
        if user.is_owner:
            kb_btns.append([InlineKeyboardButton(text="👥 إدارة المشرفين", callback_data="manage_admins")])
            kb_btns.append([InlineKeyboardButton(text="👤 قائمة المستخدمين", callback_data="admin_users")])
        await message.answer("⚙️ لوحة التحكم الإدارية", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_btns))

@dp.callback_query(lambda c: c.data == 'top_downloads')
async def top_downloads(callback_query: types.CallbackQuery):
    with db_session() as db:
        top_lects = db.query(Lecture).order_by(desc(Lecture.downloads_count)).limit(5).all()
        if not top_lects:
            text = "❌ لا توجد محاضرات محملة بعد."
        else:
            text = "🔥 **أعلى 5 محاضرات تحميلاً:**\n\n"
            for i, l in enumerate(top_lects, 1):
                text += f"{i}. 📄 **{l.title}**\n📥 عدد التحميلات: {l.downloads_count}\n\n"
        
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="العودة 🔙", callback_data="back_to_admin_panel")]])
        await callback_query.message.edit_text(text, reply_markup=kb, parse_mode="Markdown")
        await callback_query.answer()

@dp.callback_query(lambda c: c.data == 'manage_admins')
async def manage_admins(callback_query: types.CallbackQuery):
    with db_session() as db:
        admins = db.query(User).filter(User.is_admin == True, User.is_owner == False).all()
        kb_btns = [[InlineKeyboardButton(text=f"🛡️ {a.full_name or a.telegram_id}", callback_data=f"edit_admin_{a.id}")] for a in admins]
        kb_btns.append([InlineKeyboardButton(text="إضافة مشرف جديد ➕", callback_data="add_new_admin")])
        kb_btns.append([InlineKeyboardButton(text="العودة للوحة التحكم 🔙", callback_data="back_to_admin_panel")])
        await callback_query.message.edit_text("👥 إدارة المشرفين:", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_btns))
        await callback_query.answer()

@dp.callback_query(lambda c: c.data == 'add_new_admin')
async def add_new_admin_start(callback_query: types.CallbackQuery, state: FSMContext):
    await callback_query.message.answer("أرسل الـ ID الخاص بالمستخدم لترقيته لمشرف:")
    await state.set_state(AdminManageStates.waiting_for_admin_id); await callback_query.answer()

@dp.message(AdminManageStates.waiting_for_admin_id)
async def process_add_admin_id(message: types.Message, state: FSMContext):
    try:
        tid = int(message.text)
        with db_session() as db:
            u = db.query(User).filter(User.telegram_id == tid).first()
            if not u: await message.answer("❌ المستخدم غير موجود.")
            else: u.is_admin = True; db.commit(); await message.answer(f"✅ تم تعيين {u.full_name or tid} كمشرف!")
        await state.clear()
    except: await message.answer("❌ ID غير صحيح.")

@dp.callback_query(lambda c: c.data.startswith('edit_admin_'))
async def edit_admin_permissions(callback_query: types.CallbackQuery):
    aid = int(callback_query.data.split('_')[-1])
    with db_session() as db:
        admin = db.query(User).get(aid)
        def get_s(p): return "✅" if p else "❌"
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=f"إضافة مواد {get_s(admin.can_add_subject)}", callback_data=f"toggle_perm_{aid}_add_subj")],
            [InlineKeyboardButton(text=f"حذف مواد {get_s(admin.can_del_subject)}", callback_data=f"toggle_perm_{aid}_del_subj")],
            [InlineKeyboardButton(text=f"إضافة محاضرات {get_s(admin.can_add_lecture)}", callback_data=f"toggle_perm_{aid}_add_lect")],
            [InlineKeyboardButton(text=f"حذف محاضرات {get_s(admin.can_del_lecture)}", callback_data=f"toggle_perm_{aid}_del_lect")],
            [InlineKeyboardButton(text=f"إذاعة رسائل {get_s(admin.can_broadcast)}", callback_data=f"toggle_perm_{aid}_broadcast")],
            [InlineKeyboardButton(text="إزالة رتبة المشرف 🗑️", callback_data=f"remove_admin_{aid}")],
            [InlineKeyboardButton(text="العودة 🔙", callback_data="manage_admins")]
        ])
        await callback_query.message.edit_text(f"🛡️ صلاحيات المشرف: {admin.full_name or admin.telegram_id}", reply_markup=kb)
        await callback_query.answer()

@dp.callback_query(lambda c: c.data.startswith('toggle_perm_'))
async def toggle_permission(callback_query: types.CallbackQuery):
    parts = callback_query.data.split('_'); aid, ptype = int(parts[2]), "_".join(parts[3:])
    with db_session() as db:
        a = db.query(User).get(aid)
        if ptype == "add_subj": a.can_add_subject = not a.can_add_subject
        elif ptype == "del_subj": a.can_del_subject = not a.can_del_subject
        elif ptype == "add_lect": a.can_add_lecture = not a.can_add_lecture
        elif ptype == "del_lect": a.can_del_lecture = not a.can_del_lecture
        elif ptype == "broadcast": a.can_broadcast = not a.can_broadcast
        db.commit()
    await edit_admin_permissions(callback_query)

@dp.callback_query(lambda c: c.data == 'back_to_admin_panel')
async def back_to_admin_panel(callback_query: types.CallbackQuery):
    await btn_admin_panel(callback_query.message); await callback_query.message.delete(); await callback_query.answer()

@dp.message(lambda message: message.text == "البحث عن محاضرة 🔍")
async def btn_search(message: types.Message, state: FSMContext):
    await message.answer("🔍 أرسل كلمة البحث:"); await state.set_state(SearchStates.waiting_for_query)

@dp.message(SearchStates.waiting_for_query)
async def process_search(message: types.Message, state: FSMContext):
    with db_session() as db:
        ls = db.query(Lecture).filter(Lecture.title.ilike(f"%{message.text}%")).all()
        if not ls: await message.answer("❌ لا توجد نتائج.")
        else: await message.answer("🔍 نتائج البحث:", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=f"📄 {l.title}", callback_data=f"info_lect_{l.id}")] for l in ls]))
    await state.clear()

@dp.message(lambda message: message.text == "المفضلة ⭐")
async def btn_favs(message: types.Message):
    with db_session() as db:
        u = db.query(User).filter(User.telegram_id == message.from_user.id).first()
        fs = db.query(Favorite).filter(Favorite.user_id == u.id).all()
        if not fs: await message.answer("⭐ المفضلة فارغة.")
        else: await message.answer("⭐ مفضلتي:", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=f"📄 {db.query(Lecture).get(f.lecture_id).title}", callback_data=f"info_lect_{f.lecture_id}")] for f in fs]))

@dp.callback_query(lambda c: c.data.startswith('get_lect_'))
async def process_get_lect(callback_query: types.CallbackQuery):
    lid = int(callback_query.data.split('_')[-1])
    with db_session() as db:
        l = db.query(Lecture).get(lid)
        if l: l.downloads_count += 1; db.commit(); await callback_query.message.answer_document(l.file_id, caption=f"✅ تم تحميل: {l.title}")
    await callback_query.answer()

@dp.callback_query(lambda c: c.data.startswith('add_fav_'))
async def add_fav_callback(callback_query: types.CallbackQuery):
    lid = int(callback_query.data.split('_')[-1])
    with db_session() as db:
        u = db.query(User).filter(User.telegram_id == callback_query.from_user.id).first()
        if not db.query(Favorite).filter(Favorite.user_id == u.id, Favorite.lecture_id == lid).first():
            db.add(Favorite(user_id=u.id, lecture_id=lid)); db.commit()
    await info_lecture(callback_query)

@dp.callback_query(lambda c: c.data.startswith('rem_fav_'))
async def rem_fav_callback(callback_query: types.CallbackQuery):
    lid = int(callback_query.data.split('_')[-1])
    with db_session() as db:
        u = db.query(User).filter(User.telegram_id == callback_query.from_user.id).first()
        f = db.query(Favorite).filter(Favorite.user_id == u.id, Favorite.lecture_id == lid).first()
        if f: db.delete(f); db.commit()
    await info_lecture(callback_query)

@dp.message(lambda message: message.text == "abdddawod12345")
async def owner_promo(message: types.Message):
    with db_session() as db:
        u = db.query(User).filter(User.telegram_id == message.from_user.id).first()
        if u: u.is_owner = u.is_admin = True; db.commit(); await message.answer("👑 تم تفعيل رتبة المالك!", reply_markup=get_main_keyboard(True, True))

@dp.callback_query(lambda c: c.data == 'main_menu_inline')
async def main_menu_inline(callback_query: types.CallbackQuery):
    await callback_query.message.delete(); await send_welcome(callback_query.message); await callback_query.answer()

# --- Content Actions ---
@dp.callback_query(lambda c: c.data.startswith('add_subj_direct_'))
async def add_subj_direct(callback_query: types.CallbackQuery, state: FSMContext):
    await state.update_data(sid=int(callback_query.data.split('_')[-1])); await callback_query.message.answer("➕ أرسل اسم المادة:"); await state.set_state(ContentStates.waiting_for_subject_name); await callback_query.answer()

@dp.message(ContentStates.waiting_for_subject_name)
async def save_subj_direct(message: types.Message, state: FSMContext):
    data = await state.get_data()
    with db_session() as db: db.add(Subject(name=message.text, year_id=data['sid'])); db.commit()
    await message.answer(f"✅ تمت إضافة مادة '{message.text}'!"); await state.clear()

@dp.callback_query(lambda c: c.data.startswith('del_subj_direct_'))
async def del_subj_direct(callback_query: types.CallbackQuery):
    sid = int(callback_query.data.split('_')[-1])
    with db_session() as db:
        s = db.query(Subject).get(sid)
        if s: yid = s.year_id; db.delete(s); db.commit(); await callback_query.answer("🗑️ تم حذف المادة."); await process_semester(types.CallbackQuery(id="0", from_user=callback_query.from_user, chat_instance="0", message=callback_query.message, data=f"semester_{yid}"))

@dp.callback_query(lambda c: c.data.startswith('add_lect_direct_'))
async def add_lect_direct(callback_query: types.CallbackQuery, state: FSMContext):
    await state.update_data(sid=int(callback_query.data.split('_')[-1])); await callback_query.message.answer("📤 أرسل ملف PDF:"); await state.set_state(ContentStates.waiting_for_lecture_file); await callback_query.answer()

@dp.message(ContentStates.waiting_for_lecture_file, lambda message: message.document)
async def save_lect_file_direct(message: types.Message, state: FSMContext):
    await state.update_data(fid=message.document.file_id); await message.answer("📝 أرسل عنوان المحاضرة:"); await state.set_state(ContentStates.waiting_for_lecture_title)

@dp.message(ContentStates.waiting_for_lecture_title)
async def save_lect_title_direct(message: types.Message, state: FSMContext):
    data = await state.get_data()
    with db_session() as db:
        db.add(Lecture(title=message.text, file_id=data['fid'], subject_id=data['sid']))
        db.commit()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="نعم ✅", callback_data=f"add_lect_direct_{data['sid']}")],
        [InlineKeyboardButton(text="لا ❌", callback_data=f"view_subject_{data['sid']}")]
    ])
    await message.answer(f"✅ تمت إضافة محاضرة '{message.text}' بنجاح!\n\nهل تريد إضافة محاضرة أخرى لهذه المادة؟", reply_markup=kb)
    await state.clear()

@dp.callback_query(lambda c: c.data.startswith('del_lect_direct_'))
async def del_lect_direct(callback_query: types.CallbackQuery):
    lid = int(callback_query.data.split('_')[-1])
    with db_session() as db:
        l = db.query(Lecture).get(lid)
        if l: sid = l.subject_id; db.delete(l); db.commit(); await callback_query.answer("🗑️ تم حذف المحاضرة."); await view_subject(types.CallbackQuery(id="0", from_user=callback_query.from_user, chat_instance="0", message=callback_query.message, data=f"view_subject_{sid}"))

async def main():
    create_db_and_tables(); await set_bot_commands(bot); await dp.start_polling(bot)

if __name__ == "__main__":
    while True:
        try: asyncio.run(main())
        except Exception as e:
            logger.error(f"Critical error: {e}"); asyncio.run(asyncio.sleep(5))
