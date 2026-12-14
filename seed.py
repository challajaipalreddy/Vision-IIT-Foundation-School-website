"""Sample seed data so Vision IIT Foundation School looks complete on first run."""

from datetime import date, timedelta
import os
import random
import uuid
from PIL import Image, ImageDraw
from models import (
    AcademicYear,
    ClassLevel,
    Enrollment,
    Event,
    Faculty,
    FeeHead,
    FeeStructure,
    GalleryImage,
    Payment,
    PaymentAllocation,
    Principal,
    Section,
    SiteSettings,
    Student,
    Topper,
    TransportStop,
    db,
)
from services.fees import (
    assign_class_roll_no,
    calculate_student_fee_summary,
    create_enrollment_charges,
    generate_admission_no,
    log_audit,
    next_counter_value,
)


DEFAULT_SETTINGS = {
    "school_name": "Vision IIT Foundation School",
    "hero_tagline": "Strong Foundations, Curious Minds & Academic Excellence (Grades 1–10)",
    "hero_mascot_message": "Hoo-ray! Welcome to Vision IIT Foundation School, Sattenapalle!",
    "accent_color": "#1F3A93",
    "about_history": (
        "Established in 2010 in Sattenapalle (Palnadu district, Andhra Pradesh), "
        "Vision IIT Foundation School is a co-educational, English-medium institution "
        "(UDISE: 28171590981) serving Grades 1 to 10. With 8 bright instructional classrooms, "
        "a safe walled campus, clean drinking water, separate facilities, and wheelchair-accessible "
        "entry and parking, we nurture young learners into confident scholars."
    ),
    "about_vision": (
        "To build joyful, conceptually strong foundations in mathematics, science, and languages "
        "for every child in Sattenapalle and Palnadu district—empowering students to excel in "
        "school board exams and future competitive pathways."
    ),
    "about_mission": (
        "To combine caring mentorship, activity-based classroom learning, regular IIT-foundation "
        "problem solving, and strong character values in a safe, inclusive environment where every "
        "student feels inspired to ask questions and grow."
    ),
    "stat_years_excellence": "16",
    "stat_teachers": "24",
    "stat_students": "480",
    "stat_toppers": "135",
    "admissions_how_to_apply": (
        "Visit the school campus on Bypass Rd (opposite Kakatiya Kalyana Mandapam) or submit an online inquiry.\n"
        "Collect and complete the Admissions Application Form along with the prospectus.\n"
        "Submit previous class report card, transfer certificate, and birth certificate copies.\n"
        "Attend a friendly student interaction and parent orientation session.\n"
        "Confirm enrollment by completing admission formalities at the school office."
    ),
    "admissions_eligibility": (
        "Admissions are open for Grades 1 to 10 (English Medium). Age and prior grade completion "
        "follow Andhra Pradesh state schooling guidelines. Foundation bridge support is available "
        "for new students joining Grades 6–9."
    ),
    "admissions_important_dates": (
        "Applications Open: January 15 | Campus Tour & Interaction: March 10–30 | "
        "New Academic Session Begins: June 12"
    ),
    "address": (
        "95V4+344, Bypass Rd, opp. kakatiya kalayana mandapam, "
        "Sattenapalle, Andhra Pradesh 522403"
    ),
    "phone": "+91 8641-234567",
    "email": "visioniitfoundationschool@gmail.com",
    "map_embed_url": (
        "https://maps.google.com/maps?q=95V4%2B344%2C+Bypass+Rd%2C+opp.+kakatiya+kalayana+mandapam%2C+"
        "Sattenapalle%2C+Andhra+Pradesh+522403&t=&z=16&ie=UTF8&iwloc=&output=embed"
    ),
    "social_facebook": "https://facebook.com",
    "social_instagram": "https://instagram.com",
    "social_youtube": "https://youtube.com",
}


def _create_sample_image(upload_folder: str, prefix: str, bg_rgb: tuple[int, int, int], accent_rgb: tuple[int, int, int], label: str) -> str:
    """Generate a clean sample PNG illustration so first-run photos load locally."""
    os.makedirs(upload_folder, exist_ok=True)
    filename = f"{prefix}_{uuid.uuid4().hex[:8]}.png"
    path = os.path.join(upload_folder, filename)

    img = Image.new("RGB", (640, 480), bg_rgb)
    draw = ImageDraw.Draw(img)

    # Decorative geometric circles and card frame
    draw.ellipse((420, -40, 680, 220), fill=accent_rgb)
    draw.ellipse((-50, 310, 190, 540), fill=accent_rgb)
    draw.rounded_rectangle((44, 44, 596, 436), radius=32, outline=(255, 255, 255), width=6)

    # Simple smiling emblem in the center
    draw.ellipse((245, 115, 395, 265), fill=(255, 255, 255))
    draw.ellipse((292, 165, 308, 181), fill=(31, 58, 147))
    draw.ellipse((332, 165, 348, 181), fill=(31, 58, 147))
    draw.arc((292, 185, 348, 225), start=15, end=165, fill=(31, 58, 147), width=5)

    # Banner pill
    draw.rounded_rectangle((130, 305, 510, 375), radius=24, fill=(255, 255, 255))
    draw.text((160, 332), label, fill=(31, 58, 147))

    img.save(path, format="PNG", optimize=True)
    return filename


def _create_sample_pdf(upload_folder: str) -> str:
    """Write a minimal valid PDF prospectus file so downloads work out of the box."""
    os.makedirs(upload_folder, exist_ok=True)
    filename = f"prospectus_sample_{uuid.uuid4().hex[:8]}.pdf"
    path = os.path.join(upload_folder, filename)

    stream_text = (
        "BT /F1 18 Tf 50 740 Td (Vision IIT Foundation School - Prospectus) Tj "
        "0 -32 Td /F1 12 Tf (Address: Bypass Rd, Sattenapalle, AP 522403) Tj "
        "0 -22 Td (Grades 1 to 10 | English Medium | Established 2010) Tj "
        "0 -22 Td (Email: visioniitfoundationschool@gmail.com) Tj "
        "0 -22 Td (UDISE Code: 28171590981) Tj ET"
    )
    objects = [
        "1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        "2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        "3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream_text)} >> stream\n{stream_text}\nendstream endobj\n",
        "5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]

    pdf_parts = ["%PDF-1.4\n"]
    offsets = [0]
    for obj in objects:
        offsets.append(sum(len(p.encode("latin-1")) for p in pdf_parts))
        pdf_parts.append(obj)

    xref_pos = sum(len(p.encode("latin-1")) for p in pdf_parts)
    pdf_parts.append(f"xref\n0 {len(objects) + 1}\n")
    pdf_parts.append("0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf_parts.append(f"{offset:010d} 00000 n \n")
    pdf_parts.append(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n"
    )

    with open(path, "wb") as fh:
        fh.write("".join(pdf_parts).encode("latin-1"))
    return filename


def seed_sample_data(upload_folder: str) -> None:
    """Populate default settings and sample data if tables are currently empty."""
    for key, value in DEFAULT_SETTINGS.items():
        if db.session.get(SiteSettings, key) is None:
            db.session.add(SiteSettings(key=key, value=value))

    if not SiteSettings.query.filter_by(key="prospectus_pdf").first():
        pdf_name = _create_sample_pdf(upload_folder)
        db.session.add(SiteSettings(key="prospectus_pdf", value=pdf_name))

    if Principal.query.count() == 0:
        db.session.add(
            Principal(
                name="Dr. Srinivasa Rao",
                message=(
                    "Welcome to Vision IIT Foundation School! Since 2010, our goal has been "
                    "to make learning joyful while building rock-solid analytical skills in "
                    "every child from Grade 1 to Grade 10. Together with our dedicated teachers "
                    "and supportive parents, we help students dream big and achieve with confidence."
                ),
                photo=_create_sample_image(
                    upload_folder, "principal", (232, 242, 255), (79, 195, 247), "Principal"
                ),
            )
        )

    if Faculty.query.count() == 0:
        faculty_samples = [
            ("K. Lakshmi Narayana", 14, "IIT Foundation Mathematics", "9000010001", "higher", (255, 244, 214), (255, 201, 60)),
            ("M. Anitha Kumari", 11, "Physics & General Science", "9000010002", "higher", (226, 247, 255), (79, 195, 247)),
            ("R. Venkata Subbaiah", 9, "Chemistry & Lab Activities", "9000010003", "primary", (232, 248, 234), (76, 175, 80)),
            ("S. Padmavathi", 12, "English & Communication", "9000010004", "primary", (255, 232, 237), (255, 122, 138)),
        ]
        for name, exp, subj, mobile, level, bg, acc in faculty_samples:
            db.session.add(
                Faculty(
                    name=name,
                    years_experience=exp,
                    subject=subj,
                    mobile=mobile,
                    teaching_level=level,
                    photo=_create_sample_image(upload_folder, "faculty", bg, acc, subj[:26]),
                )
            )

    if Topper.query.count() == 0:
        topper_samples = [
            ("Aarav Reddy", "10th", 2026, "A", "VFS10-01", 592.0),
            ("Divya Sri K.", "10th", 2026, "A", "VFS10-04", 587.0),
            ("Karthikeya N.", "10th", 2026, "B", "VFS10-18", 581.0),
            ("Sneha Priya M.", "10th", 2026, "B", "VFS10-22", 574.0),
            ("Rohan Varma", "9th", 2026, "A", "VFS09-02", 584.0),
            ("Harshini P.", "9th", 2026, "A", "VFS09-07", 579.0),
            ("Sai Charan T.", "9th", 2026, "B", "VFS09-15", 572.0),
            ("Meghana Devi", "10th", 2025, "A", "VFS10-03", 589.0),
            ("Pranav Sai", "10th", 2025, "A", "VFS10-09", 583.0),
            ("Niharika G.", "10th", 2025, "B", "VFS10-14", 578.0),
            ("Tejaswi R.", "9th", 2025, "A", "VFS09-05", 580.0),
            ("Vikram Aditya", "9th", 2025, "B", "VFS09-19", 574.0),
        ]
        palettes = [
            ((255, 246, 214), (255, 201, 60)),
            ((228, 245, 255), (79, 195, 247)),
            ((232, 248, 234), (76, 175, 80)),
            ((255, 232, 238), (255, 122, 138)),
        ]
        for idx, (name, cls_name, yr, sec, roll, marks) in enumerate(topper_samples):
            bg, acc = palettes[idx % len(palettes)]
            db.session.add(
                Topper(
                    name=name,
                    class_name=cls_name,
                    year=yr,
                    section=sec,
                    roll_number=roll,
                    marks=marks,
                    photo=_create_sample_image(
                        upload_folder, "topper", bg, acc, f"{cls_name} - {yr}"
                    ),
                )
            )

    if Event.query.count() == 0:
        events_samples = [
            (
                "Annual Science & IIT Foundation Expo 2026",
                date(2026, 11, 14),
                "Students from Grades 1–10 showcased working robotics, solar energy, and geometry models for parents and guests.",
                (228, 245, 255),
                (79, 195, 247),
            ),
            (
                "Mathematics Olympiad Workshop",
                date(2026, 9, 5),
                "Interactive problem-solving camp celebrating Teachers' Day with logic puzzles and team math relays.",
                (255, 244, 214),
                (255, 201, 60),
            ),
            (
                "Independence Day Cultural & Quiz Fiesta",
                date(2026, 8, 15),
                "Flag hoisting, patriotic songs, and an inter-house quiz on Indian scientists and freedom fighters.",
                (232, 248, 234),
                (76, 175, 80),
            ),
            (
                "Welcome Assembly & Orientation Day",
                date(2026, 6, 12),
                "Warm welcome for our new academic batch across Grades 1 to 10 with parent orientation and classroom tours.",
                (255, 232, 237),
                (255, 122, 138),
            ),
        ]
        for title, ev_date, desc, bg, acc in events_samples:
            db.session.add(
                Event(
                    title=title,
                    event_date=ev_date,
                    description=desc,
                    image=_create_sample_image(upload_folder, "event", bg, acc, title[:26]),
                )
            )

    if GalleryImage.query.count() == 0:
        gallery_samples = [
            ("Bright Classrooms & Smart Learning", (228, 245, 255), (79, 195, 247)),
            ("IIT Foundation Math Olympiad Winners", (255, 244, 214), (255, 201, 60)),
            ("Hands-On Science Discovery Lab", (232, 248, 234), (76, 175, 80)),
            ("Annual Sports & Joyful Games Day", (255, 232, 237), (255, 122, 138)),
            ("Reading Corner & Story Hour", (238, 242, 255), (31, 58, 147)),
            ("Green & Safe Campus at Sattenapalle", (232, 248, 234), (76, 175, 80)),
        ]
        for caption, bg, acc in gallery_samples:
            db.session.add(
                GalleryImage(
                    image=_create_sample_image(upload_folder, "gallery", bg, acc, caption[:28]),
                    caption=caption,
                )
            )

    seed_academic_defaults()
    db.session.commit()


def seed_academic_defaults() -> tuple[AcademicYear, AcademicYear]:
    """Ensure default academic years, classes (LKG..10), sections, fee heads, stops, and fee structure exist."""
    y_prev = AcademicYear.query.filter_by(name="2025-26").first()
    if y_prev is None:
        y_prev = AcademicYear(name="2025-26", is_current=False)
        db.session.add(y_prev)

    y_curr = AcademicYear.query.filter_by(name="2026-27").first()
    if y_curr is None:
        has_current = AcademicYear.query.filter_by(is_current=True).first() is not None
        y_curr = AcademicYear(name="2026-27", is_current=not has_current)
        db.session.add(y_curr)
    db.session.flush()

    class_names = ["LKG", "UKG"] + [str(n) for n in range(1, 11)]
    classes: list[ClassLevel] = []
    for idx, cname in enumerate(class_names, start=1):
        cls = ClassLevel.query.filter_by(name=cname).first()
        if cls is None:
            cls = ClassLevel(name=cname, sort_order=idx)
            db.session.add(cls)
            db.session.flush()
        classes.append(cls)
        for sec_name in ("A", "B", "C"):
            if Section.query.filter_by(class_level_id=cls.id, name=sec_name).first() is None:
                db.session.add(Section(class_level_id=cls.id, name=sec_name))

    head_defs = [
        ("Admission", True, "new_only", False),
        ("Tuition", False, "all", False),
        ("IIT Foundation", False, "all", False),
        ("Exam & Lab", False, "all", False),
        ("Bus", False, "all", True),
    ]
    heads: dict[str, FeeHead] = {}
    for hname, one_time, applies_to, optional in head_defs:
        head = FeeHead.query.filter_by(name=hname).first()
        if head is None:
            head = FeeHead(
                name=hname,
                is_one_time=one_time,
                applies_to=applies_to,
                is_optional=optional,
                is_active=True,
            )
            db.session.add(head)
            db.session.flush()
        heads[hname] = head

    for yr_idx, yr in enumerate((y_prev, y_curr)):
        bump = yr_idx * 1000
        for cls in classes:
            base_tuition = 12000 + (cls.sort_order - 1) * 1200 + bump
            iit_amt = 0 if cls.sort_order <= 5 else (3000 + (cls.sort_order - 6) * 500)
            struct_amounts = {
                "Admission": 2500.0,
                "Tuition": float(base_tuition),
                "IIT Foundation": float(iit_amt),
                "Exam & Lab": 1200.0,
            }
            for hname, amt in struct_amounts.items():
                head = heads[hname]
                if (
                    FeeStructure.query.filter_by(
                        academic_year_id=yr.id, class_level_id=cls.id, fee_head_id=head.id
                    ).first()
                    is None
                ):
                    db.session.add(
                        FeeStructure(
                            academic_year_id=yr.id,
                            class_level_id=cls.id,
                            fee_head_id=head.id,
                            amount=amt,
                        )
                    )

        default_stops = [
            ("Sattenapalle Town", 3600.0),
            ("Bypass Road", 3000.0),
            ("Phirangipuram", 5400.0),
            ("Krosuru", 6000.0),
        ]
        for sname, samt in default_stops:
            if TransportStop.query.filter_by(academic_year_id=yr.id, name=sname).first() is None:
                db.session.add(
                    TransportStop(academic_year_id=yr.id, name=sname, amount=samt)
                )

    db.session.flush()
    return y_prev, y_curr


def seed_demo_data() -> int:
    """Seed LKG to 10 (sections A & B, 10 Faker students/section), transfers, re-admissions, and payments."""
    from faker import Faker

    fake = Faker("en_IN")
    Faker.seed(2026)
    rng = random.Random(2026)

    y_prev, y_curr = seed_academic_defaults()
    if Student.query.count() > 0:
        db.session.commit()
        return 0

    classes = ClassLevel.query.order_by(ClassLevel.sort_order.asc()).all()
    stops_curr = TransportStop.query.filter_by(academic_year_id=y_curr.id).all()
    stops_prev = TransportStop.query.filter_by(academic_year_id=y_prev.id).all()

    created_students: list[Student] = []
    shared_mobiles = ["9876543210", "9848011223", "9989044556", "9440123456"]

    for cls in classes:
        for sec_name in ("A", "B"):
            sec = Section.query.filter_by(class_level_id=cls.id, name=sec_name).first()
            if not sec:
                continue
            for idx in range(10):
                # Share a few mobiles so sibling lookup has realistic demo families
                if idx == 0 and cls.sort_order in (3, 7):
                    mobile = shared_mobiles[0]
                elif idx == 1 and cls.sort_order in (4, 9):
                    mobile = shared_mobiles[1]
                else:
                    mobile = f"9{rng.randint(100000000, 999999999)}"

                gender = rng.choice(["Male", "Female"])
                stu = Student(
                    admission_no=generate_admission_no(),
                    name=fake.first_name() + " " + fake.last_name(),
                    father_name=fake.name_male(),
                    mother_name=fake.name_female(),
                    date_of_birth=date(2020 - min(cls.sort_order, 11), rng.randint(1, 12), rng.randint(1, 28)),
                    gender=gender,
                    mobile=mobile,
                    address=f"{fake.street_address()}, Sattenapalle, AP 522403",
                    status="active",
                )
                db.session.add(stu)
                db.session.flush()
                created_students.append(stu)

                stop = rng.choice(stops_curr) if stops_curr and rng.random() < 0.35 else None
                enr = Enrollment(
                    student_id=stu.id,
                    academic_year_id=y_curr.id,
                    class_level_id=cls.id,
                    section_id=sec.id,
                    class_roll_no=assign_class_roll_no(y_curr.id, sec.id),
                    status="active",
                    admission_type="new",
                    joined_on=date(2026, 6, 12),
                    transport_stop_id=stop.id if stop else None,
                )
                db.session.add(enr)
                db.session.flush()

                create_enrollment_charges(
                    enr, is_new_admission=True, transport_stop_id=enr.transport_stop_id
                )

                # Record sample partial or full payments for ~60% of demo students
                if rng.random() < 0.6:
                    summary = calculate_student_fee_summary(stu.id, y_curr.id)
                    pending_items = [i for i in summary["items"] if i["pending"] > 0]
                    if pending_items:
                        pay_full = rng.random() < 0.45
                        chosen = pending_items if pay_full else pending_items[:2]
                        amt = round(sum(i["pending"] for i in chosen), 2)
                        if not pay_full:
                            amt = round(max(1000.0, amt * 0.5), 2)
                        mode = rng.choice(["Cash", "UPI", "Bank Transfer", "Card"])
                        pay = Payment(
                            receipt_no=next_counter_value("receipt_no"),
                            student_id=stu.id,
                            enrollment_id=enr.id,
                            academic_year_id=y_curr.id,
                            payment_date=date.today() - timedelta(days=rng.randint(0, 30)),
                            total_amount=amt,
                            payment_mode=mode,
                            reference_no=f"REF{rng.randint(10000, 99999)}" if mode != "Cash" else "",
                            remarks="Demo seed fee payment",
                            received_by="seed-demo",
                        )
                        db.session.add(pay)
                        db.session.flush()
                        rem = amt
                        for item in chosen:
                            if rem <= 0:
                                break
                            part = round(min(item["pending"], rem), 2)
                            if part > 0:
                                db.session.add(
                                    PaymentAllocation(payment_id=pay.id, charge_id=item["charge_id"], amount=part)
                                )
                                rem = round(rem - part, 2)

    # Create a few realistic transfers out (left)
    for stu in created_students[5:9]:
        enr = stu.enrollments[0]
        enr.status = "left"
        enr.left_on = date(2026, 9, 20)
        enr.leave_reason = "Parent transferred to Vijayawada"
        stu.status = "left"

    # Create a few realistic re-admissions (previously left in 2025-26, rejoined in 2026-27)
    for stu in created_students[12:15]:
        curr_enr = stu.enrollments[0]
        curr_enr.admission_type = "re_admission"
        prev_cls = ClassLevel.query.filter_by(
            sort_order=max(1, curr_enr.class_level.sort_order - 1)
        ).first() or curr_enr.class_level
        prev_sec = Section.query.filter_by(class_level_id=prev_cls.id, name="A").first()
        if prev_sec:
            prev_stop = stops_prev[0] if stops_prev else None
            old_enr = Enrollment(
                student_id=stu.id,
                academic_year_id=y_prev.id,
                class_level_id=prev_cls.id,
                section_id=prev_sec.id,
                class_roll_no=assign_class_roll_no(y_prev.id, prev_sec.id),
                status="left",
                admission_type="new",
                joined_on=date(2025, 6, 12),
                left_on=date(2025, 11, 15),
                leave_reason="Temporary relocation",
                transport_stop_id=prev_stop.id if prev_stop else None,
            )
            db.session.add(old_enr)
            db.session.flush()
            create_enrollment_charges(old_enr, is_new_admission=True)

    log_audit("seed-demo", "System", "demo", "seed_demo", "", f"Seeded {len(created_students)} students")
    db.session.commit()
    return len(created_students)
