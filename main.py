import os
import re
import sqlite3
import pandas as pd
from datetime import datetime
from pathlib import Path
from kivy.app import App
from kivy.lang import Builder
from kivy.uix.screenmanager import Screen
from kivy.uix.popup import Popup
from kivy.uix.label import Label
from kivy.uix.filechooser import FileChooserListView
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.scrollview import ScrollView
from kivy.uix.gridlayout import GridLayout
from kivy.uix.spinner import Spinner
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib import colors
from reportlab.platypus import Table, TableStyle

DB_NAME = "exam_seating.db"


# ---------------- Database Functions ----------------
def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS students (
            reg_id TEXT PRIMARY KEY,
            room_number TEXT,
            seat_number TEXT
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS rooms (
            room_number TEXT PRIMARY KEY,
            number_of_benchs INTEGER,
            room_details TEXT
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS exam_info (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            semester TEXT,
            branch TEXT,
            subject_name TEXT,
            subject_code TEXT,
            date TEXT,
            time TEXT,
            year TEXT 
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS internal_seating (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reg_id TEXT,
            room_number TEXT,
            bench_number TEXT,
            seat_position TEXT,
            FOREIGN KEY(reg_id) REFERENCES students(reg_id)
        )
    ''')
    # Add this inside the init_db() function, after creating the teachers table
    c.execute('''
            CREATE TABLE IF NOT EXISTS teacher_availability (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                teacher_id TEXT,
                date TEXT,
                time TEXT,
                branch TEXT,
                FOREIGN KEY(teacher_id) REFERENCES teachers(teacher_id)
            )
        ''')
    # New tables for teachers and non-teaching staff
    # Inside init_db() function, change this:
    c.execute('''
        CREATE TABLE IF NOT EXISTS teachers (
            teacher_id TEXT,
            name TEXT,
            department TEXT,
            available_date TEXT,
            available_time TEXT
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS teacher_relief_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            teacher_id TEXT,
            assigned_rooms TEXT,
            exam_type TEXT,
            relief_interval INTEGER DEFAULT 30,
            FOREIGN KEY(teacher_id) REFERENCES teachers(teacher_id)
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS non_teaching (
            non_teaching_id TEXT PRIMARY KEY,
            name TEXT,
            department TEXT
        )
    ''')
    # New table for user registration
    c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY,
            password TEXT NOT NULL,
            role TEXT NOT NULL,
            UNIQUE(user_id)
        )
    ''')
    # New tables to store teacher and non-teaching assignments
    c.execute('''
        CREATE TABLE IF NOT EXISTS teacher_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            teacher_id TEXT,
            room_number TEXT,
            exam_type TEXT,
            FOREIGN KEY(teacher_id) REFERENCES teachers(teacher_id)
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS non_teaching_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            non_teaching_id TEXT,
            room_number TEXT,
            exam_type TEXT,
            FOREIGN KEY(non_teaching_id) REFERENCES non_teaching(non_teaching_id)
        )
    ''')

    try:
        c.execute("PRAGMA table_info(exam_info)")
        columns = [col[1] for col in c.fetchall()]
        if 'year' not in columns:
            c.execute("ALTER TABLE exam_info ADD COLUMN year TEXT")
    except sqlite3.OperationalError as e:
        print(f"Database setup warning: {e}")

    try:
        c.execute("PRAGMA table_info(rooms)")
        columns = [col[1] for col in c.fetchall()]
        if 'room_details' not in columns:
            c.execute("ALTER TABLE rooms ADD COLUMN room_details TEXT")
    except sqlite3.OperationalError as e:
        print(f"Database setup warning: {e}")

    try:
        c.execute("PRAGMA table_info(teachers)")
        columns = [col[1] for col in c.fetchall()]
        if 'available_date' not in columns:
            c.execute("ALTER TABLE teachers ADD COLUMN available_date TEXT")
        if 'available_time' not in columns:
            c.execute("ALTER TABLE teachers ADD COLUMN available_time TEXT")
    except sqlite3.OperationalError as e:
        print(f"Database setup warning: {e}")

    try:
        c.execute("PRAGMA table_info(teachers)")
        columns = [col[1] for col in c.fetchall()]
        if 'status' not in columns:
            c.execute("ALTER TABLE teachers ADD COLUMN status TEXT DEFAULT 'Normal'")
    except sqlite3.OperationalError as e:
        print(f"Database setup warning: {e}")

    conn.commit()
    conn.close()


def register_user(user_id, password, role):
    """Register a new user with validation"""
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()

    # Validate user_id exists in respective table
    if role == "student":
        c.execute("SELECT reg_id FROM students WHERE reg_id = ?", (user_id,))
        if not c.fetchone():
            conn.close()
            return False, "Student ID not found. Please contact admin."
    elif role == "teacher":
        c.execute("SELECT teacher_id FROM teachers WHERE teacher_id = ?", (user_id,))
        if not c.fetchone():
            conn.close()
            return False, "Teacher ID not found. Please contact admin."
    elif role == "non_teaching":
        c.execute("SELECT non_teaching_id FROM non_teaching WHERE non_teaching_id = ?", (user_id,))
        if not c.fetchone():
            conn.close()
            return False, "Non-Teaching ID not found. Please contact admin."
    else:
        conn.close()
        return False, "Invalid role selected."

    # Check if user already registered
    c.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
    if c.fetchone():
        conn.close()
        return False, "User ID already registered. Please login."

    # Register user
    try:
        c.execute("INSERT INTO users (user_id, password, role) VALUES (?, ?, ?)",
                  (user_id, password, role))
        conn.commit()
        conn.close()
        return True, "Registration successful!"
    except Exception as e:
        conn.close()
        return False, f"Registration failed: {e}"


def authenticate_user(user_id, password):
    """Authenticate user and return role"""
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()

    c.execute("SELECT password, role FROM users WHERE user_id = ?", (user_id,))
    result = c.fetchone()
    conn.close()

    if result:
        stored_password, role = result
        if stored_password == password:
            return True, role
        else:
            return False, None
    else:
        return False, None


def extract_branch_from_usn(usn):
    match = re.search(r'1KS\d{2}([A-Z]{2,3})', usn.upper())
    return match.group(1) if match else "UNK"


def extract_branch_and_year_group_from_usn(usn):
    usn = usn.upper()
    match = re.search(r'1KS(\d{2})([A-Z]{2,3})', usn)
    if match:
        year_code = match.group(1)
        branch_code = match.group(2)
        return f"{branch_code}_{year_code}"
    return "UNK_00"


def store_non_teaching_csv_in_db(csv_path):
    """Store non-teaching staff data from CSV - requires 'NON-TEACHING ID' or 'NON TEACHING ID' column"""
    df = pd.read_csv(csv_path)
    df.columns = df.columns.str.strip().str.upper()

    # Check for NON-TEACHING ID column (handle variations)
    non_teaching_id_col = None
    for c in df.columns:
        if ("NON" in c and "TEACHING" in c and "ID" in c) or ("NONTEACHING" in c and "ID" in c):
            non_teaching_id_col = c
            break

    if not non_teaching_id_col:
        raise KeyError("CSV must have 'NON-TEACHING ID' column")

    # Optional columns
    name_col = next((c for c in df.columns if "NAME" in c), None)
    dept_col = next((c for c in df.columns if "DEPT" in c or "DEPARTMENT" in c), None)

    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    count = 0
    for _, row in df.iterrows():
        non_teaching_id = str(row[non_teaching_id_col]).strip()
        name = str(row[name_col]).strip() if name_col and pd.notna(row[name_col]) else ""
        dept = str(row[dept_col]).strip() if dept_col and pd.notna(row[dept_col]) else ""
        if non_teaching_id:
            c.execute("INSERT OR REPLACE INTO non_teaching (non_teaching_id, name, department) VALUES (?, ?, ?)",
                      (non_teaching_id, name, dept))
            count += 1
    conn.commit()
    conn.close()
    return count


def store_csv_in_db(csv_path):
    df = pd.read_csv(csv_path)
    df.columns = df.columns.str.strip().str.upper()
    reg_col = next((c for c in df.columns if "REG" in c and "ID" in c), None)
    if not reg_col:
        raise KeyError("CSV must have 'REGISTER ID' column")
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    for _, row in df.iterrows():
        reg_id = str(row[reg_col]).strip()
        if reg_id:
            c.execute("INSERT OR IGNORE INTO students (reg_id, room_number, seat_number) VALUES (?, ?, ?)",
                      (reg_id, None, None))
    conn.commit()
    conn.close()


def time_ranges_overlap(time1, time2):
    """Check if two time ranges overlap"""
    if not time1 or not time2:
        return False

    try:
        # Parse time ranges like "8:30-1:00" or "2:00-5:00"
        def parse_time_range(time_str):
            parts = time_str.replace(" ", "").split("-")
            if len(parts) != 2:
                return None, None

            def to_minutes(t):
                # Handle formats like "8:30" or "1:00"
                if ":" in t:
                    h, m = t.split(":")
                    return int(h) * 60 + int(m)
                return int(t) * 60

            start = to_minutes(parts[0])
            end = to_minutes(parts[1])

            # Handle cases where end time is in PM (like 1:00 PM = 13:00)
            if end < start and end < 12 * 60:
                end += 12 * 60

            return start, end

        start1, end1 = parse_time_range(time1)
        start2, end2 = parse_time_range(time2)

        if None in (start1, end1, start2, end2):
            return False

        # Check if ranges overlap
        return not (end1 <= start2 or end2 <= start1)

    except:
        return False


def store_teacher_csv_in_db(csv_path):
    """Store teacher data from CSV - includes status column for Normal/Reliever"""
    df = pd.read_csv(csv_path)
    df.columns = df.columns.str.strip().str.upper()

    # Check for TEACHER ID column
    teacher_id_col = next((c for c in df.columns if "TEACHER" in c and "ID" in c), None)
    if not teacher_id_col:
        raise KeyError("CSV must have 'TEACHER ID' column")

    # Optional columns
    name_col = next((c for c in df.columns if "NAME" in c), None)
    dept_col = next((c for c in df.columns if "DEPT" in c or "DEPARTMENT" in c), None)
    date_col = next((c for c in df.columns if "DATE" in c), None)
    time_col = next((c for c in df.columns if "TIME" in c), None)
    status_col = next((c for c in df.columns if "STATUS" in c), None)

    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    count = 0

    for _, row in df.iterrows():
        teacher_id = str(row[teacher_id_col]).strip()
        name = str(row[name_col]).strip() if name_col and pd.notna(row[name_col]) else ""
        dept = str(row[dept_col]).strip() if dept_col and pd.notna(row[dept_col]) else ""
        date = str(row[date_col]).strip() if date_col and pd.notna(row[date_col]) else ""
        time = str(row[time_col]).strip() if time_col and pd.notna(row[time_col]) else ""
        status = str(row[status_col]).strip().title() if status_col and pd.notna(row[status_col]) else "Normal"

        if teacher_id:
            c.execute(
                "INSERT INTO teachers (teacher_id, name, department, available_date, available_time, status) VALUES (?, ?, ?, ?, ?, ?)",
                (teacher_id, name, dept, date, time, status))
            count += 1

    conn.commit()
    conn.close()
    return count


def add_room_db(room_number, benches, room_details=""):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO rooms (room_number, number_of_benchs, room_details) VALUES (?, ?, ?)",
              (room_number, benches, room_details))
    conn.commit()
    conn.close()


def save_exam_info_db(info):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''
        INSERT INTO exam_info (semester, branch, subject_name, subject_code, date, time, year)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (info["semester"], info["branch"], info["subject_name"], info["subject_code"], info["date"], info["time"],
          info["year"]))
    conn.commit()
    conn.close()

def get_available_teachers(exam_date=None, exam_time=None):
    """Get list of teachers available for the given date and time - returns ALL matching entries in order"""
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    # Get all teachers with their full information
    c.execute("SELECT teacher_id, name, department, available_date, available_time, ROWID FROM teachers ORDER BY ROWID")
    all_teachers = c.fetchall()
    conn.close()

    if not exam_date or not exam_time:
        # If no date/time specified, return all teachers (for backward compatibility)
        return [(t[0], t[1], t[2]) for t in all_teachers]

    available_teachers = []
    for teacher in all_teachers:
        t_id, t_name, t_dept, t_date, t_time, rowid = teacher

        # Check if teacher has date/time specified
        if not t_date or not t_time:
            continue

        # Normalize dates for comparison (remove any extra spaces)
        db_date = t_date.strip() if t_date else ""
        exam_date_normalized = exam_date.strip() if exam_date else ""

        # Check if dates match
        if db_date != exam_date_normalized:
            continue

        # Check if times overlap
        if not time_ranges_overlap(t_time, exam_time):
            continue

        # Add this teacher entry with all information
        available_teachers.append((t_id, t_name, t_dept))

    return available_teachers


def get_reliever_assignments(exam_type):
    """Get reliever teacher assignments"""
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("""
        SELECT tra.teacher_id, t.name, tra.assigned_rooms, tra.relief_interval
        FROM teacher_relief_assignments tra
        JOIN teachers t ON tra.teacher_id = t.teacher_id
        WHERE tra.exam_type = ?
    """, (exam_type,))
    results = c.fetchall()
    conn.close()
    return results

def get_available_non_teaching():
    """Get list of all non-teaching staff from database"""
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT non_teaching_id, name, department FROM non_teaching")
    non_teaching = c.fetchall()
    conn.close()
    return non_teaching


def get_available_teachers_for_exam(exam_date, exam_time, student_branches):
    """Get teachers available for specific date/time, prioritizing branch matching"""
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()

    # Get all teachers available for this date and time
    c.execute("""
        SELECT DISTINCT t.teacher_id, t.name, ta.branch 
        FROM teachers t
        JOIN teacher_availability ta ON t.teacher_id = ta.teacher_id
        WHERE ta.date = ? AND ta.time = ?
        ORDER BY ta.branch
    """, (exam_date, exam_time))

    available_teachers = c.fetchall()
    conn.close()

    if not available_teachers:
        return []

    # Separate teachers by branch match
    matched_branch_teachers = []
    other_teachers = []

    for teacher in available_teachers:
        teacher_id, name, teacher_branch = teacher
        if teacher_branch in student_branches:
            matched_branch_teachers.append(teacher)
        else:
            other_teachers.append(teacher)

    # Return matched branch teachers first, then others
    return matched_branch_teachers + other_teachers


def save_teacher_assignments(room_teachers, exam_type):
    """Save teacher assignments to database"""
    conn = None
    max_retries = 3
    retry_count = 0

    while retry_count < max_retries:
        try:
            conn = sqlite3.connect(DB_NAME, timeout=30)
            c = conn.cursor()

            # Clear previous assignments for this exam type
            c.execute("DELETE FROM teacher_assignments WHERE exam_type = ?", (exam_type,))

            # Insert new assignments
            for room, teachers in room_teachers.items():
                for teacher in teachers:
                    teacher_id = teacher[0]
                    c.execute("INSERT INTO teacher_assignments (teacher_id, room_number, exam_type) VALUES (?, ?, ?)",
                              (teacher_id, room, exam_type))

            conn.commit()
            break  # Success, exit retry loop

        except sqlite3.OperationalError as e:
            retry_count += 1
            if conn:
                conn.close()
                conn = None
            if retry_count >= max_retries:
                print(f"Error saving teacher assignments after {max_retries} retries: {e}")
            else:
                import time
                time.sleep(0.5)  # Wait before retry

        except Exception as e:
            if conn:
                conn.rollback()
            print(f"Error saving teacher assignments: {e}")
            break

        finally:
            if conn:
                conn.close()


def save_non_teaching_assignments(room_non_teaching, exam_type):
    """Save non-teaching assignments to database"""
    conn = None
    max_retries = 3
    retry_count = 0

    while retry_count < max_retries:
        try:
            conn = sqlite3.connect(DB_NAME, timeout=30)
            c = conn.cursor()

            # Clear previous assignments for this exam type
            c.execute("DELETE FROM non_teaching_assignments WHERE exam_type = ?", (exam_type,))

            # Insert new assignments
            for room, staff_list in room_non_teaching.items():
                for staff in staff_list:
                    staff_id = staff[0]
                    c.execute(
                        "INSERT INTO non_teaching_assignments (non_teaching_id, room_number, exam_type) VALUES (?, ?, ?)",
                        (staff_id, room, exam_type))

            conn.commit()
            break  # Success, exit retry loop

        except sqlite3.OperationalError as e:
            retry_count += 1
            if conn:
                conn.close()
                conn = None
            if retry_count >= max_retries:
                print(f"Error saving non-teaching assignments after {max_retries} retries: {e}")
            else:
                import time
                time.sleep(0.5)  # Wait before retry

        except Exception as e:
            if conn:
                conn.rollback()
            print(f"Error saving non-teaching assignments: {e}")
            break

        finally:
            if conn:
                conn.close()

def assign_teachers_to_rooms(rooms, teachers_per_room_func, exam_date=None, exam_time=None):
    """Assign teachers to rooms - handles Normal and Reliever teachers separately"""
    teachers = get_available_teachers(exam_date, exam_time)

    if not teachers:
        return {}

    # Separate normal and reliever teachers
    normal_teachers = []
    reliever_teachers = []

    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()

    for teacher in teachers:
        t_id = teacher[0]
        c.execute("SELECT status FROM teachers WHERE teacher_id = ? LIMIT 1", (t_id,))
        result = c.fetchone()
        status = result[0] if result else "Normal"

        if status and status.lower() == "reliever":
            reliever_teachers.append(teacher)
        else:
            normal_teachers.append(teacher)

    conn.close()

    # Assign normal teachers first
    teacher_idx = 0
    room_teachers = {}

    for room, benches in rooms:
        num_teachers = teachers_per_room_func(benches)
        assigned = []

        for _ in range(num_teachers):
            if teacher_idx < len(normal_teachers):
                assigned.append(normal_teachers[teacher_idx])
                teacher_idx += 1
            else:
                break

        if assigned:
            room_teachers[room] = assigned

    # Assign reliever teachers to multiple rooms equally
    if reliever_teachers:
        total_rooms = len(rooms)
        rooms_per_reliever = max(1, total_rooms // len(reliever_teachers))

        for idx, reliever in enumerate(reliever_teachers):
            # Calculate which rooms this reliever covers
            start_room = idx * rooms_per_reliever
            end_room = min(start_room + rooms_per_reliever, total_rooms)

            # If last reliever, assign remaining rooms
            if idx == len(reliever_teachers) - 1:
                end_room = total_rooms

            assigned_room_list = [rooms[i][0] for i in range(start_room, end_room)]

            # Store reliever assignment separately
            conn = sqlite3.connect(DB_NAME)
            c = conn.cursor()
            c.execute(
                "INSERT OR REPLACE INTO teacher_relief_assignments (teacher_id, assigned_rooms, exam_type) VALUES (?, ?, ?)",
                (reliever[0], ",".join(assigned_room_list), "exam")
            )
            conn.commit()
            conn.close()

    return room_teachers


def assign_non_teaching_to_rooms(rooms):
    """Assign one non-teaching staff per room"""
    non_teaching = get_available_non_teaching()
    if not non_teaching:
        return {}

    staff_idx = 0
    room_non_teaching = {}

    for room, benches in rooms:
        assigned = []
        if staff_idx < len(non_teaching):
            assigned.append(non_teaching[staff_idx])
            staff_idx += 1
        else:
            # Cycle back if not enough staff
            staff_idx = 0
            if non_teaching:
                assigned.append(non_teaching[staff_idx])
                staff_idx += 1
        room_non_teaching[room] = assigned

    return room_non_teaching


def assign_seats_db():
    conn = None
    room_teachers = {}
    room_non_teaching = {}
    data = []

    try:
        conn = sqlite3.connect(DB_NAME, timeout=30)
        c = conn.cursor()

        c.execute("UPDATE students SET room_number = NULL, seat_number = NULL")

        c.execute("SELECT room_number, number_of_benchs FROM rooms ORDER BY room_number")
        rooms = c.fetchall()

        # Get exam date and time from latest exam info
        c.execute("SELECT date, time FROM exam_info ORDER BY id DESC LIMIT 1")
        exam_info = c.fetchone()
        exam_date = exam_info[0] if exam_info else None
        exam_time = exam_info[1] if exam_info else None

        c.execute("SELECT reg_id FROM students WHERE room_number IS NULL")
        students = [r[0] for r in c.fetchall()]

        branch_dict = {}
        for usn in students:
            branch_year_group = extract_branch_and_year_group_from_usn(usn)
            branch_dict.setdefault(branch_year_group, []).append(usn)

        branches = sorted(branch_dict.keys(), key=lambda b: len(branch_dict[b]), reverse=True)
        branch_pointers = {b: 0 for b in branches}

        def get_next_student(branch_year_group):
            if branch_year_group and branch_pointers.get(branch_year_group, 0) < len(
                    branch_dict.get(branch_year_group, [])):
                student = branch_dict[branch_year_group][branch_pointers[branch_year_group]]
                branch_pointers[branch_year_group] += 1
                return student
            return None

        def next_available_branch_group(exclude=None):
            for b in branches:
                if b != exclude and branch_pointers[b] < len(branch_dict[b]):
                    return b
            return None

        assignments = []

        for room, benches in rooms:
            room_seat_num = 1
            total_capacity = benches * 2
            students_assigned = 0

            branch_A = next_available_branch_group()
            if not branch_A:
                break

            branch_B = next_available_branch_group(exclude=branch_A)
            if not branch_B:
                branch_B = branch_A

            columns_filled = 0
            max_columns = benches * 2

            while columns_filled < max_columns and students_assigned < total_capacity:
                for row in range(6):
                    if students_assigned >= total_capacity:
                        break
                    student = get_next_student(branch_A)
                    if student:
                        seat_number = f"A{room_seat_num}"
                        assignments.append((room, seat_number, student))
                        students_assigned += 1
                        room_seat_num += 1

                columns_filled += 1

                if branch_A and branch_pointers[branch_A] >= len(branch_dict[branch_A]):
                    temp_A = next_available_branch_group(exclude=branch_B)
                    branch_A = temp_A if temp_A else None

                if students_assigned >= total_capacity or not (branch_A or branch_B):
                    break

                for row in range(6):
                    if students_assigned >= total_capacity:
                        break
                    student = get_next_student(branch_B)
                    if student:
                        seat_number = f"A{room_seat_num}"
                        assignments.append((room, seat_number, student))
                        students_assigned += 1
                        room_seat_num += 1

                columns_filled += 1

                if branch_B and branch_pointers[branch_B] >= len(branch_dict[branch_B]):
                    temp_B = next_available_branch_group(exclude=branch_A)
                    branch_B = temp_B if temp_B else None

                if not (branch_A or branch_B):
                    break

        for room, seat, reg_id in assignments:
            c.execute("UPDATE students SET room_number=?, seat_number=? WHERE reg_id=?", (room, seat, reg_id))

        conn.commit()

        c.execute(
            "SELECT room_number, seat_number, reg_id FROM students WHERE room_number IS NOT NULL "
            "ORDER BY room_number, CAST(SUBSTR(seat_number, 2) AS INTEGER)"
        )
        data = c.fetchall()

        # Assign teachers with date/time matching
        def exam_teacher_count(benches):
            return 2 if benches >= 20 else 1

        room_teachers = assign_teachers_to_rooms(rooms, exam_teacher_count, exam_date, exam_time)

        # Assign non-teaching staff: 1 per room
        room_non_teaching = assign_non_teaching_to_rooms(rooms)

    except Exception as e:
        if conn:
            conn.rollback()
        raise e
    finally:
        if conn:
            conn.close()

    # Save assignments AFTER closing the main connection
    if room_teachers:
        save_teacher_assignments(room_teachers, "exam")
    if room_non_teaching:
        save_non_teaching_assignments(room_non_teaching, "exam")

    return data, room_teachers, room_non_teaching


def assign_internal_seats_db():
    conn = None
    room_teachers = {}
    room_non_teaching = {}
    data = []

    try:
        conn = sqlite3.connect(DB_NAME, timeout=30)
        c = conn.cursor()

        c.execute("DELETE FROM internal_seating")

        c.execute("SELECT room_number, number_of_benchs FROM rooms ORDER BY room_number")
        rooms = c.fetchall()

        # Get exam date and time from latest exam info
        c.execute("SELECT date, time FROM exam_info ORDER BY id DESC LIMIT 1")
        exam_info = c.fetchone()
        exam_date = exam_info[0] if exam_info else None
        exam_time = exam_info[1] if exam_info else None

        total_benches = sum(benches for _, benches in rooms)

        c.execute("SELECT reg_id FROM students")
        students = [r[0] for r in c.fetchall()]

        total_students = len(students)

        branch_dict = {}
        for usn in students:
            branch = extract_branch_from_usn(usn)
            branch_dict.setdefault(branch, []).append(usn)

        branches = sorted(branch_dict.keys(), key=lambda b: len(branch_dict[b]), reverse=True)
        branch_pointers = {b: 0 for b in branches}

        def get_next_student(branch):
            if branch and branch_pointers.get(branch, 0) < len(branch_dict.get(branch, [])):
                student = branch_dict[branch][branch_pointers[branch]]
                branch_pointers[branch] += 1
                return student
            return None

        def next_available_branch(exclude=None):
            for b in branches:
                if b != exclude and branch_pointers[b] < len(branch_dict[b]):
                    return b
            return None

        students_per_bench_capacity = total_benches * 2
        if total_students > students_per_bench_capacity:
            mode = "three_per_bench"
        else:
            mode = "two_per_bench"

        assignments = []
        bench_num = 1

        if mode == "two_per_bench":
            for room, benches in rooms:
                for _ in range(benches):
                    branch = next_available_branch()
                    if not branch:
                        break

                    student1 = get_next_student(branch)
                    student2 = get_next_student(branch)

                    if student1:
                        assignments.append((room, bench_num, "Left", student1, branch))
                    if student2:
                        assignments.append((room, bench_num, "Right", student2, branch))

                    bench_num += 1
        else:
            for room, benches in rooms:
                for _ in range(benches):
                    branch_left = next_available_branch()
                    if not branch_left:
                        break

                    branch_middle = next_available_branch(exclude=branch_left)
                    if not branch_middle:
                        branch_middle = branch_left

                    branch_right = next_available_branch(exclude=branch_middle)
                    if not branch_right:
                        branch_right = branch_left

                    student_left = get_next_student(branch_left)
                    student_middle = get_next_student(branch_middle)
                    student_right = get_next_student(branch_right)

                    if student_left:
                        assignments.append((room, bench_num, "Left", student_left, branch_left))
                    if student_middle:
                        assignments.append((room, bench_num, "Middle", student_middle, branch_middle))
                    if student_right:
                        assignments.append((room, bench_num, "Right", student_right, branch_right))

                    bench_num += 1

        for room, bench, position, reg_id, branch in assignments:
            c.execute('''
                    INSERT INTO internal_seating (reg_id, room_number, bench_number, seat_position)
                    VALUES (?, ?, ?, ?)
                ''', (reg_id, room, str(bench), position))

        conn.commit()

        c.execute('''
                SELECT room_number, bench_number, seat_position, reg_id 
                FROM internal_seating 
                ORDER BY room_number, CAST(bench_number AS INTEGER), 
                         CASE WHEN seat_position='Left' THEN 1 WHEN seat_position='Middle' THEN 2 ELSE 3 END
            ''')
        data = c.fetchall()

        # Assign 2 teachers per room for internal seating
        def internal_teacher_count(benches):
            return 2

        room_teachers = assign_teachers_to_rooms(rooms, internal_teacher_count, exam_date, exam_time)

        # Assign non-teaching staff: 1 per room
        room_non_teaching = assign_non_teaching_to_rooms(rooms)

    except Exception as e:
        if conn:
            conn.rollback()
        raise e
    finally:
        if conn:
            conn.close()

    # Save assignments AFTER closing the main connection
    if room_teachers:
        save_teacher_assignments(room_teachers, "internal")
    if room_non_teaching:
        save_non_teaching_assignments(room_non_teaching, "internal")

    return data, room_teachers, room_non_teaching

def export_internal_to_pdf(csv_path, data, room_teachers=None):
    if room_teachers is None:
        room_teachers = {}
    output_path = os.path.join(os.path.dirname(csv_path), f"internal_assigned_{datetime.now().strftime('%H%M%S')}.pdf")
    c = canvas.Canvas(output_path, pagesize=A4)
    width, height = A4

    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT semester, branch, subject_name, subject_code, date, time, year FROM exam_info ORDER BY id DESC")
    all_exam_info = cursor.fetchall()
    conn.close()

    room_data = {}
    for room, bench, position, reg_id in data:
        if room not in room_data:
            room_data[room] = []
        position_code = position[0]
        seat_label = f"B{bench}-{position_code}"
        room_data[room].append((seat_label, reg_id))

    c.setFont("Helvetica-Bold", 14)
    c.drawCentredString(width / 2, height - 30, "K.S.INSTITUTE OF TECHNOLOGY - INTERNAL EXAM")

    y_pos = height - 55

    all_semesters = []
    all_branches = []
    all_subject_names = []
    all_subject_codes = []
    unique_date = ""
    unique_time = ""

    for exam_info in all_exam_info:
        semester, branch, subject_name, subject_code, date, time, year = exam_info

        if semester and semester not in all_semesters:
            all_semesters.append(semester)
        if branch and branch not in all_branches:
            all_branches.append(branch)
        if subject_name:
            subjects = [s.strip() for s in subject_name.split(',')]
            all_subject_names.extend([s for s in subjects if s not in all_subject_names])
        if subject_code:
            codes = [sc.strip() for sc in subject_code.split(',')]
            all_subject_codes.extend([sc for sc in codes if sc not in all_subject_codes])

        if not unique_date and date:
            unique_date = date
        if not unique_time and time:
            unique_time = time

    if y_pos < 350:
        c.showPage()
        y_pos = height - 55

    semester_str = ", ".join(all_semesters)
    branch_str = ", ".join(all_branches)
    subject_names_str = ", ".join(all_subject_names)
    subject_codes_str = ", ".join(all_subject_codes)

    header_table_data = [
        ["COURSE & SEM", f"{branch_str}\n{semester_str}"],
        ["SUBJECT WITH CODE", f"{subject_names_str}\n{subject_codes_str}"],
        [f"DATE: {unique_date}", f"TIME: {unique_time}"]
    ]

    header_table = Table(header_table_data, colWidths=[120, 330])
    header_table.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ('BACKGROUND', (0, 0), (-1, 0), colors.lightgrey),
        ('FONT', (0, 0), (-1, 0), 'Helvetica-Bold', 10),
        ('FONT', (0, 1), (-1, -1), 'Helvetica', 9),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ROWHEIGHTS', (0, 0), (-1, 0), 30),
        ('ROWHEIGHTS', (0, 1), (-1, 1), 50),
        ('ROWHEIGHTS', (0, 2), (-1, 2), 25),
    ]))

    header_table.wrapOn(c, width, height)
    header_height = 105
    header_table.drawOn(c, 40, y_pos - header_height)
    y_pos -= (header_height + 25)

    for room_name, seats in room_data.items():
        if y_pos < 200:
            c.showPage()
            y_pos = height - 50

        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute("SELECT room_details FROM rooms WHERE room_number = ?", (room_name,))
        result = cursor.fetchone()
        conn.close()

        room_details = result[0] if result and result[0] else "No details available"

        c.setFont("Helvetica-Bold", 11)
        c.drawString(40, y_pos, room_name.upper())
        y_pos -= 16
        c.setFont("Helvetica", 9)
        c.drawString(60, y_pos, f"Details: {room_details}")
        y_pos -= 14

        # Draw assigned teachers for internal exam
        if room_name in room_teachers and room_teachers[room_name]:
            teachers_list = room_teachers[room_name]
            teacher_names = []
            for t in teachers_list:
                t_id, t_name, t_dept = t
                if t_name:
                    teacher_names.append(f"{t_name} ({t_id})")
                else:
                    teacher_names.append(t_id)
            c.setFont("Helvetica-Bold", 9)
            c.drawString(60, y_pos, f"Invigilators: {', '.join(teacher_names)}")
            y_pos -= 20
        else:
            y_pos -= 6

        for section_start in range(0, len(seats), 36):
            section_seats = seats[section_start:section_start + 36]

            num_students = len(section_seats)
            num_columns = min(6, (num_students + 5) // 6)

            base_header = []
            for i in range(num_columns):
                base_header.extend(["Bench\nSeat", "USN"])

            table_data = [base_header]

            for row_num in range(6):
                row = []
                for col_num in range(num_columns):
                    seat_idx = col_num * 6 + row_num
                    if seat_idx < len(section_seats):
                        seat, usn = section_seats[seat_idx]
                        row.extend([seat, usn])
                    else:
                        row.extend(["", ""])
                table_data.append(row)

            col_widths = [35, 57] * num_columns
            table = Table(table_data, colWidths=col_widths, rowHeights=18)
            table.setStyle(TableStyle([
                ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
                ('BACKGROUND', (0, 0), (-1, 0), colors.lightgrey),
                ('FONT', (0, 0), (-1, 0), 'Helvetica-Bold', 7),
                ('FONT', (0, 1), (-1, -1), 'Helvetica', 6.5),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ]))
            table.wrapOn(c, width, height)
            table_height = len(table_data) * 18
            table.drawOn(c, 20, y_pos - table_height)
            y_pos -= (table_height + 25)

            if y_pos < 200:
                c.showPage()
                y_pos = height - 50

    c.save()
    return output_path


def export_to_pdf(csv_path, data, room_teachers=None):
    if room_teachers is None:
        room_teachers = {}
    output_path = os.path.join(os.path.dirname(csv_path), f"assigned_{datetime.now().strftime('%H%M%S')}.pdf")
    c = canvas.Canvas(output_path, pagesize=A4)
    width, height = A4

    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT semester, branch, subject_name, subject_code, date, time, year FROM exam_info ORDER BY id DESC")
    all_exam_info = cursor.fetchall()
    conn.close()

    room_data = {}
    for room, seat, reg_id in data:
        if room not in room_data:
            room_data[room] = []
        room_data[room].append((seat, reg_id))

    c.setFont("Helvetica-Bold", 14)
    c.drawCentredString(width / 2, height - 30, "K.S.INSTITUTE OF TECHNOLOGY")

    y_pos = height - 55

    all_semesters = []
    all_branches = []
    all_subject_names = []
    all_subject_codes = []
    unique_date = ""
    unique_time = ""

    for exam_info in all_exam_info:
        semester, branch, subject_name, subject_code, date, time, year = exam_info

        if semester and semester not in all_semesters:
            all_semesters.append(semester)
        if branch and branch not in all_branches:
            all_branches.append(branch)
        if subject_name:
            subjects = [s.strip() for s in subject_name.split(',')]
            all_subject_names.extend([s for s in subjects if s not in all_subject_names])
        if subject_code:
            codes = [sc.strip() for sc in subject_code.split(',')]
            all_subject_codes.extend([sc for sc in codes if sc not in all_subject_codes])

        if not unique_date and date:
            unique_date = date
        if not unique_time and time:
            unique_time = time

    if y_pos < 350:
        c.showPage()
        y_pos = height - 55

    semester_str = ", ".join(all_semesters)
    branch_str = ", ".join(all_branches)
    subject_names_str = ", ".join(all_subject_names)
    subject_codes_str = ", ".join(all_subject_codes)

    header_table_data = [
        ["COURSE & SEM", f"{branch_str}\n{semester_str}"],
        ["SUBJECT WITH CODE", f"{subject_names_str}\n{subject_codes_str}"],
        [f"DATE: {unique_date}", f"TIME: {unique_time}"]
    ]

    header_table = Table(header_table_data, colWidths=[120, 330])
    header_table.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ('BACKGROUND', (0, 0), (-1, 0), colors.lightgrey),
        ('FONT', (0, 0), (-1, 0), 'Helvetica-Bold', 10),
        ('FONT', (0, 1), (-1, -1), 'Helvetica', 9),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ROWHEIGHTS', (0, 0), (-1, 0), 30),
        ('ROWHEIGHTS', (0, 1), (-1, 1), 50),
        ('ROWHEIGHTS', (0, 2), (-1, 2), 25),
    ]))

    header_table.wrapOn(c, width, height)
    header_height = 105
    header_table.drawOn(c, 40, y_pos - header_height)
    y_pos -= (header_height + 25)

    for room_name, seats in room_data.items():
        if y_pos < 200:
            c.showPage()
            y_pos = height - 50

        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute("SELECT room_details FROM rooms WHERE room_number = ?", (room_name,))
        result = cursor.fetchone()
        conn.close()

        room_details = result[0] if result and result[0] else "No details available"

        c.setFont("Helvetica-Bold", 11)
        c.drawString(40, y_pos, room_name.upper())
        y_pos -= 16
        c.setFont("Helvetica", 9)
        c.drawString(60, y_pos, f"Details: {room_details}")
        y_pos -= 20

        for section_start in range(0, len(seats), 36):
            section_seats = seats[section_start:section_start + 36]

            num_students = len(section_seats)
            num_columns = min(6, (num_students + 5) // 6)

            base_header = []
            for i in range(num_columns):
                base_header.extend(["Seat\nNo.", "USN"])

            table_data = [base_header]

            for row_num in range(6):
                row = []
                for col_num in range(num_columns):
                    seat_idx = col_num * 6 + row_num
                    if seat_idx < len(section_seats):
                        seat, usn = section_seats[seat_idx]
                        row.extend([seat, usn])
                    else:
                        row.extend(["", ""])
                table_data.append(row)

            col_widths = [32, 60] * num_columns
            table = Table(table_data, colWidths=col_widths, rowHeights=18)
            table.setStyle(TableStyle([
                ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
                ('BACKGROUND', (0, 0), (-1, 0), colors.lightgrey),
                ('FONT', (0, 0), (-1, 0), 'Helvetica-Bold', 7),
                ('FONT', (0, 1), (-1, -1), 'Helvetica', 6.5),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ]))
            table.wrapOn(c, width, height)
            table_height = len(table_data) * 18
            table.drawOn(c, 20, y_pos - table_height)
            y_pos -= (table_height + 25)

            if y_pos < 200:
                c.showPage()
                y_pos = height - 50

    c.save()
    return output_path


def reset_password(user_id, new_password):
    """Reset user password"""
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()

    c.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
    if not c.fetchone():
        conn.close()
        return False, "User ID not found."

    try:
        c.execute("UPDATE users SET password = ? WHERE user_id = ?", (new_password, user_id))
        conn.commit()
        conn.close()
        return True, "Password reset successful!"
    except Exception as e:
        conn.close()
        return False, f"Password reset failed: {e}"


def reset_seating_only():
    """Reset student seating AND delete all student data - complete cleanup for new batch"""
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    try:
        # Clear student seat assignments (both exam and internal)
        c.execute("UPDATE students SET room_number = NULL, seat_number = NULL")

        # Clear internal seating data
        c.execute("DELETE FROM internal_seating")

        # DELETE all student records - this is the key change
        c.execute("DELETE FROM students")

        # Keep rooms, exam_info, teachers, and non_teaching staff intact

        conn.commit()
        return True, "All student data cleared! You can now upload new branch students."
    except Exception as e:
        conn.rollback()
        return False, f"Error resetting data: {e}"
    finally:
        conn.close()


def reset_all_data():
    """Reset all data - students, teachers, non-teaching, seating, rooms, exam info"""
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    try:
        # Clear all tables
        c.execute("DELETE FROM students")
        c.execute("DELETE FROM teachers")
        c.execute("DELETE FROM non_teaching")
        c.execute("DELETE FROM internal_seating")
        c.execute("DELETE FROM teacher_assignments")
        c.execute("DELETE FROM non_teaching_assignments")
        c.execute("DELETE FROM rooms")
        c.execute("DELETE FROM exam_info")

        conn.commit()
        return True, "All data reset successfully!"
    except Exception as e:
        conn.rollback()
        return False, f"Error resetting all data: {e}"
    finally:
        conn.close()


def get_teacher_assignments_with_details(exam_type):
    """Get teacher assignments with date, time, and room details"""
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()

    c.execute("""
        SELECT DISTINCT 
            ta.teacher_id,
            t.name,
            ta.room_number,
            ei.date,
            ei.time
        FROM teacher_assignments ta
        JOIN teachers t ON ta.teacher_id = t.teacher_id
        LEFT JOIN exam_info ei ON 1=1
        WHERE ta.exam_type = ?
        ORDER BY ta.teacher_id, ta.room_number
    """, (exam_type,))

    results = c.fetchall()
    conn.close()
    return results


def get_all_teacher_duties(teacher_id):
    """Get all duties (exam + internal) for a specific teacher with date and time only"""
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()

    # Get distinct date and time for this teacher's assignments
    c.execute("""
        SELECT DISTINCT 
            ei.date,
            ei.time,
            ta.exam_type
        FROM teacher_assignments ta
        LEFT JOIN exam_info ei ON 1=1
        WHERE ta.teacher_id = ?
        ORDER BY ei.date, ei.time, ta.exam_type
    """, (teacher_id,))

    results = c.fetchall()
    conn.close()
    return results
# ---------------- Screens ----------------
class RegisterScreen(Screen):
    def register_user(self):
        user_id = self.ids.reg_user_id.text.strip()
        password = self.ids.reg_password.text.strip()
        confirm_password = self.ids.reg_confirm_password.text.strip()
        role = self.ids.role_spinner.text

        if not user_id or not password or not confirm_password:
            Popup(title="Error", content=Label(text="All fields are required!"),
                  size_hint=(None, None), size=(300, 200)).open()
            return

        if password != confirm_password:
            Popup(title="Error", content=Label(text="Passwords do not match!"),
                  size_hint=(None, None), size=(300, 200)).open()
            return

        if role == "Select Role":
            Popup(title="Error", content=Label(text="Please select a role!"),
                  size_hint=(None, None), size=(300, 200)).open()
            return

        # Map display role to database role
        role_map = {
            "Student": "student",
            "Teacher": "teacher",
            "Non-Teaching Staff": "non_teaching"
        }
        db_role = role_map.get(role)

        success, message = register_user(user_id, password, db_role)

        if success:
            Popup(title="Success", content=Label(text=message),
                  size_hint=(None, None), size=(300, 200)).open()
            self.clear_fields()
            # Go to login screen
            self.manager.current = "login"
        else:
            Popup(title="Error", content=Label(text=message),
                  size_hint=(None, None), size=(350, 200)).open()

    def clear_fields(self):
        self.ids.reg_user_id.text = ""
        self.ids.reg_password.text = ""
        self.ids.reg_confirm_password.text = ""
        self.ids.role_spinner.text = "Select Role"

    def go_to_login(self):
        self.manager.current = "login"


class ForgotPasswordScreen(Screen):
    def reset_password(self):
        user_id = self.ids.fp_user_id.text.strip()
        new_password = self.ids.fp_new_password.text.strip()
        confirm_password = self.ids.fp_confirm_password.text.strip()

        if not user_id or not new_password or not confirm_password:
            Popup(title="Error", content=Label(text="All fields are required!"),
                  size_hint=(None, None), size=(300, 200)).open()
            return

        if new_password != confirm_password:
            Popup(title="Error", content=Label(text="Passwords do not match!"),
                  size_hint=(None, None), size=(300, 200)).open()
            return

        success, message = reset_password(user_id, new_password)

        if success:
            Popup(title="Success", content=Label(text=message),
                  size_hint=(None, None), size=(300, 200)).open()
            self.clear_fields()
            self.manager.current = "login"
        else:
            Popup(title="Error", content=Label(text=message),
                  size_hint=(None, None), size=(350, 200)).open()

    def clear_fields(self):
        self.ids.fp_user_id.text = ""
        self.ids.fp_new_password.text = ""
        self.ids.fp_confirm_password.text = ""

    def go_to_login(self):
        self.clear_fields()
        self.manager.current = "login"


class StudentHomeScreen(Screen):
    user_id = ""

    def on_enter(self):
        self.ids.welcome_label.text = f"Welcome, {self.user_id}!"

    def view_exam_seating(self):
        conn = sqlite3.connect(DB_NAME)
        c = conn.cursor()
        c.execute("SELECT room_number, seat_number FROM students WHERE reg_id = ?", (self.user_id,))
        result = c.fetchone()

        # Get exam info
        c.execute("SELECT date, time, semester, branch, subject_name FROM exam_info ORDER BY id DESC LIMIT 1")
        exam_info = c.fetchone()
        conn.close()

        if result and result[0]:
            room, seat = result
            date = exam_info[0] if exam_info else "N/A"
            time = exam_info[1] if exam_info else "N/A"

            info_text = f"Student ID: {self.user_id}\n Room Number: {room}\n Seat Number: {seat}\n\nDate: {date}\nTime: {time}"
            Popup(title="Exam Seating Details", content=Label(text=info_text),
                  size_hint=(None, None), size=(400, 300)).open()
        else:
            Popup(title="No Data", content=Label(text="Exam seating not yet assigned."),
                  size_hint=(None, None), size=(350, 200)).open()

    def view_internal_seating(self):
        conn = sqlite3.connect(DB_NAME)
        c = conn.cursor()
        c.execute("SELECT room_number, bench_number, seat_position FROM internal_seating WHERE reg_id = ?",
                  (self.user_id,))
        result = c.fetchone()

        # Get exam info
        c.execute("SELECT date, time FROM exam_info ORDER BY id DESC LIMIT 1")
        exam_info = c.fetchone()
        conn.close()

        if result:
            room, bench, position = result
            date = exam_info[0] if exam_info else "N/A"
            time = exam_info[1] if exam_info else "N/A"

            info_text = f"Student ID: {self.user_id}\n\nRoom Number: {room}\nBench Number: {bench}\nSeat Position: {position}\n\nDate: {date}\nTime: {time}"
            Popup(title="Internal Seating Details", content=Label(text=info_text),
                  size_hint=(None, None), size=(400, 300)).open()
        else:
            Popup(title="No Data", content=Label(text="Internal seating not yet assigned."),
                  size_hint=(None, None), size=(350, 200)).open()

    def logout(self):
        self.manager.current = "login"




class LoginScreen(Screen):
    def validate_login(self, _):
        username = self.ids.username.text.strip()
        password = self.ids.password.text.strip()

        # Check for admin login
        if username == "admin" and password == "admin":
            self.manager.current = "home"
        else:
            # Check for user login
            success, role = authenticate_user(username, password)
            if success:
                if role == "student":
                    student_screen = self.manager.get_screen('student_home')
                    student_screen.user_id = username
                    self.manager.current = "student_home"
                elif role == "teacher":
                    teacher_screen = self.manager.get_screen('teacher_home')
                    teacher_screen.user_id = username
                    self.manager.current = "teacher_home"
                elif role == "non_teaching":
                    non_teaching_screen = self.manager.get_screen('non_teaching_home')
                    non_teaching_screen.user_id = username
                    self.manager.current = "non_teaching_home"
            else:
                Popup(title="Error", content=Label(text="Invalid Login Credentials!"),
                      size_hint=(None, None), size=(300, 200)).open()

    def go_to_register(self):
        self.manager.current = "register"


class HomeScreen(Screen):
    csv_path = None

    def logout(self):
        self.csv_path = None
        layout = BoxLayout(orientation="vertical", padding=10, spacing=10)
        layout.add_widget(Label(text="Are you sure you want to logout?"))
        btn_layout = BoxLayout(size_hint_y=None, height=50, spacing=10)
        btn_yes = Button(text="Yes", on_release=lambda _: self.confirm_logout(popup))
        btn_no = Button(text="No", on_release=lambda _: popup.dismiss())
        btn_layout.add_widget(btn_yes)
        btn_layout.add_widget(btn_no)
        layout.add_widget(btn_layout)
        popup = Popup(title="Confirm Logout", content=layout, size_hint=(None, None), size=(300, 150))
        popup.open()

    def confirm_logout(self, popup):
        popup.dismiss()
        login_screen = self.manager.get_screen('login')
        login_screen.ids.username.text = ""
        login_screen.ids.password.text = ""
        self.manager.current = "login"

    def open_file_chooser_students(self, _):
        self._open_file_chooser("Select Student CSV", self.import_student_csv)

    def open_file_chooser_teachers(self, _):
        self._open_file_chooser("Select Teacher CSV", self.import_teacher_csv)

    def open_file_chooser_non_teaching(self, _):
        self._open_file_chooser("Select Non-Teaching CSV", self.import_non_teaching_csv)

    def _open_file_chooser(self, title, callback):
        chooser = FileChooserListView(
            path=str(Path.home() / "Downloads"),
            filters=["*.csv", "*.CSV"],
            multiselect=False
        )
        layout = BoxLayout(orientation="vertical", spacing=10)
        layout.add_widget(chooser)
        btn_select = Button(text="Select", size_hint_y=None, height=50)
        btn_cancel = Button(text="Cancel", size_hint_y=None, height=50)
        btn_layout = BoxLayout(size_hint_y=None, height=50, spacing=10)
        btn_layout.add_widget(btn_select)
        btn_layout.add_widget(btn_cancel)
        layout.add_widget(btn_layout)
        popup = Popup(title=title, content=layout, size_hint=(0.9, 0.9))
        btn_select.bind(on_release=lambda _: callback(chooser, popup))
        btn_cancel.bind(on_release=popup.dismiss)
        popup.open()

    def import_student_csv(self, chooser, popup):
        if chooser.selection:
            path = chooser.selection[0]
            if not path.lower().endswith('.csv'):
                self.ids.status_label.text = "⚠ Please select a CSV file."
                return
            self.csv_path = path
            try:
                store_csv_in_db(path)
                self.ids.status_label.text = f"✅ Imported student list: {os.path.basename(path)}"
                self.clear_exam_fields()
                popup.dismiss()
            except KeyError as e:
                self.ids.status_label.text = f"❌ Error: {e}"
                popup.dismiss()
            except Exception as e:
                self.ids.status_label.text = f"❌ Error importing CSV: {e}"
        else:
            self.ids.status_label.text = "⚠ No file selected."

    def import_teacher_csv(self, chooser, popup):
        if chooser.selection:
            path = chooser.selection[0]
            if not path.lower().endswith('.csv'):
                self.ids.status_label.text = "⚠ Please select a CSV file."
                return
            try:
                count = store_teacher_csv_in_db(path)
                self.ids.status_label.text = f"✅ Imported {count} teachers from: {os.path.basename(path)}"
                popup.dismiss()
            except KeyError as e:
                self.ids.status_label.text = f"❌ Error: {e}"
                popup.dismiss()
            except Exception as e:
                self.ids.status_label.text = f"❌ Error importing Teacher CSV: {e}"
        else:
            self.ids.status_label.text = "⚠ No file selected."

    def import_non_teaching_csv(self, chooser, popup):
        if chooser.selection:
            path = chooser.selection[0]
            if not path.lower().endswith('.csv'):
                self.ids.status_label.text = "⚠ Please select a CSV file."
                return
            try:
                count = store_non_teaching_csv_in_db(path)
                self.ids.status_label.text = f"✅ Imported {count} non-teaching staff from: {os.path.basename(path)}"
                popup.dismiss()
            except KeyError as e:
                self.ids.status_label.text = f"❌ Error: {e}"
                popup.dismiss()
            except Exception as e:
                self.ids.status_label.text = f"❌ Error importing Non-Teaching CSV: {e}"
        else:
            self.ids.status_label.text = "⚠ No file selected."

    def clear_exam_fields(self):
        self.ids.sem_input.text = ""
        self.ids.branch_input.text = ""
        self.ids.subject_input.text = ""
        self.ids.subject_code_input.text = ""
        self.ids.date_input.text = ""
        self.ids.time_input.text = ""
        self.ids.year_input.text = ""

     def add_exam_details(self):
        info = {
            "semester": self.ids.sem_input.text.strip(),
            "branch": self.ids.branch_input.text.strip(),
            "subject_name": self.ids.subject_input.text.strip(),
            "subject_code": self.ids.subject_code_input.text.strip(),
            "date": self.ids.date_input.text.strip(),
            "time": self.ids.time_input.text.strip(),
            "year": self.ids.year_input.text.strip()
        }
        if not all(info.values()):
            self.ids.status_label.text = "⚠ Fill all fields!"
            return
        try:
            save_exam_info_db(info)
            self.clear_exam_fields()
            self.ids.status_label.text = "✅ Exam details saved and cleared."
        except Exception as e:
            self.ids.status_label.text = f"❌ Error saving exam info: {e}"

    def add_room(self):
        room = self.ids.room_input.text.strip()
        benches = self.ids.bench_input.text.strip()
        room_details = self.ids.room_details_input.text.strip()
        if not room or not benches:
            self.ids.status_label.text = "⚠ Fill both room and benches!"
            return
        try:
            add_room_db(room, int(benches), room_details)
            self.ids.room_input.text = ""
            self.ids.bench_input.text = ""
            self.ids.room_details_input.text = ""
            self.ids.status_label.text = f"✅ Room {room} added!"
        except Exception as e:
            self.ids.status_label.text = f"❌ Error: {e}"

    def assign_seats(self):
        if not self.csv_path:
            self.ids.status_label.text = "⚠ Import a student CSV first!"
            return
        try:
            data, room_teachers, room_non_teaching = assign_seats_db()
            # Store room_teachers and room_non_teaching for view button
            self.exam_room_teachers = room_teachers
            self.exam_room_non_teaching = room_non_teaching
            pdf = export_to_pdf(self.csv_path, data, room_teachers)
            self.ids.status_label.text = f"✅ Seats Assigned.\nSaved as: {pdf}"
            df = pd.DataFrame([(s, r) for _, s, r in data], columns=["SEAT NUMBER", "USN"])
            self.display_csv(df)
        except Exception as e:
            self.ids.status_label.text = f"❌ Error: {e}"

    def assign_internal_seats(self):
        if not self.csv_path:
            self.ids.internal_status_label.text = "⚠ Import a student CSV first!"
            return
        try:
            data, room_teachers, room_non_teaching = assign_internal_seats_db()
            # Store room_teachers and room_non_teaching for view button
            self.internal_room_teachers = room_teachers
            self.internal_room_non_teaching = room_non_teaching
            pdf = export_internal_to_pdf(self.csv_path, data, room_teachers)
            self.ids.internal_status_label.text = f"✅ Internal Seats Assigned.\nSaved as: {pdf}"
            df = pd.DataFrame([(r, b, p) for r, b, p, _ in data], columns=["ROOM", "BENCH", "POSITION"])
            self.display_csv(df)
        except Exception as e:
            self.ids.internal_status_label.text = f"❌ Error: {e}"

    def view_teaching_staff(self):
        """View teaching staff assignments for exam seating - includes relievers"""
        if not hasattr(self, 'exam_room_teachers') or not self.exam_room_teachers:
            Popup(title="No Data", content=Label(text="Please generate exam seating first!"),
                  size_hint=(None, None), size=(350, 150)).open()
            return

        # Get exam info for date and time
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute("SELECT date, time FROM exam_info ORDER BY id DESC LIMIT 1")
        exam_info = cursor.fetchone()
        conn.close()

        exam_date = exam_info[0] if exam_info else "N/A"
        exam_time = exam_info[1] if exam_info else "N/A"

        # Create popup content
        layout = BoxLayout(orientation="vertical", padding=10, spacing=5)

        # Header
        header_text = f"Date: {exam_date}  |  Time: {exam_time}  |  Relief Interval: Every 30 minutes"
        layout.add_widget(Label(text=header_text, size_hint_y=None, height=30, bold=True))

        # Scrollable content
        scroll = ScrollView(size_hint=(1, 1))
        grid = GridLayout(cols=4, size_hint_y=None, spacing=5, padding=5)
        grid.bind(minimum_height=grid.setter('height'))

        # Column headers
        grid.add_widget(Label(text="S.No", bold=True, size_hint_y=None, height=30, color=(0.2, 0.4, 0.7, 1)))
        grid.add_widget(Label(text="Teacher ID", bold=True, size_hint_y=None, height=30, color=(0.2, 0.4, 0.7, 1)))
        grid.add_widget(Label(text="Room Number", bold=True, size_hint_y=None, height=30, color=(0.2, 0.4, 0.7, 1)))
        grid.add_widget(Label(text="Signature", bold=True, size_hint_y=None, height=30, color=(0.2, 0.4, 0.7, 1)))

        # Normal teachers data rows
        serial_no = 1
        for room, teachers in sorted(self.exam_room_teachers.items()):
            for teacher in teachers:
                t_id, t_name, t_dept = teacher
                display_name = f"{t_name} ({t_id})" if t_name else t_id

                grid.add_widget(Label(text=str(serial_no), size_hint_y=None, height=25))
                grid.add_widget(Label(text=display_name, size_hint_y=None, height=25))
                grid.add_widget(Label(text=str(room), size_hint_y=None, height=25))
                grid.add_widget(Label(text="___________", size_hint_y=None, height=25))  # Signature line
                serial_no += 1

        # Add separator for relievers
        grid.add_widget(Label(text="", size_hint_y=None, height=10))
        grid.add_widget(
            Label(text="--- RELIEVER TEACHERS ---", bold=True, size_hint_y=None, height=30, color=(0.8, 0.2, 0.2, 1)))
        grid.add_widget(Label(text="", size_hint_y=None, height=10))
        grid.add_widget(Label(text="", size_hint_y=None, height=10))

        # Reliever teachers
        reliever_assignments = get_reliever_assignments("exam")
        for t_id, t_name, assigned_rooms, relief_interval in reliever_assignments:
            display_name = f"{t_name} ({t_id})" if t_name else t_id
            room_list = assigned_rooms.split(",") if assigned_rooms else []
            room_count = len(room_list)
            rooms_display = ", ".join(room_list)

            grid.add_widget(Label(text=str(serial_no), size_hint_y=None, height=40))
            grid.add_widget(Label(text=display_name, size_hint_y=None, height=40))
            grid.add_widget(Label(text=f"{rooms_display}\n({room_count} rooms)", size_hint_y=None, height=40))
            grid.add_widget(Label(text="___________", size_hint_y=None, height=40))
            serial_no += 1

        scroll.add_widget(grid)
        layout.add_widget(scroll)

        # Button layout
        btn_layout = BoxLayout(size_hint_y=None, height=45, spacing=10)
        download_btn = Button(text="Download PDF", bold=True)
        download_btn.bind(on_release=lambda _: self.download_teaching_staff_pdf("exam"))
        btn_layout.add_widget(download_btn)
        close_btn = Button(text="Close", bold=True)
        btn_layout.add_widget(close_btn)
        layout.add_widget(btn_layout)

        popup = Popup(title="Teaching Staff Assignments - Exam Seating",
                      content=layout, size_hint=(0.85, 0.75))
        close_btn.bind(on_release=popup.dismiss)
        popup.open()

    def view_internal_teaching_staff(self):
        """View teaching staff assignments for internal seating - includes relievers"""
        if not hasattr(self, 'internal_room_teachers') or not self.internal_room_teachers:
            Popup(title="No Data", content=Label(text="Please generate internal seating first!"),
                  size_hint=(None, None), size=(350, 150)).open()
            return

        # Get exam info for date and time
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute("SELECT date, time FROM exam_info ORDER BY id DESC LIMIT 1")
        exam_info = cursor.fetchone()
        conn.close()

        exam_date = exam_info[0] if exam_info else "N/A"
        exam_time = exam_info[1] if exam_info else "N/A"

        # Create popup content
        layout = BoxLayout(orientation="vertical", padding=10, spacing=5)

        # Header
        header_text = f"Date: {exam_date}  |  Time: {exam_time}  |  Relief Interval: Every 30 minutes"
        layout.add_widget(Label(text=header_text, size_hint_y=None, height=30, bold=True))

        # Scrollable content
        scroll = ScrollView(size_hint=(1, 1))
        grid = GridLayout(cols=4, size_hint_y=None, spacing=5, padding=5)
        grid.bind(minimum_height=grid.setter('height'))

        # Column headers
        grid.add_widget(Label(text="S.No", bold=True, size_hint_y=None, height=30, color=(0.6, 0.3, 0.2, 1)))
        grid.add_widget(Label(text="Teacher ID", bold=True, size_hint_y=None, height=30, color=(0.6, 0.3, 0.2, 1)))
        grid.add_widget(Label(text="Room Number", bold=True, size_hint_y=None, height=30, color=(0.6, 0.3, 0.2, 1)))
        grid.add_widget(Label(text="Signature", bold=True, size_hint_y=None, height=30, color=(0.6, 0.3, 0.2, 1)))

        # Normal teachers data rows
        serial_no = 1
        for room, teachers in sorted(self.internal_room_teachers.items()):
            for teacher in teachers:
                t_id, t_name, t_dept = teacher
                display_name = f"{t_name} ({t_id})" if t_name else t_id

                grid.add_widget(Label(text=str(serial_no), size_hint_y=None, height=25))
                grid.add_widget(Label(text=display_name, size_hint_y=None, height=25))
                grid.add_widget(Label(text=str(room), size_hint_y=None, height=25))
                grid.add_widget(Label(text="___________", size_hint_y=None, height=25))
                serial_no += 1

        # Add separator for relievers
        grid.add_widget(Label(text="", size_hint_y=None, height=10))
        grid.add_widget(
            Label(text="--- RELIEVER TEACHERS ---", bold=True, size_hint_y=None, height=30, color=(0.8, 0.2, 0.2, 1)))
        grid.add_widget(Label(text="", size_hint_y=None, height=10))
        grid.add_widget(Label(text="", size_hint_y=None, height=10))

        # Reliever teachers
        reliever_assignments = get_reliever_assignments("internal")
        for t_id, t_name, assigned_rooms, relief_interval in reliever_assignments:
            display_name = f"{t_name} ({t_id})" if t_name else t_id
            room_list = assigned_rooms.split(",") if assigned_rooms else []
            room_count = len(room_list)
            rooms_display = ", ".join(room_list)

            grid.add_widget(Label(text=str(serial_no), size_hint_y=None, height=40))
            grid.add_widget(Label(text=display_name, size_hint_y=None, height=40))
            grid.add_widget(Label(text=f"{rooms_display}\n({room_count} rooms)", size_hint_y=None, height=40))
            grid.add_widget(Label(text="___________", size_hint_y=None, height=40))
            serial_no += 1

        scroll.add_widget(grid)
        layout.add_widget(scroll)

        # Button layout
        btn_layout = BoxLayout(size_hint_y=None, height=45, spacing=10)
        download_btn = Button(text="Download PDF", bold=True)
        download_btn.bind(on_release=lambda _: self.download_teaching_staff_pdf("internal"))
        btn_layout.add_widget(download_btn)
        close_btn = Button(text="Close", bold=True)
        btn_layout.add_widget(close_btn)
        layout.add_widget(btn_layout)

        popup = Popup(title="Teaching Staff Assignments - Internal Seating",
                      content=layout, size_hint=(0.85, 0.75))
        close_btn.bind(on_release=popup.dismiss)
        popup.open()

    def download_teaching_staff_pdf(self, exam_type):
        """Download teaching staff assignments as PDF with S.No and Signature columns"""
        if exam_type == "exam":
            room_teachers = self.exam_room_teachers if hasattr(self, 'exam_room_teachers') else {}
            title = "TEACHING STAFF ASSIGNMENTS - EXAM SEATING"
        else:
            room_teachers = self.internal_room_teachers if hasattr(self, 'internal_room_teachers') else {}
            title = "TEACHING STAFF ASSIGNMENTS - INTERNAL SEATING"

        if not room_teachers:
            Popup(title="Error", content=Label(text="No data to download!"),
                  size_hint=(None, None), size=(300, 150)).open()
            return

        # Get exam info
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute("SELECT date, time FROM exam_info ORDER BY id DESC LIMIT 1")
        exam_info = cursor.fetchone()
        conn.close()

        exam_date = exam_info[0] if exam_info else "N/A"
        exam_time = exam_info[1] if exam_info else "N/A"

        # Create PDF
        output_path = os.path.join(str(Path.home() / "Downloads"),
                                   f"teaching_staff_{exam_type}_{datetime.now().strftime('%H%M%S')}.pdf")
        c = canvas.Canvas(output_path, pagesize=A4)
        width, height = A4

        # Title
        c.setFont("Helvetica-Bold", 14)
        c.drawCentredString(width / 2, height - 40, "K.S.INSTITUTE OF TECHNOLOGY")
        c.setFont("Helvetica-Bold", 12)
        c.drawCentredString(width / 2, height - 60, title)

        # Date and Time
        c.setFont("Helvetica", 10)
        c.drawString(40, height - 90, f"Date: {exam_date}")
        c.drawString(250, height - 90, f"Time: {exam_time}")
        c.drawString(40, height - 110, "Relief Interval: Every 30 minutes")

        # Normal Teachers Table data
        table_data = [["S.No", "Teacher ID", "Room Number", "Signature"]]
        serial_no = 1

        for room, teachers in sorted(room_teachers.items()):
            for teacher in teachers:
                t_id, t_name, t_dept = teacher
                display_name = f"{t_name} ({t_id})" if t_name else t_id
                table_data.append([str(serial_no), display_name, str(room), ""])
                serial_no += 1

        # Create normal teachers table
        table = Table(table_data, colWidths=[40, 180, 100, 120])
        table.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 1, colors.black),
            ('BACKGROUND', (0, 0), (-1, 0), colors.lightgrey),
            ('FONT', (0, 0), (-1, 0), 'Helvetica-Bold', 10),
            ('FONT', (0, 1), (-1, -1), 'Helvetica', 9),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ROWHEIGHTS', (0, 0), (-1, -1), 25),
        ]))

        table.wrapOn(c, width, height)
        table_height = len(table_data) * 25
        y_position = height - 140
        table.drawOn(c, 50, y_position - table_height)

        # Get reliever assignments
        reliever_assignments = get_reliever_assignments(exam_type)

        if reliever_assignments:
            # Add separator
            y_position = y_position - table_height - 30
            c.setFont("Helvetica-Bold", 11)
            c.setFillColorRGB(0.8, 0.2, 0.2)
            c.drawCentredString(width / 2, y_position, "--- RELIEVER TEACHERS ---")
            c.setFillColorRGB(0, 0, 0)

            y_position -= 30

            # Check if new page needed
            if y_position < 150:
                c.showPage()
                y_position = height - 50

            # Reliever table data
            reliever_table_data = [["S.No", "Teacher ID", "Assigned Rooms", "Signature"]]

            for t_id, t_name, assigned_rooms, relief_interval in reliever_assignments:
                display_name = f"{t_name} ({t_id})" if t_name else t_id
                room_list = assigned_rooms.split(",") if assigned_rooms else []
                room_count = len(room_list)
                rooms_display = f"{assigned_rooms}\n({room_count} rooms)"

                reliever_table_data.append([str(serial_no), display_name, rooms_display, ""])
                serial_no += 1

            # Create reliever table
            reliever_table = Table(reliever_table_data, colWidths=[40, 180, 100, 120])
            reliever_table.setStyle(TableStyle([
                ('GRID', (0, 0), (-1, -1), 1, colors.black),
                ('BACKGROUND', (0, 0), (-1, 0), colors.lightgrey),
                ('FONT', (0, 0), (-1, 0), 'Helvetica-Bold', 10),
                ('FONT', (0, 1), (-1, -1), 'Helvetica', 8),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('ROWHEIGHTS', (0, 0), (0, 0), 25),
                ('ROWHEIGHTS', (0, 1), (-1, -1), 35),  # Taller rows for multiple rooms
            ]))

            reliever_table.wrapOn(c, width, height)
            reliever_table_height = 25 + (len(reliever_table_data) - 1) * 35
            reliever_table.drawOn(c, 50, y_position - reliever_table_height)

        c.save()

        Popup(title="Success", content=Label(text=f"PDF saved to:\n{output_path}"),
              size_hint=(None, None), size=(400, 150)).open()


    def view_non_teaching_staff(self):
        """View non-teaching staff assignments for exam seating"""
        if not hasattr(self, 'exam_room_non_teaching') or not self.exam_room_non_teaching:
            Popup(title="No Data", content=Label(text="Please generate exam seating first!"),
                  size_hint=(None, None), size=(350, 150)).open()
            return

        # Get exam info for date and time
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute("SELECT date, time FROM exam_info ORDER BY id DESC LIMIT 1")
        exam_info = cursor.fetchone()
        conn.close()

        exam_date = exam_info[0] if exam_info else "N/A"
        exam_time = exam_info[1] if exam_info else "N/A"

        # Create popup content
        layout = BoxLayout(orientation="vertical", padding=10, spacing=5)

        # Header
        header_text = f"Date: {exam_date}  |  Time: {exam_time}"
        layout.add_widget(Label(text=header_text, size_hint_y=None, height=30, bold=True))

        # Scrollable content
        scroll = ScrollView(size_hint=(1, 1))
        grid = GridLayout(cols=2, size_hint_y=None, spacing=5, padding=5)
        grid.bind(minimum_height=grid.setter('height'))

        # Column headers
        grid.add_widget(Label(text="Room Number", bold=True, size_hint_y=None, height=30, color=(0.7, 0.5, 0.2, 1)))
        grid.add_widget(Label(text="Non-Teaching ID", bold=True, size_hint_y=None, height=30, color=(0.7, 0.5, 0.2, 1)))

        # Data rows
        for room, staff_list in self.exam_room_non_teaching.items():
            for staff in staff_list:
                s_id, s_name, s_dept = staff
                display_name = f"{s_name} ({s_id})" if s_name else s_id
                grid.add_widget(Label(text=str(room), size_hint_y=None, height=25))
                grid.add_widget(Label(text=display_name, size_hint_y=None, height=25))

        scroll.add_widget(grid)
        layout.add_widget(scroll)

        # Button layout
        btn_layout = BoxLayout(size_hint_y=None, height=45, spacing=10)

        # Download button
        download_btn = Button(text="Download PDF", bold=True)
        download_btn.bind(on_release=lambda _: self.download_non_teaching_staff_pdf("exam"))
        btn_layout.add_widget(download_btn)

        # Close button
        close_btn = Button(text="Close", bold=True)
        btn_layout.add_widget(close_btn)

        layout.add_widget(btn_layout)

        popup = Popup(title="Non-Teaching Staff Assignments - Exam Seating",
                      content=layout, size_hint=(0.8, 0.7))
        close_btn.bind(on_release=popup.dismiss)
        popup.open()

    def view_internal_non_teaching_staff(self):
        """View non-teaching staff assignments for internal seating"""
        if not hasattr(self, 'internal_room_non_teaching') or not self.internal_room_non_teaching:
            Popup(title="No Data", content=Label(text="Please generate internal seating first!"),
                  size_hint=(None, None), size=(350, 150)).open()
            return

        # Get exam info for date and time
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute("SELECT date, time FROM exam_info ORDER BY id DESC LIMIT 1")
        exam_info = cursor.fetchone()
        conn.close()

        exam_date = exam_info[0] if exam_info else "N/A"
        exam_time = exam_info[1] if exam_info else "N/A"

        # Create popup content
        layout = BoxLayout(orientation="vertical", padding=10, spacing=5)

        # Header
        header_text = f"Date: {exam_date}  |  Time: {exam_time}"
        layout.add_widget(Label(text=header_text, size_hint_y=None, height=30, bold=True))

        # Scrollable content
        scroll = ScrollView(size_hint=(1, 1))
        grid = GridLayout(cols=2, size_hint_y=None, spacing=5, padding=5)
        grid.bind(minimum_height=grid.setter('height'))

        # Column headers
        grid.add_widget(Label(text="Room Number", bold=True, size_hint_y=None, height=30, color=(0.7, 0.4, 0.3, 1)))
        grid.add_widget(Label(text="Non-Teaching ID", bold=True, size_hint_y=None, height=30, color=(0.7, 0.4, 0.3, 1)))

        # Data rows
        for room, staff_list in self.internal_room_non_teaching.items():
            for staff in staff_list:
                s_id, s_name, s_dept = staff
                display_name = f"{s_name} ({s_id})" if s_name else s_id
                grid.add_widget(Label(text=str(room), size_hint_y=None, height=25))
                grid.add_widget(Label(text=display_name, size_hint_y=None, height=25))

        scroll.add_widget(grid)
        layout.add_widget(scroll)

        # Button layout
        btn_layout = BoxLayout(size_hint_y=None, height=45, spacing=10)

        # Download button
        download_btn = Button(text="Download PDF", bold=True)
        download_btn.bind(on_release=lambda _: self.download_non_teaching_staff_pdf("internal"))
        btn_layout.add_widget(download_btn)

        # Close button
        close_btn = Button(text="Close", bold=True)
        btn_layout.add_widget(close_btn)

        layout.add_widget(btn_layout)

        popup = Popup(title="Non-Teaching Staff Assignments - Internal Seating",
                      content=layout, size_hint=(0.8, 0.7))
        close_btn.bind(on_release=popup.dismiss)
        popup.open()

    def download_non_teaching_staff_pdf(self, exam_type):
        """Download non-teaching staff assignments as PDF"""
        if exam_type == "exam":
            room_non_teaching = self.exam_room_non_teaching if hasattr(self, 'exam_room_non_teaching') else {}
            title = "NON-TEACHING STAFF ASSIGNMENTS - EXAM SEATING"
        else:
            room_non_teaching = self.internal_room_non_teaching if hasattr(self, 'internal_room_non_teaching') else {}
            title = "NON-TEACHING STAFF ASSIGNMENTS - INTERNAL SEATING"

        if not room_non_teaching:
            Popup(title="Error", content=Label(text="No data to download!"),
                  size_hint=(None, None), size=(300, 150)).open()
            return

        # Get exam info
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute("SELECT date, time FROM exam_info ORDER BY id DESC LIMIT 1")
        exam_info = cursor.fetchone()
        conn.close()

        exam_date = exam_info[0] if exam_info else "N/A"
        exam_time = exam_info[1] if exam_info else "N/A"

        # Create PDF
        output_path = os.path.join(str(Path.home() / "Downloads"),
                                   f"non_teaching_staff_{exam_type}_{datetime.now().strftime('%H%M%S')}.pdf")
        c = canvas.Canvas(output_path, pagesize=A4)
        width, height = A4

        # Title
        c.setFont("Helvetica-Bold", 14)
        c.drawCentredString(width / 2, height - 40, "K.S.INSTITUTE OF TECHNOLOGY")
        c.setFont("Helvetica-Bold", 12)
        c.drawCentredString(width / 2, height - 60, title)

        # Date and Time
        c.setFont("Helvetica", 10)
        c.drawString(40, height - 90, f"Date: {exam_date}")
        c.drawString(250, height - 90, f"Time: {exam_time}")

        # Table data
        table_data = [["Room Number", "Non-Teaching ID"]]
        for room, staff_list in room_non_teaching.items():
            for staff in staff_list:
                s_id, s_name, s_dept = staff
                display_name = f"{s_name} ({s_id})" if s_name else s_id
                table_data.append([str(room), display_name])

        # Create table
        table = Table(table_data, colWidths=[150, 300])
        table.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 1, colors.black),
            ('BACKGROUND', (0, 0), (-1, 0), colors.lightgrey),
            ('FONT', (0, 0), (-1, 0), 'Helvetica-Bold', 10),
            ('FONT', (0, 1), (-1, -1), 'Helvetica', 9),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ROWHEIGHTS', (0, 0), (-1, -1), 25),
        ]))

        table.wrapOn(c, width, height)
        table.drawOn(c, 50, height - 120 - len(table_data) * 25)

        c.save()

        Popup(title="Success", content=Label(text=f"PDF saved to:\n{output_path}"),
              size_hint=(None, None), size=(400, 150)).open()

    def display_csv(self, df):
        grid = self.ids.csv_grid
        grid.clear_widgets()
        header = BoxLayout(size_hint_y=None, height=30)
        for col in df.columns:
            header.add_widget(Label(text=col, bold=True))
        grid.add_widget(header)
        for _, row in df.iterrows():
            row_box = BoxLayout(size_hint_y=None, height=25)
            for val in row:
                row_box.add_widget(Label(text=str(val)))
            grid.add_widget(row_box)

    def show_reset_options(self):
        """Show reset options popup"""
        layout = BoxLayout(orientation="vertical", padding=15, spacing=15)

        layout.add_widget(Label(
            text="Choose Reset Option:",
            font_size=18,
            bold=True,
            size_hint_y=None,
            height=40
        ))

        btn_reset_seating = Button(
            text="Reset Student Seating Only",
            size_hint_y=None,
            height=60,
            bold=True,
            font_size=14
        )
        btn_reset_seating.bind(on_release=lambda _: self.confirm_reset_seating(popup))
        layout.add_widget(btn_reset_seating)

        layout.add_widget(Label(
            text="(Clears student seats only - keeps all other data)",
            font_size=12,
            color=(0.5, 0.5, 0.5, 1),
            size_hint_y=None,
            height=20
        ))

        btn_reset_all = Button(
            text="Reset All Data",
            size_hint_y=None,
            height=60,
            bold=True,
            font_size=14
        )
        btn_reset_all.bind(on_release=lambda _: self.confirm_reset_all(popup))
        layout.add_widget(btn_reset_all)

        layout.add_widget(Label(
            text="(Deletes everything: students, teachers, rooms, seating)",
            font_size=12,
            color=(0.8, 0.2, 0.2, 1),
            size_hint_y=None,
            height=20
        ))

        btn_cancel = Button(text="Cancel", size_hint_y=None, height=50, bold=True)
        btn_cancel.bind(on_release=lambda _: popup.dismiss())
        layout.add_widget(btn_cancel)

        popup = Popup(title="Reset Options", content=layout, size_hint=(0.6, 0.5))
        popup.open()

    def confirm_reset_seating(self, options_popup):
        """Confirm reset seating only"""
        options_popup.dismiss()

        layout = BoxLayout(orientation="vertical", padding=15, spacing=15)
        layout.add_widget(Label(
            text="Reset Student Data?\n\nThis will DELETE:\n- ALL student records\n- All seat assignments\n\nThis will KEEP:\n- All teacher data\n- All room data\n- All exam information\n- Non-teaching staff data\n\nYou MUST upload new students after reset.",
            font_size=14,
            text_size=(400, None),
            halign='center'
        ))

        btn_layout = BoxLayout(size_hint_y=None, height=50, spacing=10)
        btn_yes = Button(text="Yes, Delete All Students", bold=True)
        btn_yes.bind(on_release=lambda _: self.execute_reset_seating(confirm_popup))
        btn_no = Button(text="Cancel", bold=True)
        btn_no.bind(on_release=lambda _: confirm_popup.dismiss())
        btn_layout.add_widget(btn_yes)
        btn_layout.add_widget(btn_no)
        layout.add_widget(btn_layout)

        confirm_popup = Popup(title="Confirm Reset Student Data", content=layout, size_hint=(0.65, 0.5))
        confirm_popup.open()

    def confirm_reset_all(self, options_popup):
        """Confirm reset all data"""
        options_popup.dismiss()

        layout = BoxLayout(orientation="vertical", padding=15, spacing=15)
        layout.add_widget(Label(
            text="⚠️ WARNING ⚠️\n\nThis will DELETE ALL DATA including:\n- All students\n- All teachers\n- All non-teaching staff\n- All rooms\n- All exam information\n- All seating arrangements\n\nThis action CANNOT be undone!",
            font_size=14,
            color=(0.9, 0.2, 0.2, 1),
            text_size=(400, None),
            halign='center',
            bold=True
        ))

        btn_layout = BoxLayout(size_hint_y=None, height=50, spacing=10)
        btn_yes = Button(text="Yes, Delete Everything", bold=True)
        btn_yes.bind(on_release=lambda _: self.execute_reset_all(confirm_popup))
        btn_no = Button(text="Cancel", bold=True)
        btn_no.bind(on_release=lambda _: confirm_popup.dismiss())
        btn_layout.add_widget(btn_yes)
        btn_layout.add_widget(btn_no)
        layout.add_widget(btn_layout)

        confirm_popup = Popup(title="⚠️ Confirm Delete All Data", content=layout, size_hint=(0.6, 0.45))
        confirm_popup.open()

    def execute_reset_seating(self, popup):
        """Execute reset seating - now completely deletes all student data"""
        popup.dismiss()
        success, message = reset_seating_only()

        if success:
            # Clear only the displayed seating grid
            self.ids.csv_grid.clear_widgets()
            self.ids.status_label.text = "✅ " + message
            self.ids.internal_status_label.text = "Status: Ready - Upload new branch students"

            # Clear stored seating assignments
            if hasattr(self, 'exam_room_teachers'):
                delattr(self, 'exam_room_teachers')
            if hasattr(self, 'exam_room_non_teaching'):
                delattr(self, 'exam_room_non_teaching')
            if hasattr(self, 'internal_room_teachers'):
                delattr(self, 'internal_room_teachers')
            if hasattr(self, 'internal_room_non_teaching'):
                delattr(self, 'internal_room_non_teaching')

            # Clear csv_path to force new upload
            self.csv_path = None
        else:
            self.ids.status_label.text = "❌ " + message

        Popup(title="Reset Complete" if success else "Error", content=Label(text=message),
              size_hint=(None, None), size=(350, 150)).open()


    def execute_reset_all(self, popup):
        """Execute reset all data"""
        popup.dismiss()
        success, message = reset_all_data()

        if success:
            # Clear all fields and displays
            self.clear_exam_fields()
            self.ids.room_input.text = ""
            self.ids.bench_input.text = ""
            self.ids.room_details_input.text = ""
            self.ids.csv_grid.clear_widgets()
            self.ids.status_label.text = "✅ " + message
            self.ids.internal_status_label.text = "Status: Ready"
            self.csv_path = None

            # Clear stored room assignments
            if hasattr(self, 'exam_room_teachers'):
                delattr(self, 'exam_room_teachers')
            if hasattr(self, 'exam_room_non_teaching'):
                delattr(self, 'exam_room_non_teaching')
            if hasattr(self, 'internal_room_teachers'):
                delattr(self, 'internal_room_teachers')
            if hasattr(self, 'internal_room_non_teaching'):
                delattr(self, 'internal_room_non_teaching')
        else:
            self.ids.status_label.text = "❌ " + message

        Popup(title="Reset Complete" if success else "Error", content=Label(text=message),
              size_hint=(None, None), size=(350, 150)).open()


class StudentHomeScreen(Screen):
    user_id = ""

    def on_enter(self):
        self.load_student_info()

    def load_student_info(self):
        if not self.user_id:
            return

        conn = sqlite3.connect(DB_NAME)
        c = conn.cursor()

        # Get student seating info
        c.execute("SELECT room_number, seat_number FROM students WHERE reg_id = ?", (self.user_id,))
        result = c.fetchone()

        if result and result[0]:
            room, seat = result
            self.ids.student_info_label.text = f"Student ID: {self.user_id}\nRoom: {room}\nSeat: {seat}"
        else:
            self.ids.student_info_label.text = f"Student ID: {self.user_id}\nSeating not assigned yet."

        # Get exam info
        c.execute(
            "SELECT semester, branch, subject_name, subject_code, date, time FROM exam_info ORDER BY id DESC LIMIT 1")
        exam_info = c.fetchone()

        if exam_info:
            semester, branch, subject, code, date, time = exam_info
            self.ids.exam_info_label.text = f"Semester: {semester}\nBranch: {branch}\nSubject: {subject}\nCode: {code}\nDate: {date}\nTime: {time}"
        else:
            self.ids.exam_info_label.text = "No exam information available."

        conn.close()

    def logout(self):
        self.user_id = ""
        login_screen = self.manager.get_screen('login')
        login_screen.ids.username.text = ""
        login_screen.ids.password.text = ""
        self.manager.current = "login"


  class TeacherHomeScreen(Screen):
    user_id = ""

    def on_enter(self):
        self.ids.welcome_label.text = f"Welcome, {self.user_id}!"

    def view_exam_duty(self):
        conn = sqlite3.connect(DB_NAME)
        c = conn.cursor()

        # Check if teacher is a reliever
        c.execute("SELECT status FROM teachers WHERE teacher_id = ? LIMIT 1", (self.user_id,))
        result = c.fetchone()
        is_reliever = result and result[0] and result[0].lower() == "reliever"

        if is_reliever:
            # Get reliever assignments
            c.execute("""
                SELECT assigned_rooms, relief_interval 
                FROM teacher_relief_assignments 
                WHERE teacher_id = ? AND exam_type = 'exam'
            """, (self.user_id,))
            relief_result = c.fetchone()

            # Get exam info
            c.execute("SELECT date, time FROM exam_info ORDER BY id DESC LIMIT 1")
            exam_info = c.fetchone()
            conn.close()

            if relief_result:
                assigned_rooms = relief_result[0]
                relief_interval = relief_result[1] if relief_result[1] else 30
                room_count = len(assigned_rooms.split(","))

                date = exam_info[0] if exam_info else "N/A"
                time = exam_info[1] if exam_info else "N/A"

                info_text = f"Teacher ID: {self.user_id}\n\nRole: RELIEVER TEACHER\n\nAssigned Rooms: {room_count} rooms\n\nRelief Interval: Every {relief_interval} minutes\n\nDate: {date}\n\nTime: {time}"
                Popup(title="Relief Duty Details", content=Label(text=info_text),
                      size_hint=(None, None), size=(450, 350)).open()
            else:
                Popup(title="No Data", content=Label(text="No relief duty assigned yet."),
                      size_hint=(None, None), size=(350, 200)).open()
        else:
            # Normal teacher - show only date and time
            conn.close()
            duties = get_all_teacher_duties(self.user_id)
            exam_duties = [d for d in duties if d[2] == 'exam']  # Changed index to 2

            if not exam_duties:
                Popup(title="No Data", content=Label(text="No exam duties assigned yet."),
                      size_hint=(None, None), size=(350, 200)).open()
                return

            # Create popup with scrollable table
            layout = BoxLayout(orientation="vertical", padding=10, spacing=10)

            # Header
            header_label = Label(
                text=f"Exam Duties for Teacher: {self.user_id}",
                size_hint_y=None,
                height=50,
                bold=True,
                font_size=16
            )
            layout.add_widget(header_label)

            # Scrollable content
            scroll = ScrollView(size_hint=(1, 1))
            grid = GridLayout(cols=2, size_hint_y=None, spacing=10, padding=10)
            grid.bind(minimum_height=grid.setter('height'))

            # Column headers
            grid.add_widget(Label(
                text="Date",
                bold=True,
                size_hint_y=None,
                height=40,
                color=(0.2, 0.4, 0.7, 1),
                font_size=20
            ))
            grid.add_widget(Label(
                text="Time",
                bold=True,
                size_hint_y=None,
                height=40,
                color=(0.2, 0.4, 0.7, 1),
                font_size=20
            ))

            # Data rows - NOW CORRECT: date is index 0, time is index 1
            for date, time, exam_type in exam_duties:
                display_date = date if date else "N/A"
                display_time = time if time else "N/A"

                # Add date in first column
                grid.add_widget(Label(
                    text=display_date,
                    size_hint_y=None,
                    height=35,
                    font_size=20
                ))
                # Add time in second column
                grid.add_widget(Label(
                    text=display_time,
                    size_hint_y=None,
                    height=35,
                    font_size=20
                ))

            scroll.add_widget(grid)
            layout.add_widget(scroll)

            # Total count
            layout.add_widget(Label(
                text=f"Total Exam Duties: {len(exam_duties)}",
                size_hint_y=None,
                height=35,
                bold=True,
                font_size=13
            ))

            close_btn = Button(text="Close", size_hint_y=None, height=50, bold=True, font_size=14)
            layout.add_widget(close_btn)

            popup = Popup(
                title="Exam Duty Schedule",
                content=layout,
                size_hint=(0.7, 0.65)
            )
            close_btn.bind(on_release=popup.dismiss)
            popup.open()

    def view_internal_duty(self):
        conn = sqlite3.connect(DB_NAME)
        c = conn.cursor()
        c.execute("""SELECT room_number FROM teacher_assignments 
                     WHERE teacher_id = ? AND exam_type = 'internal'""", (self.user_id,))
        results = c.fetchall()

        # Get exam info
        c.execute("SELECT date, time FROM exam_info ORDER BY id DESC LIMIT 1")
        exam_info = c.fetchone()
        conn.close()

        if results:
            rooms = ", ".join([r[0] for r in results])
            date = exam_info[0] if exam_info else "N/A"
            time = exam_info[1] if exam_info else "N/A"

            info_text = f"Teacher ID: {self.user_id}\nAssigned Rooms: {rooms}\nDate: {date}\nTime: {time}"
            Popup(title="Internal Duty Details", content=Label(text=info_text),
                  size_hint=(None, None), size=(400, 300)).open()
        else:
            Popup(title="No Data", content=Label(text="No internal duty assigned yet."),
                  size_hint=(None, None), size=(350, 200)).open()

    def logout(self):
        self.manager.current = "login"


class NonTeachingHomeScreen(Screen):
    user_id = ""

    def on_enter(self):
        self.ids.welcome_label.text = f"Welcome, {self.user_id}!"

    def view_exam_duty(self):
        conn = sqlite3.connect(DB_NAME)
        c = conn.cursor()

        # Check if teacher is a reliever
        c.execute("SELECT status FROM teachers WHERE teacher_id = ? LIMIT 1", (self.user_id,))
        result = c.fetchone()
        is_reliever = result and result[0] and result[0].lower() == "reliever"

        if is_reliever:
            # Get reliever assignments
            c.execute("""
                SELECT assigned_rooms, relief_interval 
                FROM teacher_relief_assignments 
                WHERE teacher_id = ? AND exam_type = 'exam'
            """, (self.user_id,))
            relief_result = c.fetchone()

            # Get exam info
            c.execute("SELECT date, time FROM exam_info ORDER BY id DESC LIMIT 1")
            exam_info = c.fetchone()
            conn.close()

            if relief_result:
                assigned_rooms = relief_result[0]
                relief_interval = relief_result[1] if relief_result[1] else 30
                room_count = len(assigned_rooms.split(","))

                date = exam_info[0] if exam_info else "N/A"
                time = exam_info[1] if exam_info else "N/A"

                info_text = f"Teacher ID: {self.user_id}\n\nRole: RELIEVER TEACHER\n\nAssigned Rooms: {room_count} rooms\n\nRelief Interval: Every {relief_interval} minutes\n\nDate: {date}\n\nTime: {time}"
                Popup(title="Relief Duty Details", content=Label(text=info_text),
                      size_hint=(None, None), size=(450, 350)).open()
            else:
                Popup(title="No Data", content=Label(text="No relief duty assigned yet."),
                      size_hint=(None, None), size=(350, 200)).open()
        else:
            # Normal teacher - show only date and time
            duties = get_all_teacher_duties(self.user_id)
            exam_duties = [d for d in duties if d[0] == 'exam']

            conn.close()

            if not exam_duties:
                Popup(title="No Data", content=Label(text="No exam duties assigned yet."),
                      size_hint=(None, None), size=(350, 200)).open()
                return

            # Create popup with scrollable table
            layout = BoxLayout(orientation="vertical", padding=10, spacing=10)

            # Header
            header_label = Label(
                text=f"Exam Duties for Teacher: {self.user_id}",
                size_hint_y=None,
                height=50,
                bold=True,
                font_size=16
            )
            layout.add_widget(header_label)

            # Scrollable content
            scroll = ScrollView(size_hint=(1, 1))
            grid = GridLayout(cols=2, size_hint_y=None, spacing=10, padding=10)
            grid.bind(minimum_height=grid.setter('height'))

            # Column headers
            grid.add_widget(Label(
                text="Date",
                bold=True,
                size_hint_y=None,
                height=40,
                color=(0.2, 0.4, 0.7, 1),
                font_size=14
            ))
            grid.add_widget(Label(
                text="Time",
                bold=True,
                size_hint_y=None,
                height=40,
                color=(0.2, 0.4, 0.7, 1),
                font_size=14
            ))

            # Data rows - FIXED: Correct order of date and time
            for exam_type, date, time in exam_duties:
                display_date = date if date else "N/A"
                display_time = time if time else "N/A"

                # Add date in first column
                grid.add_widget(Label(
                    text=display_date,
                    size_hint_y=None,
                    height=35,
                    font_size=13
                ))
                # Add time in second column
                grid.add_widget(Label(
                    text=display_time,
                    size_hint_y=None,
                    height=35,
                    font_size=13
                ))

            scroll.add_widget(grid)
            layout.add_widget(scroll)

            # Total count
            layout.add_widget(Label(
                text=f"Total Exam Duties: {len(exam_duties)}",
                size_hint_y=None,
                height=35,
                bold=True,
                font_size=13
            ))

            close_btn = Button(text="Close", size_hint_y=None, height=50, bold=True, font_size=14)
            layout.add_widget(close_btn)

            popup = Popup(
                title="Exam Duty Schedule",
                content=layout,
                size_hint=(0.7, 0.65)
            )
            close_btn.bind(on_release=popup.dismiss)
            popup.open()

    def view_internal_duty(self):
        conn = sqlite3.connect(DB_NAME)
        c = conn.cursor()
        c.execute("""SELECT room_number FROM non_teaching_assignments 
                     WHERE non_teaching_id = ? AND exam_type = 'internal'""", (self.user_id,))
        results = c.fetchall()

        # Get exam info
        c.execute("SELECT date, time FROM exam_info ORDER BY id DESC LIMIT 1")
        exam_info = c.fetchone()
        conn.close()

        if results:
            rooms = ", ".join([r[0] for r in results])
            date = exam_info[0] if exam_info else "N/A"
            time = exam_info[1] if exam_info else "N/A"

            info_text = f"Non-Teaching ID: {self.user_id}\n\nAssigned Rooms: {rooms}\n\nDate: {date}\nTime: {time}"
            Popup(title="Internal Duty Details", content=Label(text=info_text),
                  size_hint=(None, None), size=(400, 300)).open()
        else:
            Popup(title="No Data", content=Label(text="No internal duty assigned yet."),
                  size_hint=(None, None), size=(350, 200)).open()

    def logout(self):
        self.manager.current = "login"

    # Update LoginScreen class - add forgot password button in KV and add this method:
    # In your existing LoginScreen, add:

    # Update RegisterScreen class - add this to clear_fields method:

class ExamApp(App):
    def build(self):
        init_db()
        return Builder.load_file("exam_seating.kv")


if __name__ == "__main__":
    ExamApp().run()