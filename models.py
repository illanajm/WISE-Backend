from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

class User(db.Model):
    __tablename__ = 'user'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), unique=True, nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password = db.Column(db.String(150), nullable=False)
    role = db.Column(db.String(50), nullable=False)  # 'student' or 'instructor'

    # For students
    registrations = db.relationship('Registration', back_populates='student', cascade='all, delete-orphan')

class Course(db.Model):
    __tablename__ = 'course'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text)
    image = db.Column(db.String(255))
    instructor_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

    instructor = db.relationship('User', foreign_keys=[instructor_id])
    registrations = db.relationship('Registration', back_populates='course', cascade='all, delete-orphan')

class Registration(db.Model):
    __tablename__ = 'registration'
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    course_id = db.Column(db.Integer, db.ForeignKey('course.id'), nullable=False)

    student = db.relationship('User', back_populates='registrations')
    course = db.relationship('Course', back_populates='registrations')

class Exam(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer, db.ForeignKey('course.id'), nullable=False)
    filename = db.Column(db.String(255), nullable=False)

    course = db.relationship('Course', backref=db.backref('exams', lazy=True))

class Answer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_id = db.Column(db.Integer, db.ForeignKey('exam.id'), nullable=False)
    student_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    filename = db.Column(db.String(255))
    score = db.Column(db.Float)  # Add this if missing

    # id = db.Column(db.Integer, primary_key=True)
    # exam_id = db.Column(db.Integer, db.ForeignKey('exam.id'), nullable=False)
    # student_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    # student_email = db.Column(db.String(150), nullable=True)  # ✅ Add this line
    # filename = db.Column(db.String(255), nullable=False)
    # score = db.Column(db.Float)

