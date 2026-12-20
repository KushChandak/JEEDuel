import csv, sqlite3

import advanced

# Loads questions.csv into duel.db. Run it whenever you add questions:   python putq.py
# questions.csv columns: id, subject, chapter, image_path, correct_option, grade, level, answer_type
#   level        main | advanced             (empty = main)
#   answer_type  single | multiple | numerical   (empty = single)
#   correct_option  single: b   (or "a|b" = either accepted)        multiple: acd  (the exact set)
#                   numerical: 8   or a range 1.70:1.75 (both ends count)   or 8|9
advanced.upgrade("duel.db")      # makes sure the database knows about Advanced questions (backup first, nothing is lost)

conn = sqlite3.connect("duel.db")

# add the column once; skip if it already exists
cols = [c[1] for c in conn.execute("PRAGMA table_info(questions)")]
if "grade" not in cols:
    conn.execute("ALTER TABLE questions ADD COLUMN grade INTEGER")

with open("questions.csv", newline="", encoding="utf-8-sig") as f:
    rows = list(csv.DictReader(f))

# check every row first, so a typo stops the whole load instead of half-loading
clean, problems = [], []
for n, r in enumerate(rows, start=2):                      # line 1 is the header
    level = (r.get("level") or "main").strip().lower()
    atype = (r.get("answer_type") or "single").strip().lower()
    if level not in advanced.LEVELS:
        problems.append(f"line {n}: level '{level}' must be main or advanced")
        continue
    if atype not in advanced.TYPES:
        problems.append(f"line {n}: answer_type '{atype}' must be single, multiple or numerical")
        continue
    try:
        key = advanced.clean_key(atype, r["correct_option"])
    except ValueError as e:
        problems.append(f"line {n} ({r['image_path']}): {e}")
        continue
    clean.append((r["subject"], r["chapter"], r["image_path"], key, int(r["grade"]), level, atype))
if problems:
    conn.close()
    raise SystemExit("questions.csv has problems, nothing was loaded:\n  " + "\n  ".join(problems))

before = conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0]

# new questions
conn.executemany(
    "INSERT OR IGNORE INTO questions (subject, chapter, image_path, correct_option, grade, level, answer_type) "
    "VALUES (?, ?, ?, ?, ?, ?, ?)",
    clean,
)

# questions already in the DB: INSERT OR IGNORE skipped them, so set grade, level and type here.
# (The answer key already in the database is kept, in case you fixed it on the admin page.)
conn.executemany(
    "UPDATE questions SET grade = ?, level = ?, answer_type = ? WHERE image_path = ?",
    [(g, lv, at, img) for (_, _, img, _, g, lv, at) in clean],
)
conn.commit()

after = conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
missing = conn.execute("SELECT COUNT(*) FROM questions WHERE grade IS NULL").fetchone()[0]
differs = sum(1 for (_, _, img, key, _, _, _) in clean
              if (conn.execute("SELECT correct_option FROM questions WHERE image_path = ?", (img,)).fetchone() or [key])[0] != key)
adv = conn.execute("SELECT COUNT(*) FROM questions WHERE level = 'advanced'").fetchone()[0]
print(f"CSV rows: {len(rows)} | added: {after - before} | rows with no grade: {missing} | Advanced in DB: {adv}"
      + (f" | answer keys kept from DB (differ from CSV): {differs}" if differs else ""))
conn.close()
