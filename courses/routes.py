# courses/routes.py
from flask import Blueprint, request, jsonify
from werkzeug.utils import secure_filename
from models import db, Course
import os

courses_bp = Blueprint('courses', __name__, url_prefix='/api/courses')

@courses_bp.route('', methods=['POST'])
def create_course():
    data = request.form  # For form-data (e.g., used when submitting a file)
    title = data.get('title')
    description = data.get('description')
    user_id = data.get('user_id')

    image = request.files.get('image')  # File upload
    image_filename = None
    if image:
        os.makedirs('static/uploads', exist_ok=True)
        image_filename = secure_filename(image.filename)
        image.save(os.path.join('static/uploads', image_filename))

    course = Course(
        title=title,
        description=description,
        image=image_filename,
        instructor_id=user_id
    )
    db.session.add(course)
    db.session.commit()

    return jsonify({'message': 'Course created', 'course_id': course.id}), 201


@courses_bp.route('', methods=['GET'])
def get_courses():
    courses = Course.query.all()
    return jsonify([{
        'id': c.id,
        'title': c.title,
        'description': c.description,
        'image': c.image,
        'instructor_id': c.instructor_id
    } for c in courses])
