from flask import Flask, request, jsonify, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from models import db, User, Course, Registration, Exam, Answer
from flask_cors import CORS
import cv2
from skimage.metrics import structural_similarity
import os
from PIL import Image
import numpy as np

# Create upload directories if not exist
os.makedirs('uploads/questions', exist_ok=True)
os.makedirs('uploads/exams', exist_ok=True)
os.makedirs('uploads/answers', exist_ok=True)

UPLOAD_FOLDER = 'uploads/answers'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}

app = Flask(__name__)

CORS(app)

# Config
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///users.db'
app.config['SECRET_KEY'] = 'secretkey'
app.config['UPLOAD_FOLDER'] = 'uploads/exams'
app.config['ALLOWED_EXTENSIONS'] = {'jpg', 'jpeg', 'png', 'gif'}
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['EXAMS_UPLOAD_FOLDER'] = 'uploads/exams'
app.config['ANSWERS_UPLOAD_FOLDER'] = 'uploads/answers'
app.config['QUESTIONS_UPLOAD_FOLDER'] = 'uploads/questions'

# Initialize DB & Migrations
db.init_app(app)
migrate = Migrate(app, db)

# === Models === (User, Course are imported from models.py)

class Question(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(255), nullable=False)
    uploaded_by = db.Column(db.String(150))  # optional: instructor email/ID

# === Routes ===

@app.route('/api/register', methods=['POST'])
def register():
    data = request.json
    # Check if the user already exists
    if User.query.filter_by(email=data['email']).first():
        return jsonify({'message': 'Email already exists'}), 409

    # Ensure the role is provided and is either 'student' or 'instructor'
    role = data.get('role')
    if role not in ['student', 'instructor']:
        return jsonify({'message': 'Invalid role provided'}), 400

    # Hash the password before storing it
    hashed_pw = generate_password_hash(data['password'])

    # Create the new user
    new_user = User(
        email=data['email'], 
        password=hashed_pw, 
        role=role  # Correctly set the role based on the request
    )

    db.session.add(new_user)
    db.session.commit()

    return jsonify({'message': 'Registered successfully'}), 201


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

@app.route('/api/courses', methods=['POST'])
def create_course():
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
    db.session.add(course)
    db.session.commit()

    return jsonify({"message": "Course created", "course_id": course.id}), 201


@app.route('/api/courses', methods=['GET'])
def get_courses():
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

@app.route('/api/courses/<int:course_id>/register', methods=['POST'])
def register_course(course_id):
    student_id = request.json.get('student_id')
    student = User.query.get_or_404(student_id)
    print(f"Student ID: {student.id}, Role: {student.role}")  # Debugging line
    course = Course.query.get_or_404(course_id)

    if student.role != 'student':
        return jsonify({'message': 'Only students can register for courses'}), 403

    # Check if already registered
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



@app.route('/api/student/<int:student_id>/courses', methods=['GET'])
def get_student_courses(student_id):
    student = User.query.get_or_404(student_id)

    if student.role != 'student':
        return jsonify({'message': 'Only students have registered courses'}), 403

    courses = [r.course for r in student.registrations]

    return jsonify([
        {
            'id': course.id,
            'title': course.title,
            'description': course.description
        }
        for course in courses
    ])

@app.route('/api/courses', methods=['GET'])
def get_all_courses():
    student_id = request.args.get('student_id')  # Optional

    if student_id:
        registered_ids = db.session.query(Registration.course_id).filter_by(student_id=student_id).all()
        registered_ids = [c[0] for c in registered_ids]
        courses = Course.query.filter(~Course.id.in_(registered_ids)).all()
    else:
        courses = Course.query.all()

    return jsonify([
        {
            'id': course.id,
            'title': course.title,
            'description': course.description
        }
        for course in courses
    ])

@app.route('/api/courses/<int:course_id>', methods=['GET'])
def get_course(course_id):
    course = Course.query.get(course_id)
    if not course:
        return jsonify({'error': 'Course not found'}), 404
    return jsonify({
        'id': course.id,
        'title': course.title,
        'description': course.description,
        'instructor_id': course.instructor_id,
        # add other fields if needed
    })


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']

# Serve exam image files
@app.route('/uploads/exams/<filename>')
def serve_exam_image(filename):
    # return send_from_directory(app.config['UPLOAD_FOLDER'], filename)
    return send_from_directory(app.config['EXAMS_UPLOAD_FOLDER'], filename)


@app.route('/api/courses/<int:course_id>/exams', methods=['GET', 'POST'])
def exams(course_id):
    course = Course.query.get_or_404(course_id)

    exam_upload_folder = os.path.join('uploads', 'exams')  # ✅ FIXED HERE
    os.makedirs(exam_upload_folder, exist_ok=True)

    if request.method == 'POST':
        if 'file' not in request.files:
            return jsonify({'error': 'No file part'}), 400

        file = request.files['file']

        if file.filename == '' or not allowed_file(file.filename):
            return jsonify({'error': 'Invalid file'}), 400

        filename = secure_filename(file.filename)
        # filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        filepath = os.path.join(app.config['EXAMS_UPLOAD_FOLDER'], filename)

        # Optional: rename file if exists
        if os.path.exists(filepath):
            base, ext = os.path.splitext(filename)
            counter = 1
            while os.path.exists(filepath):
                filename = f"{base}_{counter}{ext}"
                filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                counter += 1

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
        if not student_email:
            return jsonify({'error': 'Email is required'}), 400

        student = User.query.filter_by(email=student_email).first()
        if not student or student.role != 'student':
            return jsonify({'error': 'Student not found or invalid'}), 404

        if 'file' not in request.files:
            return jsonify({'error': 'No file part'}), 400

        file = request.files['file']
        if file.filename == '' or not allowed_file(file.filename):
            return jsonify({'error': 'Invalid file'}), 400

        filename = secure_filename(file.filename)
        save_path = os.path.join(app.config['ANSWERS_UPLOAD_FOLDER'], filename)
        file.save(save_path)

        try:
            exam_path = os.path.join('uploads/exams', exam.filename)
            similarity, diff_image_path = compare_drawings_with_visuals(exam_path, save_path)
        except Exception as e:
            return jsonify({'error': f'Failed to compare images: {str(e)}'}), 500

        answer = Answer(
            exam_id=exam_id,
            student_id=student.id,
            filename=filename,
            score=similarity
        )
        db.session.add(answer)
        db.session.commit()

        return jsonify({
            'message': 'Answer uploaded and compared',
            'id': answer.id,
            'score': similarity,
            'diff_image': diff_image_path  # Optional: URL or path to difference visualization
        }), 201

    # GET answers for exam
    answers = Answer.query.filter_by(exam_id=exam_id).all()
    return jsonify([
        {
            'id': a.id,
            'student_id': a.student_id,
            'filename': a.filename,
            'comparison_score': a.score
        } for a in answers
    ])

def compare_drawings_with_visuals(exam_path, answer_path, min_contour_area=40):
    # Load images in grayscale using PIL
    img_exam = Image.open(exam_path).convert('L')
    img_answer = Image.open(answer_path).convert('L')

    # Resize answer image to exam size (using PIL resize)
    if img_answer.size != img_exam.size:
        img_answer = img_answer.resize(img_exam.size)

    # Convert PIL images to NumPy arrays (grayscale)
    arr_exam = np.array(img_exam)
    arr_answer = np.array(img_answer)

    # Compute SSIM and diff
    score, diff = structural_similarity(arr_exam, arr_answer, full=True)
    score_percent = round(score * 100, 2)

    # Convert diff to uint8 image (0-255)
    diff_img = (diff * 255).astype(np.uint8)

    # Threshold the diff image (invert binary + OTSU)
    _, thresh = cv2.threshold(diff_img, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)

    # Find contours on threshold image
    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    # To draw rectangles, convert arr_answer to BGR color
    arr_answer_color = cv2.cvtColor(arr_answer, cv2.COLOR_GRAY2BGR)

    for c in contours:
        if cv2.contourArea(c) > min_contour_area:
            x, y, w, h = cv2.boundingRect(c)
            cv2.rectangle(arr_answer_color, (x, y), (x + w, y + h), (36, 255, 12), 2)

    # Save output image with rectangles (converted back to PIL or save with OpenCV)
    diff_filename = f"diff_{os.path.basename(answer_path)}"
    diff_save_path = os.path.join(app.config['ANSWERS_UPLOAD_FOLDER'], diff_filename)
    cv2.imwrite(diff_save_path, arr_answer_color)

    return score_percent, diff_filename

@app.route('/api/answers/<int:answer_id>/compare', methods=['GET'])
def compare_answer_route(answer_id):
    try:
        # Query Answer and Exam from DB
        answer = Answer.query.get_or_404(answer_id)
        exam = Exam.query.get_or_404(answer.exam_id)

        # Build full paths
        exam_path = os.path.join(app.config['EXAMS_UPLOAD_FOLDER'], exam.filename)
        answer_path = os.path.join(app.config['ANSWERS_UPLOAD_FOLDER'], answer.filename)

        # Load images as grayscale
        img_exam = Image.open(exam_path).convert('L')
        img_answer = Image.open(answer_path).convert('L')

        # Resize answer image if needed
        if img_answer.size != img_exam.size:
            img_answer = img_answer.resize(img_exam.size)

        # Convert to numpy arrays
        arr_exam = np.array(img_exam)
        arr_answer = np.array(img_answer)

        # SSIM comparison
        score, diff = structural_similarity(arr_exam, arr_answer, full=True)
        score_percent = round(score * 100, 2)

        # Save diff image with contours
        diff_img = (diff * 255).astype(np.uint8)
        _, thresh = cv2.threshold(diff_img, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        arr_answer_color = cv2.cvtColor(arr_answer, cv2.COLOR_GRAY2BGR)

        min_contour_area = 40
        for c in contours:
            if cv2.contourArea(c) > min_contour_area:
                x, y, w, h = cv2.boundingRect(c)
                cv2.rectangle(arr_answer_color, (x, y), (x + w, y + h), (36, 255, 12), 2)

        # Save the visual diff image
        diff_filename = f"diff_{os.path.basename(answer.filename)}"
        diff_save_path = os.path.join(app.config['ANSWERS_UPLOAD_FOLDER'], diff_filename)
        cv2.imwrite(diff_save_path, arr_answer_color)

        return jsonify({
            "answer_id": answer_id,
            "similarity_score": score_percent,
            "diff_image": diff_filename
        })

    except Exception as e:
        return jsonify({'error': f"Comparison failed: {str(e)}"}), 500


@app.route('/api/students/<int:student_id>/exams', methods=['GET'])
def get_student_exams(student_id):
    student = User.query.get_or_404(student_id)
    if student.role != 'student':
        return jsonify({"error": "User is not a student"}), 400
    
    # Get registered courses
    registrations = Registration.query.filter_by(student_id=student_id).all()
    course_ids = [r.course_id for r in registrations]

    exams = Exam.query.filter(Exam.course_id.in_(course_ids)).all()

    return jsonify([
        {
            'exam_id': exam.id,
            'course_id': exam.course_id,
            'filename': exam.filename
        } for exam in exams
    ])

@app.route('/uploads/exams/<filename>')
def uploaded_exam(filename):
    return send_from_directory('uploads/exams', filename)


@app.route('/api/exams/<int:exam_id>', methods=['GET'])
def get_exam(exam_id):
    exam = Exam.query.get(exam_id)
    if exam is None:
        return jsonify({'error': 'Exam not found'}), 404

    return jsonify({
        'id': exam.id,
        'course_id': exam.course_id,
        'filename': exam.filename,
    })



def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route('/api/exams/<int:exam_id>/answers', methods=['POST'])
def upload_answer(exam_id):
    email = request.form.get('email')
    answer_file = request.files.get('answer_image')

    if not email or not answer_file:
        return jsonify({'error': 'Missing required fields'}), 400

    student = User.query.filter_by(email=email).first()

    if not student or student.role != 'student':
        return jsonify({'error': 'Invalid email or not a student'}), 400

    filename = secure_filename(answer_file.filename)
    upload_dir = os.path.join('uploads', 'answers')
    os.makedirs(upload_dir, exist_ok=True)
    # save_path = os.path.join(upload_dir, filename)
    save_path = os.path.join(app.config['ANSWERS_UPLOAD_FOLDER'], filename)

    answer_file.save(save_path)

    # Load exam image
    exam = Exam.query.get_or_404(exam_id)
    exam_path = os.path.join('uploads', 'exams', exam.filename)

    try:
        # img_exam = Image.open(exam_path).convert('L').resize((256, 256))
        # img_answer = Image.open(save_path).convert('L').resize((256, 256))

        # arr_exam = np.array(img_exam).astype('float')
        # arr_answer = np.array(img_answer).astype('float')

        # mse = np.mean((arr_exam - arr_answer) ** 2)
        # max_mse = 10000  # You can tune this max value for scaling
        # similarity = max(0, 100 - (mse / max_mse * 100))  # Score from 0 to 100

        # Load and preprocess
        img_exam = Image.open(exam_path).convert('L').resize((256, 256))
        img_answer = Image.open(save_path).convert('L').resize((256, 256))

        # Convert to NumPy arrays
        arr_exam = np.array(img_exam).astype('float32') / 255.0
        arr_answer = np.array(img_answer).astype('float32') / 255.0

        # Step 1: Create masks to ignore background
        threshold = 240  # adjust if needed depending on paper color
        mask_exam = arr_exam < threshold
        mask_answer = arr_answer < threshold

        # Step 2: Combine both masks to only compare drawn pixels
        combined_mask = mask_exam & mask_answer  # include any drawn pixel

        # Step 3: Apply the mask to arrays
        arr_exam_masked = arr_exam[combined_mask]
        arr_answer_masked = arr_answer[combined_mask]

        # Step 4: Compute MSE only on non-background pixels
        if arr_exam_masked.size > 0 and arr_answer_masked.size > 0:
            mse = np.mean((arr_exam_masked - arr_answer_masked) ** 2)
        else:
            mse = 10000  # assign a high error if drawings are completely missing

        # Step 5: Convert MSE to similarity score
        max_mse = 10000  # scale this based on your needs
        similarity = max(0, 100 - (mse / max_mse * 100))  # Score from 0 to 100

        print(f"Similarity (drawings only): {similarity:.2f}%")

    except Exception as e:
        return jsonify({'error': 'Error processing images', 'details': str(e)}), 500

    # Save answer record with score
    answer = Answer(
        exam_id=exam_id,
        student_id=student.id,
        filename=filename,
        score=similarity
    )
    db.session.add(answer)
    db.session.commit()

    return jsonify({'message': 'Answer submitted successfully', 'id': answer.id, 'score': similarity}), 201

@app.route('/api/courses/<int:course_id>/students', methods=['GET'])
def get_course_students(course_id):
    course = Course.query.get_or_404(course_id)

    # Optional query param to filter by email
    email_filter = request.args.get('email', None)

    # Get all exams for this course
    exam_ids = [exam.id for exam in course.exams]

    # Get all students registered in this course who have role 'student'
    registrations = Registration.query.filter_by(course_id=course.id).all()

    # Filter students by email if email_filter is provided
    students = []
    for reg in registrations:
        student = User.query.get(reg.student_id)
        if student.role != 'student':
            continue
        if email_filter:
            if email_filter.lower() not in student.email.lower():
                continue
        students.append(student)

    result = []
    for student in students:
        # Get all answers by this student for exams in this course
        answers = Answer.query.filter(
            Answer.student_id == student.id,
            Answer.exam_id.in_(exam_ids)
        ).all()

        # Prepare the exam scores list
        exam_scores = [
            {
                'exam_id': answer.exam_id,
                'score': answer.score
            }
            for answer in answers
        ]

        result.append({
            'id': student.id,
            'email': student.email,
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
    scores = {a.student_id: a.score for a in answers}

    results = []
    for student_id in student_ids:
        student = User.query.get(student_id)
        results.append({
            'student_id': student.id,
            'student_name': student.email,  # Replace with student.name if you have a name column
            'score': scores.get(student.id, 'Not submitted')
        })

    return jsonify(results)




# Run the app
if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(port=5000, debug=True)
