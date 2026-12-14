"""Public routes for the Vision IIT Foundation School website."""

import os
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from forms import ContactForm, FeeLookupForm
from models import (
    Event,
    Faculty,
    GalleryImage,
    Message,
    Payment,
    Principal,
    SiteSettings,
    Student,
    Topper,
    db,
)
from services.fees import calculate_student_fee_summary, get_students_by_mobile
from utils import amount_in_words, normalize_phone_digits

public_bp = Blueprint("public", __name__)


def _format_marks(marks: float) -> str:
    """Format topper marks cleanly without unnecessary trailing .0."""
    if marks == int(marks):
        return str(int(marks))
    return f"{marks:.1f}"


def _photo_url(filename: str | None) -> str:
    """Return uploaded photo URL or the cute SVG placeholder when missing."""
    if filename:
        upload_path = os.path.join(current_app.config["UPLOAD_FOLDER"], os.path.basename(filename))
        if os.path.isfile(upload_path):
            return url_for("static", filename=f"uploads/{os.path.basename(filename)}")
    return url_for("static", filename="images/placeholder-student.svg")


def _get_topper_filters() -> tuple[list[str], list[int], str, int | None]:
    """Fetch available topper classes and years (newest year first) plus active selection."""
    classes = [
        row[0]
        for row in db.session.query(Topper.class_name)
        .distinct()
        .order_by(Topper.class_name.asc())
        .all()
    ]
    years = [
        row[0]
        for row in db.session.query(Topper.year)
        .distinct()
        .order_by(Topper.year.desc())
        .all()
    ]

    selected_class = request.args.get("topper_class", "").strip()
    if selected_class not in classes and classes:
        selected_class = classes[0]

    selected_year_raw = request.args.get("topper_year", "").strip()
    selected_year: int | None = None
    if selected_year_raw.isdigit() and int(selected_year_raw) in years:
        selected_year = int(selected_year_raw)
    elif years:
        selected_year = years[0]

    return classes, years, selected_class, selected_year


def _query_toppers(class_name: str, year: int | None) -> list[dict]:
    """Query toppers for a class and year, ordered by marks descending with rank."""
    query = Topper.query
    if class_name:
        query = query.filter_by(class_name=class_name)
    if year is not None:
        query = query.filter_by(year=year)

    rows = query.order_by(Topper.marks.desc(), Topper.name.asc()).all()
    return [
        {
            "id": t.id,
            "rank": idx + 1,
            "name": t.name,
            "class_name": t.class_name,
            "year": t.year,
            "section": t.section,
            "roll_number": t.roll_number,
            "marks": _format_marks(t.marks),
            "photo_url": _photo_url(t.photo),
        }
        for idx, t in enumerate(rows)
    ]


@public_bp.route("/", methods=["GET", "POST"])
def index():
    """Render the public homepage and handle contact form submissions."""
    form = ContactForm()
    is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"

    if request.method == "POST":
        if form.validate_on_submit():
            new_msg = Message(
                name=form.name.data.strip(),
                email=form.email.data.strip(),
                phone=(form.phone.data or "").strip(),
                message=form.message.data.strip(),
            )
            db.session.add(new_msg)
            db.session.commit()

            if is_ajax:
                return jsonify(
                    {
                        "ok": True,
                        "message": "Thank you! Your message has flown safely to our school office.",
                    }
                )

            flash("Thank you! Your message has been sent to our school office.", "success")
            return redirect(url_for("public.index", _anchor="contact"))

        if is_ajax:
            return jsonify({"ok": False, "errors": form.errors}), 400
        flash("Please check the highlighted contact form fields and try again.", "error")

    principal = Principal.query.first()
    faculty_list = Faculty.query.order_by(Faculty.id.asc()).all()
    classes, years, selected_class, selected_year = _get_topper_filters()
    toppers = _query_toppers(selected_class, selected_year)
    events = Event.query.order_by(Event.event_date.desc(), Event.id.desc()).all()
    gallery = GalleryImage.query.order_by(GalleryImage.created_at.desc(), GalleryImage.id.desc()).all()
    fee_form = FeeLookupForm()

    return render_template(
        "public/index.html",
        form=form,
        fee_form=fee_form,
        principal=principal,
        faculty_list=faculty_list,
        topper_classes=classes,
        topper_years=years,
        selected_class=selected_class,
        selected_year=selected_year,
        toppers=toppers,
        events=events,
        gallery=gallery,
        photo_url=_photo_url,
    )


@public_bp.route("/api/toppers", methods=["GET"])
def api_toppers():
    """JSON endpoint for smooth class and year topper filtering."""
    class_name = request.args.get("class_name", "").strip()
    year_raw = request.args.get("year", "").strip()
    year = int(year_raw) if year_raw.isdigit() else None
    return jsonify({"toppers": _query_toppers(class_name, year)})


@public_bp.route("/prospectus/download", methods=["GET"])
def download_prospectus():
    """Download the uploaded school prospectus PDF."""
    setting = db.session.get(SiteSettings, "prospectus_pdf")
    if not setting or not setting.value:
        flash("Prospectus PDF is not available right now.", "error")
        return redirect(url_for("public.index", _anchor="admissions"))

    filename = os.path.basename(setting.value)
    file_path = os.path.join(current_app.config["UPLOAD_FOLDER"], filename)
    if not os.path.isfile(file_path):
        flash("Prospectus PDF file could not be found.", "error")
        return redirect(url_for("public.index", _anchor="admissions"))

    return send_from_directory(
        current_app.config["UPLOAD_FOLDER"],
        filename,
        as_attachment=True,
        download_name="Vision_IIT_Foundation_School_Prospectus.pdf",
    )


@public_bp.route("/fees/lookup", methods=["POST"])
def fee_lookup():
    """Verify parent 10-digit mobile and return student/sibling fee summary and receipts."""
    fee_form = FeeLookupForm()
    is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"

    if not fee_form.validate_on_submit():
        if is_ajax:
            return jsonify({"ok": False, "message": "Enter Admission/Receipt No and a valid 10-digit parent mobile."}), 400
        flash("Please enter Admission/Receipt No and a valid 10-digit parent mobile.", "error")
        return redirect(url_for("public.index", _anchor="fees"))

    lookup = fee_form.lookup_id.data.strip()
    clean_lookup = lookup.lstrip("#").strip()
    no_dash_lookup = clean_lookup.replace("-", "")
    phone_input = normalize_phone_digits(fee_form.parent_phone.data)

    student = Student.query.filter(
        db.or_(
            db.func.lower(Student.admission_no) == clean_lookup.lower(),
            db.func.lower(Student.admission_no) == no_dash_lookup.lower(),
        )
    ).first()
    if student is None and clean_lookup.isdigit():
        pay = Payment.query.filter_by(receipt_no=int(clean_lookup)).first()
        if pay is not None:
            student = pay.student
    if student is None:
        matched_by_phone = get_students_by_mobile(phone_input)
        if matched_by_phone and normalize_phone_digits(clean_lookup) == phone_input:
            student = matched_by_phone[0]

    if (
        student is None
        or not phone_input
        or normalize_phone_digits(student.mobile) != phone_input
    ):
        msg = "No matching fee record found for that Admission/Receipt Number and Mobile."
        if is_ajax:
            return jsonify({"ok": False, "message": msg}), 404
        flash(msg, "error")
        return redirect(url_for("public.index", _anchor="fees"))

    # Authorize this session to view/print receipts for all siblings sharing this verified parent mobile.
    siblings = get_students_by_mobile(phone_input)
    session["verified_fee_student_ids"] = [s.id for s in siblings]

    latest_enr = student.enrollments[0] if student.enrollments else None
    summary = calculate_student_fee_summary(
        student.id, latest_enr.academic_year_id if latest_enr else None
    )

    receipt_rows = []
    for sib in siblings:
        for p in sib.payments:
            if p.is_cancelled:
                continue
            receipt_rows.append(
                {
                    "id": p.id,
                    "receipt_no": f"#{p.receipt_no}",
                    "payment_date": p.payment_date.strftime("%d-%b-%Y"),
                    "fee_term": f"{sib.name} ({p.enrollment.class_level.name}-{p.enrollment.section.name} • {p.academic_year.name})",
                    "total_paid": f"{p.total_amount:,.2f}",
                    "payment_mode": p.payment_mode,
                    "print_url": url_for("public.public_fee_receipt", receipt_id=p.id),
                }
            )

    combined_due = sum(
        calculate_student_fee_summary(
            s.id, s.enrollments[0].academic_year_id if s.enrollments else None
        )["total_pending"]
        for s in siblings
    )

    if is_ajax:
        return jsonify(
            {
                "ok": True,
                "student": {
                    "name": student.name if len(siblings) == 1 else f"{student.name} (+{len(siblings) - 1} sibling(s))",
                    "admission_no": student.admission_no,
                    "class_name": latest_enr.class_level.name if latest_enr else "-",
                    "section": latest_enr.section.name if latest_enr else "-",
                    "academic_year": latest_enr.academic_year.name if latest_enr else "-",
                    "annual_fee": f"{summary['total_charged']:,.2f}",
                    "total_paid": f"{summary['total_paid']:,.2f}",
                    "balance_due": f"{combined_due:,.2f}",
                },
                "receipts": receipt_rows,
            }
        )

    if receipt_rows:
        return redirect(receipt_rows[0]["print_url"])
    flash("Student verified, but no fee receipts have been issued yet.", "success")
    return redirect(url_for("public.index", _anchor="fees"))


@public_bp.route("/fees/receipt/<int:receipt_id>", methods=["GET"])
def public_fee_receipt(receipt_id: int):
    """Render a printable fee receipt for a verified parent session or logged-in admin."""
    payment = db.get_or_404(Payment, receipt_id)
    is_admin = bool(session.get("admin_id"))
    allowed_ids = session.get("verified_fee_student_ids") or []
    if not (is_admin or payment.student_id in allowed_ids):
        abort(403)

    summary = calculate_student_fee_summary(payment.student_id, payment.academic_year_id)
    copies = 2 if request.args.get("copies") == "2" else 1
    return render_template(
        "shared/fee_receipt_print.html",
        payment=payment,
        student=payment.student,
        enrollment=payment.enrollment,
        summary=summary,
        copies=copies,
        amount_words=amount_in_words(payment.total_amount),
        back_url=url_for("public.index", _anchor="fees"),
        print_base_url=url_for("public.public_fee_receipt", receipt_id=payment.id),
    )
