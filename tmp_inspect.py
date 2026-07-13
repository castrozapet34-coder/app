from pathlib import Path
p=Path('c:/Users/quinto/Desktop/mi_proyecto/app.py')
text=p.read_text(encoding='utf-8')
start=text.index('CREATE TABLE IF NOT EXISTS actividades')
print(repr(text[start:start+600]))
