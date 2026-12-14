"""Shared helpers for daily attendance and weekly school timetables."""

from datetime import date, timedelta
from models import (
    AttendanceRecord,
    ClassLevel,
    Enrollment,
    Section,
    Student,
    TimetableEntry,
    TimetablePeriod,
    db,
)

WEEKDAYS = [
    (0, "Monday"),
    (1, "Tuesday"),
    (2, "Wednesday"),
    (3, "Thursday"),
    (4, "Friday"),
    (5, "Saturday"),
]


def parse_iso_date(raw_value: str | None, fallback: date) -> date:
    """Safely parse YYYY-MM-DD strings with a fallback date."""
    if not raw_value:
        return fallback
    try:
        return date.fromisoformat(raw_value.strip())
    except ValueError:
        return fallback


def get_section_active_enrollments(academic_year_id: int, section_id: int) -> list[Enrollment]:
    """Return active enrollments for a section ordered by roll number."""
    return (
        Enrollment.query.join(Student)
        .filter(
            Enrollment.academic_year_id == academic_year_id,
            Enrollment.section_id == section_id,
            Enrollment.status == "active",
        )
        .order_by(Enrollment.class_roll_no.asc())
        .all()
    )


def get_saved_attendance_map(
    academic_year_id: int, section_id: int, attendance_date: date, session_slot: str
) -> dict[int, AttendanceRecord]:
    """Return a map of student_id -> AttendanceRecord for a given date and session."""
    records = AttendanceRecord.query.filter_by(
        academic_year_id=academic_year_id,
        section_id=section_id,
        attendance_date=attendance_date,
        session_slot=session_slot,
    ).all()
    return {r.student_id: r for r in records}


def save_section_attendance(
    academic_year_id: int,
    section_id: int,
    attendance_date: date,
    session_slot: str,
    enrollments: list[Enrollment],
    form_data,
    faculty_id: int | None = None,
) -> dict[str, int]:
    """Create or update attendance records for every active student in a section."""
    existing_map = get_saved_attendance_map(
        academic_year_id, section_id, attendance_date, session_slot
    )
    counts = {"present": 0, "absent": 0, "late": 0}

    for enr in enrollments:
        status_val = (form_data.get(f"status_{enr.student_id}") or "present").strip().lower()
        if status_val not in counts:
            status_val = "present"
        remark_val = (form_data.get(f"remarks_{enr.student_id}") or "").strip()[:120]
        counts[status_val] += 1

        rec = existing_map.get(enr.student_id)
        if rec is None:
            db.session.add(
                AttendanceRecord(
                    academic_year_id=academic_year_id,
                    section_id=section_id,
                    student_id=enr.student_id,
                    enrollment_id=enr.id,
                    attendance_date=attendance_date,
                    session_slot=session_slot,
                    status=status_val,
                    remarks=remark_val,
                    marked_by_faculty_id=faculty_id,
                )
            )
        else:
            rec.status = status_val
            rec.remarks = remark_val
            rec.marked_by_faculty_id = faculty_id

    return counts


def build_attendance_summary_rows(
    academic_year_id: int,
    section_id: int,
    start_date: date,
    end_date: date,
) -> list[dict]:
    """Compute Morning, Afternoon, Absent, Late, and % stats for each student in a section."""
    enrollments = get_section_active_enrollments(academic_year_id, section_id)
    records = AttendanceRecord.query.filter(
        AttendanceRecord.academic_year_id == academic_year_id,
        AttendanceRecord.section_id == section_id,
        AttendanceRecord.attendance_date >= start_date,
        AttendanceRecord.attendance_date <= end_date,
    ).all()

    by_student: dict[int, list[AttendanceRecord]] = {}
    for rec in records:
        by_student.setdefault(rec.student_id, []).append(rec)

    rows: list[dict] = []
    for enr in enrollments:
        stu_recs = by_student.get(enr.student_id, [])
        m_recs = [r for r in stu_recs if r.session_slot == "morning"]
        a_recs = [r for r in stu_recs if r.session_slot == "afternoon"]
        m_ok = sum(1 for r in m_recs if r.status in ("present", "late"))
        a_ok = sum(1 for r in a_recs if r.status in ("present", "late"))
        total_sessions = len(m_recs) + len(a_recs)
        pct = round(((m_ok + a_ok) / total_sessions) * 100, 1) if total_sessions > 0 else 0.0
        rows.append(
            {
                "enrollment": enr,
                "student": enr.student,
                "m_present": m_ok,
                "m_total": len(m_recs),
                "a_present": a_ok,
                "a_total": len(a_recs),
                "late": sum(1 for r in stu_recs if r.status == "late"),
                "absent": sum(1 for r in stu_recs if r.status == "absent"),
                "total_sessions": total_sessions,
                "pct": pct,
                "is_low": total_sessions > 0 and pct < 75.0,
            }
        )
    return rows


def get_ordered_periods() -> list[TimetablePeriod]:
    """Return configured school periods & breaks in daily chronological order."""
    return TimetablePeriod.query.order_by(TimetablePeriod.sort_order.asc()).all()


def get_section_timetable_map(
    academic_year_id: int, section_id: int
) -> dict[tuple[int, int], TimetableEntry]:
    """Map (day_of_week, period_no) -> TimetableEntry for a class section."""
    rows = TimetableEntry.query.filter_by(
        academic_year_id=academic_year_id, section_id=section_id
    ).all()
    return {(r.day_of_week, r.period_no): r for r in rows}


def get_teacher_timetable_map(
    academic_year_id: int, faculty_id: int
) -> dict[tuple[int, int], TimetableEntry]:
    """Map (day_of_week, period_no) -> TimetableEntry for a faculty member."""
    rows = TimetableEntry.query.filter_by(
        academic_year_id=academic_year_id, faculty_id=faculty_id
    ).all()
    return {(r.day_of_week, r.period_no): r for r in rows}


def build_weekly_dots_report(
    academic_year_id: int,
    section_id: int,
    anchor_date: date | None = None,
) -> dict:
    """Build a Mon-Sat weekly dot-matrix report and circle totals for a class section."""
    ref = anchor_date or date.today()
    week_start = ref - timedelta(days=ref.weekday())
    week_end = week_start + timedelta(days=5)  # Monday .. Saturday

    week_days = [
        {
            "index": idx,
            "short": WEEKDAYS[idx][1][:3],
            "name": WEEKDAYS[idx][1],
            "date": week_start + timedelta(days=idx),
            "date_iso": (week_start + timedelta(days=idx)).isoformat(),
            "date_label": (week_start + timedelta(days=idx)).strftime("%d %b"),
            "is_today": (week_start + timedelta(days=idx)) == date.today(),
        }
        for idx in range(6)
    ]

    enrollments = get_section_active_enrollments(academic_year_id, section_id)
    records = AttendanceRecord.query.filter(
        AttendanceRecord.academic_year_id == academic_year_id,
        AttendanceRecord.section_id == section_id,
        AttendanceRecord.attendance_date >= week_start,
        AttendanceRecord.attendance_date <= week_end,
    ).all()

    rec_map: dict[tuple[int, date, str], AttendanceRecord] = {
        (r.student_id, r.attendance_date, r.session_slot): r for r in records
    }

    total_p = 0
    total_a = 0
    total_l = 0
    rows: list[dict] = []

    for enr in enrollments:
        days_cells = []
        stu_p = 0
        stu_a = 0
        stu_l = 0
        for d in week_days:
            m_rec = rec_map.get((enr.student_id, d["date"], "morning"))
            a_rec = rec_map.get((enr.student_id, d["date"], "afternoon"))
            m_st = m_rec.status if m_rec else "unmarked"
            a_st = a_rec.status if a_rec else "unmarked"
            for st in (m_st, a_st):
                if st == "present":
                    stu_p += 1
                elif st == "absent":
                    stu_a += 1
                elif st == "late":
                    stu_l += 1

            days_cells.append(
                {
                    "day": d,
                    "morning": m_st,
                    "morning_remark": m_rec.remarks if m_rec else "",
                    "afternoon": a_st,
                    "afternoon_remark": a_rec.remarks if a_rec else "",
                }
            )

        total_p += stu_p
        total_a += stu_a
        total_l += stu_l
        marked = stu_p + stu_a + stu_l
        pct = round(((stu_p + stu_l) / marked) * 100, 1) if marked > 0 else 0.0
        rows.append(
            {
                "enrollment": enr,
                "student": enr.student,
                "days": days_cells,
                "present": stu_p,
                "absent": stu_a,
                "late": stu_l,
                "marked": marked,
                "pct": pct,
                "is_low": marked > 0 and pct < 75.0,
            }
        )

    return {
        "week_start": week_start,
        "week_end": week_end,
        "week_start_iso": week_start.isoformat(),
        "week_label": f"{week_start.strftime('%d %b')} – {week_end.strftime('%d %b %Y')}",
        "prev_week_iso": (week_start - timedelta(days=7)).isoformat(),
        "next_week_iso": (week_start + timedelta(days=7)).isoformat(),
        "this_week_iso": (date.today() - timedelta(days=date.today().weekday())).isoformat(),
        "week_days": week_days,
        "rows": rows,
    }


def build_long_absentees_report(
    academic_year_id: int,
    start_date: date,
    end_date: date,
    class_level_id: int | None = None,
    section_id: int | None = None,
    min_absent_days: int = 3,
    low_pct_threshold: float = 75.0,
) -> list[dict]:
    """Find students across all (or filtered class/section) with multi-day absences, streaks, or <75% attendance."""
    enr_query = (
        Enrollment.query.join(Student)
        .join(Section)
        .join(ClassLevel)
        .filter(
            Enrollment.academic_year_id == academic_year_id,
            Enrollment.status == "active",
        )
    )
    if class_level_id:
        enr_query = enr_query.filter(Enrollment.class_level_id == class_level_id)
    if section_id:
        enr_query = enr_query.filter(Enrollment.section_id == section_id)

    enrollments = enr_query.order_by(
        ClassLevel.sort_order.asc(), Section.name.asc(), Enrollment.class_roll_no.asc()
    ).all()
    if not enrollments:
        return []

    rec_query = AttendanceRecord.query.filter(
        AttendanceRecord.academic_year_id == academic_year_id,
        AttendanceRecord.attendance_date >= start_date,
        AttendanceRecord.attendance_date <= end_date,
    )
    if section_id:
        rec_query = rec_query.filter(AttendanceRecord.section_id == section_id)

    by_student_date: dict[int, dict[date, list[AttendanceRecord]]] = {}
    for rec in rec_query.all():
        by_student_date.setdefault(rec.student_id, {}).setdefault(rec.attendance_date, []).append(rec)

    # Latest date each student was present/late in this academic year
    last_present_map: dict[int, date] = {}
    for stu_id, lp_date in (
        db.session.query(
            AttendanceRecord.student_id,
            db.func.max(AttendanceRecord.attendance_date),
        )
        .filter(
            AttendanceRecord.academic_year_id == academic_year_id,
            AttendanceRecord.attendance_date <= end_date,
            AttendanceRecord.status.in_(("present", "late")),
        )
        .group_by(AttendanceRecord.student_id)
        .all()
    ):
        last_present_map[stu_id] = lp_date

    flagged: list[dict] = []
    for enr in enrollments:
        date_map = by_student_date.get(enr.student_id)
        if not date_map:
            continue

        sorted_dates = sorted(date_map.keys(), reverse=True)
        total_sessions = 0
        ok_sessions = 0
        absent_sessions = 0
        full_absent_days = 0
        any_absent_days = 0

        for d in sorted_dates:
            day_recs = date_map[d]
            total_sessions += len(day_recs)
            day_ok = sum(1 for r in day_recs if r.status in ("present", "late"))
            day_abs = sum(1 for r in day_recs if r.status == "absent")
            ok_sessions += day_ok
            absent_sessions += day_abs
            if day_abs > 0:
                any_absent_days += 1
            if day_abs > 0 and day_ok == 0:
                full_absent_days += 1

        # Consecutive absent days counting back from the student's most recent marked date
        current_streak = 0
        for d in sorted_dates:
            day_recs = date_map[d]
            if any(r.status in ("present", "late") for r in day_recs):
                break
            if any(r.status == "absent" for r in day_recs):
                current_streak += 1

        pct = round((ok_sessions / total_sessions) * 100, 1) if total_sessions > 0 else 0.0
        is_low = total_sessions > 0 and pct < low_pct_threshold

        if current_streak >= min_absent_days or full_absent_days >= min_absent_days or is_low:
            flagged.append(
                {
                    "enrollment": enr,
                    "student": enr.student,
                    "section": enr.section,
                    "class_section": f"Class {enr.section.class_level.name} - {enr.section.name}",
                    "current_streak": current_streak,
                    "full_absent_days": full_absent_days,
                    "any_absent_days": any_absent_days,
                    "absent_sessions": absent_sessions,
                    "total_sessions": total_sessions,
                    "pct": pct,
                    "is_low": is_low,
                    "last_present": last_present_map.get(enr.student_id),
                }
            )

    flagged.sort(
        key=lambda item: (
            -item["current_streak"],
            -item["full_absent_days"],
            -item["absent_sessions"],
            item["pct"],
        )
    )
    return flagged
