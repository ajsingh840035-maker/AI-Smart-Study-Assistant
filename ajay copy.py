import streamlit as st
import pandas as pd
import sqlite3
import io
import hashlib

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

# ==========================================
# PAGE CONFIGURATION
# ==========================================
st.set_page_config(page_title="AI Smart Study Assistant", page_icon="📚", layout="wide")
st.markdown("""
<style>
[data-testid="stMetric"] {background:#fff;padding:14px;border-radius:12px;border:1px solid #e5eaf2;}
[data-testid="stSidebar"] {background:#eef3fb;}
h1,h2,h3 {color:#183153;}
.stButton>button,.stDownloadButton>button {border-radius:8px;font-weight:600;}
</style>
""", unsafe_allow_html=True)
DB_NAME = "smart_study.db"

subjects = ["Python", "DBMS", "Computer Networks", "Mathematics", "Operating System"]

# ==========================================
# DATABASE FUNCTIONS
# ==========================================
def connect_db():
    return sqlite3.connect(DB_NAME)

def create_tables():
    conn = connect_db()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            roll_no TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            course TEXT NOT NULL,
            subject TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS quiz_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER,
            subject TEXT NOT NULL,
            marks INTEGER NOT NULL,
            UNIQUE(student_id, subject),
            FOREIGN KEY(student_id) REFERENCES students(id)
        )
    """)
    columns = [r[1] for r in cur.execute("PRAGMA table_info(students)").fetchall()]
    if "password_hash" not in columns:
        cur.execute("ALTER TABLE students ADD COLUMN password_hash TEXT")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS quiz_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            subject TEXT NOT NULL,
            marks INTEGER NOT NULL,
            attempted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(student_id) REFERENCES students(id)
        )
    """)
    conn.commit()
    conn.close()

def hash_password(password):
    return hashlib.sha256(password.encode("utf-8")).hexdigest()

def set_student_password(roll_no, password):
    conn = connect_db()
    cur = conn.cursor()
    cur.execute("UPDATE students SET password_hash=? WHERE roll_no=?",
                (hash_password(password), roll_no))
    ok = cur.rowcount > 0
    conn.commit()
    conn.close()
    return ok

def authenticate_student(roll_no, password):
    student = load_student(roll_no)
    if not student:
        return None
    # password_hash is the sixth column after the database migration.
    if len(student) < 6 or not student[5]:
        return "SET_PASSWORD"
    return student if student[5] == hash_password(password) else None

def save_quiz_attempt(student_id, subject, marks):
    conn = connect_db()
    cur = conn.cursor()
    cur.execute("INSERT INTO quiz_attempts (student_id, subject, marks) VALUES (?, ?, ?)",
                (student_id, subject, marks))
    conn.commit()
    conn.close()

def get_quiz_history(student_id=None):
    conn = connect_db()
    query = """
        SELECT students.roll_no, students.name, quiz_attempts.subject,
               quiz_attempts.marks, quiz_attempts.attempted_at
        FROM quiz_attempts
        INNER JOIN students ON students.id=quiz_attempts.student_id
    """
    if student_id is None:
        df = pd.read_sql_query(query + " ORDER BY quiz_attempts.attempted_at DESC", conn)
    else:
        df = pd.read_sql_query(
            query + " WHERE quiz_attempts.student_id=? ORDER BY quiz_attempts.attempted_at DESC",
            conn, params=(student_id,)
        )
    conn.close()
    return df

def get_leaderboard():
    conn = connect_db()
    df = pd.read_sql_query("""
        SELECT students.roll_no, students.name, students.course,
               COALESCE(SUM(quiz_results.marks),0) AS total_marks,
               COUNT(quiz_results.id) AS quizzes_completed,
               ROUND(COALESCE(SUM(quiz_results.marks),0)*100.0/150,2) AS percentage
        FROM students
        LEFT JOIN quiz_results ON students.id=quiz_results.student_id
        GROUP BY students.id
        ORDER BY total_marks DESC, quizzes_completed DESC, students.name ASC
    """, conn)
    conn.close()
    return df


def save_student(roll_no, name, course, subject):
    conn = connect_db()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO students (roll_no, name, course, subject, password_hash)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(roll_no) DO UPDATE SET
            name=excluded.name, course=excluded.course, subject=excluded.subject,
            password_hash=COALESCE(excluded.password_hash, students.password_hash)
    """, (roll_no, name, course, subject, None))
    conn.commit()
    cur.execute("SELECT id FROM students WHERE roll_no=?", (roll_no,))
    student_id = cur.fetchone()[0]
    conn.close()
    return student_id

def load_student(roll_no):
    conn = connect_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM students WHERE roll_no=?", (roll_no,))
    student = cur.fetchone()
    conn.close()
    return student

def save_quiz_result(student_id, subject, marks):
    save_quiz_attempt(student_id, subject, marks)
    conn = connect_db()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO quiz_results (student_id, subject, marks)
        VALUES (?, ?, ?)
        ON CONFLICT(student_id, subject) DO UPDATE SET marks=excluded.marks
    """, (student_id, subject, marks))
    conn.commit()
    conn.close()

def load_quiz_results(student_id):
    conn = connect_db()
    cur = conn.cursor()
    cur.execute("SELECT subject, marks FROM quiz_results WHERE student_id=?", (student_id,))
    results = dict(cur.fetchall())
    conn.close()
    return results

def get_all_students():
    conn = connect_db()
    df = pd.read_sql_query(
        "SELECT roll_no, name, course, subject FROM students ORDER BY roll_no", conn
    )
    conn.close()
    return df

def get_all_quiz_records():
    conn = connect_db()
    df = pd.read_sql_query("""
        SELECT students.roll_no, students.name, quiz_results.subject, quiz_results.marks
        FROM quiz_results
        INNER JOIN students ON students.id=quiz_results.student_id
        ORDER BY students.roll_no, quiz_results.subject
    """, conn)
    conn.close()
    return df

def update_student(roll_no, name, course, subject):
    conn = connect_db()
    cur = conn.cursor()
    cur.execute("""
        UPDATE students SET name=?, course=?, subject=? WHERE roll_no=?
    """, (name, course, subject, roll_no))
    changed = cur.rowcount
    conn.commit()
    conn.close()
    return changed > 0

def delete_student(roll_no):
    # Delete quiz rows first because the existing database has no ON DELETE CASCADE.
    conn = connect_db()
    cur = conn.cursor()
    cur.execute("SELECT id FROM students WHERE roll_no=?", (roll_no,))
    row = cur.fetchone()
    if row is None:
        conn.close()
        return False
    student_id = row[0]
    cur.execute("DELETE FROM quiz_attempts WHERE student_id=?", (student_id,))
    cur.execute("DELETE FROM quiz_results WHERE student_id=?", (student_id,))
    cur.execute("DELETE FROM students WHERE id=?", (student_id,))
    conn.commit()
    conn.close()
    return True

def excel_download(students_df, quiz_df, history_df=None, leaderboard_df=None):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        students_df.to_excel(writer, sheet_name="Students", index=False)
        quiz_df.to_excel(writer, sheet_name="Latest Quiz Results", index=False)
        (history_df if history_df is not None else pd.DataFrame()).to_excel(
            writer, sheet_name="Quiz Attempt History", index=False
        )
        (leaderboard_df if leaderboard_df is not None else pd.DataFrame()).to_excel(
            writer, sheet_name="Leaderboard", index=False
        )
    output.seek(0)
    return output.getvalue()

create_tables()

# ==========================================
# PDF MARKSHEET
# ==========================================
def create_marksheet_pdf(student, results, subject_list):
    buffer = io.BytesIO()
    pdf = SimpleDocTemplate(buffer, pagesize=A4)
    styles = getSampleStyleSheet()
    elements = [
        Paragraph("STUDENT MARKSHEET", styles["Title"]),
        Spacer(1, 20),
        Paragraph(f"Student Name: {student['name']}", styles["Normal"]),
        Paragraph(f"Roll Number: {student['roll_no']}", styles["Normal"]),
        Paragraph(f"Course: {student['course']}", styles["Normal"]),
        Spacer(1, 20)
    ]
    table_data = [["S.No.", "Subject", "Marks", "Maximum", "Status"]]
    for i, subject in enumerate(subject_list, 1):
        marks = results.get(subject)
        table_data.append([
            str(i), subject, str(marks) if marks is not None else "Pending",
            "30", "Completed" if marks is not None else "Pending"
        ])
    table = Table(table_data, colWidths=[45, 160, 75, 75, 100])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.darkblue),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 1, colors.black),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("PADDING", (0, 0), (-1, -1), 8),
        ("BACKGROUND", (0, 1), (-1, -1), colors.whitesmoke)
    ]))
    elements.append(table)
    total = sum(results.values())
    attempted = len(results)
    percentage = total / 150 * 100
    elements += [
        Spacer(1, 20),
        Paragraph(f"Total Marks: {total} / 150", styles["Heading2"]),
        Paragraph(f"Percentage: {percentage:.2f}%", styles["Heading2"]),
        Paragraph(f"Quiz Completed: {attempted} / 5", styles["Heading2"])
    ]
    if attempted == 5:
        grade = "A" if percentage >= 80 else "B" if percentage >= 60 else "C" if percentage >= 40 else "F"
        result = "PASS" if percentage >= 40 else "FAIL"
        elements += [
            Paragraph(f"Grade: {grade}", styles["Heading2"]),
            Paragraph(f"Final Result: {result}", styles["Heading2"])
        ]
    else:
        elements.append(Paragraph("Final Grade: Pending - Complete all 5 quizzes", styles["Heading2"]))
    elements += [Spacer(1, 30), Paragraph("Generated by AI Smart Study Assistant", styles["Normal"])]
    pdf.build(elements)
    buffer.seek(0)
    return buffer.getvalue()

# ==========================================
# QUIZ QUESTIONS
# ==========================================
quiz_questions = {
    "Python": [
        {"question": "Python किस प्रकार की भाषा है?", "options": ["Machine Language", "High Level", "Assembly", "None"], "answer": "High Level"},
        {"question": "Python में Output के लिए क्या उपयोग होता है?", "options": ["input()", "print()", "output()", "show()"], "answer": "print()"},
        {"question": "Python में List किस Bracket में लिखते हैं?", "options": ["()", "{}", "[]", "<>"], "answer": "[]"}
    ],
    "DBMS": [
        {"question": "DBMS का पूरा नाम क्या है?", "options": ["Database Management System", "Data Basic Management System", "Database Machine System", "None"], "answer": "Database Management System"},
        {"question": "SQL का उपयोग किसलिए होता है?", "options": ["Drawing", "Database", "Gaming", "Video Editing"], "answer": "Database"},
        {"question": "Primary Key का काम क्या है?", "options": ["Duplicate Record", "Unique Record पहचानना", "Delete Database", "None"], "answer": "Unique Record पहचानना"}
    ],
    "Computer Networks": [
        {"question": "LAN का पूरा नाम क्या है?", "options": ["Local Area Network", "Large Area Network", "Long Area Network", "None"], "answer": "Local Area Network"},
        {"question": "Internet किसका उदाहरण है?", "options": ["LAN", "WAN", "PAN", "MAN"], "answer": "WAN"},
        {"question": "HTTP का उपयोग किसमें होता है?", "options": ["Web Communication", "Printing", "Gaming", "None"], "answer": "Web Communication"}
    ],
    "Mathematics": [
        {"question": "10 + 20 का उत्तर क्या है?", "options": ["20", "30", "40", "50"], "answer": "30"},
        {"question": "5 × 5 कितना होता है?", "options": ["10", "15", "20", "25"], "answer": "25"},
        {"question": "100 का 50% कितना है?", "options": ["25", "40", "50", "75"], "answer": "50"}
    ],
    "Operating System": [
        {"question": "OS का पूरा नाम क्या है?", "options": ["Operating System", "Open Software", "Office System", "None"], "answer": "Operating System"},
        {"question": "Windows क्या है?", "options": ["Browser", "Operating System", "Programming Language", "Database"], "answer": "Operating System"},
        {"question": "Linux किस प्रकार का OS है?", "options": ["Open Source", "Paid Only", "None", "Hardware"], "answer": "Open Source"}
    ]
}


# ==========================================
# OFFLINE PRACTICE QUESTION BANK
# No API key or internet credits required.
# Each subject has 3 topics and 3 difficulty levels.
# ==========================================
offline_question_bank = {
    "Python": {
        "Variables & Data Types": {
            "Easy": {"question": "Python में किसी variable में text रखने के लिए कौन-सा data type उपयोग होता है?", "options": ["int", "str", "float", "bool"], "answer": "str", "explanation": "str (string) text जैसे नाम और शब्द रखने के लिए उपयोग होता है।"},
            "Medium": {"question": "x = 10 के बाद type(x) किस प्रकार का परिणाम देगा?", "options": ["str", "float", "int", "bool"], "answer": "int", "explanation": "10 एक पूर्णांक है, इसलिए उसका data type int है।"},
            "Hard": {"question": "किस expression का परिणाम float होगा?", "options": ["10 + 5", "10 // 3", "10 / 2", "10 % 2"], "answer": "10 / 2", "explanation": "Python में / division का परिणाम float होता है, जबकि // floor division करता है।"}
        },
        "List & Tuple": {
            "Easy": {"question": "Python List किस bracket में लिखी जाती है?", "options": ["()", "[]", "{}", "<>"], "answer": "[]", "explanation": "List square brackets [] में बनाई जाती है।"},
            "Medium": {"question": "किस method से List के अंत में एक item जोड़ा जाता है?", "options": ["add()", "append()", "insert_end()", "push()"], "answer": "append()", "explanation": "append() list के अंत में एक item जोड़ता है।"},
            "Hard": {"question": "Tuple के बारे में सही कथन कौन-सा है?", "options": ["Tuple mutable है", "Tuple immutable है", "Tuple में केवल numbers होते हैं", "Tuple में duplicate नहीं हो सकते"], "answer": "Tuple immutable है", "explanation": "Tuple बनने के बाद उसके elements को सीधे बदला नहीं जा सकता।"}
        },
        "Loops & Conditions": {
            "Easy": {"question": "Python में condition जाँचने के लिए कौन-सा keyword है?", "options": ["if", "for", "def", "print"], "answer": "if", "explanation": "if condition के true होने पर संबंधित code चलाता है।"},
            "Medium": {"question": "range(1, 4) से कौन-से numbers मिलेंगे?", "options": ["1, 2, 3", "1, 2, 3, 4", "0, 1, 2, 3", "2, 3, 4"], "answer": "1, 2, 3", "explanation": "range() में अंतिम सीमा शामिल नहीं होती।"},
            "Hard": {"question": "किस loop का उपयोग तब उपयुक्त है जब iterations की संख्या पहले से निश्चित न हो?", "options": ["while", "केवल for", "if", "def"], "answer": "while", "explanation": "while loop condition true रहने तक चलता है।"}
        }
    },
    "DBMS": {
        "Database Basics": {
            "Easy": {"question": "DBMS का पूरा नाम क्या है?", "options": ["Database Management System", "Data Basic Machine Software", "Digital Base Management", "Database Main Server"], "answer": "Database Management System", "explanation": "DBMS database को create, store, update और manage करने वाला software है।"},
            "Medium": {"question": "Database table में एक row को सामान्यतः क्या कहते हैं?", "options": ["Field", "Record", "Column", "Schema"], "answer": "Record", "explanation": "एक row किसी एक record या tuple को दर्शाती है।"},
            "Hard": {"question": "Database schema मुख्यतः क्या बताता है?", "options": ["डेटा का ढाँचा", "केवल password", "केवल backup समय", "केवल user का नाम"], "answer": "डेटा का ढाँचा", "explanation": "Schema tables, columns, relationships और constraints की संरचना बताता है।"}
        },
        "SQL & Queries": {
            "Easy": {"question": "SQL में data देखने के लिए कौन-सा command उपयोग होता है?", "options": ["SELECT", "DELETE", "DROP", "UPDATE"], "answer": "SELECT", "explanation": "SELECT table से data retrieve करता है।"},
            "Medium": {"question": "WHERE clause का उपयोग किसलिए होता है?", "options": ["Rows filter करने के लिए", "Table delete करने के लिए", "Database बंद करने के लिए", "Column rename करने के लिए"], "answer": "Rows filter करने के लिए", "explanation": "WHERE condition के आधार पर चुनी जाने वाली rows सीमित करता है।"},
            "Hard": {"question": "GROUP BY का मुख्य उपयोग क्या है?", "options": ["समान values को groups में बाँटना", "सभी rows delete करना", "Table बनाना", "Password बदलना"], "answer": "समान values को groups में बाँटना", "explanation": "GROUP BY aggregate functions के साथ समान values के समूह बनाता है।"}
        },
        "Keys & Relationships": {
            "Easy": {"question": "Primary Key का मुख्य गुण क्या है?", "options": ["Unique पहचान", "Duplicate value", "केवल खाली value", "केवल text"], "answer": "Unique पहचान", "explanation": "Primary Key प्रत्येक record की अलग पहचान करती है।"},
            "Medium": {"question": "Foreign Key किससे संबंध बनाती है?", "options": ["दूसरी table की key से", "Operating System से", "Monitor से", "Compiler से"], "answer": "दूसरी table की key से", "explanation": "Foreign Key tables के बीच referential relationship बनाती है।"},
            "Hard": {"question": "Composite Key क्या होती है?", "options": ["दो या अधिक columns से बनी key", "केवल एक row", "एक database file", "एक query result"], "answer": "दो या अधिक columns से बनी key", "explanation": "Composite Key कई columns के संयुक्त मान से record को uniquely पहचानती है।"}
        }
    },
    "Computer Networks": {
        "Network Basics": {
            "Easy": {"question": "LAN का पूरा नाम क्या है?", "options": ["Local Area Network", "Large Access Node", "Long Area Number", "Local Analog Network"], "answer": "Local Area Network", "explanation": "LAN सीमित क्षेत्र जैसे office, lab या building में devices जोड़ता है।"},
            "Medium": {"question": "अलग-अलग शहरों या देशों में फैला network सामान्यतः क्या कहलाता है?", "options": ["PAN", "LAN", "WAN", "CAN"], "answer": "WAN", "explanation": "WAN बड़े भौगोलिक क्षेत्र में network को जोड़ता है।"},
            "Hard": {"question": "किस topology में सभी devices एक central device से जुड़ते हैं?", "options": ["Star", "Bus", "Ring", "Mesh"], "answer": "Star", "explanation": "Star topology में devices hub या switch जैसे central device से जुड़ते हैं।"}
        },
        "Protocols & Models": {
            "Easy": {"question": "HTTP का उपयोग मुख्यतः किसलिए होता है?", "options": ["Web communication", "File printing", "Audio recording", "Disk formatting"], "answer": "Web communication", "explanation": "HTTP web client और server के बीच communication protocol है।"},
            "Medium": {"question": "TCP किस प्रकार का protocol है?", "options": ["Connection-oriented", "केवल broadcast", "केवल hardware", "Encryption algorithm"], "answer": "Connection-oriented", "explanation": "TCP connection स्थापित करके reliable, ordered data delivery देता है।"},
            "Hard": {"question": "OSI Model में Routing किस layer का कार्य है?", "options": ["Network Layer", "Physical Layer", "Session Layer", "Presentation Layer"], "answer": "Network Layer", "explanation": "Network Layer logical addressing और routing का कार्य करती है।"}
        },
        "IP Addressing": {
            "Easy": {"question": "IP Address का उपयोग किसलिए होता है?", "options": ["Network पर device की पहचान", "Text formatting", "Sound control", "File compression"], "answer": "Network पर device की पहचान", "explanation": "IP address network में device/interface की logical पहचान देता है।"},
            "Medium": {"question": "IPv4 address कितने bits का होता है?", "options": ["32", "64", "128", "16"], "answer": "32", "explanation": "IPv4 address 32-bit का होता है।"},
            "Hard": {"question": "Subnet mask का मुख्य उपयोग क्या है?", "options": ["Network और host portion पहचानना", "Password encrypt करना", "Browser खोलना", "Data print करना"], "answer": "Network और host portion पहचानना", "explanation": "Subnet mask IP address में network bits और host bits को अलग करता है।"}
        }
    },
    "Mathematics": {
        "Arithmetic": {
            "Easy": {"question": "25 + 15 का मान कितना है?", "options": ["30", "35", "40", "45"], "answer": "40", "explanation": "25 + 15 = 40।"},
            "Medium": {"question": "200 का 15% कितना होगा?", "options": ["15", "20", "30", "45"], "answer": "30", "explanation": "200 × 15 / 100 = 30।"},
            "Hard": {"question": "यदि किसी संख्या का 3/5 भाग 24 है, तो संख्या क्या है?", "options": ["30", "35", "40", "45"], "answer": "40", "explanation": "संख्या = 24 × 5 / 3 = 40।"}
        },
        "Algebra": {
            "Easy": {"question": "यदि x + 5 = 12, तो x कितना है?", "options": ["5", "6", "7", "8"], "answer": "7", "explanation": "x = 12 - 5 = 7।"},
            "Medium": {"question": "(a + b)² का सही विस्तार क्या है?", "options": ["a² + 2ab + b²", "a² + b²", "a² - 2ab + b²", "2a + 2b"], "answer": "a² + 2ab + b²", "explanation": "द्विपद का वर्ग a² + 2ab + b² होता है।"},
            "Hard": {"question": "यदि 2x - 7 = 15, तो x का मान क्या है?", "options": ["9", "10", "11", "12"], "answer": "11", "explanation": "2x = 22, इसलिए x = 11।"}
        },
        "Geometry": {
            "Easy": {"question": "त्रिभुज के तीनों कोणों का योग कितना होता है?", "options": ["90°", "180°", "270°", "360°"], "answer": "180°", "explanation": "किसी भी त्रिभुज के आंतरिक कोणों का योग 180° होता है।"},
            "Medium": {"question": "आयत का क्षेत्रफल कैसे निकालते हैं?", "options": ["लंबाई × चौड़ाई", "2 × (लंबाई + चौड़ाई)", "4 × भुजा", "आधार + ऊँचाई"], "answer": "लंबाई × चौड़ाई", "explanation": "Rectangle का area = length × breadth होता है।"},
            "Hard": {"question": "वृत्त की परिधि का सूत्र कौन-सा है?", "options": ["2πr", "πr²", "r²", "πd²"], "answer": "2πr", "explanation": "वृत्त की परिधि 2πr या πd होती है।"}
        }
    },
    "Operating System": {
        "OS Basics": {
            "Easy": {"question": "Operating System का मुख्य कार्य क्या है?", "options": ["Hardware और software resources manage करना", "केवल typing करना", "केवल internet चलाना", "केवल image बनाना"], "answer": "Hardware और software resources manage करना", "explanation": "OS computer resources और applications के बीच interface तथा management देता है।"},
            "Medium": {"question": "इनमें से कौन-सा Operating System है?", "options": ["Linux", "Python", "MySQL", "HTML"], "answer": "Linux", "explanation": "Linux एक Operating System kernel पर आधारित OS family है।"},
            "Hard": {"question": "Kernel क्या है?", "options": ["OS का core हिस्सा", "एक spreadsheet", "एक web browser", "एक programming loop"], "answer": "OS का core हिस्सा", "explanation": "Kernel process, memory और device management जैसे मुख्य OS कार्य संभालता है।"}
        },
        "Process Management": {
            "Easy": {"question": "Program execution के दौरान उसे क्या कहा जाता है?", "options": ["Process", "Folder", "Compiler", "Protocol"], "answer": "Process", "explanation": "चल रहे program के instance को process कहते हैं।"},
            "Medium": {"question": "CPU scheduling का उद्देश्य क्या है?", "options": ["CPU को processes में बाँटना", "Files को compress करना", "Monitor brightness बदलना", "Database table बनाना"], "answer": "CPU को processes में बाँटना", "explanation": "CPU scheduling तय करता है कि ready processes में से किसे CPU मिलेगा।"},
            "Hard": {"question": "Round Robin scheduling में प्रत्येक process को क्या मिलता है?", "options": ["Fixed time quantum", "Unlimited CPU time", "केवल एक instruction", "अलग hard disk"], "answer": "Fixed time quantum", "explanation": "Round Robin प्रत्येक ready process को निश्चित time quantum के लिए CPU देता है।"}
        },
        "Memory Management": {
            "Easy": {"question": "RAM किस प्रकार की memory है?", "options": ["Volatile", "Permanent", "Optical", "Read-only"], "answer": "Volatile", "explanation": "Power बंद होने पर RAM का data सामान्यतः मिट जाता है।"},
            "Medium": {"question": "Virtual Memory का उपयोग क्यों किया जाता है?", "options": ["RAM से बड़े programs चलाने में मदद", "Monitor साफ करने", "Keyboard speed बढ़ाने", "Printer जोड़ने"], "answer": "RAM से बड़े programs चलाने में मदद", "explanation": "Virtual memory secondary storage का उपयोग करके process को बड़ा logical address space देती है।"},
            "Hard": {"question": "Paging में memory किस आकार की इकाइयों में बाँटी जाती है?", "options": ["Fixed-size pages/frames", "केवल variable files", "केवल folders", "Characters"], "answer": "Fixed-size pages/frames", "explanation": "Paging logical memory को pages और physical memory को समान आकार के frames में बाँटती है।"}
        }
    }
}

# ==========================================
# SESSION STATE
# ==========================================
if "student" not in st.session_state:
    st.session_state.student = None
if "quiz_results" not in st.session_state:
    st.session_state.quiz_results = {}
if "admin_logged_in" not in st.session_state:
    st.session_state.admin_logged_in = False
if "admin_edit_roll" not in st.session_state:
    st.session_state.admin_edit_roll = None

# ==========================================
# SIDEBAR
# ==========================================
st.sidebar.title("📚 Smart Study")
st.sidebar.write("Student Learning System")
page = st.sidebar.radio("Navigation", [
    "Home", "Student Registration", "Student Login", "Dashboard", "My Subjects",
    "Student Profile", "Take Quiz", "Offline Practice Quiz", "Marks & Result", "PDF Marksheet",
    "Performance Analytics", "AI Study Suggestions", "Quiz History",
    "Leaderboard", "Database Records", "Admin Login", "Admin Panel"
])

# ==========================================
# HOME
# ==========================================
if page == "Home":
    st.title("📚 AI-Based Smart Study Assistant")
    st.subheader("Personalized Learning Platform")
    c1, c2, c3 = st.columns(3)
    c1.metric("Total Subjects", 5)
    c2.metric("Learning Mode", "Online")
    c3.metric("Database", "SQLite")

# ==========================================
# STUDENT REGISTRATION
# ==========================================
elif page == "Student Registration":
    st.title("📝 Student Registration")
    with st.form("registration"):
        roll_no = st.text_input("Student Roll Number")
        name = st.text_input("Student Name")
        course = st.selectbox("Select Course", ["B.Tech", "BCA", "MCA", "Diploma"])
        subject = st.selectbox("Select Subject", subjects)
        password = st.text_input("Create Password (minimum 6 characters)", type="password")
        confirm_password = st.text_input("Confirm Password", type="password")
        submit = st.form_submit_button("Register")
        if submit:
            if not roll_no.strip() or not name.strip():
                st.warning("Roll Number और Name भरें।")
            elif len(password) < 6:
                st.warning("Password कम से कम 6 characters का होना चाहिए।")
            elif password != confirm_password:
                st.error("दोनों Password एक जैसे नहीं हैं।")
            else:
                student_id = save_student(roll_no.strip(), name.strip(), course, subject)
                set_student_password(roll_no.strip(), password)
                st.session_state.student = {
                    "id": student_id, "roll_no": roll_no.strip(), "name": name.strip(),
                    "course": course, "subject": subject
                }
                st.session_state.quiz_results = load_quiz_results(student_id)
                st.success("Registration Successful! आप Login हो चुके हैं।")
    st.info("पहले से Registered Student Sidebar में Student Login से Login करें।")

# ==========================================
# STUDENT LOGIN
# ==========================================
elif page == "Student Login":
    st.title("🔑 Student Login")
    with st.form("student_login_form"):
        login_roll = st.text_input("Student Roll Number")
        login_password = st.text_input("Password", type="password")
        login_submit = st.form_submit_button("Student Login")
    if login_submit:
        if not login_roll.strip():
            st.warning("Roll Number डालें।")
        else:
            auth = authenticate_student(login_roll.strip(), login_password)
            if auth == "SET_PASSWORD":
                st.warning("यह पुराना Student Account है। नीचे अपना नाम Verify करके Password बनाएँ।")
            elif auth:
                st.session_state.student = {
                    "id": auth[0], "roll_no": auth[1], "name": auth[2],
                    "course": auth[3], "subject": auth[4]
                }
                st.session_state.quiz_results = load_quiz_results(auth[0])
                st.success("Student Login Successful!")
                st.rerun()
            else:
                st.error("Roll Number या Password गलत है।")

    st.divider()
    st.subheader("पुराने Registered Student के लिए First-time Password Setup")
    with st.form("legacy_password_form"):
        old_roll = st.text_input("Registered Roll Number", key="legacy_roll")
        old_name = st.text_input("Registered Student Name", key="legacy_name")
        new_password = st.text_input("New Password (minimum 6 characters)", type="password")
        confirm_new_password = st.text_input("Confirm New Password", type="password")
        setup_submit = st.form_submit_button("Set Student Password")
    if setup_submit:
        old_student = load_student(old_roll.strip()) if old_roll.strip() else None
        if not old_student:
            st.error("Student Record नहीं मिला।")
        elif old_student[2].strip().casefold() != old_name.strip().casefold():
            st.error("Student Name match नहीं हुआ।")
        elif len(new_password) < 6:
            st.warning("Password कम से कम 6 characters का होना चाहिए।")
        elif new_password != confirm_new_password:
            st.error("दोनों Password एक जैसे नहीं हैं।")
        else:
            set_student_password(old_roll.strip(), new_password)
            st.success("Password Set हो गया। अब ऊपर Student Login करें。")

# ==========================================
# DASHBOARD
# ==========================================
elif page == "Dashboard":
    st.title("📊 Student Dashboard")
    if st.session_state.student:
        s = st.session_state.student
        st.subheader(f"Welcome, {s['name']}!")
        c1, c2, c3 = st.columns(3)
        c1.metric("Course", s["course"])
        c2.metric("Total Subjects", 5)
        c3.metric("Quiz Completed", len(st.session_state.quiz_results))
    else:
        st.warning("Please register or load your record first.")

# ==========================================
# MY SUBJECTS
# ==========================================
elif page == "My Subjects":
    st.title("📚 My Subjects")
    for i, subject in enumerate(subjects, 1):
        st.write(f"{i}. {subject}")

# ==========================================
# STUDENT PROFILE
# ==========================================
elif page == "Student Profile":
    st.title("👤 Student Profile")
    if st.session_state.student:
        s = st.session_state.student
        st.write("Roll Number:", s["roll_no"])
        st.write("Name:", s["name"])
        st.write("Course:", s["course"])
        st.write("Subject:", s["subject"])
        if st.button("Student Logout"):
            st.session_state.student = None
            st.session_state.quiz_results = {}
            st.success("Student Logout Successful!")
            st.rerun()
    else:
        st.warning("Please Student Login करें।")

# ==========================================
# TAKE QUIZ
# ==========================================
elif page == "Take Quiz":
    st.title("📝 Online Quiz")
    if not st.session_state.student:
        st.warning("Please register or load your record first.")
    else:
        selected_subject = st.selectbox("Select Subject", subjects)
        questions = quiz_questions[selected_subject]
        st.info("हर सही उत्तर के 10 Marks मिलेंगे।")
        with st.form("quiz_form"):
            answers = []
            for i, q in enumerate(questions):
                st.write(f"**Q{i+1}. {q['question']}**")
                answer = st.radio("Choose Answer", q["options"], index=None, key=f"{selected_subject}_{i}")
                answers.append(answer)
            submit_quiz = st.form_submit_button("Submit Quiz")
            if submit_quiz:
                if None in answers:
                    st.warning("Please answer all questions.")
                else:
                    score = sum(10 for i, q in enumerate(questions) if answers[i] == q["answer"])
                    student_id = st.session_state.student["id"]
                    save_quiz_result(student_id, selected_subject, score)
                    st.session_state.quiz_results = load_quiz_results(student_id)
                    st.success("Quiz Result Saved in Database!")
                    st.metric("Your Marks", f"{score}/30")


# ==========================================
# OFFLINE PRACTICE QUIZ (NO API / NO INTERNET)
# ==========================================
elif page == "Offline Practice Quiz":
    st.title("🧠 Offline Smart Practice Quiz")
    st.caption("यह Local Question Bank पर चलता है। OpenAI API या Internet Credits की जरूरत नहीं है।")

    if not st.session_state.student:
        st.warning("पहले Student Login करें।")
    else:
        practice_subject = st.selectbox("Select Subject", subjects, key="practice_subject")
        topic_options = ["All Topics"] + list(offline_question_bank[practice_subject].keys())
        practice_topic = st.selectbox("Select Topic", topic_options, key="practice_topic")
        practice_level = st.selectbox("Select Difficulty", ["Easy", "Medium", "Hard"], key="practice_level")

        selected_items = []
        topic_names = list(offline_question_bank[practice_subject].keys())
        if practice_topic == "All Topics":
            for topic_name in topic_names:
                q = offline_question_bank[practice_subject][topic_name][practice_level].copy()
                q["topic"] = topic_name
                selected_items.append(q)
        else:
            q = offline_question_bank[practice_subject][practice_topic][practice_level].copy()
            q["topic"] = practice_topic
            selected_items.append(q)

        max_marks = len(selected_items) * 10
        st.info(f"Difficulty: {practice_level} | Questions: {len(selected_items)} | प्रत्येक सही उत्तर के 10 Marks")

        with st.form("offline_practice_quiz_form"):
            practice_answers = []
            for i, q in enumerate(selected_items, 1):
                st.markdown(f"**Q{i}. [{q['topic']}] {q['question']}**")
                ans = st.radio("Choose Answer", q["options"], index=None,
                               key=f"offline_{practice_subject}_{practice_topic}_{practice_level}_{i}")
                practice_answers.append(ans)
            practice_submit = st.form_submit_button("Check Practice Answers")

        if practice_submit:
            if None in practice_answers:
                st.warning("कृपया सभी प्रश्नों के उत्तर चुनें।")
            else:
                score = sum(10 for i, q in enumerate(selected_items) if practice_answers[i] == q["answer"])
                st.session_state["offline_practice_result"] = {
                    "subject": practice_subject,
                    "topic": practice_topic,
                    "level": practice_level,
                    "score": score,
                    "max_marks": max_marks,
                    "answers": [
                        {
                            "question": q["question"],
                            "selected": practice_answers[i],
                            "correct": q["answer"],
                            "explanation": q["explanation"],
                            "is_correct": practice_answers[i] == q["answer"]
                        }
                        for i, q in enumerate(selected_items)
                    ]
                }

        result = st.session_state.get("offline_practice_result")
        if result and result["subject"] == practice_subject and result["topic"] == practice_topic and result["level"] == practice_level:
            st.divider()
            st.subheader("📊 Practice Result")
            percentage = result["score"] / result["max_marks"] * 100 if result["max_marks"] else 0
            c1, c2, c3 = st.columns(3)
            c1.metric("Marks", f"{result['score']}/{result['max_marks']}")
            c2.metric("Percentage", f"{percentage:.1f}%")
            c3.metric("Correct Answers", f"{sum(a['is_correct'] for a in result['answers'])}/{len(result['answers'])}")
            for i, answer in enumerate(result["answers"], 1):
                if answer["is_correct"]:
                    st.success(f"Q{i}: सही उत्तर — {answer['correct']}")
                else:
                    st.error(f"Q{i}: आपका उत्तर — {answer['selected']} | सही उत्तर — {answer['correct']}")
                st.info(f"Explanation: {answer['explanation']}")
            if practice_topic == "All Topics":
                st.caption("All Topics Quiz में 3 प्रश्न होते हैं। यह Practice Result अलग है; इससे आपकी Official Marksheet या Leaderboard के marks नहीं बदलते।")

# ==========================================
# MARKS AND RESULT
# ==========================================
elif page == "Marks & Result":
    st.title("🏆 Student Marksheet")
    if not st.session_state.student:
        st.warning("Please register or load your record first.")
    elif not st.session_state.quiz_results:
        st.warning("Please complete a Quiz first.")
    else:
        s = st.session_state.student
        st.subheader(f"Student Name: {s['name']}")
        st.write("Roll Number:", s["roll_no"])
        rows = []
        for subject in subjects:
            marks = st.session_state.quiz_results.get(subject)
            rows.append({
                "Subject": subject,
                "Marks Obtained": marks if marks is not None else "Pending",
                "Maximum Marks": 30,
                "Status": "Completed" if marks is not None else "Not Attempted"
            })
        st.table(rows)
        total = sum(st.session_state.quiz_results.values())
        attempted = len(st.session_state.quiz_results)
        percentage = total / 150 * 100
        c1, c2, c3 = st.columns(3)
        c1.metric("Total Marks", f"{total}/150")
        c2.metric("Percentage", f"{percentage:.2f}%")
        c3.metric("Quiz Completed", f"{attempted}/5")
        if attempted == 5:
            grade = "A" if percentage >= 80 else "B" if percentage >= 60 else "C" if percentage >= 40 else "F"
            st.subheader(f"Grade: {grade}")
            st.success("Result: PASS 🎉") if percentage >= 40 else st.error("Result: FAIL")
        else:
            st.info("सभी 5 Quiz पूरे होने के बाद Final Grade आएगा।")

# ==========================================
# PDF MARKSHEET
# ==========================================
elif page == "PDF Marksheet":
    st.title("📄 PDF Marksheet Download")
    if not st.session_state.student:
        st.warning("Please register or load your student record first.")
    else:
        s = st.session_state.student
        results = load_quiz_results(s["id"])
        st.subheader("Student Information")
        st.write("Student Name:", s["name"])
        st.write("Roll Number:", s["roll_no"])
        st.write("Course:", s["course"])
        rows = []
        for subject in subjects:
            marks = results.get(subject)
            rows.append({"Subject": subject, "Marks": marks if marks is not None else "Pending", "Maximum Marks": 30})
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        total = sum(results.values())
        percentage = total / 150 * 100
        c1, c2, c3 = st.columns(3)
        c1.metric("Total Marks", f"{total}/150")
        c2.metric("Percentage", f"{percentage:.2f}%")
        c3.metric("Completed", f"{len(results)}/5")
        pdf_data = create_marksheet_pdf(s, results, subjects)
        st.download_button("📥 Download PDF Marksheet", data=pdf_data,
                           file_name=f"Marksheet_{s['roll_no']}.pdf",
                           mime="application/pdf", use_container_width=True)

# ==========================================
# PERFORMANCE ANALYTICS
# ==========================================
elif page == "Performance Analytics":
    st.title("📊 Student Performance Analytics")
    if not st.session_state.student:
        st.warning("Please register or load your record first.")
    elif not st.session_state.quiz_results:
        st.warning("Please complete at least one Quiz.")
    else:
        data = []
        for subject in subjects:
            marks = st.session_state.quiz_results.get(subject)
            if marks is not None:
                data.append({"Subject": subject, "Marks": marks, "Percentage": marks / 30 * 100})
        df = pd.DataFrame(data)
        total = df["Marks"].sum()
        attempted = len(df)
        percentage = total / (attempted * 30) * 100
        c1, c2, c3 = st.columns(3)
        c1.metric("Total Marks", total)
        c2.metric("Average Percentage", f"{percentage:.2f}%")
        c3.metric("Subjects Completed", attempted)
        st.subheader("📚 Subject-wise Performance")
        st.bar_chart(df, x="Subject", y="Marks")
        st.subheader("📈 Subject-wise Percentage")
        st.bar_chart(df, x="Subject", y="Percentage")
        st.subheader("📋 Performance Report")
        st.dataframe(df, use_container_width=True, hide_index=True)
        weak = df.loc[df["Marks"].idxmin()]
        st.warning(f"Weakest Subject: {weak['Subject']} ({weak['Marks']}/30)")

# ==========================================
# AI STUDY SUGGESTIONS
# ==========================================
elif page == "AI Study Suggestions":
    st.title("🤖 AI Personalized Study Suggestions")
    if not st.session_state.student:
        st.warning("Please register or load your record first.")
    elif not st.session_state.quiz_results:
        st.warning("Please complete at least one Quiz.")
    else:
        data = []
        for subject in subjects:
            marks = st.session_state.quiz_results.get(subject)
            if marks is not None:
                data.append({"Subject": subject, "Marks": marks, "Percentage": marks / 30 * 100})
        df = pd.DataFrame(data)
        overall = df["Marks"].sum() / (len(df) * 30) * 100
        st.metric("Overall Performance", f"{overall:.2f}%")
        st.subheader("📚 Subject-wise Recommendations")
        for _, row in df.iterrows():
            if row["Percentage"] < 40:
                st.error(f"{row['Subject']}: Weak Performance. रोज 2 घंटे अभ्यास करें।")
            elif row["Percentage"] < 70:
                st.warning(f"{row['Subject']}: Average Performance. रोज 1 घंटा Revision करें।")
            else:
                st.success(f"{row['Subject']}: Excellent Performance. Advanced Questions हल करें।")
        hours = 4 if overall < 40 else 3 if overall < 60 else 2 if overall < 80 else 1
        st.subheader("⏰ Daily Study Target")
        st.metric("Recommended Study Hours", f"{hours} Hours")
        weak_subjects = df.sort_values(by="Percentage")["Subject"].tolist()
        weekly_plan = [
            {"Day": f"Day {i+1}", "Subject": weak_subjects[i % len(weak_subjects)],
             "Study Hours": hours, "Activity": "Learning + Practice + Revision"}
            for i in range(7)
        ]
        st.subheader("📅 Weekly Study Plan")
        st.dataframe(pd.DataFrame(weekly_plan), use_container_width=True, hide_index=True)
        st.info("यह Marks-based recommendation system है। वास्तविक AI Model अभी नहीं जोड़ा गया है।")


# ==========================================
# QUIZ HISTORY
# ==========================================
elif page == "Quiz History":
    st.title("🕘 Quiz Attempt History")
    if not st.session_state.student:
        st.warning("पहले Student Login करें।")
    else:
        history_df = get_quiz_history(st.session_state.student["id"])
        if history_df.empty:
            st.info("अभी कोई Quiz Attempt History उपलब्ध नहीं है।")
        else:
            display_history = history_df[["subject", "marks", "attempted_at"]].rename(
                columns={"subject": "Subject", "marks": "Marks", "attempted_at": "Attempt Date & Time"}
            )
            st.dataframe(display_history, use_container_width=True, hide_index=True)
            st.download_button(
                "Download My Quiz History (CSV)",
                data=history_df.to_csv(index=False).encode("utf-8-sig"),
                file_name=f"Quiz_History_{st.session_state.student['roll_no']}.csv",
                mime="text/csv"
            )

# ==========================================
# LEADERBOARD
# ==========================================
elif page == "Leaderboard":
    st.title("🏅 Student Leaderboard")
    st.caption("Ranking latest saved marks across five subjects. Incomplete subjects count as zero.")
    board = get_leaderboard()
    if board.empty:
        st.info("अभी कोई Student Registered नहीं है।")
    else:
        board.insert(0, "Rank", range(1, len(board) + 1))
        st.dataframe(board.rename(columns={
            "roll_no": "Roll Number", "name": "Student Name", "course": "Course",
            "total_marks": "Total Marks", "quizzes_completed": "Quizzes Completed",
            "percentage": "Percentage"
        }), use_container_width=True, hide_index=True)
        winner = board.iloc[0]
        st.success(f"🏆 Top Student: {winner['name']} — {winner['total_marks']}/150")

# ==========================================
# DATABASE RECORDS
# ==========================================
elif page == "Database Records":
    st.title("🗄️ Student Database Records")
    students_df = get_all_students()
    if students_df.empty:
        st.info("No Student Records Available.")
    else:
        st.subheader("All Registered Students")
        st.dataframe(students_df, use_container_width=True, hide_index=True)
        st.success(f"Total Registered Students: {len(students_df)}")
    if st.session_state.student:
        st.divider()
        st.subheader("Current Student Quiz Records")
        results_df = pd.DataFrame([
            {"Subject": subject, "Marks": marks}
            for subject, marks in st.session_state.quiz_results.items()
        ])
        if not results_df.empty:
            st.dataframe(results_df, use_container_width=True, hide_index=True)
        else:
            st.info("No Quiz Results Available.")

# ==========================================
# ADMIN LOGIN
# ==========================================
elif page == "Admin Login":
    st.title("🔐 Admin Login")
    if st.session_state.admin_logged_in:
        st.success("Admin Already Logged In!")
        st.info("Admin Panel खोलने के लिए Sidebar में Admin Panel चुनें।")
    else:
        with st.form("admin_login_form"):
            username = st.text_input("Admin Username")
            password = st.text_input("Admin Password", type="password")
            login_button = st.form_submit_button("Login")
            if login_button:
                if username == "admin" and password == "Admin@123":
                    st.session_state.admin_logged_in = True
                    st.success("Admin Login Successful!")
                    st.rerun()
                else:
                    st.error("Invalid Username or Password!")

# ==========================================
# ADMIN PANEL + STUDENT MANAGEMENT + EXCEL
# ==========================================
elif page == "Admin Panel":
    st.title("🛡️ Admin Dashboard")
    if not st.session_state.admin_logged_in:
        st.warning("पहले Admin Login करें।")
        st.info("Sidebar में Admin Login पर क्लिक करें।")
    else:
        st.success("Welcome Admin!")
        students_df = get_all_students()
        quiz_df = get_all_quiz_records()

        st.subheader("📊 Overall Statistics")
        c1, c2, c3 = st.columns(3)
        c1.metric("Total Students", len(students_df))
        c2.metric("Total Quiz Records", len(quiz_df))
        average = quiz_df["marks"].mean() if not quiz_df.empty else 0
        c3.metric("Average Marks", f"{average:.2f}/30")

        st.divider()
        st.subheader("👨‍🎓 All Student Records")
        if students_df.empty:
            st.info("No Student Records Found.")
        else:
            st.dataframe(students_df, use_container_width=True, hide_index=True)

        st.divider()
        st.subheader("🔍 Search Student by Roll Number")
        with st.form("admin_search_form"):
            search_roll = st.text_input("Enter Student Roll Number")
            search_button = st.form_submit_button("Search Student")
        if search_button:
            if search_roll.strip():
                found = load_student(search_roll.strip())
                if found:
                    st.success("Student Found!")
                    st.write("Roll Number:", found[1])
                    st.write("Name:", found[2])
                    st.write("Course:", found[3])
                    st.write("Subject:", found[4])
                    student_results = load_quiz_results(found[0])
                    st.subheader("📚 Student Quiz Performance")
                    if student_results:
                        report = pd.DataFrame([{"Subject": k, "Marks": v} for k, v in student_results.items()])
                        st.dataframe(report, use_container_width=True, hide_index=True)
                        st.metric("Total Marks Obtained", f"{sum(student_results.values())}/150")
                    else:
                        st.info("इस Student ने अभी Quiz नहीं दिया है।")
                else:
                    st.error("Student Not Found!")
            else:
                st.warning("Please Enter Roll Number.")

        st.divider()
        st.subheader("✏️ Edit Student Record")
        edit_roll = st.text_input("जिस Student को Edit करना है उसका Roll Number", key="edit_roll")
        if st.button("Load Student for Editing"):
            if edit_roll.strip():
                found = load_student(edit_roll.strip())
                if found:
                    st.session_state.admin_edit_roll = found[1]
                    st.session_state.admin_edit_name = found[2]
                    st.session_state.admin_edit_course = found[3]
                    st.session_state.admin_edit_subject = found[4]
                    st.rerun()
                else:
                    st.error("Student Not Found!")
            else:
                st.warning("Roll Number डालें।")

        if st.session_state.admin_edit_roll:
            st.info(f"Editing Roll Number: {st.session_state.admin_edit_roll}")
            with st.form("edit_student_form"):
                new_name = st.text_input("Student Name", value=st.session_state.get("admin_edit_name", ""))
                course_options = ["B.Tech", "BCA", "MCA", "Diploma"]
                old_course = st.session_state.get("admin_edit_course", "B.Tech")
                course_index = course_options.index(old_course) if old_course in course_options else 0
                new_course = st.selectbox("Course", course_options, index=course_index)
                old_subject = st.session_state.get("admin_edit_subject", subjects[0])
                subject_index = subjects.index(old_subject) if old_subject in subjects else 0
                new_subject = st.selectbox("Subject", subjects, index=subject_index)
                save_edit = st.form_submit_button("Save Student Changes")
                if save_edit:
                    if new_name.strip():
                        ok = update_student(st.session_state.admin_edit_roll, new_name.strip(), new_course, new_subject)
                        if ok:
                            st.success("Student Record Successfully Updated!")
                            st.session_state.admin_edit_roll = None
                            st.rerun()
                        else:
                            st.error("Record Update नहीं हुआ।")
                    else:
                        st.warning("Student Name खाली नहीं हो सकता।")
            if st.button("Cancel Editing"):
                st.session_state.admin_edit_roll = None
                st.rerun()

        st.divider()
        st.subheader("🗑️ Delete Student Record")
        delete_roll = st.text_input("Delete करने के लिए Student Roll Number", key="delete_roll")
        confirm_delete = st.checkbox("मैं पुष्टि करता/करती हूँ कि इस Student और उसके Quiz Records को Delete करना है।")
        if st.button("Delete Student Permanently", type="primary"):
            if not delete_roll.strip():
                st.warning("पहले Roll Number डालें।")
            elif not confirm_delete:
                st.warning("Delete करने से पहले Confirmation Checkbox चुनें।")
            elif delete_student(delete_roll.strip()):
                if st.session_state.student and st.session_state.student["roll_no"] == delete_roll.strip():
                    st.session_state.student = None
                    st.session_state.quiz_results = {}
                st.success("Student और उससे जुड़े Quiz Records Delete हो गए।")
                st.rerun()
            else:
                st.error("इस Roll Number का Student नहीं मिला।")

        st.divider()
        st.subheader("📥 Excel Reports Download")
        students_df = get_all_students()
        quiz_df = get_all_quiz_records()
        history_df = get_quiz_history()
        leaderboard_df = get_leaderboard()
        excel_data = excel_download(students_df, quiz_df, history_df, leaderboard_df)
        st.download_button(
            "Download Students + Quiz Reports (Excel)",
            data=excel_data,
            file_name="Smart_Study_Assistant_Reports.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True
        )
        st.caption("Excel में Students, Latest Quiz Results, Quiz Attempt History और Leaderboard की चार Sheets होंगी।")

        st.divider()
        st.subheader("📝 All Quiz Records")
        if quiz_df.empty:
            st.info("No Quiz Records Available.")
        else:
            st.dataframe(quiz_df, use_container_width=True, hide_index=True)
            st.subheader("📈 Quiz Performance Chart")
            st.bar_chart(quiz_df, x="subject", y="marks")


        st.divider()
        st.subheader("🕘 Complete Quiz Attempt History")
        all_history = get_quiz_history()
        if all_history.empty:
            st.info("अभी कोई Attempt History उपलब्ध नहीं है।")
        else:
            st.dataframe(all_history, use_container_width=True, hide_index=True)

        st.divider()
        st.subheader("🏅 Current Leaderboard")
        admin_board = get_leaderboard()
        if not admin_board.empty:
            st.dataframe(admin_board, use_container_width=True, hide_index=True)

        st.divider()
        if st.button("🚪 Admin Logout"):
            st.session_state.admin_logged_in = False
            st.session_state.admin_edit_roll = None
            st.success("Admin Logout Successful!")
            st.rerun()
