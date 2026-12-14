"""Faculty Portal routes (/faculty) for every teacher (timetables) and Class Teachers (attendance)."""

from datetime import date, datetime
from functools import wraps
from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from forms import ChangePasswordForm, FacultyLoginForm
from models import (
    AttendanceRecord,
    ClassLevel,
    ClassTeacherAssignment,
    Faculty,
    QuestionPaper,
    QuestionPaperHeaderField,
    TimetableEntry,
    db,
)
from routes.admin import _image_url
from services.attendance import (
    WEEKDAYS,
    build_attendance_summary_rows,
    build_weekly_dots_report,
    get_ordered_periods,
    get_saved_attendance_map,
    get_section_active_enrollments,
    get_section_timetable_map,
    get_teacher_timetable_map,
    parse_iso_date,
    save_section_attendance,
)
from services.fees import get_current_academic_year, make_csv_response
from services.question_paper import (
    build_question_paper_pdf_response,
    extract_text_from_upload,
    parse_questions_text,
    save_paper_sections_from_json,
    serialize_paper_sections,
)
from utils import normalize_phone_digits

faculty_bp = Blueprint("faculty", __name__, url_prefix="/faculty")


def _get_teacher_context():
    """Return (faculty, current_year, assignment) for the logged-in faculty session."""
    faculty_id = session.get("faculty_id")
    if not faculty_id:
        return None, None, None
    teacher = db.session.get(Faculty, faculty_id)
    if teacher is None:
        session.pop("faculty_id", None)
        session.pop("faculty_name", None)
        return None, None, None
    current_year = get_current_academic_year()
    assignment = (
        ClassTeacherAssignment.query.filter_by(
            academic_year_id=current_year.id, faculty_id=teacher.id
        ).first()
        if current_year
        else None
    )
    return teacher, current_year, assignment


def faculty_login_required(view_func):
    """Require any logged-in Faculty member (Class Teacher or Subject Teacher)."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        teacher, _, _ = _get_teacher_context()
        if teacher is None:
            flash("Please sign in with your registered mobile number and password.", "error")
            return redirect(url_for("faculty.login"))
        return view_func(*args, **kwargs)

    return wrapped


def class_teacher_required(view_func):
    """Require a logged-in Faculty member who is currently assigned as Class Teacher."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        teacher, _, assignment = _get_teacher_context()
        if teacher is None:
            flash("Please sign in with your registered mobile number and password.", "error")
            return redirect(url_for("faculty.login"))
        if assignment is None:
            flash(
                "Only assigned Class Teachers have class attendance access. Showing your timetable instead.",
                "error",
            )
            return redirect(url_for("faculty.timetable"))
        return view_func(*args, **kwargs)

    return wrapped


@faculty_bp.route("/")
def root():
    """Redirect /faculty based on login state and Class Teacher assignment."""
    teacher, _, assignment = _get_teacher_context()
    if not teacher:
        return redirect(url_for("faculty.login"))
    if assignment:
        return redirect(url_for("faculty.dashboard"))
    return redirect(url_for("faculty.timetable"))


@faculty_bp.route("/login", methods=["GET", "POST"])
def login():
    """Faculty login page using 10-digit mobile number and password (for all teachers)."""
    teacher, _, assignment = _get_teacher_context()
    if teacher:
        return redirect(
            url_for("faculty.dashboard") if assignment else url_for("faculty.timetable")
        )

    form = FacultyLoginForm()
    if form.validate_on_submit():
        norm_mobile = normalize_phone_digits(form.mobile.data)
        member = Faculty.query.filter_by(mobile=norm_mobile).first()
        if member and member.check_password(form.password.data):
            current_year = get_current_academic_year()
            has_class = (
                ClassTeacherAssignment.query.filter_by(
                    academic_year_id=current_year.id, faculty_id=member.id
                ).first()
                if current_year
                else None
            )

            session["faculty_id"] = member.id
            session["faculty_name"] = member.name
            if member.must_change_password:
                flash(
                    "Welcome! For security, please change your temporary password below.",
                    "success",
                )
                return redirect(url_for("faculty.change_password"))
            flash(f"Welcome back, {member.name}!", "success")
            return redirect(
                url_for("faculty.dashboard") if has_class else url_for("faculty.timetable")
            )

        flash("Invalid mobile number or password.", "error")

    return render_template("faculty/login.html", form=form)


@faculty_bp.route("/logout", methods=["POST"])
def logout():
    """Sign out of the faculty portal without disturbing admin session if present."""
    session.pop("faculty_id", None)
    session.pop("faculty_name", None)
    flash("Signed out of Faculty Portal.", "success")
    return redirect(url_for("faculty.login"))


@faculty_bp.route("/change-password", methods=["GET", "POST"])
@faculty_login_required
def change_password():
    """Allow any logged-in faculty member to update their password."""
    teacher, current_year, assignment = _get_teacher_context()
    form = ChangePasswordForm()

    if form.validate_on_submit():
        if not teacher.check_password(form.current_password.data):
            flash("Current password is incorrect.", "error")
        else:
            teacher.set_password(form.new_password.data)
            teacher.must_change_password = False
            db.session.commit()
            flash("Your password has been updated!", "success")
            return redirect(
                url_for("faculty.dashboard") if assignment else url_for("faculty.timetable")
            )

    return render_template(
        "faculty/change_password.html",
        form=form,
        teacher=teacher,
        current_year=current_year,
        assignment=assignment,
    )


@faculty_bp.route("/timetable")
@faculty_login_required
def timetable():
    """Weekly timetable view for every teacher (personal schedule + class schedule if Class Teacher)."""
    teacher, current_year, assignment = _get_teacher_context()
    periods = get_ordered_periods()
    today_weekday = date.today().weekday()

    teacher_map = (
        get_teacher_timetable_map(current_year.id, teacher.id) if current_year else {}
    )
    class_map = (
        get_section_timetable_map(current_year.id, assignment.section_id)
        if current_year and assignment
        else {}
    )

    today_schedule: list[dict] = []
    if today_weekday < 6:
        for p in periods:
            if p.is_break:
                continue
            slot_entry = teacher_map.get((today_weekday, p.period_no))
            if slot_entry:
                today_schedule.append({"period": p, "entry": slot_entry})

    weekly_period_count = sum(1 for entry in teacher_map.values() if entry.subject)

    return render_template(
        "faculty/timetable.html",
        teacher=teacher,
        current_year=current_year,
        assignment=assignment,
        weekdays=WEEKDAYS,
        periods=periods,
        teacher_map=teacher_map,
        class_map=class_map,
        today_weekday=today_weekday,
        today_schedule=today_schedule,
        weekly_period_count=weekly_period_count,
    )


@faculty_bp.route("/dashboard")
@class_teacher_required
def dashboard():
    """Show ONLY the students belonging to this teacher's assigned class & section."""
    teacher, current_year, assignment = _get_teacher_context()
    enrollments = get_section_active_enrollments(current_year.id, assignment.section_id)

    today = date.today()
    today_recs = AttendanceRecord.query.filter_by(
        academic_year_id=current_year.id,
        section_id=assignment.section_id,
        attendance_date=today,
    ).all()
    morning_recs = [r for r in today_recs if r.session_slot == "morning"]
    afternoon_recs = [r for r in today_recs if r.session_slot == "afternoon"]

    today_absentees = [
        r for r in today_recs if r.status in ("absent", "late")
    ]

    today_weekday = today.weekday()
    today_periods_count = (
        TimetableEntry.query.filter_by(
            academic_year_id=current_year.id,
            faculty_id=teacher.id,
            day_of_week=today_weekday,
        ).count()
        if today_weekday < 6
        else 0
    )

    return render_template(
        "faculty/dashboard.html",
        teacher=teacher,
        current_year=current_year,
        assignment=assignment,
        enrollments=enrollments,
        today=today,
        morning_marked=len(morning_recs) > 0,
        morning_present=sum(1 for r in morning_recs if r.status == "present"),
        afternoon_marked=len(afternoon_recs) > 0,
        afternoon_present=sum(1 for r in afternoon_recs if r.status == "present"),
        today_absentees=today_absentees,
        today_periods_count=today_periods_count,
        image_url=_image_url,
    )


@faculty_bp.route("/attendance", methods=["GET", "POST"])
@class_teacher_required
def attendance():
    """Take or update Morning (1st period) or Afternoon (after lunch) attendance for assigned class."""
    teacher, current_year, assignment = _get_teacher_context()

    default_slot = "morning" if datetime.now().hour < 13 else "afternoon"
    chosen_str = (request.values.get("date") or date.today().isoformat()).strip()
    try:
        chosen_date = date.fromisoformat(chosen_str)
    except ValueError:
        chosen_date = date.today()
        chosen_str = chosen_date.isoformat()

    slot = (request.values.get("session_slot") or default_slot).strip().lower()
    if slot not in ("morning", "afternoon"):
        slot = default_slot

    enrollments = get_section_active_enrollments(current_year.id, assignment.section_id)

    if request.method == "POST":
        if not enrollments:
            flash("No active students in your section.", "error")
            return redirect(url_for("faculty.attendance", date=chosen_str, session_slot=slot))

        counts = save_section_attendance(
            current_year.id,
            assignment.section_id,
            chosen_date,
            slot,
            enrollments,
            request.form,
            faculty_id=teacher.id,
        )
        db.session.commit()
        slot_label = "Morning (1st Period)" if slot == "morning" else "Afternoon (After Lunch)"
        flash(
            f"{slot_label} attendance saved for {chosen_str}: "
            f"{counts['present']} Present, {counts['absent']} Absent, {counts['late']} Late.",
            "success",
        )
        return redirect(url_for("faculty.attendance", date=chosen_str, session_slot=slot))

    saved_records = get_saved_attendance_map(
        current_year.id, assignment.section_id, chosen_date, slot
    )
    morning_status_map: dict[int, str] = {}
    if slot == "afternoon":
        morning_recs = get_saved_attendance_map(
            current_year.id, assignment.section_id, chosen_date, "morning"
        )
        morning_status_map = {sid: rec.status for sid, rec in morning_recs.items()}

    absentees_list = [
        {
            "enrollment": enr,
            "student": enr.student,
            "status": saved_records[enr.student_id].status,
            "remarks": saved_records[enr.student_id].remarks,
        }
        for enr in enrollments
        if enr.student_id in saved_records and saved_records[enr.student_id].status in ("absent", "late")
    ]

    return render_template(
        "faculty/attendance.html",
        teacher=teacher,
        current_year=current_year,
        assignment=assignment,
        enrollments=enrollments,
        chosen_date=chosen_str,
        slot=slot,
        saved_records=saved_records,
        already_marked=len(saved_records) > 0,
        morning_status_map=morning_status_map,
        absentees_list=absentees_list,
    )


@faculty_bp.route("/attendance/report")
@class_teacher_required
def attendance_report():
    """Summarize Morning & Afternoon attendance percentages for the teacher's assigned class."""
    teacher, current_year, assignment = _get_teacher_context()
    today = date.today()
    start_d = parse_iso_date(request.args.get("start_date"), today.replace(day=1))
    end_d = parse_iso_date(request.args.get("end_date"), today)
    week_d = parse_iso_date(request.args.get("week_of"), today)
    start_str = start_d.isoformat()
    end_str = end_d.isoformat()

    rows = build_attendance_summary_rows(
        current_year.id, assignment.section_id, start_d, end_d
    )
    weekly_dots = build_weekly_dots_report(
        current_year.id, assignment.section_id, week_d
    )

    if request.args.get("export") == "csv":
        return make_csv_response(
            f"attendance_class_{assignment.section.class_level.name}_{assignment.section.name}.csv",
            [
                "Roll No",
                "Admission No",
                "Student",
                "Morning",
                "Afternoon",
                "Late Sessions",
                "Absent Sessions",
                "Attendance %",
            ],
            [
                [
                    r["enrollment"].class_roll_no,
                    r["student"].admission_no,
                    r["student"].name,
                    f"{r['m_present']}/{r['m_total']}",
                    f"{r['a_present']}/{r['a_total']}",
                    r["late"],
                    r["absent"],
                    f"{r['pct']}%",
                ]
                for r in rows
            ],
        )

    return render_template(
        "faculty/attendance_report.html",
        teacher=teacher,
        current_year=current_year,
        assignment=assignment,
        start_date=start_str,
        end_date=end_str,
        rows=rows,
        weekly_dots=weekly_dots,
    )


# ---------------------------------------------------------------------------
# Question Paper Builder (Upload & Extract OR Mobile-Friendly Manual Entry)
# ---------------------------------------------------------------------------


def _handle_question_paper_editor(paper: QuestionPaper | None, teacher: Faculty, current_year, assignment):
    """Shared GET/POST handler for creating or editing a teacher's QuestionPaper."""
    classes = ClassLevel.query.order_by(ClassLevel.sort_order.asc()).all()
    header_fields = QuestionPaperHeaderField.query.filter_by(is_active=True).order_by(
        QuestionPaperHeaderField.sort_order.asc(), QuestionPaperHeaderField.id.asc()
    ).all()

    default_sections = (
        serialize_paper_sections(paper)
        if paper
        else [{"title": "SECTION - I : Very Short Answer Questions", "marks_per_question": 2, "items": [{"question_text": "", "or_question_text": "", "marks": 2}]}]
    )
    form_vals = {
        "exam_title": paper.exam_title if paper else "Summative Assessment - I",
        "class_name": paper.class_name if paper else (assignment.section.class_level.name if assignment else (classes[0].name if classes else "10")),
        "section_name": paper.section_name if paper else (assignment.section.name if assignment else ""),
        "subject": paper.subject if paper else teacher.subject,
        "exam_date_text": paper.exam_date_text if paper else date.today().strftime("%d-%b-%Y"),
        "time_allowed": paper.time_allowed if paper else "2 Hrs 30 Mins",
        "instructions": paper.instructions if paper else "1) All questions are compulsory unless internal choice (OR) is given.\n2) Write your Student Name and Roll No. clearly.",
        "raw_extract_text": "",
    }
    sections_data = default_sections

    if request.method == "POST":
        action = (request.form.get("action") or "save").strip()
        for key in ("exam_title", "class_name", "section_name", "subject", "exam_date_text", "time_allowed", "instructions", "raw_extract_text"):
            form_vals[key] = (request.form.get(key) or "").strip()

        if action == "extract":
            uploaded_file = request.files.get("source_file")
            raw_text = form_vals["raw_extract_text"]
            try:
                if uploaded_file and uploaded_file.filename:
                    raw_text = extract_text_from_upload(uploaded_file)
                    form_vals["raw_extract_text"] = raw_text
                if not raw_text:
                    raise ValueError("Please upload a .docx/.txt/.pdf file or paste your questions in the text box.")
                extracted_sections = parse_questions_text(raw_text)
                if not extracted_sections:
                    raise ValueError("No questions could be detected. Make sure questions are on separate lines or numbered like 1., 2., etc.")
                sections_data = extracted_sections
                q_count = sum(len(s["items"]) for s in extracted_sections)
                flash(
                    f"Extracted {q_count} question(s) into {len(extracted_sections)} section(s)! Review below and click Save Question Paper.",
                    "success",
                )
            except ValueError as err:
                flash(str(err), "error")
                raw_json = request.form.get("sections_json")
                if raw_json:
                    try:
                        import json
                        sections_data = json.loads(raw_json)
                    except Exception:
                        pass
            return render_template(
                "faculty/question_paper_form.html",
                teacher=teacher,
                current_year=current_year,
                assignment=assignment,
                paper=paper,
                classes=classes,
                header_fields=header_fields,
                form_vals=form_vals,
                sections_data=sections_data,
            )

        # Save manual or reviewed-extracted question paper
        if not form_vals["exam_title"] or not form_vals["class_name"] or not form_vals["subject"]:
            flash("Exam Title, Class, and Subject are required.", "error")
        else:
            target = paper or QuestionPaper(
                faculty_id=teacher.id,
                academic_year_id=current_year.id if current_year else None,
            )
            target.exam_title = form_vals["exam_title"][:140]
            target.class_name = form_vals["class_name"][:40]
            target.section_name = form_vals["section_name"][:20]
            target.subject = form_vals["subject"][:80]
            target.exam_date_text = form_vals["exam_date_text"][:40]
            target.time_allowed = form_vals["time_allowed"][:40] or "2 Hrs 30 Mins"
            target.instructions = form_vals["instructions"]
            target.source_mode = "upload" if form_vals["raw_extract_text"] else (target.source_mode or "manual")
            if paper is None:
                db.session.add(target)
                db.session.flush()
            try:
                save_paper_sections_from_json(target, request.form.get("sections_json") or "[]")
                db.session.commit()
                flash(f"Saved '{target.exam_title} - {target.subject}' ({target.max_marks} Marks)!", "success")
                if action == "save_and_pdf":
                    return redirect(url_for("faculty.question_paper_pdf", paper_id=target.id))
                return redirect(url_for("faculty.question_papers_list"))
            except ValueError as err:
                db.session.rollback()
                flash(str(err), "error")

    return render_template(
        "faculty/question_paper_form.html",
        teacher=teacher,
        current_year=current_year,
        assignment=assignment,
        paper=paper,
        classes=classes,
        header_fields=header_fields,
        form_vals=form_vals,
        sections_data=sections_data,
    )


@faculty_bp.route("/question-papers")
@faculty_login_required
def question_papers_list():
    """List all question papers created or uploaded by the logged-in teacher."""
    teacher, current_year, assignment = _get_teacher_context()
    papers = (
        QuestionPaper.query.filter_by(faculty_id=teacher.id)
        .order_by(QuestionPaper.updated_at.desc(), QuestionPaper.id.desc())
        .all()
    )
    return render_template(
        "faculty/question_papers.html",
        teacher=teacher,
        current_year=current_year,
        assignment=assignment,
        papers=papers,
    )


@faculty_bp.route("/question-papers/new", methods=["GET", "POST"])
@faculty_login_required
def question_paper_new():
    """Create a new question paper manually or by uploading/extracting questions."""
    teacher, current_year, assignment = _get_teacher_context()
    return _handle_question_paper_editor(None, teacher, current_year, assignment)


@faculty_bp.route("/question-papers/<int:paper_id>/edit", methods=["GET", "POST"])
@faculty_login_required
def question_paper_edit(paper_id: int):
    """Edit an existing question paper owned by this teacher."""
    teacher, current_year, assignment = _get_teacher_context()
    paper = db.get_or_404(QuestionPaper, paper_id)
    if paper.faculty_id != teacher.id:
        abort(403)
    return _handle_question_paper_editor(paper, teacher, current_year, assignment)


@faculty_bp.route("/question-papers/<int:paper_id>/pdf")
@faculty_login_required
def question_paper_pdf(paper_id: int):
    """Stream the formatted A4 Question Paper PDF for the teacher's paper."""
    teacher, _, _ = _get_teacher_context()
    paper = db.get_or_404(QuestionPaper, paper_id)
    if paper.faculty_id != teacher.id:
        abort(403)
    return build_question_paper_pdf_response(paper)


@faculty_bp.route("/question-papers/<int:paper_id>/delete", methods=["POST"])
@faculty_login_required
def question_paper_delete(paper_id: int):
    """Delete a teacher's own question paper."""
    teacher, _, _ = _get_teacher_context()
    paper = db.get_or_404(QuestionPaper, paper_id)
    if paper.faculty_id != teacher.id:
        abort(403)
    db.session.delete(paper)
    db.session.commit()
    flash("Question paper deleted.", "success")
    return redirect(url_for("faculty.question_papers_list"))
