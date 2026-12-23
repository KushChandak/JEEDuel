import io, os, re, secrets
from flask import abort, jsonify, render_template, request, send_file, session
from PIL import Image, ImageOps

def register(app, db, login_required, csrf_ok, notebooks_json, base):
    folder = os.path.join(base, "journal_uploads"); os.makedirs(folder, exist_ok=True)
    with db() as c:   # new table only, so old databases upgrade themselves
        c.execute("""CREATE TABLE IF NOT EXISTS journal_entries(id INTEGER PRIMARY KEY AUTOINCREMENT,
          username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
          notebook_id INTEGER REFERENCES notebooks(id) ON DELETE SET NULL, file TEXT NOT NULL,
          grade INTEGER NOT NULL, subject TEXT NOT NULL, chapter TEXT NOT NULL, difficulty TEXT NOT NULL,
          note TEXT CHECK(length(note)<=300), answer_type TEXT, answer TEXT,
          streak INTEGER NOT NULL DEFAULT 0, mastered INTEGER NOT NULL DEFAULT 0)""")
        live = {r[0] for r in c.execute("SELECT file FROM journal_entries")}
    for n in os.listdir(folder):          # files left by deleted accounts
        if n.split("_")[0].split(".")[0] not in live: os.remove(os.path.join(folder, n))

    def fail(msg, code=400): abort(app.make_response((jsonify(error=msg), code)))
    def own(c, i):
        r = c.execute("SELECT * FROM journal_entries WHERE id=? AND username=?", (i, session["username"])).fetchone()
        return r or fail("not found", 404)
    def chapters(c):
        return [list(r) for r in c.execute("SELECT DISTINCT grade,subject,chapter FROM questions WHERE grade IS NOT NULL AND image_path NOT LIKE 'formula/%' ORDER BY 1,2,3")]
    def number(s):
        s = s.strip().replace("−", "-")
        return float(s) if re.fullmatch(r"-?(\d{1,7}(\.\d{0,8})?|\.\d{1,8})", s) else None

    @app.route("/notebook/journal")
    @login_required
    def journal(): return render_template("journal.html")

    @app.route("/notebook/journal/upload")
    @login_required
    def journal_upload(): return render_template("journal_upload.html")

    @app.route("/notebook/journal/<int:i>")
    @login_required
    def journal_play(i):
        with db() as c:
            r = c.execute("SELECT id,grade,subject,chapter,difficulty,note,answer_type,streak,mastered FROM journal_entries WHERE id=? AND username=?", (i, session["username"])).fetchone()
        if not r: abort(404)
        return render_template("journal_play.html", q=dict(r))

    @app.route("/api/journal", methods=["GET", "POST"])
    @login_required
    def journal_api():
        me = session["username"]
        if request.method == "GET":
            with db() as c:
                rows = c.execute("SELECT id,grade,subject,chapter,difficulty,note,answer_type,mastered,notebook_id FROM journal_entries WHERE username=? ORDER BY id DESC", (me,)).fetchall()
                return jsonify(entries=[dict(r) for r in rows], chapters=chapters(c))
        if not csrf_ok(): fail("bad csrf token")
        if (request.content_length or 10**9) > 30_000_000: fail("Image is too large (30 MB max)", 413)
        f = request.form
        note, kind, ans = f.get("note", "").strip(), f.get("answer_type", ""), f.get("answer", "").strip()
        if not ans: kind = None
        elif not ((kind == "single" and ans in list("abcd")) or (kind == "multiple" and re.fullmatch("a?b?c?d?", ans)) or (kind == "numerical" and number(ans) is not None)): fail("Invalid answer")
        if f.get("difficulty") not in ("Hard", "Tricky", "Lengthy") or len(note) > 300: fail("Check difficulty and note")
        with db() as c:
            if [f.get("grade", type=int), f.get("subject"), f.get("chapter")] not in chapters(c): fail("Pick grade, subject and chapter")
            if c.execute("SELECT COUNT(*) FROM journal_entries WHERE username=?", (me,)).fetchone()[0] >= 200: fail("Upload limit reached (200)")
        try:
            im = Image.open(request.files["image"].stream)
            if im.width * im.height > 80_000_000: fail("Image has too many pixels")
            im = ImageOps.exif_transpose(im).convert("RGBA")
        except (KeyError, OSError, ValueError, Image.DecompressionBombError): fail("Not a valid image")
        bg = Image.new("RGB", im.size, "white"); bg.paste(im, mask=im.getchannel("A"))
        bg.thumbnail((3200, 3200))
        name = secrets.token_hex(16)
        bg.save(os.path.join(folder, name + ".webp"), "WEBP", quality=90)
        bg.thumbnail((360, 360)); bg.save(os.path.join(folder, name + "_t.webp"), "WEBP")
        with db() as c:
            c.execute("INSERT INTO journal_entries(username,file,grade,subject,chapter,difficulty,note,answer_type,answer) VALUES(?,?,?,?,?,?,?,?,?)",
                      (me, name, f["grade"], f["subject"], f["chapter"], f["difficulty"], note or None, kind, ans or None))
        return jsonify(ok=True)

    @app.route("/api/journal/<int:i>/<size>")
    @login_required
    def journal_image(i, size):
        with db() as c: r = own(c, i)
        return send_file(os.path.join(folder, r["file"] + ("_t" if size == "thumb" else "") + ".webp"), max_age=0)

    @app.route("/api/journal/<int:i>", methods=["POST", "DELETE"])
    @login_required
    def journal_one(i):
        if not csrf_ok(): fail("bad csrf token")
        with db() as c:
            r = own(c, i)
            if request.method == "DELETE":
                c.execute("DELETE FROM journal_entries WHERE id=?", (i,))
                for s in (".webp", "_t.webp"):
                    p = os.path.join(folder, r["file"] + s)
                    if os.path.exists(p): os.remove(p)
                return jsonify(ok=True)
            if not r["answer"]: fail("No answer saved")
            got = str((request.get_json(silent=True) or {}).get("answer", ""))[:20]
            right = number(got) == number(r["answer"]) if r["answer_type"] == "numerical" else got == r["answer"]
            streak = r["streak"] + 1 if right else 0
            c.execute("UPDATE journal_entries SET streak=?, mastered=MAX(mastered,?) WHERE id=?", (streak, int(streak >= 3), i))
        return jsonify(correct=right, streak=streak, answer=r["answer"])
