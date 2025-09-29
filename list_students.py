from app import app, db
from models import User

with app.app_context():
    students = User.query.filter_by(role='student').all()
    for s in students:
        print(f"{s.id}: {s.email}")
