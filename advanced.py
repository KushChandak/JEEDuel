"""JEE Advanced support, shared by app.py, init_db.py and putq.py.

A question has
    level        'main' | 'advanced'
    answer_type  'single' | 'multiple' | 'numerical'
    correct_option (the answer key, plain text):
        single     'b'            one letter; 'a|b' means either A or B is accepted
        multiple   'acd'          exact set of letters; 'bd|d' means either set is accepted
        numerical  '8'            a number; '1.70:1.75' is a range (both ends included);
                                  '8|9' or '0.5|0.75' means any of these (ranges can be mixed in)
The player's answer is stored in the same 'choice' columns: 'b', 'acd' or '-1.5'.
Numbers are compared to two decimal places.
"""
import os
import random
import re
import sqlite3
import time
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

LEVELS = ("main", "advanced")
TYPES = ("single", "multiple", "numerical")
LETTERS = "abcd"
ADVANCED_SHARE = 1 / 3            # about 1 Advanced question in every 3

# SQL: "plain A-D single answer question" (doubles, daily, notebook, tournaments, formula)
def single_sql(alias=""):
    p = alias + "." if alias else ""
    return f"({p}answer_type = 'single' AND length({p}correct_option) = 1)"


# ---------------------------------------------------------------- numbers
def d2(value):
    """Decimal rounded to two places (half up). Raises ValueError on rubbish."""
    try:
        return Decimal(str(value).strip()).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise ValueError("not a number")


_NUM_RE = re.compile(r"^-?(\d{1,7}(\.\d{0,8})?|\.\d{1,8})$")


def clean_number(raw):
    """What the player typed -> tidy text such as '-1.5', or None if it is not a number."""
    if raw is None:
        return None
    t = str(raw).strip().replace("\u2212", "-").replace("\u2013", "-").replace(",", ".").replace(" ", "")
    if not _NUM_RE.match(t):
        return None
    if t.endswith("."):
        t = t[:-1]
    return t


def clean_choice(answer_type, raw):
    """Check and tidy a player's answer. Returns the text to store, or None if it is not valid."""
    if raw is None:
        return None
    if answer_type == "numerical":
        return clean_number(raw)
    t = str(raw).strip().lower()
    if not t or any(c not in LETTERS for c in t):
        return None
    letters = "".join(sorted(set(t)))
    if answer_type == "single":
        return letters if len(letters) == 1 and len(t) == 1 else None
    if answer_type == "multiple":
        return letters
    return None


# ---------------------------------------------------------------- grading
def _num_match(alt, value):
    if ":" in alt[1:]:                              # range (a leading '-' is a sign, not a separator)
        lo, hi = alt.split(":", 1)
        lo, hi = d2(lo), d2(hi)
        if lo > hi:
            lo, hi = hi, lo
        return lo <= value <= hi
    return value == d2(alt)


def is_correct(answer_type, key, choice):
    """True when the player's answer matches the key."""
    answer_type = answer_type or "single"
    if key is None:
        return False
    c = clean_choice(answer_type, choice)
    if c is None:
        return False
    alts = [a for a in str(key).split("|") if a != ""]
    if answer_type == "numerical":
        v = d2(c)
        return any(_num_match(a, v) for a in alts)
    return c in ["".join(sorted(set(a.lower()))) for a in alts]


# ---------------------------------------------------------------- keys (admin page, putq.py)
def clean_key(answer_type, text):
    """Admin / CSV text such as 'A', 'a or b', 'A, C, D', '1.70 to 1.75', '8 or 9' -> stored key.
    Raises ValueError with a readable message."""
    if answer_type not in TYPES:
        raise ValueError("unknown answer type")
    raw = (text or "").strip()
    if not raw:
        raise ValueError("answer is empty")
    parts = [p.strip() for p in re.split(r"\s+or\s+|\|", raw, flags=re.I) if p.strip()]
    out = []
    for p in parts:
        if answer_type == "numerical":
            p = p.replace("\u2212", "-").replace("[", "").replace("]", "")
            m = re.match(r"^(-?[\d.]+)\s*(?:to|:|\u2013)\s*(-?[\d.]+)$", p, re.I)
            if m:
                lo, hi = clean_number(m.group(1)), clean_number(m.group(2))
                if lo is None or hi is None:
                    raise ValueError(f"'{p}' is not a number range")
                out.append(f"{lo}:{hi}")
            else:
                n = clean_number(p)
                if n is None:
                    raise ValueError(f"'{p}' is not a number")
                out.append(n)
        else:
            letters = "".join(sorted(set(re.sub(r"[\s,]", "", p).lower())))
            if not letters or any(c not in LETTERS for c in letters):
                raise ValueError(f"'{p}' must use the letters A to D")
            if answer_type == "single" and len(letters) != 1:
                raise ValueError("a single correct question needs exactly one letter per answer")
            out.append(letters)
    seen = []
    for o in out:
        if o not in seen:
            seen.append(o)
    key = "|".join(seen)
    if len(key) > 80:
        raise ValueError("answer is too long")
    return key


def pretty_key(answer_type, key):
    """Key -> text for people: 'B', 'A or B', 'A, C, D', '1.70 to 1.75', '8 or 9'."""
    if key is None:
        return ""
    answer_type = answer_type or "single"
    alts = []
    for a in str(key).split("|"):
        if not a:
            continue
        if answer_type == "numerical":
            alts.append(a.replace(":", " to ", 1) if ":" in a[1:] else a)
        else:
            alts.append(", ".join(a.upper()))
    return " or ".join(alts)


def pretty_choice(answer_type, choice):
    if choice is None or choice == "":
        return ""
    if answer_type == "numerical":
        return str(choice)
    return ", ".join(str(choice).upper())


def letters_in_key(key):
    """All letters mentioned in a key (for lighting up the right options in the review)."""
    return "".join(sorted(set(re.sub(r"[^a-d]", "", str(key or "").lower()))))


# ---------------------------------------------------------------- how many Advanced questions
def advanced_count(n, rng=random):
    """Average n/3, never more than n. 3 -> 1, 4 -> 1 or 2, 5 -> 1 or 2 ..."""
    if n <= 0:
        return 0
    base, extra = divmod(n, 3)
    k = base + (1 if rng.random() < extra / 3 else 0)
    return min(k, n)


# ---------------------------------------------------------------- database upgrade
_OLD_CHECK = re.compile(
    r"CHECK\s*\(\s*(correct_option|choice)\s+IN\s*\(\s*'a'\s*,\s*'b'\s*,\s*'c'\s*,\s*'d'\s*\)\s*\)", re.I)
_WIDTH = {"correct_option": 80, "choice": 20}
_REBUILD = ("questions", "answers", "practice_answers", "bot_plans")


def _table_sql(conn, name):
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
    return row[0] if row else None


def needs_upgrade(conn):
    for t in _REBUILD:
        sql = _table_sql(conn, t)
        if sql and _OLD_CHECK.search(sql):
            return True
    cols = [r[1] for r in conn.execute("PRAGMA table_info(questions)")]
    return bool(cols) and ("level" not in cols or "answer_type" not in cols)


def upgrade(path_or_conn, backup=True, log=print):
    """Make the database accept Advanced questions. Safe to run again and again.
    Keeps every row (users, games, answers, practice runs); makes a backup copy first
    when something has to be rebuilt. Returns True if it changed anything."""
    own = isinstance(path_or_conn, (str, os.PathLike))
    conn = sqlite3.connect(path_or_conn, timeout=30, isolation_level=None) if own else path_or_conn
    old_iso = conn.isolation_level
    conn.isolation_level = None
    try:
        if not needs_upgrade(conn):
            return False
        rebuild = [t for t in _REBUILD if (_table_sql(conn, t) or "") and _OLD_CHECK.search(_table_sql(conn, t))]
        if backup and own and rebuild and os.path.exists(path_or_conn):
            dest = f"{path_or_conn}.before-advanced-{time.strftime('%Y%m%d-%H%M%S')}.bak"
            bk = sqlite3.connect(dest)
            conn.backup(bk)
            bk.close()
            log(f"Backup written: {dest}")
        conn.execute("PRAGMA foreign_keys = OFF")
        fk_before = len(conn.execute("PRAGMA foreign_key_check").fetchall())      # problems that were already there
        conn.execute("BEGIN IMMEDIATE")
        try:
            for t in rebuild:
                sql = _table_sql(conn, t)
                new_sql = _OLD_CHECK.sub(
                    lambda m: f"CHECK (length({m.group(1)}) BETWEEN 1 AND {_WIDTH[m.group(1)]})", sql)
                new_sql = re.sub(r"(?i)CREATE\s+TABLE\s+(IF\s+NOT\s+EXISTS\s+)?[\"`\[]?\w+[\"`\]]?",
                                 f"CREATE TABLE {t}__new", new_sql, count=1)
                extras = [r[0] for r in conn.execute(
                    "SELECT sql FROM sqlite_master WHERE tbl_name=? AND type IN ('index','trigger') AND sql IS NOT NULL", (t,))]
                cols = ", ".join(f'"{r[1]}"' for r in conn.execute(f"PRAGMA table_info({t})"))
                conn.execute(new_sql)
                conn.execute(f"INSERT INTO {t}__new ({cols}) SELECT {cols} FROM {t}")
                conn.execute(f"DROP TABLE {t}")
                conn.execute(f"ALTER TABLE {t}__new RENAME TO {t}")
                for s in extras:
                    conn.execute(s)
                log(f"Upgraded table {t}")
            cols = [r[1] for r in conn.execute("PRAGMA table_info(questions)")]
            if cols and "level" not in cols:
                conn.execute("ALTER TABLE questions ADD COLUMN level TEXT NOT NULL DEFAULT 'main' "
                             "CHECK (level IN ('main', 'advanced'))")
                log("Added questions.level (all existing questions are Main)")
            if cols and "answer_type" not in cols:
                conn.execute("ALTER TABLE questions ADD COLUMN answer_type TEXT NOT NULL DEFAULT 'single' "
                             "CHECK (answer_type IN ('single', 'multiple', 'numerical'))")
                log("Added questions.answer_type (all existing questions are single correct)")
            bad = conn.execute("PRAGMA foreign_key_check").fetchall()
            if len(bad) > fk_before:
                raise sqlite3.IntegrityError(f"foreign key check failed after upgrade: {bad[:3]}")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        conn.execute("PRAGMA foreign_keys = ON")
        return True
    finally:
        if own:
            conn.close()
        else:
            conn.isolation_level = old_iso


# ---------------------------------------------------------------- the practice bot
def bot_choice(answer_type, key, right, rng=random):
    """What the bot answers: a right answer when right=True, otherwise a believable wrong one."""
    answer_type = answer_type or "single"
    alts = [a for a in str(key).split("|") if a] or ["a"]
    if answer_type == "numerical":
        def centre(a):
            if ":" in a[1:]:
                lo, hi = a.split(":", 1)
                return (d2(lo) + d2(hi)) / 2
            return d2(a)
        if right:
            a = rng.choice(alts)
            v = centre(a)
        else:
            base = centre(alts[0])
            for _ in range(20):
                v = base * Decimal(str(rng.choice([2, 0.5, -1, 1.5, 10, 0.1]))) + Decimal(rng.choice([0, 1, -1, 2]))
                v = v.quantize(Decimal("0.01"))
                if not is_correct("numerical", key, str(v)):
                    break
            else:
                v = base + 1000
        s = format(v.normalize(), "f") if v == v.to_integral_value() else format(v.quantize(Decimal("0.01")), "f")
        return s.rstrip("0").rstrip(".") if "." in s else s
    good = ["".join(sorted(set(a))) for a in alts]
    if right:
        return rng.choice(good)
    if answer_type == "single":
        pool = [c for c in LETTERS if c not in good]
        return rng.choice(pool or list(LETTERS))
    for _ in range(30):                              # multiple: usually a near miss, sometimes a random set
        if rng.random() < 0.7:
            s = set(rng.choice(good))
            c = rng.choice(LETTERS)
            s.symmetric_difference_update({c})
        else:
            s = {c for c in LETTERS if rng.random() < 0.5}
        cand = "".join(sorted(s))
        if cand and cand not in good:
            return cand
    return "".join(sorted(set(LETTERS) - set(good[0]))) or "a"


def bot_skill_factor(level, answer_type):
    """The bot is a little less sure on Advanced questions."""
    f = 0.8 if level == "advanced" else 1.0
    if answer_type in ("multiple", "numerical"):
        f *= 0.85
    return f
