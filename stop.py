import urllib.request

try:
    request = urllib.request.Request(
        "http://127.0.0.1:8000/shutdown",
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    urllib.request.urlopen(request, timeout=5)
    print("Prop Finder stopped.")
except Exception:
    print("Prop Finder does not seem to be running.")

input("Press Enter to close this window...")