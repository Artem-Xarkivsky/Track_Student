import re
from io import BytesIO
from openpyxl import load_workbook

FIELDS = [
    "cycle",
    "discipline",
    "lecture_hours",
    "lab_hours",
    "practice_hours",
    "self_study_hours",
    "credits",
    "exam_grade",
    "credit_result",
    "rgr_grade",
    "differentiated_credit_grade",
    "coursework_grade",
    "course_project_grade",
    "practice_grade",
    "control_work_grade",
    "essay_grade",
    "report_grade",
]

def parse_excel(file_content: bytes):
    workbook = load_workbook(
        BytesIO(file_content),
        data_only=True
    )
    try:
        sheet = workbook.active
        student_info = sheet["B1"].value
        headers = [
            cell.value for cell in sheet[4]
        ]
        if (
            len(headers) < 17
            or str(headers[0]).strip() != "Цикл"
            or str(headers[1]).strip() != "Дисциплина"
        ):
            raise ValueError(
                "Неизвестный формат таблицы Excel"
            )
        current_semester = None
        disciplines = []
        for row in sheet.iter_rows(
            min_row=5,
            values_only=True
        ):
            first = row[0]
            if first is None:
                continue
            first_text = str(first).strip()
            match = re.fullmatch(
                r"Семестр\s+(\d+)",
                first_text,
                flags=re.IGNORECASE
            )
            if match:
                current_semester = int(match.group(1))
                continue
            if current_semester is None:
                continue
            discipline = row[1]
            if discipline is None:
                continue
            if not re.match(
                r"^(Б\d|ФТД|Б3)",
                first_text,
                flags=re.IGNORECASE
            ):
                continue
            record = {
                field: row[index]
                for index, field in enumerate(FIELDS)
            }
            discipline_text = str(discipline).strip()
            name_match = re.match(
                r"^(.*?)\s*\((\d+)\)$",
                discipline_text
            )
            if name_match:
                record["discipline_name"] = (
                    name_match.group(1).strip()
                )
                record["discipline_id"] = (
                    name_match.group(2)
                )
            else:
                record["discipline_name"] = discipline_text
                record["discipline_id"] = None
            credit = record["credit_result"]
            if isinstance(credit, str):
                credit = credit.strip().lower()
                if credit == "зачтено":
                    record["credit_passed"] = True
                elif credit == "не зачтено":
                    record["credit_passed"] = False
                else:
                    record["credit_passed"] = None
            else:
                record["credit_passed"] = None
            record["semester"] = current_semester
            disciplines.append(record)
        return {
            "student_info": student_info,
            "disciplines": disciplines,
            "total_disciplines": len(disciplines)
        }
    finally:
        workbook.close()
