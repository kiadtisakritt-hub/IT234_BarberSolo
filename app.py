import sqlite3
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for

app = Flask(__name__)
DB_NAME = "barber.db"

def get_db_connection():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON") # เปิดใช้งาน Foreign Key
    return conn

def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()

    # 1. ตารางลูกค้า (Customers)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS Customers (
            customer_id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            phone TEXT UNIQUE NOT NULL,
            line_id TEXT
        )
    ''')

    # 2. ตารางช่างตัดผม (Barbers)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS Barbers (
            barber_id INTEGER PRIMARY KEY AUTOINCREMENT,
            barber_name TEXT NOT NULL,
            specialty TEXT,
            status TEXT NOT NULL DEFAULT 'พร้อมให้บริการ'
        )
    ''')

    # 3. ตารางบริการ (Services)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS Services (
            service_id INTEGER PRIMARY KEY AUTOINCREMENT,
            service_name TEXT UNIQUE NOT NULL,
            price REAL NOT NULL,
            duration_mins INTEGER NOT NULL
        )
    ''')

    # 4. ตารางการจองคิว (Bookings)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS Bookings (
            booking_id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER NOT NULL,
            barber_id INTEGER NOT NULL,
            service_id INTEGER NOT NULL,
            booking_date DATE NOT NULL,
            booking_time TIME NOT NULL,
            status TEXT NOT NULL DEFAULT 'รอดำเนินการ',
            FOREIGN KEY (customer_id) REFERENCES Customers(customer_id),
            FOREIGN KEY (barber_id) REFERENCES Barbers(barber_id),
            FOREIGN KEY (service_id) REFERENCES Services(service_id)
        )
    ''')

    # 5. ตารางการชำระเงิน (Payments)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS Payments (
            payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
            booking_id INTEGER UNIQUE NOT NULL,
            total_amount REAL NOT NULL,
            payment_method TEXT NOT NULL,
            paid_at DATETIME NOT NULL,
            FOREIGN KEY (booking_id) REFERENCES Bookings(booking_id) ON DELETE CASCADE
        )
    ''')

    # เพิ่มข้อมูลเริ่มต้น (หากยังไม่มีข้อมูลในตาราง Barbers)
    cursor.execute("SELECT COUNT(*) FROM Barbers")
    if cursor.fetchone()[0] == 0:
        cursor.executemany("INSERT INTO Barbers (barber_name, specialty) VALUES (?, ?)", [
            ("ช่างต้น", "ตัดผมชาย / วินเทจ"),
            ("ช่างบีม", "ดัดวอลลุ่ม / ทำสี"),
            ("ช่างนนท์", "สระ-ซอย / กันขอบ")
        ])
        cursor.executemany("INSERT INTO Services (service_name, price, duration_mins) VALUES (?, ?, ?)", [
            ("ตัดผมชาย + สระ", 250.0, 45),
            ("ตัดผม + โกนหนวด", 300.0, 60),
            ("ทำสีผมแฟชั่น", 850.0, 120)
        ])

    conn.commit()
    conn.close()

# รันสร้างตารางทันทีที่เปิดแอป
init_db()

# --- หน้าแรก: Dashboard และตารางจัดการคิว (READ) ---
@app.route('/')
def index():
    conn = get_db_connection()

    # คำสั่ง SQL JOIN 4 ตารางหลักเพื่อแสดงรายการคิวทั้งหมด
    bookings = conn.execute('''
        SELECT 
            b.booking_id, b.booking_date, b.booking_time, b.status,
            c.full_name AS customer_name, c.phone,
            br.barber_name,
            s.service_name, s.price
        FROM Bookings b
        JOIN Customers c ON b.customer_id = c.customer_id
        JOIN Barbers br ON b.barber_id = br.barber_id
        JOIN Services s ON b.service_id = s.service_id
        ORDER BY b.booking_date DESC, b.booking_time ASC
    ''').fetchall()

    # ดึงข้อมูลสำหรับ Dropdown และสถิติ Dashboard
    barbers = conn.execute("SELECT * FROM Barbers").fetchall()
    services = conn.execute("SELECT * FROM Services").fetchall()
    
    total_bookings = len(bookings)
    pending_count = sum(1 for b in bookings if b['status'] == 'รอดำเนินการ')
    total_revenue = conn.execute("SELECT COALESCE(SUM(total_amount), 0) FROM Payments").fetchone()[0]

    conn.close()
    return render_template('index.html', 
                           bookings=bookings, 
                           barbers=barbers, 
                           services=services,
                           total_bookings=total_bookings,
                           pending_count=pending_count,
                           total_revenue=total_revenue)

# --- เพิ่มการจองคิวใหม่ (CREATE) ---
@app.route('/add_booking', methods=['POST'])
def add_booking():
    full_name = request.form['full_name']
    phone = request.form['phone']
    line_id = request.form.get('line_id', '')
    barber_id = request.form['barber_id']
    service_id = request.form['service_id']
    booking_date = request.form['booking_date']
    booking_time = request.form['booking_time']

    conn = get_db_connection()
    cursor = conn.cursor()

    # ตรวจสอบว่ามีลูกค้าเบอร์นี้อยู่แล้วหรือไม่ (ป้องกันเบอร์ซ้ำตาม Constraint UNIQUE)
    customer = cursor.execute("SELECT customer_id FROM Customers WHERE phone = ?", (phone,)).fetchone()
    if customer:
        customer_id = customer['customer_id']
        cursor.execute("UPDATE Customers SET full_name = ?, line_id = ? WHERE customer_id = ?", 
                       (full_name, line_id, customer_id))
    else:
        cursor.execute("INSERT INTO Customers (full_name, phone, line_id) VALUES (?, ?, ?)", 
                       (full_name, phone, line_id))
        customer_id = cursor.lastrowid

    # บันทึกข้อมูลลงตาราง Bookings
    cursor.execute('''
        INSERT INTO Bookings (customer_id, barber_id, service_id, booking_date, booking_time)
        VALUES (?, ?, ?, ?, ?)
    ''', (customer_id, barber_id, service_id, booking_date, booking_time))

    conn.commit()
    conn.close()
    return redirect(url_for('index'))

# --- อัปเดตสถานะเป็นเสร็จสิ้นและบันทึกยอดเงิน (UPDATE + INSERT Payment) ---
@app.route('/complete/<int:booking_id>', methods=['POST'])
def complete_booking(booking_id):
    payment_method = request.form.get('payment_method', 'เงินสด')
    conn = get_db_connection()
    cursor = conn.cursor()

    # อัปเดตสถานะในตาราง Bookings
    cursor.execute("UPDATE Bookings SET status = 'เสร็จสิ้น' WHERE booking_id = ?", (booking_id,))

    # ดึงราคาบริการเพื่อบันทึกลงตาราง Payments
    row = cursor.execute('''
        SELECT s.price FROM Bookings b
        JOIN Services s ON b.service_id = s.service_id
        WHERE b.booking_id = ?
    ''', (booking_id,)).fetchone()

    if row:
        cursor.execute('''
            INSERT OR IGNORE INTO Payments (booking_id, total_amount, payment_method, paid_at)
            VALUES (?, ?, ?, ?)
        ''', (booking_id, row['price'], payment_method, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))

    conn.commit()
    conn.close()
    return redirect(url_for('index'))

# --- ลบรายการจอง (DELETE) ---
@app.route('/delete/<int:booking_id>', methods=['POST'])
def delete_booking(booking_id):
    conn = get_db_connection()
    conn.execute("DELETE FROM Bookings WHERE booking_id = ?", (booking_id,))
    conn.commit()
    conn.close()
    return redirect(url_for('index'))

if __name__ == '__main__':
    app.run(debug=True)
