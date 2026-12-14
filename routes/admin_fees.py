"""Admin routes for fee setup, concessions, payments, receipts, reports, and audit logs."""

from datetime import date, datetime, timezone
from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from forms import (
    CancelPaymentForm,
    CollectPaymentForm,
    ConcessionForm,
    FeeHeadForm,
    TransportStopForm,
)
from models import (
    AcademicYear,
    AuditLog,
    Charge,
    ClassLevel,
    Concession,
    Enrollment,
    FeeHead,
    FeeStructure,
    Payment,
    PaymentAllocation,
    Section,
    Student,
    TransportStop,
    db,
)
from routes.admin import login_required
from services.fees import (
    calculate_student_fee_summary,
    get_current_academic_year,
    get_students_by_mobile,
    log_audit,
    make_csv_response,
    next_counter_value,
)
from utils import amount_in_words, normalize_phone_digits

admin_fees_bp = Blueprint("admin_fees", __name__, url_prefix="/admin")


def _actor() -> str:
    """Return the logged-in admin username."""
    return session.get("admin_username", "admin")


# ---------------------------------------------------------------------------
# Fee Heads, Class Fee Structure Matrix & Transport Stops
# ---------------------------------------------------------------------------


@admin_fees_bp.route("/fees/setup", methods=["GET", "POST"])
@login_required
def fee_setup():
    """Configure fee heads, class-by-class fee structure per year, and bus stops."""
    years = AcademicYear.query.order_by(AcademicYear.name.desc()).all()
    current_year = get_current_academic_year()
    year_id = request.values.get("academic_year_id", type=int) or (current_year.id if current_year else None)

    classes = ClassLevel.query.order_by(ClassLevel.sort_order.asc()).all()
    heads = FeeHead.query.filter_by(is_active=True).order_by(FeeHead.id.asc()).all()
    editable_heads = [h for h in heads if not h.is_optional and h.name != "Previous Year Dues"]

    if request.method == "POST" and request.form.get("action") == "save_structure" and year_id:
        changed = []
        for cls in classes:
            for head in editable_heads:
                raw_val = (request.form.get(f"amt_{cls.id}_{head.id}") or "0").strip()
                try:
                    amt = round(float(raw_val), 2)
                except ValueError:
                    flash(f"Invalid amount '{raw_val}' for {cls.name} - {head.name}.", "error")
                    return redirect(url_for("admin_fees.fee_setup", academic_year_id=year_id))
                if amt < 0:
                    flash("Fee amounts cannot be negative.", "error")
                    return redirect(url_for("admin_fees.fee_setup", academic_year_id=year_id))

                fs = FeeStructure.query.filter_by(
                    academic_year_id=year_id, class_level_id=cls.id, fee_head_id=head.id
                ).first()
                old_amt = fs.amount if fs else 0.0
                if fs is None:
                    fs = FeeStructure(
                        academic_year_id=year_id,
                        class_level_id=cls.id,
                        fee_head_id=head.id,
                        amount=amt,
                    )
                    db.session.add(fs)
                else:
                    fs.amount = amt
                if old_amt != amt:
                    changed.append(f"{cls.name}/{head.name}: {old_amt}->{amt}")

        if changed:
            log_audit(
                _actor(),
                "FeeStructure",
                year_id,
                "update_matrix",
                "",
                "; ".join(changed),
            )
        db.session.commit()
        flash("Class-wise fee structure saved.", "success")
        return redirect(url_for("admin_fees.fee_setup", academic_year_id=year_id))

    existing_map = {}
    if year_id:
        for fs in FeeStructure.query.filter_by(academic_year_id=year_id).all():
            existing_map[(fs.class_level_id, fs.fee_head_id)] = fs.amount

    stops = (
        TransportStop.query.filter_by(academic_year_id=year_id)
        .order_by(TransportStop.name.asc())
        .all()
        if year_id
        else []
    )

    head_form = FeeHeadForm()
    stop_form = TransportStopForm()
    stop_form.academic_year_id.choices = [(y.id, y.name) for y in years]
    if year_id:
        stop_form.academic_year_id.data = year_id

    return render_template(
        "admin/fee_setup.html",
        years=years,
        year_id=year_id,
        classes=classes,
        heads=heads,
        editable_heads=editable_heads,
        existing_map=existing_map,
        stops=stops,
        head_form=head_form,
        stop_form=stop_form,
    )


@admin_fees_bp.route("/fees/heads/new", methods=["POST"])
@login_required
def fee_head_new():
    """Add a new fee head."""
    form = FeeHeadForm()
    if form.validate_on_submit():
        name = form.name.data.strip()
        if FeeHead.query.filter(db.func.lower(FeeHead.name) == name.lower()).first():
            flash(f"Fee head '{name}' already exists.", "error")
            return redirect(url_for("admin_fees.fee_setup"))

        head = FeeHead(
            name=name,
            is_one_time=form.is_one_time.data,
            applies_to=form.applies_to.data,
            is_optional=form.is_optional.data,
            is_active=True,
        )
        db.session.add(head)
        db.session.flush()
        log_audit(_actor(), "FeeHead", head.id, "create", "", f"{name} ({head.applies_to})")
        db.session.commit()
        flash(f"Fee head '{name}' added.", "success")
    else:
        flash("Please provide a valid fee head name.", "error")
    return redirect(url_for("admin_fees.fee_setup"))


@admin_fees_bp.route("/fees/stops/new", methods=["POST"])
@login_required
def transport_stop_new():
    """Add a bus stop and its fee for an academic year."""
    years = AcademicYear.query.order_by(AcademicYear.name.desc()).all()
    form = TransportStopForm()
    form.academic_year_id.choices = [(y.id, y.name) for y in years]
    if form.validate_on_submit():
        name = form.name.data.strip()
        exists = TransportStop.query.filter(
            TransportStop.academic_year_id == form.academic_year_id.data,
            db.func.lower(TransportStop.name) == name.lower(),
        ).first()
        if exists:
            flash(f"Bus stop '{name}' already exists for that year.", "error")
            return redirect(url_for("admin_fees.fee_setup", academic_year_id=form.academic_year_id.data))

        stop = TransportStop(
            name=name,
            academic_year_id=form.academic_year_id.data,
            amount=round(float(form.amount.data), 2),
        )
        db.session.add(stop)
        db.session.flush()
        log_audit(_actor(), "TransportStop", stop.id, "create", "", f"{name}: {stop.amount}")
        db.session.commit()
        flash(f"Bus stop '{name}' added.", "success")
        return redirect(url_for("admin_fees.fee_setup", academic_year_id=form.academic_year_id.data))

    flash("Invalid bus stop name or amount.", "error")
    return redirect(url_for("admin_fees.fee_setup"))


# ---------------------------------------------------------------------------
# Fees Hub, Sibling/Parent Lookup, Concessions, Payments & Receipt Print/Cancel
# ---------------------------------------------------------------------------


@admin_fees_bp.route("/fees")
@login_required
def fees_hub():
    """Fees ledger by academic year, class, search, and parent mobile sibling lookup."""
    years = AcademicYear.query.order_by(AcademicYear.name.desc()).all()
    current_year = get_current_academic_year()
    year_id = request.args.get("academic_year_id", type=int) or (current_year.id if current_year else None)
    class_id = request.args.get("class_level_id", type=int)
    q = (request.args.get("q") or "").strip()
    parent_mobile = (request.args.get("parent_mobile") or "").strip()

    classes = ClassLevel.query.order_by(ClassLevel.sort_order.asc()).all()

    enr_query = Enrollment.query.join(Student).filter(Enrollment.academic_year_id == year_id) if year_id else Enrollment.query.join(Student)
    if class_id:
        enr_query = enr_query.filter(Enrollment.class_level_id == class_id)
    if q:
        enr_query = enr_query.filter(
            db.or_(
                Student.name.ilike(f"%{q}%"),
                Student.admission_no.ilike(f"%{q}%"),
                Student.mobile.ilike(f"%{q}%"),
            )
        )

    enrollments = enr_query.order_by(Enrollment.class_level_id.asc(), Enrollment.class_roll_no.asc()).all()
    ledger_rows = []
    total_charged = 0.0
    total_paid = 0.0
    total_pending = 0.0
    for enr in enrollments:
        summary = calculate_student_fee_summary(enr.student_id, enr.academic_year_id)
        total_charged += summary["total_charged"]
        total_paid += summary["total_paid"]
        total_pending += summary["total_pending"]
        ledger_rows.append({"enrollment": enr, "student": enr.student, "summary": summary})

    if request.args.get("export") == "csv":
        csv_rows = [
            [
                r["student"].admission_no,
                r["student"].name,
                r["enrollment"].class_level.name,
                r["enrollment"].section.name,
                r["enrollment"].class_roll_no,
                r["student"].mobile,
                f"{r['summary']['total_charged']:.2f}",
                f"{r['summary']['total_concession']:.2f}",
                f"{r['summary']['total_paid']:.2f}",
                f"{r['summary']['total_pending']:.2f}",
            ]
            for r in ledger_rows
        ]
        return make_csv_response(
            "fee_ledger.csv",
            ["Admission No", "Student", "Class", "Section", "Roll No", "Mobile", "Charged", "Concession", "Paid", "Pending"],
            csv_rows,
        )

    sibling_results = []
    sibling_total_due = 0.0
    if parent_mobile:
        for sib in get_students_by_mobile(parent_mobile):
            latest = sib.enrollments[0] if sib.enrollments else None
            sib_sum = calculate_student_fee_summary(
                sib.id, latest.academic_year_id if latest else year_id
            )
            sibling_total_due += sib_sum["total_pending"]
            sibling_results.append({"student": sib, "enrollment": latest, "summary": sib_sum})

    recent_payments = Payment.query.order_by(Payment.receipt_no.desc()).limit(25).all()

    return render_template(
        "admin/fees.html",
        years=years,
        year_id=year_id,
        classes=classes,
        class_id=class_id,
        q=q,
        parent_mobile=parent_mobile,
        ledger_rows=ledger_rows,
        sibling_results=sibling_results,
        sibling_total_due=round(sibling_total_due, 2),
        recent_payments=recent_payments,
        totals={
            "charged": round(total_charged, 2),
            "paid": round(total_paid, 2),
            "pending": round(total_pending, 2),
        },
    )


@admin_fees_bp.route("/fees/concessions/<int:student_id>", methods=["GET", "POST"])
@login_required
def student_concessions(student_id: int):
    """Add a fixed or percentage concession to one fee head or the whole student account."""
    student = db.get_or_404(Student, student_id)
    current_year = get_current_academic_year()
    enr = (
        Enrollment.query.filter_by(student_id=student.id, academic_year_id=current_year.id).first()
        if current_year
        else (student.enrollments[0] if student.enrollments else None)
    )
    if not enr:
        flash("Student has no enrollment record for adding concessions.", "error")
        return redirect(url_for("admin_students.student_detail", student_id=student.id))

    summary = calculate_student_fee_summary(student.id, enr.academic_year_id)
    form = ConcessionForm()
    form.charge_id.choices = [(0, "Whole Account (Current Year)")] + [
        (item["charge_id"], f"{item['description']} (Pending: ₹{item['pending']:,.2f})")
        for item in summary["items"]
    ]

    if form.validate_on_submit():
        target_charge_id = form.charge_id.data or None
        if target_charge_id:
            target_item = next(
                (i for i in summary["items"] if i["charge_id"] == target_charge_id), None
            )
            if not target_item:
                flash("Selected fee head not found for this student.", "error")
                return redirect(url_for("admin_fees.student_concessions", student_id=student.id))
            base_amount = target_item["charged"]
            max_allowed = target_item["pending"]
        else:
            base_amount = summary["total_charged"]
            max_allowed = summary["total_pending"]

        val = float(form.value.data)
        if form.concession_type.data == "percent":
            if val > 100:
                flash("Percentage concession cannot exceed 100%.", "error")
                return render_template("admin/fee_concessions.html", student=student, enrollment=enr, summary=summary, form=form)
            resolved_amount = round(base_amount * (val / 100.0), 2)
        else:
            resolved_amount = round(val, 2)

        if resolved_amount <= 0 or resolved_amount > max_allowed + 0.01:
            flash(
                f"Concession amount (₹{resolved_amount:,.2f}) must be positive and cannot exceed pending dues (₹{max_allowed:,.2f}).",
                "error",
            )
            return render_template("admin/fee_concessions.html", student=student, enrollment=enr, summary=summary, form=form)

        conc = Concession(
            student_id=student.id,
            enrollment_id=enr.id,
            academic_year_id=enr.academic_year_id,
            charge_id=target_charge_id,
            concession_type=form.concession_type.data,
            value=val,
            amount=resolved_amount,
            reason=form.reason.data.strip(),
            added_by=_actor(),
        )
        db.session.add(conc)
        db.session.flush()
        log_audit(
            _actor(),
            "Concession",
            conc.id,
            "create",
            "",
            f"{student.admission_no}: ₹{resolved_amount:.2f} ({conc.reason})",
        )
        db.session.commit()
        flash(f"Concession of ₹{resolved_amount:,.2f} applied.", "success")
        return redirect(url_for("admin_fees.student_concessions", student_id=student.id))

    return render_template(
        "admin/fee_concessions.html", student=student, enrollment=enr, summary=summary, form=form
    )


@admin_fees_bp.route("/fees/collect/<int:student_id>", methods=["GET", "POST"])
@login_required
def collect_payment(student_id: int):
    """Collect full or partial payment across selected pending fee heads in a DB transaction."""
    student = db.get_or_404(Student, student_id)
    current_year = get_current_academic_year()
    year_id = request.values.get("academic_year_id", type=int) or (current_year.id if current_year else None)
    enr = (
        Enrollment.query.filter_by(student_id=student.id, academic_year_id=year_id).first()
        if year_id
        else (student.enrollments[0] if student.enrollments else None)
    )
    if not enr:
        flash("No enrollment found for fee collection.", "error")
        return redirect(url_for("admin_students.student_detail", student_id=student.id))

    summary = calculate_student_fee_summary(student.id, enr.academic_year_id)
    pending_items = [i for i in summary["items"] if i["pending"] > 0]

    form = CollectPaymentForm()
    if request.method == "GET":
        form.payment_date.data = date.today()
        form.total_amount.data = summary["total_pending"]

    if form.validate_on_submit():
        selected_ids = [int(x) for x in request.form.getlist("charge_ids") if x.isdigit()]
        if not selected_ids:
            flash("Please select at least one pending fee head to pay.", "error")
            return render_template(
                "admin/fee_collect.html", student=student, enrollment=enr, summary=summary, pending_items=pending_items, form=form
            )

        selected_items = [i for i in pending_items if i["charge_id"] in selected_ids]
        selected_pending_total = round(sum(i["pending"] for i in selected_items), 2)
        pay_amount = round(float(form.total_amount.data), 2)

        if pay_amount <= 0 or pay_amount > selected_pending_total + 0.01:
            flash(
                f"Payment amount (₹{pay_amount:,.2f}) must be between ₹0.01 and the selected heads' pending total (₹{selected_pending_total:,.2f}).",
                "error",
            )
            return render_template(
                "admin/fee_collect.html", student=student, enrollment=enr, summary=summary, pending_items=pending_items, form=form
            )

        # Allocate payment sequentially across selected heads inside the same transaction
        receipt_no = next_counter_value("receipt_no")
        payment = Payment(
            receipt_no=receipt_no,
            student_id=student.id,
            enrollment_id=enr.id,
            academic_year_id=enr.academic_year_id,
            payment_date=form.payment_date.data,
            total_amount=pay_amount,
            payment_mode=form.payment_mode.data,
            reference_no=(form.reference_no.data or "").strip(),
            remarks=(form.remarks.data or "").strip(),
            received_by=_actor(),
        )
        db.session.add(payment)
        db.session.flush()

        remaining = pay_amount
        for item in selected_items:
            if remaining <= 0:
                break
            alloc_amt = round(min(item["pending"], remaining), 2)
            if alloc_amt > 0:
                db.session.add(
                    PaymentAllocation(
                        payment_id=payment.id,
                        charge_id=item["charge_id"],
                        amount=alloc_amt,
                    )
                )
                remaining = round(remaining - alloc_amt, 2)

        log_audit(
            _actor(),
            "Payment",
            payment.receipt_no,
            "create",
            "",
            f"{student.admission_no}: ₹{pay_amount:.2f} via {payment.payment_mode}",
        )
        db.session.commit()
        flash(f"Receipt #{payment.receipt_no} recorded for ₹{pay_amount:,.2f}.", "success")
        return redirect(url_for("admin_fees.receipt_print", payment_id=payment.id))

    return render_template(
        "admin/fee_collect.html",
        student=student,
        enrollment=enr,
        summary=summary,
        pending_items=pending_items,
        form=form,
    )


@admin_fees_bp.route("/fees/receipts/<int:payment_id>/print")
@login_required
def receipt_print(payment_id: int):
    """Render the printer-friendly white receipt showing paid items and per-head pending dues."""
    payment = db.get_or_404(Payment, payment_id)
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
        back_url=url_for("admin_students.student_detail", student_id=payment.student_id),
        print_base_url=url_for("admin_fees.receipt_print", payment_id=payment.id),
    )


@admin_fees_bp.route("/fees/receipts/<int:payment_id>/cancel", methods=["GET", "POST"])
@login_required
def receipt_cancel(payment_id: int):
    """Cancel an active receipt with a reason; cancelled receipts are kept for audit and excluded from totals."""
    payment = db.get_or_404(Payment, payment_id)
    if payment.is_cancelled:
        flash(f"Receipt #{payment.receipt_no} is already cancelled.", "error")
        return redirect(url_for("admin_students.student_detail", student_id=payment.student_id))

    form = CancelPaymentForm()
    if form.validate_on_submit():
        payment.is_cancelled = True
        payment.cancel_reason = form.cancel_reason.data.strip()
        payment.cancelled_by = _actor()
        payment.cancelled_at = datetime.now(timezone.utc)
        log_audit(
            _actor(),
            "Payment",
            payment.receipt_no,
            "cancel",
            f"active ₹{payment.total_amount:.2f}",
            f"cancelled: {payment.cancel_reason}",
        )
        db.session.commit()
        flash(f"Receipt #{payment.receipt_no} marked as cancelled.", "success")
        return redirect(url_for("admin_students.student_detail", student_id=payment.student_id))

    return render_template("admin/fee_cancel.html", payment=payment, form=form)


# ---------------------------------------------------------------------------
# Reports & CSV Exports
# ---------------------------------------------------------------------------


@admin_fees_bp.route("/reports/strength")
@login_required
def report_strength():
    """Class/section strength breakdown with opening, admissions, transfers, promotions, closing, and YoY %."""
    years = AcademicYear.query.order_by(AcademicYear.name.asc()).all()
    current_year = get_current_academic_year()
    year_id = request.args.get("academic_year_id", type=int) or (current_year.id if current_year else None)

    prev_year = None
    if year_id and years:
        idx = next((i for i, y in enumerate(years) if y.id == year_id), -1)
        if idx > 0:
            prev_year = years[idx - 1]

    sections = (
        Section.query.join(ClassLevel)
        .order_by(ClassLevel.sort_order.asc(), Section.name.asc())
        .all()
    )

    rows = []
    totals = {"opening": 0, "new": 0, "re_adm": 0, "promoted_in": 0, "left": 0, "closing": 0, "prev_closing": 0}
    for sec in sections:
        enrs = (
            Enrollment.query.filter_by(academic_year_id=year_id, section_id=sec.id).all()
            if year_id
            else []
        )
        promoted_in = sum(1 for e in enrs if e.admission_type == "promoted")
        detained_in = sum(1 for e in enrs if e.admission_type == "detained")
        opening = promoted_in + detained_in
        new_adm = sum(1 for e in enrs if e.admission_type == "new")
        re_adm = sum(1 for e in enrs if e.admission_type == "re_admission")
        transfers_out = sum(1 for e in enrs if e.status == "left")
        closing = sum(1 for e in enrs if e.status != "left")

        prev_closing = 0
        if prev_year:
            prev_closing = Enrollment.query.filter(
                Enrollment.academic_year_id == prev_year.id,
                Enrollment.section_id == sec.id,
                Enrollment.status != "left",
            ).count()

        yoy_diff = closing - prev_closing
        yoy_pct = round((yoy_diff / prev_closing) * 100, 1) if prev_closing > 0 else (100.0 if closing > 0 and prev_year else 0.0)

        rows.append(
            {
                "class_name": sec.class_level.name,
                "section_name": sec.name,
                "opening": opening,
                "new_adm": new_adm,
                "re_adm": re_adm,
                "promoted_in": promoted_in,
                "transfers_out": transfers_out,
                "closing": closing,
                "prev_closing": prev_closing,
                "yoy_diff": yoy_diff,
                "yoy_pct": yoy_pct,
            }
        )
        totals["opening"] += opening
        totals["new"] += new_adm
        totals["re_adm"] += re_adm
        totals["promoted_in"] += promoted_in
        totals["left"] += transfers_out
        totals["closing"] += closing
        totals["prev_closing"] += prev_closing

    totals_yoy_diff = totals["closing"] - totals["prev_closing"]
    totals["yoy_diff"] = totals_yoy_diff
    totals["yoy_pct"] = (
        round((totals_yoy_diff / totals["prev_closing"]) * 100, 1)
        if totals["prev_closing"] > 0
        else 0.0
    )

    if request.args.get("export") == "csv":
        csv_rows = [
            [
                r["class_name"],
                r["section_name"],
                r["opening"],
                r["new_adm"],
                r["re_adm"],
                r["promoted_in"],
                r["transfers_out"],
                r["closing"],
                r["prev_closing"],
                f"{r['yoy_diff']:+d} ({r['yoy_pct']:+.1f}%)",
            ]
            for r in rows
        ]
        return make_csv_response(
            "strength_report.csv",
            ["Class", "Section", "Opening", "New Admissions", "Re-admissions", "Promoted In", "Transfers Out", "Closing", "Prev Year", "YoY Change"],
            csv_rows,
        )

    return render_template(
        "admin/report_strength.html",
        years=years,
        year_id=year_id,
        prev_year=prev_year,
        rows=rows,
        totals=totals,
    )


@admin_fees_bp.route("/reports/collection")
@login_required
def report_collection():
    """Fee collection and pending summary by fee head, class, section, and date range."""
    years = AcademicYear.query.order_by(AcademicYear.name.desc()).all()
    current_year = get_current_academic_year()
    year_id = request.args.get("academic_year_id", type=int) or (current_year.id if current_year else None)
    class_id = request.args.get("class_level_id", type=int)
    section_id = request.args.get("section_id", type=int)
    start_date_str = (request.args.get("start_date") or "").strip()
    end_date_str = (request.args.get("end_date") or "").strip()

    start_d = date.fromisoformat(start_date_str) if start_date_str else None
    end_d = date.fromisoformat(end_date_str) if end_date_str else None

    classes = ClassLevel.query.order_by(ClassLevel.sort_order.asc()).all()
    sections = Section.query.join(ClassLevel).order_by(ClassLevel.sort_order.asc(), Section.name.asc()).all()

    enr_q = Enrollment.query.filter_by(academic_year_id=year_id) if year_id else Enrollment.query
    if class_id:
        enr_q = enr_q.filter(Enrollment.class_level_id == class_id)
    if section_id:
        enr_q = enr_q.filter(Enrollment.section_id == section_id)
    enrollments = enr_q.all()
    enr_ids = [e.id for e in enrollments]

    by_head: dict[str, dict] = {}
    if enr_ids:
        charges = Charge.query.filter(Charge.enrollment_id.in_(enr_ids)).all()
        for ch in charges:
            key = ch.fee_head.name
            bucket = by_head.setdefault(
                key, {"head": key, "charged": 0.0, "concession": 0.0, "collected_in_range": 0.0, "total_paid": 0.0}
            )
            bucket["charged"] += ch.amount
            for conc in ch.concessions:
                bucket["concession"] += conc.amount
            for alloc in ch.allocations:
                if alloc.payment.is_cancelled:
                    continue
                bucket["total_paid"] += alloc.amount
                pdate = alloc.payment.payment_date
                if (not start_d or pdate >= start_d) and (not end_d or pdate <= end_d):
                    bucket["collected_in_range"] += alloc.amount

    head_rows = []
    for bucket in sorted(by_head.values(), key=lambda x: x["head"]):
        pending = round(max(0.0, bucket["charged"] - bucket["concession"] - bucket["total_paid"]), 2)
        head_rows.append(
            {
                "head": bucket["head"],
                "charged": round(bucket["charged"], 2),
                "concession": round(bucket["concession"], 2),
                "collected": round(bucket["collected_in_range"], 2),
                "pending": pending,
            }
        )

    if request.args.get("export") == "csv":
        return make_csv_response(
            "fee_collection_report.csv",
            ["Fee Head", "Charged", "Concession", "Collected (Date Range)", "Pending"],
            [[r["head"], r["charged"], r["concession"], r["collected"], r["pending"]] for r in head_rows],
        )

    return render_template(
        "admin/report_collection.html",
        years=years,
        year_id=year_id,
        classes=classes,
        sections=sections,
        class_id=class_id,
        section_id=section_id,
        start_date=start_date_str,
        end_date=end_date_str,
        head_rows=head_rows,
    )


@admin_fees_bp.route("/reports/defaulters")
@login_required
def report_defaulters():
    """List students with pending dues strictly above the admin-specified threshold."""
    current_year = get_current_academic_year()
    years = AcademicYear.query.order_by(AcademicYear.name.desc()).all()
    year_id = request.args.get("academic_year_id", type=int) or (current_year.id if current_year else None)
    min_due = request.args.get("min_due", default=0.0, type=float)
    if min_due < 0:
        min_due = 0.0

    enrollments = (
        Enrollment.query.join(Student)
        .filter(Enrollment.academic_year_id == year_id)
        .order_by(Enrollment.class_level_id.asc(), Enrollment.class_roll_no.asc())
        .all()
        if year_id
        else []
    )
    defaulters = []
    for enr in enrollments:
        summary = calculate_student_fee_summary(enr.student_id, enr.academic_year_id)
        if summary["total_pending"] > min_due:
            defaulters.append({"enrollment": enr, "student": enr.student, "summary": summary})

    if request.args.get("export") == "csv":
        return make_csv_response(
            "defaulters.csv",
            ["Admission No", "Student", "Class", "Section", "Roll No", "Mobile", "Charged", "Paid", "Pending Due"],
            [
                [
                    d["student"].admission_no,
                    d["student"].name,
                    d["enrollment"].class_level.name,
                    d["enrollment"].section.name,
                    d["enrollment"].class_roll_no,
                    d["student"].mobile,
                    f"{d['summary']['total_charged']:.2f}",
                    f"{d['summary']['total_paid']:.2f}",
                    f"{d['summary']['total_pending']:.2f}",
                ]
                for d in defaulters
            ],
        )

    return render_template(
        "admin/report_defaulters.html",
        years=years,
        year_id=year_id,
        min_due=min_due,
        defaulters=defaulters,
    )


@admin_fees_bp.route("/reports/daybook")
@login_required
def report_daybook():
    """Show all receipts for a chosen date with totals by payment mode."""
    chosen_str = (request.args.get("date") or date.today().isoformat()).strip()
    try:
        chosen_date = date.fromisoformat(chosen_str)
    except ValueError:
        chosen_date = date.today()
        chosen_str = chosen_date.isoformat()

    receipts = (
        Payment.query.filter_by(payment_date=chosen_date)
        .order_by(Payment.receipt_no.asc())
        .all()
    )
    mode_totals: dict[str, float] = {}
    grand_total = 0.0
    for pay in receipts:
        if not pay.is_cancelled:
            mode_totals[pay.payment_mode] = round(
                mode_totals.get(pay.payment_mode, 0.0) + pay.total_amount, 2
            )
            grand_total = round(grand_total + pay.total_amount, 2)

    if request.args.get("export") == "csv":
        return make_csv_response(
            f"daybook_{chosen_str}.csv",
            ["Receipt No", "Admission No", "Student", "Class", "Mode", "Reference", "Amount", "Status"],
            [
                [
                    p.receipt_no,
                    p.student.admission_no,
                    p.student.name,
                    f"{p.enrollment.class_level.name}-{p.enrollment.section.name}",
                    p.payment_mode,
                    p.reference_no,
                    f"{p.total_amount:.2f}",
                    "Cancelled" if p.is_cancelled else "Active",
                ]
                for p in receipts
            ],
        )

    return render_template(
        "admin/report_daybook.html",
        chosen_date=chosen_str,
        receipts=receipts,
        mode_totals=mode_totals,
        grand_total=grand_total,
    )


@admin_fees_bp.route("/audit-logs")
@login_required
def audit_logs():
    """View immutable audit logs filterable by date range and admin username."""
    start_str = (request.args.get("start_date") or "").strip()
    end_str = (request.args.get("end_date") or "").strip()
    actor = (request.args.get("actor") or "").strip()

    query = AuditLog.query
    if actor:
        query = query.filter(AuditLog.actor == actor)
    if start_str:
        start_dt = datetime.combine(date.fromisoformat(start_str), datetime.min.time(), tzinfo=timezone.utc)
        query = query.filter(AuditLog.created_at >= start_dt)
    if end_str:
        end_dt = datetime.combine(date.fromisoformat(end_str), datetime.max.time(), tzinfo=timezone.utc)
        query = query.filter(AuditLog.created_at <= end_dt)

    logs = query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(250).all()
    actors = [r[0] for r in db.session.query(AuditLog.actor).distinct().order_by(AuditLog.actor.asc()).all()]

    if request.args.get("export") == "csv":
        return make_csv_response(
            "audit_logs.csv",
            ["Time (UTC)", "User", "Entity", "ID", "Action", "Old Value", "New Value"],
            [
                [
                    l.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                    l.actor,
                    l.entity_type,
                    l.entity_id,
                    l.action,
                    l.old_value,
                    l.new_value,
                ]
                for l in logs
            ],
        )

    return render_template(
        "admin/audit_logs.html",
        logs=logs,
        actors=actors,
        actor=actor,
        start_date=start_str,
        end_date=end_str,
    )
