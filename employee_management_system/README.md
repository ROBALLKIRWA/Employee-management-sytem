# Employee Management System

A Python/Flask employee records application with an optional Windows desktop shell (PyWebView).

## Included modules
- Administrator login and password change
- Employee register and individual employee profiles
- Course catalogue and employee training records
- Equipment register, issue and return tracking
- Duty definitions and required course/equipment categories
- Duty eligibility assessment (eligible / not eligible with reasons)
- Leave records
- Disciplinary records
- Promotion, transfer and employee history
- Employee document uploads
- Eligibility CSV report and administrator audit log

## Requirements
- Windows 10/11
- Python 3.10 or later
- Internet connection for the first installation to install Python packages

## Run as a web application
1. Extract the ZIP file to a folder, e.g. `C:\EmployeeManagementSystem`.
2. Double-click `run_web.bat`.
3. Open `http://127.0.0.1:5000` if it does not open automatically.

## Run as a desktop application from source
1. Double-click `run_desktop.bat` (requires Python and an internet connection the first time).
2. The application opens in its own desktop window using PyWebView.

## Build a Windows desktop application (.exe)
1. Stop any running copy and back up `employee_records.db` and the `uploads` folder.
2. Double-click `build_windows.bat` on Windows.
3. When it finishes, open `build_output\dist\EmployeeManagementSystem`.
4. Double-click `EmployeeManagementSystem.exe`.
5. Keep the entire `EmployeeManagementSystem` folder together; do not move only the EXE.

The build copies the current database and uploaded files into the output folder. After you begin using the EXE, its active data is stored beside the EXE in `employee_records.db` and `uploads`. Back up both. Do not run the source/web version and EXE version at the same time because they use separate database copies. See `README_DESKTOP_UPGRADE.txt` for full instructions.

Both source modes use the local SQLite database file: `employee_records.db`.

## First login
- Username: `admin`
- Password: `ChangeMe123!`

**Immediately sign in and use Change password to replace the default password.**

## Configure the eligibility engine
1. Add courses under Courses.
2. Add equipment and assign each item a category, e.g. Electrical or Safety.
3. Open Duties & requirements.
4. Create duties, then attach required courses and equipment categories.
5. Open an employee profile and assign a duty.
6. Record completed training with dates and expiry dates.
7. Issue required equipment to the employee.
8. Open the employee profile or Reports to view the eligibility result.

An employee is eligible only if:
- They have an assigned duty configured in Duties & requirements.
- Every required course has a latest employee course record marked Completed and is not expired.
- Every required equipment category has an unreturned equipment issue and that equipment is marked Serviceable.
- Their employment status is Active.

No configured course or equipment requirements means that dimension has no checks. Configure the requirements before relying on eligibility decisions.

## Data and backups
- Database: `employee_records.db`
- Uploaded files: `uploads/`
- Back up BOTH the database and uploads folder regularly while the application is stopped.

## Security and deployment notes
This is a functional starter application for local single-administrator use, not a hardened enterprise deployment. It binds to localhost only. Do not expose it directly to the public internet.
Before operational use:
- Set a unique `EMS_SECRET_KEY` environment variable.
- Use strong administrator credentials.
- Restrict Windows folder permissions and encrypt device/storage backups.
- Establish written access, retention, review and approval procedures for sensitive disciplinary and personnel files.
- Add multi-user roles, stronger audit controls, encrypted document storage, automated backups and database migration procedures before organizational production deployment.
- Validate eligibility requirements with the relevant department/technical authority. Eligibility is a decision-support flag; it does not itself authorize or prohibit work.

## Known starter limitations
- One administrator account is created on first run.
- The course validity period is stored in the course catalogue; enter an expiry date on each employee course record for the eligibility check to enforce it.
- Leave and disciplinary records are captured, but formal approval workflows and notification/email integrations are not included yet.
- The sample General Duty, Basic Safety Training and DEMO equipment entries are examples. Replace them with your organization's approved requirements.
