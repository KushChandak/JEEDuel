import csv, os, sqlite3

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
conn = sqlite3.connect(os.path.join(BASE_DIR, "duel.db"))

# the app stores subjects in lower case: "math", "physics", "chemistry"
SUBJECT = {"maths": "math", "math": "math", "physics": "physics", "chemistry": "chemistry"}

# Formula questions live in their own table, so the normal image duels never pick them.
# Same columns as questions (subject, chapter, grade, correct_option), but the question
# and the four options are text (LaTeX) instead of an image.
conn.execute("""
CREATE TABLE IF NOT EXISTS formula_questions (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    subject        TEXT NOT NULL CHECK (subject IN ('math', 'physics', 'chemistry')),
    chapter        TEXT NOT NULL,
    grade          INTEGER NOT NULL CHECK (grade IN (11, 12)),
    question       TEXT NOT NULL,
    option_a       TEXT NOT NULL,
    option_b       TEXT NOT NULL,
    option_c       TEXT NOT NULL,
    option_d       TEXT NOT NULL,
    correct_option TEXT NOT NULL CHECK (correct_option IN ('a', 'b', 'c', 'd')),
    UNIQUE (subject, question)
)""")
conn.execute("CREATE INDEX IF NOT EXISTS idx_formula_q_subject_grade ON formula_questions (subject, grade)")

with open(os.path.join(BASE_DIR, "formulaqna.csv"), newline="", encoding="utf-8-sig") as f:
    rows = list(csv.DictReader(f))

data, bad = [], 0
for i, r in enumerate(rows, start=2):                       # start=2: line 1 is the header
    try:
        subject = SUBJECT[r["subject"].strip().lower()]
        correct = r["correct_option"].strip().lower()
        grade = int(r["grade"])
        vals = [r[k].strip() for k in ("chapter", "question", "option_a", "option_b", "option_c", "option_d")]
        if correct not in ("a", "b", "c", "d") or grade not in (11, 12) or not all(vals):
            raise ValueError
    except (KeyError, ValueError):
        bad += 1
        print(f"skipped CSV line {i}: bad or empty value")
        continue
    data.append((subject, vals[0], grade, *vals[1:], correct))

before = conn.execute("SELECT COUNT(*) FROM formula_questions").fetchone()[0]

# new questions
conn.executemany(
    "INSERT OR IGNORE INTO formula_questions "
    "(subject, chapter, grade, question, option_a, option_b, option_c, option_d, correct_option) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [(d[0], d[1], d[2], *d[3:]) for d in data])

# questions already in the table: INSERT OR IGNORE skipped them, so refresh them here
# (lets you fix a typo or a wrong answer in the CSV and run the script again)
conn.executemany(
    "UPDATE formula_questions SET chapter = ?, grade = ?, option_a = ?, option_b = ?, option_c = ?, option_d = ?, "
    "correct_option = ? WHERE subject = ? AND question = ?",
    [(d[1], d[2], d[4], d[5], d[6], d[7], d[8], d[0], d[3]) for d in data])

# The duel engine stores a duel's questions as ids from the questions table (q1_id, q2_id ...). So every formula
# question also gets a small stub row there, with image_path = 'formula/<id>' (that is how the app knows it is a
# formula question and where its text is). Normal duels, practice and the daily challenge skip these rows.
# INSERT ... WHERE NOT EXISTS: safe to run again, never makes a second stub for the same question.
conn.execute(
    "INSERT INTO questions (subject, chapter, image_path, correct_option, grade) "
    "SELECT f.subject, f.chapter, 'formula/' || f.id, f.correct_option, f.grade FROM formula_questions f "
    "WHERE NOT EXISTS (SELECT 1 FROM questions q WHERE q.image_path = 'formula/' || f.id)")
# fixed chapter / class / answer in the CSV: carry it over to the stub too
conn.execute(
    "UPDATE questions SET "
    "subject = (SELECT f.subject FROM formula_questions f WHERE 'formula/' || f.id = questions.image_path), "
    "chapter = (SELECT f.chapter FROM formula_questions f WHERE 'formula/' || f.id = questions.image_path), "
    "grade = (SELECT f.grade FROM formula_questions f WHERE 'formula/' || f.id = questions.image_path), "
    "correct_option = (SELECT f.correct_option FROM formula_questions f WHERE 'formula/' || f.id = questions.image_path) "
    "WHERE image_path LIKE 'formula/%'")
conn.commit()

after = conn.execute("SELECT COUNT(*) FROM formula_questions").fetchone()[0]
stubs = conn.execute("SELECT COUNT(*) FROM questions WHERE image_path LIKE 'formula/%'").fetchone()[0]
print(f"CSV rows: {len(rows)} | added: {after - before} | skipped: {bad} | total in table: {after} | duel stubs: {stubs}")
for s, g, n in conn.execute("SELECT subject, grade, COUNT(*) FROM formula_questions GROUP BY subject, grade"):
    print(f"  {s} class {g}: {n}")
conn.close()
