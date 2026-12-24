import os, re
from collections import defaultdict
from contextlib import asynccontextmanager
from dotenv import load_dotenv
from fastapi import FastAPI, Request, Form, File, UploadFile, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from pwdlib import PasswordHash
from sqlalchemy.exc import IntegrityError
from database import SessionLocal, Student, User, AcademicResult, ActivityMark, ActivitySchedule, init_db
from app.services.excel_parser import parse_excel
from app.services.study_planner import create_schedule, analyze_progress, generate_recommendation, DAYS, DEFAULT_RULES

#Хэширование пароля
load_dotenv()
SECRET_KEY = os.getenv("EDUTRACK_SECRET_KEY")
if not SECRET_KEY:
    raise RuntimeError(
        "Добавьте EDUTRACK_SECRET_KEY в файл .env"
    )
password_hash = PasswordHash.recommended()

#Инициализация веб-приложения
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app = FastAPI(
    title="EduTrack",
    description="Система мониторинга успеваемости студентов",
    lifespan=lifespan,
)

#Настройка сессии
app.add_middleware(
    SessionMiddleware,
    secret_key=SECRET_KEY,
    same_site="lax",
    https_only=False,
)

#Подключение CSS-стилей
app.mount(
    "/static",
    StaticFiles(directory="static"),
    name="static",
)
#Подключение HTML-шаблонов
templates = Jinja2Templates(directory="templates")

#Определяет активного пользователя
def get_current_user(request: Request):
    user_id = request.session.get("user_id")
    if user_id is None:
        return None
    with SessionLocal() as db:
        user = db.get(User, user_id)
        if user is None:
            return None
        return {
            "id": user.id,
            "username": user.username,
            "student_id": user.student_id,
        }

#Проверка доступа
def require_student(request: Request):
    user = get_current_user(request)
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Необходима авторизация",
        )
    if user["student_id"] is None:
        raise HTTPException(
            status_code=403,
            detail="Профиль студента не привязан",
        )
    return user

#Получение ФИО, группы
def extract_student_info(text):
    if not text:
        return None, None
    text = str(text).strip()
    match = re.fullmatch(
        r"(.+?)\s+([А-ЯЁA-Z0-9]+-\d+[А-ЯЁA-Z0-9]*)",
        text,
    )
    if match:
        return match.group(1).strip(), match.group(2)
    return text, None

#Отображение HTML
def render_page(request, template_name, context=None, status=200):
    return templates.TemplateResponse(
        request=request,
        name=template_name,
        context=context or {},
        status_code=status,
    )

#Страница входа
@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    if get_current_user(request):
        return RedirectResponse("/", status_code=303)
    return render_page(
        request,
        "login.html",
        {"error": None},
    )

#Проверка логина и пароля
@app.post("/login")
def login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
):
    with SessionLocal() as db:
        user = (
            db.query(User)
            .filter(User.username == username)
            .first()
        )
        if (
            user is None
            or not password_hash.verify(
                password,
                user.password_hash,
            )
        ):
            return render_page(
                request,
                "login.html",
                {"error": "Неверный логин или пароль"},
                status=401,
            )
        request.session.clear()
        request.session["user_id"] = user.id
    return RedirectResponse("/", status_code=303)

#Страница регистрации
@app.get("/register", response_class=HTMLResponse)
def register_page(request: Request):
    if get_current_user(request):
        return RedirectResponse("/", status_code=303)
    return render_page(
        request,
        "register.html",
        {"error": None},
    )

#Форма регистрации
@app.post("/register")
def register(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
):
    username = username.strip()
    if len(username) < 3 or len(password) < 8:
        return render_page(
            request,
            "register.html",
            {
                "error": (
                    "Логин — минимум 3 символа, "
                    "пароль — минимум 8 символов"
                )
            },
            status=400,
        )
    with SessionLocal() as db:
        existing = (
            db.query(User)
            .filter(User.username == username)
            .first()
        )
        if existing:
            return render_page(
                request,
                "register.html",
                {"error": "Логин уже занят"},
                status=400,
            )
        student = Student(
            name=username,
            group="Не указана",
        )
        db.add(student)
        db.flush()
        user = User(
            username=username,
            password_hash=password_hash.hash(password),
            student_id=student.id,
        )
        db.add(user)
        try:
            db.flush()
            new_user_id = user.id
            db.commit()
        except IntegrityError:
            db.rollback()
            return render_page(
                request,
                "register.html",
                {"error": "Не удалось создать аккаунт"},
                status=400,
            )
        request.session.clear()
        request.session["user_id"] = new_user_id
    return RedirectResponse("/", status_code=303)

#Выход из аккаунта
@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse(
        "/login",
        status_code=303,
    )

#Главная страница
@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    user = get_current_user(request)
    if user is None:
        return RedirectResponse("/login", status_code=303)
    student_info = None
    if user["student_id"] is not None:
        with SessionLocal() as db:
            student = db.get(
                Student,
                user["student_id"],
            )
            if student:
                student_info = {
                    "id": student.id,
                    "name": student.name,
                    "group": student.group,
                }
    return render_page(
        request,
        "index.html",
        {
            "user": user,
            "student": student_info,
        },
    )

#Изменение блока в отслеживаемые лабы
@app.post("/disciplines/{discipline_id}/track")
def toggle_tracking(
    request: Request,
    discipline_id: int,
    semester: int = Form(...)
):
    user = require_student(request)
    with SessionLocal() as db:
        discipline = db.get(
            AcademicResult,
            discipline_id
        )
        if discipline is None:
            raise HTTPException(
                404, "Дисциплина не найдена"
            )
        if discipline.student_id != user["student_id"]:
            raise HTTPException(
                403, "Нет доступа к дисциплине"
            )
        if discipline.semester != semester:
            raise HTTPException(
                400, "Неверный семестр"
            )
        discipline.is_tracked = not discipline.is_tracked
        db.commit()
    return RedirectResponse(
        url=f"/student/{user['student_id']}?semester={semester}",
        status_code=303
    )

#Выводит страницу Мои дисциплины
@app.get("/disciplines", response_class=HTMLResponse)
def disciplines_page(request: Request):
    user = get_current_user(request)
    if user is None:
        return RedirectResponse("/login", status_code=303)
    if user["student_id"] is None:
        raise HTTPException(403, "Профиль не привязан")
    with SessionLocal() as db:
        student = db.get(Student, user["student_id"])
        if student is None:
            raise HTTPException(404, "Студент не найден")
        #Получение и сортировка данных по семестру
        results = (
            db.query(AcademicResult)
            .filter(
                AcademicResult.student_id == student.id
            )
            .order_by(
                AcademicResult.semester,
                AcademicResult.discipline_name,
            )
            .all()
        )
        #Группировка по блокам дисциплин
        semesters = defaultdict(list)
        for result in results:
            semesters[result.semester].append({
                "name": result.discipline_name,
                "cycle": result.cycle,
                "exam": result.exam_grade,
                "credit": result.credit_passed,
                "credits": result.credits,
                "details": result.assessment_details or {},
            })
        student_name = student.name
        total = len(results)
    return render_page(
        request,
        "disciplines.html",
        {
            "student_name": student_name,
            "semesters": dict(semesters),
            "total": total,
        },
    )

#Страница импорта из Excel
@app.post("/disciplines/import")
async def import_disciplines(
    request: Request,
    file: UploadFile = File(...),
):
    user = require_student(request)
    if (
        not file.filename
        or not file.filename.lower().endswith(".xlsx")
    ):
        raise HTTPException(400, "Нужен файл .xlsx")
    max_size = 5 * 1024 * 1024
    content = await file.read(max_size + 1)
    if len(content) > max_size:
        raise HTTPException(413, "Файл слишком большой")
    try:
        parsed = parse_excel(content)
    except Exception as exc:
        raise HTTPException(
            400,
            "Не удалось прочитать Excel-файл",
        ) from exc
    disciplines = parsed.get("disciplines", [])
    if not disciplines:
        raise HTTPException(
            400,
            "В Excel не найдены дисциплины",
        )
    full_name, group_name = extract_student_info(
        parsed.get("student_info")
    )
    prepared = []
    seen = set()
    #Проверка данных
    for item in disciplines:
        semester = item.get("semester")
        name = item.get("discipline_name")
        lab_hours = item.get("lab_hours")
        if semester is None or not name:
            raise HTTPException(
                400,
                "Некорректная запись дисциплины",
            )
        #Правило 4 пары лабы = 1 лаба на студента
        if lab_hours is None:
            lab_count = None
        elif (
            isinstance(lab_hours, bool)
            or not isinstance(lab_hours, int)
            or lab_hours < 0
            or lab_hours % 4 != 0
        ):
            raise HTTPException(
                400,
                f"Некорректные лабораторные часы: {lab_hours}",
            )
        else:
            lab_count = lab_hours // 4
        #Передача кол-во лекций и практик
        lecture_hours = item.get("lecture_hours")
        practice_hours = item.get("practice_hours")
        for value in (lecture_hours, practice_hours):
            if value is not None and (
                isinstance(value, bool)
                or not isinstance(value, int)
                or value < 0
            ):
                raise HTTPException(
                    400,
                    "Некорректные часы занятий",
                )
        record = {
            "semester": semester,
            "cycle": item.get("cycle"),
            "discipline_name": name,
            "discipline_code": item.get("discipline_id"),
            "lecture_hours": lecture_hours,
            "lab_count": lab_count,
            "practice_hours": practice_hours,
            "self_study_hours": item.get("self_study_hours"),
            "credits": item.get("credits"),
            "exam_grade": item.get("exam_grade"),
            "credit_passed": (
                None
                if item.get("credit_passed") is None
                else int(item["credit_passed"])
            ),
            "assessment_details": {
                key: item.get(key)
                for key in [
                    "rgr_grade",
                    "differentiated_credit_grade",
                    "coursework_grade",
                    "course_project_grade",
                    "practice_grade",
                    "control_work_grade",
                    "essay_grade",
                    "report_grade",
                ]
            },
        }
        identity = (semester, record["cycle"], name)
        if identity in seen:
            raise HTTPException(
                400,
                f"Повторяющаяся дисциплина: {name}",
            )
        seen.add(identity)
        prepared.append(record)
    #Сохранение в БД
    with SessionLocal() as db:
        student = db.get(Student, user["student_id"])
        if student is None:
            raise HTTPException(404, "Студент не найден")
        if full_name:
            student.name = full_name
        if group_name:
            student.group = group_name
        for record in prepared:
            academic_result = (
                db.query(AcademicResult)
                .filter(
                    AcademicResult.student_id == student.id,
                    AcademicResult.semester == record["semester"],
                    AcademicResult.cycle == record["cycle"],
                    AcademicResult.discipline_name
                    == record["discipline_name"],
                )
                .first()
            )
            if academic_result is None:
                academic_result = AcademicResult(
                    student_id=student.id,
                    **record,
                )
                db.add(academic_result)
                db.flush()
            else:
                for key, value in record.items():
                    setattr(academic_result, key, value)
            activities = {
                "lab": record["lab_count"],
                "lecture": record["lecture_hours"],
                "practice": record["practice_hours"],
            }
            for activity_type, count in activities.items():
                if count is None:
                    count = 0
                existing_marks = (
                    db.query(ActivityMark)
                    .filter(
                        ActivityMark.academic_result_id
                        == academic_result.id,
                        ActivityMark.activity_type
                        == activity_type,
                    )
                    .all()
                )
                existing_numbers = {
                    mark.number for mark in existing_marks
                }
                #Добавление в БД если их нет
                for number in range(1, count + 1):
                    if number not in existing_numbers:
                        db.add(
                            ActivityMark(
                                academic_result_id=academic_result.id,
                                activity_type=activity_type,
                                number=number,
                                status="pending",
                            )
                        )
                #Удаление лишнего
                for mark in existing_marks:
                    if mark.number > count:
                        db.delete(mark)
        db.commit()
    return RedirectResponse("/disciplines", status_code=303)

#Раздел моя успеваемость
@app.get("/student/{student_id}", response_class=HTMLResponse)
def student_page(request: Request, student_id: int, semester: int | None = None):
    user = get_current_user(request)
    if user is None:
        return RedirectResponse("/login", status_code=303)
    if user["student_id"] != student_id:
        raise HTTPException(403, "Нет доступа")
    with SessionLocal() as db:
        student = db.get(Student, student_id)
        if student is None:
            raise HTTPException(404, "Студент не найден")
        #Запрос в БД
        results = (db.query(AcademicResult)
                   .filter(AcademicResult.student_id == student_id)
                   .order_by(AcademicResult.semester, AcademicResult.discipline_name)
                   .all())
        #Выбор текущего семестра
        available_semesters = sorted({r.semester for r in results if r.semester is not None})
        if semester not in available_semesters:
            semester = available_semesters[-1] if available_semesters else None
        current_week = request.session.get(f"week_{semester}", 1)
        if not isinstance(current_week, int) or not 1 <= current_week <= 21:
            current_week = 1
        #Структуры для аналитики
        subjects = []
        recommendations = []
        weekly_schedule = []
        progress = {kind: {"done": 0, "total": 0} for kind in ("lab", "lecture", "practice")}
        #Фильтр данных текущего семестра
        for result in results:
            if result.semester != semester:
                continue
            #Получение оценок
            marks = (db.query(ActivityMark)
                     .filter(ActivityMark.academic_result_id == result.id)
                     .order_by(ActivityMark.activity_type, ActivityMark.number).all())
            activities = {kind: [] for kind in ("lab", "lecture", "practice")}
            for mark in marks:
                if mark.activity_type not in activities:
                    continue
                status = mark.status or ("completed" if mark.completed else "pending")
                activities[mark.activity_type].append({
                    "id": mark.id, "number": mark.number,
                    "status": status, "completed": status == "completed"
                })
            #Настройка расписания
            settings = (db.query(ActivitySchedule)
                        .filter(ActivitySchedule.academic_result_id == result.id).all())
            settings_map = {setting.activity_type: setting for setting in settings}
            subject_schedules = {}
            activity_stats = {}
            for kind, items in activities.items():
                setting = settings_map.get(kind)
                start_week, end_week = DEFAULT_RULES[kind]
                weekday = 0
                if setting is not None:
                    start_week, end_week, weekday = (
                        setting.start_week, setting.end_week, setting.weekday
                    )
                subject_schedules[kind] = {
                    "start_week": start_week, "end_week": end_week, "weekday": weekday
                }
                #План семестра
                plan = create_schedule(len(items), start_week, end_week, weekday)
                statuses = {mark["number"]: mark["status"] for mark in items}
                stats = analyze_progress(plan, statuses, current_week)
                recommendations.extend(generate_recommendation(result.discipline_name, kind, stats))
                for planned in plan:
                    if planned["week"] == current_week:
                        weekly_schedule.append({
                            "subject": result.discipline_name,
                            "type": kind, "number": planned["number"],
                            "day": planned["day"]
                        })
                done = sum(item["completed"] for item in items)
                total = len(items)
                activity_stats[kind] = {
                    "done": done, "total": total,
                    "percent": round(100 * done / total) if total else 0
                }
                progress[kind]["done"] += done
                progress[kind]["total"] += total

            if result.exam_grade is not None:
                assessment_type, assessment_result = "Экзамен", str(result.exam_grade)
            elif result.credit_passed is not None:
                assessment_type = "Зачёт"
                assessment_result = "Зачтено" if result.credit_passed else "Не зачтено"
            else:
                assessment_type, assessment_result = "Не определено", "Не выставлено"

            subjects.append({
                "id": result.id, "name": result.discipline_name,
                "lab_count": result.lab_count,
                "lecture_hours": result.lecture_hours,
                "practice_hours": result.practice_hours,
                "assessment_type": assessment_type,
                "assessment_result": assessment_result,
                "activities": activities, "activity_stats": activity_stats,
                "schedules": subject_schedules,
                "is_tracked": bool(result.is_tracked)
            })

        for item in progress.values():
            item["percent"] = round(100 * item["done"] / item["total"]) if item["total"] else 0
        grades = [r.exam_grade for r in results if r.semester == semester
                  and isinstance(r.exam_grade, (int, float)) and not isinstance(r.exam_grade, bool)]
        average_grade = round(sum(grades) / len(grades), 2) if grades else None
        tracked_subjects = [s for s in subjects if s["is_tracked"] and s["activity_stats"]["lab"]["total"]]
        student_info = {"id": student.id, "name": student.name, "group": student.group}

    return render_page(request, "student.html", {
        "student": student_info, "subjects": subjects,
        "available_semesters": available_semesters,
        "active_semester": semester, "progress": progress,
        "tracked_subjects": tracked_subjects,
        "average_grade": average_grade, "current_week": current_week,
        "recommendations": recommendations,
        "weekly_schedule": weekly_schedule, "weekdays": DAYS,
    })

# 10. ИЗМЕНЕНИЕ ОТМЕТОК
@app.post("/activity/{activity_id}/status")
def update_activity_status(
    request: Request,
    activity_id: int,
    status: str = Form(...)
):
    user = require_student(request)
    allowed = {"pending", "completed", "missed"}
    if status not in allowed:
        raise HTTPException(400, "Неверный статус")
    with SessionLocal() as db:
        mark = db.get(ActivityMark, activity_id)
        if mark is None:
            raise HTTPException(404, "Отметка не найдена")
        result = db.get(
            AcademicResult,
            mark.academic_result_id
        )
        if result is None:
            raise HTTPException(404, "Предмет не найден")
        if result.student_id != user["student_id"]:
            raise HTTPException(403, "Нет доступа")
        mark.status = status
        semester = result.semester
        db.commit()
    return RedirectResponse(
        f"/student/{user['student_id']}?semester={semester}",
        status_code=303
    )

#Изменение текущей недели
@app.post("/study/week")
def change_study_week(
    request: Request,
    week: int = Form(...),
    semester: int = Form(...)):
    user = require_student(request)
    if not 1 <= week <= 21:
        raise HTTPException(400, "Неделя должна быть от 1 до 21")
    with SessionLocal() as db:
        exists = db.query(AcademicResult.id).filter(
            AcademicResult.student_id == user["student_id"],
            AcademicResult.semester == semester
        ).first()
        if not exists:
            raise HTTPException(404, "Семестр не найден")
    request.session[f"week_{semester}"] = week
    return RedirectResponse(
        url=f"/student/{user['student_id']}?semester={semester}",
        status_code=303
    )

#Изменение расписания
@app.post("/schedule/{discipline_id}/update")
def update_schedule(
    request: Request,
    discipline_id: int,
    activity_type: str = Form(...),
    weekday: int = Form(...),
    start_week: int = Form(...),
    end_week: int = Form(...)
):
    user = require_student(request)
    if activity_type not in DEFAULT_RULES:
        raise HTTPException(400, "Неизвестный тип занятия")
    if not 0 <= weekday <= 5:
        raise HTTPException(400, "Неверный день недели")
    if not 1 <= start_week <= end_week <= 21:
        raise HTTPException(400, "Неверный диапазон недель")
    with SessionLocal() as db:
        discipline = db.get(AcademicResult, discipline_id)
        if discipline is None:
            raise HTTPException(404, "Предмет не найден")
        if discipline.student_id != user["student_id"]:
            raise HTTPException(403, "Нет доступа")
        schedule = (
            db.query(ActivitySchedule)
            .filter(
                ActivitySchedule.academic_result_id
                == discipline_id,
                ActivitySchedule.activity_type
                == activity_type
            )
            .first()
        )
        if schedule is None:
            schedule = ActivitySchedule(
                academic_result_id=discipline_id,
                activity_type=activity_type,
                weekday=weekday,
                start_week=start_week,
                end_week=end_week
            )
            db.add(schedule)
        else:
            schedule.weekday = weekday
            schedule.start_week = start_week
            schedule.end_week = end_week
        semester = discipline.semester
        db.commit()
    return RedirectResponse(
        f"/student/{user['student_id']}?semester={semester}",
        status_code=303
    )

#Проверка работы api
@app.get("/api/status")
def api_status():
    return {
        "project": "EduTrack",
        "status": "working",
    }