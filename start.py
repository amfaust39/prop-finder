import os
import subprocess
import sys

here = os.path.dirname(os.path.abspath(__file__))
os.chdir(here)


def pause():
    input("\nPress Enter to close this window...")


def main():
    if not (os.path.exists("app.py") and os.path.exists("requirements.txt")):
        print("The other program files are missing, so this is probably still inside the ZIP.")
        print()
        print("Close this window, then:")
        print("1. Find the ZIP file you downloaded.")
        print("2. Right-click it and choose Extract All, then click Extract.")
        print("3. Open the NEW folder that appears and double-click start there.")
        pause()
        return

    if not os.path.exists(".env"):
        print("First-time setup.")
        print("The tool needs a free key from https://the-odds-api.com to pull real odds.")
        print("Sign up there, then copy the key from the email they send.")
        print("Not ready yet? Just press Enter to skip and try the demo first.")
        print("(Double-click start again later and it will ask again.)")
        print()
        key = input("Paste your key here and press Enter: ").strip().strip('"').strip("'")
        if key:
            with open(".env", "w") as f:
                f.write(f"ODDS_API_KEY={key}\n")
        else:
            print("\nSkipping the key. Use 'Demo rows' on the page to look around.")

    if not os.path.exists(".installed"):
        print("\nInstalling the needed packages. This only happens once...")
        result = subprocess.call([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"])
        if result != 0:
            print("\nThe install failed. Check your internet connection and try again.")
            pause()
            return
        with open(".installed", "w") as f:
            f.write("done")

    code = subprocess.call([sys.executable, "app.py"])
    if code != 0:
        pause()


main()