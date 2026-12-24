from pathlib import Path
from app.services.excel_parser import parse_excel

file_path = Path("data/example.xlsx")
result = parse_excel(file_path.read_bytes())
print("Студент:", result["student_info"])
print("Количество дисциплин:", len(result["disciplines"]))

for discipline in result["disciplines"][:5]:
    print(discipline["semester"], discipline["discipline_name"], discipline["discipline_id"])