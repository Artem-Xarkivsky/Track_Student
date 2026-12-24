"""Создание 7 таблиц: students, assignments, grades, academic_results, users, activity_marks, activity_schedules.
При импорте Excel файла заполняется данными"""

from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy import UniqueConstraint, JSON, create_engine, Column, Integer, String, ForeignKey, Boolean, UniqueConstraint

#Определение БД и путь к ней
DATABASE_URL = "sqlite:///./edutrack.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine)
Base = declarative_base()

#Профили студентов
class Student(Base):
    __tablename__ = "students"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    group = Column(String, nullable=False)

#Дисциплины
class AcademicResult(Base):
    __tablename__ = "academic_results"
    id = Column(Integer, primary_key=True)
    student_id = Column(
        Integer,
        ForeignKey("students.id"),
        nullable=False
    )
    semester = Column(Integer, nullable=False)
    cycle = Column(String)
    discipline_name = Column(String, nullable=False)
    discipline_code = Column(String)
    lecture_hours = Column(Integer)
    lab_count = Column(Integer)
    practice_hours = Column(Integer)
    self_study_hours = Column(Integer)
    credits = Column(Integer)
    exam_grade = Column(Integer)
    credit_passed = Column(Integer, nullable=True)
    assessment_details = Column(JSON)
    is_tracked = Column(Boolean, default=False, nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "student_id",
            "semester",
            "cycle",
            "discipline_name",
            name="uq_student_discipline_semester"
        ),
    )

#Учётные записи
class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String, unique=True, nullable=False)
    password_hash = Column(String, nullable=False)
    student_id = Column(Integer, ForeignKey("students.id"), nullable=True)

#Состояние каждой лабы/практики/лекции
class ActivityMark(Base):
    __tablename__ = "activity_marks"
    id = Column(Integer, primary_key=True)
    academic_result_id = Column(
        Integer,
        ForeignKey("academic_results.id"),
        nullable=False
    )
    activity_type = Column(String, nullable=False)
    number = Column(Integer, nullable=False)
    status = Column(String, nullable=False, default="pending")
    __table_args__ = (
        UniqueConstraint(
            "academic_result_id",
            "activity_type",
            "number",
            name="uq_activity_mark"
        ),
    )

#Расписание
class ActivitySchedule(Base):
    __tablename__ = "activity_schedules"
    id = Column(Integer, primary_key=True)
    academic_result_id = Column(
        Integer,
        ForeignKey("academic_results.id"),
        nullable=False
    )
    activity_type = Column(String, nullable=False)
    weekday = Column(Integer, nullable=False)
    start_week = Column(Integer, nullable=False)
    end_week = Column(Integer, nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "academic_result_id",
            "activity_type",
            name="uq_activity_schedule"
        ),
    )

#Инициализация БД
def init_db():
    Base.metadata.create_all(bind=engine)