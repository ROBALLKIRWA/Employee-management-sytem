EMPLOYEE MANAGEMENT SYSTEM - WINDOWS DESKTOP BUILD

WHAT THIS DOES
- Builds a Windows desktop application that opens in its own window.
- Does not require Chrome or a browser window.
- Uses the same Flask screens and SQLite database as the web version.
- Stores employee_records.db and uploads beside the built EXE so the data persists.

IMPORTANT BEFORE UPGRADING
1. Stop the currently running app (press CTRL+C in its server window).
2. Make a backup copy of employee_records.db and the entire uploads folder.
3. Keep your original project folder until the new desktop app is tested.

BUILD ON YOUR WINDOWS COMPUTER
1. Open this project folder in File Explorer.
2. Double-click build_windows.bat.
3. Allow it to install the required Python packages. An internet connection is needed for this first build.
4. When the build finishes, open build_output\dist\EmployeeManagementSystem.
5. Double-click EmployeeManagementSystem.exe.
6. Sign in with your existing administrator username and password.

DATA PRESERVATION
The build script copies the current employee_records.db and uploads folder into the built application folder. The new desktop app then uses those copies. After you start using the EXE, its active records are in:
build_output\dist\EmployeeManagementSystem\employee_records.db
build_output\dist\EmployeeManagementSystem\uploads\
Back up BOTH locations regularly. Do not run the web and desktop copies at the same time because they use separate database copies.

MOVING TO ANOTHER COMPUTER
Copy the ENTIRE EmployeeManagementSystem folder from build_output\dist to the other Windows computer. Do not copy only the EXE. The target computer may need Microsoft Edge WebView2 Runtime installed.

NOT YET AN INSTALLER
This creates a self-contained application folder, not a signed MSI/Setup installer. A formal installer and code signing can be added after the desktop build is tested.

SECURITY
This is still a local single-administrator starter application. Protect the Windows account, database, uploaded documents and backups. Do not expose it directly to the internet.
