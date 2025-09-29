from flask import Flask, request, jsonify, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from flask_cors import CORS
import cv2
from skimage.metrics import structural_similarity
import os
from PIL import Image
import numpy as np
import time
import collections # Used for clarity in comparison logic

# --- Placeholder Models ---
db = SQLAlchemy()

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(50), nullable=False)
    registrations = db.relationship('Registration', backref='student', lazy='dynamic')
    
class Course(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text)
    image = db.Column(db.String(255))
    instructor_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    registrations = db.relationship('Registration', backref='course', lazy='dynamic')
    exams = db.relationship('Exam', backref='course', lazy='dynamic')
    
class Registration(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    course_id = db.Column(db.Integer, db.ForeignKey('course.id'), nullable=False)
    __table_args__ = (db.UniqueConstraint('student_id', 'course_id', name='uc_student_course'),)

class Exam(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer, db.ForeignKey('course.id'), nullable=False)
    filename = db.Column(db.String(255), nullable=False)
    answers = db.relationship('Answer', backref='exam', lazy='dynamic')

class Answer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_id = db.Column(db.Integer, db.ForeignKey('exam.id'), nullable=False)
    student_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    filename = db.Column(db.String(255), nullable=False)
    score = db.Column(db.Float)
    # 💡 Added explicit unique constraint for robust submissions
    __table_args__ = (db.UniqueConstraint('exam_id', 'student_id', name='uc_exam_student_answer'),)

class Question(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(255), nullable=False)
    uploaded_by = db.Column(db.String(150)) 

# --------------------------------------------------------------------------

app = Flask(__name__)
CORS(app)

# --- Configuration ---
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get(
    'DATABASE_URL', 
    'postgresql://postgres:postgres@localhost:5432/wise_db'
)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'default-strong-secret-key')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Consistent Upload Folders
BASE_UPLOAD_DIR = 'uploads'
app.config['EXAMS_UPLOAD_FOLDER'] = os.path.join(BASE_UPLOAD_DIR, 'exams')
app.config['ANSWERS_UPLOAD_FOLDER'] = os.path.join(BASE_UPLOAD_DIR, 'answers')
app.config['QUESTIONS_UPLOAD_FOLDER'] = os.path.join(BASE_UPLOAD_DIR, 'questions')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'pdf'}

# Initialize DB & Migrations
db.init_app(app)
migrate = Migrate(app, db)

# Create all upload directories at startup
for folder in [app.config['EXAMS_UPLOAD_FOLDER'], app.config['ANSWERS_UPLOAD_FOLDER'], app.config['QUESTIONS_UPLOAD_FOLDER']]:
    os.makedirs(folder, exist_ok=True)


# --- Helper Functions ---

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def generate_unique_filename(filename, upload_folder):
    """Creates a unique filename based on the original name and a timestamp."""
    base, ext = os.path.splitext(filename)
    timestamp = int(time.time())
    unique_filename = f"{base}_{timestamp}{ext}"
    return secure_filename(unique_filename)


# --- Image Comparison Logic ---

def compare_drawings_with_visuals(exam_path, answer_path, min_contour_area=40):
    # Load images in grayscale and resize to match exam size
    try:
        img_exam = Image.open(exam_path).convert('L')
        img_answer = Image.open(answer_path).convert('L')
    except Exception as e:
        raise ValueError(f"Failed to open/convert images: {e}")

    if img_answer.size != img_exam.size:
        # Use LANCZOS for better quality resizing
        img_answer = img_answer.resize(img_exam.size, Image.Resampling.LANCZOS)

    # Convert PIL images to NumPy arrays (grayscale)
    arr_exam = np.array(img_exam)
    arr_answer = np.array(img_answer)

    # Compute SSIM. Data_range=255 for 8-bit grayscale images.
    score, diff = structural_similarity(arr_exam, arr_answer, full=True, data_range=255)
    score_percent = round(score * 100, 2)

    # --- Visualization for Debug/Feedback ---
    diff_img = (diff * 255).astype(np.uint8)

    # Threshold the diff image
    _, thresh = cv2.threshold(diff_img, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)

    # Find contours
    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    # Convert the original answer image to BGR for drawing colored rectangles with OpenCV
    arr_answer_color = cv2.cvtColor(arr_answer, cv2.COLOR_GRAY2BGR)

    # Draw bounding boxes on areas of significant difference
    for c in contours:
        if cv2.contourArea(c) > min_contour_area:
            x, y, w, h = cv2.boundingRect(c)
            # Draw a green box
            cv2.rectangle(arr_answer_color, (x, y), (x + w, y + h), (36, 255, 12), 2)

    # Save output image with rectangles
    base_name, _ = os.path.splitext(os.path.basename(answer_path))
    diff_filename = f"diff_{base_name}_{int(time.time())}.png"
    diff_save_path = os.path.join(app.config['ANSWERS_UPLOAD_FOLDER'], diff_filename)
    
    # Save the resulting image
    cv2.imwrite(diff_save_path, arr_answer_color)

    # Return the SSIM score and the URL-friendly filename for the difference image
    return score_percent, diff_filename


# --- Routes ---

@app.route('/api/register', methods=['POST'])
def register():
    data = request.json
    try:
        if User.query.filter_by(email=data['email']).first():
            return jsonify({'message': 'Email already exists'}), 409

        role = data.get('role')
        if role not in ['student', 'instructor']:
            return jsonify({'message': 'Invalid role provided'}), 400

        user_name = data.get('name')
        if not user_name:
            return jsonify({'message': 'Name field is required'}), 400

        hashed_pw = generate_password_hash(data['password'])

        new_user = User(name=user_name, email=data['email'], password=hashed_pw, role=role)

        db.session.add(new_user)
        db.session.commit()

        return jsonify({'message': 'Registered successfully'}), 201
    except Exception as e:
        db.session.rollback()
        print(f"Registration Error: {e}")
        return jsonify({'message': 'Server error during registration'}), 500


@app.route('/api/login', methods=['POST'])
def login():
    data = request.json
    user = User.query.filter_by(email=data['email']).first()
    if not user or not check_password_hash(user.password, data['password']):
        return jsonify({'message': 'Invalid credentials'}), 401

    return jsonify({
        'message': 'Login successful',
        'user': {
            'id': user.id,
            'email': user.email,
            'role': user.role
        }
    })


@app.route('/api/courses', methods=['GET', 'POST'])
def course_routes():
    if request.method == 'POST':
        # --- CREATE COURSE ---
        data = request.get_json()
        title = data.get('title')
        description = data.get('description')
        image = data.get('image')
        instructor_email = data.get('instructor_email')

        if not instructor_email:
            return jsonify({"error": "Instructor email is required"}), 400

        instructor = User.query.filter_by(email=instructor_email, role='instructor').first()
        if not instructor:
            return jsonify({"error": "Instructor not found or invalid"}), 404

        course = Course(
            title=title,
            description=description,
            image=image,
            instructor_id=instructor.id
        )
        try:
            db.session.add(course)
            db.session.commit()
            return jsonify({"message": "Course created", "course_id": course.id}), 201
        except Exception as e:
            db.session.rollback()
            return jsonify({"error": "Database error creating course"}), 500

    # --- GET ALL COURSES (including filter logic) ---
    student_id = request.args.get('student_id', type=int)

    if student_id:
        # Get courses the student is NOT registered in
        registered_ids = db.session.query(Registration.course_id).filter_by(student_id=student_id).all()
        registered_ids = [c[0] for c in registered_ids]
        courses = Course.query.filter(~Course.id.in_(registered_ids)).all()
    else:
        # Get all courses
        courses = Course.query.all()

    return jsonify([
        {
            'id': c.id,
            'title': c.title,
            'description': c.description,
            'image': c.image,
            'instructor_id': c.instructor_id
        } for c in courses
    ])


@app.route('/api/courses/<int:course_id>', methods=['GET'])
def get_course(course_id):
    course = Course.query.get_or_404(course_id)
    return jsonify({
        'id': course.id,
        'title': course.title,
        'description': course.description,
        'instructor_id': course.instructor_id,
        'image': course.image
    })


@app.route('/api/courses/<int:course_id>/register', methods=['POST'])
def register_course(course_id):
    """Registers a student for a course, using email for lookup."""
    
    student_email = request.json.get('student_email')
    
    if not student_email:
        return jsonify({'message': 'Student email is required in the payload'}), 400
        
    student = User.query.filter_by(email=student_email).first() 
    
    if not student:
        return jsonify({'message': f'Student with email {student_email} not found'}), 404
        
    course = Course.query.get_or_404(course_id)

    if student.role != 'student':
        return jsonify({'message': 'Only students can register for courses'}), 403

    existing = Registration.query.filter_by(student_id=student.id, course_id=course.id).first()
    if existing:
        return jsonify({'message': 'Already registered'}), 400

    registration = Registration(student_id=student.id, course_id=course.id)
    db.session.add(registration)
    db.session.commit()

    return jsonify({'message': 'Registered successfully'}), 200


@app.route('/api/instructor/<string:email>/courses', methods=['GET'])
def get_instructor_courses(email):
    instructor = User.query.filter_by(email=email).first()
    if not instructor:
        return jsonify({'error': 'Instructor not found'}), 404
    if instructor.role != 'instructor':
        return jsonify({'error': 'User is not an instructor'}), 403

    courses = Course.query.filter_by(instructor_id=instructor.id).all()
    return jsonify([
        {
            'id': c.id,
            'title': c.title,
            'description': c.description,
            'image': c.image
        } for c in courses
    ])


@app.route('/api/student/courses', methods=['GET'])
def get_student_courses():
    """Gets all courses a student is registered in, looking up student by email query param."""
    student_email = request.args.get('email')
    
    if not student_email:
        return jsonify({'error': 'Email query parameter is required'}), 400
        
    student = User.query.filter_by(email=student_email).first()

    if not student:
        return jsonify({'error': 'Student not found in WISE system'}), 404
        
    if student.role != 'student':
        return jsonify({'message': 'Only students have registered courses'}), 403

    courses = [r.course for r in student.registrations.all()] 

    return jsonify([
        {
            'id': course.id,
            'title': course.title,
            'description': course.description
        }
        for course in courses
    ])


@app.route('/api/courses/<int:course_id>/exams', methods=['GET', 'POST'])
def exams(course_id):
    course = Course.query.get_or_404(course_id)

    if request.method == 'POST':
        if 'file' not in request.files:
            return jsonify({'error': 'No file part'}), 400

        file = request.files['file']

        if file.filename == '' or not allowed_file(file.filename):
            return jsonify({'error': 'Invalid file'}), 400

        filename = generate_unique_filename(file.filename, app.config['EXAMS_UPLOAD_FOLDER'])
        filepath = os.path.join(app.config['EXAMS_UPLOAD_FOLDER'], filename)

        file.save(filepath)

        exam = Exam(course_id=course_id, filename=filename)
        db.session.add(exam)
        db.session.commit()

        return jsonify({
            'message': 'Exam created',
            'id': exam.id,
            'filename': filename,
            'url': f'/uploads/exams/{filename}'
        }), 201

    # GET all exams for this course
    exams = Exam.query.filter_by(course_id=course_id).all()
    return jsonify([
        {
            'id': e.id,
            'filename': e.filename,
            'url': f'/uploads/exams/{e.filename}'
        }
        for e in exams
    ])


@app.route('/api/exams/<int:exam_id>/answers', methods=['GET', 'POST'])
def exam_answers(exam_id):
    exam = Exam.query.get_or_404(exam_id)

    if request.method == 'POST':
        student_email = request.form.get('email')
        answer_file = request.files.get('file')

        if not student_email:
            return jsonify({'error': 'Email is required'}), 400

        student = User.query.filter_by(email=student_email).first()
        if not student or student.role != 'student':
            return jsonify({'error': 'Student not found or invalid role'}), 404

        if not answer_file or answer_file.filename == '' or not allowed_file(answer_file.filename):
            return jsonify({'error': 'Invalid file or missing file part'}), 400
        
        # --- FIX: Check for existing answer and prepare object for update/insert ---
        answer = Answer.query.filter_by(
            exam_id=exam_id, 
            student_id=student.id
        ).first()

        if answer:
            # Overwriting existing answer: delete old file
            old_path = os.path.join(app.config['ANSWERS_UPLOAD_FOLDER'], answer.filename)
            if os.path.exists(old_path):
                os.remove(old_path)
            is_new_submission = False
        else:
            # Creating new answer
            answer = Answer(exam_id=exam_id, student_id=student.id)
            db.session.add(answer)
            is_new_submission = True

        # --- File Save and Comparison ---
        filename = generate_unique_filename(answer_file.filename, app.config['ANSWERS_UPLOAD_FOLDER'])
        save_path = os.path.join(app.config['ANSWERS_UPLOAD_FOLDER'], filename)
        answer_file.save(save_path)

        try:
            exam_path = os.path.join(app.config['EXAMS_UPLOAD_FOLDER'], exam.filename)
            similarity, diff_filename = compare_drawings_with_visuals(exam_path, save_path)
            
            # 🚨 FIX: Cast the NumPy float to a standard Python float before saving
            similarity = float(similarity) 
            
        except Exception as e:
            # Handle comparison failure: delete saved file and rollback
            if os.path.exists(save_path):
                os.remove(save_path)
            db.session.rollback()
            print(f"Comparison Error: {e}")
            return jsonify({'error': f'Failed to compare images: {str(e)}'}), 500

        # --- Update Answer and Commit ---
        answer.filename = filename
        answer.score = similarity
        
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            print(f"Commit Error: {e}")
            return jsonify({'error': 'Database error saving answer.'}), 500

        return jsonify({
            'message': f'Answer {"updated" if not is_new_submission else "uploaded"} and compared',
            'id': answer.id,
            'score': similarity,
            'diff_image_url': f'/uploads/answers/{diff_filename}'
        }), 201

    if request.method == 'GET':
        # 1. Check for email query parameter
        student_email = request.args.get('email')

        if student_email:
            # 2. Find the student by email
            student = User.query.filter_by(email=student_email, role='student').first()

            if not student:
                return jsonify({'error': 'Student not found or invalid role'}), 404

            # 3. Find the specific answer for this student and exam
            answer = Answer.query.filter_by(
                exam_id=exam_id, 
                student_id=student.id
            ).first()

            if answer:
                # 4. Return the single answer data
                return jsonify({
                    'id': answer.id,
                    'student_id': answer.student_id,
                    'filename': answer.filename,
                    'comparison_score': answer.score,
                    'answer_url': f'/uploads/answers/{answer.filename}'
                }), 200
            else:
                return jsonify({'error': 'Answer not found for this student and exam'}), 404
        
        # 5. If no email is provided, return all answers (original behavior)
        else:
            answers = Answer.query.filter_by(exam_id=exam_id).all()
            return jsonify([
                {
                    'id': a.id,
                    'student_id': a.student_id,
                    'filename': a.filename,
                    'comparison_score': a.score,
                    'answer_url': f'/uploads/answers/{a.filename}'
                } for a in answers
            ])


@app.route('/api/answers/<int:answer_id>/compare', methods=['GET'])
def compare_answer_route(answer_id):
    try:
        answer = Answer.query.get_or_404(answer_id)
        exam = Exam.query.get_or_404(answer.exam_id)

        exam_path = os.path.join(app.config['EXAMS_UPLOAD_FOLDER'], exam.filename)
        answer_path = os.path.join(app.config['ANSWERS_UPLOAD_FOLDER'], answer.filename)

        similarity, diff_filename = compare_drawings_with_visuals(exam_path, answer_path)
        
        # 🚨 FIX: Cast NumPy float before saving
        answer.score = float(similarity) 
        db.session.commit()

        return jsonify({
            "answer_id": answer_id,
            "similarity_score": similarity,
            "diff_image_url": f'/uploads/answers/{diff_filename}'
        })

    except Exception as e:
        return jsonify({'error': f"Comparison failed: {str(e)}"}), 500


@app.route('/api/students/exams', methods=['GET'])
def get_student_exams():
    """Gets all exams for a student, identified by email query parameter."""
    student_email = request.args.get('email')
    
    if not student_email:
        return jsonify({"error": "Email query parameter is required"}), 400

    student = User.query.filter_by(email=student_email).first()
    
    if not student:
        return jsonify({"error": f"Student with email {student_email} not found"}), 404

    if student.role != 'student':
        return jsonify({"error": "User is not a student"}), 400
        
    registrations = Registration.query.filter_by(student_id=student.id).all()
    course_ids = [r.course_id for r in registrations]

    exams = Exam.query.filter(Exam.course_id.in_(course_ids)).all()

    return jsonify([
        {
            'exam_id': exam.id,
            'course_id': exam.course_id,
            'filename': exam.filename,
            'url': f'/uploads/exams/{exam.filename}'
        } for exam in exams
    ])


@app.route('/api/exams/<int:exam_id>', methods=['GET'])
def get_exam(exam_id):
    exam = Exam.query.get_or_404(exam_id)

    return jsonify({
        'id': exam.id,
        'course_id': exam.course_id,
        'filename': exam.filename,
        'url': f'/uploads/exams/{exam.filename}'
    })


@app.route('/api/courses/<int:course_id>/students', methods=['GET'])
def get_course_students(course_id):
    """Retrieves all registered students for a course and their scores."""
    course = Course.query.get_or_404(course_id)
    email_filter = request.args.get('email', None)
    exam_ids = [exam.id for exam in course.exams]
    
    # Efficiently Fetch Students (with optional email filter)
    students_query = db.session.query(User).join(Registration).filter(
        Registration.course_id == course.id,
        User.role == 'student'
    )
    
    if email_filter:
        students_query = students_query.filter(User.email.ilike(f'%{email_filter}%'))

    students = students_query.all()
    student_ids = [s.id for s in students]

    # Fetch All Relevant Answers
    answers = Answer.query.filter(
        Answer.student_id.in_(student_ids),
        Answer.exam_id.in_(exam_ids)
    ).all()
    
    # Map answers for easy lookup: (student_id, exam_id) -> score
    answer_map = collections.defaultdict(lambda: 'Not submitted')
    for a in answers:
        answer_map[(a.student_id, a.exam_id)] = a.score

    # Build the Final Result Structure
    result = []
    for student in students:
        exam_scores = []
        for exam_id in exam_ids:
            exam_scores.append({
                'exam_id': exam_id,
                'score': answer_map[(student.id, exam_id)]
            })
        
        result.append({
            'id': student.id,
            'email': student.email,
            'name': student.name,
            'answers': exam_scores
        })

    return jsonify(result)


@app.route('/api/exams/<int:exam_id>/students-scores', methods=['GET'])
def get_exam_student_scores(exam_id):
    exam = Exam.query.get_or_404(exam_id)
    course = Course.query.get_or_404(exam.course_id)

    # Get all students registered to the course
    registrations = Registration.query.filter_by(course_id=course.id).all()
    student_ids = [r.student_id for r in registrations]

    # Get all answers for this exam by those students
    answers = Answer.query.filter(
        Answer.exam_id == exam.id,
        Answer.student_id.in_(student_ids)
    ).all()

    # Prepare mapping: student_id -> score
    scores = collections.defaultdict(lambda: 'Not submitted')
    for a in answers:
        scores[a.student_id] = a.score

    results = []
    for student_id in student_ids:
        student = User.query.get(student_id)
        if student and student.role == 'student': 
            results.append({
                'student_id': student.id,
                'student_email': student.email,
                'student_name': student.name,
                'score': scores[student.id]
            })

    return jsonify(results)


# --- Serving Static Files ---

@app.route(f'/{BASE_UPLOAD_DIR}/<folder>/<filename>')
def serve_uploaded_file(folder, filename):
    """Serves files from any of the configured upload folders."""
    if folder == 'exams':
        upload_dir = app.config['EXAMS_UPLOAD_FOLDER']
    elif folder == 'answers':
        upload_dir = app.config['ANSWERS_UPLOAD_FOLDER']
    elif folder == 'questions':
        upload_dir = app.config['QUESTIONS_UPLOAD_FOLDER']
    else:
        return jsonify({'error': 'Invalid upload folder specified'}), 404
        
    return send_from_directory(upload_dir, filename)


if __name__ == '__main__':
    with app.app_context():
        # This will create tables for all models defined above if they don't exist
        db.create_all()  
    app.run(port=5000, debug=True)