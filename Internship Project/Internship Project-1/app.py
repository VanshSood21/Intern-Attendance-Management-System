from flask import Flask, render_template, request, redirect, url_for, flash, make_response, jsonify, session
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from datetime import datetime, date, timedelta, time  # Imported 'time'
import csv
import io
from sqlalchemy import func, extract
import json
import mysql.connector
from mysql.connector import Error

try:
    conn = mysql.connector.connect(
        host="localhost",
        user="root",
        passwd="",
        database="attendance"
    )
    if conn.is_connected():
        db_info = conn.get_server_info()
        print("Connected to MySQL Server version:", db_info)

        cursor = conn.cursor()
        cursor.execute("SHOW DATABASES")
        records = cursor.fetchall()

        for record in records:
            print(record)

        print("Connected to MySQL, databases listed above")
except Error as e:
    print("Error while connecting to MySQL", e)
finally:
    if 'conn' in locals() and conn.is_connected():
        cursor.close()
        conn.close()
        print("MySQL connection is closed")

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your-secret-key-here'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///attendance.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# Admin registration code - Change this in production
ADMIN_REGISTRATION_CODE = "ADMIN2024"


# Database Models
class AdminUser(db.Model):
    __tablename__ = 'admin_users'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)
    full_name = db.Column(db.String(100), nullable=False)
    admin_level = db.Column(db.String(20), nullable=False, default='admin')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_login = db.Column(db.DateTime)
    is_active = db.Column(db.Boolean, default=True)


# =================================================================================
# MODIFIED MODEL: Added 'college' and 'degree' to the Intern model.
# =================================================================================
class Intern(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    department = db.Column(db.String(50), nullable=False)
    college = db.Column(db.String(100), nullable=False)  # <-- ADDED
    degree = db.Column(db.String(100), nullable=False)   # <-- ADDED
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Relationship with attendance records
    attendance_records = db.relationship('Attendance', backref='intern', lazy=True, cascade='all, delete-orphan')
# =================================================================================
# END OF MODIFIED MODEL
# =================================================================================


class Attendance(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    intern_id = db.Column(db.Integer, db.ForeignKey('intern.id'), nullable=False)
    date = db.Column(db.Date, nullable=False, default=date.today)
    check_in_time = db.Column(db.Time)
    check_out_time = db.Column(db.Time)
    status = db.Column(db.String(20), nullable=False)  # 'present', 'absent', 'late', 'leave'
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Unique constraint to prevent duplicate entries for same intern on same date
    __table_args__ = (db.UniqueConstraint('intern_id', 'date', name='unique_intern_date'),)


# Authentication decorator
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'admin_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)

    return decorated_function


# Create tables
with app.app_context():
    db.create_all()


# Helper Functions for Dashboard Data
def get_dashboard_stats():
    """Get basic dashboard statistics"""
    today = date.today()

    # MODIFIED: Only count interns whose internship period is active today
    active_interns_count = Intern.query.filter(
        Intern.start_date <= today,
        Intern.end_date >= today
    ).count()

    # Count present and late interns from today's attendance records
    present_and_late_count = Attendance.query.filter(
        Attendance.date == today,
        Attendance.status.in_(['present', 'late'])
    ).count()

    # Late count is a subset of present
    late_today = Attendance.query.filter_by(date=today, status='late').count()

    # MODIFIED: Absent count is the number of active interns who are not present or late
    absent_today = active_interns_count - present_and_late_count

    return {
        'total_interns': active_interns_count,  # Now correctly shows ACTIVE interns
        'present_today': present_and_late_count,
        'absent_today': absent_today if absent_today > 0 else 0,
        'late_today': late_today
    }


def get_attendance_chart_data():
    """Get attendance data for pie chart"""
    today = date.today()

    # MODIFIED: Count only active interns for today's total
    active_interns_count = Intern.query.filter(
        Intern.start_date <= today,
        Intern.end_date >= today
    ).count()

    present_count = Attendance.query.filter(
        Attendance.date == today,
        Attendance.status.in_(['present', 'late'])
    ).count()

    # MODIFIED: Calculate absent based on the active intern count
    absent_count = active_interns_count - present_count

    return {
        'present': present_count,
        'absent': absent_count if absent_count > 0 else 0,
        'total': active_interns_count  # Use active count for the total
    }


def get_weekly_trend_data():
    """Get weekly attendance trend data for bar chart"""
    today = date.today()
    weekly_data = {
        'labels': [],
        'present': [],
        'absent': []
    }

    # Get last 7 days
    for i in range(6, -1, -1):
        date_check = today - timedelta(days=i)
        day_name = date_check.strftime('%a')

        # MODIFIED: Count active interns FOR THAT SPECIFIC DAY
        total_active_that_day = Intern.query.filter(
            Intern.start_date <= date_check,
            Intern.end_date >= date_check
        ).count()

        # Count present for this date
        present_count = Attendance.query.filter(
            Attendance.date == date_check,
            Attendance.status.in_(['present', 'late'])
        ).count()

        # MODIFIED: Calculate absent based on the number of interns active on that day
        absent_count = total_active_that_day - present_count

        weekly_data['labels'].append(day_name)
        weekly_data['present'].append(present_count)
        weekly_data['absent'].append(absent_count if absent_count > 0 else 0)

    return weekly_data


def get_present_interns_today():
    """Get list of present interns today"""
    today = date.today()

    present_interns = db.session.query(Intern.name).join(Attendance).filter(
        Attendance.date == today,
        Attendance.status.in_(['present', 'late'])
    ).all()

    return [format_intern_name(intern.name) for intern in present_interns]


def get_absent_interns_today():
    """Get list of absent interns today"""
    today = date.today()

    # Get IDs of interns who are marked present or late today
    present_intern_ids = db.session.query(Attendance.intern_id).filter(
        Attendance.date == today,
        Attendance.status.in_(['present', 'late'])
    ).subquery()

    # MODIFIED: Get all interns who are ACTIVE today but are NOT in the present list
    absent_interns = db.session.query(Intern.name).filter(
        Intern.start_date <= today,
        Intern.end_date >= today,
        ~Intern.id.in_(present_intern_ids)
    ).all()

    return [format_intern_name(intern.name) for intern in absent_interns]


def format_intern_name(full_name):
    """Format intern name as 'First L.' for display"""
    parts = full_name.split()
    if len(parts) >= 2:
        return f"{parts[0]} {parts[1][0]}."
    return parts[0] if parts else "Unknown"


def get_attendance_insights():
    """Generate attendance insights"""
    today = date.today()
    week_ago = today - timedelta(days=7)

    # Calculate attendance rate for this week vs last week
    current_week_rate = calculate_weekly_attendance_rate(today - timedelta(days=6), today)
    last_week_rate = calculate_weekly_attendance_rate(week_ago - timedelta(days=6), week_ago)

    improvement = current_week_rate - last_week_rate

    # Find day with highest attendance
    best_day = get_best_attendance_day()

    # Count frequent absentees
    frequent_absentees = count_frequent_absentees()

    insights = []

    if improvement > 0:
        insights.append({
            'icon': '📈',
            'text': f'Attendance rate improved by {improvement:.1f}% this week'
        })
    elif improvement < 0:
        insights.append({
            'icon': '📉',
            'text': f'Attendance rate decreased by {abs(improvement):.1f}% this week'
        })
    else:
        insights.append({
            'icon': '📊',
            'text': 'Attendance rate remained stable this week'
        })

    insights.append({
        'icon': '🎯',
        'text': f'{best_day} shows highest attendance rates'
    })

    if frequent_absentees > 0:
        insights.append({
            'icon': '⚠️',
            'text': f'{frequent_absentees} interns have frequent absences'
        })
    else:
        insights.append({
            'icon': '✅',
            'text': 'No frequent absenteeism patterns detected'
        })

    return insights


def calculate_weekly_attendance_rate(start_date, end_date):
    """Calculate average attendance rate for a date range"""
    total_interns = Intern.query.count()

    if total_interns == 0:
        return 0

    total_present = Attendance.query.filter(
        Attendance.date >= start_date,
        Attendance.date <= end_date,
        Attendance.status.in_(['present', 'late'])
    ).count()

    days_count = (end_date - start_date).days + 1
    possible_attendances = total_interns * days_count

    return (total_present / possible_attendances) * 100 if possible_attendances > 0 else 0


def get_best_attendance_day():
    """Find the day of week with best attendance"""
    one_month_ago = date.today() - timedelta(days=30)

    attendance_by_day = {}
    days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

    for i, day in enumerate(days):
        count = db.session.query(Attendance).filter(
            Attendance.date >= one_month_ago,
            Attendance.status.in_(['present', 'late']),
            extract('dow', Attendance.date) == i  # 0=Sunday, 1=Monday, etc.
        ).count()
        attendance_by_day[day] = count

    return max(attendance_by_day, key=attendance_by_day.get) if attendance_by_day else 'Monday'


def count_frequent_absentees():
    """Count interns with more than 2 absences in the last week"""
    week_ago = date.today() - timedelta(days=7)
    today = date.today()

    all_interns = db.session.query(Intern.id).all()
    frequent_absentees = 0

    for intern in all_interns:
        present_days = db.session.query(Attendance).filter(
            Attendance.intern_id == intern.id,
            Attendance.date >= week_ago,
            Attendance.date <= today,
            Attendance.status.in_(['present', 'late'])
        ).count()

        # Assume 7 days per week
        absent_days = 7 - present_days

        if absent_days > 2:
            frequent_absentees += 1

    return frequent_absentees


# Authentication Routes
@app.route('/login', methods=['GET', 'POST'])
def login():
    # Redirect to dashboard if already logged in
    if 'admin_id' in session:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        user = AdminUser.query.filter_by(username=username, is_active=True).first()

        if user and check_password_hash(user.password_hash, password):
            session['admin_id'] = user.id
            session['admin_username'] = user.username
            session['admin_name'] = user.full_name

            # Update last login
            user.last_login = datetime.utcnow()
            db.session.commit()

            flash('Login successful! Welcome back.', 'success')
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid username or password. Please try again.', 'error')

    return render_template('login.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']
        confirm_password = request.form['confirm_password']
        full_name = request.form['full_name']

        # Validate password match
        if password != confirm_password:
            flash('Passwords do not match. Please try again.', 'error')
            return render_template('register.html')

        # Check if username or email already exists
        existing_user = AdminUser.query.filter(
            (AdminUser.username == username) | (AdminUser.email == email)
        ).first()

        if existing_user:
            flash('Username or email already exists. Please choose different credentials.', 'error')
            return render_template('register.html')

        # Create new admin user
        password_hash = generate_password_hash(password)
        new_admin = AdminUser(
            username=username,
            email=email,
            password_hash=password_hash,
            full_name=full_name,
        )

        try:
            db.session.add(new_admin)
            db.session.commit()
            flash('Admin account created successfully! You can now login.', 'success')
            return redirect(url_for('login'))
        except Exception as e:
            db.session.rollback()
            flash('Error creating account. Please try again.', 'error')

    return render_template('register.html')


# MODIFIED: This function now passes the username to the templates
@app.context_processor
def inject_user():
    return dict(
        current_user=session.get('admin_username', ''),  # Use 'admin_username'
        is_logged_in='admin_id' in session
    )


# Main Application Routes
@app.route('/')
@login_required
def dashboard():
    """Enhanced dashboard with real-time data"""
    # Get statistics for initial page load
    stats = get_dashboard_stats()

    # Recent attendance records
    today = date.today()
    recent_attendance = db.session.query(Attendance, Intern).join(Intern).filter(
        Attendance.date == today
    ).order_by(Attendance.created_at.desc()).limit(5).all()

    return render_template('dashboard.html', stats=stats, recent_attendance=recent_attendance)


@app.route('/api/dashboard-data')
@login_required
def get_dashboard_data():
    """API endpoint to provide real-time dashboard data"""
    try:
        # Get attendance data for charts
        attendance_data = get_attendance_chart_data()
        weekly_data = get_weekly_trend_data()
        present_interns = get_present_interns_today()
        absent_interns = get_absent_interns_today()
        insights = get_attendance_insights()

        return jsonify({
            'success': True,
            'attendance': attendance_data,
            'weekly': weekly_data,
            'present_interns': present_interns,
            'absent_interns': absent_interns,
            'insights': insights
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# =================================================================================
# MODIFIED ROUTE: Updated to handle 'college' and 'degree' fields.
# =================================================================================
@app.route('/add-intern', methods=['GET', 'POST'])
@login_required
def add_intern():
    if request.method == 'POST':
        try:
            # Get form data
            name = request.form['name']
            email = request.form['email']
            phone = request.form['phone']
            department = request.form['department']
            college = request.form['college']  # <-- ADDED
            degree = request.form['degree']   # <-- ADDED
            start_date_str = request.form['start_date']
            duration_str = request.form.get('internship_days')

            # Check if email already exists
            existing_intern = Intern.query.filter_by(email=email).first()
            if existing_intern:
                flash('An intern with this email already exists!', 'error')
                return render_template('add_intern.html')

            # Validate and calculate end_date on the server
            if not start_date_str or not duration_str:
                raise ValueError("Start date and duration are required.")

            start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
            duration = int(duration_str)
            end_date = start_date + timedelta(days=duration)

            new_intern = Intern(
                name=name,
                email=email,
                phone=phone,
                department=department,
                college=college,  # <-- ADDED
                degree=degree,     # <-- ADDED
                start_date=start_date,
                end_date=end_date
            )

            db.session.add(new_intern)
            db.session.commit()
            flash('Intern added successfully!', 'success')
            return redirect(url_for('view_interns'))

        except (ValueError, TypeError) as e:
            flash(f"Invalid input: {e}. Please check your entries.", 'error')
            return redirect(url_for('add_intern'))
        except Exception as e:
            db.session.rollback()
            flash(f'An unexpected error occurred: {str(e)}', 'error')
            return redirect(url_for('add_intern'))

    return render_template('add_intern.html')
# =================================================================================
# END OF MODIFIED ROUTE
# =================================================================================


@app.route('/view-interns')
@login_required
def view_interns():
    interns = Intern.query.order_by(Intern.name).all()
    today = date.today()
    return render_template('view_interns.html', interns=interns, today=today)


@app.route('/delete-intern/<int:intern_id>')
@login_required
def delete_intern_by_url(intern_id):
    """Delete intern via URL parameter (original method)"""
    intern = Intern.query.get_or_404(intern_id)
    try:
        db.session.delete(intern)
        db.session.commit()
        flash('Intern deleted successfully!', 'success')
    except Exception as e:
        db.session.rollback()
        flash('Error deleting intern.', 'error')
    return redirect(url_for('view_interns'))


@app.route('/delete-intern', methods=['POST'])
@login_required
def delete_intern():
    """Delete a single intern by email via JSON API"""
    try:
        data = request.get_json()

        if not data or 'email' not in data:
            return jsonify({'error': True, 'message': 'Email is required'}), 400

        intern_email = data['email']

        # Find the intern by email
        intern = Intern.query.filter_by(email=intern_email).first()

        if not intern:
            return jsonify({'error': True, 'message': 'Intern not found'}), 404

        # Delete the intern
        db.session.delete(intern)
        db.session.commit()

        return jsonify({
            'success': True,
            'message': f'Intern {intern.name} deleted successfully'
        }), 200

    except Exception as e:
        db.session.rollback()
        print(f"Error deleting intern: {str(e)}")
        return jsonify({
            'error': True,
            'message': 'An error occurred while deleting the intern'
        }), 500


@app.route('/delete-interns-bulk', methods=['POST'])
@login_required
def delete_interns_bulk():
    """Delete multiple interns by their emails"""
    try:
        data = request.get_json()

        if not data or 'emails' not in data:
            return jsonify({'error': True, 'message': 'Emails list is required'}), 400

        emails = data['emails']

        if not emails or len(emails) == 0:
            return jsonify({'error': True, 'message': 'At least one email is required'}), 400

        # Find all interns with the given emails
        interns = Intern.query.filter(Intern.email.in_(emails)).all()

        if len(interns) == 0:
            return jsonify({'error': True, 'message': 'No interns found with provided emails'}), 404

        deleted_count = len(interns)
        deleted_names = [intern.name for intern in interns]

        # Delete all found interns
        for intern in interns:
            db.session.delete(intern)

        db.session.commit()

        return jsonify({
            'success': True,
            'message': f'Successfully deleted {deleted_count} intern(s)',
            'deleted_names': deleted_names,
            'deleted_count': deleted_count
        }), 200

    except Exception as e:
        db.session.rollback()
        print(f"Error deleting interns: {str(e)}")
        return jsonify({
            'error': True,
            'message': 'An error occurred while deleting the interns'
        }), 500


@app.route('/delete-intern-by-id', methods=['POST'])
@login_required
def delete_intern_by_id():
    """Delete a single intern by ID via JSON API"""
    try:
        data = request.get_json()

        if not data or 'id' not in data:
            return jsonify({'error': True, 'message': 'Intern ID is required'}), 400

        intern_id = data['id']

        # Find the intern by ID
        intern = Intern.query.get(intern_id)

        if not intern:
            return jsonify({'error': True, 'message': 'Intern not found'}), 404

        # Delete the intern
        db.session.delete(intern)
        db.session.commit()

        return jsonify({
            'success': True,
            'message': f'Intern {intern.name} deleted successfully'
        }), 200

    except Exception as e:
        db.session.rollback()
        print(f"Error deleting intern: {str(e)}")
        return jsonify({
            'error': True,
            'message': 'An error occurred while deleting the intern'
        }), 500


@app.route('/mark-attendance', methods=['GET', 'POST'])
@login_required
def mark_attendance():
    if request.method == 'POST':
        intern_id = request.form['intern_id']
        status = request.form['status']
        notes = request.form.get('notes', '')
        today = date.today()

        existing_attendance = Attendance.query.filter_by(
            intern_id=intern_id,
            date=today
        ).first()

        if existing_attendance:
            flash('Attendance already marked for this intern today!', 'error')
        else:
            check_in_time = None
            if status in ['present', 'late']:
                # === NEW: LOGIC TO HANDLE MANUAL TIME INPUT ===
                manual_hour = request.form.get('check_in_hour')
                manual_minute = request.form.get('check_in_minute')
                manual_ampm = request.form.get('check_in_ampm')

                # Check if all manual time fields are provided
                if manual_hour and manual_minute and manual_ampm:
                    try:
                        hour = int(manual_hour)
                        minute = int(manual_minute)

                        # Convert 12-hour format to 24-hour format for the database
                        if manual_ampm.upper() == 'PM' and hour != 12:
                            hour += 12
                        if manual_ampm.upper() == 'AM' and hour == 12:  # Handle midnight case (12 AM -> 00)
                            hour = 0

                        # Create a time object for the database
                        check_in_time = time(hour, minute)
                        flash_message = f'Attendance marked successfully with manual time: {check_in_time.strftime("%I:%M %p")}'
                    except (ValueError, TypeError):
                        # Fallback if manual time is invalid
                        check_in_time = datetime.now().time()
                        flash_message = 'Invalid manual time format. Defaulting to current time.'
                else:
                    # Fallback to current time if no manual time is entered
                    check_in_time = datetime.now().time()
                    flash_message = 'Attendance marked successfully with current time.'
                # === END OF NEW LOGIC ===

            new_attendance = Attendance(
                intern_id=intern_id,
                date=today,
                check_in_time=check_in_time,
                status=status,
                notes=notes
            )

            try:
                db.session.add(new_attendance)
                db.session.commit()
                flash(flash_message, 'success')
            except Exception as e:
                db.session.rollback()
                flash(f'Error marking attendance: {e}', 'error')

        return redirect(url_for('mark_attendance'))

    # GET request logic remains the same
    interns = Intern.query.order_by(Intern.name).all()
    today = date.today()

    today_attendance = {
        record.intern_id: record
        for record in Attendance.query.filter_by(date=today).all()
    }

    return render_template('mark_attendance.html', interns=interns, today_attendance=today_attendance, today=today)


@app.route('/check-out/<int:intern_id>')
@login_required
def check_out(intern_id):
    today = date.today()
    attendance = Attendance.query.filter_by(intern_id=intern_id, date=today).first()

    if attendance and not attendance.check_out_time:
        attendance.check_out_time = datetime.now().time()
        try:
            db.session.commit()
            flash('Check-out time recorded!', 'success')
        except Exception as e:
            db.session.rollback()
            flash('Error recording check-out time.', 'error')
    else:
        flash('Cannot check out - intern not checked in or already checked out.', 'error')

    return redirect(url_for('mark_attendance'))


@app.route('/view-attendance')
@login_required
def view_attendance():
    # Get filter parameters
    intern_id = request.args.get('intern_id', type=int)
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')

    # Build query
    query = db.session.query(Attendance, Intern).join(Intern)

    if intern_id:
        query = query.filter(Attendance.intern_id == intern_id)

    if start_date:
        start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
        query = query.filter(Attendance.date >= start_date)

    if end_date:
        end_date = datetime.strptime(end_date, '%Y-%m-%d').date()
        query = query.filter(Attendance.date <= end_date)

    attendance_records = query.order_by(Attendance.date.desc()).all()
    interns = Intern.query.order_by(Intern.name).all()

    return render_template('view_attendance.html',
                           attendance_records=attendance_records,
                           interns=interns,
                           selected_intern=intern_id,
                           start_date=request.args.get('start_date', ''),
                           end_date=request.args.get('end_date', ''))


# =================================================================================
# MODIFIED ROUTE: Updated to include 'college' and 'degree' in the CSV export.
# =================================================================================
@app.route('/export-csv')
@login_required
def export_csv():
    # Get filter parameters
    intern_id = request.args.get('intern_id', type=int)
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')

    # Build query
    query = db.session.query(Attendance, Intern).join(Intern)

    if intern_id:
        query = query.filter(Attendance.intern_id == intern_id)

    if start_date:
        start_date_obj = datetime.strptime(start_date, '%Y-%m-%d').date()
        query = query.filter(Attendance.date >= start_date_obj)

    if end_date:
        end_date_obj = datetime.strptime(end_date, '%Y-%m-%d').date()
        query = query.filter(Attendance.date <= end_date_obj)

    attendance_records = query.order_by(Attendance.date.asc()).all()

    # Create CSV content
    output = io.StringIO()
    writer = csv.writer(output)

    # MODIFIED: Write updated header with new columns
    writer.writerow(['Date', 'Intern Name', 'Email', 'Department', 'College', 'Degree', 'Status',
                     'Punch-in Time', 'Punch-out Time', 'Notes'])

    # MODIFIED: Write data rows with new columns
    for attendance, intern in attendance_records:
        writer.writerow([
            attendance.date.strftime('%Y-%m-%d'),
            intern.name,
            intern.email,
            intern.department,
            intern.college,  # <-- ADDED
            intern.degree,   # <-- ADDED
            attendance.status.title(),
            attendance.check_in_time.strftime('%H:%M:%S') if attendance.check_in_time else '',
            attendance.check_out_time.strftime('%H:%M:%S') if attendance.check_out_time else '',
            attendance.notes or ''
        ])

    # Create response
    response = make_response(output.getvalue())
    response.headers['Content-Type'] = 'text/csv'
    response.headers[
        'Content-Disposition'] = f'attachment; filename=attendance_report_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv'

    return response
# =================================================================================
# END OF MODIFIED ROUTE
# =================================================================================


# Add these routes to your app.py file

@app.route('/manage-admins')
@login_required
def manage_admins():
    """Display a page to manage all admin users."""
    # Query all admins except the currently logged-in one for safety
    admins = AdminUser.query.order_by(AdminUser.username).all()
    return render_template('manage_admins.html', admins=admins)


@app.route('/delete-admin/<int:admin_id>', methods=['POST'])
@login_required
def delete_admin(admin_id):
    """Handle the deletion of an admin user."""
    # CRITICAL: Prevent an admin from deleting their own account
    if admin_id == session.get('admin_id'):
        flash('You cannot delete your own account.', 'error')
        return redirect(url_for('manage_admins'))

    admin_to_delete = AdminUser.query.get_or_404(admin_id)
    try:
        db.session.delete(admin_to_delete)
        db.session.commit()
        flash(f'Admin "{admin_to_delete.username}" has been deleted successfully.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'An error occurred while deleting the admin: {str(e)}', 'error')

    return redirect(url_for('manage_admins'))



@app.route('/export-csv-page')
@login_required
def export_csv_page():
    interns = Intern.query.order_by(Intern.name).all()
    return render_template('export_csv.html', interns=interns)


@app.route('/logout', endpoint='user_logout')
def logout():
    # Clear the session
    session.clear()
    # Redirect to the login page with a script to clear history
    return '''
        <script>
            window.location = 'login';  // Replace with your actual login route
        </script>
    '''


# Admin management routes
@app.route('/admin-profile')
@login_required
def admin_profile():
    admin = AdminUser.query.get(session['admin_id'])
    return render_template('admin_profile.html', admin=admin)


@app.route('/change-password', methods=['GET', 'POST'])
@login_required
def change_password():
    if request.method == 'POST':
        current_password = request.form['current_password']
        new_password = request.form['new_password']
        confirm_password = request.form['confirm_password']

        admin = AdminUser.query.get(session['admin_id'])

        if not check_password_hash(admin.password_hash, current_password):
            flash('Current password is incorrect.', 'error')
            return render_template('change_password.html')

        if new_password != confirm_password:
            flash('New passwords do not match.', 'error')
            return render_template('change_password.html')

        admin.password_hash = generate_password_hash(new_password)
        try:
            db.session.commit()
            flash('Password changed successfully!', 'success')
            return redirect(url_for('admin_profile'))
        except Exception as e:
            db.session.rollback()
            flash('Error changing password.', 'error')

    return render_template('change_password.html')


if __name__ == '__main__':
    app.run(debug=True)