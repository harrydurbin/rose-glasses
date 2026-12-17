import os
from datetime import date
from flask import Flask, jsonify, render_template, request
from flask_login import (
    LoginManager,
    UserMixin,
    current_user,
    login_required,
    login_user,
    logout_user,
)
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-change-this-in-production")
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get("DATABASE_URL", "sqlite:///rose_colored_glasses.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)


# --- Database Models ---
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    predictions = db.relationship("Prediction", backref="user", lazy=True, cascade="all, delete-orphan")


class Prediction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    event_text = db.Column(db.String(300), nullable=False)
    sentiment = db.Column(db.String(16), nullable=False)  # "positive" or "negative"
    probability = db.Column(db.Integer, nullable=False)   # 0..100
    event_date = db.Column(db.String(20), nullable=False)
    outcome = db.Column(db.String(16), nullable=False, default="pending")  # "pending", "yes", "no"

    def to_dict(self):
        return {
            "id": self.id,
            "text": self.event_text,
            "sentiment": self.sentiment,
            "prob": self.probability,
            "date": self.event_date,
            "outcome": self.outcome,
        }


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


with app.app_context():
    db.create_all()


# --- Page Route ---
@app.route("/")
def home():
    return render_template("index.html")


# --- Auth API ---
@app.route("/api/me")
def api_me():
    if current_user.is_authenticated:
        return jsonify({"authenticated": True, "email": current_user.email})
    return jsonify({"authenticated": False, "email": None})


@app.route("/api/signup", methods=["POST"])
def api_signup():
    data = request.get_json() or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if not email or len(password) < 6:
        return jsonify({"error": "Valid email and password (6+ chars) required."}), 400
    if User.query.filter_by(email=email).first():
        return jsonify({"error": "An account with that email already exists."}), 409

    user = User(email=email, password_hash=generate_password_hash(password))
    db.session.add(user)
    db.session.commit()
    login_user(user)
    return jsonify({"email": user.email}), 201


@app.route("/api/login", methods=["POST"])
def api_login():
    data = request.get_json() or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    user = User.query.filter_by(email=email).first()
    if not user or not check_password_hash(user.password_hash, password):
        return jsonify({"error": "Invalid email or password."}), 401

    login_user(user)
    return jsonify({"email": user.email})


@app.route("/api/logout", methods=["POST"])
@login_required
def api_logout():
    logout_user()
    return jsonify({"ok": True})


# --- Predictions API ---
@app.route("/api/predictions", methods=["GET"])
@login_required
def get_predictions():
    rows = (
        Prediction.query.filter_by(user_id=current_user.id)
        .order_by(Prediction.event_date.asc(), Prediction.id.asc())
        .all()
    )
    return jsonify([r.to_dict() for r in rows])


@app.route("/api/predictions", methods=["POST"])
@login_required
def create_prediction():
    data = request.get_json() or {}
    text = (data.get("text") or "").strip()
    sentiment = data.get("sentiment") if data.get("sentiment") in ("positive", "negative") else "positive"
    prob = max(0, min(100, int(data.get("prob", 50))))
    ev_date = data.get("date") or date.today().isoformat()
    outcome = data.get("outcome") if data.get("outcome") in ("pending", "yes", "no") else "pending"

    if not text:
        return jsonify({"error": "Event text is required."}), 400

    pred = Prediction(
        user_id=current_user.id,
        event_text=text,
        sentiment=sentiment,
        probability=prob,
        event_date=ev_date,
        outcome=outcome,
    )
    db.session.add(pred)
    db.session.commit()
    return jsonify(pred.to_dict()), 201


@app.route("/api/predictions/<int:pred_id>", methods=["PATCH"])
@login_required
def update_prediction(pred_id):
    pred = Prediction.query.filter_by(id=pred_id, user_id=current_user.id).first_or_404()
    data = request.get_json() or {}
    if data.get("outcome") in ("pending", "yes", "no"):
        pred.outcome = data["outcome"]
        db.session.commit()
    return jsonify(pred.to_dict())


@app.route("/api/predictions/<int:pred_id>", methods=["DELETE"])
@login_required
def delete_prediction(pred_id):
    pred = Prediction.query.filter_by(id=pred_id, user_id=current_user.id).first_or_404()
    db.session.delete(pred)
    db.session.commit()
    return jsonify({"ok": True})


@app.route("/api/predictions/clear", methods=["DELETE"])
@login_required
def clear_predictions():
    Prediction.query.filter_by(user_id=current_user.id).delete()
    db.session.commit()
    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(debug=True)