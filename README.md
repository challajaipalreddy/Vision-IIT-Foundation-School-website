# Vision IIT Foundation School Website

A beginner-friendly, full-stack school website with **Student Records & Fees Management**, built with **Python Flask**, **SQLite (Flask-SQLAlchemy)**, **HTML**, **CSS**, and **JavaScript**.

- **School:** Vision IIT Foundation School (Sattenapalle, Palnadu district, Andhra Pradesh 522403)
- **Public Site (`/`):** Bright, playful, `#FFFFFF` background with smooth CSS/JS animations and `prefers-reduced-motion` accessibility support.
- **Hidden Admin Panel (`/admin`):** Clean, plain, password-protected panel for managing public content, academic structure, student records, fee structures, concessions, sequential receipts, reports (CSV), and audit logs.

---

## Step-by-Step Setup & Database Migration

### 1. Create a Virtual Environment

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install Requirements

```bash
pip install -r requirements.txt
```

### 3. Set `SECRET_KEY`

**Windows (PowerShell):**
```powershell
$env:SECRET_KEY = "vision-iit-foundation-school-" + (python -c "import secrets; print(secrets.token_hex(16))")
```

**macOS / Linux:**
```bash
export SECRET_KEY="vision-iit-foundation-school-$(python3 -c 'import secrets; print(secrets.token_hex(16))')"
```

*(When deploying over HTTPS in production, also set `SESSION_COOKIE_SECURE=1`.)*

### 4. Initialize or Rebuild the Database

If upgrading from an older version of `instance/school.db`, remove the old SQLite file first so the new 14-table student/fees schema is created cleanly (re-create your admin account afterward):

**Windows (PowerShell):**
```powershell
Remove-Item instance\school.db -ErrorAction SilentlyContinue
flask --app app init-db
```

### 5. Seed Demo Data (Optional, Recommended for Testing)

```bash
flask --app app seed-demo
```

This creates classes **LKG to 10** (Sections **A** and **B**), **10 random Faker students per section**, unique `VFS0001`+ admission numbers, sample transfers out and re-admissions, default fee heads, class-wise fee structures, bus stops, snapshot charges, and sample payment receipts.

### 6. Create the Admin Account

```bash
flask --app app create-admin
```

Enter your desired admin username and password when prompted. Passwords are hashed with Werkzeug (`generate_password_hash`). Only one admin account exists.

### 7. Run the Server

```bash
python app.py
```

- **Public Homepage:** `http://127.0.0.1:5000/`
- **Hidden Admin Panel:** `http://127.0.0.1:5000/admin` (redirects to `/admin/login`)

---

## Admin How-To Guides

### Adding a Fee Head
1. Open `/admin` and click **Fee Setup** in the top bar.
2. Under **Fee Heads**, enter a name (e.g., `Library Fee`), choose whether it applies to **All Students** or **New Admissions Only**, mark **One-time** or **Optional** if needed, and click **Add Fee Head**.

### Setting Class Fees
1. Go to `/admin` → **Fee Setup**.
2. Select the **Academic Year** from the dropdown at the top right.
3. Fill in the **Class-by-Class Fee Structure** table for each class (`LKG` through `10`) and click **Save Fee Structure**.
4. Add or update bus routes under **Transport / Bus Stops**.

### Admitting a Student
1. Go to `/admin` → **Students** → **Admit New Student**.
2. Admission Number (`VFS0001`, etc.) and section Roll Number are assigned automatically.
3. Fill in student and parent details (10-digit mobile), choose class & section, optionally check **Opt for School Bus** and pick a stop, and click **Admit Student**.
4. If a student with the same mobile or similar name already exists, a warning asks *"Possible existing record found, re-admit instead?"* with one-click links to re-admit.

### Promoting a Class
1. Go to `/admin` → **Promote**.
2. Choose **From Year**, **Class**, and **To Year**, then click **Load Students**.
3. Review each student's **Pending Dues** and choose **Promote**, **Detain**, or **Leave**, along with the target section.
4. Click **Process Promotion**. Class `10` promoted students become `passed_out`; promoted/detained students receive next-year roll numbers, next-year mandatory fees, and any unpaid dues carried forward as **Previous Year Dues**.

### Re-admitting a Student
1. Go to `/admin` → **Students** and search by partial name, mobile, or admission number.
2. Click **Open** on the student's record, then click **Re-admit Student**.
3. Pick the class, section, and optional bus stop for the current year and submit. The original `admission_no` is preserved and a confirmation banner shows the class and section joined.

### Collecting a Fee & Printing a Receipt
1. Open a student's profile (or find them in `/admin` → **Fees**) and click **Collect Fee** / **Pay Fee**.
2. Check the pending fee heads you want to pay, enter the amount (partial payments are allowed), pick the payment mode (`Cash`, `UPI`, `Card`, `Cheque`, `Bank Transfer`) and reference number, then click **Save Payment & Print Receipt**.
3. On the white printer-friendly receipt page, choose **1 Copy** or **2 Copies (Parent + Office)** and click **Print / Save PDF**.

### Class Teacher Assignment & Faculty Portal (`/faculty`)
1. Go to `/admin` → **Website → Faculty** and make sure each teacher has a **10-digit mobile number** and **Grade Group** (`Grades 1–6` or `Grades 7–10`).
2. Go to `/admin` → **Student Details → Class Teachers** and click **Randomly Assign Class Teachers**.
   - `LKG` and `UKG` are skipped automatically.
   - Higher faculty (`7–10`) are shuffled and assigned to sections in Grades `7`–`10`; Primary faculty (`1–6`) are shuffled and assigned to sections in Grades `1`–`6`.
   - Each assigned teacher receives a login username (their 10-digit mobile) and a temporary random password.
3. Teachers open `http://127.0.0.1:5000/faculty`, sign in, change their password, view **only** their assigned class students, and mark **Morning (1st Period)** and **Afternoon (After Lunch)** attendance daily. Admin can monitor all classes under **Student Details → Attendance**.

---

## Quick Notes

- **How to change fee amounts for next year without affecting past records:**
  1. Go to `/admin` → **Academics** and create the new academic year (e.g., `2027-28`), or select it in **Fee Setup**.
  2. Go to `/admin` → **Fee Setup**, select `2027-28` from the academic year dropdown, enter the updated amounts, and click **Save Fee Structure**.
  3. Because every student's charges are stored as **snapshot `Charge` line items** at the time of admission/promotion, changing `2027-28` fees (or even editing amounts later) never alters past years' charges, receipts, or balances.
- **How to add a topper:** Open `/admin` → **Toppers → Add Topper**.
- **How to change the accent color:** Open `/admin` → **Settings** and update **Accent Color (Hex)**.
- **How to turn off animations:** Turn on **Reduce motion** in your OS/browser settings, or add `class="no-animations"` to `<html>` in [base.html](file:///C:/Users/hp/Desktop/P/templates/base.html).
