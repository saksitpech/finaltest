from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from flask import Flask, abort, flash, redirect, render_template, request, session, url_for

ROOT = Path(__file__).resolve().parent
DB = Path(os.environ.get("LIBRARY_DB", ROOT / "library.db"))
app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "local-library-demo-change-me")


def connect():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def query(sql, args=()):
    with connect() as db:
        return db.execute(sql, args).fetchall()


def one(sql, args=()):
    with connect() as db:
        return db.execute(sql, args).fetchone()


def page(name, title, subtitle="", **data):
    return render_template("page.html", page=name, title=title, subtitle=subtitle, **data)


@app.get("/")
def home():
    books = query("""SELECT b.book_id,b.title,b.publish_year,b.language,c.category_name,
        GROUP_CONCAT(a.full_name, ', ') authors FROM Books b
        JOIN Categories c ON c.category_id=b.category_id
        LEFT JOIN Book_Authors ba ON ba.book_id=b.book_id LEFT JOIN Authors a ON a.author_id=ba.author_id
        GROUP BY b.book_id ORDER BY b.book_id DESC LIMIT 10""")
    categories = query("SELECT * FROM Categories ORDER BY category_name LIMIT 8")
    return page("home", "ยินดีต้อนรับสู่ห้องสมุด", "ค้นพบหนังสือเล่มต่อไปที่คุณจะรัก", books=books, categories=categories)


@app.get("/search")
def search():
    q = request.args.get("q", "").strip()
    cat = request.args.get("category", "").strip()
    sql = """SELECT b.book_id,b.title,b.publish_year,b.language,c.category_name,
        GROUP_CONCAT(a.full_name, ', ') authors FROM Books b JOIN Categories c ON c.category_id=b.category_id
        LEFT JOIN Book_Authors ba ON ba.book_id=b.book_id LEFT JOIN Authors a ON a.author_id=ba.author_id WHERE 1=1"""
    args = []
    if q:
        sql += " AND (b.title LIKE ? OR b.isbn LIKE ? OR a.full_name LIKE ?)"
        args += [f"%{q}%"] * 3
    if cat.isdigit():
        sql += " AND b.category_id=?"; args.append(int(cat))
    sql += " GROUP BY b.book_id ORDER BY b.title"
    return page("search", "ค้นหาหนังสือ", "ค้นหาจากชื่อหนังสือ ISBN หรือชื่อผู้แต่ง", books=query(sql,args),
                categories=query("SELECT * FROM Categories ORDER BY category_name"), q=q, selected_category=cat)


@app.get("/books/<int:book_id>")
def book_detail(book_id):
    book=one("""SELECT b.*,c.category_name,p.publisher_name FROM Books b JOIN Categories c ON c.category_id=b.category_id
        JOIN Publishers p ON p.publisher_id=b.publisher_id WHERE b.book_id=?""",(book_id,))
    if not book: abort(404)
    authors=query("SELECT a.* FROM Authors a JOIN Book_Authors ba ON ba.author_id=a.author_id WHERE ba.book_id=? ORDER BY ba.author_order",(book_id,))
    copies=query("SELECT bc.*,br.branch_name FROM Book_Copies bc JOIN Branches br ON br.branch_id=bc.branch_id WHERE bc.book_id=?",(book_id,))
    return page("book",book["title"],"รายละเอียดหนังสือ",book=book,authors=authors,copies=copies)


@app.get("/authors/<int:author_id>")
def author_profile(author_id):
    author=one("SELECT * FROM Authors WHERE author_id=?",(author_id,))
    if not author: abort(404)
    books=query("SELECT b.book_id,b.title,b.publish_year,c.category_name FROM Books b JOIN Book_Authors ba ON ba.book_id=b.book_id JOIN Categories c ON c.category_id=b.category_id WHERE ba.author_id=?",(author_id,))
    return page("author",author["full_name"],"ประวัติผู้แต่ง",author=author,books=books)


@app.get("/branches")
def branches():
    rows=query("""SELECT br.*,COUNT(bc.copy_id) copies,SUM(CASE WHEN bc.copy_status='available' THEN 1 ELSE 0 END) available
        FROM Branches br LEFT JOIN Book_Copies bc ON bc.branch_id=br.branch_id GROUP BY br.branch_id ORDER BY br.branch_name""")
    return page("branches","สาขาห้องสมุด","เลือกสาขาที่สะดวกสำหรับคุณ",branches=rows)


@app.route("/auth",methods=["GET","POST"])
def auth():
    if request.method=="POST":
        mode=request.form.get("mode")
        if mode=="register":
            try:
                with connect() as db:
                    db.execute("INSERT INTO Members(member_code,full_name,email,phone,join_date,membership_type) VALUES(?,?,?,?,date('now'),?)",
                        (request.form["member_code"].strip(),request.form["full_name"].strip(),request.form.get("email",""),request.form.get("phone",""),request.form.get("membership_type","public")))
                flash("สมัครสมาชิกเรียบร้อยแล้ว", "success")
            except sqlite3.IntegrityError:
                flash("รหัสสมาชิกหรืออีเมลนี้ถูกใช้แล้ว", "error")
            return redirect(url_for("auth"))
        member=one("SELECT * FROM Members WHERE member_code=? AND email=?",(request.form.get("member_code",""),request.form.get("email","")))
        if member:
            session["member_id"]=member["member_id"]; return redirect(url_for("account"))
        flash("ไม่พบข้อมูลสมาชิกที่ตรงกัน", "error")
    return page("auth","เข้าสู่ระบบ / สมัครสมาชิก","เข้าสู่ระบบด้วยรหัสสมาชิกและอีเมล หรือสมัครสมาชิกใหม่")


@app.get("/account")
def account():
    if not session.get("member_id"): return redirect(url_for("auth"))
    member=one("SELECT * FROM Members WHERE member_id=?",(session["member_id"],))
    loans=query("""SELECT l.*,b.title,bc.barcode FROM Loans l JOIN Book_Copies bc ON bc.copy_id=l.copy_id JOIN Books b ON b.book_id=bc.book_id
        WHERE l.member_id=? ORDER BY l.loan_id DESC""",(session["member_id"],))
    return page("account","บัญชีของฉัน","รายการยืมและข้อมูลสมาชิก",member=member,loans=loans)


@app.get("/logout")
def logout(): session.clear(); return redirect(url_for("home"))


@app.get("/admin")
def dashboard():
    stats={"books":one("SELECT COUNT(*) n FROM Books")["n"],"copies":one("SELECT COUNT(*) n FROM Book_Copies")["n"],
        "members":one("SELECT COUNT(*) n FROM Members")["n"],"loans":one("SELECT COUNT(*) n FROM Loans WHERE loan_status IN ('borrowed','overdue')")["n"]}
    recent=query("""SELECT l.loan_id,l.loan_date,l.due_date,l.loan_status,m.full_name,b.title FROM Loans l JOIN Members m ON m.member_id=l.member_id JOIN Book_Copies bc ON bc.copy_id=l.copy_id JOIN Books b ON b.book_id=bc.book_id ORDER BY l.loan_id DESC LIMIT 6""")
    return page("dashboard","แดชบอร์ด","ภาพรวมการดำเนินงานห้องสมุด",stats=stats,recent=recent)


@app.route("/admin/books",methods=["GET","POST"])
def manage_books():
    if request.method=="POST":
        try:
            with connect() as db:
                db.execute("INSERT INTO Books(category_id,publisher_id,isbn,title,publish_year,language) VALUES(?,?,?,?,?,?)",
                    (request.form["category_id"],request.form["publisher_id"],request.form["isbn"],request.form["title"],request.form.get("publish_year") or None,request.form.get("language") or "Thai"))
            flash("เพิ่มหนังสือแล้ว","success")
        except sqlite3.IntegrityError: flash("บันทึกไม่ได้ กรุณาตรวจ ISBN และข้อมูลที่เลือก","error")
        return redirect(url_for("manage_books"))
    books=query("SELECT b.*,c.category_name,p.publisher_name FROM Books b JOIN Categories c ON c.category_id=b.category_id JOIN Publishers p ON p.publisher_id=b.publisher_id ORDER BY b.title")
    return page("manage_books","จัดการหนังสือ","เพิ่มหนังสือใหม่และดูรายการในระบบ",books=books,categories=query("SELECT * FROM Categories"),publishers=query("SELECT * FROM Publishers"))


@app.route("/admin/copies",methods=["GET","POST"])
def manage_copies():
    if request.method=="POST":
        try:
            with connect() as db: db.execute("INSERT INTO Book_Copies(book_id,branch_id,barcode,shelf_location,copy_status) VALUES(?,?,?,?,?)",(request.form["book_id"],request.form["branch_id"],request.form["barcode"],request.form.get("shelf_location"),request.form.get("copy_status","available")))
            flash("เพิ่มสำเนาหนังสือแล้ว","success")
        except sqlite3.IntegrityError: flash("บันทึกไม่ได้ ตรวจบาร์โค้ดและข้อมูลที่เลือก","error")
        return redirect(url_for("manage_copies"))
    rows=query("SELECT bc.*,b.title,br.branch_name FROM Book_Copies bc JOIN Books b ON b.book_id=bc.book_id JOIN Branches br ON br.branch_id=bc.branch_id ORDER BY bc.copy_id DESC")
    return page("copies","จัดการสำเนาหนังสือ","ติดตามบาร์โค้ด สถานะ และตำแหน่งชั้น",copies=rows,books=query("SELECT book_id,title FROM Books ORDER BY title"),branches=query("SELECT * FROM Branches"))


@app.get("/admin/members")
def manage_members():
    q=request.args.get("q","").strip(); rows=query("SELECT * FROM Members WHERE full_name LIKE ? OR member_code LIKE ? ORDER BY member_id DESC",(f"%{q}%",f"%{q}%"))
    return page("members","จัดการสมาชิก","ค้นหาและตรวจสอบข้อมูลสมาชิก",members=rows,q=q)


@app.route("/admin/circulation",methods=["GET","POST"])
def circulation():
    if request.method=="POST":
        action=request.form.get("action")
        try:
            with connect() as db:
                if action=="return":
                    loan_id=int(request.form["loan_id"]); loan=db.execute("SELECT copy_id,due_date FROM Loans WHERE loan_id=? AND loan_status IN ('borrowed','overdue')",(loan_id,)).fetchone()
                    if loan:
                        db.execute("UPDATE Loans SET return_date=date('now'),loan_status=CASE WHEN due_date<date('now') THEN 'returned_late' ELSE 'returned' END WHERE loan_id=?",(loan_id,)); db.execute("UPDATE Book_Copies SET copy_status='available' WHERE copy_id=?",(loan["copy_id"],))
                else:
                    db.execute("INSERT INTO Loans(copy_id,member_id,staff_id,loan_date,due_date,loan_status) VALUES(?,?,?,date('now'),date('now','+14 day'),'borrowed')",(request.form["copy_id"],request.form["member_id"],request.form["staff_id"]))
                    db.execute("UPDATE Book_Copies SET copy_status='on_loan' WHERE copy_id=?",(request.form["copy_id"],))
            flash("บันทึกรายการแล้ว","success")
        except (sqlite3.IntegrityError,ValueError,KeyError): flash("ทำรายการไม่ได้ ตรวจสอบข้อมูลที่กรอก","error")
        return redirect(url_for("circulation"))
    loans=query("SELECT l.*,m.full_name,b.title,bc.barcode FROM Loans l JOIN Members m ON m.member_id=l.member_id JOIN Book_Copies bc ON bc.copy_id=l.copy_id JOIN Books b ON b.book_id=bc.book_id ORDER BY l.loan_id DESC")
    return page("circulation","ยืม - คืนหนังสือ","ทำรายการยืมและบันทึกรับคืน",loans=loans,copies=query("SELECT bc.copy_id,bc.barcode,b.title FROM Book_Copies bc JOIN Books b ON b.book_id=bc.book_id WHERE bc.copy_status='available'"),members=query("SELECT * FROM Members"),staff=query("SELECT * FROM Staff"))


@app.route("/admin/reservations",methods=["GET","POST"])
def reservations():
    if request.method=="POST":
        with connect() as db: db.execute("UPDATE Reservations SET reservation_status=? WHERE reservation_id=?",(request.form["status"],request.form["reservation_id"]))
        flash("อัปเดตการจองแล้ว","success"); return redirect(url_for("reservations"))
    rows=query("SELECT r.*,b.title,m.full_name FROM Reservations r JOIN Books b ON b.book_id=r.book_id JOIN Members m ON m.member_id=r.member_id ORDER BY r.reservation_id DESC")
    return page("reservations","จัดการการจอง","ติดตามคิวและอัปเดตสถานะการจอง",reservations=rows)


@app.route("/admin/reports",methods=["GET","POST"])
def reports():
    if request.method=="POST":
        with connect() as db: db.execute("UPDATE Fines SET paid_status='paid' WHERE fine_id=?",(request.form["fine_id"],))
        flash("บันทึกรับชำระแล้ว","success"); return redirect(url_for("reports"))
    fines=query("SELECT f.*,m.full_name,b.title FROM Fines f JOIN Loans l ON l.loan_id=f.loan_id JOIN Members m ON m.member_id=l.member_id JOIN Book_Copies bc ON bc.copy_id=l.copy_id JOIN Books b ON b.book_id=bc.book_id ORDER BY f.fine_date DESC")
    totals=one("SELECT COUNT(*) n,COALESCE(SUM(amount),0) amount,COALESCE(SUM(CASE WHEN paid_status='unpaid' THEN amount ELSE 0 END),0) unpaid FROM Fines")
    return page("reports","ค่าปรับและรายงาน","สรุปค่าปรับและสถานะการชำระ",fines=fines,totals=totals)


@app.errorhandler(404)
def not_found(error): return page("not_found","ไม่พบหน้าที่ต้องการ","ลองกลับไปเลือกเมนูอีกครั้ง"),404


if __name__ == "__main__": app.run(debug=True)
