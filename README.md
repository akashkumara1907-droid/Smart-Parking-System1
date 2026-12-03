# Smart Parking System

Live slot map, automatic slot allotment, check-out with fee calculation, revenue and history.
Built with Python (standard library), SQLite, HTML, CSS and JavaScript.

## Run in GitHub Codespaces
1. Create a new repository on GitHub.
2. Unzip this project on your computer. In the repo choose **Add file > Upload files** and drag in
   the *contents* of the `smart-parking` folder. Commit.
3. Click **Code > Codespaces > Create codespace on main**.
4. In the terminal run `python3 app.py`
5. Open the **Ports** tab and open port 8000 in the browser.

Hidden files (`.devcontainer`, `.gitignore`) may be skipped by your file picker. The app runs without them.

## Save your changes
    git add .
    git commit -m "Describe your change"
    git push

## Settings
Change `RATES` and `SLOTS` at the top of `app.py`.

## Accounts
Sign up on the first screen. The **first account created is the admin** (sees all vehicles and revenue).
Other users see and check out only their own vehicles.

## Limitations (demo)
No password reset or login attempt limit. Slot occupancy is entered by hand; there are no sensors.
