"""Hidden admin panel routes protected by session auth and CSRF."""

from datetime import date
from functools import wraps
import os
from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from forms import (
    ChangePasswordForm,
    EventForm,
    FacultyForm,
    GalleryForm,
    LoginForm,
    PrincipalForm,
    SettingsForm,
    TopperForm,
)
from models import (
    Admin,
    ClassLevel,
    ClassTeacherAssignment,
    Enrollment,
    Event,
    Faculty,
    GalleryImage,
    Message,
    Payment,
    Principal,
    Section,
    SiteSettings,
    Student,
    Topper,
    db,
)
from utils import (
    delete_uploaded_file,
    generate_random_password,
    normalize_phone_digits,
    sanitize_hex_color,
    save_uploaded_image,
    save_uploaded_pdf,
)

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def login_required(view_func):
    """Ensure only an authenticated admin can access /admin routes."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        admin_id = session.get("admin_id")
        if not admin_id or db.session.get(Admin, admin_id) is None:
            session.clear()
            flash("Please sign in to access the admin panel.", "error")
            return redirect(url_for("admin.login"))
        return view_func(*args, **kwargs)

    return wrapped


def _apply_optional_image(current_filename: str | None, file_field, remove_flag: bool) -> str | None:
    """Handle replacing or removing an optional image upload cleanly."""
    uploaded = file_field.data if file_field else None
    if hasattr(uploaded, "filename") and uploaded.filename:
        new_filename = save_uploaded_image(uploaded)
        delete_uploaded_file(current_filename)
        return new_filename

    if remove_flag and current_filename:
        delete_uploaded_file(current_filename)
        return None

    return current_filename


def _image_url(filename: str | None) -> str:
    """Return URL for an admin thumbnail or the placeholder SVG."""
    if filename:
        path = os.path.join(current_app.config["UPLOAD_FOLDER"], os.path.basename(filename))
        if os.path.isfile(path):
            return url_for("static", filename=f"uploads/{os.path.basename(filename)}")
    return url_for("static", filename="images/placeholder-student.svg")


@admin_bp.route("/")
def admin_root():
    """Redirect /admin to dashboard if signed in, otherwise to /admin/login."""
    if session.get("admin_id") and db.session.get(Admin, session["admin_id"]):
        return redirect(url_for("admin.dashboard"))
    return redirect(url_for("admin.login"))


@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    """Admin login page."""
    if session.get("admin_id") and db.session.get(Admin, session["admin_id"]):
        return redirect(url_for("admin.dashboard"))

    form = LoginForm()
    if form.validate_on_submit():
        admin = Admin.query.filter_by(username=form.username.data.strip()).first()
        if admin and admin.check_password(form.password.data):
            session.clear()
            session["admin_id"] = admin.id
            session["admin_username"] = admin.username
            flash("Welcome back! You are now signed in.", "success")
            return redirect(url_for("admin.dashboard"))
        flash("Invalid username or password.", "error")

    return render_template("admin/login.html", form=form)


@admin_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    """Log out the admin and clear the session."""
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("admin.login"))


@admin_bp.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    """Allow the single admin user to change their password."""
    form = ChangePasswordForm()
    admin = db.session.get(Admin, session["admin_id"])

    if form.validate_on_submit():
        if not admin.check_password(form.current_password.data):
            flash("Current password is incorrect.", "error")
        else:
            admin.set_password(form.new_password.data)
            db.session.commit()
            flash("Password updated successfully.", "success")
            return redirect(url_for("admin.dashboard"))

    return render_template("admin/change_password.html", form=form)


@admin_bp.route("/dashboard")
@login_required
def dashboard():
    """Display summary counts, today's collection, and pending fees per class & section."""
    from services.fees import calculate_student_fee_summary, get_current_academic_year

    current_year = get_current_academic_year()
    active_students = Student.query.filter_by(status="active").count()

    today_payments = Payment.query.filter_by(
        payment_date=date.today(), is_cancelled=False
    ).all()
    todays_collection = round(sum(p.total_amount for p in today_payments), 2)

    pending_total = 0.0
    pending_by_section: list[dict] = []
    if current_year:
        sections = (
            Section.query.join(ClassLevel)
            .order_by(ClassLevel.sort_order.asc(), Section.name.asc())
            .all()
        )
        for sec in sections:
            enrs = Enrollment.query.filter_by(
                academic_year_id=current_year.id, section_id=sec.id
            ).all()
            sec_pending = 0.0
            active_in_sec = 0
            for enr in enrs:
                if enr.status == "active":
                    active_in_sec += 1
                sec_pending += calculate_student_fee_summary(
                    enr.student_id, current_year.id
                )["total_pending"]
            sec_pending = round(sec_pending, 2)
            pending_total = round(pending_total + sec_pending, 2)
            if enrs or sec_pending > 0:
                pending_by_section.append(
                    {
                        "class_name": sec.class_level.name,
                        "section_name": sec.name,
                        "active_count": active_in_sec,
                        "pending": sec_pending,
                    }
                )

    stats = {
        "faculty_count": Faculty.query.count(),
        "topper_count": Topper.query.count(),
        "event_count": Event.query.count(),
        "gallery_count": GalleryImage.query.count(),
        "unread_messages": Message.query.filter_by(is_read=False).count(),
        "total_messages": Message.query.count(),
        "active_students": active_students,
        "todays_collection": todays_collection,
        "fees_pending": pending_total,
    }
    recent_messages = (
        Message.query.order_by(Message.created_at.desc(), Message.id.desc()).limit(5).all()
    )
    return render_template(
        "admin/dashboard.html",
        stats=stats,
        current_year=current_year,
        pending_by_section=pending_by_section,
        recent_messages=recent_messages,
    )


@admin_bp.route("/principal", methods=["GET", "POST"])
@login_required
def principal():
    """View and update the principal's profile and photo."""
    record = Principal.query.first()
    if record is None:
        record = Principal(name="", message="", photo=None)

    form = PrincipalForm(obj=record)
    if form.validate_on_submit():
        try:
            updated_photo = _apply_optional_image(
                record.photo, form.photo, form.remove_photo.data
            )
        except ValueError as err:
            flash(str(err), "error")
            return render_template(
                "admin/principal.html", form=form, record=record, image_url=_image_url
            )

        record.name = form.name.data.strip()
        record.message = form.message.data.strip()
        record.photo = updated_photo
        if record.id is None:
            db.session.add(record)
        db.session.commit()
        flash("Principal details updated.", "success")
        return redirect(url_for("admin.principal"))

    return render_template(
        "admin/principal.html", form=form, record=record, image_url=_image_url
    )


@admin_bp.route("/faculty")
@login_required
def faculty_list():
    """List all teachers with class-teacher assignment, timetable count, and portal login status."""
    from sqlalchemy import func
    from models import TimetableEntry
    from services.fees import get_current_academic_year

    current_year = get_current_academic_year()
    members = Faculty.query.order_by(Faculty.id.asc()).all()
    class_assignments = {}
    period_counts: dict[int, int] = {}

    if current_year:
        class_assignments = {
            a.faculty_id: a
            for a in ClassTeacherAssignment.query.filter_by(
                academic_year_id=current_year.id
            ).all()
        }
        for fac_id, cnt in (
            db.session.query(TimetableEntry.faculty_id, func.count(TimetableEntry.id))
            .filter(
                TimetableEntry.academic_year_id == current_year.id,
                TimetableEntry.faculty_id.isnot(None),
            )
            .group_by(TimetableEntry.faculty_id)
            .all()
        ):
            period_counts[fac_id] = cnt

    generated_creds = session.pop("generated_faculty_creds", [])
    return render_template(
        "admin/faculty.html",
        members=members,
        current_year=current_year,
        class_assignments=class_assignments,
        period_counts=period_counts,
        generated_creds=generated_creds,
        image_url=_image_url,
    )


@admin_bp.route("/faculty/new", methods=["GET", "POST"])
@login_required
def faculty_new():
    """Add a new faculty member."""
    form = FacultyForm()
    if form.validate_on_submit():
        norm_mobile = normalize_phone_digits(form.mobile.data)
        if Faculty.query.filter_by(mobile=norm_mobile).first():
            flash("Another faculty member already uses this mobile number.", "error")
            return render_template("admin/faculty_form.html", form=form, item=None, image_url=_image_url)

        try:
            photo_name = _apply_optional_image(None, form.photo, False)
        except ValueError as err:
            flash(str(err), "error")
            return render_template("admin/faculty_form.html", form=form, item=None, image_url=_image_url)

        member = Faculty(
            name=form.name.data.strip(),
            years_experience=form.years_experience.data,
            subject=form.subject.data.strip(),
            mobile=norm_mobile,
            teaching_level=form.teaching_level.data,
            photo=photo_name,
        )
        db.session.add(member)
        db.session.commit()
        flash("Faculty member added.", "success")
        return redirect(url_for("admin.faculty_list"))

    return render_template("admin/faculty_form.html", form=form, item=None, image_url=_image_url)


@admin_bp.route("/faculty/<int:faculty_id>/edit", methods=["GET", "POST"])
@login_required
def faculty_edit(faculty_id: int):
    """Edit an existing faculty member."""
    member = db.get_or_404(Faculty, faculty_id)
    form = FacultyForm(obj=member)

    if form.validate_on_submit():
        norm_mobile = normalize_phone_digits(form.mobile.data)
        duplicate = Faculty.query.filter(
            Faculty.mobile == norm_mobile, Faculty.id != member.id
        ).first()
        if duplicate:
            flash("Another faculty member already uses this mobile number.", "error")
            return render_template("admin/faculty_form.html", form=form, item=member, image_url=_image_url)

        try:
            member.photo = _apply_optional_image(
                member.photo, form.photo, form.remove_photo.data
            )
        except ValueError as err:
            flash(str(err), "error")
            return render_template("admin/faculty_form.html", form=form, item=member, image_url=_image_url)

        member.name = form.name.data.strip()
        member.years_experience = form.years_experience.data
        member.subject = form.subject.data.strip()
        member.mobile = norm_mobile
        member.teaching_level = form.teaching_level.data
        db.session.commit()
        flash("Faculty member updated.", "success")
        return redirect(url_for("admin.faculty_list"))

    return render_template("admin/faculty_form.html", form=form, item=member, image_url=_image_url)


@admin_bp.route("/faculty/<int:faculty_id>/delete", methods=["POST"])
@login_required
def faculty_delete(faculty_id: int):
    """Delete a faculty member and clean up their photo, class assignments, and timetable links."""
    from models import AttendanceRecord, QuestionPaper, TimetableEntry

    member = db.get_or_404(Faculty, faculty_id)
    ClassTeacherAssignment.query.filter_by(faculty_id=member.id).delete()
    TimetableEntry.query.filter_by(faculty_id=member.id).update({"faculty_id": None})
    AttendanceRecord.query.filter_by(marked_by_faculty_id=member.id).update(
        {"marked_by_faculty_id": None}
    )
    QuestionPaper.query.filter_by(faculty_id=member.id).update({"faculty_id": None})
    delete_uploaded_file(member.photo)
    db.session.delete(member)
    db.session.commit()
    flash("Faculty member deleted.", "success")
    return redirect(url_for("admin.faculty_list"))


@admin_bp.route("/faculty/<int:faculty_id>/reset-login", methods=["POST"])
@login_required
def faculty_reset_login(faculty_id: int):
    """Generate a new temporary portal login password for any faculty member."""
    member = db.get_or_404(Faculty, faculty_id)
    if not member.mobile:
        flash(f"Please add a 10-digit mobile number for {member.name} first.", "error")
        return redirect(url_for("admin.faculty_list"))

    temp_pw = generate_random_password()
    member.set_password(temp_pw)
    member.must_change_password = True
    db.session.commit()
    session["generated_faculty_creds"] = [
        {"name": member.name, "subject": member.subject, "username": member.mobile, "password": temp_pw}
    ]
    flash(f"Generated new Faculty Portal password for {member.name}.", "success")
    return redirect(url_for("admin.faculty_list"))


@admin_bp.route("/faculty/generate-all-logins", methods=["POST"])
@login_required
def faculty_generate_all_logins():
    """Issue portal login credentials for every teacher who does not have a password yet."""
    members = Faculty.query.order_by(Faculty.name.asc()).all()
    creds: list[dict] = []
    for member in members:
        if not member.mobile or member.password_hash:
            continue
        temp_pw = generate_random_password()
        member.set_password(temp_pw)
        member.must_change_password = True
        creds.append(
            {"name": member.name, "subject": member.subject, "username": member.mobile, "password": temp_pw}
        )

    if not creds:
        flash("All faculty members with a mobile number already have portal passwords set.", "success")
        return redirect(url_for("admin.faculty_list"))

    db.session.commit()
    session["generated_faculty_creds"] = creds
    flash(f"Generated Faculty Portal credentials for {len(creds)} teacher(s).", "success")
    return redirect(url_for("admin.faculty_list"))


@admin_bp.route("/toppers")
@login_required
def toppers_list():
    """List toppers with optional class and year filters."""
    class_filter = request.args.get("class_name", "").strip()
    year_filter = request.args.get("year", "").strip()

    query = Topper.query
    if class_filter:
        query = query.filter_by(class_name=class_filter)
    if year_filter.isdigit():
        query = query.filter_by(year=int(year_filter))

    toppers = query.order_by(Topper.year.desc(), Topper.class_name.asc(), Topper.marks.desc()).all()
    classes = [
        r[0]
        for r in db.session.query(Topper.class_name).distinct().order_by(Topper.class_name.asc()).all()
    ]
    years = [
        r[0]
        for r in db.session.query(Topper.year).distinct().order_by(Topper.year.desc()).all()
    ]

    return render_template(
        "admin/toppers.html",
        toppers=toppers,
        classes=classes,
        years=years,
        class_filter=class_filter,
        year_filter=year_filter,
        image_url=_image_url,
    )


@admin_bp.route("/toppers/new", methods=["GET", "POST"])
@login_required
def topper_new():
    """Add a new academic topper."""
    form = TopperForm()
    if form.validate_on_submit():
        try:
            photo_name = _apply_optional_image(None, form.photo, False)
        except ValueError as err:
            flash(str(err), "error")
            return render_template("admin/topper_form.html", form=form, item=None, image_url=_image_url)

        topper = Topper(
            class_name=form.class_name.data.strip(),
            year=form.year.data,
            name=form.name.data.strip(),
            section=form.section.data.strip(),
            roll_number=form.roll_number.data.strip(),
            marks=form.marks.data,
            photo=photo_name,
        )
        db.session.add(topper)
        db.session.commit()
        flash("Topper added.", "success")
        return redirect(url_for("admin.toppers_list"))

    return render_template("admin/topper_form.html", form=form, item=None, image_url=_image_url)


@admin_bp.route("/toppers/<int:topper_id>/edit", methods=["GET", "POST"])
@login_required
def topper_edit(topper_id: int):
    """Edit an existing topper."""
    topper = db.get_or_404(Topper, topper_id)
    form = TopperForm(obj=topper)

    if form.validate_on_submit():
        try:
            topper.photo = _apply_optional_image(
                topper.photo, form.photo, form.remove_photo.data
            )
        except ValueError as err:
            flash(str(err), "error")
            return render_template("admin/topper_form.html", form=form, item=topper, image_url=_image_url)

        topper.class_name = form.class_name.data.strip()
        topper.year = form.year.data
        topper.name = form.name.data.strip()
        topper.section = form.section.data.strip()
        topper.roll_number = form.roll_number.data.strip()
        topper.marks = form.marks.data
        db.session.commit()
        flash("Topper updated.", "success")
        return redirect(url_for("admin.toppers_list"))

    return render_template("admin/topper_form.html", form=form, item=topper, image_url=_image_url)


@admin_bp.route("/toppers/<int:topper_id>/delete", methods=["POST"])
@login_required
def topper_delete(topper_id: int):
    """Delete a topper and remove their photo if uploaded."""
    topper = db.get_or_404(Topper, topper_id)
    delete_uploaded_file(topper.photo)
    db.session.delete(topper)
    db.session.commit()
    flash("Topper deleted.", "success")
    return redirect(url_for("admin.toppers_list"))


@admin_bp.route("/events")
@login_required
def events_list():
    """List all events and announcements newest first."""
    events = Event.query.order_by(Event.event_date.desc(), Event.id.desc()).all()
    return render_template("admin/events.html", events=events, image_url=_image_url)


@admin_bp.route("/events/new", methods=["GET", "POST"])
@login_required
def event_new():
    """Add a new event or announcement."""
    form = EventForm()
    if form.validate_on_submit():
        try:
            img_name = _apply_optional_image(None, form.image, False)
        except ValueError as err:
            flash(str(err), "error")
            return render_template("admin/event_form.html", form=form, item=None, image_url=_image_url)

        event = Event(
            title=form.title.data.strip(),
            event_date=form.event_date.data,
            description=form.description.data.strip(),
            image=img_name,
        )
        db.session.add(event)
        db.session.commit()
        flash("Event added.", "success")
        return redirect(url_for("admin.events_list"))

    return render_template("admin/event_form.html", form=form, item=None, image_url=_image_url)


@admin_bp.route("/events/<int:event_id>/edit", methods=["GET", "POST"])
@login_required
def event_edit(event_id: int):
    """Edit an existing event."""
    event = db.get_or_404(Event, event_id)
    form = EventForm(obj=event)

    if form.validate_on_submit():
        try:
            event.image = _apply_optional_image(
                event.image, form.image, form.remove_image.data
            )
        except ValueError as err:
            flash(str(err), "error")
            return render_template("admin/event_form.html", form=form, item=event, image_url=_image_url)

        event.title = form.title.data.strip()
        event.event_date = form.event_date.data
        event.description = form.description.data.strip()
        db.session.commit()
        flash("Event updated.", "success")
        return redirect(url_for("admin.events_list"))

    return render_template("admin/event_form.html", form=form, item=event, image_url=_image_url)


@admin_bp.route("/events/<int:event_id>/delete", methods=["POST"])
@login_required
def event_delete(event_id: int):
    """Delete an event and its optional image."""
    event = db.get_or_404(Event, event_id)
    delete_uploaded_file(event.image)
    db.session.delete(event)
    db.session.commit()
    flash("Event deleted.", "success")
    return redirect(url_for("admin.events_list"))


@admin_bp.route("/gallery", methods=["GET", "POST"])
@login_required
def gallery():
    """Upload new gallery photos and manage existing ones."""
    form = GalleryForm()
    if form.validate_on_submit():
        try:
            filename = save_uploaded_image(form.image.data)
        except ValueError as err:
            flash(str(err), "error")
            images = GalleryImage.query.order_by(GalleryImage.created_at.desc(), GalleryImage.id.desc()).all()
            return render_template("admin/gallery.html", form=form, images=images, image_url=_image_url)

        item = GalleryImage(image=filename, caption=(form.caption.data or "").strip())
        db.session.add(item)
        db.session.commit()
        flash("Gallery photo uploaded.", "success")
        return redirect(url_for("admin.gallery"))

    images = GalleryImage.query.order_by(GalleryImage.created_at.desc(), GalleryImage.id.desc()).all()
    return render_template("admin/gallery.html", form=form, images=images, image_url=_image_url)


@admin_bp.route("/gallery/<int:image_id>/delete", methods=["POST"])
@login_required
def gallery_delete(image_id: int):
    """Delete a gallery image from database and disk."""
    item = db.get_or_404(GalleryImage, image_id)
    delete_uploaded_file(item.image)
    db.session.delete(item)
    db.session.commit()
    flash("Gallery photo deleted.", "success")
    return redirect(url_for("admin.gallery"))


@admin_bp.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    """Manage hero copy, about, admissions, prospectus PDF, and contact details."""
    current = SiteSettings.get_all_dict()
    form_defaults = {k: v for k, v in current.items() if k != "prospectus_pdf"}
    form = SettingsForm(data=form_defaults)

    if form.validate_on_submit():
        uploaded_pdf = form.prospectus_pdf.data
        if hasattr(uploaded_pdf, "filename") and uploaded_pdf.filename:
            try:
                new_pdf = save_uploaded_pdf(form.prospectus_pdf.data)
                delete_uploaded_file(current.get("prospectus_pdf"))
                SiteSettings.set_value("prospectus_pdf", new_pdf)
            except ValueError as err:
                flash(str(err), "error")
                return render_template("admin/settings.html", form=form, current=current)

        text_fields = [
            "school_name",
            "hero_tagline",
            "hero_mascot_message",
            "about_history",
            "about_vision",
            "about_mission",
            "admissions_how_to_apply",
            "admissions_eligibility",
            "admissions_important_dates",
            "address",
            "phone",
            "email",
            "map_embed_url",
            "social_facebook",
            "social_instagram",
            "social_youtube",
        ]
        for field_name in text_fields:
            SiteSettings.set_value(field_name, (getattr(form, field_name).data or "").strip())

        SiteSettings.set_value("accent_color", sanitize_hex_color(form.accent_color.data))
        for stat_field in [
            "stat_years_excellence",
            "stat_teachers",
            "stat_students",
            "stat_toppers",
        ]:
            SiteSettings.set_value(stat_field, str(getattr(form, stat_field).data))

        db.session.commit()
        flash("Site settings updated.", "success")
        return redirect(url_for("admin.settings"))

    return render_template("admin/settings.html", form=form, current=current)


@admin_bp.route("/messages")
@login_required
def messages_list():
    """View contact form submissions newest first."""
    messages = Message.query.order_by(Message.created_at.desc(), Message.id.desc()).all()
    return render_template("admin/messages.html", messages=messages)


@admin_bp.route("/messages/<int:msg_id>/toggle-read", methods=["POST"])
@login_required
def message_toggle_read(msg_id: int):
    """Toggle a contact message between read and unread."""
    msg = db.get_or_404(Message, msg_id)
    msg.is_read = not msg.is_read
    db.session.commit()
    flash("Message status updated.", "success")
    return redirect(url_for("admin.messages_list"))


@admin_bp.route("/messages/<int:msg_id>/delete", methods=["POST"])
@login_required
def message_delete(msg_id: int):
    """Delete a contact message."""
    msg = db.get_or_404(Message, msg_id)
    db.session.delete(msg)
    db.session.commit()
    flash("Message deleted.", "success")
    return redirect(url_for("admin.messages_list"))


# ---------------------------------------------------------------------------
# Admin Question Papers Oversight & Custom Header Field Builder
# ---------------------------------------------------------------------------


@admin_bp.route("/question-papers")
@login_required
def question_papers_list():
    """List all question papers created by teachers across the school."""
    from models import QuestionPaper, QuestionPaperHeaderField

    teacher_id = request.args.get("faculty_id", type=int) or 0
    query = QuestionPaper.query
    if teacher_id:
        query = query.filter_by(faculty_id=teacher_id)
    papers = query.order_by(QuestionPaper.updated_at.desc(), QuestionPaper.id.desc()).all()
    teachers = Faculty.query.order_by(Faculty.name.asc()).all()
    active_header_count = QuestionPaperHeaderField.query.filter_by(is_active=True).count()
    return render_template(
        "admin/question_papers.html",
        papers=papers,
        teachers=teachers,
        selected_faculty_id=teacher_id,
        active_header_count=active_header_count,
    )


@admin_bp.route("/question-papers/headers", methods=["GET", "POST"])
@login_required
def question_paper_headers():
    """Admin page to add, toggle, or delete custom fields in the Question Paper PDF header."""
    from models import QuestionPaperHeaderField

    if request.method == "POST":
        action = (request.form.get("action") or "add").strip()
        if action == "add":
            label = (request.form.get("label") or "").strip()[:60]
            default_val = (request.form.get("default_value") or "").strip()[:120] or "______________________"
            if not label:
                flash("Please enter a header field label (e.g., Hall Ticket No.).", "error")
            else:
                max_order = db.session.query(db.func.max(QuestionPaperHeaderField.sort_order)).scalar() or 0
                db.session.add(
                    QuestionPaperHeaderField(
                        label=label,
                        default_value=default_val,
                        sort_order=max_order + 1,
                        is_active=True,
                    )
                )
                db.session.commit()
                flash(f"Added header field '{label}' to Question Paper PDFs.", "success")
        elif action == "toggle":
            field_id = request.form.get("field_id", type=int)
            field_obj = db.get_or_404(QuestionPaperHeaderField, field_id)
            field_obj.is_active = not field_obj.is_active
            db.session.commit()
            flash(f"Updated '{field_obj.label}' visibility.", "success")
        elif action == "delete":
            field_id = request.form.get("field_id", type=int)
            field_obj = db.get_or_404(QuestionPaperHeaderField, field_id)
            db.session.delete(field_obj)
            db.session.commit()
            flash(f"Removed header field '{field_obj.label}'.", "success")

        return redirect(url_for("admin.question_paper_headers"))

    fields = QuestionPaperHeaderField.query.order_by(
        QuestionPaperHeaderField.sort_order.asc(), QuestionPaperHeaderField.id.asc()
    ).all()
    return render_template("admin/question_paper_headers.html", fields=fields)


@admin_bp.route("/question-papers/<int:paper_id>/pdf")
@login_required
def question_paper_pdf(paper_id: int):
    """Download/view any teacher's formatted Question Paper PDF as Admin."""
    from models import QuestionPaper
    from services.question_paper import build_question_paper_pdf_response

    paper = db.get_or_404(QuestionPaper, paper_id)
    return build_question_paper_pdf_response(paper)


@admin_bp.route("/question-papers/<int:paper_id>/delete", methods=["POST"])
@login_required
def question_paper_delete(paper_id: int):
    """Delete a question paper from the admin panel."""
    from models import QuestionPaper

    paper = db.get_or_404(QuestionPaper, paper_id)
    db.session.delete(paper)
    db.session.commit()
    flash("Question paper deleted.", "success")
    return redirect(url_for("admin.question_papers_list"))
