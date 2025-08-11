from flask import Blueprint, request, jsonify

courses = Blueprint('courses', __name__)

@courses.route('/api/courses', methods=['POST'])
def create_course():
    data = request.json
    title = data.get('title')
    description = data.get('description')
    instructor_id = data.get('instructor_id')  # or use token/session if needed

    # TODO: Store in DB
    return jsonify({
        "status": "success",
        "message": f"Course '{title}' created",
        "data": {
            "title": title,
            "description": description,
            "instructor_id": instructor_id
        }
    }), 201
