"""Database models for Vision IIT Foundation School, Student Records, and Fees."""

from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()


class Admin(db.Model):
    """Single administrator account for managing site content and records."""

    __tablename__ = "admin"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)

    def set_password(self, password: str) -> None:
        """Hash and store the admin password securely."""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        """Verify a plaintext password against the stored hash."""
        return check_password_hash(self.password_hash, password)


class Principal(db.Model):
    """Principal profile and welcome message shown on the public homepage."""

    __tablename__ = "principal"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    message = db.Column(db.Text, nullable=False)
    photo = db.Column(db.String(255), nullable=True)


class Faculty(db.Model):
    """Teaching faculty member record (also supports Class Teacher portal login)."""

    __tablename__ = "faculty"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    years_experience = db.Column(db.Integer, nullable=False, default=1)
    subject = db.Column(db.String(120), nullable=False)
    mobile = db.Column(db.String(15), unique=True, nullable=True, index=True)
    teaching_level = db.Column(db.String(20), nullable=False, default="primary")
    password_hash = db.Column(db.String(256), nullable=True)
    must_change_password = db.Column(db.Boolean, nullable=False, default=False)
    photo = db.Column(db.String(255), nullable=True)

    def set_password(self, password: str) -> None:
        """Hash and store the faculty login password securely."""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        """Verify a plaintext password against the stored faculty hash."""
        if not self.password_hash:
            return False
        return check_password_hash(self.password_hash, password)


class Topper(db.Model):
    """Academic topper record filtered by class and year."""

    __tablename__ = "topper"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    class_name = db.Column(db.String(40), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, index=True)
    section = db.Column(db.String(20), nullable=False)
    roll_number = db.Column(db.String(40), nullable=False)
    marks = db.Column(db.Float, nullable=False)
    photo = db.Column(db.String(255), nullable=True)


class Event(db.Model):
    """School event or announcement displayed in the timeline."""

    __tablename__ = "event"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(160), nullable=False)
    event_date = db.Column(db.Date, nullable=False, index=True)
    description = db.Column(db.Text, nullable=False)
    image = db.Column(db.String(255), nullable=True)


class GalleryImage(db.Model):
    """Photo in the public school gallery."""

    __tablename__ = "gallery_image"

    id = db.Column(db.Integer, primary_key=True)
    image = db.Column(db.String(255), nullable=False)
    caption = db.Column(db.String(200), nullable=False, default="")
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class Message(db.Model):
    """Contact form submission saved for admin review."""

    __tablename__ = "message"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(160), nullable=False)
    phone = db.Column(db.String(30), nullable=False, default="")
    message = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class SiteSettings(db.Model):
    """Key-value configuration for editable school copy, hero text, and contacts."""

    __tablename__ = "site_settings"

    key = db.Column(db.String(80), primary_key=True)
    value = db.Column(db.Text, nullable=False, default="")

    @classmethod
    def get_all_dict(cls) -> dict[str, str]:
        """Return all settings as a plain dictionary."""
        return {row.key: row.value for row in cls.query.all()}

    @classmethod
    def set_value(cls, key: str, value: str) -> None:
        """Create or update a setting value in the current session."""
        setting = db.session.get(cls, key)
        if setting is None:
            setting = cls(key=key, value=value)
            db.session.add(setting)
        else:
            setting.value = value


# ---------------------------------------------------------------------------
# Academic Structure, Student Records, Fees Management & Audit Log Models
# ---------------------------------------------------------------------------


class AcademicYear(db.Model):
    """School academic session such as 2026-27; one year is marked current."""

    __tablename__ = "academic_year"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(20), unique=True, nullable=False)
    is_current = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class ClassLevel(db.Model):
    """Grade/class level such as LKG, UKG, 1..10 ordered by sort_order."""

    __tablename__ = "class_level"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(30), unique=True, nullable=False)
    sort_order = db.Column(db.Integer, nullable=False, default=1, index=True)

    sections = db.relationship(
        "Section",
        backref="class_level",
        lazy=True,
        cascade="all, delete-orphan",
        order_by="Section.name.asc()",
    )


class Section(db.Model):
    """Class section (A, B, C, etc.) belonging to a ClassLevel."""

    __tablename__ = "section"
    __table_args__ = (
        db.UniqueConstraint("class_level_id", "name", name="uq_class_section"),
    )

    id = db.Column(db.Integer, primary_key=True)
    class_level_id = db.Column(
        db.Integer, db.ForeignKey("class_level.id"), nullable=False, index=True
    )
    name = db.Column(db.String(20), nullable=False)


class TransportStop(db.Model):
    """Bus stop and fee for a specific academic year."""

    __tablename__ = "transport_stop"
    __table_args__ = (
        db.UniqueConstraint("academic_year_id", "name", name="uq_year_stop"),
    )

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    academic_year_id = db.Column(
        db.Integer, db.ForeignKey("academic_year.id"), nullable=False, index=True
    )
    amount = db.Column(db.Float, nullable=False, default=0.0)

    academic_year = db.relationship("AcademicYear", backref="transport_stops")


class Student(db.Model):
    """Permanent master student record; never deleted and admission_no never reused."""

    __tablename__ = "student"

    id = db.Column(db.Integer, primary_key=True)
    admission_no = db.Column(db.String(20), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False, index=True)
    father_name = db.Column(db.String(120), nullable=False)
    mother_name = db.Column(db.String(120), nullable=False)
    date_of_birth = db.Column(db.Date, nullable=False)
    gender = db.Column(db.String(20), nullable=False)
    mobile = db.Column(db.String(15), nullable=False, index=True)
    address = db.Column(db.Text, nullable=False)
    photo = db.Column(db.String(255), nullable=True)
    status = db.Column(db.String(20), nullable=False, default="active", index=True)
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    enrollments = db.relationship(
        "Enrollment",
        backref="student",
        lazy=True,
        order_by="Enrollment.academic_year_id.desc(), Enrollment.id.desc()",
    )
    charges = db.relationship("Charge", backref="student", lazy=True)
    concessions = db.relationship("Concession", backref="student", lazy=True)
    payments = db.relationship(
        "Payment",
        backref="student",
        lazy=True,
        order_by="Payment.payment_date.desc(), Payment.id.desc()",
    )


class Enrollment(db.Model):
    """Per-academic-year enrollment linking a student to a class and section."""

    __tablename__ = "enrollment"
    __table_args__ = (
        db.UniqueConstraint("student_id", "academic_year_id", name="uq_student_year"),
    )

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("student.id"), nullable=False, index=True
    )
    academic_year_id = db.Column(
        db.Integer, db.ForeignKey("academic_year.id"), nullable=False, index=True
    )
    class_level_id = db.Column(
        db.Integer, db.ForeignKey("class_level.id"), nullable=False, index=True
    )
    section_id = db.Column(
        db.Integer, db.ForeignKey("section.id"), nullable=False, index=True
    )
    class_roll_no = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="active", index=True)
    admission_type = db.Column(db.String(20), nullable=False, default="new")
    joined_on = db.Column(db.Date, nullable=False)
    left_on = db.Column(db.Date, nullable=True)
    leave_reason = db.Column(db.String(255), nullable=True)
    transport_stop_id = db.Column(
        db.Integer, db.ForeignKey("transport_stop.id"), nullable=True
    )

    academic_year = db.relationship("AcademicYear", backref="enrollments")
    class_level = db.relationship("ClassLevel", backref="enrollments")
    section = db.relationship("Section", backref="enrollments")
    transport_stop = db.relationship("TransportStop")


class FeeHead(db.Model):
    """Configurable fee category such as Admission, Tuition, Bus, or Previous Year Dues."""

    __tablename__ = "fee_head"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    is_one_time = db.Column(db.Boolean, nullable=False, default=False)
    applies_to = db.Column(db.String(20), nullable=False, default="all")
    is_optional = db.Column(db.Boolean, nullable=False, default=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)


class FeeStructure(db.Model):
    """Configured fee amount per academic year, class level, and fee head."""

    __tablename__ = "fee_structure"
    __table_args__ = (
        db.UniqueConstraint(
            "academic_year_id", "class_level_id", "fee_head_id", name="uq_fee_struct"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    academic_year_id = db.Column(
        db.Integer, db.ForeignKey("academic_year.id"), nullable=False, index=True
    )
    class_level_id = db.Column(
        db.Integer, db.ForeignKey("class_level.id"), nullable=False, index=True
    )
    fee_head_id = db.Column(
        db.Integer, db.ForeignKey("fee_head.id"), nullable=False, index=True
    )
    amount = db.Column(db.Float, nullable=False, default=0.0)

    academic_year = db.relationship("AcademicYear")
    class_level = db.relationship("ClassLevel")
    fee_head = db.relationship("FeeHead")


class Charge(db.Model):
    """Snapshot fee charge assigned to a student enrollment (unaffected by later fee edits)."""

    __tablename__ = "charge"

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("student.id"), nullable=False, index=True
    )
    enrollment_id = db.Column(
        db.Integer, db.ForeignKey("enrollment.id"), nullable=False, index=True
    )
    academic_year_id = db.Column(
        db.Integer, db.ForeignKey("academic_year.id"), nullable=False, index=True
    )
    fee_head_id = db.Column(
        db.Integer, db.ForeignKey("fee_head.id"), nullable=False, index=True
    )
    description = db.Column(db.String(140), nullable=False)
    amount = db.Column(db.Float, nullable=False, default=0.0)
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    enrollment = db.relationship("Enrollment", backref="charges")
    academic_year = db.relationship("AcademicYear")
    fee_head = db.relationship("FeeHead")
    allocations = db.relationship("PaymentAllocation", backref="charge", lazy=True)


class Concession(db.Model):
    """Fixed or percentage fee discount on one charge or an entire enrollment account."""

    __tablename__ = "concession"

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("student.id"), nullable=False, index=True
    )
    enrollment_id = db.Column(
        db.Integer, db.ForeignKey("enrollment.id"), nullable=False, index=True
    )
    academic_year_id = db.Column(
        db.Integer, db.ForeignKey("academic_year.id"), nullable=False, index=True
    )
    charge_id = db.Column(
        db.Integer, db.ForeignKey("charge.id"), nullable=True, index=True
    )
    concession_type = db.Column(db.String(20), nullable=False, default="fixed")
    value = db.Column(db.Float, nullable=False, default=0.0)
    amount = db.Column(db.Float, nullable=False, default=0.0)
    reason = db.Column(db.String(255), nullable=False)
    added_by = db.Column(db.String(80), nullable=False)
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    enrollment = db.relationship("Enrollment", backref="concessions")
    charge = db.relationship("Charge", backref="concessions")


class Payment(db.Model):
    """Sequential fee payment receipt; cancelled receipts are never deleted."""

    __tablename__ = "payment"

    id = db.Column(db.Integer, primary_key=True)
    receipt_no = db.Column(db.Integer, unique=True, nullable=False, index=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("student.id"), nullable=False, index=True
    )
    enrollment_id = db.Column(
        db.Integer, db.ForeignKey("enrollment.id"), nullable=False, index=True
    )
    academic_year_id = db.Column(
        db.Integer, db.ForeignKey("academic_year.id"), nullable=False, index=True
    )
    payment_date = db.Column(db.Date, nullable=False, index=True)
    total_amount = db.Column(db.Float, nullable=False)
    payment_mode = db.Column(db.String(30), nullable=False)
    reference_no = db.Column(db.String(80), nullable=False, default="")
    remarks = db.Column(db.String(255), nullable=False, default="")
    is_cancelled = db.Column(db.Boolean, nullable=False, default=False, index=True)
    cancel_reason = db.Column(db.String(255), nullable=True)
    cancelled_by = db.Column(db.String(80), nullable=True)
    cancelled_at = db.Column(db.DateTime, nullable=True)
    received_by = db.Column(db.String(80), nullable=False, default="admin")
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    enrollment = db.relationship("Enrollment", backref="payments")
    academic_year = db.relationship("AcademicYear")
    allocations = db.relationship(
        "PaymentAllocation", backref="payment", lazy=True, cascade="all, delete-orphan"
    )


class PaymentAllocation(db.Model):
    """Portion of a payment applied toward a specific fee Charge."""

    __tablename__ = "payment_allocation"

    id = db.Column(db.Integer, primary_key=True)
    payment_id = db.Column(
        db.Integer, db.ForeignKey("payment.id"), nullable=False, index=True
    )
    charge_id = db.Column(
        db.Integer, db.ForeignKey("charge.id"), nullable=False, index=True
    )
    amount = db.Column(db.Float, nullable=False)


class ReceiptCounter(db.Model):
    """Transactional sequential counter table for receipt numbers and admission numbers."""

    __tablename__ = "receipt_counter"

    key = db.Column(db.String(40), primary_key=True)
    last_value = db.Column(db.Integer, nullable=False, default=0)


class AuditLog(db.Model):
    """Immutable log of changes across students, enrollments, fees, and payments."""

    __tablename__ = "audit_log"

    id = db.Column(db.Integer, primary_key=True)
    actor = db.Column(db.String(80), nullable=False, index=True)
    entity_type = db.Column(db.String(60), nullable=False, index=True)
    entity_id = db.Column(db.String(60), nullable=False)
    action = db.Column(db.String(60), nullable=False)
    old_value = db.Column(db.Text, nullable=False, default="")
    new_value = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), index=True
    )


class ClassTeacherAssignment(db.Model):
    """Maps one faculty member as Class Teacher for a specific section in an academic year."""

    __tablename__ = "class_teacher_assignment"
    __table_args__ = (
        db.UniqueConstraint("academic_year_id", "section_id", name="uq_ct_year_section"),
        db.UniqueConstraint("academic_year_id", "faculty_id", name="uq_ct_year_faculty"),
    )

    id = db.Column(db.Integer, primary_key=True)
    academic_year_id = db.Column(
        db.Integer, db.ForeignKey("academic_year.id"), nullable=False, index=True
    )
    section_id = db.Column(
        db.Integer, db.ForeignKey("section.id"), nullable=False, index=True
    )
    faculty_id = db.Column(
        db.Integer, db.ForeignKey("faculty.id"), nullable=False, index=True
    )
    assigned_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    academic_year = db.relationship("AcademicYear")
    section = db.relationship("Section")
    faculty = db.relationship("Faculty", backref="class_assignments")


class AttendanceRecord(db.Model):
    """Daily two-session (morning 1st period & post-lunch afternoon) attendance record."""

    __tablename__ = "attendance_record"
    __table_args__ = (
        db.UniqueConstraint(
            "academic_year_id",
            "student_id",
            "attendance_date",
            "session_slot",
            name="uq_attendance_slot",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    academic_year_id = db.Column(
        db.Integer, db.ForeignKey("academic_year.id"), nullable=False, index=True
    )
    section_id = db.Column(
        db.Integer, db.ForeignKey("section.id"), nullable=False, index=True
    )
    student_id = db.Column(
        db.Integer, db.ForeignKey("student.id"), nullable=False, index=True
    )
    enrollment_id = db.Column(
        db.Integer, db.ForeignKey("enrollment.id"), nullable=False, index=True
    )
    attendance_date = db.Column(db.Date, nullable=False, index=True)
    session_slot = db.Column(db.String(20), nullable=False)  # 'morning' or 'afternoon'
    status = db.Column(db.String(20), nullable=False, default="present")
    remarks = db.Column(db.String(120), nullable=False, default="")
    marked_by_faculty_id = db.Column(
        db.Integer, db.ForeignKey("faculty.id"), nullable=True
    )
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    student = db.relationship("Student")
    section = db.relationship("Section")
    marked_by = db.relationship("Faculty")


class TimetablePeriod(db.Model):
    """Daily school bell schedule slot (teaching periods and breaks)."""

    __tablename__ = "timetable_period"

    id = db.Column(db.Integer, primary_key=True)
    period_no = db.Column(db.Integer, unique=True, nullable=False)
    label = db.Column(db.String(40), nullable=False)
    start_time = db.Column(db.String(20), nullable=False)
    end_time = db.Column(db.String(20), nullable=False)
    is_break = db.Column(db.Boolean, nullable=False, default=False)
    sort_order = db.Column(db.Integer, nullable=False, default=1)


class TimetableEntry(db.Model):
    """Weekly timetable slot assigning a subject and optional teacher to a section."""

    __tablename__ = "timetable_entry"
    __table_args__ = (
        db.UniqueConstraint(
            "academic_year_id",
            "section_id",
            "day_of_week",
            "period_no",
            name="uq_timetable_slot",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    academic_year_id = db.Column(
        db.Integer, db.ForeignKey("academic_year.id"), nullable=False, index=True
    )
    section_id = db.Column(
        db.Integer, db.ForeignKey("section.id"), nullable=False, index=True
    )
    day_of_week = db.Column(db.Integer, nullable=False)  # 0=Mon .. 5=Sat
    period_no = db.Column(db.Integer, nullable=False)
    subject = db.Column(db.String(80), nullable=False, default="")
    faculty_id = db.Column(
        db.Integer, db.ForeignKey("faculty.id"), nullable=True, index=True
    )
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    academic_year = db.relationship("AcademicYear")
    section = db.relationship("Section")
    faculty = db.relationship("Faculty", backref="timetable_entries")


class QuestionPaperHeaderField(db.Model):
    """Admin-customizable student/exam fields printed in the Question Paper header box."""

    __tablename__ = "question_paper_header_field"

    id = db.Column(db.Integer, primary_key=True)
    label = db.Column(db.String(60), nullable=False)
    default_value = db.Column(db.String(120), nullable=False, default="______________________")
    sort_order = db.Column(db.Integer, nullable=False, default=1)
    is_active = db.Column(db.Boolean, nullable=False, default=True)


class QuestionPaper(db.Model):
    """Printable question paper created manually or extracted from an uploaded file."""

    __tablename__ = "question_paper"

    id = db.Column(db.Integer, primary_key=True)
    faculty_id = db.Column(
        db.Integer, db.ForeignKey("faculty.id"), nullable=True, index=True
    )
    academic_year_id = db.Column(
        db.Integer, db.ForeignKey("academic_year.id"), nullable=True, index=True
    )
    exam_title = db.Column(db.String(140), nullable=False)
    class_name = db.Column(db.String(40), nullable=False)
    section_name = db.Column(db.String(20), nullable=False, default="")
    subject = db.Column(db.String(80), nullable=False)
    exam_date_text = db.Column(db.String(40), nullable=False, default="")
    time_allowed = db.Column(db.String(40), nullable=False, default="2 Hrs 30 Mins")
    max_marks = db.Column(db.Integer, nullable=False, default=50)
    instructions = db.Column(
        db.Text,
        nullable=False,
        default="1) All questions are compulsory unless internal choice (OR) is given.\n2) Write your Name and Roll No. clearly.",
    )
    source_mode = db.Column(db.String(20), nullable=False, default="manual")
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    faculty = db.relationship("Faculty", backref="question_papers")
    academic_year = db.relationship("AcademicYear")
    sections = db.relationship(
        "QuestionPaperSection",
        backref="paper",
        lazy=True,
        order_by="QuestionPaperSection.sort_order.asc()",
        cascade="all, delete-orphan",
    )


class QuestionPaperSection(db.Model):
    """A marks section inside a question paper (e.g., Section I - 2 Marks)."""

    __tablename__ = "question_paper_section"

    id = db.Column(db.Integer, primary_key=True)
    paper_id = db.Column(
        db.Integer, db.ForeignKey("question_paper.id"), nullable=False, index=True
    )
    title = db.Column(db.String(120), nullable=False)
    marks_per_question = db.Column(db.Integer, nullable=False, default=2)
    sort_order = db.Column(db.Integer, nullable=False, default=1)

    items = db.relationship(
        "QuestionPaperItem",
        backref="section",
        lazy=True,
        order_by="QuestionPaperItem.sort_order.asc()",
        cascade="all, delete-orphan",
    )


class QuestionPaperItem(db.Model):
    """Single numbered question (with optional OR internal choice) inside a section."""

    __tablename__ = "question_paper_item"

    id = db.Column(db.Integer, primary_key=True)
    section_id = db.Column(
        db.Integer, db.ForeignKey("question_paper_section.id"), nullable=False, index=True
    )
    question_text = db.Column(db.Text, nullable=False)
    or_question_text = db.Column(db.Text, nullable=False, default="")
    marks = db.Column(db.Integer, nullable=False, default=2)
    sort_order = db.Column(db.Integer, nullable=False, default=1)
