from flask import Flask, render_template, request, redirect, url_for, session, flash
from pymongo import MongoClient
from bson.objectid import ObjectId
from functools import wraps
import os

app = Flask(__name__)
app.secret_key = "your_secret_key_here"

# MongoDB Setup
client = MongoClient("mongodb://localhost:27017/")
db = client["roombookingdb"]
bookings = db["bookings"]
users = db["users"]
rooms = db["rooms"]

# Initialize admin user if it doesn't exist
def init_admin():
    existing_admin = users.find_one({"username": "admin", "role": "admin"})
    if not existing_admin:
        users.insert_one({
            "username": "admin",
            "password": "1234",
            "role": "admin"
        })

# Initialize default rooms - clear old rooms and recreate
def init_rooms():
    # Clear all existing rooms to update with new names
    rooms.delete_many({})
    
    default_rooms = [
        {"room_number": "101", "room_name": "Room No 1", "cost_per_hour": 1000, "capacity": 10},
        {"room_number": "102", "room_name": "Room No 2", "cost_per_hour": 1000, "capacity": 8},
        {"room_number": "103", "room_name": "Room No 3", "cost_per_hour": 1000, "capacity": 6},
        {"room_number": "104", "room_name": "Room No 4", "cost_per_hour": 1500, "capacity": 15},
        {"room_number": "105", "room_name": "Room No 5", "cost_per_hour": 1200, "capacity": 20},
    ]
    rooms.insert_many(default_rooms)

init_admin()
init_rooms()

# Login required decorator
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please login first', 'danger')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

# Admin required decorator
def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please login first', 'danger')
            return redirect(url_for('login'))
        user = users.find_one({"_id": ObjectId(session['user_id'])})
        if not user or user.get('role') != 'admin':
            flash('You do not have permission to access this page', 'danger')
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated_function

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')

        user = users.find_one({"username": username, "password": password})
        if user:
            session['user_id'] = str(user['_id'])
            session['username'] = user['username']
            session['role'] = user['role']
            flash(f'Welcome, {username}!', 'success')
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid username or password', 'danger')

    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')

        # Validation
        if not username or not password or not confirm_password:
            flash('All fields are required', 'danger')
            return redirect(url_for('register'))

        if password != confirm_password:
            flash('Passwords do not match', 'danger')
            return redirect(url_for('register'))

        # Check if user already exists
        existing_user = users.find_one({"username": username})
        if existing_user:
            flash('Username already exists', 'danger')
            return redirect(url_for('register'))

        # Create new user (default role is 'user')
        users.insert_one({
            "username": username,
            "password": password,
            "role": "user"
        })
        flash('Registration successful! Please login.', 'success')
        return redirect(url_for('login'))

    return render_template('register.html')

@app.route('/dashboard')
@login_required
def dashboard():
    user = users.find_one({"_id": ObjectId(session['user_id'])})
    return render_template('dashboard.html', user=user)

@app.route('/available-rooms')
@login_required
def available_rooms():
    # Get all booked room numbers
    booked_rooms = bookings.distinct("room_number")
    
    # Get rooms that are not booked
    all_rooms = list(rooms.find({"room_number": {"$nin": booked_rooms}}))
    return render_template('available_rooms.html', rooms=all_rooms)

@app.route('/book/<room_id>', methods=['GET', 'POST'])
@login_required
def book(room_id):
    room = rooms.find_one({"_id": ObjectId(room_id)})
    if not room:
        flash('Room not found.', 'danger')
        return redirect(url_for('available_rooms'))
    
    if request.method == 'POST':
        date = request.form.get('date')
        start_time = request.form.get('start_time')
        end_time = request.form.get('end_time')
        username = session.get('username')

        # Simple validation
        if not date or not start_time or not end_time:
            flash('All fields are required.', 'danger')
            return redirect(url_for('book', room_id=room_id))

        # Calculate hours and total cost
        from datetime import datetime
        try:
            start_dt = datetime.strptime(start_time, '%H:%M')
            end_dt = datetime.strptime(end_time, '%H:%M')
            
            # Calculate duration in hours
            duration_seconds = (end_dt - start_dt).total_seconds()
            if duration_seconds <= 0:
                flash('End time must be after start time.', 'danger')
                return redirect(url_for('book', room_id=room_id))
            
            duration_hours = duration_seconds / 3600
            total_cost = duration_hours * room['cost_per_hour']
            
        except ValueError:
            flash('Invalid time format.', 'danger')
            return redirect(url_for('book', room_id=room_id))

        booking = {
            "room_number": room['room_number'],
            "room_name": room['room_name'],
            "username": username,
            "date": date,
            "start_time": start_time,
            "end_time": end_time,
            "duration_hours": round(duration_hours, 2),
            "cost_per_hour": room['cost_per_hour'],
            "total_cost": round(total_cost, 2)
        }
        bookings.insert_one(booking)
        flash(f'Room booked successfully! Total cost: ₹{round(total_cost, 2)} for {round(duration_hours, 2)} hours', 'success')
        return redirect(url_for('my_bookings'))

    return render_template('book.html', room=room)

@app.route('/my-bookings')
@login_required
def my_bookings():
    username = session.get('username')
    user_bookings = list(bookings.find({"username": username}))
    return render_template('my_bookings.html', bookings=user_bookings)

@app.route('/bookings')
@admin_required
def view_bookings():
    all_bookings = list(bookings.find())
    return render_template('bookings.html', bookings=all_bookings)

@app.route('/delete/<booking_id>')
@admin_required
def delete_booking(booking_id):
    bookings.delete_one({"_id": ObjectId(booking_id)})
    flash('Booking deleted successfully!', 'success')
    return redirect(url_for('view_bookings'))

@app.route('/my-bookings/delete/<booking_id>')
@login_required
def delete_my_booking(booking_id):
    username = session.get('username')
    booking = bookings.find_one({"_id": ObjectId(booking_id), "username": username})
    if booking:
        bookings.delete_one({"_id": ObjectId(booking_id)})
        flash('Booking cancelled successfully!', 'success')
    else:
        flash('Booking not found or you do not have permission to delete it.', 'danger')
    return redirect(url_for('my_bookings'))

@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out', 'info')
    return redirect(url_for('login'))

if __name__ == '__main__':
    app.run(debug=True, use_reloader=False)
