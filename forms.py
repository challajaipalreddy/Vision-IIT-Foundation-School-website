"""WTForms definitions with server-side validation and CSRF protection."""

from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField, FileRequired
from wtforms import (
    BooleanField,
    DateField,
    FloatField,
    IntegerField,
    PasswordField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import (
    DataRequired,
    Email,
    EqualTo,
    Length,
    NumberRange,
    Optional,
    Regexp,
    ValidationError,
)


def validate_ten_digit_mobile(_form, field) -> None:
    """Validate that a mobile number contains exactly 10 digits (ignoring spaces/+91)."""
    import re

    digits = re.sub(r"\D", "", field.data or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) != 10:
        raise ValidationError("Enter a valid 10-digit mobile number.")


class LoginForm(FlaskForm):
    """Admin login form."""

    username = StringField(
        "Username", validators=[DataRequired(), Length(min=2, max=80)]
    )
    password = PasswordField("Password", validators=[DataRequired(), Length(min=4, max=128)])
    submit = SubmitField("Sign In")


class ChangePasswordForm(FlaskForm):
    """Form to update the single admin account password."""

    current_password = PasswordField("Current Password", validators=[DataRequired()])
    new_password = PasswordField(
        "New Password",
        validators=[
            DataRequired(),
            Length(min=8, max=128, message="New password must be at least 8 characters."),
        ],
    )
    confirm_password = PasswordField(
        "Confirm New Password",
        validators=[
            DataRequired(),
            EqualTo("new_password", message="Passwords must match."),
        ],
    )
    submit = SubmitField("Update Password")


class PrincipalForm(FlaskForm):
    """Form to update the principal profile."""

    name = StringField("Principal Name", validators=[DataRequired(), Length(max=120)])
    message = TextAreaField("Principal Message", validators=[DataRequired(), Length(max=3000)])
    photo = FileField(
        "Photo (JPG, PNG, WEBP, max 5 MB)",
        validators=[Optional(), FileAllowed(["jpg", "jpeg", "png", "webp"], "Images only!")],
    )
    remove_photo = BooleanField("Remove current photo")
    submit = SubmitField("Save Principal")


class FacultyForm(FlaskForm):
    """Form to add or edit a faculty member."""

    name = StringField("Faculty Name", validators=[DataRequired(), Length(max=120)])
    years_experience = IntegerField(
        "Years of Experience",
        validators=[DataRequired(), NumberRange(min=0, max=60)],
    )
    subject = StringField("Subject / Specialization", validators=[DataRequired(), Length(max=120)])
    mobile = StringField(
        "Mobile Number (10 digits, used as Faculty Login Username)",
        validators=[DataRequired(), validate_ten_digit_mobile],
    )
    teaching_level = SelectField(
        "Teaching Grade Group",
        choices=[
            ("primary", "Grades 1 to 6 (Primary)"),
            ("higher", "Grades 7 to 10 (Higher)"),
            ("other", "LKG / UKG / Support Staff (Not Class Teacher)"),
        ],
        validators=[DataRequired()],
    )
    photo = FileField(
        "Photo (JPG, PNG, WEBP, max 5 MB)",
        validators=[Optional(), FileAllowed(["jpg", "jpeg", "png", "webp"], "Images only!")],
    )
    remove_photo = BooleanField("Remove current photo")
    submit = SubmitField("Save Faculty")


class FacultyLoginForm(FlaskForm):
    """Login form for assigned class teachers (/faculty/login)."""

    mobile = StringField(
        "Mobile Number (10 digits)",
        validators=[DataRequired(), validate_ten_digit_mobile],
    )
    password = PasswordField("Password", validators=[DataRequired(), Length(min=4, max=128)])
    submit = SubmitField("Sign In")


class TopperForm(FlaskForm):
    """Form to add or edit a student topper."""

    class_name = StringField(
        "Class (e.g., 10th, 9th, 12th)",
        validators=[DataRequired(), Length(max=40)],
    )
    year = IntegerField(
        "Year",
        validators=[DataRequired(), NumberRange(min=2000, max=2100)],
    )
    name = StringField("Student Name", validators=[DataRequired(), Length(max=120)])
    section = StringField("Section (e.g., A, B)", validators=[DataRequired(), Length(max=20)])
    roll_number = StringField("Roll Number", validators=[DataRequired(), Length(max=40)])
    marks = FloatField(
        "Marks / Percentage",
        validators=[DataRequired(), NumberRange(min=0, max=1000)],
    )
    photo = FileField(
        "Photo (JPG, PNG, WEBP, max 5 MB)",
        validators=[Optional(), FileAllowed(["jpg", "jpeg", "png", "webp"], "Images only!")],
    )
    remove_photo = BooleanField("Remove current photo")
    submit = SubmitField("Save Topper")


class EventForm(FlaskForm):
    """Form to add or edit a school event or announcement."""

    title = StringField("Event Title", validators=[DataRequired(), Length(max=160)])
    event_date = DateField("Event Date", format="%Y-%m-%d", validators=[DataRequired()])
    description = TextAreaField("Description", validators=[DataRequired(), Length(max=3000)])
    image = FileField(
        "Optional Image (JPG, PNG, WEBP, max 5 MB)",
        validators=[Optional(), FileAllowed(["jpg", "jpeg", "png", "webp"], "Images only!")],
    )
    remove_image = BooleanField("Remove current image")
    submit = SubmitField("Save Event")


class GalleryForm(FlaskForm):
    """Form to upload a photo to the school gallery."""

    image = FileField(
        "Photo (JPG, PNG, WEBP, max 5 MB)",
        validators=[
            FileRequired(message="Please select an image to upload."),
            FileAllowed(["jpg", "jpeg", "png", "webp"], "Images only!"),
        ],
    )
    caption = StringField("Caption", validators=[Optional(), Length(max=200)])
    submit = SubmitField("Upload Photo")


class SettingsForm(FlaskForm):
    """Form to manage site-wide school details, hero, about, and admissions."""

    school_name = StringField("School Name", validators=[DataRequired(), Length(max=120)])
    hero_tagline = StringField("Hero Tagline", validators=[DataRequired(), Length(max=200)])
    hero_mascot_message = StringField(
        "Hero Mascot Message", validators=[DataRequired(), Length(max=200)]
    )
    accent_color = StringField(
        "Accent Color (Hex)",
        validators=[
            DataRequired(),
            Regexp(r"^#[0-9a-fA-F]{6}$", message="Use a 6-digit hex color like #1F3A93."),
        ],
    )

    about_history = TextAreaField("School History", validators=[DataRequired(), Length(max=3000)])
    about_vision = TextAreaField("Vision", validators=[DataRequired(), Length(max=2000)])
    about_mission = TextAreaField("Mission", validators=[DataRequired(), Length(max=2000)])

    stat_years_excellence = IntegerField(
        "Years of Excellence", validators=[DataRequired(), NumberRange(min=0, max=200)]
    )
    stat_teachers = IntegerField(
        "Teachers Count", validators=[DataRequired(), NumberRange(min=0, max=2000)]
    )
    stat_students = IntegerField(
        "Students Count", validators=[DataRequired(), NumberRange(min=0, max=50000)]
    )
    stat_toppers = IntegerField(
        "Toppers Produced", validators=[DataRequired(), NumberRange(min=0, max=10000)]
    )

    admissions_how_to_apply = TextAreaField(
        "How to Apply Steps (one step per line)",
        validators=[DataRequired(), Length(max=3000)],
    )
    admissions_eligibility = TextAreaField(
        "Eligibility", validators=[DataRequired(), Length(max=2000)]
    )
    admissions_important_dates = TextAreaField(
        "Important Dates", validators=[DataRequired(), Length(max=2000)]
    )
    prospectus_pdf = FileField(
        "Upload Prospectus PDF (max 5 MB)",
        validators=[Optional(), FileAllowed(["pdf"], "PDF files only!")],
    )

    address = TextAreaField("Address", validators=[DataRequired(), Length(max=500)])
    phone = StringField("Phone", validators=[DataRequired(), Length(max=60)])
    email = StringField("Email", validators=[DataRequired(), Email(), Length(max=160)])
    map_embed_url = StringField("Google Maps Embed URL", validators=[Optional(), Length(max=500)])

    social_facebook = StringField("Facebook URL", validators=[Optional(), Length(max=300)])
    social_instagram = StringField("Instagram URL", validators=[Optional(), Length(max=300)])
    social_youtube = StringField("YouTube URL", validators=[Optional(), Length(max=300)])

    submit = SubmitField("Save Settings")


class ContactForm(FlaskForm):
    """Public contact inquiry form."""

    name = StringField("Your Name", validators=[DataRequired(), Length(min=2, max=120)])
    email = StringField("Email Address", validators=[DataRequired(), Email(), Length(max=160)])
    phone = StringField("Phone Number", validators=[Optional(), Length(max=30)])
    message = TextAreaField("Message", validators=[DataRequired(), Length(min=5, max=2000)])
    submit = SubmitField("Send Message")


class AcademicYearForm(FlaskForm):
    """Form to create a new academic year (e.g., 2027-28)."""

    name = StringField(
        "Academic Year (e.g., 2027-28)",
        validators=[
            DataRequired(),
            Regexp(r"^\d{4}-\d{2}$", message="Use format YYYY-YY, such as 2027-28."),
        ],
    )
    set_current = BooleanField("Mark as current academic year")
    submit = SubmitField("Add Academic Year")


class ClassLevelForm(FlaskForm):
    """Form to add or rename a class level."""

    name = StringField("Class Name (e.g., LKG, 1, 10)", validators=[DataRequired(), Length(max=30)])
    sort_order = IntegerField(
        "Display Order", validators=[DataRequired(), NumberRange(min=1, max=50)], default=1
    )
    submit = SubmitField("Save Class")


class SectionForm(FlaskForm):
    """Form to add a section to a class."""

    class_level_id = SelectField("Class", coerce=int, validators=[DataRequired()])
    name = StringField("Section Name (e.g., A, B, C)", validators=[DataRequired(), Length(max=20)])
    submit = SubmitField("Add Section")


class StudentCreateForm(FlaskForm):
    """Form to admit a new student and create their current-year enrollment."""

    name = StringField("Student Full Name", validators=[DataRequired(), Length(min=2, max=120)])
    father_name = StringField("Father's Name", validators=[DataRequired(), Length(min=2, max=120)])
    mother_name = StringField("Mother's Name", validators=[DataRequired(), Length(min=2, max=120)])
    date_of_birth = DateField("Date of Birth", format="%Y-%m-%d", validators=[DataRequired()])
    gender = SelectField(
        "Gender",
        choices=[("Male", "Male"), ("Female", "Female"), ("Other", "Other")],
        validators=[DataRequired()],
    )
    mobile = StringField(
        "Parent Mobile (10 digits)",
        validators=[DataRequired(), validate_ten_digit_mobile],
    )
    address = TextAreaField("Residential Address", validators=[DataRequired(), Length(max=500)])
    photo = FileField(
        "Student Photo (Optional, JPG/PNG/WEBP, max 5 MB)",
        validators=[Optional(), FileAllowed(["jpg", "jpeg", "png", "webp"], "Images only!")],
    )
    class_level_id = SelectField("Class", coerce=int, validators=[DataRequired()])
    section_id = SelectField("Section", coerce=int, validators=[DataRequired()])
    joined_on = DateField("Joining Date", format="%Y-%m-%d", validators=[DataRequired()])
    use_bus = BooleanField("Opt for School Bus / Transport")
    transport_stop_id = SelectField("Bus Stop (if opting for bus)", coerce=int, validators=[Optional()])
    confirm_duplicate = BooleanField("Ignore possible duplicate warning and save as new student")
    submit = SubmitField("Admit Student")


class StudentEditForm(FlaskForm):
    """Form to edit all personal details and fix class/section enrollment of a student."""

    admission_no = StringField(
        "Admission Number", validators=[DataRequired(), Length(min=2, max=20)]
    )
    name = StringField("Student Full Name", validators=[DataRequired(), Length(min=2, max=120)])
    father_name = StringField("Father's Name", validators=[DataRequired(), Length(min=2, max=120)])
    mother_name = StringField("Mother's Name", validators=[DataRequired(), Length(min=2, max=120)])
    date_of_birth = DateField("Date of Birth", format="%Y-%m-%d", validators=[DataRequired()])
    gender = SelectField(
        "Gender",
        choices=[("Male", "Male"), ("Female", "Female"), ("Other", "Other")],
        validators=[DataRequired()],
    )
    mobile = StringField(
        "Parent Mobile (10 digits)",
        validators=[DataRequired(), validate_ten_digit_mobile],
    )
    address = TextAreaField("Residential Address", validators=[DataRequired(), Length(max=500)])
    status = SelectField(
        "Student Status",
        choices=[("active", "Active"), ("left", "Left"), ("passed_out", "Passed Out")],
        validators=[DataRequired()],
    )
    photo = FileField(
        "Replace Photo (Optional)",
        validators=[Optional(), FileAllowed(["jpg", "jpeg", "png", "webp"], "Images only!")],
    )
    remove_photo = BooleanField("Remove current photo")

    # Enrollment correction fields (fix mistaken class/section/roll/bus stop)
    section_id = SelectField("Class & Section", coerce=int, validators=[Optional()])
    class_roll_no = IntegerField(
        "Section Roll No", validators=[Optional(), NumberRange(min=1, max=999)]
    )
    joined_on = DateField("Joining Date", format="%Y-%m-%d", validators=[Optional()])
    transport_stop_id = SelectField("Bus / Transport Stop", coerce=int, validators=[Optional()])
    sync_fees = BooleanField("Update unpaid fee charges to match new Class / Bus Stop")
    submit = SubmitField("Save Changes")


class TransferOutForm(FlaskForm):
    """Form to mark an enrolled student as left/transferred out."""

    left_on = DateField("Date of Leaving", format="%Y-%m-%d", validators=[DataRequired()])
    leave_reason = StringField(
        "Reason for Leaving", validators=[DataRequired(), Length(min=2, max=255)]
    )
    submit = SubmitField("Confirm Transfer Out")


class ReAdmitForm(FlaskForm):
    """Form to re-admit an existing/former student in the current academic year."""

    class_level_id = SelectField("Class", coerce=int, validators=[DataRequired()])
    section_id = SelectField("Section", coerce=int, validators=[DataRequired()])
    joined_on = DateField("Re-admission Date", format="%Y-%m-%d", validators=[DataRequired()])
    use_bus = BooleanField("Opt for School Bus / Transport")
    transport_stop_id = SelectField("Bus Stop", coerce=int, validators=[Optional()])
    submit = SubmitField("Re-admit Student")


class FeeHeadForm(FlaskForm):
    """Form to add a new configurable fee head."""

    name = StringField("Fee Head Name", validators=[DataRequired(), Length(min=2, max=80)])
    is_one_time = BooleanField("One-time fee (e.g., Admission)")
    applies_to = SelectField(
        "Applies To",
        choices=[("all", "All Students"), ("new_only", "New Admissions Only")],
        validators=[DataRequired()],
    )
    is_optional = BooleanField("Optional head (e.g., Bus)")
    submit = SubmitField("Add Fee Head")


class TransportStopForm(FlaskForm):
    """Form to add a bus stop fee for an academic year."""

    academic_year_id = SelectField("Academic Year", coerce=int, validators=[DataRequired()])
    name = StringField("Bus Stop Name", validators=[DataRequired(), Length(min=2, max=100)])
    amount = FloatField(
        "Annual Bus Fee (INR)",
        validators=[DataRequired(), NumberRange(min=1, max=500000, message="Enter a positive amount.")],
    )
    submit = SubmitField("Add Bus Stop")


class ConcessionForm(FlaskForm):
    """Form to grant a fixed or percentage concession to a student."""

    charge_id = SelectField("Apply To", coerce=int, validators=[DataRequired()])
    concession_type = SelectField(
        "Concession Type",
        choices=[("fixed", "Fixed Amount (INR)"), ("percent", "Percentage (%)")],
        validators=[DataRequired()],
    )
    value = FloatField(
        "Amount or Percentage",
        validators=[DataRequired(), NumberRange(min=0.01, max=500000, message="Must be positive.")],
    )
    reason = StringField("Reason", validators=[DataRequired(), Length(min=2, max=255)])
    submit = SubmitField("Add Concession")


class CollectPaymentForm(FlaskForm):
    """Form to collect a full or partial payment split across selected pending fee heads."""

    payment_date = DateField("Payment Date", format="%Y-%m-%d", validators=[DataRequired()])
    total_amount = FloatField(
        "Amount Paid (INR)",
        validators=[DataRequired(), NumberRange(min=0.01, max=1000000, message="Amount must be positive.")],
    )
    payment_mode = SelectField(
        "Payment Mode",
        choices=[
            ("Cash", "Cash"),
            ("UPI", "UPI"),
            ("Card", "Card"),
            ("Cheque", "Cheque"),
            ("Bank Transfer", "Bank Transfer"),
        ],
        validators=[DataRequired()],
    )
    reference_no = StringField("Reference / Transaction / Cheque No", validators=[Optional(), Length(max=80)])
    remarks = StringField("Remarks (Optional)", validators=[Optional(), Length(max=255)])
    submit = SubmitField("Collect Fee & Print Receipt")


class CancelPaymentForm(FlaskForm):
    """Form to cancel an active receipt with a mandatory reason."""

    cancel_reason = StringField(
        "Cancellation Reason", validators=[DataRequired(), Length(min=3, max=255)]
    )
    submit = SubmitField("Cancel Receipt")


class FeeLookupForm(FlaskForm):
    """Public parent verification form to view and print fee receipts."""

    lookup_id = StringField(
        "Admission No, Receipt No, or Mobile", validators=[DataRequired(), Length(min=1, max=40)]
    )
    parent_phone = StringField(
        "Parent Registered Mobile (10 digits)",
        validators=[DataRequired(), validate_ten_digit_mobile],
    )
    submit = SubmitField("Find Fee Receipts")


class StudentImportForm(FlaskForm):
    """Form to bulk-import students from a CSV file into the current academic year."""

    csv_file = FileField(
        "CSV File (.csv, max 5 MB)",
        validators=[
            FileRequired(message="Please choose a CSV file."),
            FileAllowed(["csv"], "Only .csv files are allowed."),
        ],
    )
    submit = SubmitField("Upload & Import Students")
