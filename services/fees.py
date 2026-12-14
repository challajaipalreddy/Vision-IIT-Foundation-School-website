"""Shared business logic for student records, fee calculations, counters, and audit logs."""

import csv
import io
from flask import Response
from sqlalchemy import func
from models import (
    AcademicYear,
    AuditLog,
    Charge,
    Concession,
    Enrollment,
    FeeHead,
    FeeStructure,
    Payment,
    PaymentAllocation,
    ReceiptCounter,
    Student,
    TransportStop,
    db,
)
from utils import normalize_phone_digits


def log_audit(
    actor: str,
    entity_type: str,
    entity_id: int | str,
    action: str,
    old_value: str = "",
    new_value: str = "",
) -> None:
    """Append an entry to the immutable admin audit log."""
    entry = AuditLog(
        actor=actor or "system",
        entity_type=entity_type,
        entity_id=str(entity_id),
        action=action,
        old_value=str(old_value or ""),
        new_value=str(new_value or ""),
    )
    db.session.add(entry)


def get_current_academic_year() -> AcademicYear | None:
    """Return the AcademicYear currently marked active, or the newest year."""
    current = AcademicYear.query.filter_by(is_current=True).first()
    if current is None:
        current = AcademicYear.query.order_by(AcademicYear.id.desc()).first()
    return current


def peek_next_counter_value(key: str) -> int:
    """Preview the next counter integer without incrementing it."""
    counter = db.session.get(ReceiptCounter, key)
    return (counter.last_value if counter else 0) + 1


def next_counter_value(key: str) -> int:
    """Atomically increment and return the next integer from ReceiptCounter."""
    # Execute atomic UPDATE first so concurrent SQLite transactions stay serialized.
    counter = db.session.get(ReceiptCounter, key)
    if counter is None:
        counter = ReceiptCounter(key=key, last_value=1)
        db.session.add(counter)
        db.session.flush()
        return 1

    db.session.execute(
        db.update(ReceiptCounter)
        .where(ReceiptCounter.key == key)
        .values(last_value=ReceiptCounter.last_value + 1)
    )
    db.session.flush()
    db.session.refresh(counter)
    return counter.last_value


def peek_next_admission_no() -> str:
    """Preview the next auto-generated admission number (e.g., VFS0001)."""
    return f"VFS{peek_next_counter_value('admission_no'):04d}"


def generate_admission_no() -> str:
    """Allocate the next unique, never-reused admission number (VFS0001)."""
    seq = next_counter_value("admission_no")
    candidate = f"VFS{seq:04d}"
    while Student.query.filter_by(admission_no=candidate).first() is not None:
        seq = next_counter_value("admission_no")
        candidate = f"VFS{seq:04d}"
    return candidate


def assign_class_roll_no(academic_year_id: int, section_id: int) -> int:
    """Return the next sequential roll number inside a section for an academic year."""
    current_max = (
        db.session.query(func.max(Enrollment.class_roll_no))
        .filter_by(academic_year_id=academic_year_id, section_id=section_id)
        .scalar()
    )
    return (current_max or 0) + 1


def get_or_create_fee_head(
    name: str, is_one_time: bool = False, applies_to: str = "all", is_optional: bool = False
) -> FeeHead:
    """Fetch a FeeHead by name or create it if missing."""
    head = FeeHead.query.filter(func.lower(FeeHead.name) == name.lower()).first()
    if head is None:
        head = FeeHead(
            name=name,
            is_one_time=is_one_time,
            applies_to=applies_to,
            is_optional=is_optional,
            is_active=True,
        )
        db.session.add(head)
        db.session.flush()
    return head


def create_enrollment_charges(
    enrollment: Enrollment,
    is_new_admission: bool,
    transport_stop_id: int | None = None,
    previous_dues: float = 0.0,
) -> list[Charge]:
    """Create snapshot Charge line items for a student enrollment.

    Later changes to FeeStructure or TransportStop never modify these snapshots.
    """
    created: list[Charge] = []
    structures = (
        FeeStructure.query.join(FeeHead)
        .filter(
            FeeStructure.academic_year_id == enrollment.academic_year_id,
            FeeStructure.class_level_id == enrollment.class_level_id,
            FeeHead.is_active.is_(True),
            FeeHead.is_optional.is_(False),
        )
        .all()
    )

    for fs in structures:
        if fs.amount <= 0:
            continue
        if fs.fee_head.applies_to == "new_only" and not is_new_admission:
            continue
        charge = Charge(
            student_id=enrollment.student_id,
            enrollment_id=enrollment.id,
            academic_year_id=enrollment.academic_year_id,
            fee_head_id=fs.fee_head_id,
            description=fs.fee_head.name,
            amount=round(float(fs.amount), 2),
        )
        db.session.add(charge)
        created.append(charge)

    if transport_stop_id:
        stop = db.session.get(TransportStop, transport_stop_id)
        if stop and stop.amount > 0:
            bus_head = get_or_create_fee_head(
                "Bus", is_one_time=False, applies_to="all", is_optional=True
            )
            bus_charge = Charge(
                student_id=enrollment.student_id,
                enrollment_id=enrollment.id,
                academic_year_id=enrollment.academic_year_id,
                fee_head_id=bus_head.id,
                description=f"Bus ({stop.name})",
                amount=round(float(stop.amount), 2),
            )
            db.session.add(bus_charge)
            created.append(bus_charge)

    if previous_dues and previous_dues > 0:
        dues_head = get_or_create_fee_head(
            "Previous Year Dues", is_one_time=True, applies_to="all", is_optional=False
        )
        dues_charge = Charge(
            student_id=enrollment.student_id,
            enrollment_id=enrollment.id,
            academic_year_id=enrollment.academic_year_id,
            fee_head_id=dues_head.id,
            description="Previous Year Dues",
            amount=round(float(previous_dues), 2),
        )
        db.session.add(dues_charge)
        created.append(dues_charge)

    return created


def calculate_student_fee_summary(
    student_id: int, academic_year_id: int | None = None
) -> dict:
    """Compute per-charge and total fee breakdown dynamically from charges, concessions, and active payments.

    Balance is NEVER stored manually:
    pending per head = charges - concessions - active payment allocations.
    """
    charge_query = Charge.query.filter_by(student_id=student_id)
    concession_query = Concession.query.filter_by(student_id=student_id)
    payment_query = Payment.query.filter_by(student_id=student_id, is_cancelled=False)

    if academic_year_id is not None:
        charge_query = charge_query.filter_by(academic_year_id=academic_year_id)
        concession_query = concession_query.filter_by(academic_year_id=academic_year_id)
        payment_query = payment_query.filter_by(academic_year_id=academic_year_id)

    charges = charge_query.order_by(Charge.id.asc()).all()
    concessions = concession_query.order_by(Concession.id.asc()).all()
    active_payments = payment_query.all()

    # Map active payment allocations per charge_id
    paid_by_charge: dict[int, float] = {}
    for pay in active_payments:
        for alloc in pay.allocations:
            paid_by_charge[alloc.charge_id] = (
                paid_by_charge.get(alloc.charge_id, 0.0) + float(alloc.amount)
            )

    # Head-specific concessions per charge_id
    head_conc_by_charge: dict[int, float] = {}
    account_concessions: list[Concession] = []
    for conc in concessions:
        if conc.charge_id is not None:
            head_conc_by_charge[conc.charge_id] = (
                head_conc_by_charge.get(conc.charge_id, 0.0) + float(conc.amount)
            )
        else:
            account_concessions.append(conc)

    items: list[dict] = []
    for ch in charges:
        charged = round(float(ch.amount), 2)
        direct_conc = min(charged, round(head_conc_by_charge.get(ch.id, 0.0), 2))
        paid = round(paid_by_charge.get(ch.id, 0.0), 2)
        items.append(
            {
                "charge": ch,
                "charge_id": ch.id,
                "fee_head_id": ch.fee_head_id,
                "description": ch.description,
                "academic_year_id": ch.academic_year_id,
                "charged": charged,
                "concession": direct_conc,
                "paid": paid,
                "pending": round(max(0.0, charged - direct_conc - paid), 2),
            }
        )

    # Distribute whole-account concessions across remaining unpaid charge capacity
    extra_account_conc = round(sum(float(c.amount) for c in account_concessions), 2)
    for item in items:
        if extra_account_conc <= 0:
            break
        reducible = round(max(0.0, item["charged"] - item["concession"] - item["paid"]), 2)
        if reducible <= 0:
            continue
        applied = min(reducible, extra_account_conc)
        item["concession"] = round(item["concession"] + applied, 2)
        item["pending"] = round(max(0.0, item["charged"] - item["concession"] - item["paid"]), 2)
        extra_account_conc = round(extra_account_conc - applied, 2)

    total_charged = round(sum(i["charged"] for i in items), 2)
    total_concession = round(sum(i["concession"] for i in items), 2)
    total_paid = round(sum(float(p.total_amount) for p in active_payments), 2)
    total_pending = round(sum(i["pending"] for i in items), 2)

    return {
        "items": items,
        "total_charged": total_charged,
        "total_concession": total_concession,
        "total_paid": total_paid,
        "total_pending": total_pending,
        "concessions": concessions,
    }


def get_students_by_mobile(mobile: str) -> list[Student]:
    """Return all students sharing the same normalized 10-digit parent mobile."""
    norm = normalize_phone_digits(mobile)
    if not norm:
        return []
    return (
        Student.query.filter_by(mobile=norm)
        .order_by(Student.admission_no.asc())
        .all()
    )


def get_siblings_with_dues(student: Student) -> list[dict]:
    """Return sibling records (excluding the given student) along with their total dues."""
    siblings = [s for s in get_students_by_mobile(student.mobile) if s.id != student.id]
    results = []
    for sib in siblings:
        summary = calculate_student_fee_summary(sib.id)
        latest_enr = sib.enrollments[0] if sib.enrollments else None
        results.append(
            {
                "student": sib,
                "latest_enrollment": latest_enr,
                "total_pending": summary["total_pending"],
            }
        )
    return results


def make_csv_response(filename: str, headers: list[str], rows: list[list]) -> Response:
    """Build a downloadable UTF-8 CSV HTTP response."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    return Response(
        buf.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
