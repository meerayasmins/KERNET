# app.py
import sqlite3
from flask import Flask, render_template, request, redirect, url_for, flash,session
from werkzeug.security import generate_password_hash
from werkzeug.security import check_password_hash
app = Flask(__name__)
app.secret_key = "supersecretkey"
app.jinja_env.globals['enumerate'] = enumerate
from geopy.geocoders import Nominatim
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
geolocator = Nominatim(user_agent="karenet")
lat, lon = None, None
def get_coordinates(location):
    try:
        loc = geolocator.geocode(location)
        if loc:
            return loc.latitude, loc.longitude
        else:
            return None, None
    except:
        return None, None
import math

def calculate_distance(lat1, lon1, lat2, lon2):
    R = 6371  # km

    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)

    a = math.sin(dlat/2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon/2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))

    return R * c
# Home Page
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/stats')
def stats():
    from flask import jsonify
    conn = sqlite3.connect('karenet.db')
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM donations WHERE status='Delivered' OR status='Matched'")
    donations_completed = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(DISTINCT beneficiary_id) FROM requests")
    beneficiaries_helped = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM users WHERE role='volunteer'")
    volunteers_joined = cursor.fetchone()[0]
    conn.close()
    return jsonify(donations=donations_completed, beneficiaries=beneficiaries_helped, volunteers=volunteers_joined)

# Donate Page
@app.route('/donate', methods=['GET', 'POST'])
def donate():
    if 'role' in session and session['role'] == 'donor':

        if request.method == 'POST':
            resource_type = request.form['resource_type']
            item_name = request.form['item_name']
            
            urgency = request.form['urgency']
            expiry_date = request.form['expiry_date']
            location = request.form['location']
            contact = request.form['contact']
            donor_id = session['user_id']
            donor_name = session['user_name'] 
            lat, lon = get_coordinates(location)

            image = request.files['image']
            image_filename = image.filename
            image.save("static/uploads/" + image_filename)

            conn = sqlite3.connect('karenet.db')
            cursor = conn.cursor()

            cursor.execute("""
                INSERT INTO donations 
                (donor_id, donor_name,resource_type, item_name, urgency, expiry_date, location, contact, image,lat,lon)
                VALUES (?,?,?, ?, ?, ?, ?, ?, ?,?,?)
            """, (donor_id,donor_name, resource_type, item_name, urgency, expiry_date, location, contact, image_filename,lat,lon))

            conn.commit()

            # Send email to nearby volunteers
            cursor2 = conn.cursor() if False else sqlite3.connect('karenet.db').cursor()
            cursor2.execute("""
                SELECT u.name, u.email, u.lat, u.lon
                FROM users u
                WHERE u.role='volunteer' AND u.status='accepted' AND u.email IS NOT NULL
            """)
            volunteers = cursor2.fetchall()

            for vol in volunteers:
                vol_name, vol_email, vol_lat, vol_lon = vol
                # Check distance — notify if within 50km or no coordinates
                if lat and lon and vol_lat and vol_lon:
                    dist = calculate_distance(lat, lon, vol_lat, vol_lon)
                    if dist > 50:
                        continue
                subject = f"New Donation Available Near You - KARENET"
                body = f"""Hello {vol_name},

A new donation has been listed near your location on KARENET.

Donation Details:
-----------------
Item        : {item_name}
Category    : {resource_type}
Urgency     : {urgency}
Pickup Location : {location}
Donor Name  : {donor_name}
Contact     : {contact}
Expiry Date : {expiry_date if expiry_date else 'N/A'}

Please log in to KARENET to view and accept this pickup request.

Best regards,
KARENET Team
"""
                send_email(vol_email, subject, body)

            conn.close()
            ai_match()
            flash("Donation submitted successfully! Nearby volunteers have been notified.", "success")
            return redirect(url_for('donor_dashboard'))

        return render_template('donate.html')

    return redirect(url_for('login'))
def role_required(role):
    def wrapper(func):
        from functools import wraps
        @wraps(func)
        def decorated_function(*args, **kwargs):
            if 'user_id' not in session:
                return redirect(url_for('login'))
            if session.get('role') != role:
                return redirect(url_for('login'))
            return func(*args, **kwargs)
        return decorated_function
    return wrapper
# Request Help Page
@app.route('/request_help', methods=['GET', 'POST'])
@role_required('beneficiary')
def request_help():

    if request.method == 'POST':
        category = request.form['category']
        item_name = request.form['item_name']
        
        urgency = request.form['urgency']
        location = request.form['location']
        beneficiary_id = session['user_id']
        beneficiary_name = session['user_name']
        lat, lon = get_coordinates(location)

        conn = sqlite3.connect('karenet.db')
        conn.row_factory = sqlite3.Row  
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO requests 
            (beneficiary_id, beneficiary_name,item_name,category, urgency, location,lat,lon)
            VALUES (?,?, ?, ?, ?, ?,?,?)
        """, (beneficiary_id,beneficiary_name, item_name,  category, urgency, location,lat,lon))

        conn.commit()
        conn.close()
        ai_match()

        # Send email to nearby volunteers
        vol_conn = sqlite3.connect('karenet.db')
        vol_cursor = vol_conn.cursor()
        vol_cursor.execute("""
            SELECT name, email, lat, lon FROM users
            WHERE role='volunteer' AND status='accepted' AND email IS NOT NULL
        """)
        volunteers = vol_cursor.fetchall()
        vol_conn.close()

        for vol in volunteers:
            vol_name, vol_email, vol_lat, vol_lon = vol
            if lat and lon and vol_lat and vol_lon:
                dist = calculate_distance(lat, lon, vol_lat, vol_lon)
                if dist > 50:
                    continue
            subject = "New Beneficiary Request Near You - KARENET"
            body = f"""Hello {vol_name},

A beneficiary has submitted a new resource request near your location on KARENET.

Request Details:
----------------
Item        : {item_name}
Category    : {category}
Urgency     : {urgency}
Location    : {location}
Requested by: {beneficiary_name}

Please log in to KARENET to view and accept this delivery request.

Best regards,
KARENET Team
"""
            send_email(vol_email, subject, body)

        flash("Request submitted! Nearby volunteers have been notified.", "success")
        return redirect(url_for('beneficiary_dashboard'))

    return render_template('request_help.html')
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name = request.form['name']
        email = request.form['email']
        password = request.form['password']
        mobile = request.form['mobile']
        location = request.form['location']
        lat, lon = get_coordinates(location)
        role = request.form['role']
        status="pending"

        hashed_password = generate_password_hash(password)

        try:
            conn = sqlite3.connect('karenet.db')
            cursor = conn.cursor()

            cursor.execute('''
                INSERT INTO users (name, email, password, role,mobile,location,status,lat,lon)
                VALUES (?, ?, ?, ?,?,?,?,?,?)
            ''', (name, email, hashed_password, role,mobile,location,status,lat,lon))

            conn.commit()
            conn.close()

            flash("Registration successful! Please login.")
            return redirect(url_for('login'))

        except sqlite3.IntegrityError:
            flash("Email already exists!")
            return redirect(url_for('register'))

    return render_template('register.html')

@app.route('/donor_dashboard')
@role_required('donor')
def donor_dashboard():
    return render_template('donor_dashboard.html')


@app.route('/beneficiary_dashboard')
@role_required('beneficiary')
def beneficiary_dashboard():
    return render_template('beneficiary_dashboard.html')


@app.route('/volunteer_dashboard')
@role_required('volunteer')
def volunteer_dashboard():

    volunteer_id = session['user_id']

    conn = sqlite3.connect('karenet.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("""
        SELECT 
            m.id AS match_id,
            d.item_name,
            
            d.location,
            m.status
        FROM matches m
        JOIN donations d ON m.donation_id = d.id
        WHERE m.volunteer_id = ?
    """, (volunteer_id,))

    deliveries = cursor.fetchall()
    conn.close()

    return render_template('volunteer_dashboard.html',
                           deliveries=deliveries)
@app.route('/volunteer_tasks')
@role_required('volunteer')
def volunteer_tasks():
    volunteer_id = session['user_id']
    conn = sqlite3.connect('karenet.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # AI-matched tasks
    cursor.execute("""
        SELECT m.id AS match_id, d.item_name, d.location,
               d.request_status, m.status, 'matched' AS task_type
        FROM matches m
        JOIN donations d ON m.donation_id = d.id
        WHERE m.volunteer_id = ?
    """, (volunteer_id,))
    matched_tasks = cursor.fetchall()

    # Direct donor pickup requests (volunteer clicked Request Pickup on donor_details)
    cursor.execute("""
        SELECT d.id AS match_id, d.item_name, d.location,
               d.request_status, 'Requested' AS status, 'direct' AS task_type
        FROM donations d
        WHERE d.pickup_volunteer_id = ?
        AND d.request_status IN ('Requested', 'Approved', 'Rejected')
    """, (volunteer_id,))
    direct_tasks = cursor.fetchall()

    # Combine matched + direct for donor pickup section
    all_donor_tasks = list(matched_tasks) + list(direct_tasks)

    # Beneficiary pickup tasks — requests this volunteer marked as ready
    cursor.execute("""
        SELECT r.id AS match_id, r.item_name, r.location,
               NULL AS request_status, r.status, 'beneficiary' AS task_type
        FROM requests r
        WHERE r.volunteer_id = ?
        ORDER BY r.id DESC
    """, (volunteer_id,))
    bene_tasks = cursor.fetchall()

    conn.close()
    return render_template('volunteer_tasks.html',
                           tasks=all_donor_tasks,
                           bene_tasks=bene_tasks)

@app.route('/admin_dashboard')
def admin_dashboard():
    if 'admin' not in session:
        return redirect(url_for('admin_login'))

    conn = sqlite3.connect('karenet.db')
    cursor = conn.cursor()

    # Total Users
    cursor.execute("SELECT COUNT(*) FROM users")
    total_users = cursor.fetchone()[0]

    # Total Donations
    cursor.execute("SELECT COUNT(*) FROM donations")
    total_donations = cursor.fetchone()[0]

    # Total Requests
    cursor.execute("SELECT COUNT(*) FROM requests")
    total_requests = cursor.fetchone()[0]

    # Total Volunteers
    cursor.execute("SELECT COUNT(*) FROM users WHERE role='volunteer'")
    total_volunteers = cursor.fetchone()[0]

    conn.close()

    return render_template(
        'admin_dashboard.html',
        total_users=total_users,
        total_donations=total_donations,
        total_requests=total_requests,
        total_volunteers=total_volunteers
    )
@app.route('/chatbot')
def chatbot():
    return render_template('chatbot.html')
# Volunteer Page
@app.route('/volunteer')
def volunteer():
    return render_template('volunteer.html')

# Admin Dashboard Page
@app.route('/admin')
def admin():
    return render_template('admin.html')

# About Page
@app.route('/about')
def about():
    return render_template('about.html')
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        selected_role = request.form.get('role', '')

        conn = sqlite3.connect('karenet.db')
        cursor = conn.cursor()
        cursor.execute("SELECT id, name, password, role, status FROM users WHERE email = ?", (email,))
        user = cursor.fetchone()
        conn.close()

        if user:
            if user[4] != 'accepted':
                flash("Your account is not approved yet. Please wait for admin approval.", "warning")
                return redirect(url_for('login'))

            if selected_role and user[3] != selected_role:
                flash(f"This account is registered as '{user[3].capitalize()}', not '{selected_role.capitalize()}'.", "danger")
                return redirect(url_for('login'))

            if check_password_hash(user[2], password):
                session['user_id'] = user[0]
                session['user_name'] = user[1]
                session['role'] = user[3]

                if user[3] == 'donor':
                    return redirect(url_for('donor_dashboard'))
                elif user[3] == 'beneficiary':
                    return redirect(url_for('beneficiary_dashboard'))
                elif user[3] == 'volunteer':
                    return redirect(url_for('volunteer_dashboard'))
                elif user[3] == 'admin':
                    return redirect(url_for('admin_dashboard'))

        flash("Invalid email or password.", "danger")
        return redirect(url_for('login'))

    return render_template('login.html', role_info=None)
# Contact Page
@app.route('/admin_login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        if username == 'admin' and password == 'admin':
            session['admin'] = username
            return redirect(url_for('admin_dashboard'))
        else:
            flash("Invalid Username or Password")

    return render_template('admin_login.html')
@app.route('/contact', methods=['GET', 'POST'])
def contact():
    if request.method == 'POST':
        name    = request.form.get('name', '')
        email   = request.form.get('email', '')
        message = request.form.get('message', '')
        # Send email to admin
        send_email(
            to_email="servercloud56@gmail.com",
            subject=f"KARENET Contact Form - {name}",
            body=f"Name: {name}\nEmail: {email}\n\nMessage:\n{message}"
        )
        flash("Your message has been sent! We'll get back to you soon.", "success")
        return redirect(url_for('contact'))
    return render_template('contact.html')

@app.route('/logout')
def logout():
    session.clear()
    flash("You have been logged out successfully.", "info")
    return redirect(url_for('login'))

@app.route('/get_role')
def get_role():
    from flask import jsonify
    email = request.args.get('email', '')
    conn = sqlite3.connect('karenet.db')
    cursor = conn.cursor()
    cursor.execute("SELECT role, status FROM users WHERE email = ?", (email,))
    row = cursor.fetchone()
    conn.close()
    if row:
        return jsonify(role=row[0], status=row[1])
    return jsonify(role=None, status=None)
def ai_match():
    conn = sqlite3.connect('karenet.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("""
        SELECT * FROM requests
        WHERE id NOT IN (SELECT request_id FROM matches)
    """)
    requests = cursor.fetchall()

    for req in requests:
        request_id = req["id"]
        category = req["category"]
        urgency = req["urgency"]
        location = req["location"]

        cursor.execute("""
            SELECT * FROM donations
            WHERE resource_type = ? AND status = 'Pending'
        """, (category,))
        donations = cursor.fetchall()

        best_match = None
        best_score = 0

        for don in donations:
            donation_id = don["id"]
            donation_location = don["location"]

            score = 0

            # 1. Category match (REQUIRED)
            if req['category'] == don['resource_type']:
                score += 50
            else:
                continue  # Skip if category doesn't match

            # 2. Urgency priority
            if req['urgency'] == "High":
                score += 30
            elif req['urgency'] == "Medium":
                score += 20
            else:
                score += 10

            # 3. Distance scoring
            distance = 9999
            if req['lat'] and req['lon'] and don['lat'] and don['lon']:
                distance = calculate_distance(req['lat'], req['lon'], don['lat'], don['lon'])
                
                if distance < 5:
                    score += 30
                elif distance < 20:
                    score += 20
                elif distance < 50:
                    score += 10
                elif distance < 100:
                    score += 5
            else:
                # If no GPS coordinates, give partial credit for location text match
                if donation_location and location and donation_location.lower() == location.lower():
                    score += 25
                elif donation_location and location:
                    # Partial match (e.g., both contain "Chennai")
                    if donation_location.lower() in location.lower() or location.lower() in donation_location.lower():
                        score += 15

            if score > best_score:
                best_score = score
                best_match = donation_id

        # Lower threshold — match if score >= 50 (just category + low urgency)
        if best_match and best_score >= 50:
            cursor.execute("""
                INSERT INTO matches (donation_id, request_id, match_score)
                VALUES (?, ?, ?)
            """, (best_match, request_id, best_score))

            cursor.execute("""
                UPDATE donations
                SET status = 'Matched'
                WHERE id = ?
            """, (best_match,))

    conn.commit()
    conn.close()
@app.route('/manage_requests')
def manage_requests():
    return "Manage Requests Page"

@app.route('/manage_users')
def manage_users():
    if 'admin' not in session:
        return redirect(url_for('admin_login'))

    conn = sqlite3.connect('karenet.db')
    cursor = conn.cursor()

    cursor.execute("SELECT id, name, email, status FROM users")
    users = cursor.fetchall()

    conn.close()

    return render_template('manage_users.html', users=users)
@app.route('/accept_user/<int:user_id>')
def accept_user(user_id):
    conn = sqlite3.connect('karenet.db')
    cursor = conn.cursor()

    cursor.execute("UPDATE users SET status='accepted' WHERE id=?", (user_id,))
    conn.commit()
    conn.close()

    return redirect(url_for('manage_users'))
@app.route('/manage_donations')
def manage_donations():
    
    conn = sqlite3.connect('karenet.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("""
        SELECT * FROM donations
        ORDER BY id DESC
    """)

    donations = cursor.fetchall()
    conn.close()

    return render_template('manage_donations.html', donations=donations)
@app.route('/volunteer_assignments')
def volunteer_assignments():
    return "Volunteer Assignment Page"


@app.route('/view_matches')
@role_required('admin')
def view_matches():

    conn = sqlite3.connect('karenet.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # 🔹 Fetch matches WITH request location
    cursor.execute("""
        SELECT 
            m.id AS match_id,
            d.item_name,
            r.item_name AS requested_item,
            r.urgency,
            r.lat AS req_lat,
            r.lon AS req_lon,
            m.match_score,
            m.status,
            m.volunteer_id,
            u.name AS volunteer_name
        FROM matches m
        JOIN donations d ON m.donation_id = d.id
        JOIN requests r ON m.request_id = r.id
        LEFT JOIN users u ON m.volunteer_id = u.id
    """)
    matches = cursor.fetchall()

   
    cursor.execute("""
        SELECT id, name, lat, lon
        FROM users
        WHERE role = 'volunteer'
    """)
    volunteers = cursor.fetchall()

   
    matches_data = []

    for match in matches:
        req_lat = match['req_lat']
        req_lon = match['req_lon']

        nearest_volunteers = []

        for v in volunteers:
            if req_lat and req_lon and v['lat'] and v['lon']:
                distance = calculate_distance(req_lat, req_lon, v['lat'], v['lon'])
            else:
                distance = 9999

            nearest_volunteers.append({
                "id": v['id'],
                "name": v['name'],
                "distance": distance
            })

        # sort by nearest distance
        nearest_volunteers = sorted(nearest_volunteers, key=lambda x: x['distance'])

        matches_data.append({
            "match": match,
            "volunteers": nearest_volunteers[:3]   # 🔥 top 3 only
        })

    conn.close()

    return render_template(
        'view_matches.html',
        matches_data=matches_data
    )
@app.route('/assign_volunteer/<int:match_id>', methods=['POST'])
@role_required('admin')
def assign_volunteer(match_id):
    volunteer_id = request.form['volunteer_id']

    conn = sqlite3.connect('karenet.db')
    cursor = conn.cursor()

    # Update match
    cursor.execute("""
        UPDATE matches
        SET volunteer_id = ?, status = 'Assigned'
        WHERE id = ?
    """, (volunteer_id, match_id))

    # 🔥 Get donation_id from match
    cursor.execute("SELECT donation_id FROM matches WHERE id = ?", (match_id,))
    donation_id = cursor.fetchone()[0]

    # 🔥 Get donor_id from donation
    cursor.execute("SELECT donor_id FROM donations WHERE id = ?", (donation_id,))
    donor_id = cursor.fetchone()[0]

    # 🔥 Insert notification
    cursor.execute("""
        INSERT INTO notifications (user_id, message)
        VALUES (?, ?)
    """, (
        donor_id,
        f"Your donation (ID: {donation_id}) has been assigned to a volunteer."
    ))

    conn.commit()
    conn.close()

    return redirect(url_for('view_matches'))
@app.route('/mark_delivered/<int:match_id>', methods=['POST'])
@role_required('volunteer')
def mark_delivered(match_id):

    conn = sqlite3.connect('karenet.db')
    cursor = conn.cursor()

    # 1️⃣ Update match status
    cursor.execute("""
        UPDATE matches
        SET status = 'Delivered'
        WHERE id = ?
    """, (match_id,))

    # 2️⃣ Get donation_id
    cursor.execute("SELECT donation_id FROM matches WHERE id = ?", (match_id,))
    donation_id = cursor.fetchone()[0]

    # 3️⃣ Get donor_id from donations table
    cursor.execute("SELECT donor_id FROM donations WHERE id = ?", (donation_id,))
    donor_id = cursor.fetchone()[0]

    # 4️⃣ Get donor name and email from users table (role = 'donor')
    cursor.execute("""
        SELECT name, email
        FROM users
        WHERE id = ? AND role = 'donor'
    """, (donor_id,))
    donor_name, donor_email = cursor.fetchone()
    print(donor_email)

    # 5️⃣ Insert notification
    cursor.execute("""
        INSERT INTO notifications (user_id, message)
        VALUES (?, ?)
    """, (
        donor_id,
        f"Your donation (ID: {donation_id}) has been successfully delivered."
    ))

    conn.commit()
    conn.close()

    # 6️⃣ Send email
    send_email(
        to_email=donor_email,
        subject="Your Donation Has Been Delivered!",
        body=f"Hello {donor_name},\n\nYour donation (ID: {donation_id}) has been successfully delivered. Thank you for your generosity!\n\nBest regards,\nKarenet Team"
    )

    return redirect(url_for('volunteer_tasks'))


def send_email(to_email, subject, body):
    sender_email = "servercloud56@gmail.com"
    sender_password= "krthbmqpcswtdeaz"


    msg = MIMEMultipart()
    msg['From'] = sender_email
    msg['To'] = to_email
    msg['Subject'] = subject
    msg.attach(MIMEText(body, 'plain'))

    try:
        server = smtplib.SMTP('smtp.gmail.com', 587)
        server.starttls()
        server.login(sender_email, sender_password)
        server.send_message(msg)
        server.quit()
        print(f"Email sent to {to_email}")
    except Exception as e:
        print(f"Failed to send email: {e}")



@app.route('/volunteer_completed')
@role_required('volunteer')
def volunteer_completed():
    volunteer_id = session['user_id']
    conn = sqlite3.connect('karenet.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # AI-matched deliveries
    cursor.execute("""
        SELECT d.item_name, d.location, m.status, 'Donor Pickup' AS task_type
        FROM matches m
        JOIN donations d ON m.donation_id = d.id
        WHERE m.volunteer_id = ? AND m.status = 'Delivered'
    """, (volunteer_id,))
    matched = cursor.fetchall()

    # Beneficiary deliveries
    cursor.execute("""
        SELECT item_name, location, status, 'Beneficiary Delivery' AS task_type
        FROM requests
        WHERE volunteer_id = ? AND status = 'Delivered'
    """, (volunteer_id,))
    bene = cursor.fetchall()

    conn.close()
    all_tasks = list(matched) + list(bene)
    return render_template('volunteer_completed.html', tasks=all_tasks)
@app.route('/my_donations')
@role_required('donor')
def my_donations():
    donor_id = session['user_id']

    conn = sqlite3.connect('karenet.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("""
        SELECT * FROM donations
        WHERE donor_id = ?
        ORDER BY id DESC
    """, (donor_id,))

    donations = cursor.fetchall()
    conn.close()

    return render_template('my_donations.html', donations=donations)
@app.route('/donor_requests')
@role_required('donor')
def donor_requests():
    donor_id = session['user_id']
    conn = sqlite3.connect('karenet.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # Get requests that are 'ready' and linked to this donor's donations
    cursor.execute("""
        SELECT r.id, r.item_name, r.category, r.location, r.urgency,
               r.status, r.volunteer_id,
               u.name AS volunteer_name, u.location AS volunteer_location,
               d.id AS donation_id, d.item_name AS donation_item, d.request_status
        FROM requests r
        JOIN matches m ON m.request_id = r.id
        JOIN donations d ON m.donation_id = d.id
        LEFT JOIN users u ON r.volunteer_id = u.id
        WHERE d.donor_id = ?
        AND (r.status = 'ready' OR d.request_status = 'Requested')
        ORDER BY r.id DESC
    """, (donor_id,))
    requests = cursor.fetchall()

    # Also get direct pickup requests from volunteers on donor_details page
    cursor.execute("""
        SELECT d.id AS donation_id, d.item_name, d.resource_type AS category,
               d.location, d.urgency, d.request_status,
               u.name AS volunteer_name, u.location AS volunteer_location,
               d.pickup_volunteer_id AS volunteer_id
        FROM donations d
        LEFT JOIN users u ON d.pickup_volunteer_id = u.id
        WHERE d.donor_id = ? AND d.request_status = 'Requested'
        ORDER BY d.id DESC
    """, (donor_id,))
    direct_requests = cursor.fetchall()
    conn.close()
    return render_template('donor_requests.html', requests=requests, direct_requests=direct_requests)
@app.route('/handle_request/<int:donation_id>', methods=['POST'])
@role_required('donor')
def handle_request(donation_id):
    action = request.form['action']
    request_id = request.form.get('request_id')
    conn = sqlite3.connect('karenet.db')
    cursor = conn.cursor()

    if action == 'accept':
        cursor.execute("UPDATE donations SET request_status='Approved' WHERE id=?", (donation_id,))
        if request_id:
            cursor.execute("UPDATE requests SET status='Out for Delivery' WHERE id=?", (request_id,))
        # notify volunteer — check both sources
        vol_id = None
        if request_id:
            cursor.execute("SELECT volunteer_id FROM requests WHERE id=?", (request_id,))
            row = cursor.fetchone()
            if row: vol_id = row[0]
        if not vol_id:
            cursor.execute("SELECT pickup_volunteer_id FROM donations WHERE id=?", (donation_id,))
            row = cursor.fetchone()
            if row: vol_id = row[0]
        if vol_id:
            cursor.execute("INSERT INTO notifications (user_id, message) VALUES (?,?)",
                (vol_id, f"Donor confirmed your pickup for donation ID {donation_id}. Proceed with pickup!"))
    else:
        cursor.execute("UPDATE donations SET request_status='Rejected', pickup_volunteer_id=NULL WHERE id=?", (donation_id,))
        if request_id:
            cursor.execute("UPDATE requests SET status='pending' WHERE id=?", (request_id,))

    conn.commit()
    conn.close()
    flash("Request updated successfully!", "success")
    return redirect(url_for('donor_requests'))
@app.route('/start_delivery/<int:request_id>', methods=['POST'])
@role_required('volunteer')
def start_delivery(request_id):
    volunteer_id = session['user_id']
    vol_name = session['user_name']
    conn = sqlite3.connect('karenet.db')
    cursor = conn.cursor()

    # Mark request as ready, store volunteer_id
    cursor.execute("UPDATE requests SET status='ready', volunteer_id=? WHERE id=?",
                   (volunteer_id, request_id))

    # Get request location
    cursor.execute("SELECT location, category FROM requests WHERE id=?", (request_id,))
    req = cursor.fetchone()
    location = req[0] if req else 'N/A'
    category = req[1] if req else ''

    # Find donor who has a matching donation (same category, matched/pending)
    cursor.execute("""
        SELECT d.donor_id FROM donations d
        WHERE d.resource_type = ? AND d.status IN ('Matched','Pending')
        LIMIT 1
    """, (category,))
    row = cursor.fetchone()
    if row:
        donor_id = row[0]
        cursor.execute("INSERT INTO notifications (user_id, message) VALUES (?,?)",
            (donor_id,
             f"Volunteer {vol_name} is ready to pick up your donation near {location}. Please confirm in Pickup Requests."))

    conn.commit()
    conn.close()
    flash("Marked as ready to deliver. Check your Assigned Tasks.", "success")
    return redirect(url_for('volunteer_tasks'))
@app.route('/beneficiary_details')
def beneficiary_details():
    conn = sqlite3.connect('karenet.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # Volunteer location
    volunteer_id = session['user_id']
    cursor.execute("SELECT lat, lon FROM users WHERE id=? AND role='volunteer'", (volunteer_id,))
    vol = cursor.fetchone()

    vol_lat, vol_lon = vol['lat'], vol['lon']

    # Get requests
    cursor.execute("SELECT * FROM requests")
    requests = cursor.fetchall()

    nearby_requests = []

    for r in requests:
        # 🔥 FILTER: only Out for Delivery
        if r['status'] != 'pending':
            continue

        if None in (vol_lat, vol_lon, r['lat'], r['lon']):
            dist = 9999
        else:
            dist = calculate_distance(vol_lat, vol_lon, r['lat'], r['lon'])

        if dist <= 50:
            req_data = dict(r)
            req_data['distance'] = round(dist, 2)
            nearby_requests.append(req_data)

    # Sort by priority
    priority_order = {"High": 1, "Medium": 2, "Low": 3}
    nearby_requests.sort(key=lambda x: priority_order.get(x['urgency'], 4))

    return render_template("beneficiary_details.html", requests=nearby_requests)

@app.route('/send_request_to_donor', methods=['POST'])
@role_required('volunteer')
def send_request_to_donor():
    donation_id = request.form['donation_id']
    volunteer_id = session['user_id']
    volunteer_name = session['user_name']

    conn = sqlite3.connect('karenet.db')
    cursor = conn.cursor()

    # Store volunteer_id and mark as Requested
    cursor.execute("""
        UPDATE donations SET request_status='Requested', pickup_volunteer_id=?
        WHERE id=?
    """, (volunteer_id, donation_id))

    # Notify donor
    cursor.execute("SELECT donor_id, item_name FROM donations WHERE id=?", (donation_id,))
    row = cursor.fetchone()
    if row:
        cursor.execute("INSERT INTO notifications (user_id, message) VALUES (?,?)",
            (row[0], f"Volunteer {volunteer_name} wants to pick up your donation '{row[1]}'. Check Pickup Requests."))

    conn.commit()
    conn.close()
    flash("Request sent to donor!", "success")
    return redirect(url_for('donor_details'))
@app.route('/donor_details')
def donor_details():
    conn = sqlite3.connect('karenet.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # Get volunteer location
    volunteer_id = session['user_id']
    cursor.execute("SELECT lat, lon FROM users WHERE id=? AND role='volunteer'", (volunteer_id,))
    vol = cursor.fetchone()

    vol_lat, vol_lon = vol['lat'], vol['lon']

    # 🔥 Only available donations
    cursor.execute("""
        SELECT * FROM donations
        WHERE request_status IS NULL OR request_status = 'Available'
    """)
    donors = cursor.fetchall()

    nearby_donors = []

    for d in donors:
        if vol_lat is None or vol_lon is None or d['lat'] is None or d['lon'] is None:
            continue

        dist = calculate_distance(vol_lat, vol_lon, d['lat'], d['lon'])

        if dist <= 10:
            donor_data = dict(d)
            donor_data['distance'] = round(dist, 2)
            nearby_donors.append(donor_data)

    return render_template("donor_details.html", donors=nearby_donors)
@app.route('/update_status/<int:match_id>', methods=['POST'])
@role_required('volunteer')
def update_status(match_id):

    new_status = request.form['status']

    conn = sqlite3.connect('karenet.db')
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE matches
        SET status = ?
        WHERE id = ?
    """, (new_status, match_id))

    conn.commit()
    conn.close()

    return redirect(url_for('volunteer_tasks'))
@app.route('/donor_notifications')
@role_required('donor')
def donor_notifications():
    user_id = session['user_id']

    conn = sqlite3.connect('karenet.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("""
        SELECT * FROM notifications
        WHERE user_id = ?
        ORDER BY created_at DESC
    """, (user_id,))

    notifications = cursor.fetchall()
    conn.close()

    return render_template('donor_notifications.html', notifications=notifications)
@app.route('/donor_profile')
@role_required('donor')
def donor_profile():
    user_id = session['user_id']

    conn = sqlite3.connect('karenet.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))
    user = cursor.fetchone()
    conn.close()

    return render_template('donor_profile.html', user=user)
@app.route('/set_out_for_delivery/<int:request_id>', methods=['POST'])
@role_required('volunteer')
def set_out_for_delivery(request_id):
    conn = sqlite3.connect('karenet.db')
    cursor = conn.cursor()
    cursor.execute("UPDATE requests SET status='Out for Delivery' WHERE id=?", (request_id,))
    # Notify beneficiary
    cursor.execute("SELECT beneficiary_id, item_name FROM requests WHERE id=?", (request_id,))
    row = cursor.fetchone()
    if row:
        cursor.execute("INSERT INTO notifications (user_id, message) VALUES (?,?)",
            (row[0], f"Your request for '{row[1]}' is out for delivery! Please confirm when received."))
    conn.commit()
    conn.close()
    return redirect(url_for('volunteer_tasks'))

@app.route('/delivery_view/<int:request_id>')
def delivery_view(request_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    conn = sqlite3.connect('karenet.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("""
        SELECT r.*, u.name AS vol_name
        FROM requests r
        LEFT JOIN users u ON r.volunteer_id = u.id
        WHERE r.id = ?
    """, (request_id,))
    req = cursor.fetchone()
    conn.close()
    return render_template('delivery_view.html', req=req)

@app.route('/volunteer_mark_delivered/<int:request_id>', methods=['POST'])
@role_required('volunteer')
def volunteer_mark_delivered(request_id):
    conn = sqlite3.connect('karenet.db')
    cursor = conn.cursor()
    cursor.execute("UPDATE requests SET status='Delivered' WHERE id=?", (request_id,))
    # Notify beneficiary
    cursor.execute("SELECT beneficiary_id, item_name FROM requests WHERE id=?", (request_id,))
    row = cursor.fetchone()
    if row:
        cursor.execute("INSERT INTO notifications (user_id, message) VALUES (?,?)",
            (row[0], f"Your request for '{row[1]}' has been delivered!"))
    conn.commit()
    conn.close()
    return redirect(url_for('volunteer_tasks'))

@app.route('/mark_request_delivered/<int:request_id>', methods=['POST'])
@role_required('beneficiary')
def mark_request_delivered(request_id):
    conn = sqlite3.connect('karenet.db')
    cursor = conn.cursor()

    cursor.execute("UPDATE requests SET status='Delivered' WHERE id=?", (request_id,))

    # Notify the volunteer
    cursor.execute("SELECT volunteer_id, item_name FROM requests WHERE id=?", (request_id,))
    row = cursor.fetchone()
    if row and row[0]:
        cursor.execute("INSERT INTO notifications (user_id, message) VALUES (?,?)",
            (row[0], f"Delivery confirmed by beneficiary for '{row[1]}'. Task completed!"))

    conn.commit()
    conn.close()
    flash("Marked as delivered!", "success")
    return redirect(url_for('beneficiary_requests'))
@app.route('/beneficiary_requests')
def beneficiary_requests():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    beneficiary_id = session['user_id']

    conn = sqlite3.connect('karenet.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("""
        SELECT *
        FROM requests
        WHERE beneficiary_id = ?
        ORDER BY created_at DESC
    """, (beneficiary_id,))

    requests = cursor.fetchall()
    conn.close()

    return render_template('beneficiary_requests.html', requests=requests)
@app.route('/admin_requests')
def admin_requests():
    

    conn = sqlite3.connect('karenet.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("""
        SELECT r.*, u.name AS beneficiary_name
        FROM requests r
        LEFT JOIN users u ON r.beneficiary_id = u.id
        ORDER BY r.created_at DESC
    """)

    requests = cursor.fetchall()
    conn.close()

    return render_template('admin_requests.html', requests=requests)
@app.route('/analytics')
def analytics():
    if 'user_id' not in session or session.get('role') != 'admin':
        return redirect(url_for('login'))

    conn = sqlite3.connect('karenet.db')
    cursor = conn.cursor()

    # 🔹 Total Counts
    cursor.execute("SELECT COUNT(*) FROM users")
    total_users = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM donations")
    total_donations = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM requests")
    total_requests = cursor.fetchone()[0]

    # 🔹 Request Status Count
    cursor.execute("SELECT status, COUNT(*) FROM requests GROUP BY status")
    request_status = dict(cursor.fetchall())

    # 🔹 Donation Status Count
    cursor.execute("SELECT request_status, COUNT(*) FROM donations GROUP BY request_status")
    donation_status = dict(cursor.fetchall())

    conn.close()

    return render_template(
        'analytics.html',
        total_users=total_users,
        total_donations=total_donations,
        total_requests=total_requests,
        request_status=request_status,
        donation_status=donation_status
    )

@app.route('/browse_donations')
@role_required('beneficiary')
def browse_donations():
    beneficiary_id = session['user_id']
    conn = sqlite3.connect('karenet.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM donations
        WHERE status='Pending' AND (request_status IS NULL OR request_status='Available')
        ORDER BY id DESC
    """)
    donations = cursor.fetchall()
    conn.close()
    return render_template('browse_donations.html', donations=donations)

@app.route('/request_donation/<int:donation_id>', methods=['POST'])
@role_required('beneficiary')
def request_donation(donation_id):
    beneficiary_id = session['user_id']
    beneficiary_name = session['user_name']
    conn = sqlite3.connect('karenet.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM donations WHERE id=?", (donation_id,))
    don = cursor.fetchone()
    if don:
        cursor.execute("""
            INSERT INTO requests (beneficiary_id, beneficiary_name, item_name, category, urgency, location, status)
            VALUES (?,?,?,?,?,?,?)
        """, (beneficiary_id, beneficiary_name, don['item_name'], don['resource_type'], don['urgency'], don['location'], 'pending'))
        cursor.execute("UPDATE donations SET request_status='Requested' WHERE id=?", (donation_id,))
        # Notify all volunteers
        cursor.execute("SELECT id FROM users WHERE role='volunteer' AND status='accepted'")
        for v in cursor.fetchall():
            cursor.execute("INSERT INTO notifications (user_id, message) VALUES (?,?)",
                (v[0], f"New pickup needed: '{don['item_name']}' requested by {beneficiary_name} at {don['location']}."))
    conn.commit()
    conn.close()
    flash("Request sent! A volunteer will pick it up from the donor.", "success")
    return redirect(url_for('browse_donations'))

@app.route('/approve_request/<int:request_id>')
def approve_request(request_id):
    conn = sqlite3.connect('karenet.db')
    cursor = conn.cursor()

    cursor.execute("UPDATE requests SET status='approved' WHERE id=?", (request_id,))
    conn.commit()
    conn.close()

    return redirect(url_for('admin_requests'))


@app.route('/reject_request/<int:request_id>')
def reject_request(request_id):
    conn = sqlite3.connect('karenet.db')
    cursor = conn.cursor()

    cursor.execute("UPDATE requests SET status='rejected' WHERE id=?", (request_id,))
    conn.commit()
    conn.close()

    return redirect(url_for('admin_requests'))
@app.route('/ml_module')
def ml_module():
    import json
    from sklearn.metrics import (confusion_matrix, accuracy_score,
                                  precision_score, recall_score, f1_score)

    conn = sqlite3.connect('karenet.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # ── Build dataset from matches + unmatched requests ──────────────────
    # Matched pairs (positive class = 1)
    cursor.execute("""
        SELECT m.match_score, r.urgency, r.category, d.resource_type,
               m.status
        FROM matches m
        JOIN requests r ON m.request_id  = r.id
        JOIN donations d ON m.donation_id = d.id
    """)
    matched = cursor.fetchall()

    # Unmatched requests (no entry in matches) → negative class = 0
    cursor.execute("""
        SELECT r.urgency, r.category
        FROM requests r
        WHERE r.id NOT IN (SELECT request_id FROM matches)
    """)
    unmatched = cursor.fetchall()
    conn.close()

    urgency_map = {'High': 3, 'Medium': 2, 'Low': 1}

    # y_true: 1 = should be matched (all requests should ideally match)
    # y_pred: 1 = AI did match it, 0 = AI did not match it
    y_true, y_pred, scores, labels_data = [], [], [], []

    for row in matched:
        score = row['match_score'] or 0
        urgency_val = urgency_map.get(row['urgency'], 1)
        cat_match = 1 if row['category'] == row['resource_type'] else 0
        y_true.append(1)
        y_pred.append(1)
        scores.append(round(score, 1))
        labels_data.append({
            'urgency': row['urgency'],
            'category': row['category'],
            'resource': row['resource_type'],
            'score': round(score, 1),
            'status': row['status'],
            'true': 1, 'pred': 1
        })

    for row in unmatched:
        y_true.append(1)   # request exists → should be matched
        y_pred.append(0)   # AI did not match it
        scores.append(0)
        labels_data.append({
            'urgency': row['urgency'],
            'category': row['category'],
            'resource': 'N/A',
            'score': 0,
            'status': 'Unmatched',
            'true': 1, 'pred': 0
        })

    # ── Metrics ──────────────────────────────────────────────────────────
    if len(y_pred) == 0:
        metrics = None
        cm = [[0,0],[0,0]]
    else:
        tp = sum(1 for t,p in zip(y_true,y_pred) if t==1 and p==1)
        fp = sum(1 for t,p in zip(y_true,y_pred) if t==0 and p==1)
        fn = sum(1 for t,p in zip(y_true,y_pred) if t==1 and p==0)
        tn = sum(1 for t,p in zip(y_true,y_pred) if t==0 and p==0)
        cm = [[tn, fp],[fn, tp]]

        total   = len(y_true)
        correct = tp + tn
        
        # Traditional accuracy (includes supply shortage as failure)
        accuracy  = round((correct / total) * 100, 1) if total else 0
        precision = round((tp / (tp+fp)) * 100, 1) if (tp+fp) > 0 else 0
        recall    = round((tp / (tp+fn)) * 100, 1) if (tp+fn) > 0 else 0
        f1        = round((2*precision*recall / (precision+recall)), 1) if (precision+recall) > 0 else 0

        # NEW: Matching Quality Score (only measures algorithm performance)
        # Assumes all matched pairs are correct (since precision is 100%)
        # Quality = "Of the donations available, how many were matched correctly?"
        conn2 = sqlite3.connect('karenet.db')
        c2 = conn2.cursor()
        c2.execute("SELECT COUNT(*) FROM donations WHERE status IN ('Matched', 'Pending')")
        available_donations = c2.fetchone()[0]
        conn2.close()
        
        matching_quality = round((tp / available_donations) * 100, 1) if available_donations > 0 else 0

        metrics = {
            'accuracy':  accuracy,
            'precision': precision,
            'recall':    recall,
            'f1':        f1,
            'total':     total,
            'matched':   sum(y_pred),
            'unmatched': y_pred.count(0),
            'matching_quality': matching_quality,  # NEW metric
            'available_donations': available_donations,
        }

    return render_template('ml_module.html',
                           metrics=metrics,
                           cm=cm,
                           labels_data=labels_data,
                           scores_json=json.dumps(scores))

@app.route('/rematch_all', methods=['POST'])
def rematch_all():
    """Clear existing matches and re-run AI matching with improved algorithm"""
    conn = sqlite3.connect('karenet.db')
    cursor = conn.cursor()
    
    # Clear all existing matches
    cursor.execute("DELETE FROM matches")
    
    # Reset donation status to Pending
    cursor.execute("UPDATE donations SET status='Pending' WHERE status='Matched'")
    
    conn.commit()
    conn.close()
    
    # Re-run matching with improved algorithm
    ai_match()
    
    flash("All matches cleared and re-matched with improved algorithm!", "success")
    return redirect(url_for('ml_module'))


if __name__ == '__main__':
    app.run(debug=True)