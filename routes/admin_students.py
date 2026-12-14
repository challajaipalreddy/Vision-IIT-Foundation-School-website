"""Admin routes for academic structure, student records, transfers, re-admissions, and promotions."""

import csv
from datetime import date, datetime, timedelta
import io
from random import SystemRandom
import re
from flask import Blueprint, flash, jsonify, redirect, render_template, request, session, url_for
from sqlalchemy import func
from forms import (
    AcademicYearForm,
    ClassLevelForm,
    ReAdmitForm,
    SectionForm,
    StudentCreateForm,
    StudentEditForm,
    StudentImportForm,
    TransferOutForm,
)
from models import (
    AcademicYear,
    AttendanceRecord,
    Charge,
    ClassLevel,
    ClassTeacherAssignment,
    Concession,
    Enrollment,
    Faculty,
    Payment,
    PaymentAllocation,
    Section,
    Student,
    TimetableEntry,
    TimetablePeriod,
    TransportStop,
    db,
)
from routes.admin import _apply_optional_image, _image_url, login_required
from services.attendance import (
    WEEKDAYS,
    build_attendance_summary_rows,
    build_long_absentees_report,
    build_weekly_dots_report,
    get_ordered_periods,
    get_saved_attendance_map,
    get_section_active_enrollments,
    get_section_timetable_map,
    get_teacher_timetable_map,
    parse_iso_date,
    save_section_attendance,
)
from services.fees import (
    assign_class_roll_no,
    calculate_student_fee_summary,
    create_enrollment_charges,
    generate_admission_no,
    get_current_academic_year,
    get_siblings_with_dues,
    log_audit,
    make_csv_response,
    peek_next_admission_no,
)
from utils import delete_uploaded_file, generate_random_password, normalize_phone_digits

admin_students_bp = Blueprint("admin_students", __name__, url_prefix="/admin")


def _actor() -> str:
    """Return the logged-in admin username for audit logs."""
    return session.get("admin_username", "admin")


def _load_academic_choices(current_year_id: int | None):
    """Return class, section, and transport stop choices for student forms."""
    classes = ClassLevel.query.order_by(ClassLevel.sort_order.asc(), ClassLevel.id.asc()).all()
    sections = (
        Section.query.join(ClassLevel)
        .order_by(ClassLevel.sort_order.asc(), Section.name.asc())
        .all()
    )
    stops = []
    if current_year_id:
        stops = (
            TransportStop.query.filter_by(academic_year_id=current_year_id)
            .order_by(TransportStop.name.asc())
            .all()
        )
    return classes, sections, stops


# ---------------------------------------------------------------------------
# Academic Structure (Years, Classes, Sections)
# ---------------------------------------------------------------------------


@admin_students_bp.route("/academics")
@login_required
def academics():
    """Manage academic years, classes, and sections."""
    years = AcademicYear.query.order_by(AcademicYear.name.desc()).all()
    classes = ClassLevel.query.order_by(ClassLevel.sort_order.asc(), ClassLevel.id.asc()).all()

    year_form = AcademicYearForm()
    class_form = ClassLevelForm(sort_order=len(classes) + 1)
    section_form = SectionForm()
    section_form.class_level_id.choices = [(c.id, c.name) for c in classes]

    return render_template(
        "admin/academics.html",
        years=years,
        classes=classes,
        year_form=year_form,
        class_form=class_form,
        section_form=section_form,
    )


@admin_students_bp.route("/academics/years/new", methods=["POST"])
@login_required
def academic_year_new():
    """Create a new academic year and optionally mark it current."""
    form = AcademicYearForm()
    if form.validate_on_submit():
        name = form.name.data.strip()
        if AcademicYear.query.filter_by(name=name).first():
            flash(f"Academic year {name} already exists.", "error")
            return redirect(url_for("admin_students.academics"))

        if form.set_current.data or AcademicYear.query.count() == 0:
            AcademicYear.query.update({AcademicYear.is_current: False})
            is_curr = True
        else:
            is_curr = False

        year = AcademicYear(name=name, is_current=is_curr)
        db.session.add(year)
        db.session.flush()
        log_audit(_actor(), "AcademicYear", year.id, "create", "", f"{name} (current={is_curr})")
        db.session.commit()
        flash(f"Academic year {name} added.", "success")
    else:
        flash("Invalid academic year. Use format YYYY-YY (e.g., 2027-28).", "error")
    return redirect(url_for("admin_students.academics"))


@admin_students_bp.route("/academics/years/<int:year_id>/set-current", methods=["POST"])
@login_required
def academic_year_set_current(year_id: int):
    """Switch the current active academic year."""
    year = db.get_or_404(AcademicYear, year_id)
    prev = AcademicYear.query.filter_by(is_current=True).first()
    AcademicYear.query.update({AcademicYear.is_current: False})
    year.is_current = True
    log_audit(
        _actor(),
        "AcademicYear",
        year.id,
        "set_current",
        prev.name if prev else "",
        year.name,
    )
    db.session.commit()
    flash(f"{year.name} is now the current academic year.", "success")
    return redirect(url_for("admin_students.academics"))


@admin_students_bp.route("/academics/classes/new", methods=["POST"])
@login_required
def class_new():
    """Add a new class level."""
    form = ClassLevelForm()
    if form.validate_on_submit():
        name = form.name.data.strip()
        if ClassLevel.query.filter(func.lower(ClassLevel.name) == name.lower()).first():
            flash(f"Class '{name}' already exists.", "error")
            return redirect(url_for("admin_students.academics"))

        cls = ClassLevel(name=name, sort_order=form.sort_order.data)
        db.session.add(cls)
        db.session.flush()
        log_audit(_actor(), "ClassLevel", cls.id, "create", "", name)
        db.session.commit()
        flash(f"Class '{name}' added.", "success")
    else:
        flash("Please provide a valid class name and order.", "error")
    return redirect(url_for("admin_students.academics"))


@admin_students_bp.route("/academics/classes/<int:class_id>/rename", methods=["POST"])
@login_required
def class_rename(class_id: int):
    """Rename an existing class level."""
    cls = db.get_or_404(ClassLevel, class_id)
    new_name = (request.form.get("name") or "").strip()
    if not new_name or len(new_name) > 30:
        flash("Class name must be between 1 and 30 characters.", "error")
        return redirect(url_for("admin_students.academics"))

    duplicate = ClassLevel.query.filter(
        func.lower(ClassLevel.name) == new_name.lower(), ClassLevel.id != cls.id
    ).first()
    if duplicate:
        flash(f"Class '{new_name}' already exists.", "error")
        return redirect(url_for("admin_students.academics"))

    old_name = cls.name
    cls.name = new_name
    log_audit(_actor(), "ClassLevel", cls.id, "rename", old_name, new_name)
    db.session.commit()
    flash(f"Renamed class '{old_name}' to '{new_name}'.", "success")
    return redirect(url_for("admin_students.academics"))


@admin_students_bp.route("/academics/sections/new", methods=["POST"])
@login_required
def section_new():
    """Add a new section to a class level."""
    classes = ClassLevel.query.order_by(ClassLevel.sort_order.asc()).all()
    form = SectionForm()
    form.class_level_id.choices = [(c.id, c.name) for c in classes]
    if form.validate_on_submit():
        name = form.name.data.strip().upper()
        exists = Section.query.filter(
            Section.class_level_id == form.class_level_id.data,
            func.lower(Section.name) == name.lower(),
        ).first()
        if exists:
            flash(f"Section '{name}' already exists in that class.", "error")
            return redirect(url_for("admin_students.academics"))

        sec = Section(class_level_id=form.class_level_id.data, name=name)
        db.session.add(sec)
        db.session.flush()
        log_audit(_actor(), "Section", sec.id, "create", "", f"class_id={sec.class_level_id}, name={name}")
        db.session.commit()
        flash(f"Section '{name}' added.", "success")
    else:
        flash("Invalid section details.", "error")
    return redirect(url_for("admin_students.academics"))


@admin_students_bp.route("/academics/sections/<int:section_id>/rename", methods=["POST"])
@login_required
def section_rename(section_id: int):
    """Rename a section inside its class level."""
    sec = db.get_or_404(Section, section_id)
    new_name = (request.form.get("name") or "").strip().upper()
    if not new_name or len(new_name) > 20:
        flash("Section name must be 1 to 20 characters.", "error")
        return redirect(url_for("admin_students.academics"))

    duplicate = Section.query.filter(
        Section.class_level_id == sec.class_level_id,
        func.lower(Section.name) == new_name.lower(),
        Section.id != sec.id,
    ).first()
    if duplicate:
        flash(f"Section '{new_name}' already exists in {sec.class_level.name}.", "error")
        return redirect(url_for("admin_students.academics"))

    old_name = sec.name
    sec.name = new_name
    log_audit(_actor(), "Section", sec.id, "rename", old_name, new_name)
    db.session.commit()
    flash(f"Renamed section '{old_name}' to '{new_name}'.", "success")
    return redirect(url_for("admin_students.academics"))


# ---------------------------------------------------------------------------
# Student Search, List, Add, Edit, Profile, Transfer, Re-admit, Promotion
# ---------------------------------------------------------------------------


@admin_students_bp.route("/students")
@login_required
def students_list():
    """Search students by partial name, mobile, or admission no, with CSV export."""
    q = (request.args.get("q") or "").strip()
    status_filter = (request.args.get("status") or "").strip()
    class_filter = request.args.get("class_level_id", type=int)

    query = Student.query
    if q:
        digits = normalize_phone_digits(q)
        like_pattern = f"%{q}%"
        filters = [
            Student.name.ilike(like_pattern),
            Student.admission_no.ilike(like_pattern),
            Student.mobile.ilike(like_pattern),
        ]
        if digits:
            filters.append(Student.mobile.ilike(f"%{digits}%"))
        query = query.filter(db.or_(*filters))

    if status_filter:
        query = query.filter(Student.status == status_filter)

    students = query.order_by(Student.admission_no.asc()).all()

    if class_filter:
        students = [
            s
            for s in students
            if s.enrollments and s.enrollments[0].class_level_id == class_filter
        ]

    if request.args.get("export") == "csv":
        rows = []
        for s in students:
            latest = s.enrollments[0] if s.enrollments else None
            rows.append(
                [
                    s.admission_no,
                    s.name,
                    s.father_name,
                    s.mother_name,
                    s.gender,
                    s.date_of_birth.isoformat(),
                    s.mobile,
                    s.status,
                    latest.academic_year.name if latest else "",
                    latest.class_level.name if latest else "",
                    latest.section.name if latest else "",
                    latest.class_roll_no if latest else "",
                ]
            )
        return make_csv_response(
            "students.csv",
            [
                "Admission No",
                "Name",
                "Father Name",
                "Mother Name",
                "Gender",
                "DOB",
                "Mobile",
                "Status",
                "Latest Year",
                "Latest Class",
                "Section",
                "Roll No",
            ],
            rows,
        )

    classes = ClassLevel.query.order_by(ClassLevel.sort_order.asc()).all()
    return render_template(
        "admin/students.html",
        students=students,
        classes=classes,
        q=q,
        status_filter=status_filter,
        class_filter=class_filter,
        image_url=_image_url,
    )


@admin_students_bp.route("/students/next-roll")
@login_required
def next_roll_preview():
    """Return the next auto-assigned roll number for a section in the current year."""
    section_id = request.args.get("section_id", type=int)
    current_year = get_current_academic_year()
    if not section_id or not current_year:
        return jsonify({"roll_no": 1})
    return jsonify({"roll_no": assign_class_roll_no(current_year.id, section_id)})


@admin_students_bp.route("/students/new", methods=["GET", "POST"])
@login_required
def student_new():
    """Admit a new student with automatic admission number, roll number, and duplicate detection."""
    current_year = get_current_academic_year()
    if not current_year:
        flash("Please create an academic year first.", "error")
        return redirect(url_for("admin_students.academics"))

    classes, sections, stops = _load_academic_choices(current_year.id)
    if not classes or not sections:
        flash("Please configure classes and sections first.", "error")
        return redirect(url_for("admin_students.academics"))

    form = StudentCreateForm()
    form.class_level_id.choices = [(c.id, c.name) for c in classes]
    form.section_id.choices = [(s.id, f"{s.class_level.name} - {s.name}") for s in sections]
    form.transport_stop_id.choices = [(0, "-- Select Stop --")] + [
        (st.id, f"{st.name} (₹{st.amount:,.0f})") for st in stops
    ]

    if request.method == "GET":
        form.joined_on.data = date.today()
        form.section_id.data = sections[0].id
        form.class_level_id.data = sections[0].class_level_id

    possible_duplicates = []
    if form.validate_on_submit():
        section = db.get_or_404(Section, form.section_id.data)
        if section.class_level_id != form.class_level_id.data:
            flash("Selected section does not belong to the chosen class.", "error")
            return render_template(
                "admin/student_new.html",
                form=form,
                current_year=current_year,
                next_adm_no=peek_next_admission_no(),
                next_roll=assign_class_roll_no(current_year.id, section.id),
                possible_duplicates=[],
                sections=sections,
            )

        norm_mobile = normalize_phone_digits(form.mobile.data)
        clean_name = form.name.data.strip()

        if not form.confirm_duplicate.data:
            possible_duplicates = Student.query.filter(
                db.or_(
                    Student.mobile == norm_mobile,
                    Student.name.ilike(f"%{clean_name}%"),
                )
            ).all()
            if possible_duplicates:
                flash(
                    "Possible existing record found with matching mobile or similar name. "
                    "You can re-admit the existing student below, or tick the override box to save a new record.",
                    "error",
                )
                return render_template(
                    "admin/student_new.html",
                    form=form,
                    current_year=current_year,
                    next_adm_no=peek_next_admission_no(),
                    next_roll=assign_class_roll_no(current_year.id, section.id),
                    possible_duplicates=possible_duplicates,
                    sections=sections,
                )

        try:
            photo_name = _apply_optional_image(None, form.photo, False)
        except ValueError as err:
            flash(str(err), "error")
            return render_template(
                "admin/student_new.html",
                form=form,
                current_year=current_year,
                next_adm_no=peek_next_admission_no(),
                next_roll=assign_class_roll_no(current_year.id, section.id),
                possible_duplicates=[],
                sections=sections,
            )

        stop_id = form.transport_stop_id.data if form.use_bus.data and form.transport_stop_id.data else None

        adm_no = generate_admission_no()
        roll_no = assign_class_roll_no(current_year.id, section.id)

        student = Student(
            admission_no=adm_no,
            name=clean_name,
            father_name=form.father_name.data.strip(),
            mother_name=form.mother_name.data.strip(),
            date_of_birth=form.date_of_birth.data,
            gender=form.gender.data,
            mobile=norm_mobile,
            address=form.address.data.strip(),
            photo=photo_name,
            status="active",
        )
        db.session.add(student)
        db.session.flush()

        enrollment = Enrollment(
            student_id=student.id,
            academic_year_id=current_year.id,
            class_level_id=section.class_level_id,
            section_id=section.id,
            class_roll_no=roll_no,
            status="active",
            admission_type="new",
            joined_on=form.joined_on.data,
            transport_stop_id=stop_id,
        )
        db.session.add(enrollment)
        db.session.flush()

        create_enrollment_charges(
            enrollment, is_new_admission=True, transport_stop_id=stop_id
        )
        log_audit(
            _actor(),
            "Student",
            student.id,
            "create",
            "",
            f"{student.admission_no} {student.name} -> {section.class_level.name}-{section.name} ({current_year.name})",
        )
        db.session.commit()
        flash(
            f"Student {student.name} admitted with Admission No {student.admission_no} and Roll No {roll_no}.",
            "success",
        )
        return redirect(url_for("admin_students.student_detail", student_id=student.id))

    default_sec_id = form.section_id.data or sections[0].id
    return render_template(
        "admin/student_new.html",
        form=form,
        current_year=current_year,
        next_adm_no=peek_next_admission_no(),
        next_roll=assign_class_roll_no(current_year.id, default_sec_id),
        possible_duplicates=possible_duplicates,
        sections=sections,
    )


@admin_students_bp.route("/students/<int:student_id>")
@login_required
def student_detail(student_id: int):
    """Show permanent student record, multi-year enrollment history, siblings, and fee status."""
    student = db.get_or_404(Student, student_id)
    current_year = get_current_academic_year()
    active_enr = next((e for e in student.enrollments if e.status == "active"), None)
    display_year_id = (
        active_enr.academic_year_id
        if active_enr
        else (student.enrollments[0].academic_year_id if student.enrollments else (current_year.id if current_year else None))
    )
    fee_summary = (
        calculate_student_fee_summary(student.id, display_year_id)
        if display_year_id
        else {"items": [], "total_charged": 0, "total_concession": 0, "total_paid": 0, "total_pending": 0, "concessions": []}
    )
    siblings = get_siblings_with_dues(student)

    return render_template(
        "admin/student_detail.html",
        student=student,
        active_enr=active_enr,
        display_year_id=display_year_id,
        fee_summary=fee_summary,
        siblings=siblings,
        image_url=_image_url,
    )


@admin_students_bp.route("/students/<int:student_id>/edit", methods=["GET", "POST"])
@login_required
def student_edit(student_id: int):
    """Edit all personal details and fix class/section/roll/bus stop on the active enrollment."""
    student = db.get_or_404(Student, student_id)
    target_enr = (
        Enrollment.query.filter_by(student_id=student.id, status="active").first()
        or (student.enrollments[0] if student.enrollments else None)
    )

    sections = (
        Section.query.join(ClassLevel)
        .order_by(ClassLevel.sort_order.asc(), Section.name.asc())
        .all()
    )
    stops = (
        TransportStop.query.filter_by(academic_year_id=target_enr.academic_year_id)
        .order_by(TransportStop.name.asc())
        .all()
        if target_enr
        else []
    )

    form = StudentEditForm(obj=student)
    form.section_id.choices = [(0, "-- Keep Unchanged --")] + [
        (s.id, f"Class {s.class_level.name} - {s.name}") for s in sections
    ]
    form.transport_stop_id.choices = [(0, "No Bus / Transport")] + [
        (st.id, f"{st.name} (₹{st.amount:,.0f})") for st in stops
    ]

    if request.method == "GET" and target_enr:
        form.section_id.data = target_enr.section_id
        form.class_roll_no.data = target_enr.class_roll_no
        form.joined_on.data = target_enr.joined_on
        form.transport_stop_id.data = target_enr.transport_stop_id or 0

    if form.validate_on_submit():
        new_adm = form.admission_no.data.strip().upper()
        dup_adm = Student.query.filter(
            func.lower(Student.admission_no) == new_adm.lower(), Student.id != student.id
        ).first()
        if dup_adm:
            flash(f"Admission Number '{new_adm}' is already used by {dup_adm.name}.", "error")
            return render_template(
                "admin/student_edit.html",
                form=form,
                student=student,
                target_enr=target_enr,
                image_url=_image_url,
            )

        try:
            new_photo = _apply_optional_image(
                student.photo, form.photo, form.remove_photo.data
            )
        except ValueError as err:
            flash(str(err), "error")
            return render_template(
                "admin/student_edit.html",
                form=form,
                student=student,
                target_enr=target_enr,
                image_url=_image_url,
            )

        norm_mobile = normalize_phone_digits(form.mobile.data)
        tracked_fields = {
            "admission_no": (student.admission_no, new_adm),
            "name": (student.name, form.name.data.strip()),
            "father_name": (student.father_name, form.father_name.data.strip()),
            "mother_name": (student.mother_name, form.mother_name.data.strip()),
            "date_of_birth": (student.date_of_birth.isoformat(), form.date_of_birth.data.isoformat()),
            "gender": (student.gender, form.gender.data),
            "mobile": (student.mobile, norm_mobile),
            "address": (student.address, form.address.data.strip()),
            "status": (student.status, form.status.data),
            "photo": (student.photo or "", new_photo or ""),
        }
        changes_old = []
        changes_new = []
        for fname, (old_v, new_v) in tracked_fields.items():
            if old_v != new_v:
                changes_old.append(f"{fname}={old_v}")
                changes_new.append(f"{fname}={new_v}")

        student.admission_no = new_adm
        student.name = form.name.data.strip()
        student.father_name = form.father_name.data.strip()
        student.mother_name = form.mother_name.data.strip()
        student.date_of_birth = form.date_of_birth.data
        student.gender = form.gender.data
        student.mobile = norm_mobile
        student.address = form.address.data.strip()
        student.status = form.status.data
        student.photo = new_photo

        # Apply enrollment corrections (e.g., wrong class, wrong section, wrong roll, wrong bus stop)
        if target_enr:
            old_sec_id = target_enr.section_id
            old_cls_id = target_enr.class_level_id
            old_roll = target_enr.class_roll_no
            old_stop_id = target_enr.transport_stop_id

            chosen_sec_id = form.section_id.data or old_sec_id
            new_sec = db.get_or_404(Section, chosen_sec_id)
            new_stop_id = form.transport_stop_id.data if form.transport_stop_id.data else None

            if chosen_sec_id != old_sec_id:
                changes_old.append(f"section={target_enr.class_level.name}-{target_enr.section.name}")
                changes_new.append(f"section={new_sec.class_level.name}-{new_sec.name}")
                target_enr.section_id = new_sec.id
                target_enr.class_level_id = new_sec.class_level_id
                # Auto-assign next roll in the corrected section if roll wasn't manually changed
                if not form.class_roll_no.data or form.class_roll_no.data == old_roll:
                    target_enr.class_roll_no = assign_class_roll_no(
                        target_enr.academic_year_id, new_sec.id
                    )
                else:
                    target_enr.class_roll_no = form.class_roll_no.data
            elif form.class_roll_no.data and form.class_roll_no.data != old_roll:
                changes_old.append(f"roll={old_roll}")
                changes_new.append(f"roll={form.class_roll_no.data}")
                target_enr.class_roll_no = form.class_roll_no.data

            if form.joined_on.data and form.joined_on.data != target_enr.joined_on:
                changes_old.append(f"joined_on={target_enr.joined_on.isoformat()}")
                changes_new.append(f"joined_on={form.joined_on.data.isoformat()}")
                target_enr.joined_on = form.joined_on.data

            if new_stop_id != old_stop_id:
                changes_old.append(f"stop_id={old_stop_id}")
                changes_new.append(f"stop_id={new_stop_id}")
                target_enr.transport_stop_id = new_stop_id

            if form.sync_fees.data and (new_sec.class_level_id != old_cls_id or new_stop_id != old_stop_id):
                # Safely replace only unallocated/unconceded charges for this enrollment
                existing_charges = Charge.query.filter_by(enrollment_id=target_enr.id).all()
                kept_head_ids: set[int] = set()
                for ch in existing_charges:
                    has_activity = bool(ch.allocations) or bool(ch.concessions)
                    if has_activity or ch.description == "Previous Year Dues":
                        kept_head_ids.add(ch.fee_head_id)
                    else:
                        db.session.delete(ch)
                db.session.flush()

                is_new = target_enr.admission_type == "new"
                fresh_charges = create_enrollment_charges(
                    target_enr, is_new_admission=is_new, transport_stop_id=new_stop_id
                )
                for fc in fresh_charges:
                    if fc.fee_head_id in kept_head_ids:
                        db.session.delete(fc)
                changes_new.append("fees_synced=True")

        if changes_new:
            log_audit(
                _actor(),
                "Student",
                student.id,
                "update",
                "; ".join(changes_old),
                "; ".join(changes_new),
            )
        db.session.commit()
        flash("Student and enrollment details updated.", "success")
        return redirect(url_for("admin_students.student_detail", student_id=student.id))

    return render_template(
        "admin/student_edit.html",
        form=form,
        student=student,
        target_enr=target_enr,
        image_url=_image_url,
    )


@admin_students_bp.route("/students/<int:student_id>/delete", methods=["GET", "POST"])
@login_required
def student_delete(student_id: int):
    """Permanently delete a mistaken/test student record after explicit confirmation."""
    student = db.get_or_404(Student, student_id)
    active_payments = Payment.query.filter_by(student_id=student.id, is_cancelled=False).count()
    total_payments = Payment.query.filter_by(student_id=student.id).count()
    attendance_count = AttendanceRecord.query.filter_by(student_id=student.id).count()

    if request.method == "POST":
        if request.form.get("confirm_delete") != "yes":
            flash("Please check the confirmation box before deleting.", "error")
            return render_template(
                "admin/student_delete.html",
                student=student,
                active_payments=active_payments,
                total_payments=total_payments,
                attendance_count=attendance_count,
            )

        adm_no = student.admission_no
        stu_name = student.name
        delete_uploaded_file(student.photo)

        # Clean up dependent records in safe foreign-key order
        pay_ids = [p.id for p in Payment.query.filter_by(student_id=student.id).all()]
        if pay_ids:
            PaymentAllocation.query.filter(PaymentAllocation.payment_id.in_(pay_ids)).delete(
                synchronize_session=False
            )
        AttendanceRecord.query.filter_by(student_id=student.id).delete()
        Payment.query.filter_by(student_id=student.id).delete()
        Concession.query.filter_by(student_id=student.id).delete()
        Charge.query.filter_by(student_id=student.id).delete()
        Enrollment.query.filter_by(student_id=student.id).delete()
        db.session.delete(student)

        log_audit(
            _actor(),
            "Student",
            student_id,
            "delete",
            f"{adm_no} {stu_name} (payments={total_payments}, attendance={attendance_count})",
            "deleted",
        )
        db.session.commit()
        flash(f"Student record {stu_name} ({adm_no}) permanently deleted.", "success")
        return redirect(url_for("admin_students.students_list"))

    return render_template(
        "admin/student_delete.html",
        student=student,
        active_payments=active_payments,
        total_payments=total_payments,
        attendance_count=attendance_count,
    )


@admin_students_bp.route("/students/<int:student_id>/transfer-out", methods=["GET", "POST"])
@login_required
def student_transfer_out(student_id: int):
    """Mark a student as left with date and reason without deleting their record."""
    student = db.get_or_404(Student, student_id)
    active_enr = Enrollment.query.filter_by(student_id=student.id, status="active").first()
    if not active_enr:
        flash("This student does not have an active enrollment to transfer out.", "error")
        return redirect(url_for("admin_students.student_detail", student_id=student.id))

    form = TransferOutForm()
    if request.method == "GET":
        form.left_on.data = date.today()

    if form.validate_on_submit():
        old_state = f"student.status={student.status}, enrollment.status={active_enr.status}"
        active_enr.status = "left"
        active_enr.left_on = form.left_on.data
        active_enr.leave_reason = form.leave_reason.data.strip()
        student.status = "left"

        log_audit(
            _actor(),
            "Enrollment",
            active_enr.id,
            "transfer_out",
            old_state,
            f"left_on={active_enr.left_on.isoformat()}, reason={active_enr.leave_reason}",
        )
        db.session.commit()
        flash(f"{student.name} ({student.admission_no}) marked as Left / Transferred Out.", "success")
        return redirect(url_for("admin_students.student_detail", student_id=student.id))

    return render_template(
        "admin/student_transfer_out.html", form=form, student=student, enrollment=active_enr
    )


@admin_students_bp.route("/students/<int:student_id>/re-admit", methods=["GET", "POST"])
@login_required
def student_re_admit(student_id: int):
    """Re-admit a former student under their original admission number into the current year."""
    student = db.get_or_404(Student, student_id)
    current_year = get_current_academic_year()
    if not current_year:
        flash("Please set a current academic year first.", "error")
        return redirect(url_for("admin_students.academics"))

    existing_active = Enrollment.query.filter_by(
        student_id=student.id, academic_year_id=current_year.id, status="active"
    ).first()
    if existing_active:
        flash(
            f"{student.name} is already actively enrolled in {current_year.name}.",
            "error",
        )
        return redirect(url_for("admin_students.student_detail", student_id=student.id))

    classes, sections, stops = _load_academic_choices(current_year.id)
    form = ReAdmitForm()
    form.class_level_id.choices = [(c.id, c.name) for c in classes]
    form.section_id.choices = [(s.id, f"{s.class_level.name} - {s.name}") for s in sections]
    form.transport_stop_id.choices = [(0, "-- Select Stop --")] + [
        (st.id, f"{st.name} (₹{st.amount:,.0f})") for st in stops
    ]

    if request.method == "GET":
        form.joined_on.data = date.today()
        if student.enrollments:
            last_enr = student.enrollments[0]
            form.class_level_id.data = last_enr.class_level_id
            form.section_id.data = last_enr.section_id

    if form.validate_on_submit():
        section = db.get_or_404(Section, form.section_id.data)
        if section.class_level_id != form.class_level_id.data:
            flash("Selected section does not belong to the chosen class.", "error")
            return render_template(
                "admin/student_re_admit.html",
                form=form,
                student=student,
                current_year=current_year,
                sections=sections,
            )

        stop_id = form.transport_stop_id.data if form.use_bus.data and form.transport_stop_id.data else None
        roll_no = assign_class_roll_no(current_year.id, section.id)

        same_year_enr = Enrollment.query.filter_by(
            student_id=student.id, academic_year_id=current_year.id
        ).first()
        if same_year_enr:
            same_year_enr.class_level_id = section.class_level_id
            same_year_enr.section_id = section.id
            same_year_enr.class_roll_no = roll_no
            same_year_enr.status = "active"
            same_year_enr.admission_type = "re_admission"
            same_year_enr.joined_on = form.joined_on.data
            same_year_enr.left_on = None
            same_year_enr.leave_reason = None
            same_year_enr.transport_stop_id = stop_id
            enrollment = same_year_enr
        else:
            enrollment = Enrollment(
                student_id=student.id,
                academic_year_id=current_year.id,
                class_level_id=section.class_level_id,
                section_id=section.id,
                class_roll_no=roll_no,
                status="active",
                admission_type="re_admission",
                joined_on=form.joined_on.data,
                transport_stop_id=stop_id,
            )
            db.session.add(enrollment)
            db.session.flush()

        old_status = student.status
        student.status = "active"

        # Add mandatory recurring fees for the re-admitted enrollment (skip new-only if no duplicate)
        if not same_year_enr:
            create_enrollment_charges(
                enrollment, is_new_admission=False, transport_stop_id=stop_id
            )

        log_audit(
            _actor(),
            "Enrollment",
            enrollment.id,
            "re_admit",
            f"status={old_status}",
            f"{student.admission_no} rejoined {section.class_level.name}-{section.name} ({current_year.name})",
        )
        db.session.commit()
        flash(
            f"{student.name} ({student.admission_no}) rejoined in Class {section.class_level.name} - Section {section.name} ({current_year.name})!",
            "success",
        )
        return redirect(url_for("admin_students.student_detail", student_id=student.id))

    return render_template(
        "admin/student_re_admit.html",
        form=form,
        student=student,
        current_year=current_year,
        sections=sections,
    )


@admin_students_bp.route("/students/promote", methods=["GET", "POST"])
@login_required
def promote_class():
    """Promote, detain, or mark leaving students across academic years, carrying dues forward."""
    years = AcademicYear.query.order_by(AcademicYear.name.asc()).all()
    classes = ClassLevel.query.order_by(ClassLevel.sort_order.asc(), ClassLevel.id.asc()).all()

    source_year_id = request.values.get("source_year_id", type=int)
    source_class_id = request.values.get("source_class_id", type=int)
    target_year_id = request.values.get("target_year_id", type=int)

    if not source_year_id and years:
        source_year_id = years[0].id
    if not source_class_id and classes:
        source_class_id = classes[0].id
    if not target_year_id and len(years) >= 2:
        # Pick the year immediately following source_year_id if available
        source_idx = next((i for i, y in enumerate(years) if y.id == source_year_id), 0)
        target_year_id = years[min(source_idx + 1, len(years) - 1)].id
    elif not target_year_id and years:
        target_year_id = years[0].id

    source_class = db.session.get(ClassLevel, source_class_id) if source_class_id else None
    next_class = None
    if source_class:
        next_class = (
            ClassLevel.query.filter(ClassLevel.sort_order > source_class.sort_order)
            .order_by(ClassLevel.sort_order.asc())
            .first()
        )
    is_final_class = source_class is not None and next_class is None

    enrollments = []
    if source_year_id and source_class_id:
        enrollments = (
            Enrollment.query.join(Student)
            .filter(
                Enrollment.academic_year_id == source_year_id,
                Enrollment.class_level_id == source_class_id,
                Enrollment.status == "active",
            )
            .order_by(Enrollment.class_roll_no.asc())
            .all()
        )

    next_sections = (
        Section.query.filter_by(class_level_id=next_class.id).order_by(Section.name.asc()).all()
        if next_class
        else []
    )
    same_sections = (
        Section.query.filter_by(class_level_id=source_class.id).order_by(Section.name.asc()).all()
        if source_class
        else []
    )

    if request.method == "POST":
        if not enrollments:
            flash("No active students to process in the selected class and year.", "error")
            return redirect(
                url_for(
                    "admin_students.promote_class",
                    source_year_id=source_year_id,
                    source_class_id=source_class_id,
                    target_year_id=target_year_id,
                )
            )

        if target_year_id == source_year_id and any(
            request.form.get(f"action_{e.id}") in ("promote", "detain") for e in enrollments
        ):
            if not is_final_class:
                flash("Please choose a different target academic year for promotion/detention.", "error")
                return redirect(
                    url_for(
                        "admin_students.promote_class",
                        source_year_id=source_year_id,
                        source_class_id=source_class_id,
                        target_year_id=target_year_id,
                    )
                )

        processed = 0
        for enr in enrollments:
            action = request.form.get(f"action_{enr.id}", "skip")
            if action == "skip":
                continue

            student = enr.student
            pending_dues = calculate_student_fee_summary(student.id, source_year_id)["total_pending"]

            if action == "leave":
                reason = (request.form.get(f"reason_{enr.id}") or "Left at year end").strip()
                enr.status = "left"
                enr.left_on = date.today()
                enr.leave_reason = reason
                student.status = "left"
                log_audit(
                    _actor(),
                    "Enrollment",
                    enr.id,
                    "promote_leave",
                    "active",
                    f"left ({reason})",
                )
                processed += 1
                continue

            if action == "promote" and is_final_class:
                enr.status = "promoted"
                student.status = "passed_out"
                log_audit(
                    _actor(),
                    "Student",
                    student.id,
                    "pass_out",
                    "active",
                    f"passed_out from {source_class.name}",
                )
                processed += 1
                continue

            if action == "promote":
                target_cls = next_class
                target_sec_id = request.form.get(f"next_section_{enr.id}", type=int) or (
                    next_sections[0].id if next_sections else enr.section_id
                )
                enr.status = "promoted"
                adm_type = "promoted"
            elif action == "detain":
                target_cls = source_class
                target_sec_id = request.form.get(f"same_section_{enr.id}", type=int) or enr.section_id
                enr.status = "detained"
                adm_type = "detained"
            else:
                continue

            existing_target = Enrollment.query.filter_by(
                student_id=student.id, academic_year_id=target_year_id
            ).first()
            if existing_target:
                continue

            new_roll = assign_class_roll_no(target_year_id, target_sec_id)
            new_enr = Enrollment(
                student_id=student.id,
                academic_year_id=target_year_id,
                class_level_id=target_cls.id,
                section_id=target_sec_id,
                class_roll_no=new_roll,
                status="active",
                admission_type=adm_type,
                joined_on=date.today(),
                transport_stop_id=enr.transport_stop_id,
            )
            db.session.add(new_enr)
            db.session.flush()

            create_enrollment_charges(
                new_enr,
                is_new_admission=False,
                transport_stop_id=enr.transport_stop_id,
                previous_dues=pending_dues,
            )
            log_audit(
                _actor(),
                "Enrollment",
                new_enr.id,
                action,
                f"{source_class.name} ({source_year_id})",
                f"{target_cls.name} ({target_year_id}), roll={new_roll}, carried_dues={pending_dues}",
            )
            processed += 1

        db.session.commit()
        flash(f"Processed {processed} student(s) in class promotion.", "success")
        return redirect(
            url_for(
                "admin_students.promote_class",
                source_year_id=source_year_id,
                source_class_id=source_class_id,
                target_year_id=target_year_id,
            )
        )

    rows = []
    for enr in enrollments:
        dues = calculate_student_fee_summary(enr.student_id, source_year_id)["total_pending"]
        rows.append({"enrollment": enr, "student": enr.student, "pending_dues": dues})

    return render_template(
        "admin/promote.html",
        years=years,
        classes=classes,
        source_year_id=source_year_id,
        source_class_id=source_class_id,
        target_year_id=target_year_id,
        source_class=source_class,
        next_class=next_class,
        is_final_class=is_final_class,
        next_sections=next_sections,
        same_sections=same_sections,
        rows=rows,
    )


# ---------------------------------------------------------------------------
# Bulk CSV Import & Sample CSV Template
# ---------------------------------------------------------------------------


def _parse_flexible_date(raw: str) -> date:
    """Parse common date formats (YYYY-MM-DD, DD-MM-YYYY, DD/MM/YYYY)."""
    text = (raw or "").strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Invalid date '{text}'. Use YYYY-MM-DD or DD-MM-YYYY.")


def _normalize_gender(raw: str) -> str:
    """Normalize gender text into Male, Female, or Other."""
    val = (raw or "").strip().lower()
    if val in ("m", "male", "boy"):
        return "Male"
    if val in ("f", "female", "girl"):
        return "Female"
    if val in ("o", "other"):
        return "Other"
    raise ValueError(f"Invalid gender '{raw}'. Use Male, Female, or Other.")


@admin_students_bp.route("/students/import/template.csv")
@login_required
def student_import_template():
    """Download a sample CSV template for bulk student import."""
    return make_csv_response(
        "students_import_template.csv",
        [
            "name",
            "father_name",
            "mother_name",
            "date_of_birth",
            "gender",
            "mobile",
            "address",
            "class",
            "section",
            "joined_on",
            "transport_stop",
        ],
        [
            [
                "Aarav Reddy",
                "Srinivas Reddy",
                "Padma Reddy",
                "2014-06-18",
                "Male",
                "9876543210",
                "Raghuram Nagar, Sattenapalle",
                "6",
                "A",
                date.today().isoformat(),
                "Sattenapalle Town",
            ],
            [
                "Divya Sri",
                "Venkatesh K",
                "Anitha K",
                "2018-03-10",
                "Female",
                "9848011223",
                "Bypass Road, Sattenapalle",
                "2",
                "B",
                date.today().isoformat(),
                "",
            ],
        ],
    )


@admin_students_bp.route("/students/import", methods=["GET", "POST"])
@login_required
def student_import():
    """Bulk-import students from a CSV file into the current academic year."""
    current_year = get_current_academic_year()
    if not current_year:
        flash("Please create an academic year before importing students.", "error")
        return redirect(url_for("admin_students.academics"))

    form = StudentImportForm()
    row_errors: list[str] = []

    if form.validate_on_submit():
        raw_bytes = form.csv_file.data.read()
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw_bytes.decode("latin-1")

        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            flash("The uploaded CSV file is empty or missing headers.", "error")
            return render_template("admin/student_import.html", form=form, current_year=current_year, row_errors=[])

        # Normalize headers (lowercase + underscores)
        norm_fields = [re.sub(r"\s+", "_", f.strip().lower()) for f in reader.fieldnames if f]
        required_cols = {
            "name",
            "father_name",
            "mother_name",
            "date_of_birth",
            "gender",
            "mobile",
            "address",
            "class",
            "section",
        }
        missing_cols = sorted(required_cols - set(norm_fields))
        if missing_cols:
            flash(f"Missing required CSV column(s): {', '.join(missing_cols)}", "error")
            return render_template("admin/student_import.html", form=form, current_year=current_year, row_errors=[])

        # Preload classes, sections, and stops for fast lookup
        classes = {c.name.strip().lower(): c for c in ClassLevel.query.all()}
        sections_by_key = {
            (s.class_level_id, s.name.strip().upper()): s for s in Section.query.all()
        }
        stops_by_name = {
            st.name.strip().lower(): st
            for st in TransportStop.query.filter_by(academic_year_id=current_year.id).all()
        }

        parsed_rows: list[dict] = []
        seen_adm_nos: set[str] = set()
        for row_num, raw_row in enumerate(reader, start=2):
            row = {
                re.sub(r"\s+", "_", k.strip().lower()): (v or "").strip()
                for k, v in raw_row.items()
                if k is not None
            }
            if not any(row.values()):
                continue

            try:
                name = row.get("name", "")
                father_name = row.get("father_name", "")
                mother_name = row.get("mother_name", "")
                address = row.get("address", "")
                if not (name and father_name and mother_name and address):
                    raise ValueError("name, father_name, mother_name, and address are required.")

                dob = _parse_flexible_date(row.get("date_of_birth", ""))
                gender = _normalize_gender(row.get("gender", ""))

                digits = re.sub(r"\D", "", row.get("mobile", ""))
                if len(digits) == 12 and digits.startswith("91"):
                    digits = digits[2:]
                if len(digits) != 10:
                    raise ValueError(f"Invalid mobile '{row.get('mobile', '')}'. Must be 10 digits.")

                cls_raw = re.sub(r"(st|nd|rd|th)$", "", row.get("class", "").strip(), flags=re.IGNORECASE)
                cls_obj = classes.get(cls_raw.lower())
                if not cls_obj:
                    raise ValueError(f"Unknown class '{row.get('class', '')}'.")

                sec_name = row.get("section", "").upper()
                sec_obj = sections_by_key.get((cls_obj.id, sec_name))
                if not sec_obj:
                    raise ValueError(f"Section '{sec_name}' not found under class '{cls_obj.name}'.")

                joined_raw = row.get("joined_on", "")
                joined_on = _parse_flexible_date(joined_raw) if joined_raw else date.today()

                stop_raw = row.get("transport_stop", "").lower()
                stop_id = None
                if stop_raw:
                    stop_obj = stops_by_name.get(stop_raw)
                    if not stop_obj:
                        raise ValueError(f"Bus stop '{row.get('transport_stop', '')}' not found in {current_year.name}.")
                    stop_id = stop_obj.id

                custom_adm = row.get("admission_no", "").upper()
                if custom_adm:
                    if custom_adm in seen_adm_nos or Student.query.filter_by(admission_no=custom_adm).first():
                        raise ValueError(f"Duplicate admission_no '{custom_adm}'.")
                    seen_adm_nos.add(custom_adm)

                parsed_rows.append(
                    {
                        "admission_no": custom_adm,
                        "name": name,
                        "father_name": father_name,
                        "mother_name": mother_name,
                        "date_of_birth": dob,
                        "gender": gender,
                        "mobile": digits,
                        "address": address,
                        "class_level_id": cls_obj.id,
                        "section_id": sec_obj.id,
                        "joined_on": joined_on,
                        "transport_stop_id": stop_id,
                    }
                )
            except ValueError as err:
                row_errors.append(f"Row {row_num}: {err}")

        if row_errors:
            flash(f"Import stopped: found {len(row_errors)} error(s). Fix them and upload again.", "error")
            return render_template("admin/student_import.html", form=form, current_year=current_year, row_errors=row_errors)

        if not parsed_rows:
            flash("No student rows found in the CSV file.", "error")
            return render_template("admin/student_import.html", form=form, current_year=current_year, row_errors=[])

        for item in parsed_rows:
            adm_no = item["admission_no"] or generate_admission_no()
            roll_no = assign_class_roll_no(current_year.id, item["section_id"])
            stu = Student(
                admission_no=adm_no,
                name=item["name"],
                father_name=item["father_name"],
                mother_name=item["mother_name"],
                date_of_birth=item["date_of_birth"],
                gender=item["gender"],
                mobile=item["mobile"],
                address=item["address"],
                status="active",
            )
            db.session.add(stu)
            db.session.flush()

            enr = Enrollment(
                student_id=stu.id,
                academic_year_id=current_year.id,
                class_level_id=item["class_level_id"],
                section_id=item["section_id"],
                class_roll_no=roll_no,
                status="active",
                admission_type="new",
                joined_on=item["joined_on"],
                transport_stop_id=item["transport_stop_id"],
            )
            db.session.add(enr)
            db.session.flush()

            create_enrollment_charges(
                enr, is_new_admission=True, transport_stop_id=item["transport_stop_id"]
            )

        log_audit(
            _actor(),
            "Student",
            "bulk_import",
            "import_csv",
            "",
            f"Imported {len(parsed_rows)} student(s) into {current_year.name}",
        )
        db.session.commit()
        flash(f"Successfully imported {len(parsed_rows)} student(s) into {current_year.name}!", "success")
        return redirect(url_for("admin_students.students_list"))

    return render_template("admin/student_import.html", form=form, current_year=current_year, row_errors=row_errors)


# ---------------------------------------------------------------------------
# Class Teacher Assignment (Random Shuffle for 7-10 & 1-6; skip LKG/UKG)
# ---------------------------------------------------------------------------


@admin_students_bp.route("/class-teachers")
@login_required
def class_teachers():
    """View class teacher assignments and generated login credentials."""
    current_year = get_current_academic_year()
    sections = (
        Section.query.join(ClassLevel)
        .filter(~func.upper(ClassLevel.name).in_(["LKG", "UKG"]))
        .order_by(ClassLevel.sort_order.asc(), Section.name.asc())
        .all()
    )
    assignments = {}
    if current_year:
        for a in ClassTeacherAssignment.query.filter_by(academic_year_id=current_year.id).all():
            assignments[a.section_id] = a

    faculty_list = Faculty.query.order_by(Faculty.name.asc()).all()
    generated_creds = session.pop("generated_teacher_creds", [])

    return render_template(
        "admin/class_teachers.html",
        current_year=current_year,
        sections=sections,
        assignments=assignments,
        faculty_list=faculty_list,
        generated_creds=generated_creds,
    )


@admin_students_bp.route("/class-teachers/random-assign", methods=["POST"])
@login_required
def class_teachers_random_assign():
    """Randomly shuffle Higher (7-10) and Primary (1-6) faculty to assign Class Teachers."""
    current_year = get_current_academic_year()
    if not current_year:
        flash("Please create an academic year first.", "error")
        return redirect(url_for("admin_students.academics"))

    all_sections = (
        Section.query.join(ClassLevel)
        .order_by(ClassLevel.sort_order.asc(), Section.name.asc())
        .all()
    )
    higher_sections = [s for s in all_sections if s.class_level.name.strip() in ("7", "8", "9", "10")]
    primary_sections = [s for s in all_sections if s.class_level.name.strip() in ("1", "2", "3", "4", "5", "6")]

    higher_faculty = [
        f for f in Faculty.query.filter_by(teaching_level="higher").all() if f.mobile
    ]
    primary_faculty = [
        f for f in Faculty.query.filter_by(teaching_level="primary").all() if f.mobile
    ]

    if not higher_faculty and not primary_faculty:
        flash("Add faculty members with 10-digit mobile numbers and Primary (1–6) / Higher (7–10) group first.", "error")
        return redirect(url_for("admin_students.class_teachers"))

    rng = SystemRandom()
    rng.shuffle(higher_faculty)
    rng.shuffle(primary_faculty)

    # Clear current year's assignments before saving the new shuffled assignments
    ClassTeacherAssignment.query.filter_by(academic_year_id=current_year.id).delete()
    db.session.flush()

    created_creds: list[dict] = []
    assigned_pairs = list(zip(higher_sections, higher_faculty)) + list(
        zip(primary_sections, primary_faculty)
    )

    for sec, teacher in assigned_pairs:
        temp_password = generate_random_password()
        teacher.set_password(temp_password)
        teacher.must_change_password = True
        db.session.add(
            ClassTeacherAssignment(
                academic_year_id=current_year.id,
                section_id=sec.id,
                faculty_id=teacher.id,
            )
        )
        created_creds.append(
            {
                "class_section": f"Class {sec.class_level.name} - {sec.name}",
                "teacher_name": teacher.name,
                "level": "Higher (7–10)" if teacher.teaching_level == "higher" else "Primary (1–6)",
                "username": teacher.mobile,
                "password": temp_password,
            }
        )

    log_audit(
        _actor(),
        "ClassTeacherAssignment",
        current_year.name,
        "random_assign",
        "",
        f"Assigned {len(created_creds)} class teacher(s)",
    )
    db.session.commit()

    session["generated_teacher_creds"] = created_creds
    unassigned_higher = max(0, len(higher_sections) - len(higher_faculty))
    unassigned_primary = max(0, len(primary_sections) - len(primary_faculty))
    msg = f"Randomly assigned {len(created_creds)} class teacher(s) (LKG & UKG skipped)."
    if unassigned_higher or unassigned_primary:
        msg += f" Note: {unassigned_higher} higher section(s) and {unassigned_primary} primary section(s) still need faculty."
    flash(msg, "success")
    return redirect(url_for("admin_students.class_teachers"))


@admin_students_bp.route("/class-teachers/manual", methods=["POST"])
@login_required
def class_teacher_manual():
    """Manually assign or change a section's class teacher and issue credentials if missing."""
    current_year = get_current_academic_year()
    section_id = request.form.get("section_id", type=int)
    faculty_id = request.form.get("faculty_id", type=int)
    if not current_year or not section_id:
        flash("Invalid section or academic year.", "error")
        return redirect(url_for("admin_students.class_teachers"))

    sec = db.get_or_404(Section, section_id)
    if sec.class_level.name.strip().upper() in ("LKG", "UKG"):
        flash("LKG and UKG do not require class teacher assignments.", "error")
        return redirect(url_for("admin_students.class_teachers"))

    ClassTeacherAssignment.query.filter_by(
        academic_year_id=current_year.id, section_id=sec.id
    ).delete()
    if not faculty_id:
        db.session.commit()
        flash(f"Cleared class teacher for Class {sec.class_level.name}-{sec.name}.", "success")
        return redirect(url_for("admin_students.class_teachers"))

    teacher = db.get_or_404(Faculty, faculty_id)
    if not teacher.mobile:
        flash(f"Please add a 10-digit mobile number for {teacher.name} before assigning.", "error")
        return redirect(url_for("admin_students.class_teachers"))

    # Remove previous assignment if this teacher was assigned elsewhere in the same year
    ClassTeacherAssignment.query.filter_by(
        academic_year_id=current_year.id, faculty_id=teacher.id
    ).delete()
    db.session.flush()

    db.session.add(
        ClassTeacherAssignment(
            academic_year_id=current_year.id, section_id=sec.id, faculty_id=teacher.id
        )
    )
    temp_pw = generate_random_password()
    teacher.set_password(temp_pw)
    teacher.must_change_password = True
    log_audit(
        _actor(),
        "ClassTeacherAssignment",
        sec.id,
        "manual_assign",
        "",
        f"{teacher.name} ({teacher.mobile}) -> {sec.class_level.name}-{sec.name}",
    )
    db.session.commit()
    session["generated_teacher_creds"] = [
        {
            "class_section": f"Class {sec.class_level.name} - {sec.name}",
            "teacher_name": teacher.name,
            "level": teacher.teaching_level,
            "username": teacher.mobile,
            "password": temp_pw,
        }
    ]
    flash(f"Assigned {teacher.name} to Class {sec.class_level.name}-{sec.name}.", "success")
    return redirect(url_for("admin_students.class_teachers"))


@admin_students_bp.route("/class-teachers/reset-password/<int:faculty_id>", methods=["POST"])
@login_required
def class_teacher_reset_password(faculty_id: int):
    """Generate a new temporary random password for a class teacher."""
    teacher = db.get_or_404(Faculty, faculty_id)
    if not teacher.mobile:
        flash("Teacher has no mobile number configured.", "error")
        return redirect(url_for("admin_students.class_teachers"))

    temp_pw = generate_random_password()
    teacher.set_password(temp_pw)
    teacher.must_change_password = True
    log_audit(_actor(), "Faculty", teacher.id, "reset_password", "", f"mobile={teacher.mobile}")
    db.session.commit()

    session["generated_teacher_creds"] = [
        {
            "class_section": "Password Reset",
            "teacher_name": teacher.name,
            "level": teacher.teaching_level,
            "username": teacher.mobile,
            "password": temp_pw,
        }
    ]
    flash(f"Generated a new temporary password for {teacher.name}.", "success")
    return redirect(url_for("admin_students.class_teachers"))


# ---------------------------------------------------------------------------
# Admin Attendance Overview, Drill-Down Editor & Date-Range Report
# ---------------------------------------------------------------------------


@admin_students_bp.route("/attendance")
@login_required
def attendance_overview():
    """View daily Morning & Afternoon attendance status and absentees, filterable class by class."""
    current_year = get_current_academic_year()
    chosen_str = (request.args.get("date") or date.today().isoformat()).strip()
    try:
        chosen_date = date.fromisoformat(chosen_str)
    except ValueError:
        chosen_date = date.today()
        chosen_str = chosen_date.isoformat()

    selected_class_id = request.args.get("class_id", type=int) or 0
    selected_section_id = request.args.get("section_id", type=int) or 0

    classes = ClassLevel.query.order_by(ClassLevel.sort_order.asc()).all()
    all_sections_query = Section.query.join(ClassLevel).order_by(
        ClassLevel.sort_order.asc(), Section.name.asc()
    )
    dropdown_sections = (
        all_sections_query.filter(Section.class_level_id == selected_class_id).all()
        if selected_class_id
        else all_sections_query.all()
    )
    if selected_section_id and selected_class_id:
        chosen_sec = db.session.get(Section, selected_section_id)
        if chosen_sec and chosen_sec.class_level_id != selected_class_id:
            selected_section_id = 0

    sections = all_sections_query.all()
    if selected_class_id:
        sections = [s for s in sections if s.class_level_id == selected_class_id]
    if selected_section_id:
        sections = [s for s in sections if s.id == selected_section_id]

    overview_rows: list[dict] = []
    absentees: list[dict] = []
    total_active_students = 0
    morning_marked_sections = 0
    afternoon_marked_sections = 0

    if current_year:
        assignments = {
            a.section_id: a
            for a in ClassTeacherAssignment.query.filter_by(academic_year_id=current_year.id).all()
        }
        all_recs = AttendanceRecord.query.filter_by(
            academic_year_id=current_year.id,
            attendance_date=chosen_date,
        ).all()
        recs_by_sec: dict[int, list[AttendanceRecord]] = {}
        for r in all_recs:
            recs_by_sec.setdefault(r.section_id, []).append(r)

        enroll_by_sec_stu: dict[tuple[int, int], int] = {
            (e.section_id, e.student_id): e.class_roll_no
            for e in Enrollment.query.filter_by(
                academic_year_id=current_year.id, status="active"
            ).all()
        }

        for sec in sections:
            total_students = Enrollment.query.filter_by(
                academic_year_id=current_year.id, section_id=sec.id, status="active"
            ).count()
            if total_students == 0:
                continue

            total_active_students += total_students
            recs = recs_by_sec.get(sec.id, [])
            morning = [r for r in recs if r.session_slot == "morning"]
            afternoon = [r for r in recs if r.session_slot == "afternoon"]
            ct = assignments.get(sec.id)

            if morning:
                morning_marked_sections += 1
            if afternoon:
                afternoon_marked_sections += 1

            for r in recs:
                if r.status in ("absent", "late"):
                    absentees.append(
                        {
                            "class_section": f"Class {sec.class_level.name} - {sec.name}",
                            "roll_no": enroll_by_sec_stu.get((sec.id, r.student_id), "-"),
                            "student": r.student,
                            "session": "Morning" if r.session_slot == "morning" else "Afternoon",
                            "status": r.status,
                            "remarks": r.remarks,
                        }
                    )

            overview_rows.append(
                {
                    "section": sec,
                    "total": total_students,
                    "teacher": ct.faculty.name if ct else "Unassigned",
                    "m_marked": len(morning) > 0,
                    "m_present": sum(1 for r in morning if r.status == "present"),
                    "m_absent": sum(1 for r in morning if r.status == "absent"),
                    "m_late": sum(1 for r in morning if r.status == "late"),
                    "a_marked": len(afternoon) > 0,
                    "a_present": sum(1 for r in afternoon if r.status == "present"),
                    "a_absent": sum(1 for r in afternoon if r.status == "absent"),
                    "a_late": sum(1 for r in afternoon if r.status == "late"),
                }
            )

    absentees.sort(key=lambda item: (item["class_section"], item["session"], str(item["roll_no"])))

    export_mode = request.args.get("export")
    if export_mode == "csv":
        return make_csv_response(
            f"attendance_{chosen_str}.csv",
            [
                "Class",
                "Section",
                "Class Teacher",
                "Active Students",
                "Morning Marked",
                "Morning Present",
                "Morning Absent",
                "Morning Late",
                "Afternoon Marked",
                "Afternoon Present",
                "Afternoon Absent",
                "Afternoon Late",
            ],
            [
                [
                    r["section"].class_level.name,
                    r["section"].name,
                    r["teacher"],
                    r["total"],
                    "Yes" if r["m_marked"] else "No",
                    r["m_present"],
                    r["m_absent"],
                    r["m_late"],
                    "Yes" if r["a_marked"] else "No",
                    r["a_present"],
                    r["a_absent"],
                    r["a_late"],
                ]
                for r in overview_rows
            ],
        )

    if export_mode == "absentees":
        return make_csv_response(
            f"absentees_{chosen_str}.csv",
            ["Class & Section", "Roll No", "Admission No", "Student", "Session", "Status", "Parent Mobile", "Remarks"],
            [
                [
                    a["class_section"],
                    a["roll_no"],
                    a["student"].admission_no,
                    a["student"].name,
                    a["session"],
                    a["status"].title(),
                    a["student"].mobile,
                    a["remarks"],
                ]
                for a in absentees
            ],
        )

    return render_template(
        "admin/attendance.html",
        chosen_date=chosen_str,
        current_year=current_year,
        classes=classes,
        dropdown_sections=dropdown_sections,
        selected_class_id=selected_class_id,
        selected_section_id=selected_section_id,
        overview_rows=overview_rows,
        absentees=absentees,
        total_active_students=total_active_students,
        morning_marked_sections=morning_marked_sections,
        afternoon_marked_sections=afternoon_marked_sections,
        absent_session_count=sum(1 for a in absentees if a["status"] == "absent"),
    )


@admin_students_bp.route("/attendance/section/<int:section_id>", methods=["GET", "POST"])
@login_required
def attendance_section(section_id: int):
    """Allow Admin to view, mark, or correct Morning/Afternoon attendance for any section."""
    current_year = get_current_academic_year()
    if not current_year:
        flash("Please set a current academic year first.", "error")
        return redirect(url_for("admin_students.academics"))

    section = db.get_or_404(Section, section_id)
    chosen_str = (request.values.get("date") or date.today().isoformat()).strip()
    try:
        chosen_date = date.fromisoformat(chosen_str)
    except ValueError:
        chosen_date = date.today()
        chosen_str = chosen_date.isoformat()

    slot = (request.values.get("session_slot") or "morning").strip().lower()
    if slot not in ("morning", "afternoon"):
        slot = "morning"

    enrollments = get_section_active_enrollments(current_year.id, section.id)

    if request.method == "POST":
        if not enrollments:
            flash("No active students in this section.", "error")
            return redirect(
                url_for(
                    "admin_students.attendance_section",
                    section_id=section.id,
                    date=chosen_str,
                    session_slot=slot,
                )
            )
        counts = save_section_attendance(
            current_year.id, section.id, chosen_date, slot, enrollments, request.form, faculty_id=None
        )
        log_audit(
            _actor(),
            "AttendanceRecord",
            f"{section.id}:{chosen_str}:{slot}",
            "admin_save",
            "",
            f"P={counts['present']}, A={counts['absent']}, L={counts['late']}",
        )
        db.session.commit()
        slot_label = "Morning (1st Period)" if slot == "morning" else "Afternoon (After Lunch)"
        flash(
            f"Saved {slot_label} attendance for Class {section.class_level.name}-{section.name} "
            f"({counts['present']} Present, {counts['absent']} Absent, {counts['late']} Late).",
            "success",
        )
        return redirect(
            url_for(
                "admin_students.attendance_section",
                section_id=section.id,
                date=chosen_str,
                session_slot=slot,
            )
        )

    saved_records = get_saved_attendance_map(current_year.id, section.id, chosen_date, slot)
    morning_status_map = {}
    if slot == "afternoon":
        morning_recs = get_saved_attendance_map(current_year.id, section.id, chosen_date, "morning")
        morning_status_map = {sid: rec.status for sid, rec in morning_recs.items()}

    return render_template(
        "admin/attendance_section.html",
        current_year=current_year,
        section=section,
        enrollments=enrollments,
        chosen_date=chosen_str,
        slot=slot,
        saved_records=saved_records,
        already_marked=len(saved_records) > 0,
        morning_status_map=morning_status_map,
    )


@admin_students_bp.route("/attendance/report")
@login_required
def attendance_report():
    """Date-range attendance percentage report per class/section with <75% highlights."""
    current_year = get_current_academic_year()
    sections = (
        Section.query.join(ClassLevel)
        .order_by(ClassLevel.sort_order.asc(), Section.name.asc())
        .all()
    )
    selected_section_id = request.args.get("section_id", type=int)
    if not selected_section_id and sections:
        selected_section_id = sections[0].id

    today = date.today()
    start_d = parse_iso_date(request.args.get("start_date"), today.replace(day=1))
    end_d = parse_iso_date(request.args.get("end_date"), today)
    week_d = parse_iso_date(request.args.get("week_of"), today)
    start_str = start_d.isoformat()
    end_str = end_d.isoformat()

    selected_section = db.session.get(Section, selected_section_id) if selected_section_id else None
    rows: list[dict] = []
    weekly_dots = None
    if current_year and selected_section:
        rows = build_attendance_summary_rows(current_year.id, selected_section.id, start_d, end_d)
        weekly_dots = build_weekly_dots_report(current_year.id, selected_section.id, week_d)

    if request.args.get("export") == "csv" and selected_section:
        return make_csv_response(
            f"attendance_report_{selected_section.class_level.name}_{selected_section.name}.csv",
            ["Roll No", "Admission No", "Student", "Parent Mobile", "Morning", "Afternoon", "Late", "Absent", "Attendance %"],
            [
                [
                    r["enrollment"].class_roll_no,
                    r["student"].admission_no,
                    r["student"].name,
                    r["student"].mobile,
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
        "admin/attendance_report.html",
        current_year=current_year,
        sections=sections,
        selected_section=selected_section,
        start_date=start_str,
        end_date=end_str,
        rows=rows,
        weekly_dots=weekly_dots,
    )


@admin_students_bp.route("/attendance/long-absentees")
@login_required
def long_absentees():
    """School-wide Long Absentees tracker filterable class by class or across all sections."""
    current_year = get_current_academic_year()
    classes = ClassLevel.query.order_by(ClassLevel.sort_order.asc()).all()
    selected_class_id = request.args.get("class_id", type=int) or 0
    selected_section_id = request.args.get("section_id", type=int) or 0

    sec_query = Section.query.join(ClassLevel).order_by(
        ClassLevel.sort_order.asc(), Section.name.asc()
    )
    sections = (
        sec_query.filter(Section.class_level_id == selected_class_id).all()
        if selected_class_id
        else sec_query.all()
    )
    if selected_section_id and selected_class_id:
        chosen_sec = db.session.get(Section, selected_section_id)
        if chosen_sec and chosen_sec.class_level_id != selected_class_id:
            selected_section_id = 0

    min_days = request.args.get("min_days", type=int) or 3
    if min_days < 1:
        min_days = 1

    today = date.today()
    start_d = parse_iso_date(request.args.get("start_date"), today - timedelta(days=30))
    end_d = parse_iso_date(request.args.get("end_date"), today)
    start_str = start_d.isoformat()
    end_str = end_d.isoformat()

    rows: list[dict] = []
    if current_year:
        rows = build_long_absentees_report(
            current_year.id,
            start_d,
            end_d,
            class_level_id=selected_class_id or None,
            section_id=selected_section_id or None,
            min_absent_days=min_days,
        )

    if request.args.get("export") == "csv":
        return make_csv_response(
            f"long_absentees_{start_str}_to_{end_str}.csv",
            [
                "Class & Section",
                "Roll No",
                "Admission No",
                "Student",
                "Parent Mobile",
                "Current Streak (Days)",
                "Full Absent Days",
                "Absent Sessions",
                "Total Sessions",
                "Attendance %",
                "Last Present Date",
            ],
            [
                [
                    r["class_section"],
                    r["enrollment"].class_roll_no,
                    r["student"].admission_no,
                    r["student"].name,
                    r["student"].mobile,
                    r["current_streak"],
                    r["full_absent_days"],
                    f"{r['absent_sessions']}/{r['total_sessions']}",
                    r["total_sessions"],
                    f"{r['pct']}%",
                    r["last_present"].isoformat() if r["last_present"] else "Never",
                ]
                for r in rows
            ],
        )

    return render_template(
        "admin/attendance_long_absentees.html",
        current_year=current_year,
        classes=classes,
        sections=sections,
        selected_class_id=selected_class_id,
        selected_section_id=selected_section_id,
        min_days=min_days,
        start_date=start_str,
        end_date=end_str,
        rows=rows,
    )


# ---------------------------------------------------------------------------
# School Timetable Management (By Class & Section, By Teacher, Period Timings)
# ---------------------------------------------------------------------------


@admin_students_bp.route("/timetable", methods=["GET", "POST"])
@login_required
def timetable():
    """Manage weekly Mon-Sat class timetables and view any teacher's weekly timetable."""
    current_year = get_current_academic_year()
    if not current_year:
        flash("Please create an academic year first.", "error")
        return redirect(url_for("admin_students.academics"))

    sections = (
        Section.query.join(ClassLevel)
        .order_by(ClassLevel.sort_order.asc(), Section.name.asc())
        .all()
    )
    faculty_list = Faculty.query.order_by(Faculty.name.asc()).all()
    periods = get_ordered_periods()
    teaching_periods = [p for p in periods if not p.is_break]

    view_mode = (request.values.get("view") or "class").strip().lower()
    if view_mode not in ("class", "teacher"):
        view_mode = "class"

    selected_section_id = request.values.get("section_id", type=int)
    if not selected_section_id and sections:
        selected_section_id = sections[0].id
    selected_section = db.session.get(Section, selected_section_id) if selected_section_id else None

    selected_faculty_id = request.values.get("faculty_id", type=int)
    if not selected_faculty_id and faculty_list:
        selected_faculty_id = faculty_list[0].id
    selected_faculty = db.session.get(Faculty, selected_faculty_id) if selected_faculty_id else None

    if request.method == "POST" and view_mode == "class" and selected_section:
        action = request.form.get("action") or "save"
        copy_monday = action == "copy_monday"

        # Check teacher clashes across other sections before committing
        clashes: list[str] = []
        pending_slots: list[tuple[int, int, str, int | None]] = []
        day_names = dict(WEEKDAYS)
        period_labels = {p.period_no: p.label for p in teaching_periods}

        for day_idx, _ in WEEKDAYS:
            source_day = 0 if copy_monday else day_idx
            for p in teaching_periods:
                subj = (request.form.get(f"subject_{source_day}_{p.period_no}") or "").strip()[:80]
                fac_raw = (request.form.get(f"faculty_{source_day}_{p.period_no}") or "").strip()
                fac_id = int(fac_raw) if fac_raw.isdigit() else None

                if fac_id and subj:
                    conflict = TimetableEntry.query.filter(
                        TimetableEntry.academic_year_id == current_year.id,
                        TimetableEntry.day_of_week == day_idx,
                        TimetableEntry.period_no == p.period_no,
                        TimetableEntry.faculty_id == fac_id,
                        TimetableEntry.section_id != selected_section.id,
                    ).first()
                    if conflict:
                        teacher_obj = db.session.get(Faculty, fac_id)
                        t_name = teacher_obj.name if teacher_obj else f"Faculty #{fac_id}"
                        clashes.append(
                            f"{t_name} already teaches Class {conflict.section.class_level.name}-{conflict.section.name} "
                            f"on {day_names[day_idx]} ({period_labels.get(p.period_no, f'P{p.period_no}')})"
                        )
                pending_slots.append((day_idx, p.period_no, subj, fac_id))

        if clashes:
            flash("Timetable not saved due to teacher clash: " + "; ".join(clashes[:4]), "error")
            return redirect(
                url_for("admin_students.timetable", view="class", section_id=selected_section.id)
            )

        existing_map = get_section_timetable_map(current_year.id, selected_section.id)
        for day_idx, p_no, subj, fac_id in pending_slots:
            rec = existing_map.get((day_idx, p_no))
            if not subj and not fac_id:
                if rec is not None:
                    db.session.delete(rec)
                continue
            if rec is None:
                db.session.add(
                    TimetableEntry(
                        academic_year_id=current_year.id,
                        section_id=selected_section.id,
                        day_of_week=day_idx,
                        period_no=p_no,
                        subject=subj or "Class Period",
                        faculty_id=fac_id,
                    )
                )
            else:
                rec.subject = subj or "Class Period"
                rec.faculty_id = fac_id

        log_audit(
            _actor(),
            "TimetableEntry",
            f"section:{selected_section.id}",
            "copy_monday" if copy_monday else "save_timetable",
            "",
            f"Class {selected_section.class_level.name}-{selected_section.name} ({current_year.name})",
        )
        db.session.commit()
        flash(
            f"{'Copied Monday schedule across the week and saved' if copy_monday else 'Saved'} timetable for "
            f"Class {selected_section.class_level.name}-{selected_section.name}.",
            "success",
        )
        return redirect(
            url_for("admin_students.timetable", view="class", section_id=selected_section.id)
        )

    section_map = (
        get_section_timetable_map(current_year.id, selected_section.id)
        if selected_section
        else {}
    )
    teacher_map = (
        get_teacher_timetable_map(current_year.id, selected_faculty.id)
        if selected_faculty
        else {}
    )

    return render_template(
        "admin/timetable.html",
        current_year=current_year,
        view_mode=view_mode,
        weekdays=WEEKDAYS,
        periods=periods,
        sections=sections,
        selected_section=selected_section,
        section_map=section_map,
        faculty_list=faculty_list,
        selected_faculty=selected_faculty,
        teacher_map=teacher_map,
    )


@admin_students_bp.route("/timetable/periods", methods=["POST"])
@login_required
def timetable_periods_update():
    """Update daily school period labels and start/end timings."""
    periods = get_ordered_periods()
    for p in periods:
        lbl = (request.form.get(f"label_{p.id}") or "").strip()[:40]
        st = (request.form.get(f"start_{p.id}") or "").strip()[:20]
        et = (request.form.get(f"end_{p.id}") or "").strip()[:20]
        if lbl:
            p.label = lbl
        if st:
            p.start_time = st
        if et:
            p.end_time = et

    log_audit(_actor(), "TimetablePeriod", "all", "update_timings", "", "Updated bell timings")
    db.session.commit()
    flash("Period timings updated.", "success")
    return redirect(url_for("admin_students.timetable"))
